# -*- coding: utf-8 -*-
"""Настоящие скриншоты для постера и презентации (Microsoft Edge в режиме headless).

1) учебный сайт, прочитанный через `arkoffline.py serve` (v2) из скачанной копии;
2) верх HTML-отчёта pytest для v1 (сводка: сколько тестов прошло и упало).

  python tools/make_screenshots.py   -> poster/img/screen_reader.png, poster/img/screen_report.png
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "tests"), os.path.join(ROOT, "training_site")]
from harness import free_port  # noqa: E402
from server import TrainingSite  # noqa: E402

EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]


def edge():
    for p in EDGE:
        if os.path.exists(p):
            return p
    raise SystemExit("Microsoft Edge не найден")


def shot(url, out, w, h, profile):
    if os.path.exists(out):
        os.remove(out)
    subprocess.run([edge(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--virtual-time-budget=5000",
                    "--user-data-dir=" + profile, "--window-size=%d,%d" % (w, h), "--screenshot=" + out, url],
                   check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):  # Edge дописывает файл уже после выхода процесса
        if os.path.exists(out) and os.path.getsize(out) > 0:
            break
        time.sleep(0.2)
    else:
        raise SystemExit("Edge не создал %s" % out)
    time.sleep(0.5)
    print("скриншот:", os.path.relpath(out, ROOT))


def main():
    img = os.path.join(ROOT, "poster", "img")
    os.makedirs(img, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="screens ", ignore_cleanup_errors=True) as work:
        work = os.path.realpath(work)  # полный путь вместо короткого KAZAKH~1: с коротким Edge не пишет файл
        profile = os.path.join(work, "edge profile")
        p1 = free_port(8100)
        site = TrainingSite(p1, free_port(p1 + 1)).start()
        copy = os.path.join(work, "копия")
        app = os.path.join(ROOT, "app", "v2", "arkoffline.py")
        subprocess.run([sys.executable, app, "update", "--dir", copy, "--site", site.site_url,
                        "--assets", site.assets_url, "--rate", "100"], check=True, stdout=subprocess.DEVNULL)
        port = free_port(site.ports[1] + 1)
        srv = subprocess.Popen([sys.executable, app, "serve", "--dir", copy, "--port", str(port), "--no-browser",
                                "--no-fill"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.1)
            site.stop()  # сайт выключен: страница приходит только из локальной копии
            shot("http://127.0.0.1:%d/story.html?id=ch01" % port, os.path.join(img, "screen_reader.png"),
                 1000, 400, profile)
        finally:
            srv.kill()
            srv.wait()
        report = "file:///" + os.path.join(ROOT, "reports", "v1", "report.html").replace("\\", "/").replace(" ", "%20")
        shot(report + "?collapsed=all", os.path.join(img, "screen_report.png"), 1300, 900, profile)
    for name in ("screen_reader.png", "screen_report.png"):
        shutil.copy(os.path.join(img, name), os.path.join(ROOT, "presentation", "img", name))


if __name__ == "__main__":
    main()
