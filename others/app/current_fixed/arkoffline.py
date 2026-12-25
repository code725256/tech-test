#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Офлайн-копия https://arknights.timo.beer/ (Timo's Arknights Story Reader).

  python arkoffline.py update      скачать сайт или докачать обновления
  python arkoffline.py serve       открыть офлайн-копию в браузере
  python arkoffline.py update --dry-run   только посчитать, сколько качать
  python arkoffline.py progress export файл.json   общий прогресс чтения в файл
  python arkoffline.py find-data   найти папку данных (флешку) и записать её в настройки
  python arkoffline.py check [--full]   сверить данные с manifest.sha256

Код и данные лежат отдельно. Данные — папка или ARKNIGHTS_DATA.vhdx (подключается
только для чтения); путь к ним и всё изменяемое (прогресс, настройки, докачанные
файлы) — в user_data рядом с кодом, см. arkdata.py. Нужен только Python 3.8+.
"""
import argparse
import ipaddress
import json
import math
import mimetypes
import os
import posixpath
import re
import secrets
import shutil
import socket
import string
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from email.utils import formatdate, parsedate_to_datetime
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import Request, urlopen

SITE = "http://127.0.0.1:8100"
ASSETS = "http://127.0.0.1:8101"
LANGS = ["en", "cn", "jp", "kr", "tw"]
CATEGORIES = ["stories", "operators", "comics", "lore"]
UA = "ArknightsOfflineCopy/1.0 (personal offline reading copy)"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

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


# ---------------------------------------------------------- папка данных --
# Код (этот скрипт, ru-overlay.js, .bat) и данные (копия сайта, перевод, прогресс)
# лежат отдельно. Путь к данным — в config.json рядом со скриптом. В корне папки
# данных лежит файл-маркер ARKNIGHTS_DATA: по нему папка находится на любом диске,
# например если у флешки сменилась буква.

import arkdata  # noqa: E402
from arkdata import MARKER, DataError, load_config, save_config  # noqa: E402

DEFAULT_DATA = "data"
DATA_README = """Это папка ДАННЫХ офлайн-читалки Arknights (код лежит отдельно).

Внутри:
  arknights_offline\\   скачанная копия сайта (истории, картинки, видео)
  game_ru\\             русский перевод (для read_ru.bat)
  translator\\          рабочие папки переводчика (data, work, out)
  manifest.sha256      SHA-256 каждого файла (если данные упакованы в VHDX)

Прогресс чтения и настройки лежат не здесь, а в user_data\\ рядом с кодом.

Как подключить к коду:
  1. Скачайте или склонируйте код в любую папку.
  2. Запустите read.bat: он сам найдёт эту папку по файлу ARKNIGHTS_DATA
     и предложит записать путь в настройки (user_data\\config.json).
     Или укажите путь в меню RU → «Настройки».

