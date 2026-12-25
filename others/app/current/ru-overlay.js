/* Русский режим офлайн-читалки (вставляется сервером: arkoffline.py serve --ru).
 *
 * 1. Перехватывает fetch/XHR сценариев (.txt) и таблиц (.json), загружает
 *    оригинал и перевод из /__ru/… и отдаёт читалке русскую версию.
 *    Служебные значения (имена, по которым ищутся портреты и ссылки, ID,
 *    метки, из которых строятся адреса) остаются английскими: имена на экране
 *    подменяются уже в DOM.
 * 2. Помнит соответствие «русская строка -> английская» и через
 *    MutationObserver вешает на отрисованный текст подсказку с оригиналом
 *    (наведение мышью, на телефоне долгое нажатие).
 * 3. Переключатель режимов в углу: RU + оригинал при наведении / RU и EN под
 *    ним (только сюжет) / только EN. Выбор хранится в localStorage.
 * 4. Общий прогресс чтения (первый блок ниже, работает и без перевода):
 *    progress.json на сервере, все устройства равноправны, изменения видны на
 *    других устройствах примерно через секунду.
 * 5. Зеркало (там же, после прогресса): ведёт устройство, которого коснулись
 *    последним, остальные повторяют страницу, реплику, режимы и прокрутку
 *    (op "view" через /__sync, сервер держит его только в памяти). Звук — только
 *    на ведущем. QR «Открыть на телефоне» рисует /__ru/qrcode.js (ru-qrcode.js).
 */

/* ------------------------------------------------- общий прогресс чтения --
 * Сервер (arkoffline.py, /__sync) хранит progress.json — единственный источник
 * правды: прогресс, закладки, имя Доктора и часть настроек.
 *
 * - при открытии страницы (синхронно, до скриптов сайта) берём с сервера то,
 *   чего здесь ещё нет, и сливаем с localStorage этого браузера;
 * - любое изменение в localStorage (перехват Storage.setItem) уходит на сервер
 *   через ~0,5 с: только записи, которых на сервере нет (known — что сервер уже
 *   знает). Нет связи — копится здесь и уходит, когда связь вернётся;
 * - чужие изменения приходят через SSE (/__sync/stream), без него — опрос раз в 3 с;
 * - первое подключение к серверу (и каждый его перезапуск) — полная сверка:
 *   сервер отдаёт всё, сюда досылается то, чего на сервере нет (так прогресс
 *   каждого устройства попадает в общий, ничего не затирая);
 * - время записей переводится в часы сервера, если часы устройства сильно
 *   расходятся с ними, чтобы «последнее изменение» значило последнее на деле.
 * Слияние (mergeData) повторяет merge_data из arkoffline.py: менять вместе.
 */
