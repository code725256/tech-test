# -*- coding: utf-8 -*-
"""Постер А1 (594×841 мм, вертикальный) по макету из задания: PPTX + PDF.

  python tools/build_poster.py      -> poster/poster_A1.pptx, poster/poster_A1.pdf
Перед запуском: tools/make_charts.py и tools/make_screenshots.py (картинки в poster/img).
QR-код вставляет poster/make_qr.py <ссылка>.
"""
import os
import sys

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Mm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import materials as M  # noqa: E402
from office import to_pdf  # noqa: E402
from pptx_kit import (BAD, GOOD, HEAD_FONT, INK, INK2, NAVY, TINT, WHITE, arrow, box_text, frame,  # noqa: E402
                      table, text)

ROOT = M.ROOT
IMG = os.path.join(ROOT, "poster", "img")
OUT = os.path.join(ROOT, "poster", "poster_A1.pptx")

W, H = 594, 841          # мм
L, R = 20, 574           # поля
BODY, HEAD, SMALL = 26, 44, 24   # пт: основной текст, заголовки разделов, таблицы и подписи
GAP = 6


def head(slide, x, y, w, t):
    text(slide, Mm(x), Mm(y), Mm(w), Mm(18), [(t, HEAD, {"bold": True, "color": NAVY, "font": HEAD_FONT})])


def section(slide, x, y, w, h, title):
    frame(slide, Mm(x), Mm(y), Mm(w), Mm(h), width_pt=3)
    head(slide, x + 7, y + 4, w - 14, title)


def bullets(slide, x, y, w, h, items, size=BODY):
    text(slide, Mm(x), Mm(y), Mm(w), Mm(h),
         [(t, size, {"bullet": True, "space_after": 6}) for t in items])