Не выкладывайте эту папку в интернет: тексты игры и перевод принадлежат авторам игры.
"""


def abs_data(p):
    return arkdata._abs(p)


looks_like_data = arkdata.looks_like_data


def ensure_marker(p):
    """Маркер и короткий README в корне папки данных."""
    try:
        if not os.path.exists(os.path.join(p, MARKER)):
            with open(os.path.join(p, MARKER), "w", encoding="utf-8") as f:
                f.write("Папка данных офлайн-читалки Arknights. Файл не удалять: по нему её находит read.bat.\n")
        if not os.path.exists(os.path.join(p, "README.txt")):
            with open(os.path.join(p, "README.txt"), "w", encoding="utf-8") as f:
                f.write(DATA_README)
    except OSError:
        pass  # только для чтения (например, защищённая флешка) — работать это не мешает


SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "recovery",
             "system volume information", "appdata", "node_modules", ".git", "__pycache__", "arknights_offline",
             "game_ru", "$windows.~bt", "$windows.~ws", "msocache", "perflogs"}


def find_data_dirs(max_depth=6, budget=60.0):
    """Папки с маркером ARKNIGHTS_DATA на всех дисках, не глубже max_depth уровней."""
    found = []
    t_end = time.monotonic() + budget
    drives = [d + ":\\" for d in string.ascii_uppercase[2:] if os.path.exists(d + ":\\")] if os.name == "nt" else ["/media", "/mnt", os.path.expanduser("~")]
    log("Ищу папку данных (файл %s) на дисках: %s ..." % (MARKER, " ".join(drives)))
    for root in drives:
        level = [root]
        for depth in range(max_depth + 1):
            nxt = []
            for d in level:
                if time.monotonic() > t_end:
                    return found
                if os.path.isfile(os.path.join(d, MARKER)):
                    found.append(os.path.normpath(d))
                    continue  # внутри папки данных дальше не ищем
                if depth == max_depth:
                    continue
                try:
                    with os.scandir(d) as it:
                        for e in it:
                            if e.name.lower() in SKIP_DIRS or e.name.startswith("."):
                                continue
                            try:
                                if e.is_dir(follow_symlinks=False):
                                    nxt.append(e.path)
                            except OSError:
                                pass
                except OSError:
                    pass
            level = nxt
    return found


def ask_yes(question):
    if not sys.stdin or not sys.stdin.isatty():
        return False
    try:
        ans = input(question + " [Д/н]: ").strip().lower()
    except EOFError:
        return False
    return ans in ("", "д", "да", "y", "yes", "l")


def choose_data_dir(found):
    if not sys.stdin or not sys.stdin.isatty():
        log("Нашлась папка данных: %s" % "; ".join(found))
        log("Чтобы её выбрать, запустите read.bat (или find-data) в окне или впишите путь (\"data_dir\") в %s." % arkdata.config_path())
        return None
    if len(found) == 1:
        return found[0] if ask_yes("Нашлась папка данных: %s\nИспользовать её и запомнить в config.json?" % found[0]) else None
    log("Нашлось несколько папок данных:")
    for i, p in enumerate(found, 1):
        log("  %d. %s" % (i, p))
    try:
        n = input("Номер папки (Enter — отмена): ").strip()
    except EOFError:
        return None
    return found[int(n) - 1] if n.isdigit() and 1 <= int(n) <= len(found) else None


# что сейчас открыто: корень данных и VHDX-файл, если данные в нём
DATA = {"raw": None, "root": None, "vhdx": None, "mounted_now": False}


def open_data(raw):
    """Путь из настроек → корень данных. VHDX подключается только для чтения
    (или берётся уже подключённый); тогда корень — его диск, например X:\\."""
    p = arkdata.full_path(raw)
    if arkdata.is_vhdx(p):
        if not os.path.isfile(p):
            raise DataError("VHDX-файла нет: %s" % p)
        if not arkdata.vhdx_signature(p):
            raise DataError("это не VHDX-файл: %s" % p)
        log("Подключаю VHDX только для чтения: %s" % p)
        root, now = arkdata.mount_vhdx(p)
        if not os.path.exists(os.path.join(root, MARKER)):
            raise DataError("в VHDX (%s) нет данных читалки: нет файла %s" % (root, MARKER))
        DATA.update(raw=raw, root=root, vhdx=p, mounted_now=now)
        ref = load_config().get("vhdx_ref") or {}
        if arkdata.same_path(ref.get("path"), p) and not ref.get("manifest"):
            mt = arkdata.manifest_total(root)  # эталон от старой упаковки: дописать хэш манифеста
            if mt:
                arkdata.update_config(vhdx_ref=dict(ref, manifest=mt))
        return root
    if looks_like_data(p):
        ensure_marker(p)
        DATA.update(raw=raw, root=p, vhdx=None, mounted_now=False)
        return p
    raise DataError("Папка данных не найдена: %s" % p)


def resolve_data_dir(override=None, create=False):
    """Данные: --data, иначе data_dir из настроек (user_data\\config.json), иначе data рядом с кодом.
    Папка или VHDX. Если их нет — ищем по маркеру на всех дисках и предлагаем найденное."""
    cfg = load_config()
    raw = override or cfg.get("data_dir") or DEFAULT_DATA
    p = abs_data(raw)
    try:
        return open_data(raw)
    except DataError as e:
        log(str(e))
        if arkdata.is_vhdx(p) and os.path.isfile(p):
            sys.exit(1)  # файл есть, но не подключился: искать другие папки бессмысленно
    if not override or not create:
        found = [f for f in find_data_dirs() if os.path.normcase(f) != os.path.normcase(p)]
        if found:
            pick = choose_data_dir(found)
            if pick:
                if not override:
                    cfg["data_dir"] = pick
                    save_config(cfg)
                    log("Записано в %s: data_dir = %s" % (arkdata.config_path(), pick))
                return open_data(pick)
        else:
            log("Папка с файлом %s не нашлась ни на одном диске." % MARKER)
    if create and not arkdata.is_vhdx(p):
        os.makedirs(p, exist_ok=True)
        ensure_marker(p)
        log("Создана папка данных: %s" % p)
        DATA.update(raw=raw, root=p, vhdx=None, mounted_now=False)
        return p
    log("Подключите флешку с данными или впишите путь (\"data_dir\") в %s, см. README.md." % arkdata.config_path())
    sys.exit(1)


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
            # D1: если размер заранее неизвестен, сверяемся с Content-Length ответа
            if size is None and (res.headers.get("Content-Length") or "").isdigit():
                size = int(res.headers["Content-Length"])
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


# ------------------------------------------------------- русский режим --

RU_PREFIX = "/__ru/"
RU_OVERLAY = os.path.join(SCRIPT_DIR, "ru-overlay.js")
RU_QR = os.path.join(SCRIPT_DIR, "ru-qrcode.js")      # генератор QR для меню читалки
RU_FONTS = os.path.join(SCRIPT_DIR, "ru-fonts")   # кириллица для шрифта диалогов
# data-ru: включён ли перевод; data-sync: общий прогресс (оба режима, RU и EN)
RU_TAG = '<script src="/__ru/ru-overlay.js" data-ru="%s" data-sync="%s"></script>'
# таблицы, где переведены только имена персонажей: читалка ищет по ним портреты,
# ссылки и страницы персонажей, поэтому в данных имена остаются английскими,
# а на экране ru-overlay.js подменяет их по этому словарю
RU_NAME_TABLES = [
    "json/faces.en.json", "json/castlinks.en.json", "json/npcs.en.json", "json/sprites.json",
    "json/searchnames.json", "json/terra.en.json", "game/en/gamedata/limbus/cast.json",
]


class RuData:
    """Папка game_ru: список переведённых файлов и словарь имён (англ. -> рус.)."""

    def __init__(self, ru_root, root):
        self.root = ru_root
        self.files = []
        for dp, _dn, fn in os.walk(ru_root):
            for f in fn:
                if f.endswith((".txt", ".json")):
                    rel = os.path.relpath(os.path.join(dp, f), ru_root).replace(os.sep, "/")
                    if os.path.exists(os.path.join(root, local_rel("/" + rel))):
                        self.files.append(rel)
        self.files.sort()
        self.names = {}
        for rel in RU_NAME_TABLES:
            try:
                with open(os.path.join(root, local_rel("/" + rel)), encoding="utf-8") as f:
                    en = json.load(f)
                with open(os.path.join(ru_root, local_rel("/" + rel)), encoding="utf-8") as f:
                    ru = json.load(f)
            except (OSError, ValueError):
                continue
            self._pairs(en, ru)
        self.index_json = json.dumps({"files": self.files, "names": self.names}, ensure_ascii=False).encode("utf-8")

    def _pairs(self, a, b):
        if isinstance(a, dict) and isinstance(b, dict):
            for k, v in a.items():
                if k in b:
                    self._pairs(v, b[k])
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for x, y in zip(a, b):
                self._pairs(x, y)
        elif isinstance(a, str) and isinstance(b, str) and a != b and a.strip() and b.strip():
            if len(a) <= 60 and "\n" not in a:
                self.names.setdefault(a, b)

    def disk(self, rel):
        p = os.path.normpath(os.path.join(self.root, local_rel("/" + rel)))
        return p if p.startswith(self.root) else None


# ------------------------------------------------- общий прогресс чтения --
# progress.json в папке данных — единственный источник правды для всех устройств:
# прогресс, закладки, имя Доктора, часть настроек. Устройства равноправны: каждое
# отправляет свои изменения (POST /__sync) и получает чужие (SSE /__sync/stream,
# без SSE — опрос GET /__sync). Слияние без потерь, как у синхронизации самого сайта
# (js/progress.js): прочитанное и закладки — объединение (у каждой отметки побеждает
# более новая), место в истории и настройки — последнее изменение по времени,
# самая дальняя реплика только растёт. То же слияние повторено в ru-overlay.js
# (mergeData) — менять оба места вместе.
#
# Каждая запись (отметка, место, закладка, настройка) — отдельный ключ со своей
# ревизией (krev), поэтому клиенту уходит только то, что изменилось с его ревизии.
# Ревизии живут в памяти и действуют в пределах «эпохи» (epoch): новая эпоха —
# при каждом запуске сервера и после правки progress.json снаружи. Клиент с чужой
# эпохой получает всё целиком и досылает то, чего на сервере нет: так ничего не
# теряется, даже если файл восстановили из резервной копии.

SYNC_FORMAT = "arkoffline-progress"
BACKUPS_KEEP = 5
BACKUP_EVERY = 600         # новая резервная копия не чаще раза в 10 минут
SAVE_DELAY = 1.0           # запись на диск склеивается (данные могут лежать на флешке)
ONLINE_FOR = 15            # устройство «на связи», если спрашивало сервер за последние 15 с
STREAM_PING = 15           # SSE: пустая строка раз в 15 с, чтобы заметить закрытую вкладку
SYNC_MAX_BODY = 32 << 20


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(f):
        return 0
    return int(f) if f.is_integer() else f


def _obj(v):
    return v if isinstance(v, dict) else {}


def _furthest(p):
    return max(_num(p.get("reach")), _num(p.get("done"))) if isinstance(p, dict) else 0


def _canon(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def merge_progress(a, b):
    """vnProgress: {read:{id:t}, unread:{id:t}, pos:{id:{…, ts, done, reach}}, last}."""
    a, b = _obj(a), _obj(b)
    marks = {}  # id -> (время, 1 прочитано / 0 снята отметка); при равенстве — прочитано
    for src in (a, b):
        for on, field in ((1, "read"), (0, "unread")):
            for k, t in _obj(src.get(field)).items():
                t = _num(t) or (1 if on and t else 0)
                if t <= 0:
                    continue
                if k not in marks or (t, on) > marks[k]:
                    marks[k] = (t, on)
    pos = {}
    pa, pb = _obj(a.get("pos")), _obj(b.get("pos"))
    for k in set(pa) | set(pb):
        cands = [p for p in (pa.get(k), pb.get(k)) if isinstance(p, dict)]
        if not cands:
            continue
        best = dict(max(cands, key=lambda p: (_num(p.get("ts")), _furthest(p), _canon(p))))
        far = max(_furthest(p) for p in cands)
        if far:
            best["reach"] = far
        m = marks.get(k)
        # отметка новее места: место сворачивается до «дочитано до N», как keepReachOnly
        if m and m[0] >= _num(best.get("ts")):
            best = {"reach": far} if far else None
        if best:
            pos[k] = best
    last = None
    for cand in (a.get("last"), b.get("last")):
        if isinstance(cand, str) and cand in pos and (
                last is None or (_num(pos[cand].get("ts")), cand) > (_num(pos[last].get("ts")), last)):
            last = cand
    out = {"v": 1, "read": {}, "unread": {}, "pos": pos, "last": last}
    for k, (t, on) in marks.items():
        out["read" if on else "unread"][k] = t
    return out


def merge_bookmarks(a, b):
    """vnBookmarks: {v:1, b:{"история|реплика": {t, on, …}}} — у каждой строки побеждает новее."""
    out = {}
    for src in (_obj(_obj(a).get("b")), _obj(_obj(b).get("b"))):
        for k, e in src.items():
            if not isinstance(e, dict) or "|" not in k:
                continue
            key = (_num(e.get("t")), 1 if e.get("on") else 0, _canon(e))
            if k not in out or key > out[k][0]:
                out[k] = (key, e)
    return {"v": 1, "b": {k: v[1] for k, v in out.items()}}


def merge_newest_pair(a, b):
    """[время, значение] — побеждает новее (имя Доктора)."""
    best = None
    for x in (a, b):
        if isinstance(x, list) and len(x) == 2 and (
                best is None or (_num(x[0]), _canon(x[1])) > (_num(best[0]), _canon(best[1]))):
            best = x
    return best


def merge_data(a, b):
    a, b = _obj(a), _obj(b)
    out = {
        "progress": merge_progress(a.get("progress"), b.get("progress")),
        "bookmarks": merge_bookmarks(a.get("bookmarks"), b.get("bookmarks")),
        "doctor": merge_newest_pair(a.get("doctor"), b.get("doctor")),
        "removed": {},
        "settings": {},
    }
    for src in (_obj(a.get("removed")), _obj(b.get("removed"))):
        for k, t in src.items():
            out["removed"][k] = max(_num(t), out["removed"].get(k, 0))
    for src in (_obj(a.get("settings")), _obj(b.get("settings"))):
        for k, v in src.items():
            cur = out["settings"].get(k)
            if isinstance(v, list) and len(v) == 2 and (
                    cur is None or (_num(v[0]), _canon(v[1])) > (_num(cur[0]), _canon(cur[1]))):
                out["settings"][k] = v
    return out


def flat_data(d):
    """Слитые данные по отдельным записям: ключ -> каноничное значение."""
    f = {}
    p = d["progress"]
    for fld in ("read", "unread", "pos"):
        for k, v in p[fld].items():
            f[(fld, k)] = _canon(v)
    if p.get("last") is not None:
        f[("last",)] = _canon(p["last"])
    for k, v in d["bookmarks"]["b"].items():
        f[("b", k)] = _canon(v)
    if d.get("doctor") is not None:
        f[("doctor",)] = _canon(d["doctor"])
    for k, v in d["removed"].items():
        f[("rm", k)] = _canon(v)
    for k, v in d["settings"].items():
        f[("s", k)] = _canon(v)
    return f


def partial_data(d, keys):
    """Только перечисленные записи, в форме данных (для merge_data на клиенте)."""
    p = d["progress"]
    out = {"progress": {"v": 1, "read": {}, "unread": {}, "pos": {}, "last": None},
           "bookmarks": {"v": 1, "b": {}}, "doctor": None, "removed": {}, "settings": {}}
    op = out["progress"]
    for key in keys:
        kind = key[0]
        if kind in ("read", "unread", "pos"):
            if key[1] in p[kind]:
                op[kind][key[1]] = p[kind][key[1]]
        elif kind == "last":
            op["last"] = p.get("last")
        elif kind == "b":
            if key[1] in d["bookmarks"]["b"]:
                out["bookmarks"]["b"][key[1]] = d["bookmarks"]["b"][key[1]]
        elif kind == "doctor":
            out["doctor"] = d.get("doctor")
        elif kind == "rm":
            if key[1] in d["removed"]:
                out["removed"][key[1]] = d["removed"][key[1]]
        elif kind == "s":
            if key[1] in d["settings"]:
                out["settings"][key[1]] = d["settings"][key[1]]
    # «последняя история» берётся слиянием только вместе со своим местом
    if op["last"] is not None and op["last"] in p["pos"]:
        op["pos"][op["last"]] = p["pos"][op["last"]]
    return out


def data_counts(d):
    p = _obj(_obj(d).get("progress"))
    return "прочитано %d, позиций %d, закладок %d" % (
        len(_obj(p.get("read"))), len(_obj(p.get("pos"))),
        sum(1 for e in _obj(_obj(_obj(d).get("bookmarks")).get("b")).values() if isinstance(e, dict) and e.get("on")))


def data_from_file(obj):
    """Файл прогресса в любом из форматов: наш экспорт, progress.json, или vnProgress сайта."""
    obj = _obj(obj)
    if isinstance(obj.get("data"), dict):
        return obj["data"]
    if "read" in obj or "pos" in obj:
        return {"progress": obj}
    if any(k in obj for k in ("progress", "bookmarks")):
        return obj
    raise ValueError("это не файл прогресса")


class SyncError(Exception):
    def __init__(self, code, msg, extra=None):
        super().__init__(msg)
        self.code, self.msg, self.extra = code, msg, extra or {}


class SyncStore:
    """progress.json в памяти + рассылка изменений открытым вкладкам."""

    def __init__(self, path, lan_base=None):
        self.path = path
        self.backups = os.path.join(os.path.dirname(path), "progress_backups")
        self.lan_base = lan_base  # адрес читалки в домашней сети (для QR), если он есть
        self.lan_on = False       # слушает ли сервер домашнюю сеть (--lan)
        self.view = None          # «зеркало»: что сейчас на экране у ведущего (только в памяти)
        self.vseq = 0
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.seen = {}       # deviceId -> время последнего запроса (только в памяти)
        self.streams = {}    # deviceId -> сколько открыто SSE-подключений
        self.pver = 0        # растёт, когда кто-то подключился или отключился
        self.mtime = None
        self.state = None
        self.dirty = False
        self.save_timer = None
        with self.lock:
            self._load()

    # ------------------------------------------------------------ файл --
    def _fresh_state(self):
        return {"format": SYNC_FORMAT, "version": 2, "sid": secrets.token_hex(6), "rev": 0, "saved": 0,
                "devices": {}, "data": merge_data({}, {})}

    def _read_file(self):
        """Содержимое progress.json; None — файла нет. Битый файл откладывается в сторону."""
        try:
            with open(self.path, encoding="utf-8") as f:
                st = json.load(f)
            if not isinstance(st, dict) or st.get("format") != SYNC_FORMAT:
                raise ValueError("не тот формат")
            st["data"] = merge_data(st.get("data"), {})
            # от прежней схемы с ведущим устройством
            for k in ("lease", "goto", "where"):
                st.pop(k, None)
            for d in _obj(st.get("devices")).values():
                if isinstance(d, dict):
                    d.pop("imported", None)
            fresh = self._fresh_state()
            for k, v in fresh.items():
                st.setdefault(k, v)
            st["version"] = fresh["version"]
            if not isinstance(st["devices"], dict):
                st["devices"] = {}
            return st
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            # битый файл не затираем: откладываем в сторону и начинаем с пустого
            bad = self.path + ".broken-%d" % int(time.time())
            try:
                os.replace(self.path, bad)
                log("! progress.json не читается (%s), отложен как %s" % (e, os.path.basename(bad)))
            except OSError:
                pass
            return None

    def _new_epoch(self):
        self.epoch = secrets.token_hex(6)
        self.rev = int(self.state.get("rev") or 0)
        self.flat = flat_data(self.state["data"])
        self.krev = {}       # ключ записи -> ревизия, на которой она последний раз менялась
        self.kby = {}        # ключ записи -> устройство, которое её изменило
        self.cond.notify_all()

    def _load(self):
        st = self._read_file()
        self.state = st or self._fresh_state()
        try:
            self.mtime = os.path.getmtime(self.path)
        except OSError:
            self.mtime = None
        self._new_epoch()

    def _reload_if_changed(self):
        """progress.json поменяли снаружи (progress import): берём файл, не теряя своего."""
        try:
            m = os.path.getmtime(self.path)
        except OSError:
            m = None
        if m == self.mtime or (m is None and self.dirty):
            return
        st = self._read_file()
        self.mtime = m
        if st is None:
            return
        mine = self.state
        st["data"] = merge_data(st["data"], mine["data"])
        for dev, d in mine.get("devices", {}).items():
            st["devices"].setdefault(dev, d)
        st["rev"] = max(int(st.get("rev") or 0), self.rev) + 1
        self.state = st
        log("  прогресс: progress.json изменён снаружи, перечитан (%s)" % data_counts(st["data"]))
        self._new_epoch()
        self._save_later()

    def _backup(self, force=False):
        if not os.path.exists(self.path):
            return
        os.makedirs(self.backups, exist_ok=True)
        olds = sorted(f for f in os.listdir(self.backups) if f.startswith("progress-") and f.endswith(".json"))
        newest = os.path.getmtime(os.path.join(self.backups, olds[-1])) if olds else 0
        if force or time.time() - newest > BACKUP_EVERY:
            name = "progress-%s.json" % time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(self.path, os.path.join(self.backups, name))
            olds = sorted(set(olds + [name]))
        for f in olds[:-BACKUPS_KEEP]:
            try:
                os.remove(os.path.join(self.backups, f))
            except OSError:
                pass

    def _write(self, backup=False):
        st = self.state
        st["rev"] = self.rev
        st["saved"] = int(time.time() * 1000)
        try:
            self._backup(force=backup)
        except OSError as e:
            log("! резервная копия progress.json не сделана: %s" % e)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.path)
        self.mtime = os.path.getmtime(self.path)
        self.dirty = False

    def _save_later(self):
        self.dirty = True
        if self.save_timer is None:
            self.save_timer = threading.Timer(SAVE_DELAY, self.flush)
            self.save_timer.daemon = True
            self.save_timer.start()

    def flush(self):
        """Записать progress.json, если есть что (и при выходе из читалки)."""
        with self.lock:
            self.save_timer = None
            if not self.dirty:
                return
            try:
                self._write()
            except OSError as e:
                log("! progress.json не записан: %s (повторю)" % e)
                self.save_timer = threading.Timer(5, self.flush)
                self.save_timer.daemon = True
                self.save_timer.start()

    # ------------------------------------------------------- устройства --
    def _touch(self, dev, name=None, mobile=None):
        if not dev:
            return
        self.seen[dev] = time.time()
        devs = self.state.setdefault("devices", {})
        d = devs.get(dev)
        changed = False
        if d is None:
            d = devs[dev] = {"name": name or "Устройство", "mobile": bool(mobile), "first": int(time.time())}
            changed = True
            self.pver += 1
        if name and d.get("name") != name and not d.get("named"):
            d["name"] = name
            changed = True
        if mobile is not None and d.get("mobile") != bool(mobile):
            d["mobile"] = bool(mobile)
            changed = True
        if time.time() - _num(d.get("seen")) > 3600:  # «был на связи» — с точностью до часа
            d["seen"] = int(time.time())
            changed = True
        if changed:
            self._save_later()

    def _name(self, dev):
        return _obj(self.state["devices"].get(dev)).get("name") or "другое устройство"

    def _devices(self):
        now = time.time()
        out = []
        for dev, d in self.state["devices"].items():
            seen = self.seen.get(dev) or _num(d.get("seen")) or 0
            out.append({"dev": dev, "name": d.get("name"), "mobile": bool(d.get("mobile")),
                        "seen": int(seen * 1000),
                        "online": bool(self.streams.get(dev)) or now - seen < ONLINE_FOR})
        return sorted(out, key=lambda x: -x["seen"])

    # ---------------------------------------------------------- ответы --
    def _answer(self, epoch, since, extra=()):
        """Что клиенту не хватает: всё (другая эпоха) или записи новее его ревизии."""
        out = {"ok": True, "epoch": self.epoch, "rev": self.rev, "now": int(time.time() * 1000),
               "devices": self._devices(), "lan": self.lan_base, "lanOn": self.lan_on, "view": self.view}
        try:
            since = int(since)
        except (TypeError, ValueError):
            since = -1
        if epoch != self.epoch or since < 0 or since > self.rev:
            out["full"] = True
            out["data"] = self.state["data"]
            return out
        keys = {k for k, r in self.krev.items() if r > since} | set(extra)
        out["full"] = False
        if keys:
            out["data"] = partial_data(self.state["data"], keys)
            # кто последним сдвинул место в истории: для «Следовать за другим устройством»
            out["by"] = {k[1]: self.kby[k] for k in keys if k[0] == "pos" and k in self.kby}
        return out

    def _merge_in(self, incoming, dev):
        """Слить пришедшее; вернуть ключи, где у сервера не то, что прислали."""
        new = merge_data(self.state["data"], incoming)
        new_flat = flat_data(new)
        old_flat = self.flat
        changed = [k for k in set(new_flat) | set(old_flat) if new_flat.get(k) != old_flat.get(k)]
        if changed:
            self.rev += 1
            for k in changed:
                self.krev[k] = self.rev
                self.kby[k] = dev
            self.state["data"] = new
            self.flat = new_flat
            self._save_later()
            self.cond.notify_all()
        sent = flat_data(merge_data(incoming, {}))
        differs = set()
        for k, v in sent.items():
            if new_flat.get(k) != v:
                differs.add(k)
                # отметка «прочитано» проиграла «не прочитано» (или наоборот): отдать все три
                if k[0] in ("read", "unread", "pos"):
                    differs.update({("read", k[1]), ("unread", k[1]), ("pos", k[1])})
        return differs

    # ---------------------------------------------------------- запросы --
    def get(self, dev, name, mobile, epoch, since):
        with self.lock:
            self._reload_if_changed()
            self._touch(dev, name, mobile)
            return self._answer(epoch, since)

    def post(self, body):
        op = body.get("op")
        dev = body.get("dev")
        if not isinstance(dev, str) or not re.match(r"^[A-Za-z0-9_-]{8,64}$", dev):
            raise SyncError(400, "нет deviceId")
        with self.lock:
            self._reload_if_changed()
            self._touch(dev, body.get("name"), body.get("mobile"))
            if op in ("push", "import"):
                incoming = body.get("data")
                differs = self._merge_in(incoming, dev) if isinstance(incoming, dict) else set()
                if op == "import" or body.get("manual"):
                    try:
                        self._write(backup=True)  # загрузка из файла: копия «до» обязательно
                    except OSError as e:
                        log("! progress.json не записан: %s" % e)
                    log("  прогресс: «%s» загрузил прогресс из файла (%s)" % (self._name(dev), data_counts(self.state["data"])))
                return self._answer(body.get("epoch"), body.get("since"), differs)
            if op == "view":
                # зеркало: экран устройства, где было последнее действие. Порядок прихода
                # на сервер решает, чьё действие последнее (seq); на диск не пишется
                v = body.get("view")
                if not isinstance(v, dict) or len(json.dumps(v)) > 16384:
                    raise SyncError(400, "плохой view")
                self.vseq += 1
                self.view = dict(v, by=dev, seq=self.vseq, at=int(time.time() * 1000))
                self.pver += 1
                self.cond.notify_all()
                return {"ok": True, "seq": self.vseq, "now": int(time.time() * 1000)}
            if op == "rename":
                name = str(body.get("name") or "").strip()[:40]
                if not name:
                    raise SyncError(400, "пустое имя")
                self.state["devices"][dev]["name"] = name
                self.state["devices"][dev]["named"] = 1
                self.pver += 1
                self.cond.notify_all()
                self._save_later()
                return self._answer(body.get("epoch"), body.get("since"))
            raise SyncError(400, "неизвестная операция")

    # ------------------------------------------------------- SSE-поток --
    def attach(self, dev):
        with self.lock:
            self.seen[dev] = time.time()
            self.streams[dev] = self.streams.get(dev, 0) + 1
            self.pver += 1
            self.cond.notify_all()

    def detach(self, dev):
        with self.lock:
            self.seen[dev] = time.time()
            self.streams[dev] = self.streams.get(dev, 1) - 1
            if self.streams[dev] <= 0:
                self.streams.pop(dev, None)
            self.pver += 1
            self.cond.notify_all()

    def wait(self, dev, epoch, since, pver, timeout):
        """Ждать изменений новее (epoch, since) или смены состава устройств.
        Возвращает (ответ, pver) или (None, pver) по таймауту."""
        end = time.time() + timeout
        with self.lock:
            while True:
                self._reload_if_changed()
                if epoch != self.epoch or str(since) != str(self.rev) or pver != self.pver:
                    self.seen[dev] = time.time()
                    return self._answer(epoch, since), self.pver
                left = end - time.time()
                if left <= 0:
                    self.seen[dev] = time.time()
                    return None, pver
                # раз в 3 с — проверить, не поменяли ли progress.json снаружи
                self.cond.wait(min(left, 3))


def make_handler(root, fetcher, app, ru=None, sync=None, extra=None):
    gone = app.gone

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
            path = urlsplit(self.path).path
            if path == "/__sync":
                return self.sync_post()
            if path == "/__settings/api":
                return self.settings_post()
            self.plain(503, "offline copy", "text/plain")

        # ----------------------------------------------- /__settings --
        def home_ok(self):
            """Только домашние адреса и только со своей страницы (как /__sync)."""
            try:
                home = is_home(self.client_address[0])
            except ValueError:
                home = False
            origin = self.headers.get("Origin")
            if not home or (origin and urlsplit(origin).netloc != self.headers.get("Host")):
                self.sync_json(403, {"ok": False, "error": "forbidden"})
                return False
            return True

        def settings_page(self, body):
            if not self.home_ok():
                return
            if not os.path.exists(SETTINGS_HTML):
                return self.plain(404, "ru-settings.html not found", "text/plain", body)
            with open(SETTINGS_HTML, "rb") as f:
                self.send_bytes(f.read(), "text/html; charset=utf-8", body)

        def settings_get(self, body):
            if self.home_ok():
                self.sync_json(200, app.state(), body)

        def settings_post(self):
            if not self.home_ok():
                return
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self.sync_json(415, {"ok": False, "error": "нужен JSON"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(n).decode("utf-8")) if 0 < n <= 65536 else None
                if not isinstance(req, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                return self.sync_json(400, {"ok": False, "error": "битый запрос"})
            try:
                self.sync_json(200, app.post(req))
            except DataError as e:
                self.sync_json(400, {"ok": False, "error": str(e)})

        # -------------------------------------------------- /__sync --
        def sync_json(self, code, obj, body=True):
            self.plain(code, json.dumps(obj, ensure_ascii=False), "application/json", body)

        def sync_allowed(self):
            if not sync:
                self.sync_json(404, {"ok": False, "error": "синхронизация выключена (--no-sync)"})
                return False
            # только домашние адреса (LanServer и так отсекает остальных) и только своя страница:
            # чужой сайт в браузере не должен писать прогресс через localhost
            try:
                home = is_home(self.client_address[0])
            except ValueError:
                home = False
            origin = self.headers.get("Origin")
            if not home or (origin and urlsplit(origin).netloc != self.headers.get("Host")):
                self.sync_json(403, {"ok": False, "error": "forbidden"})
                return False
            return True

        def sync_get(self, query, body):
            if not self.sync_allowed():
                return
            q = parse_qs(query)
            one = lambda k: (q.get(k) or [None])[0]  # noqa: E731
            mob = one("mobile")
            ans = sync.get(one("dev"), one("name"), None if mob is None else mob == "1", one("epoch"), one("since"))
            self.sync_json(200, ans, body)

        def sync_stream(self, query):
            """GET /__sync/stream: Server-Sent Events, по событию на каждое изменение прогресса."""
            if not self.sync_allowed():
                return
            q = parse_qs(query)
            one = lambda k: (q.get(k) or [None])[0]  # noqa: E731
            dev = one("dev") or ""
            if not re.match(r"^[A-Za-z0-9_-]{8,64}$", dev):
                return self.sync_json(400, {"ok": False, "error": "нет deviceId"})
            epoch, since = one("epoch"), one("since")
            # переподключение EventSource: браузер сам присылает id последнего события
            last = self.headers.get("Last-Event-ID") or ""
            if ":" in last:
                epoch, since = last.split(":", 1)
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            sync.attach(dev)
            pver = -1
            try:
                self.wfile.write(b"retry: 2000\n\n")
                while True:
                    ans, pver = sync.wait(dev, epoch, since, pver, STREAM_PING)
                    if ans is None:
                        self.wfile.write(b": ping\n\n")
                        continue
                    epoch, since = ans["epoch"], ans["rev"]
                    msg = "id: %s:%d\ndata: %s\n\n" % (epoch, since, json.dumps(ans, ensure_ascii=False))
                    self.wfile.write(msg.encode("utf-8"))
            except (OSError, ValueError):
                pass  # вкладку закрыли
            finally:
                sync.detach(dev)

        def sync_post(self):
            if not self.sync_allowed():
                return
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self.sync_json(415, {"ok": False, "error": "нужен JSON"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 < n <= SYNC_MAX_BODY:
                return self.sync_json(413, {"ok": False, "error": "размер запроса"})
            try:
                req = json.loads(self.rfile.read(n).decode("utf-8"))
                if not isinstance(req, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                return self.sync_json(400, {"ok": False, "error": "битый JSON"})
            try:
                self.sync_json(200, sync.post(req))
            except SyncError as e:
                out = {"ok": False, "error": e.msg}
                out.update(e.extra)
                self.sync_json(e.code, out)
            except OSError as e:
                log("! progress.json не записан: %s" % e)
                self.sync_json(500, {"ok": False, "error": "не удалось записать progress.json: %s" % e})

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
            if path == "/__sync":
                return self.sync_get(parts.query, body)
            if path == "/__settings":
                return self.settings_page(body)
            if path == "/__settings/api":
                return self.settings_get(body)
            if path == "/__sync/stream":
                if not body:
                    return self.plain(200, "", "text/event-stream", False)
                return self.sync_stream(parts.query)
            if path.startswith(RU_PREFIX):
                return self.answer_ru(path[len(RU_PREFIX):], body)
            last = path.rsplit("/", 1)[-1]
            if "." not in last:
                path = "/" + page_html(path)
            disk = os.path.join(root, local_rel(path))
            if not disk.startswith(root) or os.path.isdir(disk):
                return self.plain(404, "not found", "text/plain", body)
            if not os.path.exists(disk) and extra:
                # докачанное лежит отдельно (данные могут быть в VHDX только для чтения)
                alt = os.path.join(extra, local_rel(path))
                if os.path.exists(alt) or app.fill:
                    disk = alt
            if not os.path.exists(disk) and app.fill and path not in gone:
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
            if path.endswith(".html") and (ru or sync):
                return self.send_ru_page(disk, body)
            self.send_file(disk, path, body)

        def answer_ru(self, rel, body):
            """/__ru/…: скрипт читалки (перевод и общий прогресс), список переводов и сами переводы."""
            if rel == "qrcode.js":
                # QR для «Открыть на телефоне», без интернета (qrcode-generator, MIT)
                if not os.path.exists(RU_QR):
                    return self.plain(404, "ru-qrcode.js not found", "text/plain", body)
                with open(RU_QR, "rb") as f:
                    return self.send_bytes(f.read(), "text/javascript; charset=utf-8", body)
            if rel == "ru-overlay.js":
                if not os.path.exists(RU_OVERLAY):
                    return self.plain(404, "ru-overlay.js not found", "text/plain", body)
                return self.send_bytes(open(RU_OVERLAY, "rb").read(), "text/javascript; charset=utf-8", body)
            if rel.startswith("fonts/"):
                disk = os.path.join(RU_FONTS, os.path.basename(rel))
                if not rel.endswith(".woff2") or not os.path.isfile(disk):
                    return self.plain(404, "no font", "text/plain", body)
                with open(disk, "rb") as f:
                    return self.send_bytes(f.read(), "font/woff2", body)
            if not ru:
                return self.plain(404, "russian mode is off", "text/plain", body)
            if rel == "index.json":
                return self.send_bytes(ru.index_json, "application/json; charset=utf-8", body)
            disk = ru.disk(rel)
            if not disk or not rel.endswith((".txt", ".json")) or not os.path.isfile(disk):
                return self.plain(404, "no translation", "text/plain", body)
            self.send_file(disk, "/" + rel, body)

        def send_ru_page(self, disk, body):
            """HTML-страница со вставленным ru-overlay.js; на диске файл не меняется."""
            with open(disk, "rb") as f:
                s = f.read().decode("utf-8", errors="replace")
            tag = RU_TAG % ("1" if ru else "0", "1" if sync else "0")
            if tag not in s:
                # сразу после скрипта копии (он в начале <head>), до скриптов сайта
                m = re.search(r"<head[^>]*>(?:\s*<script>/\* offline copy \*/.*?</script>)?", s, flags=re.I | re.S)
                s = (s[:m.end()] + tag + s[m.end():]) if m else tag + s
            self.send_bytes(s.encode("utf-8"), "text/html; charset=utf-8", body)

        def send_bytes(self, data, ctype, body):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            # не кэшировать: иначе после read.bat/read_ru.bat браузер покажет страницу другого режима
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if body:
                try:
                    self.wfile.write(data)
                except (ConnectionError, BrokenPipeError):
                    pass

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


# Адреса домашних сетей. Всем остальным --lan не отвечает: ни интернету (если на роутере
# вдруг проброшен порт), ни VPN вроде Radmin (26.x.x.x), который Windows считает «частной» сетью.
HOME_NETS = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def is_home(ip):
    a = ipaddress.ip_address(ip)
    return any(a in n for n in HOME_NETS)


class Tracking:
    """Помнит открытые соединения, чтобы при перезапуске сервера закрыть и их (SSE, keep-alive)."""
    conns = None

    def process_request(self, request, client_address):
        if self.conns is None:
            self.conns = set()
        self.conns.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        if self.conns is not None:
            self.conns.discard(request)
        super().shutdown_request(request)

    def drop_all(self):
        for s in list(self.conns or ()):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class LocalServer(Tracking, ThreadingHTTPServer):
    pass


class LanServer(Tracking, ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        # Windows иначе разрешает двум серверам занять один порт
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def verify_request(self, request, client_address):
        return is_home(client_address[0])


def lan_ips():
    """Адреса этого компьютера в домашней сети; первым — тот, что смотрит на роутер."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # UDP: ничего не отправляется, только выбор маршрута
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(found) if is_home(ip) and not ip.startswith("127.")]


