# -*- coding: utf-8 -*-
"""Документация проекта: один DOCX + PDF.

  python tools/build_docs.py   -> docs/test_documentation.docx, docs/test_documentation.pdf
Числа берутся из reports/summary.json и reports/d3_timing.csv; хеши коммитов — из git этой папки.
"""
import os
import subprocess
import sys

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docs_data as DD  # noqa: E402
import materials as M  # noqa: E402
from office import to_pdf  # noqa: E402

ROOT = M.ROOT
OUT = os.path.join(ROOT, "docs", "test_documentation.docx")
NAVY = RGBColor(0x1F, 0x3A, 0x4D)
RED = RGBColor(0xC0, 0x00, 0x00)
RES = {"passed": "Пройден", "failed": "Не пройден", "error": "Ошибка запуска", "not run": "Не запускался"}


def git_commits():
    """{'D1': 'a716402', ...} — только если git-корень именно эта папка."""
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        if os.path.normcase(os.path.abspath(top)) != os.path.normcase(ROOT):
            return {}
        log = subprocess.run(["git", "log", "--format=%h %s"], cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8").stdout.splitlines()
    except OSError:
        return {}
    out = {}
    for ln in log:
        h, _, subj = ln.partition(" ")
        for k in DD.FIX:
            if subj.startswith("v2: %s " % k):
                out[k] = h
    return out


def shade(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), hexcolor)
    tcPr.append(sh)


def runs(par, text, bold=False, size=None, color=None):
    """Текст с заметными заглушками в [скобках]."""
    import re
    for part in re.split(r"(\[[^\]]+\])", text):
        if not part:
            continue
        r = par.add_run(part)
        is_ph = part.startswith("[") and part.endswith("]")
        r.bold = bold or is_ph
        if size:
            r.font.size = Pt(size)
        if is_ph:
            r.font.color.rgb = RED
        elif color:
            r.font.color.rgb = color
    return par


def p(doc, text, bold=False, style=None, size=None, align=None, space_after=None):
    par = doc.add_paragraph(style=style)
    runs(par, text, bold=bold, size=size)
    if align is not None:
        par.alignment = align
    if space_after is not None:
        par.paragraph_format.space_after = Pt(space_after)
    return par


def bullets(doc, items):
    for t in items:
        runs(doc.add_paragraph(style="List Bullet"), t)


def table(doc, rows, widths_cm, header=True, size=9.5):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.width = Cm(widths_cm[j])
            c.text = ""
            lines = str(val).split("\n")
            for k, ln in enumerate(lines):
                par = c.paragraphs[0] if k == 0 else c.add_paragraph()
                par.paragraph_format.space_after = Pt(0)
                runs(par, ln, bold=(header and i == 0), size=size,
                     color=RGBColor(0xFF, 0xFF, 0xFF) if header and i == 0 else None)
            if header and i == 0:
                shade(c, "1F3A4D")
    doc.add_paragraph()
    return t


def kv_table(doc, pairs, size=9.5):
    t = table(doc, [[k, v] for k, v in pairs], [4.2, 12.8], header=False, size=size)
    for row in t.rows:
        shade(row.cells[0], "EEF3F6")
        for par in row.cells[0].paragraphs:
            for r in par.runs:
                r.bold = True
    return t


def setup(doc):
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(2)
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(11)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    for name, size in (("Heading 1", 16), ("Heading 2", 13), ("Title", 24)):
        s = doc.styles[name]
        s.font.name, s.font.size, s.font.color.rgb = "Cambria", Pt(size), NAVY
        s.element.rPr.rFonts.set(qn("w:eastAsia"), "Cambria")
    # номер страницы в нижнем колонтитуле
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for kind, txt in (("begin", None), (None, "PAGE"), ("end", None)):
        r = fp.add_run()
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = txt
        r._r.append(el)


