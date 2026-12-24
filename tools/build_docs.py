# -*- coding: utf-8 -*-
"""Документация проекта: один DOCX + PDF.

  python tools/build_docs.py   -> docs/test_documentation.docx, docs/test_documentation.pdf
Числа берутся из reports/summary.json; хеши коммитов — из git этой папки.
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

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests_site"))
import catalog_site as CS  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docs_data as DD  # noqa: E402
import materials as M  # noqa: E402
from office import to_pdf  # noqa: E402

ROOT = M.ROOT
OUT = os.path.join(ROOT, "docs", "test_documentation.docx")
NAVY = RGBColor(0x1F, 0x3A, 0x4D)
RED = RGBColor(0xC0, 0x00, 0x00)
RES = {"passed": "Пройден", "failed": "Не пройден", "error": "Ошибка запуска", "not run": "Не запускался",
       "not applicable": "Не применимо", "not_applicable": "Не применимо"}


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
            if subj.startswith("current_fixed %s:" % k):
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
    for name, size in (("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11.5), ("Title", 24)):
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


def picture(doc, path, width_cm, caption):
    doc.add_picture(path, width=Cm(width_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap = p(doc, caption, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    for r in cap.runs:
        r.italic = True


def tot(t):
    """«15 пройдено, 6 упало из 21» + «не применимо» отдельно, если есть."""
    out = "%d из %d пройдено, упало %d" % (t["passed"], t["total"], t["failed"])
    if t.get("not_applicable"):
        out += ", не применимо %d" % t["not_applicable"]
    return out


def build():
    d = M.load()
    s = d["s"]
    ru = M.ru
    commits = git_commits()
    cur, fix = d["cur_old"], d["fix_old"]
    cs, fs = d["cur_site"], d["fix_site"]
    smp = d["sample"] or {}
    all_req = dict(M.REQUIREMENTS)
    all_req.update(CS.REQUIREMENTS)
    cases_by_req = {}
    for c in s["cases"] + s["site_cases"]:
        cases_by_req.setdefault(c["requirement"], []).append(c["id"])
    n_req_cov = sum(1 for r in all_req if cases_by_req.get(r))
    doc = Document()
    setup(doc)

    # ---------------------------------------------------------------- титул
    doc.add_paragraph(M.TITLE, style="Title")
    p(doc, "Тестовая документация: объект, требования, тест-план, тест-кейсы, баг-репорты, метрики, разбор находок", size=13)
    p(doc, "Дисциплина: %s" % M.DISCIPLINE)
    p(doc, "Тема 26 «Тестирование обработки ошибок». Объект: офлайн-копия сайта Arknights Story Reader и текущая "
           "версия моей программы arkoffline.py, которая её отдаёт и докачивает.")
    p(doc, "Группа: %s" % M.group())
    for i, (n, c) in enumerate(M.members(), 1):
        p(doc, "Участник %d: %s — вклад: %s" % (i, n, c), space_after=0)
    p(doc, "")
    p(doc, M.SITE_CREDIT, size=9.5)
    p(doc, "Данные прогонов: current — %s, current_fixed — %s (время запуска из junit.xml). Все числа в документе "
           "взяты из reports/summary.json; результаты разных версий не складываются." %
      (cur["run_at"][:16].replace("T", " "), fix["run_at"][:16].replace("T", " ")), size=9.5)

    # ------------------------------------------------------- 1. объект
    doc.add_heading("1. Объект тестирования", level=1)
    p(doc, "Офлайн-копия сайта Arknights Story Reader (arknights.timo.beer, автор Timo) — читалка историй игры: "
           "главная, истории с фонами, персонажами и музыкой, комиксы, страницы операторов, поиск. Код страниц "
           "сайта чужой; я его не меняю и не оцениваю как свой.")
    p(doc, "arkoffline.py (текущая версия, %d строк, Python без сторонних библиотек) — моя программа:" % d["loc"])
    bullets(doc, [
        "update — скачивает сайт в папку копии, запоминает версии файлов, ошибки пишет в _state/errors.txt;",
        "serve — локальный сервер для чтения копии в браузере; умеет частичные ответы (Range) и докачку "
        "недостающих файлов в user_data\\extra, если есть сеть.",
    ])
    p(doc, "Что проверяется: как программа и копия ведут себя при ошибках — нет файла картинки, музыки или истории, "
           "повреждённый JSON, несуществующий адрес, программа выключена во время чтения, обрыв и отсутствие сети "
           "при докачке; плюс прежние ошибки загрузки (404, 429, 500, обрывы, таймауты) на учебном стенде.")
    p(doc, "Версии:", bold=True)
    bullets(doc, [
        "app/current — копия текущей программы; изменены только адреса по умолчанию (127.0.0.1:8100/8101) и порт "
        "serve (8102); остальные файлы (arkdata.py, ru-*) скопированы без изменений;",
        "app/current_fixed — current с исправлениями D1–D6, по одному коммиту на дефект;",
        "этап отработки тестов: app/original (ранняя версия программы, SHA-256 28fa31e9…c4f13a, не меняется), "
        "v1 (локальные адреса) и v2 (v1 + исправления) на учебном стенде «Библиотека маяка».",
    ])
    p(doc, "Офлайн-копия в тестах — выборка из полной копии: %s файлов (%s МБ), страницы: история Terra Night of "
           "Rap (4 части), Barrage Fortress, Terra Investment Masterclass, комикс Wandering Records: Gold of Crowns, "
           "оператор Nearl, плюс общие файлы сайта. Выборка лежит в site_sample (в .gitignore, в архив не входит). "
           "Перед сбоями портится временная копия на жёстких ссылках, выборка не меняется: контрольные суммы "
           "проверяются после прогона." % (smp.get("files", "—"), ru(smp.get("bytes", 0) / 1048576, 0)))
    picture(doc, os.path.join(ROOT, "poster", "img", "screen_site.png"), 15,
            "Главная офлайн-копии через arkoffline.py serve (current_fixed, кадр теста TC-22). " + M.SITE_CREDIT_SHORT + ".")

    # ------------------------------------------------------- 2. требования
    doc.add_heading("2. Требования R1–R19", level=1)
    p(doc, "R1–R15 проверяются на учебном стенде (TC-01…TC-21), R16–R19 и часть R9, R14 — в браузере на офлайн-копии "
           "(TC-22…TC-37).", size=10)
    table(doc, [["ID", "Требование", "Тест-кейсы"]] +
          [[r, t, ", ".join(cases_by_req.get(r, []))] for r, t in all_req.items()], [1.3, 11.4, 4.3], size=9)

    # ------------------------------------------------------- 3. тест-план
    doc.add_heading("3. Тест-план", level=1)
    kv_table(doc, [
        ("Цель", "Проверить, что ошибки в данных копии и в сети не ломают чтение и не портят копию; найти, оформить "
                 "и исправить дефекты программы; отделить их от поведения чужого сайта и от ошибок тестов."),
        ("В объёме", "serve текущей версии с офлайн-копией в Edge: 7 позитивных и 9 негативных сценариев; update и "
                     "serve на учебном стенде: 21 сценарий (404/429/500, обрывы, таймауты, нет сети, повреждённый "
                     "state.json, пути с ../, Range, errors.txt)."),
        ("Вне объёма", "Настоящий сайт arknights.timo.beer (по правилам проекта к нему нет ни одного запроса); код "
                       "страниц сайта; перевод, синхронизация, режим «Зеркало», настройки; производительность; другие "
                       "браузеры и ОС."),
        ("Подход", "Чёрный ящик с внедрением сбоев: удаление и порча файлов во временной копии, остановка программы, "
                   "локальный источник докачки с обрывом или выключенный. Один набор тестов для current и "
                   "current_fixed. Падение разбирается: дефект программы, поведение сайта или ошибка теста."),
        ("Автоматизация", "pytest 9.2.0; Playwright 1.66 + Microsoft Edge 159 (channel msedge); pytest-html, "
                          "coverage. xfail и skip не используются. Запросы браузера не на 127.0.0.1 блокируются и "
                          "считаются — в каждом тесте их 0."),
        ("Окружение", "Windows 10 Pro 19045, Python 3.12.3, .venv в папке проекта, порты 8100 и выше; у каждого "
                      "теста своя user_data программы и свой профиль браузера."),
        ("Критерии выхода", "Все 37 тест-кейсов выполнены на current и current_fixed; каждое падение разобрано; "
                            "подтверждённые дефекты исправлены в current_fixed и перепроверены тем же набором."),
        ("Риски", "Выборка меньше полной копии; «нет сети» — закрытые порты; браузерные тесты не дают покрытия кода."),
        ("Артефакты", "reports/current, reports/current_fixed (report.html, junit.xml, coverage), reports/site "
                      "(index.html, TC-xx.json/.png/.log), reports/summary.json, этот документ, презентация, постер."),
    ])

    # ------------------------------------------------------- 4. результаты
    doc.add_heading("4. Итоги прогонов", level=1)
    p(doc, "Каждая строка — отдельный прогон одной версии; суммы между строками не считаются.", size=10)
    table(doc, [
        ["Набор", "Версия", "Всего", "Пройдено", "Упало", "Не применимо"],
        ["TC-22…TC-37, Edge, офлайн-копия", "current", cs["total"], cs["passed"], cs["failed"], cs.get("not_applicable", 0)],
        ["", "current_fixed", fs["total"], fs["passed"], fs["failed"], fs.get("not_applicable", 0)],
        ["TC-01…TC-21, учебный стенд", "current", cur["total"], cur["passed"], cur["failed"], cur.get("not_applicable", 0)],
        ["", "current_fixed", fix["total"], fix["passed"], fix["failed"], fix.get("not_applicable", 0)],
        ["TC-01…TC-21, этап отработки", "v1", d["v1"]["total"], d["v1"]["passed"], d["v1"]["failed"], d["v1"].get("not_applicable", 0)],
        ["", "v2", d["v2"]["total"], d["v2"]["passed"], d["v2"]["failed"], d["v2"].get("not_applicable", 0)],
    ], [5.6, 2.8, 1.6, 2.2, 1.8, 3.0], size=9.5)
    p(doc, "На этапе 4 пять старых тестов (TC-04, 16, 18, 19, 20) к current не подключались: у make_handler "
           "другие параметры. На этапе 5 в tests/harness.py добавлен адаптер; проверки и ожидаемые результаты не "
           "менялись. Теперь «не применимо» — 0 на обеих версиях. На current из этих пяти не прошли TC-19 (D3) и "
           "TC-20 (D6).", size=10)

    # ------------------------------------------------------- 5. тест-кейсы
    doc.add_heading("5. Тест-кейсы", level=1)
    doc.add_heading("5.1. Офлайн-копия в браузере: TC-22…TC-37", level=2)
    rows = [["ID", "Треб.", "Тип", "Название", "current", "current_fixed"]]
    for c in s["site_cases"]:
        rows.append([c["id"], c["requirement"], c["kind"], c["title"], RES[c["current"]["result"]],
                     RES[c["current_fixed"]["result"]]])
    table(doc, rows, [1.4, 1.2, 2.2, 6.6, 2.8, 2.8], size=9)
    doc.add_heading("5.2. Учебный стенд: TC-01…TC-21", level=2)
    rows = [["ID", "Треб.", "Название", "Дефект", "current", "current_fixed", "v1 / v2"]]
    for c in s["cases"]:
        rows.append([c["id"], c["requirement"], c["title"], c["defect"] or "—", RES[c["current"]["result"]],
                     RES[c["current_fixed"]["result"]],
                     "%s / %s" % (RES[c["v1"]["result"]].lower(), RES[c["v2"]["result"]].lower())])
    table(doc, rows, [1.3, 1.1, 5.4, 1.4, 2.4, 2.4, 3.0], size=8.5)

    doc.add_heading("5.3. Описание тест-кейсов", level=2)

    def actual_site(r):
        if r["result"] == "passed":
            return "Пройден (%s с реального времени; запросов наружу: %d)" % (ru(r["seconds"], 1), r["external_requests"])
        return "%s: не выполнено — %s" % (RES[r["result"]], "; ".join(r["failed_checks"]))

    def actual_old(r):
        if r["result"] == "passed":
            return "Пройден (%s с реального времени)" % ru(r["time_real_s"], 2)
        return "%s: %s" % (RES[r["result"]], r.get("message", "").replace("AssertionError: ", ""))

    for c in s["site_cases"] + s["cases"]:
        pre, steps, exp = DD.TC[c["id"]]
        site = c["id"] in CS.CASES
        doc.add_heading("%s. %s" % (c["id"], c["title"]), level=3)
        f = actual_site if site else actual_old
        kv_table(doc, [
            ("Требование", "%s. %s" % (c["requirement"], all_req[c["requirement"]])),
            ("Автотест", ("tests_site/test_site.py" if site else "tests/test_error_handling.py") +
             " — test_%s_…" % c["id"].replace("-", "")),
            ("Предусловия", pre), ("Шаги", steps), ("Ожидаемый результат", exp),
            ("Фактически, current", f(c["current"])), ("Фактически, current_fixed", f(c["current_fixed"])),
        ], size=9)

    # ------------------------------------------------------- 6. баг-репорты
    doc.add_heading("6. Баг-репорты (дефекты моей программы)", level=1)
    p(doc, "Шесть дефектов были найдены на этапе отработки (v1) и подтверждены в текущей версии: старые тесты на "
           "app/current и браузерные тесты на офлайн-копии. Окружение: Windows 10, Python 3.12.3, Edge 159, всё на "
           "127.0.0.1.")
    picture(doc, os.path.join(ROOT, "poster", "img", "d1_compare.png"), 16.5,
            "D1, тест TC-35: после обрыва докачки current отдаёт половину картинки (фона нет), current_fixed — "
            "картинку целиком. " + M.SITE_CREDIT_SHORT + ".")
    old_ids = {c["id"]: c for c in s["cases"]}
    site_ids = {c["id"]: c for c in s["site_cases"]}
    for k, df in s["defects"].items():
        steps, exp, act = DD.BUG_STEPS[k]
        if k == "D1":
            act = act % ("{:,}".format(d["d1"]["current"]["bytes"]).replace(",", " "),
                         "{:,}".format(d["d1"]["current"]["of"]).replace(",", " "))
        if k == "D3":
            act = act % (ru(d["d3"]["current"]), ru(d["d3"]["current_fixed"]))
        tests = []
        for t in df["evidence"]:
            c = old_ids.get(t) or site_ids.get(t)
            tests.append("%s: current — %s, current_fixed — %s" % (t, RES[c["current"]["result"]].lower(),
                                                                    RES[c["current_fixed"]["result"]].lower()))
        doc.add_heading("%s. %s" % (k, df["title"]), level=2)
        status = "Исправлен в current_fixed (коммит %s)" % commits.get(k, "см. git log") \
            if df["current"] == "present" and df["current_fixed"] == "absent" else "Не исправлен"
        kv_table(doc, [
            ("Серьёзность", df["severity"]), ("Статус", status),
            ("Шаги воспроизведения", steps), ("Ожидаемый результат", exp), ("Фактический результат (current)", act),
            ("Тесты", "\n".join(tests)),
            ("Причина в коде", "%s — %s" % (DD.WHERE_CURRENT[k], df["cause"])),
            ("Исправление", DD.FIX[k]),
        ], size=9)

    # ------------------------------------------------------- 7. метрики
    doc.add_heading("7. Метрики качества", level=1)
    sev = d["sev"]
    cc, fc = cur["code_coverage"]["arkoffline_py"], fix["code_coverage"]["arkoffline_py"]

    def rate(t):
        return "%d / %d = %s%%" % (t["passed"], t["total"] - t.get("not_applicable", 0), ru(t["pass_rate_percent"]))
    table(doc, [
        ["Метрика", "Формула", "current", "current_fixed"],
        ["Пройдено, браузер TC-22…37", "пройдено / применимые × 100%", rate(cs), rate(fs)],
        ["Пройдено, стенд TC-01…21", "пройдено / применимые × 100%", rate(cur), rate(fix)],
        ["Дефекты по серьёзности", "подсчёт подтверждённых",
         "%d: высокая %d, средняя %d, низкая %d" % (d["present"]["current"], sev.get("высокая", 0),
                                                   sev.get("средняя", 0), sev.get("низкая", 0)),
         "%d воспроизводятся" % d["present"]["current_fixed"]],
        ["Доля исправленных дефектов", "исправлено / найдено × 100%", "—",
         "%d / %d = %s%%" % (d["fixed"], d["n_def"], ru(100.0 * d["fixed"] / d["n_def"]))],
        ["Плотность дефектов", "дефекты / строки arkoffline.py × 1000",
         "%d / %d × 1000 ≈ %s" % (d["n_def"], d["loc"], ru(d["density"], 2)), "—"],
        ["Покрытие требований", "требования с тестами / все × 100%",
         "%d / %d" % (n_req_cov, len(all_req)), "%d / %d" % (n_req_cov, len(all_req))],
        ["Покрытие кода arkoffline.py", "выполненные / все операторы (только TC-01…21)",
         "%d / %d = %s%%" % (cc["covered"], cc["statements"], ru(cc["percent"])),
         "%d / %d = %s%%" % (fc["covered"], fc["statements"], ru(fc["percent"]))],
        ["D3: ответ без сети (TC-36)", "реальное время, Edge", "%s с" % ru(d["d3"]["current"]),
         "%s с" % ru(d["d3"]["current_fixed"])],
        ["D1: картинка после обрыва (TC-35)", "отдано байт / размер",
         "%d / %d" % (d["d1"]["current"]["bytes"], d["d1"]["current"]["of"]),
         "%d / %d" % (d["d1"]["current_fixed"]["bytes"], d["d1"]["current_fixed"]["of"])],
        ["Запросы наружу (TC-22…37)", "заблокированные запросы не на 127.0.0.1",
         str(cs.get("external_requests", 0)), str(fs.get("external_requests", 0))],
    ], [4.2, 4.8, 4.0, 4.0], size=9)
    p(doc, "Этап отработки (стенд): v1 — %s; v2 — %s; D3 на стенде — %s с и %s с в среднем по 3 замерам." %
      (tot(d["v1"]), tot(d["v2"]), ru(d["stand_mean"].get("v1", 0), 2) if d["stand_mean"] else "—",
       ru(d["stand_mean"].get("v2", 0), 2) if d["stand_mean"] else "—"), size=10)
    p(doc, "Покрытие кода текущей версии низкое (около трети операторов), потому что программа выросла: русский "
           "интерфейс, синхронизация, настройки, поиск данных — это вне объёма, а браузерные тесты покрытие не "
           "считают.", size=10)

    # ------------------------------------------------------- 8. разбор находок
    doc.add_heading("8. Разбор находок", level=1)
    p(doc, "Каждое падение и каждая странность в прогонах отнесены к одной из групп. Ничего не подсаживалось.", size=10)
    groups = [("8.1. Поведение чужого сайта (его код не мой, не дефект программы)", "site"),
              ("8.2. Ошибки тестов (исправлены, все версии перепрогнаны)", "test"),
              ("8.3. Наблюдения", "note")]
    doc.add_heading("Дефекты моей программы", level=2)
    bullets(doc, ["%s (%s). %s" % (fid, where, text) for kind, fid, where, text in CS.FINDINGS if kind == "program"])
    for title, kind in groups:
        doc.add_heading(title, level=2)
        bullets(doc, ["%s (%s). %s" % (fid, where, text) for k, fid, where, text in CS.FINDINGS if k == kind])
    doc.add_heading("8.4. Ограничения", level=2)
    bullets(doc, [x % {"files": smp.get("files", "—"), "cov": ru(cc["percent"])} if "%(" in x else x
                  for x in DD.LIMITATIONS])

    # ------------------------------------------------------- 9. запуск
    doc.add_heading("9. Как повторить", level=1)
    bullets(doc, [
        "setup.bat — создать .venv и поставить пакеты из requirements.txt (Playwright использует установленный Edge);",
        "run_tests.bat — тесты на учебном стенде (TC-01…TC-21) для выбранных версий; работает из архива;",
        "run_site_tests.bat — браузерные тесты TC-22…TC-37; нужна локальная офлайн-копия: tools\\make_site_sample.py "
        "<папка полной копии> создаёт site_sample. Копии в архиве нет — это чужие материалы;",
        "demo_site.bat — показ на защите (около 75 с, без интернета); demo.bat — показ на учебном стенде.",
    ])

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    cp = doc.core_properties
    cp.author, cp.last_modified_by, cp.title = "Команда проекта", "", M.TITLE
    doc.save(OUT)
    print("DOCX:", os.path.relpath(OUT, ROOT))
    print("PDF:", os.path.relpath(to_pdf(OUT, OUT[:-5] + ".pdf"), ROOT))


if __name__ == "__main__":
    build()