def print_qr(text):
    """QR-код в консоли, если установлен пакет qrcode."""
    try:
        import qrcode
    except ImportError:
        log("(Чтобы здесь был QR-код: py -3 -m pip install qrcode)")
        return
    try:
        q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_L)
        q.add_data(text)
        q.make(fit=True)
        m = q.get_matrix()
        if len(m) % 2:
            m.append([False] * len(m[0]))
        # окно тёмное: рисуем светлые клетки, две строки кода в одной строке текста
        for a, b in zip(m[::2], m[1::2]):
            log("  " + "".join(" ▀▄█"[(not x) + 2 * (not y)] for x, y in zip(a, b)))
    except UnicodeEncodeError:
        log("(Это окно не умеет показывать QR-код, введите адрес вручную.)")


SETTINGS_HTML = os.path.join(SCRIPT_DIR, "ru-settings.html")


def progress_path():
    return os.path.join(arkdata.user_data_dir(), "progress.json")


def extra_dir():
    return os.path.join(arkdata.user_data_dir(), "extra")


def migrate_progress(data_root):
    """progress.json из папки данных (старое место) → user_data. Сливается, ничего не теряется."""
    old = os.path.join(data_root, "progress.json")
    if not os.path.isfile(old):
        return
    new = progress_path()
    if arkdata.same_path(old, new):
        return
    os.makedirs(os.path.dirname(new), exist_ok=True)
    if not os.path.exists(new):
        shutil.copy2(old, new)
        ob, nb = os.path.join(data_root, "progress_backups"), os.path.join(os.path.dirname(new), "progress_backups")
        if os.path.isdir(ob) and not os.path.exists(nb):
            shutil.copytree(ob, nb)
        log("Общий прогресс перенесён из папки данных в %s" % new)
    else:
        with open(old, encoding="utf-8-sig") as f:
            incoming = data_from_file(json.load(f))
        store = SyncStore(new)
        with store.lock:
            store.state["data"] = merge_data(store.state["data"], incoming)
            store.rev += 1
            store._write(backup=True)
        log("Прогресс из %s добавлен к %s" % (old, new))
    try:
        os.replace(old, old + ".moved-to-user_data")
    except OSError:
        pass  # только для чтения — не страшно: слияние ничего не портит


