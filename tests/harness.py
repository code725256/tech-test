# -*- coding: utf-8 -*-
"""Обвязка для тестов: загрузка версии скрипта, виртуальные паузы, запуск команд.

Паузы настраиваются без правки кода приложения:
  * time.sleep/time.monotonic внутри модуля заменяются «виртуальными часами»:
    sleep(60) не ждёт 60 секунд, а сдвигает виртуальное время на 60 с.
    Так тест проверяет, СКОЛЬКО программа собиралась ждать, и не ждёт сам.
  * таймаут сетевых запросов ограничивается значением ARK_TEST_TIMEOUT
    (по умолчанию 1 с) — зависание сервера проверяется за секунды, а не за минуту.
"""
import contextlib
import importlib.util
import inspect
import io
import os
import socket
import sys
import threading
import time
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_TIMEOUT = float(os.environ.get("ARK_TEST_TIMEOUT", "1.0"))


def load_app(version):
    folder = os.path.join(ROOT, "app", version)
    path = os.path.join(folder, "arkoffline.py")
    spec = importlib.util.spec_from_file_location("arkoffline_%s" % version, path)
    mod = importlib.util.module_from_spec(spec)
    # новая версия импортирует arkdata.py из своей папки: берём именно её копию
    sys.modules.pop("arkdata", None)
    sys.path.insert(0, folder)
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(folder)
        sys.modules.pop("arkdata", None)
    return mod


class VirtualClock:
    """Подменяет модуль time внутри приложения. Реального ожидания почти нет."""

    def __init__(self):
        self.lock = threading.Lock()
        self.offset = 0.0
        self.slept = 0.0           # сколько всего «проспала» программа
        self.calls = []            # отдельные паузы

    def monotonic(self):
        with self.lock:
            return time.monotonic() + self.offset

    def sleep(self, d):
        d = max(0.0, float(d))
        with self.lock:
            self.offset += d
            self.slept += d
            self.calls.append(d)
        time.sleep(0.001)

    def time(self):
        return time.time()

    def reset(self):
        with self.lock:
            self.slept = 0.0
            self.calls = []


def install(mod, monkeypatch, timeout=APP_TIMEOUT):
    """Ставит виртуальные часы и потолок сетевого таймаута в модуль приложения."""
    clock = VirtualClock()
    monkeypatch.setattr(mod, "time", clock)
    real_urlopen = mod.urlopen

    def capped_urlopen(req, timeout=None, **kw):
        t = timeout if timeout is not None else 60
        return real_urlopen(req, timeout=min(t, APP_TIMEOUT), **kw)

    monkeypatch.setattr(mod, "urlopen", capped_urlopen)
    return clock


def free_port(start=8100, taken=()):
    """Первый свободный порт начиная со start (правило проекта: 8100 и выше)."""
    for port in range(start, start + 400):
        if port in taken:
            continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("нет свободных портов")


class Result:
    def __init__(self, error, output, elapsed):
        self.error, self.output, self.elapsed = error, output, elapsed

    def __repr__(self):
        return "Result(error=%r)\n%s" % (self.error, self.output)


def run_cli(mod, args):
    """Запускает main() приложения как из командной строки, ловит вывод и исключения."""
    buf = io.StringIO()
    old = sys.argv
    sys.argv = ["arkoffline.py"] + list(args)
    t0 = time.monotonic()
    err = None
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            mod.main()
    except BaseException as e:  # noqa: BLE001 — тесту важен любой исход
        err = e
    finally:
        sys.argv = old
    return Result(err, buf.getvalue(), time.monotonic() - t0)


def update(mod, mirror, site, *extra):
    return run_cli(mod, ["update", "--dir", str(mirror), "--site", site.site_url,
                         "--assets", site.assets_url, "--rate", "1000"] + list(extra))


class ServeState:
    """Адаптер для новой версии: make_handler(root, fetcher, app, ru, sync, extra) берёт из app
    только fill (докачивать ли) и gone (что уже признано отсутствующим). Так их задаёт и serve."""

    def __init__(self, fill):
        self.fill = fill
        self.gone = set()


def make_handler(mod, root, fetcher, fill):
    """Обработчик serve для любой версии. Старая: make_handler(root, fetcher, fill).
    Новая: make_handler(root, fetcher, app, ru, sync, extra) — как в serve_once: русский режим
    и общий прогресс выключены, докачанное складывается в отдельную папку extra (как user_data\\extra)."""
    params = list(inspect.signature(mod.make_handler).parameters)
    if params[:3] == ["root", "fetcher", "fill"]:
        return mod.make_handler(root, fetcher, fill)
    extra = root.rstrip("\\/") + "_extra"
    os.makedirs(extra, exist_ok=True)
    return mod.make_handler(root, fetcher, ServeState(fill), None, None, extra)


@contextlib.contextmanager
def serving(mod, root, site, fill=True):
    """Локальный сервер приложения (команда serve) в отдельном потоке."""
    fetcher = mod.Fetcher(site.site_url, site.assets_url, 8)
    handler = make_handler(mod, os.path.abspath(str(root)), fetcher, fill)
    port = free_port(8100, taken=site.ports)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    httpd.daemon_threads = True
    th = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    th.start()
    try:
        yield "http://127.0.0.1:%d" % port
    finally:
        fetcher.stop = True
        httpd.shutdown()
        httpd.server_close()


def raw_get(base, path, headers=None, timeout=10):
    """GET без нормализации пути (нужен для проверки «../»). Возвращает (код, заголовки, тело)."""
    import http.client
    from urllib.parse import urlsplit
    u = urlsplit(base)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=timeout)
    try:
        conn.putrequest("GET", path, skip_host=False, skip_accept_encoding=True)
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        conn.endheaders()
        r = conn.getresponse()
        return r.status, dict(r.getheaders()), r.read()
    finally:
        conn.close()
