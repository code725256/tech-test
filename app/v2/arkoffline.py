#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Офлайн-копия https://arknights.timo.beer/ (Timo's Arknights Story Reader).

  python arkoffline.py update      скачать сайт или докачать обновления
  python arkoffline.py serve       открыть офлайн-копию в браузере
  python arkoffline.py update --dry-run   только посчитать, сколько качать

Нужен только Python 3.8+ (без сторонних библиотек).
"""
import argparse
import json
import mimetypes
import os
import posixpath
import re
import socket
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from email.utils import formatdate, parsedate_to_datetime
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

SITE = "http://127.0.0.1:8100"
ASSETS = "http://127.0.0.1:8101"
LANGS = ["en", "cn", "jp", "kr", "tw"]
CATEGORIES = ["stories", "operators", "comics", "lore"]
UA = "ArknightsOfflineCopy/1.0 (personal offline reading copy)"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DIR = os.path.join(SCRIPT_DIR, "arknights_offline")

# пути, которые сайт берёт с assets-хоста (js/offline.js hostOf + lines/offline)
ASSET_PATH = re.compile(r"^/(game|clips|covers|skinart|comic-pages|lore|songs|lines|offline)/")
TEXT_EXT = (".html", ".js", ".css", ".json", ".webmanifest")
ORIGIN_RE = re.compile(r"(?:https?:)?//(?:assets\.)?arknights\.timo\.beer")

# что вставляется в каждую HTML-страницу копии
INJECT = (
    "<script>/* offline copy */(function(){"
    "try{localStorage.setItem('assetOrigin','off');localStorage.removeItem('dataOrigin');"
    "localStorage.removeItem('cdnOrigin')}catch(e){}"
    "try{var c=navigator.serviceWorker;if(c&&c.getRegistrations)c.getRegistrations().then("
    "function(rs){rs.forEach(function(r){r.unregister()})});}catch(e){}"
    "try{delete Navigator.prototype.serviceWorker}catch(e){}"
    "})();</script>"
    "<style>/* offline copy: no sync/ratings */section.sync,#ratingsSelect{display:none!important}</style>"
)
SW_STUB = (
    "self.addEventListener('install',function(){self.skipWaiting()});"
    "self.addEventListener('activate',function(){self.registration.unregister()});"
)

for ext, typ in {
    ".webp": "image/webp", ".woff2": "font/woff2", ".woff": "font/woff", ".mp4": "video/mp4",
    ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".wav": "audio/wav", ".json": "application/json",
    ".webmanifest": "application/manifest+json", ".js": "text/javascript", ".css": "text/css",
    ".txt": "text/plain", ".svg": "image/svg+xml", ".atlas": "text/plain", ".skel": "application/octet-stream",
}.items():
    mimetypes.add_type(typ, ext)


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ пути --

_BAD = re.compile(r'[<>:"\\|?*\x00-\x1f%]')
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}


def local_rel(urlpath):
    """Путь на сайте (раскодированный, с / в начале) -> относительный путь на диске.
    Символы, запрещённые в Windows, кодируются как %XX; сервер делает то же самое."""
    out = []
    for p in urlpath.split("/"):
        if p in ("", ".", ".."):
            continue
        p = _BAD.sub(lambda m: "%%%02X" % ord(m.group()), p)
        if p[-1] in ". ":
            p = p[:-1] + "%%%02X" % ord(p[-1])
        if p.split(".")[0].upper() in _WIN_RESERVED:
            p = "%5F" + p
        out.append(p)
    return os.path.join(*out) if out else ""


def url_of(base, urlpath, query=""):
    enc = "/".join(quote(seg, safe="!'()*~@,;=$&+") for seg in urlpath.split("/"))
    return base + enc + (("?" + query) if query else "")


def hosts_for(urlpath, site, assets):
    return [assets, site] if ASSET_PATH.match(urlpath) else [site, assets]


def page_html(path):
    """Какую HTML-оболочку сайт отдаёт по адресу страницы (sw.js pageOf)."""
    if re.match(r"^/comics/[^/.]+/\d+/?$", path):
        return "comic.html"
    if "story.html" in path or (
        re.match(r"^/[^/.]+/[^/.]+/[^/.]+/?$", path)
        and not re.match(r"^/[^/.]+/[^/.]+/(art|music|cutscenes|operators|extras|terminal|guide|combat|cast)/?$", path)
        and not re.match(r"^/operators/[^/.]+/(records|files|modules|voices|skins|appears|talks)/?$", path)
    ):
        return "story.html"
    return "index.html"


def lang_ok(path, langs):
    """Файл другого языка (…/cn/…, foo.cn.json) не нужен."""
    m = re.search(r"/(en|cn|jp|kr|tw)/", "/" + path) or re.search(r"\.(en|cn|jp|kr|tw)\.json$", path)
    return not m or m.group(1) in langs


def category_of(page):
    if page.startswith("op:"):
        return "operators"
    if page.startswith("comic:"):
        return "comics"
    if page.startswith("lore:"):
        return "lore"
    return "stories"


# --------------------------------------------------------- переписывание --

def patch_text(urlpath, data):
    """Ссылки на живой сайт -> на локальную копию; в HTML убираем вход/синхронизацию,
    service worker и счётчик Cloudflare."""
    try:
        s = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    s = ORIGIN_RE.sub("", s)
    if urlpath.endswith(".html"):
        s = re.sub(r"<script[^>]*cloudflareinsights[^>]*>\s*</script>", "", s, flags=re.I)
        s = re.sub(r"<script[^>]*challenges\.cloudflare\.com[^>]*>\s*</script>", "", s, flags=re.I)
        if "/* offline copy */" not in s:
            s = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + INJECT, s, count=1, flags=re.I)
    return s.encode("utf-8")


def needs_patch(urlpath):
    return urlpath.endswith(TEXT_EXT) and not urlpath.startswith(("/game/", "/lines/", "/offline/"))


# ------------------------------------------------------------- загрузка --

class Blocked(Exception):
    pass


class Offline(Exception):
    """D5: сайт недоступен, а локальной копии ещё нет."""


class Fetcher:
    """Вежливое скачивание: не больше `rate` запросов в секунду на всё, паузы при 429."""

    BACKOFF = [60, 300, 900]

    def __init__(self, site, assets, rate):
        self.site, self.assets = site, assets
        self.interval = 1.0 / max(rate, 0.1)
        self.lock = threading.Lock()
        self.next_t = 0.0
        self.pause_until = 0.0
        self.blocks = 0
        self.forbidden_run = 0
        self.stop = False

    def _throttle(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next_t, self.pause_until)
            self.next_t = t + self.interval
        while not self.stop:
            d = t - time.monotonic()
            if d <= 0:
                return
            time.sleep(min(d, 1.0))
        raise KeyboardInterrupt

    def _pause(self, why):
        with self.lock:
            wait = self.BACKOFF[min(self.blocks, len(self.BACKOFF) - 1)]
            self.blocks += 1
            self.pause_until = max(self.pause_until, time.monotonic() + wait)
        log("  ! сайт просит притормозить (%s), пауза %d с" % (why, wait))

    def fetch(self, urlpath, dest, query="", size=None, patch=False, timeout=60, attempts=4):
        """Скачивает файл в dest. True — готово, None — файла нет на сайте (404)."""
        last = None
        all_404 = True
        for host in hosts_for(urlpath, self.site, self.assets):
            url = url_of(host, urlpath, query)
            for attempt in range(attempts):
                self._throttle()
                try:
                    req = Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
                    with urlopen(req, timeout=timeout) as res:
                        self._save(res, dest, urlpath, size, patch)
                    with self.lock:
                        self.blocks = 0
                        self.forbidden_run = 0
                    return True
                except HTTPError as e:
                    last = "HTTP %d" % e.code
                    if e.code in (404, 410):
                        break  # пробуем другой хост
                    all_404 = False
                    if e.code == 429:
                        self._pause("429")
                        continue
                    if e.code == 403:
                        with self.lock:
                            self.forbidden_run += 1
                            run = self.forbidden_run
                        if run >= 30:
                            raise Blocked("сайт отвечает 403 на всё подряд — похоже, Cloudflare нас блокирует")
                        if run % 10 == 0:
                            self._pause("403")
                        if attempt >= 1:
                            break
                        time.sleep(5)
                        continue
                    if attempt + 1 < attempts:  # D3: после последней попытки не ждём
                        time.sleep(3 * (attempt + 1))
                # D2: обрыв при чтении целиком (HTML/JS/CSS) даёт http.client.IncompleteRead — тоже повторяем
                except (URLError, socket.timeout, ConnectionError, TimeoutError, OSError, HTTPException) as e:
                    last = str(getattr(e, "reason", e))
                    all_404 = False
                    if attempt + 1 < attempts:  # D3: после последней попытки не ждём
                        time.sleep(3 * (attempt + 1))
            # следующий хост
        if all_404:
            return None
        raise IOError(last or "unknown error")

    def _save(self, res, dest, urlpath, size, patch):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        if patch:
            data = patch_text(urlpath, res.read())
            with open(tmp, "wb") as f:
                f.write(data)
        else:
            got = 0
            with open(tmp, "wb") as f:
                while True:
                    if self.stop:
                        raise KeyboardInterrupt
                    chunk = res.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
            # D1: если размер заранее неизвестен, сверяемся с Content-Length ответа
            if size is None and (res.headers.get("Content-Length") or "").isdigit():
                size = int(res.headers["Content-Length"])
            if size is not None and got != size:
                os.remove(tmp)
                raise IOError("размер %d вместо %d" % (got, size))
        os.replace(tmp, dest)


class State:
    def __init__(self, root):
        self.dir = os.path.join(root, "_state")
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "state.json")
        self.lock = threading.Lock()
        self.files = {}
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.files = json.load(f).get("files", {})
            except (ValueError, OSError):
                self.files = {}
        self.saved = time.monotonic()

    def get(self, p):
        with self.lock:
            return self.files.get(p)

    def set(self, p, tag):
        with self.lock:
            self.files[p] = tag
        if time.monotonic() - self.saved > 30:
            self.save()

    def save(self):
        with self.lock:
            data = json.dumps({"files": self.files}, ensure_ascii=False)
            self.saved = time.monotonic()
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, self.path)


class Job:
    __slots__ = ("path", "tag", "size", "query")

    def __init__(self, path, tag=None, size=None, query=""):
        self.path, self.tag, self.size, self.query = path, tag, size, query


class Mirror:
    def __init__(self, args):
        self.root = os.path.abspath(args.dir)
        self.langs = args.lang
        self.only = args.only
        self.no_video = args.no_video
        self.workers = args.workers
        self.dry = args.dry_run
        self.fetcher = Fetcher(args.site.rstrip("/"), args.assets.rstrip("/"), args.rate)
        os.makedirs(self.root, exist_ok=True)
        self.state = State(self.root)
        self.errors = []
        self.missing = []

    def disk(self, urlpath):
        return os.path.join(self.root, local_rel(urlpath))

    def fresh(self, job):
        """Файл уже скачан и не менялся."""
        if job.tag is None:
            return False
        p = self.disk(job.path)
        if not os.path.exists(p) or self.state.get(job.path) != job.tag:
            return False
        return job.size is None or os.path.getsize(p) == job.size or needs_patch(job.path)

    def read_json(self, urlpath):
        try:
            with open(self.disk(urlpath), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def read_text(self, urlpath):
        try:
            with open(self.disk(urlpath), encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def run(self, jobs, title, force_fetch=False, final=False):
        """Скачивает список файлов (пропуская уже скачанные) несколькими потоками."""
        uniq = {}
        for j in jobs:
            uniq.setdefault(j.path, j)
        todo = [j for j in uniq.values() if force_fetch or not self.fresh(j)]
        total_b = sum(j.size or 0 for j in todo)
        log("[%s] файлов всего %d, нужно скачать %d (%s)" % (title, len(uniq), len(todo), human(total_b)))
        if (self.dry and final) or not todo:
            return
        done = [0, 0]
        lock = threading.Lock()
        last_print = [time.monotonic()]

        def one(job):
            try:
                ok = self.fetcher.fetch(job.path, self.disk(job.path), job.query, job.size, needs_patch(job.path))
                if ok:
                    self.state.set(job.path, job.tag if job.tag is not None else "-")
                else:
                    self.missing.append(job.path)
            except (KeyboardInterrupt, Blocked):
                raise
            except Exception as e:  # noqa: BLE001 — одна ошибка не останавливает остальные
                self.errors.append("%s  %s" % (job.path, e))
            with lock:
                done[0] += 1
                done[1] += job.size or 0
                if time.monotonic() - last_print[0] > 3 or done[0] == len(todo):
                    last_print[0] = time.monotonic()
                    log("  %d/%d файлов, %s/%s, ошибок %d" % (done[0], len(todo), human(done[1]), human(total_b), len(self.errors)))

        pool = ThreadPoolExecutor(max_workers=self.workers)
        futs = [pool.submit(one, j) for j in todo]
        try:
            for f in futs:
                f.result()
        except BaseException:
            self.fetcher.stop = True
            pool.shutdown(wait=True, cancel_futures=True) if sys.version_info >= (3, 9) else pool.shutdown(wait=True)
            raise
        pool.shutdown(wait=True)

    # -------------------------------------------------------- этапы --

    def update(self):
        t0 = time.time()
        failed = False
        try:
            self._update()
        except KeyboardInterrupt:
            log("\nОстановлено. Уже скачанное сохранено, следующий запуск продолжит с этого места.")
        except Blocked as e:
            log("\nСТОП: %s. Подождите час и запустите снова — скачивание продолжится." % e)
        except Offline as e:  # D5: понятное сообщение вместо traceback
            log("\nСТОП: %s. Проверьте подключение к интернету и запустите update снова." % e)
            failed = True
        finally:
            self.state.save()
            err_path = os.path.join(self.state.dir, "errors.txt")
            if self.errors or self.missing:
                with open(err_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(self.errors))
                    if self.missing:
                        f.write("\n\n# нет на сайте (404):\n" + "\n".join(self.missing))
            elif not self.dry and os.path.exists(err_path):
                os.remove(err_path)  # D4: старый список ошибок не должен пережить успешный запуск
        log("Готово за %s. Ошибок: %d, отсутствует на сайте: %d%s" % (
            "%d мин %d с" % divmod(int(time.time() - t0), 60), len(self.errors), len(self.missing),
            " (список в _state/errors.txt; просто запустите update ещё раз)" if self.errors else ""))
        if failed:
            sys.exit(1)

    def _update(self):
        langs = self.langs
        log("Папка: %s\nЯзыки историй: %s; разделы: %s%s" % (
            self.root, ", ".join(langs), ", ".join(self.only), "; без видео" if self.no_video else ""))

        # 1. оболочка сайта: страницы и таблица версий (каждый раз заново, они маленькие)
        shells = ["/index.html", "/story.html", "/comic.html", "/manifest.webmanifest"]
        self.run([Job(p) for p in shells], "страницы", force_fetch=True)
        if not os.path.exists(self.disk("/index.html")):  # D5: первый запуск без сети
            raise Offline("нет связи с сайтом %s, главная страница не скачалась (%s)" % (
                self.fetcher.site, self.errors[0].split("  ", 1)[-1] if self.errors else "причина неизвестна"))
        refs = set()
        for p in shells[:3]:
            for m in re.finditer(r'(?:src|href)\s*=\s*"(?:\./|/)(?!/)([^"#]+)"', self.read_text(p)):
                refs.add(m.group(1))
        jobs = []
        versions = None
        for r in refs:
            path, _, q = r.partition("?")
            if not path or path.endswith(".html") or "." not in path.rsplit("/", 1)[-1]:
                continue
            v = re.search(r"(?:^|&)v=([^&]+)", q)
            jobs.append(Job("/" + path, v.group(1) if v else "-", query=q))
            if path.endswith("js/versions.js"):
                versions = "/" + path
        man = self.read_json("/manifest.webmanifest") or {}
        for ic in man.get("icons", []):
            if ic.get("src"):
                jobs.append(Job("/" + ic["src"].lstrip("./").lstrip("/"), "-"))
        self.run(jobs, "скрипты и стили")

        if not versions:
            raise IOError("не нашёл js/versions.js на странице — сайт изменился, скрипт нужно обновить")
        vtext = self.read_text(versions)
        av = json.loads(re.search(r"window\.ASSET_VERSIONS\s*=\s*(\{[^{}]*\})", vtext).group(1))
        cm = re.search(r"window\.CATALOG_VERSIONS\s*=\s*(\{[^{}]*\})", vtext)
        cv = json.loads(cm.group(1)) if cm else {}

        # 2. данные сайта: все таблицы нужных языков, скрипты, каталог
        jobs = []
        lines = {}
        for k, v in av.items():
            if k.startswith("js/"):
                jobs.append(Job("/" + k, v, query="v=" + v))
            elif k.startswith("lines/"):
                lines[k.split("/", 1)[1]] = v
            elif k.endswith(".json") and (k.startswith("ui.") or lang_ok(k, langs)):
                jobs.append(Job("/json/" + k, v, query="v=" + v))
        for lg in langs:
            if lg in cv:
                jobs.append(Job("/json/catalog.%s.json" % lg, cv[lg], query="v=" + cv[lg]))
        self.run(jobs, "таблицы и скрипты")

        # 3. то, на что ссылаются стили и таблицы: шрифты, картинки сайта, обложки, поиск
        jobs = []
        for p in list(self.state.files):
            if p.endswith(".css") and os.path.exists(self.disk(p)):
                css = self.read_text(p)
                for m in re.finditer(r"url\(\s*['\"]?([^'\")]+)", css):
                    u = m.group(1)
                    if u.startswith(("data:", "http:", "https:", "//")):
                        continue
                    path, _, q = u.partition("?")
                    full = posixpath.normpath(posixpath.join(posixpath.dirname(p), path))
                    v = re.search(r"(?:^|&)v=([^&]+)", q)
                    jobs.append(Job(full, v.group(1) if v else "-", query=q))
        sc = self.read_json("/json/sitecore.json") or {}
        for p, info in (sc.get("files") or {}).items():
            if lang_ok(p, langs):
                jobs.append(Job("/" + p, info[1] if isinstance(info, list) and len(info) > 1 else "-",
                                size=info[0] if isinstance(info, list) else None))
        for lg in langs:
            jobs.append(Job("/lore/lore_trailers.json" if lg == "en" else "/lore/%s/lore_trailers.json" % lg))
            jobs.append(Job("/game/%s/gamedata/limbus/cast.json" % lg))
        comics = set()
        for name in ["comics.json"] + ["comics.%s.json" % lg for lg in langs]:
            for s in (self.read_json("/json/" + name) or {}).get("series", []) or []:
                if s.get("cover"):
                    comics.add("/comic-pages/" + s["cover"])
        jobs += [Job(p, "-") for p in comics]
        furn = set()
        for lg in langs:
            for s in (self.read_json("/json/furniture.%s.json" % lg) or {}).get("sets", []) or []:
                if s.get("icon"):
                    furn.add("/game/cn/arts/furniture/%s.webp" % s["icon"])
                for pc in s.get("pieces") or []:
                    if isinstance(pc, list) and len(pc) > 2 and pc[2]:
                        furn.add("/game/cn/arts/furniture/%s.webp" % pc[2])
        jobs += [Job(p, "-") for p in furn]
        for lg in langs:
            if lg in lines:
                jobs.append(Job("/lines/%s/index.%s.json" % (lg, lines[lg]), lines[lg]))
        self.run(jobs, "шрифты, картинки сайта, поиск", final=True)
        # Поиск по всем историям: файлы, перечисленные в index.<v>.json
        for lg in langs:
            if lg not in lines:
                continue
            base = "/lines/%s/" % lg
            idx = self.read_json(base + "index.%s.json" % lines[lg]) or {}
            jobs = []
            for g in idx.get("groups", []) or []:
                if g.get("file"):
                    jobs.append(Job(base + g["file"], "-"))
                if (g.get("own") or {}).get("file"):
                    jobs.append(Job(base + g["own"]["file"], "-"))
            if idx.get("fold"):
                jobs.append(Job(posixpath.normpath(posixpath.join(base, idx["fold"])), "-"))
            self.run(jobs, "поиск по текстам (%s)" % lg, final=True)

        # 4. истории, операторы, комиксы, лор: пакеты, которые сайт сам собирает для «Keep offline»
        for lg in langs:
            index = (self.read_json("/json/offline.%s.json" % lg) or {}).get("pages") or {}
            if not index:
                log("[%s] нет списка пакетов offline.%s.json — пропускаю" % (lg, lg))
                continue
            pages = {k: v for k, v in index.items() if category_of(k) in self.only}
            mjobs = [Job("/offline/%s/%s.%s.json" % (lg, k, v[2]), v[2]) for k, v in pages.items()]
            self.run(mjobs, "списки файлов (%s): %d разделов" % (lg, len(pages)))
            files = {}
            for k, v in pages.items():
                m = self.read_json("/offline/%s/%s.%s.json" % (lg, k, v[2]))
                if not m:
                    self.errors.append("нет списка файлов для %s" % k)
                    continue
                for f in m.get("files", []):
                    path, size, fp = f[0], f[1], f[2]
                    if self.no_video and path.lower().endswith((".mp4", ".webm")):
                        continue
                    files[path] = Job(path, fp, size)
            self.run(list(files.values()), "истории и медиа (%s)" % lg, final=True)


def human(n):
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or unit == "ТБ":
            return ("%.1f %s" % (n, unit)) if unit != "Б" else "%d Б" % n
        n /= 1024.0


# --------------------------------------------------------------- сервер --

def make_handler(root, fetcher, fill):
    gone = set()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "ArknightsOffline/1.0"

        def log_message(self, fmt, *a):  # тихо
            pass

        def do_GET(self):
            self.answer(True)

        def do_HEAD(self):
            self.answer(False)

        def do_POST(self):
            self.plain(503, "offline copy", "text/plain")

        def plain(self, code, body, ctype, body_on=True):
            b = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if body_on:
                self.wfile.write(b)

        def answer(self, body):
            parts = urlsplit(self.path)
            path = unquote(parts.path)
            if path.startswith(("/api/", "/cdn-cgi/")):
                return self.plain(503, '{"error":"offline copy"}', "application/json", body)
            if path == "/sw.js":
                return self.plain(200, SW_STUB, "text/javascript", body)
            last = path.rsplit("/", 1)[-1]
            if "." not in last:
                path = "/" + page_html(path)
            disk = os.path.join(root, local_rel(path))
            if not disk.startswith(root) or os.path.isdir(disk):
                return self.plain(404, "not found", "text/plain", body)
            if not os.path.exists(disk) and fill and path not in gone:
                try:
                    # D3: читатель ждёт ответа — одна попытка на хост, без пауз между повторами
                    ok = fetcher.fetch(path, disk, parts.query, None, needs_patch(path), timeout=30, attempts=1)
                    if not ok:
                        gone.add(path)
                    else:
                        log("  + докачано: %s" % path)
                except Exception:  # noqa: BLE001 — нет интернета, просто 404
                    pass  # D6: сбой сети — не запоминаем файл как отсутствующий, позже попробуем снова
            if not os.path.exists(disk):
                return self.plain(404, "not in offline copy", "text/plain", body)
            self.send_file(disk, path, body)

        def send_file(self, disk, path, body):
            st = os.stat(disk)
            size = st.st_size
            mtime = int(st.st_mtime)
            ims = self.headers.get("If-Modified-Since")
            if ims and not self.headers.get("Range"):
                try:
                    if int(parsedate_to_datetime(ims).timestamp()) >= mtime:
                        self.send_response(304)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                except (TypeError, ValueError):
                    pass
            ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/json", "application/manifest+json"):
                ctype += "; charset=utf-8"
            start, end, code = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng:
                m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
                if m and (m.group(1) or m.group(2)):
                    if m.group(1):
                        start = int(m.group(1))
                        end = int(m.group(2)) if m.group(2) else size - 1
                    else:
                        start = max(0, size - int(m.group(2)))
                    end = min(end, size - 1)
                    if start > end or start >= size:
                        self.send_response(416)
                        self.send_header("Content-Range", "bytes */%d" % size)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    code = 206
            length = end - start + 1
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Last-Modified", formatdate(mtime, usegmt=True))
            self.send_header("Cache-Control", "no-cache")
            if code == 206:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.end_headers()
            if not body:
                return
            try:
                with open(disk, "rb") as f:
                    f.seek(start)
                    left = length
                    while left > 0:
                        chunk = f.read(min(1 << 20, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (ConnectionError, BrokenPipeError):
                pass

    return Handler


def serve(args):
    root = os.path.abspath(args.dir)
    if not os.path.exists(os.path.join(root, "index.html")):
        log("В папке %s ещё нет сайта. Сначала запустите: python arkoffline.py update" % root)
        sys.exit(1)
    fetcher = Fetcher(args.site.rstrip("/"), args.assets.rstrip("/"), 8)
    handler = make_handler(root, fetcher, not args.no_fill)
    port = args.port
    for _ in range(20):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
            break
        except OSError:
            port += 1
    else:
        log("Не удалось занять порт")
        sys.exit(1)
    httpd.daemon_threads = True
    url = "http://localhost:%d/" % port
    log("Офлайн-копия открыта: %s" % url)
    log("Окно не закрывайте, пока читаете. Остановить: Ctrl+C.")
    if not args.no_fill:
        log("(Если интернет есть, недостающие файлы будут докачиваться сами.)")
    if not args.no_browser:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


# ----------------------------------------------------------------- CLI --

def main():
    ap = argparse.ArgumentParser(description="Офлайн-копия arknights.timo.beer")
    sub = ap.add_subparsers(dest="cmd")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dir", default=DEFAULT_DIR, help="папка копии (по умолчанию arknights_offline рядом со скриптом)")
    common.add_argument("--site", default=SITE, help=argparse.SUPPRESS)
    common.add_argument("--assets", default=ASSETS, help=argparse.SUPPRESS)

    up = sub.add_parser("update", parents=[common], help="скачать или обновить копию")
    up.add_argument("--lang", help="языки историй через запятую: en,cn,jp,kr,tw (по умолчанию en)")
    up.add_argument("--only", help="разделы через запятую: stories,operators,comics,lore (по умолчанию все)")
    up.add_argument("--no-video", action="store_true", default=None, help="не качать видео (экономит ~19 ГБ)")
    up.add_argument("--with-video", dest="no_video", action="store_false", help="снова качать видео")
    up.add_argument("--rate", type=float, default=10, help="запросов в секунду (по умолчанию 10)")
    up.add_argument("--workers", type=int, default=4, help="одновременных загрузок (по умолчанию 4)")
    up.add_argument("--dry-run", action="store_true", help="только посчитать объём")

    sv = sub.add_parser("serve", parents=[common], help="открыть копию в браузере")
    sv.add_argument("--port", type=int, default=8102)
    sv.add_argument("--no-fill", action="store_true", help="не докачивать недостающее из интернета")
    sv.add_argument("--no-browser", action="store_true", help="не открывать браузер")

    args = ap.parse_args()
    if args.cmd == "update":
        # выбор языков/разделов запоминается для следующих обновлений
        cfg_path = os.path.join(os.path.abspath(args.dir), "_state", "options.json")
        saved = {}
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, encoding="utf-8") as f:
                    saved = json.load(f)
            except (OSError, ValueError):
                saved = {}
        args.lang = [x.strip() for x in (args.lang or ",".join(saved.get("lang", ["en"]))).split(",") if x.strip()]
        args.only = [x.strip() for x in (args.only or ",".join(saved.get("only", CATEGORIES))).split(",") if x.strip()]
        if args.no_video is None:
            args.no_video = bool(saved.get("no_video", False))
        bad = [x for x in args.lang if x not in LANGS] + [x for x in args.only if x not in CATEGORIES]
        if bad:
            ap.error("неизвестные значения: %s" % ", ".join(bad))
        if not args.dry_run:
            os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"lang": args.lang, "only": args.only, "no_video": args.no_video}, f)
        Mirror(args).update()
    elif args.cmd == "serve":
        serve(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