class App:
    """Сервер читалки: настройки на ходу, проверки данных, перезапуск со сменой пути."""

    def __init__(self, args):
        self.args = args
        self.boot = secrets.token_hex(4)
        self.gone = set()
        self.httpd = None
        self.jobs = None
        self.new_raw = None   # смена пути к данным: перезапуск с этим путём
        self.error = None     # почему не удалось сменить путь (покажет страница настроек)
        self.notice = None
        self.fill = False
        if not os.path.exists(arkdata.config_path()):
            try:  # настройки теперь живут в user_data\config.json (из старого config.json берётся data_dir)
                save_config(load_config())
            except OSError as e:
                log("! %s не записан: %s" % (arkdata.config_path(), e))
        self.read_config()

    def read_config(self):
        self.fill = bool(load_config().get("fill")) and not self.args.no_fill

    def state(self):
        cfg = load_config()
        root = DATA["root"]
        return {
            "ok": True, "boot": self.boot,
            "config": {"fill": bool(cfg.get("fill")), "quick_check": bool(cfg.get("quick_check")),
                       "data_dir": cfg.get("data_dir") or "", "config_file": arkdata.config_path()},
            "fill_now": self.fill, "fill_blocked": bool(self.args.no_fill),
            "data": {"root": root, "vhdx": DATA["vhdx"], "raw": DATA["raw"],
                     "manifest": bool(root) and os.path.exists(os.path.join(root, arkdata.MANIFEST))},
            "user_data": arkdata.user_data_dir(), "extra": extra_dir(),
            "job": self.jobs.status() if self.jobs else None,
            "vhdx_ref": cfg.get("vhdx_ref"), "vhdx_last": cfg.get("vhdx_last"),
            # относятся ли эталон и последний хэш к открытому VHDX (сравнение путей — здесь, а не в браузере)
            "vhdx_ref_here": bool(DATA["vhdx"]) and arkdata.same_path((cfg.get("vhdx_ref") or {}).get("path"), DATA["vhdx"]),
            "vhdx_last_here": bool(DATA["vhdx"]) and arkdata.same_path((cfg.get("vhdx_last") or {}).get("path"), DATA["vhdx"]),
            "error": self.error, "notice": self.notice,
        }

    def post(self, req):
        op = req.get("op")
        if op == "set":
            kw = {k: bool(req[k]) for k in ("fill", "quick_check") if k in req}
            if not kw:
                raise DataError("нечего менять")
            arkdata.update_config(**kw)
            self.read_config()
            self.gone.clear()
            if "fill" in kw:
                log("Настройки: докачка из интернета %s" % ("ВКЛ" if self.fill else "выкл"))
            return self.state()
        if op == "probe":
            return dict(arkdata.probe_path(req.get("path")), ok_req=True)
        if op == "set_path":
            pr = arkdata.probe_path(req.get("path"))
            if not pr.get("ok"):
                raise DataError(pr.get("message"))
            raw = pr["path"]  # полный путь в одном написании
            log("Настройки: новый путь к данным %s — перезапускаю сервер" % raw)
            self.new_raw = raw
            self.error = None
            threading.Timer(0.4, self.stop).start()
            return {"ok": True, "restarting": True, "boot": self.boot}
        if op == "check":
            mode = req.get("mode")
            if mode not in ("quick", "full", "vhdx"):
                raise DataError("неизвестная проверка")
            self.jobs.start(mode)
            return self.state()
        if op == "cancel":
            self.jobs.cancel()
            return self.state()
        if op == "save_ref":
            last = load_config().get("vhdx_last") or {}
            if not DATA["vhdx"] or not arkdata.same_path(last.get("path"), DATA["vhdx"]):
                raise DataError("сначала посчитайте хэш VHDX")
            arkdata.save_vhdx_ref(DATA["vhdx"], last["sha256"])
            return self.state()
        raise DataError("неизвестная операция")

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()


