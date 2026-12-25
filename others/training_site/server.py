# -*- coding: utf-8 -*-
"""Учебный сайт «Библиотека маяка» с управляемыми сбоями. Только стандартная библиотека.

Сайт слушает два порта на 127.0.0.1: «основной» (SITE) и «ассеты» (ASSETS),
содержимое у них общее, как у настоящего сайта с отдельным хостом картинок.

Сбои задаются для пути (или "*" для всех путей):
  404    — ответ 404 Not Found
  500    — ответ 500 Internal Server Error
  429    — ответ 429 Too Many Requests
  403    — ответ 403 Forbidden
  cut    — обрыв передачи: заголовки с полным Content-Length, половина тела, закрытие соединения
  hang   — зависание: сервер молчит hang_seconds секунд, потом закрывает соединение
  reset  — соединение закрывается сразу, без ответа
count — сколько раз сработать (None — постоянно). «Полное отключение» — stop():
порты закрываются, клиент получает «соединение отвергнуто».

Запуск из командной строки (для показа на защите):
  python training_site/server.py --site-port 8100 --assets-port 8101
  python training_site/server.py --fault /img/stamp.png=cut:1 --fault /css/site.css=500
Управление на лету (только основной порт):
  /__ctl/fault?path=/img/stamp.png&mode=cut&count=1
  /__ctl/clear            снять все сбои
  /__ctl/revision?n=2     переключить контент на ревизию 2
  /__ctl/log              журнал запросов (json)
  /__ctl/shutdown         остановить сайт
"""
import argparse
import fnmatch
import json
import mimetypes
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from content import build_site  # noqa: E402

MODES = ("404", "500", "429", "403", "cut", "hang", "reset")
CTYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
          ".webmanifest": "application/manifest+json; charset=utf-8", ".png": "image/png"}


class Fault:
    def __init__(self, mode, count=None):
        if mode not in MODES:
            raise ValueError("неизвестный сбой: %s" % mode)
        self.mode, self.count = mode, count


class TrainingSite:
    def __init__(self, site_port=8100, assets_port=8101, revision=1, hang_seconds=5.0):
        self.ports = (site_port, assets_port)
        self.hang_seconds = hang_seconds
        self.lock = threading.Lock()
        self.faults = {}
        self.log = []          # (порт, путь, код или сбой)
        self.servers = []
        self.stopping = threading.Event()
        self.exit_requested = threading.Event()  # /__ctl/shutdown из командной строки
        self.set_revision(revision)

    # -------------------------------------------------------- управление --

    def set_revision(self, n):
        with self.lock:
            self.revision = n
            self.files = build_site(n)

    def get_file(self, path):
        with self.lock:
            return self.files.get(path)

    def add_fault(self, path, mode, count=None):
        with self.lock:
            self.faults[path] = Fault(mode, count)

    def clear_faults(self):
        with self.lock:
            self.faults.clear()

    def take_fault(self, path):
        """Сбой для пути (точное совпадение важнее шаблона вроде "*.mp3", шаблон важнее "*"),
        с уменьшением счётчика."""
        with self.lock:
            pats = [k for k in self.faults if k not in (path, "*") and "*" in k and fnmatch.fnmatchcase(path, k)]
            for key in [path] + pats + ["*"]:
                f = self.faults.get(key)
                if f is None:
                    continue
                if f.count is not None:
                    f.count -= 1
                    if f.count <= 0:
                        del self.faults[key]
                return f.mode
        return None

    def record(self, port, path, result):
        with self.lock:
            self.log.append((port, path, result))

    def requests_for(self, path):
        with self.lock:
            return [r for r in self.log if r[1] == path]

    def clear_log(self):
        with self.lock:
            self.log.clear()

    @property
    def site_url(self):
        return "http://127.0.0.1:%d" % self.ports[0]

    @property
    def assets_url(self):
        return "http://127.0.0.1:%d" % self.ports[1]

    # ---------------------------------------------------------- запуск --

    def start(self):
        self.stopping.clear()
        for port in self.ports:
            srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(self, port))
            srv.daemon_threads = True
            srv.allow_reuse_address = False
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
            self.servers.append(srv)
        return self

    def stop(self):
        """Полное отключение: порты закрываются."""
        self.stopping.set()
        for srv in self.servers:
            srv.shutdown()
            srv.server_close()
        self.servers = []


def make_handler(site, port):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"
        server_version = "TrainingSite/1.0"

        def log_message(self, fmt, *a):
            pass

        def do_GET(self):
            self.answer(True)

        def do_HEAD(self):
            self.answer(False)

        def send_body(self, code, body, ctype="text/plain; charset=utf-8", write=True):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if write:
                self.wfile.write(body)

        def control(self, parts):
            q = {k: v[0] for k, v in parse_qs(parts.query).items()}
            cmd = parts.path[len("/__ctl/"):]
            if cmd == "fault":
                site.add_fault(q.get("path", "*"), q["mode"], int(q["count"]) if q.get("count") else None)
            elif cmd == "clear":
                site.clear_faults()
            elif cmd == "shutdown":
                site.exit_requested.set()
            elif cmd == "revision":
                site.set_revision(int(q.get("n", "1")))
            elif cmd == "log":
                with site.lock:
                    body = json.dumps(site.log, ensure_ascii=False).encode("utf-8")
                return self.send_body(200, body, CTYPES[".json"])
            else:
                return self.send_body(404, b"unknown command")
            return self.send_body(200, b"ok")

        def answer(self, write):
            parts = urlsplit(self.path)
            path = unquote(parts.path)
            if path.startswith("/__ctl/") and port == site.ports[0]:
                return self.control(parts)
            mode = site.take_fault(path)
            site.record(port, path, mode or "")
            if mode in ("404", "500", "429", "403"):
                return self.send_body(int(mode), ("fault %s" % mode).encode())
            if mode == "reset":
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            if mode == "hang":
                site.stopping.wait(site.hang_seconds)
                self.close_connection = True
                return
            body = site.get_file(path)
            if body is None:
                site.record(port, path, "404")
                return self.send_body(404, b"not found")
            ext = os.path.splitext(path)[1]
            ctype = CTYPES.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
            if mode == "cut":
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if write:
                    self.wfile.write(body[: len(body) // 2])
                    self.wfile.flush()
                self.close_connection = True
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
            self.send_body(200, body, ctype, write)

    return Handler


def main():
    ap = argparse.ArgumentParser(description="Учебный сайт «Библиотека маяка» со сбоями")
    ap.add_argument("--site-port", type=int, default=8100)
    ap.add_argument("--assets-port", type=int, default=8101)
    ap.add_argument("--revision", type=int, default=1)
    ap.add_argument("--hang-seconds", type=float, default=5.0)
    ap.add_argument("--fault", action="append", default=[], help="путь=режим[:сколько раз], например /css/site.css=500:2")
    a = ap.parse_args()
    site = TrainingSite(a.site_port, a.assets_port, a.revision, a.hang_seconds)
    for spec in a.fault:
        path, _, rule = spec.partition("=")
        mode, _, cnt = rule.partition(":")
        site.add_fault(path, mode, int(cnt) if cnt else None)
    site.start()
    print("Учебный сайт: %s (ассеты %s), ревизия %d, файлов %d" % (
        site.site_url, site.assets_url, site.revision, len(site.files)), flush=True)
    print("Остановить: Ctrl+C", flush=True)
    try:
        while not site.exit_requested.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    site.stop()


if __name__ == "__main__":
    main()
