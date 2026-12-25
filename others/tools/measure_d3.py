# -*- coding: utf-8 -*-
"""Замер D3 в РЕАЛЬНОМ времени: настоящий `arkoffline.py serve` без подмены пауз.

Сценарий: копия уже есть (index.html на месте), интернета нет — порты сайта
закрыты (никто не слушает, соединение отвергается). Браузер запрашивает файл,
которого в копии нет. Меряем, через сколько секунд приходит ответ.
Каждый замер — новый процесс serve (иначе v1 запомнит файл как отсутствующий).

  python tools/measure_d3.py            v1 и v2 по 3 замера -> reports/d3_timing.csv
"""
import csv
import datetime
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from harness import free_port  # noqa: E402


def wait_listen(port, proc, limit=15):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        if proc.poll() is not None:
            raise RuntimeError("serve завершился сам")
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise RuntimeError("serve не запустился")


def measure(version, run, work):
    root = os.path.join(work, "%s run %d" % (version, run))
    os.makedirs(root)
    with open(os.path.join(root, "index.html"), "w", encoding="utf-8") as f:
        f.write("<!DOCTYPE html><title>копия</title>")
    dead_site = free_port(8150)                       # порт свободен: никто не слушает
    dead_assets = free_port(dead_site + 1)
    port = free_port(dead_assets + 1)
    proc = subprocess.Popen(
        [sys.executable, os.path.join(ROOT, "app", version, "arkoffline.py"), "serve", "--dir", root,
         "--port", str(port), "--no-browser",
         "--site", "http://127.0.0.1:%d" % dead_site, "--assets", "http://127.0.0.1:%d" % dead_assets],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_listen(port, proc)
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/covers/missing.png" % port, timeout=300) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        real = time.monotonic() - t0
    finally:
        proc.kill()
        proc.wait()
    return real, code


def main():
    versions = sys.argv[1:] or ["v1", "v2"]
    out = os.path.join(ROOT, "reports", "d3_timing.csv")
    rows = []
    with tempfile.TemporaryDirectory(prefix="d3 timing ") as work:
        for v in versions:
            for run in (1, 2, 3):
                real, code = measure(v, run, work)
                rows.append({"version": v, "run": run, "real_seconds": "%.2f" % real, "http_status": code,
                             "time_kind": "реальное", "measured_at": datetime.datetime.now().isoformat(timespec="seconds"),
                             "scenario": "serve без сети (порты сайта закрыты), запрос отсутствующего файла"})
                print("%s замер %d: %.2f с реального времени, код %s" % (v, run, real, code), flush=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("Записано:", out)


if __name__ == "__main__":
    main()
