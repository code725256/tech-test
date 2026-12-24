# -*- coding: utf-8 -*-
"""Этап 4: моя офлайн-читалка (arkoffline.py serve) в настоящем Edge.

Каждый тест: свой процесс программы на 127.0.0.1, своя вкладка. Общие проверки
(Case.common): страница отвечает, не пустая, есть ли сообщение, нет запросов наружу.
Для сбоев портится временная копия site_sample (SiteCopy), не сама выборка.
Тесты описывают правильное поведение; xfail и skip не используются.
"""
import os
import re
import time
import urllib.error
import urllib.request

import site_harness as H

STORY = "/side-content/barrage-fortress/entry"          # act3fun: фоны, персонажи, музыка
STORY_TXT = "game/en/gamedata/story/activities/act3fun/level_act3fun_entry.txt"
BG = "game/en/avg/backgrounds/bg_rhodescom.webp"         # фон, который появляется по ходу чтения
MUSIC = ["game/en/audio/sound_beta_2/music/beta1_180603/m_dia_mist_intro.mp3",
         "game/en/audio/sound_beta_2/music/beta1_180603/m_dia_mist_loop.mp3"]
CH1 = "/side-content/terra-night-of-rap/01a"             # act17d7, часть 1
CH2_TXT = "game/en/gamedata/story/activities/act17d7/act17d7_01b.txt"
COMIC = "/comics/wandering-records-gold-of-crowns/1"
OPERATOR = "/operators/nearl"
CATALOG = "json/catalog.en.json"
UNEXPECTED = ("есть в списках сайта, но не скачан", "другое")
SITE_SIDE = ("сайт просит файл, которого нет в его списках", "сайт сам отмечает файл как отсутствующий")


def sample_bytes(rel):
    with open(os.path.join(H.SAMPLE, rel.replace("/", os.sep)), "rb") as f:
        return f.read()


def story_lines(rel):
    """Реплики из файла истории (без команд в квадратных скобках)."""
    text = sample_bytes(rel).decode("utf-8", "replace")
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\[[^\]]*\]", "", line.strip()).strip()
        if len(line) > 25 and not line.startswith("["):
            out.append(line)
    return out


def dismiss_hint(page):
    """Подсказка сайта «Язык историй… Понятно» закрывается как обычным читателем."""
    try:
        page.get_by_role("button", name="Понятно").click(timeout=1500)
    except Exception:  # noqa: BLE001 — подсказки может не быть
        pass


def read_on(page, clicks, pause=350):
    for _ in range(clicks):
        page.mouse.click(640, 450)
        page.wait_for_timeout(pause)


def unexpected_failures(case):
    return [f for f in case.failures() if f["kind"] in UNEXPECTED]


def http_get(url, timeout):
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read(), time.monotonic() - t0
    except urllib.error.HTTPError as e:
        return e.code, e.read(), time.monotonic() - t0
    except Exception as e:  # noqa: BLE001
        return repr(e), b"", time.monotonic() - t0


def clean_page_checks(case):
    """Для позитивных тестов: ошибок загрузки нет (кроме файлов вне выборки), исключений JS нет."""
    bad = unexpected_failures(case)
    case.check("нет ошибок загрузки по вине программы", not bad, bad[:5])
    site_side = sorted({f["path"] for f in case.failures() if f["kind"] in SITE_SIDE})
    if site_side:
        case.note("поведение сайта: он просит %d файл(ов), которых нет в его же списках: %s" % (
            len(site_side), ", ".join(site_side[:4])))
    case.check("нет необработанных исключений JS", not case.watch.page_errors, case.watch.page_errors[:3])
    return bad


def assert_checks(case):
    failed = [c for c in case.checks if not c["ok"]]
    assert not failed, "; ".join("%s: %s" % (c["name"], c["detail"]) for c in failed)


# =============================================================== позитивные ==

def test_TC22_home(case):
    """R16: главная страница открывается из копии: разделы и список историй на месте."""
    case.start_reader()
    page = case.open("/")
    text = case.common()
    case.check("заголовок сайта", "Arknights" in page.title(), page.title())
    links = page.eval_on_selector_all("a[href^='/side'], a[href^='/main']", "els => els.length")
    case.check("на главной есть ссылки на истории", links >= 5, "%d ссылок" % links)
    case.check("есть раздел «Истории»", "Истории" in text)
    clean_page_checks(case)
    assert_checks(case)