def serve(args):
    app = App(args)
    fixed_dir = getattr(args, "dir_fixed", None)
    first = True
    while True:
        if first:
            data_root = args.data  # уже найден в main()
        else:
            prev = DATA["raw"]
            try:
                data_root = open_data(app.new_raw)
                arkdata.update_config(data_dir=app.new_raw)
                app.notice = "Путь к данным сменён: %s" % app.new_raw
            except DataError as e:
                log("! Не удалось открыть новые данные: %s. Возвращаюсь к прежним." % e)
                app.error = "Не удалось открыть %s: %s. Остались прежние данные." % (app.new_raw, e)
                data_root = open_data(prev)
            app.new_raw = None
        args.data = data_root
        args.dir = fixed_dir or os.path.join(data_root, "arknights_offline")
        again = serve_once(args, app, first)
        first = False
        if not again:
            break
    if DATA["vhdx"]:
        st = {}
        try:
            st = arkdata.vhdx_status(DATA["vhdx"])
        except DataError:
            pass
        if st.get("attached") and ask_yes("Отключить диск %s (%s)?" % ((st.get("root") or "").rstrip("\\"), os.path.basename(DATA["vhdx"]))):
            try:
                arkdata.dismount_vhdx(DATA["vhdx"])
                log("Диск отключён.")
            except DataError as e:
                log("! Не отключился: %s" % e)


