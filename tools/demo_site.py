# -*- coding: utf-8 -*-
"""Показ этапа 4: моя офлайн-читалка из site_sample, нормальная работа, три сбоя и отчёт.

    python tools\\demo_site.py          (окно Edge видно, паузы для рассказа)
    python tools\\demo_site.py fast     (те же шаги с короткими паузами)

Всё на 127.0.0.1. Сбои вносятся во временную копию (site_runs\\demo), site_sample не меняется.
"""
import os
import re
import shutil
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tests_site"))
import site_harness as H  # noqa: E402
from sample_source import SampleSource  # noqa: E402

FAST = "fast" in sys.argv[1:]
WORK = os.path.join(ROOT, "site_runs", "demo")
BG = "game/en/avg/backgrounds/bg_rhodescom.webp"
T0 = time.monotonic()


def say(text):
    print("[%5.1f с] %s" % (time.monotonic() - T0, text), flush=True)


def pause(sec):
    time.sleep(min(sec, 0.6) if FAST else sec)


def caption(page, text, color="#1d232b"):
    """Подпись поверх страницы, чтобы зритель понимал шаг."""
    page.evaluate("""([t, c]) => { let d = document.getElementById('__demo');
        if (!d) { d = document.createElement('div'); d.id = '__demo'; document.documentElement.appendChild(d); }
        d.style.cssText = 'position:fixed;left:50%;bottom:18px;pointer-events:none;transform:translateX(-50%);z-index:2147483647;' +
          'background:' + c + ';color:#fff;font:600 20px Segoe UI,Arial;padding:10px 18px;border-radius:8px;' +
          'box-shadow:0 4px 18px rgba(0,0,0,.35);max-width:90vw;text-align:center';
        d.textContent = t; }""", [text, color])


def feed_mode(page):
    """Режим «Лента» (вся часть и кнопка «Далее»); сайт запоминает режим, поэтому щёлкаем только если выключен."""
    if page.get_attribute("#vnModeToggle", "aria-checked") != "true":
        page.click("#vnModeToggle")


def show(page, url, text, wait=2.5, color="#1d232b"):
    page.goto(url, wait_until="load")
    page.wait_for_timeout(800)
    caption(page, text, color)
    say(text)
    pause(wait)


# Без интернета: всё, что не 127.0.0.1, уходит в закрытый порт 9 (и у Edge, и у программы).
DEAD_PROXY = "http://127.0.0.1:9"
LOCAL = "127.0.0.1;localhost"


def offline_env():
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ[k] = DEAD_PROXY
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = LOCAL.replace(";", ",")