(function () {
  "use strict";
  if (window.__arkSync) return;
  var ME = document.currentScript;
  if (!ME || ME.getAttribute("data-sync") !== "1") return;
  // скрытая страница-«экспорт» библиотеки и прочие iframe: синхронизирует верхнее окно
  try {
    if (window.top !== window.self) return;
  } catch (e) {
    return;
  }
  var ls;
  try {
    ls = window.localStorage;
    ls.getItem("arkSync.device");
  } catch (e) {
    return; // браузер без localStorage: синхронизировать нечего
  }

  var API = "/__sync";
  var STREAM = "/__sync/stream";
  var PUSH_AFTER = 500; // склейка изменений перед отправкой
  var POLL_EVERY = 3000; // опрос, если SSE недоступен
  var K = {
    dev: "arkSync.device",
    name: "arkSync.name",
    state: "arkSync.state", // {e: эпоха сервера, r: ревизия, k: что сервер уже знает}
    setAt: "arkSync.setAt", // когда менялась каждая синхронизируемая настройка
    skew: "arkSync.skew", // насколько часы сервера впереди часов устройства, мс
    mirror: "arkMirror.on", // «Зеркало» (у каждого устройства своё; по умолчанию включено)
    solo: "arkMirror.solo", // «Звук только на активном устройстве» (по умолчанию включено)
    claim: "arkMirror.claim", // sessionStorage: когда здесь было последнее действие
    navSeq: "arkMirror.nav", // sessionStorage: по какому состоянию уже переходили
  };
  // прогресс и настройки, общие для устройств; остальное (размеры, тема, кэши) — своё у каждого
  var DATA_KEYS = ["vnProgress", "vnBookmarks", "vnDoctorName", "vnDoctorAt", "continueRemoved"];
  var SETTINGS = ["server", "uiLang", "hideSpoilers", "hideFinished", "readingPreset", "voiceDub", "ruOverlay.mode"];
  var WATCH = {};
  DATA_KEYS.concat(SETTINGS).forEach(function (k) {
    WATCH[k] = 1;
  });

  var proto = Storage.prototype;
  var rawGet = proto.getItem, rawSet = proto.setItem, rawRemove = proto.removeItem, rawClear = proto.clear;
  var fetchy = window.fetch.bind(window);

  function get(k) {
    try {
      return rawGet.call(ls, k);
    } catch (e) {
      return null;
    }
  }
  function put(k, v) {
    try {
      if (v == null) rawRemove.call(ls, k);
      else rawSet.call(ls, k, String(v));
    } catch (e) {
      /* переполнено: останется как было */
    }
  }
  function getJson(k, d) {
    try {
      var v = JSON.parse(get(k));
      return v == null ? d : v;
    } catch (e) {
      return d;
    }
  }

  function randomId() {
    var a = new Uint8Array(12), s = "";
    try {
      crypto.getRandomValues(a);
    } catch (e) {
      for (var j = 0; j < a.length; j++) a[j] = Math.floor(Math.random() * 256);
    }
    for (var i = 0; i < a.length; i++) s += (a[i] + 256).toString(16).slice(1);
    return s;
  }
  var dev = get(K.dev);
  if (!/^[A-Za-z0-9_-]{8,64}$/.test(dev || "")) {
    dev = randomId();
    put(K.dev, dev);
  }
  // от прежней схемы с ведущим устройством
  ["arkSync.imported", "arkSync.gotoSeen", "arkSync.follow"].forEach(function (k) {
    put(k, null);
  });
  var mobile =
    /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent) ||
    (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.platform || ""));
  function myName() {
    return get(K.name) || (mobile ? "Телефон" : "ПК");
  }

  // ------------------------------------------------------------ слияние --

  function num(v) {
    var f = Number(v);
    return isFinite(f) ? f : 0;
  }
  function obj(v) {
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  }
  function has(o, k) {
    return Object.prototype.hasOwnProperty.call(o, k);
  }
  function furthest(p) {
    return p && typeof p === "object" ? Math.max(num(p.reach), num(p.done)) : 0;
  }
  function canon(v) {
    if (Array.isArray(v)) return "[" + v.map(canon).join(",") + "]";
    if (v && typeof v === "object")
      return "{" + Object.keys(v).sort().map(function (k) {
        return JSON.stringify(k) + ":" + canon(v[k]);
      }).join(",") + "}";
    return JSON.stringify(v === undefined ? null : v);
  }
  function cmp(x, y) {
    for (var i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] > y[i] ? 1 : -1;
    return 0;
  }

  function mergeProgress(a, b) {
    a = obj(a);
    b = obj(b);
    var marks = {};
    [a, b].forEach(function (src) {
      [[1, "read"], [0, "unread"]].forEach(function (pr) {
        var on = pr[0], f = obj(src[pr[1]]);
        Object.keys(f).forEach(function (k) {
          var t = num(f[k]) || (on && f[k] ? 1 : 0);
          if (t <= 0) return;
          if (!has(marks, k) || cmp([t, on], marks[k]) > 0) marks[k] = [t, on];
        });
      });
    });
    var pos = {}, pa = obj(a.pos), pb = obj(b.pos);
    Object.keys(Object.assign({}, pa, pb)).forEach(function (k) {
      var cands = [pa[k], pb[k]].filter(function (p) {
        return p && typeof p === "object" && !Array.isArray(p);
      });
      if (!cands.length) return;
      var key = function (p) {
        return [num(p.ts), furthest(p), canon(p)];
      };
      var best = cands.reduce(function (x, y) {
        return cmp(key(y), key(x)) > 0 ? y : x;
      });
      best = Object.assign({}, best);
      var far = Math.max.apply(null, cands.map(furthest));
      if (far) best.reach = far;
      var m = marks[k];
      // отметка новее места: остаётся только «дочитано до N» (как keepReachOnly в progress.js)
      if (m && m[0] >= num(best.ts)) best = far ? { reach: far } : null;
      if (best && Object.keys(best).length) pos[k] = best;
    });
    var last = null;
    [a.last, b.last].forEach(function (c) {
      if (typeof c === "string" && has(pos, c) && (last === null || cmp([num(pos[c].ts), c], [num(pos[last].ts), last]) > 0)) last = c;
    });
    var out = { v: 1, read: {}, unread: {}, pos: pos, last: last };
    Object.keys(marks).forEach(function (k) {
      out[marks[k][1] ? "read" : "unread"][k] = marks[k][0];
    });
    return out;
  }

  function mergeBookmarks(a, b) {
    var best = {};
    [obj(obj(a).b), obj(obj(b).b)].forEach(function (src) {
      Object.keys(src).forEach(function (k) {
        var e = src[k];
        if (!e || typeof e !== "object" || Array.isArray(e) || k.indexOf("|") < 0) return;
        var key = [num(e.t), e.on ? 1 : 0, canon(e)];
        if (!has(best, k) || cmp(key, best[k][0]) > 0) best[k] = [key, e];
      });
    });
    var out = { v: 1, b: {} };
    Object.keys(best).forEach(function (k) {
      out.b[k] = best[k][1];
    });
    return out;
  }

  function newestPair(a, b) {
    var best = null;
    [a, b].forEach(function (x) {
      if (Array.isArray(x) && x.length === 2 && (best === null || cmp([num(x[0]), canon(x[1])], [num(best[0]), canon(best[1])]) > 0)) best = x;
    });
    return best;
  }

  function mergeData(a, b) {
    a = obj(a);
    b = obj(b);
    var out = {
      progress: mergeProgress(a.progress, b.progress),
      bookmarks: mergeBookmarks(a.bookmarks, b.bookmarks),
      doctor: newestPair(a.doctor, b.doctor),
      removed: {},
      settings: {},
    };
    [obj(a.removed), obj(b.removed)].forEach(function (src) {
      Object.keys(src).forEach(function (k) {
        out.removed[k] = Math.max(num(src[k]), out.removed[k] || 0);
      });
    });
    [obj(a.settings), obj(b.settings)].forEach(function (src) {
      Object.keys(src).forEach(function (k) {
        var v = src[k], cur = out.settings[k];
        if (Array.isArray(v) && v.length === 2 && (!cur || cmp([num(v[0]), canon(v[1])], [num(cur[0]), canon(cur[1])]) > 0)) out.settings[k] = v;
      });
    });
    return out;
  }

  function counts(d) {
    var p = obj(obj(d).progress), b = obj(obj(obj(d).bookmarks).b);
    return {
      read: Object.keys(obj(p.read)).length,
      pos: Object.keys(obj(p.pos)).length,
      marks: Object.keys(b).filter(function (k) {
        return b[k] && b[k].on;
      }).length,
    };
  }

  // Данные по отдельным записям (ключ -> каноничное значение) и обратно:
  // так видно, каких записей на сервере ещё нет, и уходят только они.
  var SEP = "\u0001";
  function flatten(d) {
    d = obj(d);
    var f = {}, p = obj(d.progress);
    ["read", "unread", "pos"].forEach(function (fld) {
      var o = obj(p[fld]);
      Object.keys(o).forEach(function (k) {
        f[fld + SEP + k] = canon(o[k]);
      });
    });
    if (p.last != null) f.last = canon(p.last);
    var b = obj(obj(d.bookmarks).b);
    Object.keys(b).forEach(function (k) {
      f["b" + SEP + k] = canon(b[k]);
    });
    if (d.doctor != null) f.doctor = canon(d.doctor);
    Object.keys(obj(d.removed)).forEach(function (k) {
      f["rm" + SEP + k] = canon(d.removed[k]);
    });
    Object.keys(obj(d.settings)).forEach(function (k) {
      f["s" + SEP + k] = canon(d.settings[k]);
    });
    return f;
  }
  function pick(d, keys) {
    var p = obj(d.progress);
    var out = { progress: { v: 1, read: {}, unread: {}, pos: {}, last: null }, bookmarks: { v: 1, b: {} }, doctor: null, removed: {}, settings: {} };
    keys.forEach(function (key) {
      var i = key.indexOf(SEP), kind = i < 0 ? key : key.slice(0, i), id = key.slice(i + 1);
      if (kind === "read" || kind === "unread" || kind === "pos") out.progress[kind][id] = obj(p[kind])[id];
      else if (kind === "last") out.progress.last = p.last;
      else if (kind === "b") out.bookmarks.b[id] = obj(obj(d.bookmarks).b)[id];
      else if (kind === "doctor") out.doctor = d.doctor;
      else if (kind === "rm") out.removed[id] = d.removed[id];
      else if (kind === "s") out.settings[id] = d.settings[id];
    });
    // «последняя история» сливается только вместе со своим местом
    if (out.progress.last != null && has(obj(p.pos), out.progress.last)) out.progress.pos[out.progress.last] = p.pos[out.progress.last];
    return out;
  }

  // Время записей: в localStorage — по часам устройства (их пишет сам сайт),
  // на сервере — по часам сервера. Сдвиг нужен, только если часы сильно расходятся.
  var skew = num(get(K.skew));
  function noteClock(now, t0, t1) {
    if (!now || t1 - t0 > 3000) return;
    var est = now - (t0 + t1) / 2;
    if (Math.abs(est - skew) < 2500) return;
    skew = Math.abs(est) < 1500 ? 0 : Math.round(est / 1000) * 1000;
    put(K.skew, String(skew));
  }
  function shiftTs(v, by) {
    return typeof v === "number" && v > 1e11 ? v + by : v;
  }
  function shiftData(d, by) {
    d = obj(d);
    if (!by) return d;
    var p = obj(d.progress);
    var out = { progress: { v: 1, read: {}, unread: {}, pos: {}, last: p.last == null ? null : p.last }, bookmarks: { v: 1, b: {} }, doctor: null, removed: {}, settings: {} };
    ["read", "unread"].forEach(function (fld) {
      var o = obj(p[fld]);
      Object.keys(o).forEach(function (k) {
        out.progress[fld][k] = shiftTs(o[k], by);
      });
    });
    var pp = obj(p.pos);
    Object.keys(pp).forEach(function (k) {
      var x = Object.assign({}, pp[k]);
      if (has(x, "ts")) x.ts = shiftTs(x.ts, by);
      out.progress.pos[k] = x;
    });
    var b = obj(obj(d.bookmarks).b);
    Object.keys(b).forEach(function (k) {
      var x = Object.assign({}, b[k]);
      if (has(x, "t")) x.t = shiftTs(x.t, by);
      out.bookmarks.b[k] = x;
    });
    if (Array.isArray(d.doctor)) out.doctor = [shiftTs(d.doctor[0], by), d.doctor[1]];
    Object.keys(obj(d.removed)).forEach(function (k) {
      out.removed[k] = shiftTs(d.removed[k], by);
    });
    Object.keys(obj(d.settings)).forEach(function (k) {
      var v = d.settings[k];
      out.settings[k] = Array.isArray(v) && v.length === 2 ? [shiftTs(v[0], by), v[1]] : v;
    });
    return out;
  }

  // ------------------------------------------- localStorage этого браузера --

  function snapshot() {
    var setAt = obj(getJson(K.setAt, {}));
    var settings = {};
    SETTINGS.forEach(function (k) {
      var v = get(k);
      if (v != null) settings[k] = [num(setAt[k]), v];
    });
    var at = parseInt(get("vnDoctorAt") || "0", 10) || 0;
    return {
      progress: obj(getJson("vnProgress", {})),
      bookmarks: obj(getJson("vnBookmarks", { v: 1, b: {} })),
      doctor: at > 0 ? [at, get("vnDoctorName") || ""] : null,
      removed: obj(getJson("continueRemoved", {})),
      settings: settings,
    };
  }

  /** Записать слитое в localStorage (только то, что изменилось). */
  function applyLocal(m) {
    var changed = [];
    function same(k, val, merger, empty) {
      return canon(merger(getJson(k, empty), {})) === canon(val);
    }
    if (!same("vnProgress", m.progress, mergeProgress, {})) {
      put("vnProgress", JSON.stringify(m.progress));
      changed.push("vnProgress");
    }
    if (!same("vnBookmarks", m.bookmarks, mergeBookmarks, { v: 1, b: {} })) {
      put("vnBookmarks", JSON.stringify(m.bookmarks));
      changed.push("vnBookmarks");
    }
    var at = parseInt(get("vnDoctorAt") || "0", 10) || 0;
    if (m.doctor && num(m.doctor[0]) > at) {
      put("vnDoctorName", m.doctor[1] || null);
      put("vnDoctorAt", String(num(m.doctor[0])));
      changed.push("vnDoctorName");
    }
    var rm = obj(getJson("continueRemoved", {}));
    if (canon(rm) !== canon(m.removed) && Object.keys(m.removed).length) {
      put("continueRemoved", JSON.stringify(m.removed));
      changed.push("continueRemoved");
    }
    var setAt = obj(getJson(K.setAt, {})), setChanged = false;
    Object.keys(m.settings).forEach(function (k) {
      if (SETTINGS.indexOf(k) < 0) return;
      var v = m.settings[k];
      if (num(v[0]) > num(setAt[k]) || (get(k) == null && v[1] != null)) {
        if (get(k) !== v[1]) {
          put(k, v[1]);
          changed.push(k);
        }
        setAt[k] = num(v[0]);
        setChanged = true;
      }
    });
    if (setChanged) put(K.setAt, JSON.stringify(setAt));
    return changed;
  }

  /** Скрипты сайта держат прогресс в памяти: сообщаем им, как будто писала другая вкладка. */
  function notifySite(changed) {
    (changed || []).forEach(function (k) {
      if (k !== "vnProgress" && k !== "vnBookmarks") return;
      try {
        window.dispatchEvent(new StorageEvent("storage", { key: k, newValue: get(k), storageArea: ls }));
      } catch (e) {
        /* старый браузер: увидит при следующем открытии */
      }
    });
  }
  function flushSite() {
    try {
      if (window.Progress && Progress.flush) Progress.flush();
    } catch (e) {}
  }

  var OUR_PARAMS = /([?&])(handoff|pos)=[^&#]*/g; // из ссылок прежней версии
  function cleanSearch(s) {
    s = String(s || "").replace(OUR_PARAMS, "$1").replace(/[?&]+$/, "").replace(/&{2,}/g, "&").replace(/\?&/, "?");
    return s === "?" ? "" : s;
  }
  function hereUrl() {
    return location.pathname + cleanSearch(location.search) + location.hash;
  }

  // ---------------------------------------------------------------- сеть --

  // net: "wait" (ещё не спрашивали), "ok", "offline", "error"
  var S = { epoch: null, rev: 0, net: "wait", err: "", live: false, devices: [], lan: null, lanOn: false, lastOk: 0 };
  var known = {}; // запись -> значение, которое уже есть на сервере (по часам сервера)
  (function () {
    var st = obj(getJson(K.state, {}));
    if (typeof st.e === "string") {
      S.epoch = st.e;
      S.rev = num(st.r);
      known = obj(st.k);
    }
  })();
  var saveTimer = 0;
  function saveState(now) {
    clearTimeout(saveTimer);
    saveTimer = 0;
    var write = function () {
      saveTimer = 0;
      put(K.state, JSON.stringify({ e: S.epoch, r: S.rev, k: known }));
    };
    if (now) write();
    else saveTimer = setTimeout(write, 2000);
  }

  function query() {
    return (
      API + "?dev=" + dev + "&name=" + encodeURIComponent(myName()) + "&mobile=" + (mobile ? 1 : 0) +
      "&epoch=" + encodeURIComponent(S.epoch || "") + "&since=" + S.rev
    );
  }
  function body(op, extra) {
    return JSON.stringify(Object.assign({ op: op, dev: dev, name: myName(), mobile: mobile, epoch: S.epoch, since: S.rev }, extra || {}));
  }
  /** Только при открытии страницы: синхронно, чтобы успеть до скриптов сайта. */
  function xhr(method, url, data) {
    try {
      var x = new XMLHttpRequest();
      x.open(method, url, false);
      if (data) x.setRequestHeader("Content-Type", "application/json");
      x.send(data || null);
      var j = JSON.parse(x.responseText || "{}");
      j.status = x.status;
      return j;
    } catch (e) {
      return null;
    }
  }
  function request(url, init) {
    var t0 = Date.now();
    return fetchy(url, Object.assign({ cache: "no-store" }, init || {})).then(function (r) {
      var t1 = Date.now();
      return r
        .json()
        .catch(function () {
          return {};
        })
        .then(function (j) {
          if (!r.ok || !j.ok) {
            var e = new Error(j.error || "HTTP " + r.status);
            e.status = r.status;
            throw e;
          }
          noteClock(j.now, t0, t1);
          return j;
        });
    });
  }
  function call(op, extra) {
    return request(API, { method: "POST", headers: { "Content-Type": "application/json" }, body: body(op, extra) });
  }
  function online() {
    var was = S.net;
    S.net = "ok";
    S.err = "";
    S.lastOk = Date.now();
    // связь вернулась: отправить накопленное
    if (was !== "ok" && was !== "wait") schedulePush(0);
  }
  function offline(e) {
    if (e && e.status >= 400 && e.status < 500) {
      S.net = "error";
      S.err = e.message;
    } else S.net = "offline";
    render();
  }

  /** Ответ сервера: что сервер знает, и записи, которых здесь ещё нет.
      sent — что отправили в этом запросе; live — страница уже работает
      (сообщить сайту и, может быть, перейти за другим устройством). */
  function absorb(j, sent, live) {
    if (!j || !j.epoch) return [];
    S.devices = j.devices || S.devices;
    S.lan = j.lan || null;
    S.lanOn = !!j.lanOn;
    var full = !!j.full || j.epoch !== S.epoch;
    if (full) known = {};
    if (sent)
      Object.keys(sent).forEach(function (k) {
        known[k] = sent[k];
      });
    S.epoch = j.epoch;
    S.rev = full ? num(j.rev) : Math.max(S.rev, num(j.rev));
    var changed = [];
    if (j.data) {
      var df = flatten(j.data);
      Object.keys(df).forEach(function (k) {
        known[k] = df[k];
      });
      var before = live ? snapshot() : null;
      changed = applyLocal(mergeData(snapshot(), shiftData(j.data, -skew)));
      if (live) {
        notifySite(changed);
        if (changed.length) remoteMoved(j, before, changed);
      }
    }
    saveState();
    // полная сверка (первое подключение, сервер перезапущен): дослать то, чего там нет
    if (full && live) schedulePush(0);
    if (j.view) gotView(j.view, live);
    return changed;
  }

  // --------------------------------------------------------- отправка --

  /** Что есть здесь и чего нет на сервере (в часах сервера). */
  function outgoing() {
    var srv = shiftData(snapshot(), skew), f = flatten(srv);
    var keys = Object.keys(f).filter(function (k) {
      return known[k] !== f[k];
    });
    if (!keys.length) return null;
    var sent = {};
    keys.forEach(function (k) {
      sent[k] = f[k];
    });
    return { keys: keys, sent: sent, data: pick(srv, keys) };
  }

  var pushTimer = 0, inflight = null, again = false, retryMs = 0;
  /** Отправить через ms (по умолчанию — склейка 0,5 с; уже назначенная отправка не откладывается). */
  function schedulePush(ms) {
    if (pushTimer && ms == null) return;
    clearTimeout(pushTimer);
    pushTimer = setTimeout(function () {
      push().catch(function () {}); // ошибка уже учтена: «нет связи», повтор назначен
    }, ms == null ? PUSH_AFTER : ms);
  }
  function push() {
    clearTimeout(pushTimer);
    pushTimer = 0;
    if (inflight) {
      again = true;
      return inflight;
    }
    var o = outgoing();
    if (!o) return Promise.resolve();
    var done = function () {
      inflight = null;
      render();
      if (again) {
        again = false;
        schedulePush(0);
      }
    };
    inflight = call("push", { data: o.data }).then(
      function (j) {
        online();
        retryMs = 0;
        absorb(j, o.sent, true);
        done();
      },
      function (e) {
        offline(e);
        if (S.net === "offline") {
          // сервер недоступен: читаем дальше, отправим позже (и сразу, когда вернётся связь)
          retryMs = Math.min(30000, (retryMs || 1000) * 2);
          schedulePush(retryMs);
        }
        done();
        throw e;
      },
    );
    return inflight;
  }
  /** Отправить сейчас всё неотправленное; промис — когда сервер принял. */
  function pushNow() {
    flushSite();
    var wait = inflight ? inflight.catch(function () {}) : Promise.resolve();
    return wait.then(push);
  }
  /** Уход со страницы: неотправленное — одним запросом, который переживёт закрытие. */
  function pushLast() {
    flushSite();
    saveState(true);
    var o = outgoing();
    if (!o) return;
    var b = body("push", { data: o.data });
    if (b.length > 60000) return; // keepalive не пропустит больше 64 КБ; уйдёт при следующем открытии
    try {
      fetchy(API, { method: "POST", headers: { "Content-Type": "application/json" }, body: b, keepalive: true }).catch(function () {});
    } catch (e) {}
    // known не трогаем: ответа может не быть, тогда это уйдёт ещё раз (повтор ничего не портит)
  }

  // перехват записи в localStorage: любое изменение прогресса — на сервер через ~0,5 с
  function touched(k) {
    if (SETTINGS.indexOf(k) > -1) {
      var setAt = obj(getJson(K.setAt, {}));
      setAt[k] = Date.now();
      put(K.setAt, JSON.stringify(setAt));
    }
    if (k === "vnProgress") aheadCheck();
    schedulePush();
  }
  proto.setItem = function (k, v) {
    var mine = this === ls && WATCH[k];
    var old = mine ? rawGet.call(this, k) : null;
    var r = rawSet.apply(this, arguments);
    if (mine && old !== String(v)) touched(k);
    return r;
  };
  proto.removeItem = function (k) {
    var mine = this === ls && WATCH[k];
    var old = mine ? rawGet.call(this, k) : null;
    var r = rawRemove.apply(this, arguments);
    if (mine && old !== null) touched(k);
    return r;
  };
  proto.clear = function () {
    var r = rawClear.apply(this, arguments);
    if (this === ls) put(K.dev, dev);
    return r;
  };
  window.addEventListener("storage", function (e) {
    if (e.storageArea !== ls || !e.isTrusted) return;
    // другая вкладка этого же браузера
    if (WATCH[e.key]) schedulePush();
    else if (e.key === K.state) {
      // она уже говорила с сервером: то, что сервер знает, верно и для нас
      var st = obj(getJson(K.state, {}));
      if (st.e && st.e === S.epoch) {
        Object.assign(known, obj(st.k));
        S.rev = Math.max(S.rev, num(st.r));
      }
    }
  });

  // ------------------------------------------- приём чужих изменений --

  var es = null, pollTimer = 0;
  function visible() {
    return document.visibilityState !== "hidden";
  }
  /** SSE: сервер сам присылает изменения. Скрытая вкладка соединение не держит
      (у браузера всего ~6 соединений на адрес), при возврате — сразу сверка. */
  function openStream() {
    if (es || !visible()) return;
    if (!window.EventSource) return startPoll();
    try {
      es = new EventSource(STREAM + "?dev=" + dev + "&epoch=" + encodeURIComponent(S.epoch || "") + "&since=" + S.rev);
    } catch (e) {
      es = null;
      return startPoll();
    }
    es.onopen = function () {
      S.live = true;
      stopPoll();
      online();
      schedulePush(0);
      render();
    };
    es.onmessage = function (ev) {
      var j;
      try {
        j = JSON.parse(ev.data);
      } catch (e) {
        return;
      }
      S.live = true;
      online();
      absorb(j, null, true);
      render();
    };
    es.onerror = function () {
      // EventSource переподключится сам (через 2 с); пока — опрос
      S.live = false;
      startPoll();
      render();
    };
  }
  function closeStream() {
    if (es) es.close();
    es = null;
    S.live = false;
  }
  function startPoll() {
    if (!pollTimer) pollTimer = setInterval(pollOnce, POLL_EVERY);
  }
  function stopPoll() {
    clearInterval(pollTimer);
    pollTimer = 0;
  }
  var polling = false;
  function pollOnce() {
    if (polling || !visible()) return;
    polling = true;
    request(query())
      .then(function (j) {
        online();
        absorb(j, null, true);
        // браузер мог окончательно закрыть SSE (сервер перезапускали): открыть заново
        if (es && es.readyState === 2) {
          closeStream();
          openStream();
        }
        render();
      })
      .catch(offline)
      .then(function () {
        polling = false;
      });
  }

  // ------------------------------- «продолжить с» (когда зеркало выключено) --

  function devName(id) {
    for (var i = 0; i < S.devices.length; i++) if (S.devices[i].dev === id) return S.devices[i].name || "другое устройство";
    return "другое устройство";
  }

  /** Другое устройство сдвинуло место в истории. «Продолжить с» уже обновлено
      (это просто прогресс). С зеркалом экран и так повторяет другое устройство;
      без него открытая история сама не перелистывается, сверху — плашка. */
  function remoteMoved(j, before, changed) {
    if (mirrorOn()) return;
    if (changed.some(function (k) {
      return SETTINGS.indexOf(k) > -1;
    }))
      toast("Настройки изменены на другом устройстве: здесь они применятся при следующем открытии страницы", 6000);
    var by = obj(j.by), pos = obj(obj(obj(j.data).progress).pos), best = null;
    Object.keys(by).forEach(function (id) {
      var p = pos[id];
      if (by[id] === dev || !p || !p.hash) return;
      if (!best || num(p.ts) > num(best.p.ts)) best = { id: id, p: p, who: by[id] };
    });
    if (!best) return;
    var cur = window.currentStory;
    if (!cur || !cur.id) return; // здесь сейчас не читают
    var mine = obj(obj(obj(before.progress).pos)[best.id]);
    if (best.id === cur.id && num(best.p.done) > num(mine.done)) showAhead(best);
  }

  function openPlace(t, cur) {
    var C = window.Catalog;
    if (!C || !C.storyUrl) return;
    var url = C.storyUrl(t.p.hash, true);
    if (cur && cur.id === t.id) {
      // та же история: штатное «продолжить» сайта, без перезагрузки страницы
      try {
        history.replaceState(history.state, "", url);
        window.dispatchEvent(new Event("storyroute"));
        return;
      } catch (e) {}
    }
    location.assign(url);
  }

  // плашка «другое устройство дальше в этой истории» (без «Следовать»)
  var bar = null, ahead = null;
  function showAhead(t) {
    ahead = t;
    renderBar();
  }
  function hideAhead() {
    ahead = null;
    renderBar();
  }
  /** Здесь дочитали до того же места (или ушли из истории) — плашка не нужна. */
  function aheadCheck() {
    if (!ahead) return;
    var cur = window.currentStory, p = obj(obj(obj(getJson("vnProgress", {})).pos)[ahead.id]);
    if (!cur || cur.id !== ahead.id || num(p.done) >= num(ahead.p.done)) hideAhead();
  }

  // ============================================================ зеркало --
  // Одно и то же окно на всех устройствах (как в claude.ai). Экран ведёт то
  // устройство, где было последнее действие пользователя (касание, клик, клавиша,
  // колесо); только оно отправляет своё состояние (op "view", склейка ~100 мс).
  // Остальные повторяют: адрес, реплику, RU/EN, фон, VN/текст, прокрутку. Чужое
  // состояние, применённое здесь, обратно не уходит: ведомое устройство молчит,
  // пока его самого не коснутся. Одновременные действия: побеждает то, что пришло
  // на сервер последним (seq). Звук играет только на ведущем.

  var VIEW_EVERY = 100; // склейка отправки состояния экрана
  var VIEW_TICK = 50; // как часто сверяться с экраном
  var OURS = "#ru-ui,#ark-sync-modal,#ark-sync-bar,#ark-sync-toast,#ru-tip";
  var M = {
    active: true, // ведёт ли это устройство
    by: null, // кто ведёт
    seq: 0, // последнее учтённое состояние с сервера
    mySeq: 0, // последнее отправленное отсюда
    inflight: 0,
    queued: null,
    sig: "",
    href: "",
    timer: 0,
    dirty: false,
    pending: null, // применяется, когда страница/история будет готова
    anchor: null,
    anchorSig: "",
    token: 0,
    regenSeq: -1,
    startView: null,
    sent: 0,
    applied: 0,
  };
  function mirrorOn() {
    return get(K.mirror) !== "0";
  }
  function soundHere() {
    return !mirrorOn() || get(K.solo) === "0" || M.active;
  }

  // --- звук только там, где было последнее действие: общий регулятор громкости
  // WebAudio (читалка ведёт звук через свой AudioContext) и muted у <audio>/<video>
  var masters = [], media = new Set();
  var mutedDesc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "muted");
  function track(el) {
    if (!el || media.has(el)) return;
    if (!("__arkWant" in el)) el.__arkWant = mutedDesc.get.call(el);
    media.add(el);
    if (media.size > 300)
      media.forEach(function (x) {
        if (!x.isConnected && x.paused) media.delete(x);
      });
  }
  if (mutedDesc && mutedDesc.get && mutedDesc.set) {
    Object.defineProperty(HTMLMediaElement.prototype, "muted", {
      configurable: true,
      enumerable: mutedDesc.enumerable,
      get: function () {
        return "__arkWant" in this ? this.__arkWant : mutedDesc.get.call(this);
      },
      set: function (v) {
        track(this);
        this.__arkWant = !!v;
        mutedDesc.set.call(this, !!v || !soundHere());
      },
    });
    var origPlay = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function () {
      track(this);
      if (!soundHere()) mutedDesc.set.call(this, true);
      return origPlay.apply(this, arguments);
    };
  }
  ["AudioContext", "webkitAudioContext"].forEach(function (name) {
    var C = window[name];
    if (typeof C !== "function" || !window.Reflect || C.__arkWrapped) return;
    var dd = null;
    for (var pr = C.prototype; pr && !dd; pr = Object.getPrototypeOf(pr)) dd = Object.getOwnPropertyDescriptor(pr, "destination");
    if (!dd || !dd.get) return;
    var W = function () {
      var ctx = Reflect.construct(C, arguments, W);
      try {
        var g = ctx.createGain();
        g.connect(dd.get.call(ctx));
        g.gain.value = soundHere() ? 1 : 0;
        Object.defineProperty(ctx, "destination", { value: g, configurable: true });
        masters.push(g);
      } catch (e) {}
      return ctx;
    };
    W.prototype = C.prototype;
    W.__arkWrapped = true;
    try {
      Object.setPrototypeOf(W, C);
    } catch (e) {}
    window[name] = W;
  });
  function applySound() {
    var on = soundHere();
    masters.forEach(function (g) {
      try {
        g.gain.value = on ? 1 : 0;
      } catch (e) {}
    });
    media.forEach(function (el) {
      try {
        mutedDesc.set.call(el, !on || !!el.__arkWant);
      } catch (e) {}
    });
  }

  // --- что на экране
  function vn() {
    return window.VN;
  }
  function onStory() {
    var c = window.currentStory, V = vn();
    return !!(c && c.id && V && V.timeline && V.timeline.length);
  }
  function isHidden(e) {
    return !!(e && e.el && e.el.classList && e.el.classList.contains("hidden"));
  }
  /** Выбранные варианты до реплики, как picksBefore в vn.js (место — счёт реплик по пути). */
  function picksAt(step) {
    var tl = vn().timeline, out = [], asks = [], i, e;
    for (i = 0; i < step && i < tl.length; i++) {
      e = tl[i];
      if (e.kind !== "decision" || !e.el || isHidden(e)) continue;
      var at = (e.options || []).findIndex(function (o) {
        return o.ref && o.ref.classList && o.ref.classList.contains("selected");
      });
      out.push(at < 0 ? 0 : at);
      asks.push((e.options || []).length);
    }
    for (i = Math.max(step, 0); i < tl.length; i++) {
      e = tl[i];
      if (e.kind !== "decision" || !e.el || isHidden(e)) continue;
      var took = parseInt(e.el.getAttribute("data-vn-chosen"), 10);
      if (!(e.options || [])[took]) break;
      out.push(took);
      asks.push((e.options || []).length);
    }
    return { picks: out.join(","), asks: asks.join(",") };
  }
  function doneAt(step) {
    var tl = vn().timeline, n = 0;
    for (var i = 0; i <= step && i < tl.length; i++) if (tl[i].step) n++;
    return n;
  }
  function nextStepAfter(i) {
    var tl = vn().timeline;
    for (var j = i + 1; j < tl.length; j++) if (tl[j].step && !isHidden(tl[j])) return j;
    return -1;
  }
  function canonUrl(u) {
    try {
      var x = new URL(u, location.href);
      ["resume", "line", "picks", "handoff", "pos"].forEach(function (k) {
        x.searchParams.delete(k);
      });
      return x.pathname.replace(/\/index\.html$/, "/") + x.search + x.hash.replace(/&resume\b/, "");
    } catch (e) {
      return String(u);
    }
  }

  // --- прокрутка: по элементу у верхней трети экрана и доле внутри него
  // (экраны разные: пиксели не годятся). Путь к элементу — от <body>, а
  // прокручивается тот контейнер, в котором элемент лежит на этом устройстве:
  // на ПК список главы листается в своём блоке, на телефоне — вся страница.
  // Запасной вариант — доля всей прокрутки.
  function rootScroller() {
    return document.scrollingElement || document.documentElement;
  }
  function scroller() {
    var vs = document.getElementById("vnScroll");
    if (vs && document.body.classList.contains("vn-scroll")) return vs;
    return rootScroller();
  }
  function isRootScroller(sc) {
    return sc === document.scrollingElement || sc === document.documentElement || sc === document.body || sc === document;
  }
  function frameOf(sc) {
    return isRootScroller(sc) ? { top: 0, left: 0, width: innerWidth, height: innerHeight } : sc.getBoundingClientRect();
  }
  function scrollParent(el) {
    for (var p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      var oy = getComputedStyle(p).overflowY;
      if ((oy === "auto" || oy === "scroll" || oy === "overlay") && p.scrollHeight > p.clientHeight + 1) return p;
    }
    return rootScroller();
  }
  function pathOf(el) {
    var p = [];
    while (el && el !== document.body) {
      var par = el.parentElement;
      if (!par) return null;
      p.unshift(Array.prototype.indexOf.call(par.children, el));
      el = par;
    }
    return el === document.body ? p.join(".") : null;
  }
  function byPath(path) {
    var el = document.body;
    String(path)
      .split(".")
      .forEach(function (i) {
        el = el && el.children[+i];
      });
    return el || null;
  }
  function pinned(el) {
    for (; el && el !== document.body; el = el.parentElement) {
      var p = getComputedStyle(el).position;
      if (p === "fixed" || p === "sticky") return true;
    }
    return false;
  }
  function anchorOf(sc) {
    var root = isRootScroller(sc), fr = frameOf(sc), max = sc.scrollHeight - sc.clientHeight;
    var a = { f: max > 0 ? Math.round((sc.scrollTop / max) * 1e4) / 1e4 : 0 };
    var y = fr.top + fr.height * 0.3, xs = [0.5, 0.25, 0.75];
    for (var k = 0; k < xs.length; k++) {
      var list = document.elementsFromPoint(fr.left + fr.width * xs[k], y) || [];
      for (var i = 0; i < list.length; i++) {
        var el = list[i];
        if (el === document.body || el === document.documentElement || el === sc) continue;
        if ((!root && !sc.contains(el)) || (el.closest && el.closest(OURS))) continue;
        // закреплённое (шапка, меню) — не содержимое; внутри прокручиваемого блока — можно
        if (root ? pinned(el) : pinned(el) && !sc.contains(el)) continue;
        var r = el.getBoundingClientRect();
        if (r.height < 1) continue;
        var p = pathOf(el);
        if (!p) continue;
        a.p = p;
        a.t = el.tagName;
        a.r = Math.round(((y - r.top) / r.height) * 1e4) / 1e4;
        return a;
      }
    }
    return a;
  }
  /** true — нашёлся тот же элемент; false — только доля прокрутки. */
  function applyAnchor(a) {
    if (!a) return false;
    var el = a.p ? byPath(a.p) : null;
    if (el && el.tagName === a.t && el.getBoundingClientRect().height > 0) {
      var sc = scrollParent(el), fr = frameOf(sc), r = el.getBoundingClientRect();
      var delta = r.top + a.r * r.height - (fr.top + fr.height * 0.3);
      if (Math.abs(delta) >= 1) sc.scrollTop += delta;
      return true;
    }
    var s2 = scroller(), max = s2.scrollHeight - s2.clientHeight;
    if (max > 0) s2.scrollTop = a.f * max;
    return false;
  }

  function viewNow() {
    var R = window.__ruOverlay, v = { url: hereUrl() };
    if (R && R.ru) v.mode = R.mode;
    v.bg = document.documentElement.getAttribute("data-ru-vnbg") || null;
    if (onStory()) {
      var c = window.currentStory, V = vn(), sc = document.body.classList.contains("vn-scroll");
      v.story = { id: c.id, hash: c.hash, reading: sc ? "scroll" : "stage" };
      if (sc) v.story.scroll = M.anchor;
      else if (V.stepIndex >= 0) {
        var pk = picksAt(V.stepIndex);
        v.story.step = V.stepIndex;
        v.story.done = doneAt(V.stepIndex);
        v.story.picks = pk.picks;
        v.story.asks = pk.asks;
      }
    } else v.scroll = M.anchor;
    return v;
  }
  /** Дешёвый отпечаток экрана: проверяется каждые 50 мс. */
  function viewSig() {
    var R = window.__ruOverlay, V = vn(), c = window.currentStory;
    if (location.href !== M.href) {
      M.href = location.href;
      M.anchor = null; // другая страница: прежняя прокрутка не про неё
      M.anchorSig = "";
    }
    return [
      location.href,
      R && R.mode,
      document.documentElement.getAttribute("data-ru-vnbg"),
      c && c.id,
      V && V.timeline && V.timeline.length,
      document.body.classList.contains("vn-scroll") ? 1 : 0,
      V && V.stepIndex,
      M.anchorSig,
    ].join("|");
  }

  // --- отправка (только ведущее устройство)
  function viewTick() {
    // до готовности страницы не отправляем: кто ведёт, решается в mirrorReady
    if (!mirrorOn() || !document.body || !M.ready) return;
    tryPending();
    if (!M.active) return;
    // ссылку уже нажали и второй экран туда ушёл, а сайт здесь ещё не сменил адрес:
    // старый адрес не отправлять, иначе второй экран дёрнется назад
    if (M.leaving) {
      if (canonUrl(location.href) === M.leaving.from && Date.now() < M.leaving.until) return;
      M.leaving = null;
    }
    var s = viewSig();
    if (s === M.sig) return;
    M.sig = s;
    queueView();
  }
  function queueView() {
    if (M.timer) {
      M.dirty = true;
      return;
    }
    sendView();
    M.timer = setTimeout(function () {
      M.timer = 0;
      if (M.dirty) {
        M.dirty = false;
        queueView();
      }
    }, VIEW_EVERY);
  }
  function sendView(v, keepalive) {
    v = v || viewNow();
    M.inflight++;
    M.sent++;
    var done = function () {
      M.inflight--;
      if (!M.inflight && M.queued) {
        var q = M.queued;
        M.queued = null;
        gotView(q, true);
      }
    };
    M.sentAt = Date.now();
    (M.log = M.log || []).push("s" + M.sentAt + " " + (v.url || ""));
    if (M.log.length > 20) M.log.shift();
    try {
      fetchy(API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        keepalive: !!keepalive,
        body: JSON.stringify({ op: "view", dev: dev, name: myName(), mobile: mobile, view: v }),
      })
        .then(function (r) {
          return r.json();
        })
        .then(function (j) {
          if (j && j.seq) {
            M.mySeq = Math.max(M.mySeq, j.seq);
            M.seq = Math.max(M.seq, j.seq);
            M.by = dev;
          }
        })
        .catch(function () {})
        .then(done);
    } catch (e) {
      done();
    }
  }

  // --- приём
  function deviceOnline(id) {
    for (var i = 0; i < S.devices.length; i++) if (S.devices[i].dev === id) return !!S.devices[i].online;
    return false;
  }
  function fresh(v) {
    return deviceOnline(v.by) || Date.now() + skew - num(v.at) < 15000;
  }
  function gotView(v, live) {
    if (!v || !v.seq) return;
    if (v.by === dev) {
      M.seq = Math.max(M.seq, v.seq);
      return;
    }
    if (v.seq <= M.seq) return;
    if (!live) {
      M.startView = v; // разберёмся, когда страница будет готова
      return;
    }
    // своё действие ещё в пути: кто последний, скажет сервер (seq)
    if (M.inflight || M.dirty) {
      if (!M.queued || v.seq > M.queued.seq) M.queued = v;
      return;
    }
    if (v.seq <= M.mySeq) return;
    M.recvAt = Date.now();
    (M.log = M.log || []).push("r" + M.recvAt + " " + (v && v.url) + " #" + (v && v.seq));
    if (M.log.length > 20) M.log.shift();
    M.seq = v.seq;
    M.by = v.by;
    if (!mirrorOn()) return;
    if (M.active) {
      M.active = false;
      applySound();
    }
    M.sig = ""; // когда управление вернётся сюда, отправить экран заново
    hideAhead();
    applyView(v);
  }

  /** Какая HTML-оболочка у адреса (как page_html в arkoffline.py). */
  function shellOf(path) {
    if (/^\/comics\/[^/.]+\/\d+\/?$/.test(path)) return "comic";
    if (
      path.indexOf("story.html") > -1 ||
      (/^\/[^/.]+\/[^/.]+\/[^/.]+\/?$/.test(path) &&
        !/^\/[^/.]+\/[^/.]+\/(art|music|cutscenes|operators|extras|terminal|guide|combat|cast)\/?$/.test(path) &&
        !/^\/operators\/[^/.]+\/(records|files|modules|voices|skins|appears|talks)\/?$/.test(path))
    )
      return "story";
    return "index";
  }
  function navigate(v, url) {
    var to;
    try {
      to = new URL(url, location.href);
    } catch (e) {
      return false;
    }
    if (to.origin === location.origin && shellOf(to.pathname) === "index" && shellOf(location.pathname) === "index") {
      // библиотека, каталог, досье — одна страница сайта: его же роутер, без перезагрузки
      try {
        var t1 = Date.now();
        history.pushState({ lib: 1, pushed: true }, "", to.pathname + to.search + to.hash);
        window.dispatchEvent(new PopStateEvent("popstate", { state: history.state }));
        (M.log = M.log || []).push("n" + t1 + " " + (Date.now() - t1) + "мс " + location.href);
        if (v.scroll) M.pending = { v: v, until: Date.now() + 3000, hits: 0 };
        return true;
      } catch (e) {}
    }
    try {
      if (sessionStorage.getItem(K.navSeq) === String(v.seq)) return false; // уже переходили: без петель
      sessionStorage.setItem(K.navSeq, String(v.seq));
    } catch (e) {}
    location.assign(url);
    return true;
  }
  function routeStory(hash) {
    try {
      history.replaceState(history.state, "", Catalog.storyUrl(hash, true));
      window.dispatchEvent(new Event("storyroute"));
    } catch (e) {}
  }
  /** Место в истории — в прогресс этого устройства, чтобы история открылась на нём. */
  function writePlace(s) {
    if (!s || !s.id || !s.hash || s.step == null) return;
    var info = { hash: s.hash, step: s.step, done: s.done, picks: s.picks || "", asks: s.asks || "" };
    try {
      if (window.Progress && Progress.note) {
        Progress.note(s.id, info);
        Progress.flush();
        return;
      }
    } catch (e) {}
    var prog = obj(getJson("vnProgress", {}));
    prog.pos = obj(prog.pos);
    var was = obj(prog.pos[s.id]), p = Object.assign({}, was, info, { ts: Date.now() });
    p.reach = Math.max(furthest(was), num(s.done));
    prog.pos[s.id] = p;
    prog.last = s.id;
    try {
      ls.setItem("vnProgress", JSON.stringify(prog));
    } catch (e) {}
  }

  function applyView(v) {
    M.applied++;
    M.token++;
    var R = window.__ruOverlay, V = vn();
    if (v.bg && R && R.setBg) R.setBg(v.bg);
    var oldTl = V && V.timeline;
    if (v.mode && R && R.ru && R.mode !== v.mode) {
      var regen = (R.mode === "en") !== (v.mode === "en");
      R.setMode(v.mode);
      if (regen) {
        // история перечитывается в другом языке: дальше — когда она будет готова
        M.pending = { v: v, until: Date.now() + 8000, waitNew: oldTl };
        return;
      }
    }
    var s = v.story;
    if (s) {
      if (onStory() && window.currentStory.id === s.id) {
        M.pending = null;
        return applyStory(s, v);
      }
      if (window.currentStory && window.currentStory.id === s.id && !(V && V.timeline && V.timeline.length)) {
        // эта история здесь ещё загружается: применим, когда будет готова
        M.pending = { v: v, until: Date.now() + 10000 };
        return;
      }
      writePlace(s);
      M.pending = { v: v, until: Date.now() + 10000, waitNew: oldTl };
      // открыта другая история: штатное «продолжить» сайта, без перезагрузки
      if (window.currentStory && window.Catalog && Catalog.storyUrl) return routeStory(s.hash);
      return navigate(v, window.Catalog && Catalog.storyUrl ? Catalog.storyUrl(s.hash, true) : v.url);
    }
    if (canonUrl(v.url) !== canonUrl(location.href)) {
      M.pending = null;
      return navigate(v, v.url);
    }
    // та же страница: прокрутка (содержимое может ещё догружаться — повторяем)
    if (v.scroll) M.pending = { v: v, until: Date.now() + 3000, hits: 0 };
    tryPending();
  }

  function tryPending() {
    var p = M.pending;
    if (!p) return;
    var now = Date.now();
    if (now > p.until) {
      M.pending = null;
      return;
    }
    if (p.after && now < p.after) return;
    var v = p.v, V = vn();
    if (v.story) {
      if (!onStory() || window.currentStory.id !== v.story.id) return;
      if (p.waitNew && V.timeline === p.waitNew) return; // история ещё перестраивается
      if (V.stepIndex < 0 && !document.body.classList.contains("vn-scroll")) return;
      M.pending = null;
      applyStory(v.story, v);
      return;
    }
    if (v.scroll) {
      // повторяем, пока страница догружается: элемент должен найтись и устояться
      if (applyAnchor(v.scroll)) p.hits++;
      if (p.hits >= 4) M.pending = null;
    }
  }

  function currentDecision() {
    var V = vn(), tl = V.timeline;
    for (var i = Math.min(Math.max(V.stepIndex, num(V.cursor) - 1), tl.length - 1); i >= 0; i--)
      if (tl[i].kind === "decision" && !isHidden(tl[i])) return tl[i];
    return null;
  }

  function applyStory(s, v) {
    var V = vn(), inScroll = document.body.classList.contains("vn-scroll");
    if ((s.reading === "scroll") !== inScroll) {
      var tg = document.getElementById("vnModeToggle");
      if (tg) {
        tg.click(); // VN <-> текст, как своей кнопкой (без перезагрузки)
        M.pending = { v: v, until: Date.now() + 3000, after: Date.now() + 80 };
        return;
      }
    }
    if (s.reading === "scroll") {
      if (s.scroll) M.pending = { v: { scroll: s.scroll }, until: Date.now() + 2000, hits: 0 };
      return tryPending();
    }
    if (s.step == null) return;
    var mine = picksAt(Math.max(V.stepIndex, 0)).picks;
    if ((s.picks || "") !== mine) {
      var a = mine ? mine.split(",") : [], b = s.picks ? s.picks.split(",") : [];
      var prefix = a.every(function (x, i) {
        return b[i] === x;
      });
      // ведущее выбрало вариант там, где это устройство стоит на том же выборе
      if (V.awaitingDecision && prefix && b.length === a.length + 1) {
        var d = currentDecision(), opt = d && (d.options || [])[+b[a.length]];
        if (opt && opt.ref && typeof opt.ref.click === "function") {
          opt.ref.click();
          M.pending = { v: v, until: Date.now() + 3000, after: Date.now() + 40 };
          return;
        }
      }
      // другая ветка: история заново, с выборами ведущего (один раз на состояние)
      if (M.regenSeq !== v.seq) {
        M.regenSeq = v.seq;
        writePlace(s);
        M.pending = { v: v, until: Date.now() + 8000, waitNew: V.timeline };
        return routeStory(s.hash);
      }
    }
    seek(s.step);
  }

  /** Перейти к реплике: следующая — как обычное «дальше» (текст сразу, без
      ожидания набора), остальное — штатным переходом читалки. */
  function seek(target) {
    var V = vn(), tok = M.token;
    if (!(target >= 0)) return;
    if (V.stepIndex === target) return prefetch(target);
    if (target === nextStepAfter(V.stepIndex) && !V.awaitingDecision && !V.finished) {
      var tries = 0;
      (function nudge() {
        if (tok !== M.token) return;
        if (V.stepIndex === target) return prefetch(target);
        if (V.stepIndex > target || ++tries > 10) {
          V.jumpTo(target);
          return prefetch(target);
        }
        V.advance(); // набор текста — дописать сразу, переход — ускорить
        setTimeout(nudge, 20);
      })();
      return;
    }
    V.jumpTo(target);
    prefetch(target);
  }

  /** Картинки и звук следующих 5 реплик — заранее, чтобы «дальше» не ждало их. */
  var warmed = {};
  function prefetch(from) {
    var V = vn(), tl = V && V.timeline;
    if (!tl || !V.entryFiles) return;
    for (var i = from + 1, n = 0; i < tl.length && n < 5; i++) {
      var e = tl[i];
      if (isHidden(e)) continue;
      if (e.step) n++;
      if (e.kind === "sound" && e.audio && e.audio.preload !== "auto") e.audio.preload = "auto";
      var lists = [];
      try {
        lists = V.entryFiles(e) || [];
      } catch (x) {}
      lists.forEach(function (list) {
        var u = list && list[0];
        if (!u || warmed[u]) return;
        warmed[u] = 1;
        if (/\.(png|jpe?g|webp|gif|avif)(\?|$)/i.test(u)) {
          var img = new Image();
          img.decoding = "async";
          img.src = u;
        } else fetchy(u).catch(function () {});
      });
    }
  }

  // --- кто ведёт: последнее действие пользователя здесь
  function claim(e) {
    if (!e.isTrusted || !mirrorOn()) return;
    var t = e.target;
    if (t && t.closest && t.closest(OURS)) return;
    try {
      sessionStorage.setItem(K.claim, String(Date.now()));
    } catch (x) {}
    M.pending = null;
    M.token++;
    if (!M.active) {
      M.active = true;
      M.by = dev;
      M.sig = "";
      applySound();
    }
  }
  ["pointerdown", "keydown", "wheel", "touchstart"].forEach(function (t) {
    window.addEventListener(t, claim, { capture: true, passive: true });
  });
  // переход по ссылке: второй экран начинает переход сразу, ещё до того, как этот
  // отрисует новую страницу (тяжёлые страницы сайт рисует сотни миллисекунд)
  window.addEventListener(
    "click",
    function (e) {
      if (!e.isTrusted || !mirrorOn() || !M.ready || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      // VN <-> текст: сайт перестраивает страницу синхронно, сотни миллисекунд;
      // второй экран начинает своё переключение одновременно с этим
      var tg = e.target && e.target.closest && e.target.closest("#vnModeToggle");
      if (tg && onStory()) {
        claim(e);
        var w = viewNow();
        w.story.reading = w.story.reading === "scroll" ? "stage" : "scroll";
        ["step", "done", "picks", "asks", "scroll"].forEach(function (k) {
          delete w.story[k];
        });
        M.sig = ""; // настоящий экран уйдёт следом
        sendView(w, true);
        return;
      }
      var a = e.target && e.target.closest && e.target.closest("a[href]");
      if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download") || a.closest(OURS)) return;
      var u;
      try {
        u = new URL(a.href, location.href);
      } catch (x) {
        return;
      }
      // только страницы сайта (не картинки и файлы) и только другие
      if (u.origin !== location.origin || /\.(?!html?$)[a-z0-9]{2,5}$/i.test(u.pathname)) return;
      if (canonUrl(u.href) === canonUrl(location.href)) return;
      claim(e);
      var v = viewNow();
      v.url = u.pathname + u.search + u.hash;
      delete v.story;
      delete v.scroll;
      M.sig = ""; // настоящий экран уйдёт следом, когда сайт его покажет
      M.leaving = { from: canonUrl(location.href), until: Date.now() + 2000 };
      sendView(v, true);
    },
    true,
  );
  // режим перевода сменили здесь: отправить сразу (EN <-> RU перестраивает историю)
  window.addEventListener("arkrumode", function () {
    if (!M.ready || !M.active || !mirrorOn()) return;
    M.sig = "";
    sendView(viewNow(), true);
  });
  // сайт сменил адрес сам (свой роутер): отправить сразу, не ждать проверки раз в 50 мс
  ["pushState", "replaceState"].forEach(function (fn) {
    var orig = history[fn];
    if (typeof orig !== "function") return;
    history[fn] = function () {
      var r = orig.apply(this, arguments);
      try {
        if (M.active && mirrorOn() && document.body) viewTick();
      } catch (e) {}
      return r;
    };
  });
  window.addEventListener(
    "scroll",
    function (e) {
      if (!M.active || !mirrorOn()) return;
      var t = e.target;
      M.scrollEl = isRootScroller(t) ? rootScroller() : t;
      if (M.scrollTimer) return;
      M.scrollTimer = setTimeout(function () {
        M.scrollTimer = 0;
        M.anchor = anchorOf(M.scrollEl || scroller());
        M.anchorSig = canon(M.anchor);
      }, 50);
    },
    true,
  );

  /** Страница готова: кто ведёт и что показать (состояние пришло при открытии). */
  function mirrorReady() {
    var v = M.startView, claimAt = 0;
    M.startView = null;
    try {
      claimAt = num(sessionStorage.getItem(K.claim));
    } catch (e) {}
    if (!mirrorOn() || !v || Date.now() - claimAt < 8000 || !fresh(v)) {
      if (v) M.seq = Math.max(M.seq, v.seq);
      M.active = true;
    } else {
      M.active = true; // gotView сделает ведомым
      gotView(v, true);
    }
    M.ready = true;
    applySound();
    setInterval(viewTick, VIEW_TICK);
  }

  // ---------------------------------------------------------- старт --

  (function start() {
    if (/[?&](handoff|pos)=/.test(location.search)) {
      try {
        history.replaceState(history.state, "", hereUrl());
      } catch (e) {}
    }
    var t0 = Date.now(), first = xhr("GET", query()), t1 = Date.now();
    if (!first || !first.ok) {
      S.net = "offline";
      return;
    }
    noteClock(first.now, t0, t1);
    S.net = "ok";
    S.lastOk = Date.now();
    absorb(first, null, false);
  })();

  // ------------------------------------------------------------ экран --

  var CSS =
    "#ark-sync-bar{position:fixed;left:8px;right:8px;top:10px;margin:0 auto;width:max-content;z-index:2147483000;display:flex;flex-wrap:wrap;" +
    "align-items:center;gap:8px 10px;box-sizing:border-box;max-width:min(640px,calc(100vw - 16px));padding:7px 8px 7px 14px;background:rgba(16,16,18,.96);border:1px solid rgba(255,255,255,.14);" +
    "border-left:2px solid #ffd020;box-shadow:0 8px 28px rgba(0,0,0,.55);color:#ececea;font:13px/1.35 'Inter','Segoe UI',Roboto,Arial,sans-serif}" +
    "#ark-sync-bar span{flex:1 1 200px;min-width:0}#ark-sync-bar small{display:block;color:#8d8d88;font-size:11px;margin-top:1px}" +
    "#ark-sync-bar button,#ark-sync-modal button{flex:none;height:28px;padding:0 12px;border:1px solid rgba(255,255,255,.22);background:none;color:#ececea;" +
    "font:600 12px/1 'Inter','Segoe UI',Roboto,Arial,sans-serif;cursor:pointer}" +
    "#ark-sync-bar button.main,#ark-sync-modal button.main{border-color:#ffd020;background:#ffd020;color:#111}" +
    "#ark-sync-bar button.x{width:28px;padding:0;border-color:transparent;color:#8d8d88;font-size:16px}" +
    "#ark-sync-modal{position:fixed;inset:0;z-index:2147483001;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.62)}" +
    "#ark-sync-modal>div{box-sizing:border-box;width:min(380px,calc(100vw - 24px));max-height:calc(100vh - 24px);overflow:auto;padding:18px;" +
    "background:#141416;border:1px solid rgba(255,255,255,.14);color:#ececea;font:13px/1.45 'Inter','Segoe UI',Roboto,Arial,sans-serif;text-align:center}" +
    "#ark-sync-modal h3{margin:0 0 12px;font-size:15px;font-weight:600}" +
    "#ark-sync-modal .qr{width:min(260px,70vw);margin:0 auto 12px;background:#fff}#ark-sync-modal .qr svg{display:block;width:100%;height:auto}" +
    "#ark-sync-modal a{display:block;word-break:break-all;color:#a3a39d;font-size:11px;margin-bottom:10px}" +
    "#ark-sync-modal.big>div{width:min(520px,calc(100vw - 24px))}#ark-sync-modal.big .qr{width:min(440px,80vw,62vh)}" +
    "#ark-sync-modal a.addr{color:#ececea;font:600 17px/1.35 ui-monospace,'Cascadia Mono',Consolas,monospace;user-select:all;margin:0 0 12px}" +
    "#ark-sync-modal p{margin:0 0 12px;color:#a3a39d}#ark-sync-modal p.warn{color:#ffb35c}#ark-sync-modal .row{display:flex;gap:8px;justify-content:center}" +
    "#ark-sync-toast{position:fixed;left:50%;bottom:52px;transform:translateX(-50%);z-index:2147483002;box-sizing:border-box;max-width:calc(100vw - 24px);" +
    "padding:9px 14px;background:rgba(16,16,18,.97);border:1px solid rgba(255,255,255,.14);color:#ececea;font:13px/1.4 'Inter','Segoe UI',Roboto,Arial,sans-serif;" +
    "box-shadow:0 8px 28px rgba(0,0,0,.55);pointer-events:none}" +
    "#ru-ui li.sy-head{margin-top:4px;padding-top:10px;border-top:1px solid rgba(255,255,255,.1);cursor:default;color:#7d7d78;" +
    "font:600 10px/1.2 ui-monospace,'Cascadia Mono',Consolas,monospace;letter-spacing:.12em;white-space:normal}" +
    "#ru-ui li.sy-head:hover{background:none;color:#7d7d78}#ru-ui li.sy-head b{display:block;margin-top:5px;color:#c9c9c4;font:12px/1.35 'Inter','Segoe UI',Roboto,Arial,sans-serif;letter-spacing:0}" +
    "#ru-ui li.sy-head b.off{color:#ffb35c}" +
    "#ru-ui li.sy-off{opacity:.45;cursor:default}#ru-ui li.sy-off:hover{background:none;color:#c9c9c4}" +
    "#ru-ui li.sy-tog:after{content:'выкл';position:absolute;right:12px;top:9px;color:#7d7d78;font:600 10px/1.2 ui-monospace,Consolas,monospace}" +
    "#ru-ui li.sy-tog.cur:after{content:'вкл';color:#ffd020}#ru-ui li.sy-tog{padding-right:44px}";

  function shield(el) {
    // клики по нашим элементам не должны листать VN
    ["click", "mousedown", "mouseup", "pointerdown", "pointerup", "touchstart", "touchend", "wheel", "dblclick", "keydown"].forEach(function (t) {
      el.addEventListener(t, function (e) {
        e.stopPropagation();
      });
    });
    return el;
  }
  function host() {
    var f = document.fullscreenElement;
    return f && f !== document.documentElement ? f : document.body;
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function ago(ms) {
    var s = Math.max(0, (Date.now() + skew - ms) / 1000);
    if (s < 60) return "только что";
    if (s < 3600) return Math.round(s / 60) + " мин назад";
    if (s < 86400) return Math.round(s / 3600) + " ч назад";
    return Math.round(s / 86400) + " дн назад";
  }

  var toastEl = null, toastTimer = 0;
  function toast(text, ms) {
    if (!document.body) return;
    if (!toastEl) toastEl = el("div");
    toastEl.id = "ark-sync-toast";
    toastEl.textContent = text;
    host().appendChild(toastEl);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      if (toastEl) toastEl.remove();
    }, ms || 4000);
  }

  function renderBar() {
    if (!document.body) return;
    var cur = window.currentStory;
    if (!ahead || !cur || cur.id !== ahead.id) {
      if (bar) bar.remove();
      return;
    }
    if (!bar) {
      bar = shield(el("div"));
      bar.id = "ark-sync-bar";
    }
    bar.textContent = "";
    var p = ahead.p;
    var t = el("span", null, "На «" + devName(ahead.who) + "» дочитали дальше в этой истории");
    t.appendChild(el("small", null, "реплика " + num(p.done) + (num(p.total) ? " из " + num(p.total) : "") + " · «Продолжить» уже ведёт туда"));
    var b = el("button", "main", "Перейти");
    b.type = "button";
    b.onclick = function () {
      var tg = ahead;
      hideAhead();
      openPlace(tg, window.currentStory);
    };
    var x = el("button", "x", "×");
    x.type = "button";
    x.title = "Скрыть";
    x.onclick = hideAhead;
    bar.appendChild(t);
    bar.appendChild(b);
    bar.appendChild(x);
    if (bar.parentNode !== host()) host().appendChild(bar);
  }

  // пункты в меню переключателя (внизу справа)
  var menu = null;
  function item(text, sub, fn, keepOpen) {
    var li = el("li", "sy", text);
    if (sub) li.appendChild(el("small", null, sub));
    if (fn)
      li.addEventListener("click", function () {
        var ui = document.getElementById("ru-ui");
        if (ui && !keepOpen) ui.classList.remove("open");
        fn();
      });
    return li;
  }
  function status() {
    var o = outgoing(), n = o ? o.keys.length : 0;
    if (S.net === "offline" || S.net === "wait")
      return { off: true, text: "Нет связи с компьютером. Чтение сохраняется здесь" + (n ? " (не отправлено: " + n + ")" : "") + " и отправится само, когда связь вернётся" };
    if (S.net === "error") return { off: true, text: "Сервер не принял изменения: " + S.err };
    var others = S.devices.filter(function (d) {
      return d.dev !== dev && d.online;
    }).map(function (d) {
      return d.name;
    });
    return {
      text:
        (n || inflight ? "Отправляю…" : "Всё синхронизировано") +
        (others.length ? " · на связи: " + others.join(", ") : "") +
        (S.live ? "" : " · без живого канала, опрос раз в 3 с"),
    };
  }
  function renderMenu() {
    if (!menu) return;
    Array.from(menu.querySelectorAll("li.sy,li.sy-head")).forEach(function (li) {
      li.remove();
    });
    var head = el("li", "sy-head sy", "ОБЩИЙ ПРОГРЕСС");
    var st = status();
    head.appendChild(el("b", st.off ? "off" : null, st.text));
    menu.appendChild(head);
    var mir = item(
      "Зеркало",
      !mirrorOn()
        ? "выкл: общий только прогресс"
        : M.active
          ? "экран ведёт это устройство, другие повторяют"
          : "повторяет «" + devName(M.by) + "»: страница, реплика, режим, прокрутка",
      function () {
        if (mirrorOn()) {
          put(K.mirror, "0");
          M.pending = null;
        } else {
          put(K.mirror, null);
          M.sig = ""; // включили здесь — значит, здесь и ведут
        }
        M.active = true;
        applySound();
        renderMenu();
      },
      true,
    );
    mir.className = "sy sy-tog" + (mirrorOn() ? " cur" : "");
    menu.appendChild(mir);
    if (mirrorOn()) {
      var solo = item(
        "Звук только на активном устройстве",
        get(K.solo) === "0" ? "звук играет везде" : "там, где было последнее действие" + (soundHere() ? " (сейчас здесь)" : ""),
        function () {
          put(K.solo, get(K.solo) === "0" ? null : "0");
          applySound();
          renderMenu();
        },
        true,
      );
      solo.className = "sy sy-tog" + (get(K.solo) !== "0" ? " cur" : "");
      menu.appendChild(solo);
    }
    menu.appendChild(item(mobile ? "Открыть на другом устройстве (QR)" : "Открыть на телефоне (QR)", "та же страница и та же реплика", showQr));
    menu.appendChild(item("Это устройство: " + myName(), "переименовать", rename));
    menu.appendChild(item("Сохранить прогресс в файл", "экспорт, на всякий случай", exportFile));
    menu.appendChild(item("Загрузить прогресс из файла", "добавляется к текущему, ничего не стирает", importFile));
  }
  function render() {
    if (!document.body) return;
    renderBar();
    if (menu && menu.parentNode && menu.parentNode.classList && menu.parentNode.classList.contains("open")) renderMenu();
  }

  function rename() {
    var n = window.prompt("Имя этого устройства (видно на других устройствах):", myName());
    if (n == null) return;
    n = n.trim().slice(0, 40);
    if (!n) return;
    put(K.name, n);
    call("rename", { name: n })
      .then(function (j) {
        absorb(j, null, true);
      })
      .catch(function () {});
    renderMenu();
  }

  // ----------------------------------------------------------- QR-код --

  var qr = { box: null, node: null };
  function loadQrLib() {
    if (window.qrcode) return Promise.resolve();
    return new Promise(function (ok, fail) {
      var s = document.createElement("script");
      s.src = "/__ru/qrcode.js"; // своя копия: без интернета и без файлов сайта
      s.onload = ok;
      s.onerror = fail;
      document.head.appendChild(s);
    });
  }
  function modal(title) {
    closeModal();
    var m = shield(el("div"));
    m.id = "ark-sync-modal";
    var box = el("div");
    box.appendChild(el("h3", null, title));
    m.appendChild(box);
    m.addEventListener("click", function (e) {
      if (e.target === m) closeModal();
    });
    host().appendChild(m);
    qr.box = box;
    qr.node = m;
    return box;
  }
  function closeModal() {
    if (qr.node) qr.node.remove();
    qr.node = qr.box = null;
  }
  /** QR — ссылка на эту же страницу и реплику по адресу компьютера в домашней
      сети (даже если здесь открыто через localhost). Место в истории телефон
      возьмёт из общего прогресса, поэтому сначала отправляем его. */
  function showQr() {
    var cur = window.currentStory, C = window.Catalog;
    var path = cur && cur.hash && C && C.storyUrl ? C.storyUrl(cur.hash, true) : hereUrl();
    pushNow()
      .catch(function () {})
      .then(function () {
        var p = cur && obj(obj(obj(getJson("vnProgress", {})).pos)[cur.id]);
        var link = (S.lan || location.origin) + path;
        var box = modal(mobile ? "Открыть на другом устройстве" : "Открыть на телефоне");
        box.parentNode.classList.add("big");
        var pic = el("div", "qr");
        box.appendChild(pic);
        var a = el("a", "addr", link);
        a.href = link;
        box.appendChild(a);
        var what = cur && p && num(p.done) ? "«" + (cur.name || cur.id) + "», реплика " + num(p.done) : "эта же страница";
        box.appendChild(
          el("p", null, "Наведите камеру телефона на код или введите адрес вручную: откроется " + what + "." +
            (mirrorOn() ? " С зеркалом телефон дальше сам повторяет этот экран." : "")),
        );
        if (!S.lan) box.appendChild(el("p", "warn", "Адрес компьютера в домашней сети не найден: проверьте, что он подключён к роутеру."));
        else if (!S.lanOn)
          box.appendChild(el("p", "warn", "Читалка запущена без доступа из сети: телефон этот адрес не откроет. Запустите read_lan.bat (или read_ru_lan.bat)."));
        var row = el("div", "row"), close = el("button", null, "Закрыть");
        close.type = "button";
        close.onclick = closeModal;
        row.appendChild(close);
        box.appendChild(row);
        loadQrLib()
          .then(function () {
            var q = window.qrcode(0, "M");
            q.addData(link);
            q.make();
            pic.innerHTML = q.createSvgTag({ cellSize: 4, margin: 4, scalable: true });
          })
          .catch(function () {
            pic.textContent = "QR-код не загрузился — введите адрес ниже вручную.";
            pic.style.cssText = "background:none;color:#a3a39d;padding:10px";
          });
      });
  }
  document.addEventListener(
    "keydown",
    function (e) {
      if (e.key === "Escape" && qr.node) {
        closeModal();
        e.stopPropagation();
      }
    },
    true,
  );

  // ------------------------------------------------- экспорт и импорт --

  function exportFile() {
    flushSite();
    var out = { format: "arkoffline-progress-export", version: 1, exported: Date.now(), device: myName(), data: mergeData(snapshot(), {}) };
    var blob = new Blob([JSON.stringify(out, null, 1)], { type: "application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    var d = new Date(), pad = function (n) {
      return String(n).padStart(2, "0");
    };
    a.download = "arknights-progress-" + d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + ".json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    // ссылку не отзываем сразу: браузер ещё проверяет и переименовывает файл
    setTimeout(function () {
      URL.revokeObjectURL(a.href);
    }, 60000);
    var c = counts(out.data);
    toast("Сохранено: прочитано " + c.read + ", позиций " + c.pos + ", закладок " + c.marks);
  }
  function dataFromFile(o) {
    o = obj(o);
    if (o.data && typeof o.data === "object") return o.data;
    if ("read" in o || "pos" in o) return { progress: o };
    if ("progress" in o || "bookmarks" in o) return o;
    throw new Error("это не файл прогресса");
  }
  function importFile() {
    var inp = document.createElement("input");
    inp.type = "file";
    inp.accept = ".json,application/json";
    inp.onchange = function () {
      var f = inp.files && inp.files[0];
      if (!f) return;
      f.text()
        .then(function (text) {
          var d = dataFromFile(JSON.parse(text));
          flushSite();
          var before = counts(snapshot());
          notifySite(applyLocal(mergeData(snapshot(), d)));
          var after = counts(snapshot());
          var msg = "Загружено: прочитано " + before.read + " → " + after.read + ", закладок " + before.marks + " → " + after.marks;
          // целиком и отдельной операцией: сервер сделает резервную копию «до»
          var srv = shiftData(snapshot(), skew), sent = flatten(srv);
          return call("import", { data: srv }).then(
            function (j) {
              online();
              absorb(j, sent, true);
              toast(msg + ". Отправлено в общий прогресс.", 6000);
            },
            function () {
              schedulePush(5000);
              toast(msg + ". Нет связи с компьютером: в общий прогресс уйдёт, когда связь вернётся.", 7000);
            },
          );
        })
        .catch(function (e) {
          toast("Файл не подошёл: " + e.message);
        });
    };
    inp.click();
  }

  // ------------------------------------------------------------ запуск --

  var style = document.createElement("style");
  style.textContent = CSS;
  (document.head || document.documentElement).appendChild(style);

  function ready() {
    mirrorReady();
    render();
    schedulePush(300); // первое подключение этого устройства: его прогресс уходит в общий
    openStream();
    if (!es) startPoll();
  }
  if (document.body) ready();
  else document.addEventListener("DOMContentLoaded", ready);

  document.addEventListener("visibilitychange", function () {
    if (visible()) {
      pollOnce(); // что изменилось, пока вкладка была скрыта
      openStream();
      schedulePush(0);
    } else {
      pushLast();
      closeStream();
    }
  });
  window.addEventListener("pagehide", function () {
    pushLast();
    closeStream();
  });
  window.addEventListener("pageshow", function (e) {
    if (e.persisted) {
      pollOnce();
      openStream();
    }
  });
  window.addEventListener("online", function () {
    pollOnce();
    schedulePush(0);
  });
  window.addEventListener("popstate", aheadCheck);
  window.addEventListener("storyroute", aheadCheck);
  document.addEventListener("fullscreenchange", function () {
    [bar, qr.node, toastEl].forEach(function (n) {
      if (n && n.isConnected) host().appendChild(n);
    });
  });

  window.__arkSync = {
    device: function () {
      return dev;
    },
    state: S,
    mountMenu: function (ul) {
      menu = ul;
      renderMenu();
    },
    refresh: function () {
      renderMenu();
      pollOnce();
    },
    pushNow: pushNow,
    mirror: function () {
      return {
        on: mirrorOn(), active: M.active, by: M.by, seq: M.seq, sent: M.sent, applied: M.applied,
        sound: soundHere(), masters: masters.length, sentAt: M.sentAt || 0, recvAt: M.recvAt || 0, log: (M.log || []).slice(),
      };
    },
    pending: function () {
      var o = outgoing();
      return o ? o.keys.length : 0;
    },
    mergeData: mergeData,
    snapshot: snapshot,
  };
})();