def serve_once(args, app, first):
    """Один запуск сервера. True — перезапустить (сменился путь к данным)."""
    root = os.path.abspath(args.dir)
    if not os.path.exists(os.path.join(root, "index.html")):
        log("В папке %s нет сайта. Сначала запустите: python arkoffline.py update" % root)
        if first:
            sys.exit(1)
    fetcher = Fetcher(args.site.rstrip("/"), args.assets.rstrip("/"), 4)
    app.boot = secrets.token_hex(4)  # новый запуск: страница настроек по нему понимает, что перезапуск прошёл
    app.gone.clear()
    app.read_config()
    ru = None
    if args.ru is not None:
        ru_root = os.path.abspath(args.ru_fixed or os.path.join(args.data, "game_ru"))
        if not os.path.isdir(ru_root):
            log("Папка перевода не найдена: %s" % ru_root)
            if first:
                sys.exit(1)
        elif not os.path.exists(RU_OVERLAY):
            log("Нет файла %s (он должен лежать рядом с arkoffline.py)" % RU_OVERLAY)
            sys.exit(1)
        else:
            ru = RuData(ru_root, root)
            log("Русский режим: %s (переведённых файлов: %d, имён: %d)" % (ru_root, len(ru.files), len(ru.names)))
    sync = None
    if not args.no_sync:
        if not os.path.exists(RU_OVERLAY):
            log("Нет файла %s — общий прогресс выключен" % RU_OVERLAY)
        else:
            migrate_progress(args.data)
            sync = SyncStore(progress_path())
    app.jobs = arkdata.Jobs(args.data, DATA["vhdx"])
    extra = extra_dir()
    handler = make_handler(root, fetcher, app, ru, sync, extra)
    port = args.port
    # с --lan порт не подбираем: правило брандмауэра выдано на конкретный.
    # При перезапуске — тот же порт (страницы переподключатся сами), ждём, пока он освободится
    tries = 40 if not first else (1 if args.lan else 20)
    for _ in range(tries):
        try:
            if args.lan:
                httpd = LanServer(("0.0.0.0", port), handler)
            else:
                httpd = LocalServer(("127.0.0.1", port), handler)
            break
        except OSError:
            if first and not args.lan:
                port += 1
            else:
                time.sleep(0.25)
    else:
        if args.lan or not first:
            log("Порт %d занят. Закройте другое окно читалки или укажите --port (и правило брандмауэра для него)." % args.port)
        else:
            log("Не удалось занять порт")
        sys.exit(1)
    args.port = port
    httpd.daemon_threads = True
    app.httpd = httpd
    url = "http://localhost:%d/" % port
    log("Офлайн-копия открыта: %s" % url)
    log("Данные: %s%s" % (args.data, " (VHDX %s, только чтение)" % DATA["vhdx"] if DATA["vhdx"] else ""))
    log("Изменяемое (прогресс, настройки, докачанное): %s" % arkdata.user_data_dir())
    if sync:
        st = sync.state
        log("Общий прогресс: %s (%s)" % (sync.path, data_counts(st["data"]) if st.get("rev") else "пока пусто"))
        # QR в меню читалки: только домашний адрес 192.168.x.x (не VPN), даже если
        # страницу открыли через localhost. Без --lan телефон его не откроет: меню предупредит
        found = lan_ips()
        home = [ip for ip in found if ip.startswith("192.168.")] or found
        if home:
            sync.lan_base = "http://%s:%d" % (home[0], port)
        sync.lan_on = bool(args.lan)
    if args.lan and first:
        ips = lan_ips()
        if ips:
            phone = "http://%s:%d/" % (ips[0], port)
            log("")
            log("С телефона в той же сети Wi-Fi:  %s" % phone)
            log("")
            print_qr(phone)
            log("")
            if ips[1:]:
                log("Другие адреса этого компьютера: " + ", ".join("http://%s:%d/" % (ip, port) for ip in ips[1:]))
            log("Не открывается? Нужно разрешение в брандмауэре Windows, см. README.md, «Чтение с телефона».")
        else:
            log("Адрес в домашней сети не найден: проверьте, что компьютер подключён к роутеру.")
    log("Докачка недостающих файлов из интернета: %s (меню RU → «Настройки»)" % ("ВКЛ" if app.fill else "выкл"))
    cfg = load_config()
    if cfg.get("quick_check") and os.path.exists(os.path.join(args.data, arkdata.MANIFEST)):
        log("Быстрая проверка данных (размеры и наличие файлов) идёт в фоне...")
        app.jobs.start("quick", announce=True)
    if first:
        log("Окно не закрывайте, пока читаете. Остановить: Ctrl+C.")
        if not args.no_browser:
            threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        app.new_raw = None
    finally:
        app.jobs.cancel()
        if sync:
            sync.flush()
        httpd.drop_all()
        httpd.server_close()
    return app.new_raw is not None


