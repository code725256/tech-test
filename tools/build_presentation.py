# -*- coding: utf-8 -*-
"""Презентация на 2–3 минуты, 6 слайдов 16:9: PPTX + PDF.

  python tools/build_presentation.py   -> presentation/presentation.pptx, presentation/presentation.pdf
"""
import os
import re
import sys

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import materials as M  # noqa: E402
from office import to_pdf  # noqa: E402
from pptx_kit import (BAD, GOOD, HEAD_FONT, INK, INK2, NAVY, PH_DARK, TINT, WHITE, arrow, box_text,  # noqa: E402
                      frame, text)
from pptx.dml.color import RGBColor  # noqa: E402

ROOT = M.ROOT
IMG = os.path.join(ROOT, "presentation", "img")
OUT = os.path.join(ROOT, "presentation", "presentation.pptx")
ICE = RGBColor(0xCA, 0xDC, 0xE8)
CODE_BG = RGBColor(0xF4, 0xF6, 0xF8)


def title(s, t, dark=False):
    text(s, Inches(0.6), Inches(0.4), Inches(12.1), Inches(0.9),
         [(t, 36, {"bold": True, "font": HEAD_FONT, "color": WHITE if dark else NAVY})], anchor=MSO_ANCHOR.TOP)


def bg(s, color):
    f = s.background.fill
    f.solid()
    f.fore_color.rgb = color