def build():
    d = M.load()
    v1, v2 = d["v1"], d["v2"]
    prs = Presentation()
    prs.slide_width, prs.slide_height = Mm(W), Mm(H)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    names = " • ".join(n for n, _ in M.members()[:2]) + " • " + M.members()[2][0]

    # ---------------------------------------------------------------- шапка
    y = 14
    text(s, Mm(L), Mm(y), Mm(R - L), Mm(14), [(M.UNIVERSITY, 40, {"bold": True, "align": PP_ALIGN.CENTER,
                                                                  "font": HEAD_FONT})])
    text(s, Mm(L), Mm(y + 15), Mm(R - L), Mm(26), [(M.TITLE, 72, {"bold": True, "align": PP_ALIGN.CENTER,
                                                                  "color": NAVY, "font": HEAD_FONT})])
    text(s, Mm(L), Mm(y + 45), Mm(R - L), Mm(12), [(M.SUBTITLE, 32, {"align": PP_ALIGN.CENTER, "color": INK2})])
    text(s, Mm(L), Mm(y + 58), Mm(R - L), Mm(12), [("%s • %s • %s" % (names, M.group(), M.DISCIPLINE), 28,
                                                     {"align": PP_ALIGN.CENTER})])
    y = 88

    # ------------------------------------------------- 1. актуальность, 2. методы
    h1 = 100
    cw = (R - L - GAP) / 2
    section(s, L, y, cw, h1, "1. Актуальность и цель")
    bullets(s, L + 7, y + 24, cw - 14, h1 - 28, [
        "Скрипт качает сайт по сети, а сеть подводит: 404, 500, 429, обрывы, зависания",
        "Цель: ошибки не портят копию и не роняют программу",
        "Задачи: 21 автотест, найти и исправить дефекты, сравнить v1 и v2",
    ])
    x2 = L + cw + GAP
    section(s, x2, y, cw, h1, "2. Методы")
    bullets(s, x2 + 7, y + 24, cw - 14, h1 - 28, [
        "15 требований R1–R15, позитивные и негативные тест-кейсы",
        "Внедрение сбоев: свой учебный сайт на 127.0.0.1",
        "pytest, pytest-html, coverage; паузы виртуальные, D3 — реальный замер",
        "Регрессия: одни и те же тесты для v1 и v2",
    ])
    y += h1 + GAP

    # ------------------------------------------- 3. реализация и результаты
    h3 = 362
    section(s, L, y, R - L, h3, "3. Практическая реализация и результаты")
    iy = y + 25
    lx, rx, colw = L + 7, L + (R - L) / 2 + 4, (R - L) / 2 - 11
    # схема решения
    bw, bh, by = 78, 34, iy + 2
    bx = [lx, lx + bw + 12, lx + 2 * (bw + 12)]
    b_test = frame(s, Mm(bx[0]), Mm(by), Mm(bw), Mm(bh), fill=NAVY, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b_test, ["pytest", "21 тест"], SMALL, color=WHITE)
    b_app = frame(s, Mm(bx[1]), Mm(by), Mm(bw), Mm(bh), fill=TINT, line=NAVY, width_pt=2,
                  shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b_app, ["arkoffline.py", "v1 · v2"], SMALL)
    b_site = frame(s, Mm(bx[2]), Mm(by), Mm(bw), Mm(bh), fill=TINT, line=NAVY, width_pt=2,
                   shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b_site, ["Учебный сайт", "сбои по команде"], SMALL)
    b_disk = frame(s, Mm(bx[1]), Mm(by + bh + 14), Mm(bw), Mm(26), fill=TINT, line=NAVY, width_pt=2,
                   shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b_disk, ["Копия на диске"], SMALL)
    mid = by + bh / 2
    arrow(s, Mm(bx[0] + bw), Mm(mid), Mm(bx[1]), Mm(mid))
    arrow(s, Mm(bx[1] + bw), Mm(mid), Mm(bx[2]), Mm(mid))
    arrow(s, Mm(bx[1] + bw / 2), Mm(by + bh), Mm(bx[1] + bw / 2), Mm(by + bh + 14))
    arrow(s, Mm(bx[0] + bw / 2), Mm(by + bh), Mm(bx[1]), Mm(by + bh + 27), dash=True)
    text(s, Mm(bx[2]), Mm(by + bh + 12), Mm(bw + 4), Mm(30),
         [("404 · 500 · 429", SMALL, {}), ("обрыв · зависание", SMALL, {}), ("отключение", SMALL, {})])
    # скриншот
    sw = colw
    s.shapes.add_picture(os.path.join(IMG, "screen_reader.png"), Mm(rx + colw - sw), Mm(iy), width=Mm(sw))
    text(s, Mm(rx + colw - sw), Mm(iy + sw * 0.4 + 1), Mm(sw), Mm(11),
         [("Скриншот: глава читается из копии, сайт выключен", SMALL, {"color": INK2})])
    # графики
    gy = iy + 122
    text(s, Mm(lx), Mm(gy), Mm(colw), Mm(12), [("Тест-кейсы: пройдено и упало", 28, {"bold": True})])
    s.shapes.add_picture(os.path.join(IMG, "chart_pass.png"), Mm(lx), Mm(gy + 13), width=Mm(colw))
    text(s, Mm(rx), Mm(gy), Mm(colw), Mm(12), [("D3: ответ serve без сети", 28, {"bold": True})])
    s.shapes.add_picture(os.path.join(IMG, "chart_d3.png"), Mm(rx), Mm(gy + 13), width=Mm(colw))
    # таблица дефектов + источники
    ty = gy + 13 + colw * 11 / 26 + 4
    rows = [["ID", "Дефект", "Серьёзность", "v1", "v2"]]
    colors = {}
    for i, (k, df) in enumerate(d["s"]["defects"].items(), 1):
        rows.append([k, M.SHORT_DEFECTS[k], df["severity"], "упал" if df["v1"] != "passed" else "прошёл",
                     "прошёл" if df["v2"] == "passed" else "упал"])
        colors[(i, 3)] = BAD if df["v1"] != "passed" else GOOD
        colors[(i, 4)] = GOOD if df["v2"] == "passed" else BAD
    cws = [Mm(18), Mm(212), Mm(52), Mm(32), Mm(36)]
    table(s, Mm(lx), Mm(ty), cws, Mm(11), rows, SMALL, colors=colors,
          align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.CENTER])
    sx = lx + 350 + 10
    text(s, Mm(sx), Mm(ty - 1), Mm(R - 7 - sx), Mm(80),
         [("Источники", 28, {"bold": True, "space_after": 2})] +
         [("%d. %s" % (i, t), SMALL, {"space_after": 2}) for i, t in enumerate(M.SOURCES, 1)])
    y += h3 + GAP

    # --------------------------------------------------- 4. выводы | QR
    h4 = 112
    qw = 158
    w4 = R - L - qw - GAP
    section(s, L, y, w4, h4, "4. Выводы и личный вклад")
    conc = [
        "v1: %d из %d (%s%%) → v2: %d из %d. Исправлено %d дефектов из %d" % (
            v1["passed"], v1["total"], M.ru(v1["pass_rate_percent"]), v2["passed"], v2["total"],
            d["fixed"], d["n_def"]),
        "D3: %s с → %s с (реальное время). 100%% — это этот набор тестов, а не «ошибок нет»" % (
            M.ru(d["d3_mean"]["v1"]), M.ru(d["d3_mean"]["v2"])),
        "Ограничения: проверен учебный сайт; «нет сети» — закрытые порты",
    ]
    paras = [(t, BODY, {"bullet": True, "space_after": 4}) for t in conc]
    for i, (n, c) in enumerate(M.members(), 1):
        paras.append(("%d. %s — %s" % (i, n, c), BODY, {"space_after": 0}))
    text(s, Mm(L + 7), Mm(y + 24), Mm(w4 - 14), Mm(h4 - 26), paras)
    qx = L + w4 + GAP
    section(s, qx, y, qw, h4, "QR-КОД")
    frame(s, Mm(qx + 6), Mm(y + 26), Mm(80), Mm(80), line=INK2, width_pt=1.5, dash=True, name="QR_PLACE")
    text(s, Mm(qx + 92), Mm(y + 30), Mm(qw - 96), Mm(76),
         [("Папка:", SMALL, {"bold": True})] +
         [(t, SMALL, {}) for t in ("презентация", "код", "инструкция", "видео")])
    y += h4 + GAP

    # ------------------------------------------------ 5. оценочный лист
    text(s, Mm(L), Mm(y), Mm(R - L), Mm(16), [("5. ОЦЕНОЧНЫЙ ЛИСТ", 40, {"bold": True, "align": PP_ALIGN.CENTER,
                                                                        "font": HEAD_FONT})])
    ty = y + 17
    RH = 11
    rh = Mm(RH)
    team = [["Командное оценивание", "Макс.", "Балл"],
            ["Актуальность и теоретическое обоснование", "10", ""], ["Методы и архитектура", "10", ""],
            ["Практическая реализация", "15", ""], ["Эксперимент и анализ результатов", "15", ""],
            ["Качество постера и QR-материалов", "10", ""], ["Итого", "60", ""]]
    C = PP_ALIGN.CENTER
    table(s, Mm(L), Mm(ty), [Mm(196), Mm(36), Mm(42)], rh, team, SMALL, bold_last=True,
          align=[PP_ALIGN.LEFT, C, C])
    ix = L + 274 + 8
    ind = [["Индивидуальное", "Макс.", "1", "2", "3"], ["Личный вклад", "15", "", "", ""],
           ["Теоретические знания", "15", "", "", ""], ["Ответы на вопросы", "10", "", "", ""],
           ["Итого", "40", "", "", ""]]
    table(s, Mm(ix), Mm(ty), [Mm(124), Mm(36), Mm(38), Mm(38), Mm(36)], rh, ind, SMALL, bold_last=True,
          align=[PP_ALIGN.LEFT, C, C, C, C])
    fy = ty + 5 * RH + 5
    fin = [["Итоговая оценка, Ф.И.О.", "60", "40", "100"], ["1. ______________", "", "", ""],
           ["2. ______________", "", "", ""], ["3. ______________", "", "", ""]]
    table(s, Mm(ix), Mm(fy), [Mm(124), Mm(50), Mm(48), Mm(50)], rh, fin, SMALL, align=[PP_ALIGN.LEFT, C, C, C])
    ny = ty + 7 * RH + 3
    text(s, Mm(L), Mm(ny), Mm(274), Mm(22),
         [("Итог = командный балл + индивидуальный балл. Для команды из двух студентов третья позиция "
           "не заполняется.", SMALL, {"color": INK2})])
    text(s, Mm(L), Mm(fy + 4 * RH + 4), Mm(R - L), Mm(11),
         [("Дата: ______________          Подпись преподавателя: ______________", SMALL, {})])

    cp = prs.core_properties
    cp.author, cp.last_modified_by, cp.title = "Команда проекта", "", M.TITLE
    prs.save(OUT)
    print("PPTX:", os.path.relpath(OUT, ROOT), "низ последнего блока: %.0f мм из %d" % (fy + 4 * RH + 15, H))
    pdf = to_pdf(OUT, OUT[:-5] + ".pdf")
    print("PDF:", os.path.relpath(pdf, ROOT))


if __name__ == "__main__":
    build()