PACK_SKIP_DIRS = {"__pycache__"}
PACK_SKIP_EXT = (".part", ".tmp")


def walk_data(src):
    for dp, dn, fn in os.walk(src):
        dn[:] = [d for d in dn if d not in PACK_SKIP_DIRS]
        for f in fn:
            if not f.endswith(PACK_SKIP_EXT):
                yield os.path.join(dp, f)


def pack(args):
    """Папка ДАННЫХ для флешки: копия data_dir (новое и изменившееся), маркер и README."""
    src = args.data
    log("Папка данных: %s\nСчитаю размер..." % src)
    files, total, video = [], 0, 0
    for p in walk_data(src):
        try:
            size = os.path.getsize(p)
        except OSError:
            continue
        is_video = p.lower().endswith(".mp4")
        files.append((p, size, is_video))
        total += size
        video += size if is_video else 0
    log("Всего: %s (%d файлов)" % (human(total), len(files)))
    log("  из них видео .mp4: %s; без видео: %s" % (human(video), human(total - video)))
    if not args.target:
        return
    dst = os.path.abspath(args.target)
    nc = os.path.normcase
    if nc(dst) == nc(src) or nc(dst).startswith(nc(src) + os.sep) or nc(src).startswith(nc(dst) + os.sep):
        log("Папка назначения не может быть внутри папки данных (и наоборот).")
        sys.exit(1)
    if args.no_video:
        files = [f for f in files if not f[2]]
        log("Без видео .mp4 (читалка докачает ролик из интернета, если он есть).")
    todo, need = [], 0
    for p, size, _v in files:
        q = os.path.join(dst, os.path.relpath(p, src))
        try:
            st = os.stat(q)
            if st.st_size == size and int(st.st_mtime) == int(os.path.getmtime(p)):
                continue  # уже скопирован раньше
        except OSError:
            pass
        todo.append((p, q, size))
        need += size
    os.makedirs(dst, exist_ok=True)
    free = shutil.disk_usage(dst).free
    log("Нужно скопировать: %s (%d файлов); свободно на диске назначения: %s" % (human(need), len(todo), human(free)))
    if need > free:
        log("Не хватает места. Попробуйте pack_data.bat <папка> /novideo")
        sys.exit(1)
    done, last = 0, time.monotonic()
    for i, (p, q, size) in enumerate(todo, 1):
        os.makedirs(os.path.dirname(q), exist_ok=True)
        shutil.copy2(p, q + ".part")
        os.replace(q + ".part", q)
        done += size
        if time.monotonic() - last > 3 or i == len(todo):
            last = time.monotonic()
            log("  %d/%d файлов, %s/%s" % (i, len(todo), human(done), human(need)))
    ensure_marker(dst)
    got = sum(os.path.getsize(p) for p in walk_data(dst))
    log("Готово: %s — %s.\nНа другом компьютере: склонируйте код и запустите read.bat, он найдёт эту папку сам." % (dst, human(got)))