(function () {
  "use strict";
  if (window.__ruOverlay) return;
  // сервер вставляет скрипт и без перевода (read.bat): тогда работает только общий прогресс
  var ME = document.currentScript;
  var RU_ON = !ME || ME.getAttribute("data-ru") !== "0";

  var MODE_KEY = "ruOverlay.mode";
  var MODES = ["hold", "hover", "below", "en"];
  var MODE_NAMES = {
    hold: "RU + оригинал при удержании",
    hover: "RU + подсказка при наведении",
    below: "RU / EN под ним",
    en: "Только EN",
  };
  var mode = "hold";
  try {
    var saved = localStorage.getItem(MODE_KEY);
    if (MODES.indexOf(saved) > -1) mode = saved;
  } catch (e) {}
  if (!RU_ON) mode = "en";

  // фон вокруг сцены VN: black — истинный чёрный (OLED), glow — размытая подсветка сайта
  var BG_KEY = "ruOverlay.vnBg";
  var BG_NAMES = { black: "чёрный", glow: "подсветка" };
  var vnBg = "black";
  try {
    if (localStorage.getItem(BG_KEY) === "glow") vnBg = "glow";
  } catch (e) {}
  document.documentElement.setAttribute("data-ru-vnbg", vnBg);

  var RU = "/__ru/";
  var origFetch = window.fetch.bind(window);
  var stats = { files: {}, tips: 0, swaps: 0, marked: 0, errors: [] };
  var api = (window.__ruOverlay = { mode: mode, stats: stats, ru: RU_ON });
  document.documentElement.setAttribute("data-ru-mode", mode);

  // ---------------------------------------------------------- словари --

  var tipMap = new Map(); // нормализованный русский текст -> английский для подсказки
  var swapMap = new Map(); // английский текст на экране -> русский (имена, метки)
  api.tipMap = tipMap;
  api.swapMap = swapMap;

  function doctor() {
    try {
      return localStorage.getItem("vnDoctorName") || "Doctor";
    } catch (e) {
      return "Doctor";
    }
  }
  var DOC = doctor();

  /** Текст так, как его покажет читалка: без тегов и служебных вставок. */
  function plain(s) {
    return String(s)
      .replace(/<[^>]*>/g, "")
      .replace(/\\n/g, "\n")
      .replace(/\{@nickname\}/gi, DOC)
      .replace(/\{@nbs\}/gi, " ")
      .replace(/\{@[a-z_]+\}/gi, "")
      .replace(/\\\s*$/, "")
      .trim();
  }
  /** Ключ сравнения: без пробелов и переводов строк (<br> в textContent их теряет). */
  function key(s) {
    return String(s).replace(/[\s ​　]+/g, "").toLowerCase();
  }

  function addTip(ru, en) {
    var r = plain(ru), e = plain(en);
    if (!r || !e || r === e) return;
    var k = key(r);
    if (k.length < 1 || tipMap.has(k)) return;
    tipMap.set(k, e);
    stats.tips++;
    // абзацы по отдельности (досье, записи), если их число совпадает
    var rl = r.split(/\n+/), el = e.split(/\n+/);
    if (rl.length > 1 && rl.length === el.length)
      for (var i = 0; i < rl.length; i++) addTip(rl[i], el[i]);
    // титры <p=1>…</> <p=2>…</> выводятся отдельными строками
    var rp = String(ru).split(/<p=\d+>/i), ep = String(en).split(/<p=\d+>/i);
    if (rp.length > 2 && rp.length === ep.length)
      for (var j = 1; j < rp.length; j++) addTip(rp[j], ep[j]);
  }
  function addSwap(en, ru, force) {
    var e = plain(en), r = plain(ru);
    if (!e || !r || e === r || e.length > 80) return;
    if (force || !swapMap.has(e)) {
      if (!swapMap.has(e)) stats.swaps++;
      swapMap.set(e, r);
    }
    addTip(r, e);
  }

  // -------------------------------------------- список переводов и имена --

  var ruFiles = null;
  var indexReady = !RU_ON ? Promise.resolve().then(function () {
    ruFiles = new Set();
    api.names = {};
  }) : origFetch(RU + "index.json", { cache: "no-store" })
    .then(function (r) {
      return r.ok ? r.json() : { files: [], names: {} };
    })
    .then(function (d) {
      ruFiles = new Set(d.files || []);
      var n = d.names || {};
      Object.keys(n).forEach(function (en) {
        addSwap(en, n[en]);
      });
      api.names = n;
      scheduleFull();
    })
    .catch(function (e) {
      ruFiles = new Set();
      api.names = {};
      stats.errors.push("index: " + e);
    });

  function relOf(url) {
    var u;
    try {
      u = new URL(String(url), document.baseURI);
    } catch (e) {
      return null;
    }
    if (u.origin !== location.origin) return null;
    var p;
    try {
      p = decodeURIComponent(u.pathname);
    } catch (e) {
      return null;
    }
    p = p.replace(/^\/+/, "");
    if (!/\.(txt|json)$/i.test(p)) return null;
    if (!/^(game\/en\/gamedata\/|json\/|lore\/)/.test(p)) return null;
    return p;
  }
  function ruUrl(rel) {
    return RU + rel.split("/").map(encodeURIComponent).join("/");
  }

  // ------------------------------------------------------- сценарии .txt --

  // утечка служебной пометки переводчика: [пометка | Имя] в начале текста
  var LEAK_TXT = /\[\s*[а-яё]+(?:\s+[а-яё]+)?\s*\|\s*[^\]\n]{1,80}\]\s*/gi;
  var ATTR = /([A-Za-z_][\w]*)\s*=\s*"((?:[^"\\]|\\.)*)"/g;
  var NAME_ATTRS = { name: 1 };

  /** «[команда(...)]остаток» с учётом кавычек внутри команды. */
  function splitCmd(line) {
    var m = /^\s*\[/.exec(line);
    if (!m) return { cmd: "", rest: line };
    var q = false;
    for (var i = m[0].length; i < line.length; i++) {
      var c = line[i];
      if (c === '"') q = !q;
      else if (c === "]" && !q) return { cmd: line.slice(0, i + 1), rest: line.slice(i + 1) };
    }
    return { cmd: line, rest: "" };
  }
  function attrs(cmd) {
    var out = [];
    var m;
    ATTR.lastIndex = 0;
    while ((m = ATTR.exec(cmd))) out.push({ k: m[1].toLowerCase(), v: m[2], at: m.index, len: m[0].length, raw: m[0] });
    return out;
  }
  function cmdName(cmd) {
    var m = /^\s*\[\s*([A-Za-z_]\w*)/.exec(cmd);
    return m ? m[1].toLowerCase() : "";
  }

  function mergeLine(en, ru) {
    if (en === ru) return en;
    var a = splitCmd(en), b = splitCmd(ru);
    if (!!a.cmd !== !!b.cmd || cmdName(a.cmd) !== cmdName(b.cmd)) return en;
    var rest = b.rest;
    if (a.rest.indexOf("|") < 0) rest = rest.replace(LEAK_TXT, "");
    var cmd = b.cmd;
    if (a.cmd !== b.cmd) {
      var ea = attrs(a.cmd), ra = attrs(b.cmd);
      if (ea.length !== ra.length) return en;
      // собираем команду заново: имена говорящих — английские (по ним ищутся
      // портреты и цвета), текстовые атрибуты — русские
      var out = "", pos = 0;
      for (var i = 0; i < ra.length; i++) {
        var e = ea[i], r = ra[i];
        if (e.k !== r.k) return en;
        out += b.cmd.slice(pos, r.at);
        pos = r.at + r.len;
        if (e.v === r.v) {
          out += r.raw;
          continue;
        }
        if (NAME_ATTRS[e.k]) {
          addSwap(e.v, r.v, true);
          out += e.raw;
          continue;
        }
        out += r.raw;
        addTip(r.v, e.v);
        if (e.v.indexOf(";") > -1) {
          var es = e.v.split(";"), rs = r.v.split(";");
          if (es.length === rs.length) for (var j = 0; j < es.length; j++) addTip(rs[j], es[j]);
          else return en; // варианты выбора не совпали по числу — безопаснее оригинал
        }
      }
      cmd = out + b.cmd.slice(pos);
    }
    if (rest !== a.rest) addTip(rest, a.rest);
    return cmd + rest;
  }

  function mergeScript(enText, ruText) {
    var crlf = enText.indexOf("\r\n") > -1;
    var el = enText.split(/\r?\n/), rl = ruText.split(/\r?\n/);
    if (el.length !== rl.length) return null;
    var out = new Array(el.length);
    for (var i = 0; i < el.length; i++) out[i] = mergeLine(el[i], rl[i]);
    return out.join(crlf ? "\r\n" : "\n");
  }

  // ------------------------------------------------------- таблицы .json --

  // поля, которые читалка использует как ключи/метки (адреса глав, ID)
  var PROTECT = {
    avgTag: 1, chatStoryId: 1, storyTxt: 1, storyCode: 1, storyGroup: 1, id: 1, key: 1,
    cat: 1, kind: 1, type: 1, actType: 1, entryType: 1, file: 1, path: 1, src: 1, url: 1, image: 1, icon: 1, slug: 1,
  };
  // утечка служебного контекста переводчика: «Файлы:value | Noir Corne | …»
  var META_PREFIX = /^[^|\n]{1,40}:[A-Za-z]{1,20} \| [^|\n]{1,80} \| /;
  var META_NOTE = /^[a-z]+:[a-z]+\s/i;

  function cleanJson(en, ru) {
    if (META_PREFIX.test(ru) && !META_PREFIX.test(en)) ru = ru.replace(META_PREFIX, "");
    if (META_NOTE.test(ru) && !META_NOTE.test(en)) {
      // «ключ:title переводится как заголовок — "Заголовок"»
      var m = /[«"]([^«»"]+)[»"]\s*$/.exec(ru);
      return m ? m[1] : en;
    }
    return ru;
  }
  function looksId(s) {
    return !/\s/.test(s) && /^[\w.\/#$@:-]+$/.test(s) && /[_\/]/.test(s);
  }
  function pick(en, ru, k) {
    ru = cleanJson(en, ru);
    if (!ru || ru === en || !ru.trim()) return en;
    if (looksId(en)) return en;
    if (PROTECT[k] || (api.names && Object.prototype.hasOwnProperty.call(api.names, en))) {
      addSwap(en, ru);
      return en;
    }
    addTip(ru, en);
    return ru;
  }
  function walk(a, b, k) {
    if (typeof a === "string") return typeof b === "string" && a !== b ? pick(a, b, k) : a;
    if (Array.isArray(a)) {
      if (!Array.isArray(b) || b.length !== a.length) return a;
      return a.map(function (x, i) {
        return walk(x, b[i], k);
      });
    }
    if (a && typeof a === "object") {
      if (!b || typeof b !== "object" || Array.isArray(b)) return a;
      var o = {};
      for (var p in a) if (Object.prototype.hasOwnProperty.call(a, p)) o[p] = p in b ? walk(a[p], b[p], p) : a[p];
      return o;
    }
    return a;
  }
  function mergeJson(enText, ruText) {
    var en = JSON.parse(enText), ru = JSON.parse(ruText);
    return JSON.stringify(walk(en, ru, ""));
  }

  // --------------------------------------------------- перехват загрузок --

  var merged = new Map(); // rel -> Promise<string|null>

  function translatedText(rel, enText) {
    if (!merged.has(rel)) {
      merged.set(
        rel,
        indexReady
          .then(function () {
            if (!ruFiles.has(rel)) return null;
            return origFetch(ruUrl(rel)).then(function (r) {
              return r.ok ? r.text() : null;
            });
          })
          .then(function (ruText) {
            if (ruText == null) {
              stats.files[rel] = "нет перевода";
              return null;
            }
            var out = /\.txt$/i.test(rel) ? mergeScript(enText, ruText) : mergeJson(enText, ruText);
            stats.files[rel] = out == null ? "не совпал с оригиналом" : "ok";
            scheduleFull();
            return out;
          })
          .catch(function (e) {
            stats.files[rel] = "ошибка: " + e;
            stats.errors.push(rel + ": " + e);
            return null;
          }),
      );
    }
    return merged.get(rel);
  }

  function translateResponse(rel, enRes) {
    if (!enRes || !enRes.ok || enRes.status !== 200) return enRes;
    return enRes
      .clone()
      .text()
      .then(function (enText) {
        return translatedText(rel, enText);
      })
      .then(function (out) {
        if (out == null) return enRes;
        var h = new Headers();
        h.set("Content-Type", enRes.headers.get("Content-Type") || "text/plain; charset=utf-8");
        var res = new Response(out, { status: 200, statusText: "OK", headers: h });
        try {
          Object.defineProperty(res, "url", { value: enRes.url });
        } catch (e) {}
        return res;
      })
      .catch(function () {
        return enRes;
      });
  }

  // перехват ставится всегда (RU_ON), а переводить ли — решается в момент запроса:
  // так режим «Только EN» включается и выключается без перезагрузки (зеркало)
  if (RU_ON) {
    window.fetch = function (input, init) {
      var url = typeof input === "string" ? input : input && input.url;
      var method = ((init && init.method) || (input && typeof input === "object" && input.method) || "GET").toUpperCase();
      var ranged = init && init.headers && (init.headers.Range || init.headers.range);
      var rel = mode !== "en" && method === "GET" && !ranged && url ? relOf(url) : null;
      var p = origFetch(input, init);
      if (!rel) return p;
      return p.then(function (res) {
        return translateResponse(rel, res);
      });
    };

    var XO = XMLHttpRequest.prototype.open, XS = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (m, u, async) {
      this.__ruRel = mode !== "en" && String(m).toUpperCase() === "GET" && async !== false ? relOf(u) : null;
      this.__ruUrl = u;
      return XO.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function (body) {
      var x = this, rel = x.__ruRel;
      if (!rel) return XS.apply(x, arguments);
      origFetch(x.__ruUrl)
        .then(function (res) {
          return translateResponse(rel, res);
        })
        .then(function (res) {
          return res.text().then(function (text) {
            var def = function (k, v) {
              Object.defineProperty(x, k, { configurable: true, get: function () { return v; } });
            };
            var parsed = text;
            if (x.responseType === "json") {
              try {
                parsed = JSON.parse(text);
              } catch (e) {
                parsed = null;
              }
            }
            def("readyState", 4);
            def("status", res.status);
            def("statusText", res.statusText);
            def("responseText", text);
            def("response", parsed);
            def("responseURL", res.url || String(x.__ruUrl));
            ["readystatechange", "load", "loadend"].forEach(function (t) {
              x.dispatchEvent(new Event(t));
            });
          });
        })
        .catch(function () {
          XS.call(x, body);
        });
    };
  }

  // ------------------------------------------------------------ стили --

  var CSS =
    "#ru-tip{position:fixed;left:0;top:0;z-index:2147483600;pointer-events:none;opacity:0;transition:opacity .12s;" +
    "max-width:min(560px,calc(100vw - 24px));box-sizing:border-box;padding:7px 11px 8px;" +
    "background:rgba(16,16,18,.97);border:1px solid rgba(255,255,255,.13);border-left:2px solid #ffd020;" +
    "box-shadow:0 8px 28px rgba(0,0,0,.55);color:#a3a39d;font:13px/1.5 'Inter','Segoe UI',Roboto,Arial,sans-serif;" +
    "letter-spacing:.01em;white-space:pre-line;text-align:left;font-style:normal;text-transform:none;font-weight:400}" +
    "#ru-tip.on{opacity:1}" +
    "#ru-tip b{display:block;margin-bottom:2px;color:#ffd020;opacity:.75;font:600 10px/1.2 ui-monospace,'Cascadia Mono',Consolas,monospace;letter-spacing:.12em}" +
    "html[data-ru-mode=hover] [data-ru-en]{cursor:help}" +
    "html[data-ru-mode=hover] #vnView [data-ru-en],html[data-ru-mode=hover] .vn-scroll-col [data-ru-en]{cursor:inherit}" +
    // оригинал при удержании: внутри того же блока, тем же шрифтом, мельче и тусклее
    ".ru-hold{display:block!important;flex-basis:100%;width:auto;margin:.3em 0 0!important;padding:0!important;" +
    "font-size:.84em!important;line-height:1.45!important;opacity:.58;white-space:pre-line;text-align:inherit;" +
    "pointer-events:none;-webkit-user-select:none;user-select:none;animation:ru-hold-in .12s ease-out}" +
    "@keyframes ru-hold-in{from{opacity:0}to{opacity:.58}}" +
    "html.ru-holding,html.ru-holding *{-webkit-user-select:none!important;user-select:none!important}" +
    "@media (hover:none){[data-ru-en]{-webkit-touch-callout:none;-webkit-user-select:none;user-select:none}}" +
    ".ru-sub{display:block;margin:.15em 0 .55em;color:rgba(200,200,195,.55);font-size:.8em;line-height:1.45;" +
    "font-style:normal;white-space:pre-line;text-shadow:none;pointer-events:none}" +
    "#vnDialogBox>.ru-sub{grid-column:2;max-width:var(--vn-measure,65ch);margin:.3em 0 0}" +
    "#vnDialogBox>.ru-sub[hidden]{display:none}" +
    "#vnDialogBox.narration>.ru-sub{grid-column:1/-1}" +
    "" +
    ".ru-scroll{overflow-y:auto!important;scrollbar-width:thin}" +
    "#ru-ui{position:fixed;right:10px;bottom:10px;z-index:55;font:12px/1.3 'Inter','Segoe UI',Roboto,Arial,sans-serif}" +
    "#ru-ui>button{display:flex;align-items:center;gap:6px;height:28px;padding:0 10px;border:1px solid rgba(255,255,255,.2);" +
    "background:rgba(16,16,18,.82);color:#ececea;font:600 11px/1 ui-monospace,'Cascadia Mono',Consolas,monospace;letter-spacing:.1em;" +
    "cursor:pointer;opacity:.6;transition:opacity .15s}" +
    "#ru-ui>button:hover,#ru-ui.open>button{opacity:1}" +
    "#ru-ui>button i{width:6px;height:6px;background:#ffd020;display:inline-block}" +
    "#ru-ui.en>button i{background:#8d8d88}" +
    "#ru-ui ul{display:none;position:absolute;right:0;bottom:34px;margin:0;padding:4px 0;list-style:none;min-width:250px;" +
    "max-height:calc(100vh - 60px);overflow-y:auto;overscroll-behavior:contain;" +
    "background:rgba(16,16,18,.98);border:1px solid rgba(255,255,255,.13);box-shadow:0 8px 28px rgba(0,0,0,.55)}" +
    "#ru-ui.open ul{display:block}" +
    "#ru-ui li{padding:8px 12px 8px 28px;color:#c9c9c4;cursor:pointer;position:relative;white-space:nowrap}" +
    "#ru-ui li:hover{background:rgba(255,255,255,.06);color:#fff}" +
    "#ru-ui li.cur{color:#fff}" +
    "#ru-ui li.cur:before{content:'';position:absolute;left:12px;top:50%;width:6px;height:6px;margin-top:-3px;background:#ffd020}" +
    "#ru-ui li.bg{display:flex;align-items:center;gap:6px;margin-top:4px;padding-top:10px;border-top:1px solid rgba(255,255,255,.1);cursor:default}" +
    "#ru-ui li.bg:hover{background:none}" +
    "#ru-ui li.bg button{padding:5px 9px;border:1px solid rgba(255,255,255,.2);background:none;color:#a3a39d;font:inherit;cursor:pointer}" +
    "#ru-ui li.bg button.on{border-color:#ffd020;color:#fff}" +
    // размытая копия сцены вокруг кадра; #vnBgWash — такая же внутри кадра, за картинкой не на весь экран.
    // Его не прячем, а красим: он закрывает собой персонажей
    "html[data-ru-vnbg=black] body.vn-active:not(.vn-scroll),html[data-ru-vnbg=black] body:not(.vn-scroll) #vnView{background:#000!important}" +
    "html[data-ru-vnbg=black] body:not(.vn-scroll) #vnView::before{display:none!important}" +
    "html[data-ru-vnbg=black] #vnBgWash{background:#000!important;filter:none!important}" +
    "#ru-ui li small{display:block;color:#7d7d78;font-size:11px;margin-top:2px}" +
    ":root[data-theme=light] #ru-tip{background:rgba(250,249,246,.98);color:#6b6b66;border-color:rgba(0,0,0,.16);border-left-color:#c9a000}" +
    ":root[data-theme=light] .ru-sub{color:rgba(40,40,40,.55)}";
  // Шрифт диалогов и заголовков сайта — Roboto Condensed, но кириллицы в его файлах нет,
  // и русский текст уходил в запасной широкий Inter. Добавляем в то же семейство
  // кириллические начертания из ru-fonts; unicode-range не даёт им трогать латиницу.
  // Диапазон 100 900 обязан совпадать с файлами сайта: иначе Chrome не объединит их в один
  // шрифт и латиница внутри русской реплики уйдёт в Inter. Обычные и жирные глифы лежат в
  // одном файле. Высота строки (ascent/descent) — как у файла сайта.
  if (RU_ON) {
    CSS += ["normal", "italic"].map(function (st) {
      return '@font-face{font-family:"Roboto Condensed";font-weight:100 900;font-style:' + st +
        ";font-display:block;ascent-override:92.77%;descent-override:24.41%;line-gap-override:0%;" +
        'src:url("/__ru/fonts/roboto-condensed-cyrillic-' + st + '.woff2") format("woff2");' +
        "unicode-range:U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116}";
    }).join("");
  }
  var style = document.createElement("style");
  style.id = "ru-style";
  style.textContent = CSS;
  (document.head || document.documentElement).appendChild(style);

  // ---------------------------------------------------- разметка текста --

  var SKIP = "script,style,noscript,textarea,input,svg,#ru-ui,#ru-tip,.ru-sub,.ru-hold,head";
  var STORY_ROOT = "#vnView,.vn-scroll-col,.dialog";
  var STORY_TEXT = "#vnText,.vn-scroll-body>p,.dialog .text>div:not(.dialog-name)";
  var marked = new Set();
  var subs = new WeakMap();

  function isStoryText(el) {
    return el.matches(STORY_TEXT);
  }

  function setMark(el, en) {
    if (el.getAttribute("data-ru-en") !== en) el.setAttribute("data-ru-en", en);
    if (!marked.has(el)) {
      marked.add(el);
      stats.marked++;
    }
    if (mode === "below" && isStoryText(el)) setSub(el, en);
    if (el.closest(STORY_ROOT)) fitLater(el);
  }
  function unmark(el) {
    el.removeAttribute("data-ru-en");
    marked.delete(el);
    setSub(el, null);
  }
  function setSub(el, en) {
    var s = subs.get(el);
    if (!en) {
      if (s) {
        if (el.id === "vnText") s.hidden = true;
        else {
          s.remove();
          subs.delete(el);
        }
      }
      return;
    }
    if (!s || !s.isConnected) {
      s = document.createElement("div");
      s.className = "ru-sub";
      s.setAttribute("aria-hidden", "true");
      subs.set(el, s);
    }
    if (s.previousSibling !== el) el.after(s);
    s.hidden = false;
    if (s.textContent !== en) s.textContent = en;
  }

  // RU не влез в блок фиксированной высоты: сначала шрифт -12%, потом прокрутка
  var fitQueue = new Set();
  var fitTimer = 0;
  function fitLater(el) {
    fitQueue.add(el);
    if (!fitTimer) fitTimer = requestAnimationFrame(fitNow);
  }
  function overflows(el) {
    if (el.scrollHeight <= el.clientHeight + 2 && el.scrollWidth <= el.clientWidth + 2) return false;
    // за край может выходить не текст, а портрет на плашке персонажа — это не переполнение
    var box = el.getBoundingClientRect();
    var w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    var range = document.createRange();
    while (w.nextNode()) {
      if (!w.currentNode.data.trim()) continue;
      range.selectNodeContents(w.currentNode);
      var r = range.getBoundingClientRect();
      if (r.bottom > box.bottom + 2 || r.right > box.right + 2) return true;
    }
    return false;
  }
  function fitNow() {
    fitTimer = 0;
    var list = Array.from(fitQueue);
    fitQueue.clear();
    list.forEach(function (el) {
      if (!el.isConnected || !el.clientHeight) return;
      if (hold.node && el.contains(hold.node)) return; // переполнение из-за показанного оригинала — временное
      if (isContainer(el)) return;
      var cs = getComputedStyle(el);
      if (cs.textOverflow === "ellipsis") return; // сайт сам сокращает строку многоточием
      var ov = cs.overflowY;
      if (ov === "auto" || ov === "scroll") return; // у блока уже есть своя прокрутка
      if (!overflows(el) || el.classList.contains("ru-fit")) return;
      var fs = parseFloat(getComputedStyle(el).fontSize) || 16;
      el.style.setProperty("font-size", (fs * 0.88).toFixed(2) + "px", "important");
      el.classList.add("ru-fit");
      if (overflows(el)) {
        el.style.maxHeight = el.clientHeight + "px";
        el.classList.add("ru-scroll");
      }
    });
  }

  /** Текст блока без показанного на время удержания оригинала. */
  function textOf(x) {
    if (hold.node && x.contains(hold.node)) {
      var c = x.cloneNode(true);
      var h = c.querySelector(".ru-hold");
      if (h) h.remove();
      return c.textContent;
    }
    return x.textContent;
  }
  function lookup(el) {
    return tipMap.get(key(textOf(el)));
  }

  // собственный русский интерфейс сайта (ui.ru.json): меню, вкладки, кнопки —
  // подсказка «Operators» над пунктом меню «Операторы» не нужна
  var uiStrings = new Set();
  if (RU_ON) origFetch("/json/ui.ru.json")
    .then(function (r) {
      return r.ok ? r.json() : {};
    })
    .then(function (d) {
      Object.keys(d || {}).forEach(function (k) {
        if (typeof d[k] === "string") uiStrings.add(key(plain(d[k])));
      });
      marked.forEach(function (el) {
        if (uiStrings.has(key(el.textContent))) unmark(el);
      });
    })
    .catch(function () {});

  // контейнеры страницы и сцены VN: их текст может совпасть с одной строкой
  // (на экране только заголовок сцены), но помечать и подгонять их нельзя
  var CONTAINER = "html,body,main,nav,aside,header,footer,article,#vnView,#vnStage,#vnDialogBox,#vnCanvas,#vnCharacters,.vn-scroll-col";
  function isContainer(x) {
    if (x.matches(CONTAINER)) return true;
    var r = x.getBoundingClientRect();
    return r.width > window.innerWidth * 0.8 && r.height > window.innerHeight * 0.6;
  }

  function markFrom(el) {
    var best = null, bestEn = null, x = el;
    for (var i = 0; i < 4 && x && x !== document.body && x.nodeType === 1; i++, x = x.parentElement) {
      if (x.childElementCount > 40 || isContainer(x)) break;
      var tc = textOf(x);
      if (tc.length > 8000) break;
      var k = key(tc);
      if (uiStrings.has(k) && !x.closest(STORY_ROOT)) continue;
      var en = tipMap.get(k);
      if (en) {
        best = x;
        bestEn = en;
      }
    }
    if (best) setMark(best, bestEn);
  }

  function recheck(el) {
    // текст помеченного блока сменился (VN показывает следующую реплику)
    for (var i = 0, x = el; i < 5 && x && x.nodeType === 1; i++, x = x.parentElement) {
      if (x.hasAttribute("data-ru-en")) {
        var en = lookup(x);
        if (!en) unmark(x);
        else if (en !== x.getAttribute("data-ru-en")) setMark(x, en);
      }
    }
  }

  function doText(t) {
    var p = t.parentElement;
    if (!p || p.closest(SKIP)) return;
    var v = t.nodeValue;
    var tr = v.trim();
    if (tr && tr.length <= 80 && swapMap.size) {
      var r = swapMap.get(tr);
      if (r) {
        t.nodeValue = v.replace(tr, r);
      }
    }
    if (p.closest("select,option")) return;
    if (tr) markFrom(p);
  }

  function scan(root) {
    if (!root || mode === "en") return;
    if (root.nodeType === 3) return doText(root);
    if (root.nodeType !== 1 || root.closest(SKIP)) return;
    var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    var n;
    while ((n = w.nextNode())) doText(n);
  }

  var queue = new Set(); // новые узлы: просканировать целиком
  var touched = new Set(); // контейнеры, где что-то поменялось: перепроверить метки
  var qTimer = 0;
  function enqueue(n) {
    queue.add(n);
    if (!qTimer) qTimer = setTimeout(flush, 40);
  }
  function touch(el) {
    touched.add(el);
    if (!qTimer) qTimer = setTimeout(flush, 40);
  }
  function flush() {
    qTimer = 0;
    var list = Array.from(queue), els = Array.from(touched);
    queue.clear();
    touched.clear();
    els.forEach(function (el) {
      if (!el.isConnected || el.closest(SKIP)) return;
      recheck(el);
      markFrom(el);
    });
    list.forEach(function (n) {
      if (!n.isConnected) return;
      if (n.nodeType === 3 && n.parentElement) recheck(n.parentElement);
      scan(n);
    });
    if (tip.on && tip.el && !tip.el.hasAttribute("data-ru-en")) hideTip();
  }
  var fullTimer = 0;
  function scheduleFull() {
    if (mode === "en" || fullTimer) return;
    fullTimer = setTimeout(function () {
      fullTimer = 0;
      if (document.body) scan(document.body);
    }, 60);
  }

  // ----------------------------------------------------------- подсказка --

  var tip = { node: null, el: null, on: false, touchHide: 0 };
  function tipNode() {
    if (!tip.node) {
      tip.node = document.createElement("div");
      tip.node.id = "ru-tip";
      tip.node.setAttribute("role", "tooltip");
      (document.fullscreenElement || document.body).appendChild(tip.node);
    }
    return tip.node;
  }
  function showTip(el, x, y) {
    var en = el.getAttribute("data-ru-en");
    if (!en) return;
    if (mode === "below" && subs.get(el) && !subs.get(el).hidden) return; // английский уже под текстом
    var n = tipNode();
    if (tip.el !== el) {
      n.innerHTML = "<b>EN</b>";
      n.appendChild(document.createTextNode(en));
    }
    tip.el = el;
    tip.on = true;
    n.classList.add("on");
    place(el, x, y);
  }
  function place(el, x, y) {
    var n = tip.node;
    var vw = window.innerWidth, vh = window.innerHeight;
    var w = n.offsetWidth, h = n.offsetHeight;
    var r = el.getBoundingClientRect();
    var left, top;
    if (x == null) {
      // касание: над блоком, иначе под ним
      left = r.left;
      top = r.top - h - 8;
      if (top < 6) top = r.bottom + 8;
    } else {
      left = x + 14;
      top = y + 20;
      if (top + h > vh - 6) top = y - h - 14;
    }
    left = Math.max(6, Math.min(left, vw - w - 6));
    top = Math.max(6, Math.min(top, vh - h - 6));
    n.style.transform = "translate(" + Math.round(left) + "px," + Math.round(top) + "px)";
  }
  function hideTip() {
    tip.on = false;
    tip.el = null;
    if (tip.node) tip.node.classList.remove("on");
  }

  function target(e) {
    var t = e.target;
    if (t && t.nodeType === 3) t = t.parentElement;
    return t && t.closest ? t.closest("[data-ru-en]") : null;
  }

  // ----------------------------------------- удержание: оригинал под текстом --

  var HOLD_MS = 250, HOLD_TOUCH_MS = 400;
  var hold = { el: null, node: null, saved: null, timer: 0, suppressUntil: 0 };

  function clearSel() {
    try {
      var s = window.getSelection();
      if (s && !s.isCollapsed) s.removeAllRanges();
    } catch (e) {}
  }
  function holdShow(el) {
    var en = el.getAttribute("data-ru-en");
    if (!en || !el.isConnected) return;
    holdHide();
    var n = document.createElement("span");
    n.className = "ru-hold";
    n.setAttribute("aria-hidden", "true");
    n.textContent = en;
    hold.el = el;
    hold.node = n;
    el.appendChild(n);
    document.documentElement.classList.add("ru-holding");
    clearSel();
    // блок фиксированной высоты: на время показа даём ему прокрутку, размеры
    // блока не меняются, остальная страница не сдвигается
    if (el.scrollHeight > el.clientHeight + 2) {
      var ov = getComputedStyle(el).overflowY;
      hold.saved = { st: el.scrollTop, oy: el.style.overflowY, own: ov !== "auto" && ov !== "scroll" };
      if (hold.saved.own) el.style.setProperty("overflow-y", "auto", "important");
      var nr = n.getBoundingClientRect(), er = el.getBoundingClientRect();
      if (nr.bottom > er.bottom) el.scrollTop += Math.min(nr.bottom - er.bottom, Math.max(0, nr.top - er.top));
    }
  }
  function holdHide() {
    var el = hold.el, n = hold.node, s = hold.saved;
    hold.el = hold.node = hold.saved = null;
    document.documentElement.classList.remove("ru-holding");
    if (n) n.remove();
    if (el && s) {
      if (s.own) el.style.overflowY = s.oy;
      el.scrollTop = s.st;
    }
  }
  api.holdShow = holdShow;
  api.holdHide = holdHide;

  function fromTouch(e) {
    return !!(e.sourceCapabilities && e.sourceCapabilities.firesTouchEvents);
  }
  function tipMode() {
    return mode === "hover" || mode === "below";
  }

  // слушатели на window в фазе захвата: срабатывают раньше читалки, поэтому
  // клик после удержания можно погасить до того, как VN перелистнёт реплику
  function hookPointer() {
    var dx = 0, dy = 0;
    window.addEventListener(
      "mousedown",
      function (e) {
        clearTimeout(hold.timer);
        hold.timer = 0;
        if (mode !== "hold" || e.button !== 0 || fromTouch(e)) return;
        var el = target(e);
        if (!el) return;
        dx = e.clientX;
        dy = e.clientY;
        hold.timer = setTimeout(function () {
          hold.timer = 0;
          holdShow(el);
        }, HOLD_MS);
      },
      true,
    );
    window.addEventListener(
      "mousemove",
      function (e) {
        // мышь повели с зажатой кнопкой — человек выделяет текст, не держит
        if (hold.timer && (Math.abs(e.clientX - dx) > 6 || Math.abs(e.clientY - dy) > 6)) {
          clearTimeout(hold.timer);
          hold.timer = 0;
        }
        if (tip.on && tip.el && tip.node && !fromTouch(e)) place(tip.el, e.clientX, e.clientY);
      },
      { passive: true, capture: true },
    );
    window.addEventListener(
      "mouseup",
      function (e) {
        clearTimeout(hold.timer);
        hold.timer = 0;
        if (hold.node && !fromTouch(e)) {
          holdHide();
          clearSel();
          hold.suppressUntil = Date.now() + 300; // клик приходит сразу после mouseup
        }
      },
      true,
    );
    window.addEventListener(
      "click",
      function (e) {
        if (hold.suppressUntil && Date.now() < hold.suppressUntil) {
          hold.suppressUntil = 0;
          e.preventDefault();
          e.stopImmediatePropagation();
        }
      },
      true,
    );
    window.addEventListener(
      "selectstart",
      function (e) {
        // в выделяемом тексте selectstart приходит уже при нажатии; выделение
        // отличаем по сдвигу мыши (mousemove выше), здесь только запрет на время показа
        if (hold.node) e.preventDefault();
      },
      true,
    );
    window.addEventListener("blur", function () {
      clearTimeout(hold.timer);
      hold.timer = 0;
      holdHide();
      hideTip();
    });

    // всплывающая подсказка: режим «наведение» (и текст вне сюжета в «RU / EN под ним»)
    window.addEventListener(
      "mouseover",
      function (e) {
        if (!tipMode() || fromTouch(e)) return;
        var el = target(e);
        if (el) showTip(el, e.clientX, e.clientY);
        else if (tip.on) hideTip();
      },
      true,
    );
    window.addEventListener("scroll", function () { if (tip.on && !tip.touchHide) hideTip(); }, { passive: true, capture: true });

    // телефон: долгое нажатие; отпустил — оригинал скрывается, реплика не листается
    var press = 0, pressed = false, sx = 0, sy = 0;
    window.addEventListener(
      "touchstart",
      function (e) {
        var el = target(e);
        clearTimeout(press);
        if (!el) {
          if (tip.on) hideTip();
          return;
        }
        var t = e.touches[0];
        sx = t.clientX;
        sy = t.clientY;
        pressed = false;
        press = setTimeout(
          function () {
            pressed = true;
            if (mode === "hold") return holdShow(el);
            showTip(el, null, null);
            clearTimeout(tip.touchHide);
            tip.touchHide = setTimeout(function () {
              tip.touchHide = 0;
              hideTip();
            }, 5000);
          },
          mode === "hold" ? HOLD_TOUCH_MS : 450,
        );
      },
      { passive: true, capture: true },
    );
    window.addEventListener(
      "touchmove",
      function (e) {
        var t = e.touches[0];
        if (Math.abs(t.clientX - sx) > 10 || Math.abs(t.clientY - sy) > 10) clearTimeout(press);
      },
      { passive: true, capture: true },
    );
    var endTouch = function (e) {
      clearTimeout(press);
      if (pressed) {
        pressed = false;
        holdHide();
        clearSel();
        if (e.cancelable) e.preventDefault(); // без «клика» после долгого нажатия
        e.stopPropagation();
      }
    };
    window.addEventListener("touchend", endTouch, { passive: false, capture: true });
    window.addEventListener("touchcancel", endTouch, { passive: false, capture: true });
    window.addEventListener(
      "contextmenu",
      function (e) {
        if (pressed || hold.node || (tip.on && tip.touchHide)) e.preventDefault();
      },
      true,
    );
  }

  // ------------------------------------------------------ переключатель --

  function buildUi() {
    var ui = document.createElement("div");
    ui.id = "ru-ui";
    if (mode === "en") ui.className = "en";
    var b = document.createElement("button");
    b.type = "button";
    b.title = RU_ON ? "Русский режим: " + MODE_NAMES[mode] : "Общий прогресс чтения";
    b.innerHTML = "<i></i>" + (!RU_ON ? "SYNC" : mode === "en" ? "EN" : "RU");
    var ul = document.createElement("ul");
    (RU_ON ? MODES : []).forEach(function (m) {
      var li = document.createElement("li");
      li.textContent = MODE_NAMES[m];
      var sm = document.createElement("small");
      sm.textContent = {
        hold: "Зажмите текст — под ним появится английский",
        hover: "Оригинал во всплывающей подсказке",
        below: "Английский под репликами сюжета",
        en: "Без перевода (вне истории страница перезагрузится)",
      }[m];
      li.appendChild(sm);
      li.setAttribute("data-mode", m);
      if (m === mode) li.className = "cur";
      li.addEventListener("click", function () {
        setMode(m);
      });
      ul.appendChild(li);
    });
    var bg = document.createElement("li");
    bg.className = "bg";
    bg.textContent = "Фон:";
    Object.keys(BG_NAMES).forEach(function (k) {
      var o = document.createElement("button");
      o.type = "button";
      o.textContent = BG_NAMES[k];
      o.className = k === vnBg ? "on" : "";
      o.setAttribute("data-bg", k);
      o.addEventListener("click", function () {
        setBg(k);
      });
      bg.appendChild(o);
    });
    ul.appendChild(bg);
    if (!RU_ON) bg.style.cssText = "margin-top:0;border-top:0";
    // страница настроек сервера: путь к данным, докачка, проверка целостности
    var cfg = document.createElement("li");
    cfg.className = "cfg";
    cfg.textContent = "Настройки";
    var cfgSm = document.createElement("small");
    cfgSm.textContent = "данные, докачка, проверка целостности";
    cfg.appendChild(cfgSm);
    cfg.addEventListener("click", function () {
      location.href = "/__settings";
    });
    ul.appendChild(cfg);
    // общий прогресс: «Следовать за другим устройством», QR, экспорт/импорт
    if (window.__arkSync) window.__arkSync.mountMenu(ul);
    ui.appendChild(ul);
    ui.appendChild(b);
    b.addEventListener("click", function () {
      ui.classList.toggle("open");
      if (ui.classList.contains("open") && window.__arkSync) window.__arkSync.refresh();
    });
    // клики по переключателю не должны листать VN
    ["click", "mousedown", "mouseup", "pointerdown", "pointerup", "touchstart", "touchend", "wheel", "dblclick"].forEach(function (t) {
      ui.addEventListener(t, function (e) {
        e.stopPropagation();
      });
    });
    document.addEventListener("click", function (e) {
      if (!ui.contains(e.target)) ui.classList.remove("open");
    }, true);
    document.body.appendChild(ui);
    api.ui = ui;
  }

  function setBg(k) {
    if (!BG_NAMES[k]) return;
    vnBg = k;
    try {
      if (localStorage.getItem(BG_KEY) !== k) localStorage.setItem(BG_KEY, k);
    } catch (e) {}
    document.documentElement.setAttribute("data-ru-vnbg", k);
    if (api.ui)
      Array.from(api.ui.querySelectorAll("li.bg button")).forEach(function (x) {
        x.className = x.getAttribute("data-bg") === k ? "on" : "";
      });
  }
  api.setBg = setBg;

  /** История на экране — заново, с того же места (Только EN <-> перевод). */
  function regenStory() {
    var cur = window.currentStory;
    if (!cur || !cur.hash || !window.Catalog || !Catalog.storyUrl) return false;
    try {
      if (window.Progress && Progress.flush) Progress.flush();
      history.replaceState(history.state, "", Catalog.storyUrl(cur.hash, true));
      window.dispatchEvent(new Event("storyroute"));
      return true;
    } catch (e) {
      return false;
    }
  }

  function setMode(m) {
    if (!RU_ON || MODES.indexOf(m) < 0) return;
    var was = mode;
    try {
      if (localStorage.getItem(MODE_KEY) !== m) localStorage.setItem(MODE_KEY, m);
    } catch (e) {}
    if (m === was) return api.ui && api.ui.classList.remove("open");
    mode = api.mode = m;
    document.documentElement.setAttribute("data-ru-mode", m);
    // зеркало: второй экран переключается сразу, не дожидаясь перестройки этого
    try {
      window.dispatchEvent(new CustomEvent("arkrumode", { detail: m }));
    } catch (e) {}
    if (api.ui) {
      Array.from(api.ui.querySelectorAll("li[data-mode]")).forEach(function (li, i) {
        li.className = MODES[i] === m ? "cur" : "";
      });
      var btn = api.ui.querySelector("button");
      btn.title = "Русский режим: " + MODE_NAMES[m];
      btn.innerHTML = "<i></i>" + (m === "en" ? "EN" : "RU");
      api.ui.classList.toggle("en", m === "en");
      api.ui.classList.remove("open");
    }
    hideTip();
    if (m === "en" || was === "en") {
      // история перечитывается в другом языке с той же реплики; остальная страница
      // (списки, досье) собрана из таблиц при загрузке — её только перезагрузить
      if (m !== "en") scheduleFull();
      if (!regenStory()) location.reload();
      return;
    }
    holdHide();
    marked.forEach(function (el) {
      if (!el.isConnected) return marked.delete(el);
      if (m === "below" && isStoryText(el)) setSub(el, el.getAttribute("data-ru-en"));
      else setSub(el, null);
    });
  }
  api.setMode = setMode;

  // полноэкранный VN: подсказка и переключатель должны быть внутри него
  document.addEventListener("fullscreenchange", function () {
    var host = document.fullscreenElement && document.fullscreenElement !== document.documentElement ? document.fullscreenElement : document.body;
    if (tip.node) host.appendChild(tip.node);
    if (api.ui) host.appendChild(api.ui);
  });

  // --------------------------------------------------------------- старт --

  function start() {
    buildUi();
    if (!RU_ON) return;
    new MutationObserver(function (ms) {
      for (var i = 0; i < ms.length; i++) {
        var m = ms[i];
        if (m.type === "characterData") enqueue(m.target);
        else if (m.target.nodeType === 1) {
          touch(m.target);
          for (var j = 0; j < m.addedNodes.length; j++) enqueue(m.addedNodes[j]);
        }
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
    scheduleFull();
  }
  if (RU_ON) hookPointer();
  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);

  api.rescan = scheduleFull;
  // для проверки из консоли: __ruOverlay.mergeScript(en, ru)
  api.mergeScript = mergeScript;
  api.mergeJson = mergeJson;
  api.mergeLine = mergeLine;
  api.lookup = function (s) {
    return tipMap.get(key(s));
  };
})();
