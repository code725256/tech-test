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

    # ------------------------------------------------- 1. объект и цель, 2. методы
    h1 = 96
    cw = (R - L - GAP) / 2
    section(s, L, y, cw, h1, "1. Объект и цель")
    bullets(s, L + 7, y + 23, cw - 14, h1 - 26, [
        "Офлайн-копия Arknights Story Reader и моя программа arkoffline.py (serve: отдаёт копию, докачивает файлы)",
        "Цель: ошибки в копии и в сети не ломают чтение и не портят файлы",
    ], size=24)
    text(s, Mm(L + 7), Mm(y + h1 - 25), Mm(cw - 14), Mm(23), [(M.SITE_CREDIT, 18, {"color": INK2})])
    x2 = L + cw + GAP
    section(s, x2, y, cw, h1, "2. Методы")
    bullets(s, x2 + 7, y + 23, cw - 14, h1 - 26, [
        "pytest + Playwright, настоящий Edge; всё на 127.0.0.1, запросов наружу 0",
        "Сбои: удалённые и испорченные файлы, выключенная программа, обрыв и «нет сети» при докачке",
        "Один набор тестов для current и current_fixed; разбор каждого падения",
    ], size=24)
    y += h1 + GAP

    # ------------------------------------------- 3. реализация и результаты
    h3 = 392
    section(s, L, y, R - L, h3, "3. Практическая реализация и результаты")
    iy = y + 24
    lx, rx, colw = L + 7, L + (R - L) / 2 + 4, (R - L) / 2 - 11
    cs, fs, co, fo = d["cur_site"], d["fix_site"], d["cur_old"], d["fix_old"]
    # ряд A: скриншот и что ломали
    sw = 145
    s.shapes.add_picture(os.path.join(IMG, "screen_site.png"), Mm(lx), Mm(iy), width=Mm(sw))
    text(s, Mm(lx), Mm(iy + sw / 1.6 + 1), Mm(sw), Mm(20),
         [("Главная копии через serve, кадр TC-22. Материалы игры — правообладателей", 16, {"color": INK2})])
    tx = lx + sw + 10
    text(s, Mm(tx), Mm(iy), Mm(R - 7 - tx), Mm(118), [
        ("TC-22…37 в Edge на офлайн-копии: 7 позитивных, 9 негативных", 26, {"bold": True, "space_after": 6}),
        ("Позитивные: главная, история, переход «Далее», картинки, комикс, оператор, поиск", SMALL,
         {"bullet": True, "space_after": 4}),
        ("Негативные: нет картинки, музыки, файла истории; битый JSON; неверный адрес; программа выключена; "
         "обрыв докачки; нет сети при докачке", SMALL, {"bullet": True, "space_after": 4}),
        ("Портится временная копия на жёстких ссылках; у каждого теста своя user_data и профиль браузера",
         SMALL, {"bullet": True, "space_after": 4}),
        ("Этап отработки: учебный стенд «Библиотека маяка», v1 → v2: %d → %d из %d (TC-01…21); "
         "те же тесты прогнаны на current" % (d["v1"]["passed"], d["v2"]["passed"], d["v2"]["total"]), SMALL,
         {"bullet": True, "color": INK2}),
    ])
    # ряд B: главный график и D3
    gy = iy + sw / 1.6 + 19
    text(s, Mm(lx), Mm(gy), Mm(colw), Mm(12), [("current против current_fixed", 28, {"bold": True})])
    s.shapes.add_picture(os.path.join(IMG, "chart_main.png"), Mm(lx), Mm(gy + 13), width=Mm(colw))
    text(s, Mm(rx), Mm(gy), Mm(colw), Mm(12), [("D3: докачка без сети, реальное время", 28, {"bold": True})])
    s.shapes.add_picture(os.path.join(IMG, "chart_d3.png"), Mm(rx), Mm(gy + 13), width=Mm(colw))
    text(s, Mm(rx), Mm(gy + 15 + colw * 9 / 26), Mm(colw), Mm(30), [
        ("TC-36: ответ на отсутствующую картинку — %s с на current, %s с на current_fixed. Каждая полоса "
         "слева — отдельный прогон; «не применимо» — 0." % (M.ru(d["d3"]["current"]), M.ru(d["d3"]["current_fixed"])),
         SMALL, {"color": INK2})])
    # ряд C: D1 до/после и таблица дефектов
    cy = gy + 13 + colw * 12 / 26 + 4
    text(s, Mm(lx), Mm(cy), Mm(colw), Mm(12), [("D1: картинка после обрыва докачки (TC-35)", 28, {"bold": True})])
    s.shapes.add_picture(os.path.join(IMG, "d1_compare.png"), Mm(lx), Mm(cy + 13), width=Mm(colw))
    b1 = d["d1"]["current"]
    text(s, Mm(lx), Mm(cy + 14 + colw * 892 / 2584), Mm(colw), Mm(20),
         [("current отдаёт %s из %s байт — фона нет; current_fixed — картинку целиком" % (
             "{:,}".format(b1["bytes"]).replace(",", " "), "{:,}".format(b1["of"]).replace(",", " ")),
           18, {"color": INK2})])
    rows = [["ID", "Дефект моей программы", "current", "fixed"]]
    colors = {}
    for i, (k, df) in enumerate(d["s"]["defects"].items(), 1):
        rows.append([k, M.SHORT_DEFECTS[k], "есть" if df["current"] == "present" else "нет",
                     "есть" if df["current_fixed"] == "present" else "нет"])
        colors[(i, 2)] = BAD if df["current"] == "present" else GOOD
        colors[(i, 3)] = BAD if df["current_fixed"] == "present" else GOOD
    text(s, Mm(rx), Mm(cy), Mm(colw), Mm(12), [("Дефекты D1–D6", 28, {"bold": True})])
    table(s, Mm(rx), Mm(cy + 13), [Mm(18), Mm(176), Mm(38), Mm(34)], Mm(11), rows, SMALL, colors=colors,
          align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.CENTER])
    text(s, Mm(rx), Mm(cy + 13 + 7 * 11 + 3), Mm(colw), Mm(30),
         [("Источники: " + "; ".join(t.split(" — ")[0].split(":")[0].split(", ")[0] if i else
                                       "arknights.timo.beer (Timo)" for i, t in enumerate(M.SOURCES)), 18,
           {"color": INK2})])
    y += h3 + GAP

    # --------------------------------------------------- 4. выводы | QR
    h4 = 104
    qw = 158
    w4 = R - L - qw - GAP
    section(s, L, y, w4, h4, "4. Выводы и личный вклад")
    conc = [
        "Браузер: current %d из %d → current_fixed %d из %d; стенд: %d из %d → %d из %d. Исправлено %d из %d" % (
            cs["passed"], cs["total"], fs["passed"], fs["total"], co["passed"], co["total"], fo["passed"],
            fo["total"], d["fixed"], d["n_def"]),
        "Сайт (не дефекты программы): портреты, которых нет в его списках; скрипт Cloudflare; свои сообщения об ошибках",
        "Ошибки тестов: Т1–Т6 исправлены, все версии перепрогнаны. Ограничения: выборка копии, закрытые порты, только Edge",
    ]
    paras = [(t, 22, {"bullet": True, "space_after": 3}) for t in conc]
    for i, (n, c) in enumerate(M.members(), 1):
        paras.append(("%d. %s — %s" % (i, n, c), 22, {"space_after": 0}))
    text(s, Mm(L + 7), Mm(y + 22), Mm(w4 - 14), Mm(h4 - 24), paras)
    qx = L + w4 + GAP
    section(s, qx, y, qw, h4, "QR-КОД")
    frame(s, Mm(qx + 6), Mm(y + 23), Mm(76), Mm(76), line=INK2, width_pt=1.5, dash=True, name="QR_PLACE")
    text(s, Mm(qx + 88), Mm(y + 27), Mm(qw - 92), Mm(76),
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