def progress_cli(args):
    if args.data:
        migrate_progress(args.data)
    store = SyncStore(progress_path())
    st = store.state
    if args.action == "info":
        log("Файл: %s" % store.path)
        log("Версия: %d; %s" % (st.get("rev", 0), data_counts(st["data"])))
        log("Устройства:")
        for d in store._devices():
            seen = d["seen"] and time.strftime("%Y-%m-%d %H:%M", time.localtime(d["seen"] / 1000))
            log("  - %s%s%s" % (d["name"], " (телефон)" if d["mobile"] else "", ", был на связи " + seen if seen else ""))
        return
    if not args.file:
        log("Укажите файл: python arkoffline.py progress %s файл.json" % args.action)
        sys.exit(1)
    if args.action == "export":
        out = {"format": SYNC_FORMAT + "-export", "version": 1, "exported": int(time.time() * 1000), "data": st["data"]}
        with open(args.file, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        log("Сохранено: %s (%s)" % (args.file, data_counts(st["data"])))
        return
    with open(args.file, encoding="utf-8-sig") as f:
        incoming = data_from_file(json.load(f))
    with store.lock:
        before = data_counts(st["data"])
        st["data"] = merge_data(st["data"], incoming)
        store.rev += 1
        store._write(backup=True)
    log("Добавлено из %s.\n  было:  %s\n  стало: %s" % (args.file, before, data_counts(st["data"])))
    log("Если читалка запущена, она подхватит это сама (в течение нескольких секунд).")


# ----------------------------------------------------------------- CLI --

def main():
    ap = argparse.ArgumentParser(description="Офлайн-копия arknights.timo.beer")
    sub = ap.add_subparsers(dest="cmd")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", help="папка данных или .vhdx (по умолчанию data_dir из user_data\\config.json)")
    common.add_argument("--dir", help="папка копии сайта (по умолчанию arknights_offline в папке данных)")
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
    sv.add_argument("--no-fill", action="store_true", help="не докачивать недостающее, даже если включено в настройках")
    sv.add_argument("--no-browser", action="store_true", help="не открывать браузер")
    sv.add_argument("--lan", action="store_true", help="пускать устройства из домашней сети (телефон по Wi-Fi)")
    sv.add_argument("--ru", metavar="ПАПКА", nargs="?", const="",
                    help="русский режим; без ПАПКИ — game_ru в папке данных")
    sv.add_argument("--no-sync", action="store_true", help="не вести общий прогресс (progress.json)")

    pg = sub.add_parser("progress", parents=[common], help="общий прогресс: info / export ФАЙЛ / import ФАЙЛ")
    pg.add_argument("action", choices=["info", "export", "import"])
    pg.add_argument("file", nargs="?")

    sub.add_parser("find-data", help="найти папку данных по маркеру ARKNIGHTS_DATA и записать в config.json")

    pk = sub.add_parser("pack", parents=[common], help="скопировать папку данных на флешку (или только посчитать размер)")
    pk.add_argument("target", nargs="?", help="куда (например E:\\ARKNIGHTS_DATA); без него — только размер")
    pk.add_argument("--no-video", action="store_true", help="без видео .mp4")

    pa = sub.add_parser("paths", parents=[common], help="где данные и user_data (для make_vhdx)")
    pa.add_argument("--json", action="store_true")
    pa.add_argument("--size", action="store_true", help="посчитать размер данных")
    um = sub.add_parser("user-data-migrate", parents=[common], help="перенести progress.json из папки данных в user_data")
    mf = sub.add_parser("manifest", help="записать manifest.sha256 в корень данных")
    mf.add_argument("root")
    vh = sub.add_parser("vhdx-hash", help="SHA-256 VHDX-файла целиком (эталон для проверки)")
    vh.add_argument("file")
    vh.add_argument("--no-save", action="store_true", help="не сохранять как эталон")
    vh.add_argument("--manifest", help="общий хэш manifest.sha256 внутри образа (сохраняется в эталон)")
    sd = sub.add_parser("set-data", help="записать путь к данным (папка или .vhdx) в настройки")
    sd.add_argument("path")
    ck = sub.add_parser("check", parents=[common], help="сверить данные с manifest.sha256")
    ck.add_argument("--full", action="store_true", help="SHA-256 каждого файла (иначе только размеры)")
    ck.add_argument("--vhdx", action="store_true", help="хэш VHDX-файла целиком и сравнение с эталоном")
    del um

    args = ap.parse_args()
    if args.cmd == "paths":
        raw = args.data or load_config().get("data_dir") or DEFAULT_DATA
        p = abs_data(raw)
        out = {"data_dir": p, "folder": os.path.isdir(p) and not arkdata.is_vhdx(p), "vhdx": arkdata.is_vhdx(p),
               "user_data": arkdata.user_data_dir(), "config": arkdata.config_path()}
        if args.size and out["folder"]:
            files = arkdata.data_files(p)
            out.update(files=len(files), bytes=sum(f[2] for f in files),
                       alloc=sum(-(-f[2] // 4096) * 4096 + 1024 for f in files) + (64 << 20))
        print(json.dumps(out, ensure_ascii=False) if args.json else "\n".join("%s: %s" % kv for kv in out.items()))
        return
    if args.cmd == "user-data-migrate":
        migrate_progress(abs_data(args.data or load_config().get("data_dir") or DEFAULT_DATA))
        log("user_data: %s" % arkdata.user_data_dir())
        return
    if args.cmd == "manifest":
        arkdata.write_manifest(args.root)
        return
    if args.cmd == "vhdx-hash":
        arkdata.cli_hash_vhdx(args.file, save=not args.no_save, manifest=args.manifest)
        return
    if args.cmd == "set-data":
        pr = arkdata.probe_path(args.path)
        log(pr["message"])
        if not pr["ok"]:
            sys.exit(1)
        arkdata.update_config(data_dir=pr["path"])
        log("Записано в %s: data_dir = %s" % (arkdata.config_path(), pr["path"]))
        return
    if args.cmd == "find-data":
        found = find_data_dirs()
        if not found:
            log("Не нашлось ни одной папки с файлом %s." % MARKER)
            sys.exit(1)
        pick = choose_data_dir(found)
        if pick:
            cfg = load_config()
            cfg["data_dir"] = pick
            save_config(cfg)
            log("Записано в config.json: data_dir = %s" % pick)
        return
    if args.cmd == "serve":
        args.ru_fixed = args.ru
        args.dir_fixed = args.dir  # задан ключом --dir; иначе папка сайта берётся из данных при каждом (пере)запуске
    if args.cmd == "update":
        raw = args.data or load_config().get("data_dir") or DEFAULT_DATA
        if arkdata.is_vhdx(abs_data(raw)):
            log("Данные в VHDX (только чтение): обновлять нужно папку данных, а потом упаковать её заново\n"
                "(tools\\make_vhdx.bat). Укажите папку: python arkoffline.py update --data <папка>")
            sys.exit(1)
    if args.cmd == "progress":
        args.data = abs_data(args.data) if args.data else None
    if args.cmd in ("update", "serve", "pack", "check"):
        args.data = resolve_data_dir(args.data, create=args.cmd == "update")
        if not args.dir:
            args.dir = os.path.join(args.data, "arknights_offline")
    if args.cmd == "progress":
        progress_cli(args)
    elif args.cmd == "check":
        jobs = arkdata.Jobs(args.data, DATA["vhdx"])
        try:
            jobs.start("vhdx" if args.vhdx else "full" if args.full else "quick")
        except DataError as e:
            log(str(e))
            sys.exit(1)
        while jobs.status()["state"] == "running":
            time.sleep(0.5)
        st = jobs.status()
        if st["state"] != "done":
            log("Проверка не удалась: %s" % st.get("error"))
            sys.exit(1)
        res = st["result"]
        log(arkdata.summary(st["result"].get("full") is not None and ("full" if res.get("full") else "quick") or "vhdx", res))
        for k, name in (("changed", "изменён"), ("missing", "нет"), ("extra", "лишний")):
            for rel in res.get(k, [])[:50]:
                log("  %s: %s" % (name, rel))
        sys.exit(0 if res.get("ok") is not False else 2)
    elif args.cmd == "pack":
        pack(args)
    elif args.cmd == "update":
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