def test_TC23_open_story(case):
    """R16: история открывается: файл истории загружен, реплики появляются по щелчку."""
    case.start_reader()
    page = case.open(STORY)
    dismiss_hint(page)
    read_on(page, 6)
    text = case.common()
    lines = story_lines(STORY_TXT)
    shown = [x for x in lines[:15] if x[:30] in text]
    case.check("файл истории загружен", not [f for f in case.failures() if f["path"].endswith(".txt")])
    case.check("на экране реплика из истории", bool(shown), shown[:1] or "ни одной из первых 15 реплик")
    clean_page_checks(case)
    assert_checks(case)


def test_TC24_next_chapter(case):
    """R16: из части 1 переход «Далее» открывает часть 2 с её текстом."""
    case.start_reader()
    page = case.open(CH1)
    dismiss_hint(page)
    page.click("#vnModeToggle")                      # режим «Лента»: вся часть и кнопка «Далее»
    page.wait_for_timeout(1500)
    page.get_by_text(re.compile(r"^Далее")).first.click(timeout=5000)
    page.wait_for_timeout(2500)
    case.note("после «Далее» адрес %s" % page.url.replace(case.reader.base, ""))
    text = case.common()
    case.check("адрес части 2", page.url.rstrip("/").split("?")[0].endswith("/01b"), page.url)
    lines = story_lines(CH2_TXT)
    case.check("на экране текст части 2", any(x[:30] in text for x in lines), lines[:1])
    clean_page_checks(case)
    assert_checks(case)


def test_TC25_story_images(case):
    """R16: картинки истории (фоны и персонажи) загружаются и декодируются."""
    case.start_reader()
    page = case.open(STORY)
    dismiss_hint(page)
    read_on(page, 25)
    case.common()
    imgs = sorted({u for u in case.watch.ok if "/game/en/avg/" in u})
    case.note("картинок истории загружено: %d" % len(imgs))
    sizes = page.evaluate("""async (urls) => Promise.all(urls.map(u => new Promise(ok => {
        const i = new Image(); i.onload = () => ok([u, i.naturalWidth]); i.onerror = () => ok([u, 0]); i.src = u; })))""",
                          imgs)
    broken = [u for u, w in sizes if not w]
    case.check("картинок истории не меньше 3", len(imgs) >= 3, len(imgs))
    case.check("все картинки декодируются", not broken, broken[:3])
    clean_page_checks(case)
    assert_checks(case)


def test_TC26_comic(case):
    """R16: комикс показывает страницу, стрелка листает дальше."""
    case.start_reader()
    page = case.open(COMIC)
    text1 = case.common(min_text=20)
    w = page.evaluate("Math.max(0, ...[...document.images].filter(i => i.offsetParent).map(i => i.naturalWidth))")
    case.check("страница комикса видна", w > 0, "ширина картинки %d" % w)
    case.check("счётчик 1 / N", bool(re.search(r"\b1 / \d+", text1)))
    page.keyboard.press("ArrowLeft")                 # комикс читается справа налево
    page.wait_for_timeout(1500)
    text2 = H.visible_text(page)
    case.check("листание на страницу 2", bool(re.search(r"\b2 / \d+", text2)))
    clean_page_checks(case)
    assert_checks(case)


def test_TC27_operator(case):
    """R16: страница оператора открывается по прямому адресу, имя и портрет на месте."""
    case.start_reader()
    page = case.open(OPERATOR, wait=3500)
    text = case.common()
    case.check("адрес не сменился", page.url.split("?")[0].rstrip("/").endswith(OPERATOR), page.url)
    case.check("имя оператора на странице", "Nearl" in text)
    own = [u for u in case.watch.ok if "char_148_nearl" in u]
    bad_own = [f for f in case.failures() if "char_148_nearl" in f["path"]]
    case.check("картинки оператора загружены", own and not bad_own, "%d загружено, ошибок %d" % (len(own), len(bad_own)))
    clean_page_checks(case)
    assert_checks(case)