def main():
    from playwright.sync_api import sync_playwright
    offline_env()
    say("Интернет для показа отключён: внешние адреса идут в закрытый порт 127.0.0.1:9")
    if os.path.exists(WORK):
        shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    readers, sources = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=False, args=["--window-size=1300,860", "--proxy-server=" + DEAD_PROXY,
                                                                                     "--proxy-bypass-list=" + LOCAL])
            ctx = browser.new_context(viewport={"width": 1280, "height": 760}, locale="ru-RU")
            ctx.add_init_script(H.READER_PREFS)
            outside = []
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("http://127.0.0.1", "data:", "blob:", "file:"))
                      else (outside.append(r.request.url), r.abort()))
            page = ctx.new_page()

            # 1. нормальная работа
            say("1. Нормальная работа: моя программа (app\\current) открывает site_sample, без докачки")
            r = H.Reader("current", H.SAMPLE, os.path.join(WORK, "normal")).start()
            readers.append(r)
            b = r.base
            show(page, b + "/", "1/5 Главная страница офлайн-копии (127.0.0.1, без интернета)", 4)
            show(page, b + "/side-content/barrage-fortress/entry", "История: фоны, персонажи, музыка", 1)
            for _ in range(14):
                page.mouse.click(640, 450)
                page.wait_for_timeout(250 if FAST else 450)
            pause(1.5)
            show(page, b + "/side-content/terra-night-of-rap/01a", "Переход между главами: «Далее»", 1)
            feed_mode(page)
            page.wait_for_timeout(1200)
            page.get_by_text(re.compile(r"^Далее")).first.click()
            page.wait_for_timeout(1500)
            caption(page, "Открылась часть 2: " + page.url.replace(b, ""))
            pause(2.5)
            show(page, b + "/comics/wandering-records-gold-of-crowns/1", "Комикс", 1.5)
            page.keyboard.press("ArrowLeft")
            pause(1.5)
            show(page, b + "/operators/nearl", "Страница оператора", 3)

            # 2. сбой: нет файла истории
            say("2. Сбой: во временной копии удалён файл истории")
            copy = H.SiteCopy(os.path.join(WORK, "broken"))
            copy.remove("game/en/gamedata/story/activities/act3fun/level_act3fun_entry.txt")
            r2 = H.Reader("current", copy.root, os.path.join(WORK, "broken_reader")).start()
            readers.append(r2)
            show(page, r2.base + "/side-content/barrage-fortress/entry",
                 "2/5 Сбой: нет файла истории — сайт пишет понятное сообщение, страница не висит", 4, "#8a1c1c")

            # 3. сбой: программу выключили во время чтения
            say("3. Сбой: программа выключена во время чтения")
            show(page, b + "/side-content/terra-night-of-rap/01a", "3/5 Читаем часть 1…", 1)
            feed_mode(page)
            page.wait_for_timeout(1000)
            r.stop()
            caption(page, "3/5 Программа выключена. Нажимаем «Далее»…", "#8a1c1c")
            pause(1.5)
            page.get_by_text(re.compile(r"^Далее")).first.click()
            page.wait_for_timeout(3500)
            caption(page, "3/5 Страница не зависла: «Не скачано, вы офлайн», кнопки «Повторить» и «Назад»", "#8a1c1c")
            say("   страница отвечает, сообщение показано")
            pause(4)

            # 4. сбой: обрыв при докачке — текущая и исправленная версии
            say("4. Сбой: обрыв при докачке картинки (локальный источник), current и current_fixed")
            results = {}
            for ver in ("current", "current_fixed"):
                c = H.SiteCopy(os.path.join(WORK, "cut_" + ver))
                c.remove(BG)
                p1 = H.free_port(8140)
                src = SampleSource(H.SAMPLE, p1, H.free_port(p1 + 1)).start()
                sources.append(src)
                src.add_fault("/" + BG, "cut", 1)
                rr = H.Reader(ver, c.root, os.path.join(WORK, "cut_reader_" + ver), fill=True, source=src).start()
                readers.append(rr)
                with urllib.request.urlopen(rr.base + "/" + BG, timeout=60) as resp:
                    resp.read()
                with urllib.request.urlopen(rr.base + "/" + BG, timeout=60) as resp:
                    again = resp.read()
                good = os.path.getsize(os.path.join(H.SAMPLE, BG.replace("/", os.sep)))
                results[ver] = (len(again), good, rr.base)
                say("   %s: повторный запрос отдаёт %d из %d байт" % (ver, len(again), good))
            for ver, color in (("current", "#8a1c1c"), ("current_fixed", "#145c2b")):
                got, good, base = results[ver]
                page.goto(base + "/" + BG, wait_until="load")
                caption(page, "4/5 Обрыв при докачке, %s: картинка %d из %d байт%s" % (
                    ver, got, good, " — сохранена половина (D1)" if got != good else " — целая"), color)
                pause(4)

            # 5. отчёт
            report = os.path.join(ROOT, "reports", "site", "index.html")
            say("5. Отчёт: reports\\site\\index.html")
            page.goto("file:///" + report.replace("\\", "/"), wait_until="load")
            caption(page, "5/5 Отчёт: таблица тестов, скриншоты и логи")
            pause(5)
            for sel in ("#TC-35", "#TC-36"):
                page.evaluate("s => document.querySelector(s) && document.querySelector(s).scrollIntoView()", sel)
                pause(3)
            say("Запросов наружу за показ: %d" % len(outside))
            browser.close()
    finally:
        for r in readers:
            r.stop()
        for s in sources:
            s.stop()
    say("Показ окончен")


if __name__ == "__main__":
    main()
