# -*- coding: utf-8 -*-
"""Обвязка браузерных тестов офлайн-читалки (этап 4).

Reader     — моя программа (arkoffline.py serve) отдельным процессом на 127.0.0.1,
             со своей временной папкой данных и user_data.
SiteCopy   — временная копия site_sample из жёстких ссылок. Портить можно только её:
             файл сначала удаляется (рвётся ссылка), потом пишется новый, поэтому
             site_sample не меняется. Это проверяется контрольными суммами в конце прогона.
Watch      — наблюдение за страницей: консоль, исключения JS, ответы с ошибкой,
             запросы наружу (они блокируются и записываются).
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import unquote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "site_sample")
PY = sys.executable

sys.path.insert(0, os.path.join(ROOT, "training_site"))
from sample_source import local_rel  # noqa: E402  (кодирование имён как в arkoffline.py)

# Настройки читателя, которые выставляет и сам пользователь: окно приветствия уже видел,
# спойлеры показываются (иначе сайт прячет непрочитанных операторов).
READER_PREFS = ("try{localStorage.setItem('welcomeSeen','1');localStorage.setItem('setupSeen','1');localStorage.setItem('hideSpoilers','0')}catch(e){}")

MESSAGE_WORDS = ["ошибк", "не удалось", "не найден", "нет связи", "недоступ", "не загруз", "нет файла",
                 "нет в файлах", "страницы здесь нет", "не скачано", "офлайн", "подключитесь",
                 "error", "not found", "failed", "offline", "couldn't", "could not", "unavailable", "missing"]


def free_port(start, taken=()):
    for port in range(start, start + 300):
        if port in taken:
            continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("нет свободных портов")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_full_index = None


def full_index():
    """Пути всех файлов полной копии сайта (из site_sample/_state/full_index.txt)."""
    global _full_index
    if _full_index is None:
        with open(os.path.join(SAMPLE, "_state", "full_index.txt"), encoding="utf-8") as f:
            _full_index = {line.strip() for line in f if line.strip()}
    return _full_index


_site_lists = None


def site_lists():
    """Что сайт сам перечисляет для скачивания: списки файлов страниц (offline/en/*.json)
    и sitecore.json. Возвращает (перечислено, отмечено как отсутствующее)."""
    global _site_lists
    if _site_lists is None:
        listed, absent = set(), set()
        folder = os.path.join(SAMPLE, "offline", "en")
        for name in os.listdir(folder):
            try:
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    m = json.load(f)
            except (OSError, ValueError):
                continue
            listed.update(rel_of(x[0]) for x in m.get("files", []))
            absent.update(rel_of(x) for x in m.get("absent", []))
        try:
            with open(os.path.join(SAMPLE, "json", "sitecore.json"), encoding="utf-8") as f:
                listed.update(rel_of("/" + p) for p in (json.load(f).get("files") or {}))
        except (OSError, ValueError):
            pass
        _site_lists = (listed, absent)
    return _site_lists


def rel_of(urlpath):
    return local_rel(unquote(urlpath)).replace(os.sep, "/")


# ----------------------------------------------------------------- копия --

class SiteCopy:
    """Временная копия site_sample из жёстких ссылок; изменения только через remove/replace."""

    touched = set()  # пути site_sample, к копиям которых прикасались (для сверки в конце)

    def __init__(self, base):
        self.root = os.path.join(str(base), "site")
        self.changed = {}  # rel -> что сделано
        for r, ds, fs in os.walk(SAMPLE):
            rel_dir = os.path.relpath(r, SAMPLE)
            os.makedirs(os.path.join(self.root, rel_dir), exist_ok=True)
            for f in fs:
                src = os.path.join(r, f)
                dst = os.path.join(self.root, rel_dir, f)
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copy2(src, dst)

    def path(self, rel):
        return os.path.join(self.root, rel.replace("/", os.sep))

    def remove(self, rel):
        p = self.path(rel)
        assert os.path.isfile(p), "в выборке нет файла %s" % rel
        SiteCopy.touched.add(rel)
        os.unlink(p)
        self.changed[rel] = "удалён"

    def replace(self, rel, data, what):
        p = self.path(rel)
        assert os.path.isfile(p), "в выборке нет файла %s" % rel
        SiteCopy.touched.add(rel)
        os.unlink(p)               # рвём жёсткую ссылку: site_sample не меняется
        with open(p, "wb") as f:
            f.write(data)
        self.changed[rel] = what


# --------------------------------------------------------------- программа --

class Reader:
    """arkoffline.py serve отдельным процессом. Порт берётся из строки «Офлайн-копия открыта»."""

    def __init__(self, app_version, site_dir, work, fill=False, source=None, sync=True):
        self.app = os.path.join(ROOT, "app", app_version, "arkoffline.py")
        self.site_dir = os.path.abspath(site_dir)
        self.work = os.path.abspath(str(work))
        self.fill = fill
        self.source = source
        self.sync = sync
        self.proc = None
        self.port = None
        self.lines = []
        self._ready = threading.Event()

    @property
    def base(self):
        return "http://127.0.0.1:%d" % self.port

    def start(self, timeout=30):
        data = os.path.join(self.work, "data")
        user = os.path.join(self.work, "user_data")
        os.makedirs(data, exist_ok=True)
        os.makedirs(user, exist_ok=True)
        with open(os.path.join(data, "ARKNIGHTS_DATA"), "w", encoding="utf-8") as f:
            f.write("test data folder\n")
        with open(os.path.join(user, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"data_dir": data, "fill": self.fill, "quick_check": False}, f)
        port = free_port(8120)
        cmd = [PY, "-u", self.app, "serve", "--data", data, "--dir", self.site_dir, "--no-browser",
               "--port", str(port)]
        if not self.fill:
            cmd.append("--no-fill")
        if not self.sync:
            cmd.append("--no-sync")
        if self.source:
            cmd += ["--site", self.source.site_url, "--assets", self.source.assets_url]
        env = dict(os.environ, ARK_USER_DATA=user, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        self.cmd = cmd
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, env=env, cwd=self.work,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._read, daemon=True).start()
        if not self._ready.wait(timeout) or self.port is None:
            self.stop()
            raise RuntimeError("программа не запустилась:\n" + "\n".join(self.lines))
        return self

    def _read(self):
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            self.lines.append(line)
            m = re.search(r"Офлайн-копия открыта: http://localhost:(\d+)/", line)
            if m:
                self.port = int(m.group(1))
                self._ready.set()
        self._ready.set()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        if self.alive():
            self.proc.kill()
            self.proc.wait(10)

    def log_text(self):
        return "\n".join(self.lines)


# ------------------------------------------------------------- наблюдение --

class Watch:
    """Всё, что важно тесту, про одну вкладку."""

    def __init__(self, context, base):
        self.base = base
        self.console = []      # (тип, текст)
        self.page_errors = []  # необработанные исключения JS
        self.failed = []       # (код или ошибка, url)
        self.external = []     # запросы не к 127.0.0.1:порт (заблокированы)
        self.requests = 0
        self.ok = []           # url успешных ответов (performance хранит только 250 записей)
        context.route("**/*", self._route)

    def _route(self, route):
        url = route.request.url
        if url.startswith(self.base + "/") or url == self.base or url.startswith(("data:", "blob:")):
            self.requests += 1
            return route.continue_()
        self.external.append(url)
        return route.abort()

    def attach(self, page):
        page.on("console", lambda m: self.console.append((m.type, m.text[:300])))
        page.on("pageerror", lambda e: self.page_errors.append(str(e)[:300]))
        page.on("response", lambda r: self.failed.append((r.status, r.url)) if r.status >= 400
                else self.ok.append(r.url))
        page.on("requestfailed", lambda r: self.failed.append((r.failure or "failed", r.url))
                if r.url.startswith(self.base) else None)
        return page

    def classify(self, injected=()):
        """Разбор неудачных запросов: откуда ошибка."""
        out = []
        sample_has = lambda rel: os.path.exists(os.path.join(SAMPLE, rel.replace("/", os.sep)))  # noqa: E731
        for code, url in self.failed:
            path = urlsplit(url).path
            rel = rel_of(path)
            listed, absent = site_lists()
            if rel in injected:
                kind = "сбой теста"
            elif path.startswith("/cdn-cgi/"):
                kind = "служебный адрес Cloudflare"
            elif isinstance(code, str) and "ERR_ABORTED" in code:
                kind = "запрос отменён страницей"
            elif code == 404 and rel in full_index() and not sample_has(rel):
                kind = "нет в выборке"
            elif code == 404 and rel in absent:
                kind = "сайт сам отмечает файл как отсутствующий"
            elif code == 404 and rel not in listed:
                kind = "сайт просит файл, которого нет в его списках"
            elif code == 404:
                kind = "есть в списках сайта, но не скачан"
            else:
                kind = "другое"
            out.append({"code": code, "path": unquote(path), "kind": kind})
        return out

    def js_errors(self):
        """Ошибки консоли, кроме «Failed to load resource» (они разобраны в classify)."""
        return [t for k, t in self.console if k == "error" and not t.startswith("Failed to load resource")]


def visible_text(page):
    try:
        return page.evaluate("document.body ? document.body.innerText : ''")
    except Exception:  # noqa: BLE001
        return ""


def responsive(page, timeout=5000):
    """Страница отвечает: скрипт выполняется за timeout мс."""
    t0 = time.monotonic()
    try:
        page.wait_for_function("1", timeout=timeout)
        page.evaluate("1+1")
        return True, time.monotonic() - t0
    except Exception:  # noqa: BLE001
        return False, time.monotonic() - t0


def find_message(text):
    low = text.lower()
    return [w for w in MESSAGE_WORDS if w in low]