def test_TC28_search(case):
    """R16: поиск с главной находит историю из выборки и открывает её."""
    case.start_reader()
    page = case.open("/")
    page.fill("#search", "terra night")
    page.keyboard.press("Enter")
    page.wait_for_timeout(2500)
    case.note("после поиска адрес %s" % page.url.replace(case.reader.base, ""))
    case.common()
    hit = page.locator("a[href='/side-content/terra-night-of-rap']").first
    found = hit.count() > 0
    case.check("в результатах есть Terra Night of Rap", found)
    if found:
        hit.click()
        page.wait_for_timeout(2500)
        case.check("результат открывается", "/side-content/terra-night-of-rap" in page.url, page.url)
    clean_page_checks(case)
    assert_checks(case)


# =============================================================== негативные ==

def test_TC29_missing_image(case):
    """R17: без файла фона история читается дальше."""
    case.site_copy()
    case.remove(BG)
    case.start_reader()
    page = case.open(STORY)
    dismiss_hint(page)
    read_on(page, 25)
    text = case.common()
    asked = [f for f in case.failures() if f["kind"] == "сбой теста"]
    case.check("страница запросила удалённый фон (сбой сработал)", bool(asked), asked[:1])
    lines = story_lines(STORY_TXT)
    late = [x for x in lines[6:40] if x[:30] in text]
    case.check("чтение продолжается после места с фоном", bool(late), late[:1] or "реплик дальше 6-й нет")
    case.check("нет необработанных исключений JS", not case.watch.page_errors, case.watch.page_errors[:3])
    case.check("нет ошибок загрузки по вине программы", not unexpected_failures(case), unexpected_failures(case)[:3])
    assert_checks(case)


def test_TC30_missing_music(case):
    """R17: без файлов музыки история читается дальше."""
    case.site_copy()
    for m in MUSIC:
        case.remove(m)
    case.start_reader()
    page = case.open(STORY)
    dismiss_hint(page)
    read_on(page, 25)
    text = case.common()
    asked = [f for f in case.failures() if f["kind"] == "сбой теста"]
    case.check("страница запросила удалённую музыку (сбой сработал)", bool(asked), asked[:1])
    lines = story_lines(STORY_TXT)
    late = [x for x in lines[6:40] if x[:30] in text]
    case.check("чтение продолжается", bool(late), late[:1] or "реплик дальше 6-й нет")
    case.check("нет необработанных исключений JS", not case.watch.page_errors, case.watch.page_errors[:3])
    case.check("нет ошибок загрузки по вине программы", not unexpected_failures(case), unexpected_failures(case)[:3])
    assert_checks(case)


def test_TC31_missing_story_file(case):
    """R18: нет файла истории — читатель видит понятное сообщение, страница не пустая и не висит."""
    case.site_copy()
    case.remove(STORY_TXT)
    case.start_reader()
    page = case.open(STORY, wait=4000)
    dismiss_hint(page)
    case.common(expect_message=True)
    case.check("нет необработанных исключений JS", not case.watch.page_errors, case.watch.page_errors[:3])
    assert_checks(case)