def stat(s, x, y, w, big, label, color=NAVY):
    card = frame(s, x, y, w, Inches(1.45), fill=TINT, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    card.adjustments[0] = 0.08
    text(s, x + Inches(0.2), y + Inches(0.1), w - Inches(0.4), Inches(0.75),
         [(big, 36, {"bold": True, "color": color, "font": HEAD_FONT})])
    text(s, x + Inches(0.2), y + Inches(0.85), w - Inches(0.4), Inches(0.55), [(label, 14, {"color": INK2})])


def code_lines(path, start_pat, n):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    i = next(k for k, ln in enumerate(lines) if re.search(start_pat, ln))
    block = lines[i:i + n]
    ind = min(len(ln) - len(ln.lstrip()) for ln in block if ln.strip())
    return i + 1, [ln[ind:] for ln in block]


def code_box(s, x, y, w, h, caption, lines, first_no, color):
    text(s, x, y, w, Inches(0.4), [(caption, 16, {"bold": True, "color": color})])
    box = frame(s, x, y + Inches(0.45), w, h, fill=CODE_BG, line=color, width_pt=1.5)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_left = tf.margin_right = Inches(0.15)
    tf.margin_top = Inches(0.1)
    for k, ln in enumerate(lines):
        par = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        par.alignment = PP_ALIGN.LEFT
        r = par.add_run()
        r.text = "%3d  %s" % (first_no + k, ln)
        r.font.name, r.font.size, r.font.color.rgb = "Courier New", Pt(14), INK


def build():
    d = M.load()
    v1, v2 = d["v1"], d["v2"]
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    # 1. тема и команда -------------------------------------------------------
    s = prs.slides.add_slide(blank)
    bg(s, NAVY)
    text(s, Inches(0.8), Inches(0.8), Inches(9.5), Inches(2.0),
         [(M.TITLE, 54, {"bold": True, "color": WHITE, "font": HEAD_FONT})], anchor=MSO_ANCHOR.BOTTOM)
    text(s, Inches(0.8), Inches(3.0), Inches(11.7), Inches(0.6), [(M.SUBTITLE, 24, {"color": ICE})])
    paras = [(n, 22, {"color": WHITE, "space_after": 4, "ph": PH_DARK}) for n, _ in M.members()]
    paras.append(("%s · %s" % (M.group(), M.DISCIPLINE), 18, {"color": ICE, "space_before": 10, "ph": PH_DARK}))
    text(s, Inches(0.8), Inches(4.2), Inches(11.7), Inches(2.4), paras)
    s.notes_slide.notes_text_frame.text = (
        "Участник 1. Здравствуйте. Наша тема — тестирование обработки ошибок. Объект — скрипт arkoffline.py, "
        "который делает офлайн-копию сайта и показывает её через локальный сервер.")

    # 2. проблема и цель -------------------------------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "Сеть подводит — копия не должна портиться")
    text(s, Inches(0.6), Inches(1.5), Inches(5.6), Inches(4.8), [
        ("Проблема", 20, {"bold": True, "color": NAVY, "space_after": 4}),
        ("Скрипт скачивает сотни файлов. Любой сбой сети может оставить битый файл или уронить программу",
         18, {"space_after": 18}),
        ("Цель", 20, {"bold": True, "color": NAVY, "space_after": 4}),
        ("Проверить 15 требований к обработке ошибок, найти дефекты, исправить их и доказать исправление "
         "повторным прогоном", 18, {"space_after": 18}),
        ("Только учебный сайт на 127.0.0.1 — чужой сайт не трогаем", 18, {"italic": True, "color": INK2}),
    ])
    faults = [("404", "файла нет"), ("500", "ошибка сервера"), ("429", "слишком часто"),
              ("обрыв", "файл не докачан"), ("зависание", "нет ответа"), ("нет сети", "порты закрыты")]
    for k, (code, desc) in enumerate(faults):
        cx = Inches(6.8 + (k % 3) * 2.05)
        cy = Inches(1.8 + (k // 3) * 2.6)
        c = frame(s, cx, cy, Inches(1.75), Inches(1.75), fill=BAD if k < 3 else NAVY, line=None,
                  shape=MSO_SHAPE.OVAL)
        box_text(c, [code], 20 if len(code) < 6 else 16, color=WHITE)
        text(s, cx - Inches(0.15), cy + Inches(1.8), Inches(2.05), Inches(0.4),
             [(desc, 14, {"align": PP_ALIGN.CENTER, "color": INK2})])
    s.notes_slide.notes_text_frame.text = (
        "Участник 1. Скрипт качает много файлов, а сеть ненадёжна: сервер отвечает 404, 500, 429, передача "
        "обрывается или зависает. Наша цель — проверить, что такие ошибки не портят копию и не роняют программу. "
        "Тестировали только свой учебный сайт на 127.0.0.1.")

    # 3. архитектура и методы ---------------------------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "Стенд: сбои включаются по команде теста")
    bw, bh = Inches(2.3), Inches(1.0)
    xs = [Inches(0.6), Inches(3.5), Inches(6.4)]
    y0 = Inches(1.8)
    b1 = frame(s, xs[0], y0, bw, bh, fill=NAVY, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b1, ["pytest", "21 тест-кейс"], 16, color=WHITE)
    b2 = frame(s, xs[1], y0, bw, bh, fill=TINT, line=NAVY, width_pt=1.5, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b2, ["arkoffline.py", "v1 и v2"], 16)
    b3 = frame(s, xs[2], y0, bw, bh, fill=TINT, line=NAVY, width_pt=1.5, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b3, ["Учебный сайт", "127.0.0.1:8100/8101"], 16)
    b4 = frame(s, xs[1], y0 + Inches(1.9), bw, Inches(0.85), fill=TINT, line=NAVY, width_pt=1.5,
               shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b4, ["Копия на диске"], 16)
    mid = y0 + bh // 2
    arrow(s, xs[0] + bw, mid, xs[1], mid, width_pt=2)
    arrow(s, xs[1] + bw, mid, xs[2], mid, width_pt=2)
    arrow(s, xs[1] + bw // 2, y0 + bh, xs[1] + bw // 2, y0 + Inches(1.9), width_pt=2)
    arrow(s, xs[0] + bw // 2, y0 + bh, xs[1], y0 + Inches(2.3), width_pt=2, dash=True)
    text(s, xs[2], y0 + Inches(1.2), bw + Inches(0.3), Inches(1.5),
         [("Сбои: 404, 500, 429, 403, обрыв, зависание, отключение", 14, {"color": INK2})])
    text(s, Inches(9.3), Inches(1.6), Inches(3.5), Inches(5), [
        ("Методы", 20, {"bold": True, "color": NAVY, "space_after": 6}),
        ("Позитивные и негативные тест-кейсы", 16, {"bullet": True, "space_after": 6}),
        ("Внедрение сбоев на своём сервере", 16, {"bullet": True, "space_after": 6}),
        ("Виртуальные паузы: тест не ждёт минуту", 16, {"bullet": True, "space_after": 6}),
        ("Регрессия: одни тесты для v1 и v2", 16, {"bullet": True, "space_after": 6}),
        ("pytest-html и coverage для отчётов", 16, {"bullet": True}),
    ])
    text(s, Inches(0.6), Inches(5.2), Inches(8.4), Inches(1.4), [
        ("Тест включает сбой на сайте, запускает скрипт и проверяет файлы на диске побайтно. "
         "Без единого обращения к настоящему сайту.", 16, {"color": INK2})])
    s.notes_slide.notes_text_frame.text = (
        "Участник 2. Мы написали учебный сайт на стандартной библиотеке Python. Тест говорит ему: на этот файл "
        "ответь 500 или оборви передачу. Потом запускает скрипт и сравнивает файлы на диске с оригиналом. "
        "Паузы виртуальные: если программа хочет ждать минуту, тест это фиксирует, но не ждёт.")

    # 4. результаты v1 / v2 ------------------------------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "v1: %d из %d → v2: %d из %d" % (v1["passed"], v1["total"], v2["passed"], v2["total"]))
    s.shapes.add_picture(os.path.join(IMG, "chart_pass.png"), Inches(0.5), Inches(1.4), width=Inches(6.2))
    s.shapes.add_picture(os.path.join(IMG, "chart_d3.png"), Inches(6.8), Inches(1.4), width=Inches(6.2))
    text(s, Inches(0.6), Inches(4.35), Inches(6), Inches(0.4), [("Тест-кейсы", 14, {"color": INK2})])
    text(s, Inches(6.9), Inches(4.35), Inches(6), Inches(0.4),
         [("D3: ответ serve без сети, реальное время", 14, {"color": INK2})])
    sv = d["sev"]
    stat(s, Inches(0.6), Inches(5.3), Inches(3.8), "%d дефектов" % d["n_def"],
         "высокая %d · средняя %d · низкая %d; исправлено %d из %d" % (
             sv.get("высокая", 0), sv.get("средняя", 0), sv.get("низкая", 0), d["fixed"], d["n_def"]), BAD)
    stat(s, Inches(4.75), Inches(5.3), Inches(3.8), "%d / %d" % (d["req"]["covered"], d["req"]["total"]),
         "требований покрыто тестами")
    stat(s, Inches(8.9), Inches(5.3), Inches(3.8), "%s%% · %s%%" % (M.ru(d["cov1"]), M.ru(d["cov2"])),
         "покрытие кода v1 · v2 (coverage)")
    s.notes_slide.notes_text_frame.text = (
        "Участник 2. На исходной версии прошло 15 тестов из 21, упало 6 — это шесть дефектов. После исправлений "
        "проходят все 21. Справа — дефект D3: без сети сервер отвечал 76 секунд, после исправления около 4. "
        "Время реальное, по 3 замера.")

    # 5. пример D1: код до и после ----------------------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "D1: оборванный файл сохранялся как целый")
    n1, before = code_lines(os.path.join(ROOT, "app", "v1", "arkoffline.py"), r"if size is not None and got != size", 3)
    n2, after = code_lines(os.path.join(ROOT, "app", "v2", "arkoffline.py"), r"# D1:", 6)
    text(s, Inches(0.6), Inches(1.3), Inches(12.1), Inches(0.9), [
        ("Сайт оборвал передачу на середине — v1 сохранила 261 байт из 522 и отметила файл скачанным; "
         "следующий запуск его не исправляет. ", 16, {}),
    ])
    text(s, Inches(0.6), Inches(1.95), Inches(12.1), Inches(0.4),
         [("Серьёзность: высокая · тест TC-10 · причина: app/v1/arkoffline.py:258", 16, {"bold": True, "color": BAD})])
    code_box(s, Inches(0.6), Inches(2.45), Inches(12.1), Inches(1.1), "До (v1): размер сверяется, только если известен",
             before, n1, BAD)
    code_box(s, Inches(0.6), Inches(4.1), Inches(12.1), Inches(1.95),
             "После (v2): неизвестный размер берём из заголовка Content-Length", after, n2, GOOD)
    text(s, Inches(0.6), Inches(6.45), Inches(12.1), Inches(0.5),
         [("Остальные исправления: D2 — повтор при обрыве текста; D3 — одна попытка в serve; D4 — удаление "
           "старого errors.txt; D5 — сообщение вместо traceback; D6 — повтор после сбоя сети", 14,
           {"color": INK2})])
    s.notes_slide.notes_text_frame.text = (
        "Участник 3 (или 2). Самый серьёзный дефект — D1. Если размер файла заранее неизвестен, v1 не проверяет, "
        "докачан ли он. Оборванная картинка сохраняется и навсегда отмечается как готовая. Исправление — сверять "
        "число байт с заголовком Content-Length. Это три строки кода.")

    # 6. выводы и вклад -----------------------------------------------------------
    s = prs.slides.add_slide(blank)
    bg(s, NAVY)
    title(s, "Выводы", dark=True)
    text(s, Inches(0.6), Inches(1.5), Inches(7.2), Inches(5), [
        ("Подтверждено и исправлено 6 дефектов: 4 известных заранее и 2 гипотезы", 18,
         {"bullet": True, "color": WHITE, "space_after": 10}),
        ("v2 проходит все 21 тест; D3 быстрее в %s раза" % M.ru(d["d3_ratio"]), 18,
         {"bullet": True, "color": WHITE, "space_after": 10}),
        ("100% — это результат нашего набора тестов, а не гарантия, что ошибок нет", 18,
         {"bullet": True, "color": WHITE, "space_after": 10}),
        ("Ограничения: учебный сайт; «нет сети» = закрытые порты", 18, {"bullet": True, "color": ICE}),
    ])
    paras = [("Вклад участников", 20, {"bold": True, "color": WHITE, "space_after": 8})]
    for n, c in M.members():
        paras.append(("%s — %s" % (n, c), 16, {"color": WHITE, "space_after": 6, "ph": PH_DARK}))
    card = frame(s, Inches(8.2), Inches(1.5), Inches(4.6), Inches(4.6), fill=RGBColor(0x2B, 0x4D, 0x63), line=None,
                 shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    card.adjustments[0] = 0.05
    text(s, Inches(8.5), Inches(1.75), Inches(4.0), Inches(4.2), paras)
    s.notes_slide.notes_text_frame.text = (
        "Участник 3 (или 1). Итог: шесть дефектов подтверждены тестами и исправлены, каждый отдельным коммитом. "
        "Сто процентов на v2 значит, что прошёл наш набор, а не что ошибок нет. Спасибо, готовы ответить на вопросы.")

    cp = prs.core_properties
    cp.author, cp.last_modified_by, cp.title = "Команда проекта", "", M.TITLE
    prs.save(OUT)
    print("PPTX:", os.path.relpath(OUT, ROOT))
    print("PDF:", os.path.relpath(to_pdf(OUT, OUT[:-5] + ".pdf"), ROOT))


if __name__ == "__main__":
    build()