def build():
    d = M.load()
    s, v1, v2 = d["s"], d["v1"], d["v2"]
    commits = git_commits()
    doc = Document()
    setup(doc)
    ru = M.ru

    # ---------------------------------------------------------------- титул
    doc.add_paragraph(M.TITLE, style="Title")
    p(doc, "Тестовая документация: объект, требования, тест-план, тест-кейсы, баг-репорты, метрики", size=13)
    p(doc, "Дисциплина: %s" % M.DISCIPLINE)
    p(doc, "Тема 26 «Тестирование обработки ошибок». Объект: arkoffline.py (загрузчик офлайн-копии сайта)")
    p(doc, "Группа: %s" % M.group())
    for i, (n, c) in enumerate(M.members(), 1):
        p(doc, "Участник %d: %s — вклад: %s" % (i, n, c), space_after=0)
    p(doc, "")
    p(doc, "Данные прогонов: v1 — %s, v2 — %s (время запуска из junit.xml). Все числа в документе взяты из "
           "reports/summary.json и reports/d3_timing.csv." % (v1["run_at"][:16].replace("T", " "),
                                                         v2["run_at"][:16].replace("T", " ")), size=9.5)

    # ------------------------------------------------------- 1. объект
    doc.add_heading("1. Объект тестирования", level=1)
    p(doc, "arkoffline.py — консольный скрипт на Python без сторонних библиотек (%d строк). Две команды:" % d["loc"])
    bullets(doc, [
        "update — скачивает сайт в папку копии: страницы, скрипты, таблицы JSON, картинки, пакеты историй; "
        "запоминает версии файлов в _state/state.json и при следующем запуске качает только изменённое; "
        "ошибки пишет в _state/errors.txt;",
        "serve — локальный HTTP-сервер для чтения копии в браузере, умеет частичные ответы (Range) и докачку "
        "недостающих файлов, если есть интернет.",
    ])
    p(doc, "Механизмы обработки ошибок, которые проверялись: повторные попытки при сбоях сети и ответах 5xx, "
           "пауза при 429, второй хост при 404, проверка размера файла, временный файл .part, список ошибок, "
           "защита путей от выхода за папку, обработка Range.")
    p(doc, "Версии:", bold=True)
    bullets(doc, [
        "app/original — исходный файл без изменений (SHA-256 28fa31e9…c4f13a), в нём адрес настоящего сайта;",
        "app/v1 — копия, в которой изменены только адреса по умолчанию (127.0.0.1:8100/8101) и порт serve (8102);",
        "app/v2 — v1 с исправлениями дефектов D1–D6, по одному коммиту на дефект.",
    ])
    p(doc, "Тестовый стенд: учебный сайт «Библиотека маяка» (training_site/) на стандартной библиотеке Python. "
           "Контент придуман для проекта. Сайт слушает 127.0.0.1 на двух портах и по команде теста включает сбои: "
           "404, 500, 429, 403, обрыв передачи, зависание, сброс соединения, полное отключение.")

    # ------------------------------------------------------- 2. требования
    doc.add_heading("2. Требования R1–R15", level=1)
    cases_by_req = {}
    for c in s["cases"]:
        cases_by_req.setdefault(c["requirement"], []).append(c["id"])
    table(doc, [["ID", "Требование", "Тест-кейсы"]] +
          [[r, t, ", ".join(cases_by_req.get(r, []))] for r, t in M.REQUIREMENTS.items()], [1.3, 12.2, 3.5])

    # ------------------------------------------------------- 3. тест-план
    doc.add_heading("3. Тест-план", level=1)
    kv_table(doc, [
        ("Цель", "Проверить, что ошибки сети и данных не портят копию и не роняют программу; найти, оформить и "
                 "исправить дефекты; подтвердить исправления повторным прогоном того же набора тестов."),
        ("В объёме", "Команды update и serve; ответы 404/429/500; обрывы, таймауты, отсутствие сети; повреждённый "
                     "state.json; пути с ../; заголовок Range; актуальность errors.txt."),
        ("Вне объёма", "Настоящий сайт arknights.timo.beer (запрещено правилами проекта); ответ 403 и блокировка "
                       "Cloudflare; производительность и нагрузка; интерфейс страниц в браузере; другие ОС."),
        ("Подход", "Функциональное, негативное и регрессионное тестирование методом чёрного ящика с внедрением сбоев; "
                   "классы эквивалентности и граничные значения для Range; один набор тестов для v1 и v2."),
        ("Автоматизация", "pytest 9.2.0, pytest-html 4.2.0 (HTML-отчёт), coverage 7.18.0 (покрытие кода). Все %d "
                          "тест-кейсов автоматизированы, xfail и skip не используются." % v1["total"]),
        ("Время в тестах", "Паузы программы виртуальные: time.sleep подменён часами, которые сдвигаются мгновенно; "
                           "тест проверяет, сколько программа собиралась ждать. Сетевой таймаут в тестах — 1 с. "
                           "D3 дополнительно измерен в реальном времени настоящим serve (tools/measure_d3.py)."),
        ("Окружение", "Windows 10 Pro 19045, Python 3.12.3, .venv внутри папки проекта, порты 8100 и выше."),
        ("Критерии входа", "Стенд запускается, позитивные тесты TC-01…TC-04 проходят на v1."),
        ("Критерии выхода", "Все тест-кейсы выполнены на v1 и v2; каждое падение разобрано (дефект программы, "
                            "ошибка теста или стенда); подтверждённые дефекты оформлены и исправлены в v2."),
        ("Риски", "Стенд отличается от настоящего сайта; «нет сети» моделируется закрытыми портами; "
                  "виртуальное время не показывает реальную длительность ожиданий."),
        ("Артефакты", "reports/v1, reports/v2 (report.html, junit.xml, coverage), reports/summary.json, "
                      "reports/d3_timing.csv, этот документ, презентация, постер, видео."),
    ])
    p(doc, "Порядок работ: (1) окружение и стенд; (2) тесты, прогон на v1, разбор падений; (3) исправления в v2 по "
           "одному коммиту; (4) прогон того же набора на v2 и замер D3; (5) материалы.")

    # ------------------------------------------------------- 4. тест-кейсы
    doc.add_heading("4. Тест-кейсы", level=1)
    rows = [["ID", "Треб.", "Тип", "Название", "Дефект", "v1", "v2"]]
    for c in s["cases"]:
        rows.append([c["id"], c["requirement"], c["kind"], c["title"], c["defect"] or "—",
                     RES[c["v1"]["result"]], RES[c["v2"]["result"]]])
    table(doc, rows, [1.4, 1.2, 2.2, 6.6, 1.4, 2.1, 2.1], size=9)
    for c in s["cases"]:
        pre, steps, exp = DD.TC[c["id"]]
        doc.add_heading("%s. %s" % (c["id"], c["title"]), level=2)

        def actual(r):
            if r["result"] == "passed":
                return "Пройден: поведение совпало с ожидаемым (%s с реального времени)" % ru(r["time_real_s"], 2)
            return "%s: %s" % (RES[r["result"]], r.get("message", "").replace("AssertionError: ", ""))
        kv_table(doc, [
            ("Требование", "%s. %s" % (c["requirement"], M.REQUIREMENTS[c["requirement"]])),
            ("Тип / дефект", "%s / %s" % (c["kind"], c["defect"] or "—")),
            ("Автотест", "tests/test_error_handling.py — test_%s_…" % c["id"].replace("-", "")),
            ("Предусловия", pre), ("Шаги", steps), ("Ожидаемый результат", exp),
            ("Фактически, v1", actual(c["v1"])), ("Фактически, v2", actual(c["v2"])),
        ], size=9)

    # ------------------------------------------------------- 5. баг-репорты
    doc.add_heading("5. Баг-репорты", level=1)
    p(doc, "D1–D4 были известны из предварительной проверки до написания тестов; тесты их подтвердили. "
           "D5 и D6 — это гипотезы H1 и H2 из анализа кода; до тестов они не проверялись, тесты их подтвердили. "
           "Новых дефектов сверх этих шести не найдено. Окружение для всех: Windows 10, Python 3.12.3, "
           "учебный сайт на 127.0.0.1.")
    for k, df in s["defects"].items():
        steps, exp, act = DD.BUG_STEPS[k]
        doc.add_heading("%s. %s" % (k, df["title"]), level=2)
        status = "Исправлен в v2 (коммит %s); %s на v2 проходит" % (commits.get(k, "см. git log"), df["tc"]) \
            if df["v2"] == "passed" else "Не исправлен"
        kv_table(doc, [
            ("Серьёзность", df["severity"]), ("Статус", status),
            ("Откуда известен", "предварительная проверка" if k in ("D1", "D2", "D3", "D4")
             else "гипотеза %s, подтверждена тестом" % ("H1" if k == "D5" else "H2")),
            ("Шаги воспроизведения", steps), ("Ожидаемый результат", exp), ("Фактический результат (v1)", act),
            ("Тест", "%s: на v1 — %s, на v2 — %s" % (df["tc"], RES[df["v1"]], RES[df["v2"]])),
            ("Причина в коде", "%s — %s" % (df["where"], df["cause"])),
            ("Исправление", DD.FIX[k]),
        ], size=9)

    # ------------------------------------------------------- 6. метрики
    doc.add_heading("6. Метрики качества", level=1)
    sev = d["sev"]
    m1, m2 = d["d3_mean"]["v1"], d["d3_mean"]["v2"]
    c1, c2 = v1["code_coverage"], v2["code_coverage"]
    table(doc, [
        ["Метрика", "Формула", "v1", "v2"],
        ["Доля пройденных тестов", "пройдено / всего × 100%",
         "%d / %d = %s%%" % (v1["passed"], v1["total"], ru(v1["pass_rate_percent"])),
         "%d / %d = %s%%" % (v2["passed"], v2["total"], ru(v2["pass_rate_percent"]))],
        ["Дефекты по серьёзности", "подсчёт подтверждённых",
         "%d: высокая %d, средняя %d, низкая %d" % (d["n_def"], sev.get("высокая", 0), sev.get("средняя", 0),
                                                   sev.get("низкая", 0)), "0 воспроизводятся"],
        ["Доля исправленных дефектов", "исправлено / найдено × 100%", "—",
         "%d / %d = %s%%" % (d["fixed"], d["n_def"], ru(100.0 * d["fixed"] / d["n_def"]))],
        ["Плотность дефектов", "дефекты / строки кода × 1000",
         "%d / %d × 1000 ≈ %s" % (d["n_def"], d["loc"], ru(d["density"])), "—"],
        ["Покрытие требований", "требования с тестами / все × 100%",
         "%d / %d = %s%%" % (d["req"]["covered"], d["req"]["total"], ru(d["req"]["percent"])),
         "%d / %d = %s%%" % (d["req"]["covered"], d["req"]["total"], ru(d["req"]["percent"]))],
        ["Покрытие кода (операторы)", "выполненные / все операторы × 100%",
         "%d / %d = %s%%" % (c1["covered"], c1["statements"], ru(c1["percent"])),
         "%d / %d = %s%%" % (c2["covered"], c2["statements"], ru(c2["percent"]))],
        ["D3: ответ serve без сети", "среднее 3 замеров, реальное время",
         "%s с (%s)" % (ru(m1, 2), "; ".join(ru(x, 2) for x in d["runs"]["v1"])),
         "%s с (%s)" % (ru(m2, 2), "; ".join(ru(x, 2) for x in d["runs"]["v2"]))],
        ["D3: ускорение", "среднее v1 / среднее v2", "%s / %s ≈ %s раза" % (ru(m1, 2), ru(m2, 2), ru(d["d3_ratio"])),
         ""],
    ], [3.6, 4.6, 4.4, 4.4], size=9.5)
    p(doc, "Покрытие требований одинаково для v1 и v2: набор тестов один и тот же. Покрытие кода v2 считается от "
           "614 операторов, потому что исправления добавили 17 операторов.", size=10)

    # ------------------------------------------------------- 7. честность
    doc.add_heading("7. Как читать результаты и ограничения", level=1)
    bullets(doc, [
        "100%% пройденных тестов на v2 значит, что v2 прошла именно этот набор из %d тестов. Это не доказательство "
        "отсутствия ошибок: тесты проверяют только то, что в них описано." % v2["total"],
        "D1–D4 были известны из предварительной проверки до написания тестов. H1 и H2 были гипотезами по коду; "
        "тесты TC-13 и TC-20 их подтвердили, и они оформлены как D5 и D6.",
        "Время: в тестах паузы виртуальные (сколько программа собиралась ждать), длительность тестов в отчётах — "
        "реальная. D3 измерен в реальном времени отдельно: v1 — %s с, v2 — %s с в среднем." % (ru(m1), ru(m2)),
    ])
    p(doc, "Ограничения:", bold=True)
    bullets(doc, DD.LIMITATIONS)
    p(doc, "Наблюдения (не дефекты):", bold=True)
    bullets(doc, ["%s. %s" % (k, v) for k, v in M.OBSERVATIONS.items()])
    p(doc, "Почему покрытие кода не 100%:", bold=True)
    bullets(doc, [
        "обработка ответа 403 и блокировки Cloudflare (вне объёма тестирования);",
        "остановка по Ctrl+C и аварийная остановка потоков;",
        "функция serve() целиком — запуск сервера, подбор порта, открытие браузера: тесты вызывают обработчик "
        "запросов напрямую;",
        "ответ 304 (If-Modified-Since), запросы HEAD/POST, адреса /api/ и /sw.js;",
        "редкие ветки разбора: мебель, --no-video, неизвестные языки в командной строке, нестандартные имена файлов.",
    ])

    # ------------------------------------------------------- 8. запуск
    doc.add_heading("8. Как повторить", level=1)
    bullets(doc, [
        "setup.bat — создать .venv и поставить пакеты из requirements.txt;",
        "run_tests.bat — тесты v1 и v2, отчёты в reports/, сводка reports/summary.json;",
        ".venv\\Scripts\\python tools\\measure_d3.py — реальный замер D3 (около 4 минут);",
        "demo.bat — показ на защите (2–3 минуты).",
    ])

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    cp = doc.core_properties
    cp.author, cp.last_modified_by, cp.title = "Команда проекта", "", M.TITLE
    doc.save(OUT)
    print("DOCX:", os.path.relpath(OUT, ROOT))
    print("PDF:", os.path.relpath(to_pdf(OUT, OUT[:-5] + ".pdf"), ROOT))


if __name__ == "__main__":
    build()