def test_TC32_broken_json(case):
    """R18: повреждён JSON каталога — главная не пустая, не висит и сообщает об ошибке."""
    case.site_copy()
    data = sample_bytes(CATALOG)
    case.replace(CATALOG, data[: len(data) // 2], "обрезан до половины (%d из %d байт)" % (len(data) // 2, len(data)))
    case.start_reader()
    page = case.open("/", wait=4000)
    case.common(expect_message=True)
    case.check("нет необработанных исключений JS", not case.watch.page_errors, case.watch.page_errors[:3])
    assert_checks(case)


def test_TC33_unknown_address(case):
    """R18: несуществующий адрес — понятное сообщение; отсутствующий файл — ответ 404."""
    case.start_reader()
    code, body, _ = http_get(case.reader.base + "/game/en/avg/backgrounds/no_such_file.webp", 10)
    case.note("файл, которого нет: %s %r" % (code, body[:40]))
    case.check("отсутствующий файл: ответ 404", code == 404, code)
    page = case.open("/side-content/no-such-story/no-such-part", wait=3500)
    case.note("адрес после открытия: %s" % page.url.replace(case.reader.base, ""))
    case.common(expect_message=True)
    case.check("нет необработанных исключений JS", not case.watch.page_errors, case.watch.page_errors[:3])
    assert_checks(case)


def test_TC34_server_stopped_while_reading(case):
    """R19: программу выключили во время чтения — переход «Далее» не вешает страницу, есть сообщение."""
    case.start_reader()
    page = case.open(CH1)
    dismiss_hint(page)
    page.click("#vnModeToggle")
    page.wait_for_timeout(1500)
    case.reader.stop()
    case.note("программа остановлена во время чтения")
    try:
        page.get_by_text(re.compile(r"^Далее")).first.click(timeout=5000)
    except Exception as e:  # noqa: BLE001
        case.note("кнопка «Далее» не нажалась: %s" % str(e).splitlines()[0])
    page.wait_for_timeout(5000)
    case.note("адрес после «Далее»: %s" % page.url.replace(case.reader.base, ""))
    case.common(expect_message=True)
    assert_checks(case)


def test_TC35_cut_during_refill(case):
    """R9: обрыв при докачке картинки не оставляет испорченный файл; следующий запрос даёт целую картинку."""
    case.site_copy()
    case.remove(BG)
    src = case.start_source()
    src.add_fault("/" + BG, "cut", 1)
    case.note("источник: обрыв на /%s (1 раз)" % BG)
    case.start_reader(fill=True)
    page = case.open(STORY)
    dismiss_hint(page)
    read_on(page, 25)
    case.common()
    first = [r for r in src.log if r[1] == "/" + BG]
    case.check("программа обратилась к источнику за картинкой", bool(first), first[:2])
    page.reload(wait_until="load")
    page.wait_for_timeout(1500)
    code, body, _ = http_get(case.reader.base + "/" + BG, 30)
    good = sample_bytes(BG)
    case.note("повторный запрос: %s, %d из %d байт" % (code, len(body), len(good)))
    case.check("повторный запрос отдаёт целую картинку", code == 200 and body == good,
               "%s, %d из %d байт" % (code, len(body), len(good)))
    w = page.evaluate("""(u) => new Promise(ok => { const i = new Image(); i.onload = () => ok(i.naturalWidth);
                         i.onerror = () => ok(0); i.src = u + '?again=1'; })""", "/" + BG)
    case.check("браузер декодирует картинку", w > 0, "ширина %d" % w)
    assert_checks(case)


def test_TC36_refill_offline_fast(case):
    """R14: докачка включена, источника нет — отсутствующая картинка отвечает 404 быстро (до 5 с)."""
    case.site_copy()
    case.remove(BG)
    src = case.start_source()
    src.stop()
    case.note("источник выключен: порты %d и %d закрыты" % src.ports)
    case.start_reader(fill=True)
    # страница главы: на ней нет других отсутствующих файлов, которые тоже ждали бы докачки
    page = case.open(CH1, wait=1000)
    res = page.evaluate("""async (u) => { const t0 = performance.now(); const c = new AbortController();
        const timer = setTimeout(() => c.abort(), 120000);
        try { const r = await fetch(u, {signal: c.signal}); return [r.status, (performance.now() - t0) / 1000]; }
        catch (e) { return [String(e), (performance.now() - t0) / 1000]; } finally { clearTimeout(timer); } }""",
                        "/" + BG)
    case.note("ответ на отсутствующую картинку: %s за %.1f с (реальное время)" % (res[0], res[1]))
    case.common()
    case.check("ответ 404", res[0] == 404, res[0])
    case.check("ответ не дольше 5 с", res[1] <= 5, "%.1f с" % res[1])
    assert_checks(case)


def test_TC37_refill_after_network_back(case):
    """R14: после сбоя сети и её восстановления докачка снова пробует скачать картинку."""
    case.site_copy()
    case.remove(BG)
    src = case.start_source()
    ports = src.ports
    src.stop()
    case.start_reader(fill=True)
    code1, _, t1 = http_get(case.reader.base + "/" + BG, 150)
    case.note("сети нет: %s за %.1f с" % (code1, t1))
    case.check("без сети ответ 404", code1 == 404, code1)
    src.start()
    case.note("источник снова работает на тех же портах %d и %d" % ports)
    page = case.open(STORY)
    dismiss_hint(page)
    code2, body, t2 = http_get(case.reader.base + "/" + BG, 150)
    case.note("после восстановления: %s, %d байт за %.1f с" % (code2, len(body), t2))
    case.common()
    case.check("после восстановления картинка докачана", code2 == 200 and body == sample_bytes(BG),
               "%s, %d байт" % (code2, len(body)))
    assert_checks(case)
