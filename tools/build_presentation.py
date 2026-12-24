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


def picture(s, path, x, y, w=None, h=None):
    return s.shapes.add_picture(path, x, y, width=w, height=h)


def build():
    d = M.load()
    cs, fs, co, fo = d["cur_site"], d["fix_site"], d["cur_old"], d["fix_old"]
    ru = M.ru
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    # 1. тема и команда -------------------------------------------------------
    s = prs.slides.add_slide(blank)
    bg(s, NAVY)
    text(s, Inches(0.8), Inches(0.8), Inches(11.5), Inches(2.0),
         [(M.TITLE, 54, {"bold": True, "color": WHITE, "font": HEAD_FONT})], anchor=MSO_ANCHOR.BOTTOM)
    text(s, Inches(0.8), Inches(3.0), Inches(11.7), Inches(0.6), [(M.SUBTITLE, 24, {"color": ICE})])
    paras = [(n, 22, {"color": WHITE, "space_after": 4, "ph": PH_DARK}) for n, _ in M.members()]
    paras.append(("%s · %s" % (M.group(), M.DISCIPLINE), 18, {"color": ICE, "space_before": 10, "ph": PH_DARK}))
    text(s, Inches(0.8), Inches(4.0), Inches(11.7), Inches(2.4), paras)
    text(s, Inches(0.8), Inches(6.75), Inches(11.7), Inches(0.4), [(M.SITE_CREDIT_SHORT, 12, {"color": ICE})])
    s.notes_slide.notes_text_frame.text = (
        "Участник 1. Здравствуйте. Наша тема — тестирование обработки ошибок. Объект — офлайн-копия сайта "
        "Arknights Story Reader и моя программа arkoffline.py, которая отдаёт эту копию в браузер и докачивает "
        "недостающее.")

    # 2. объект ----------------------------------------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "Офлайн-копия читается через мою программу")
    picture(s, os.path.join(IMG, "screen_site.png"), Inches(0.6), Inches(1.45), w=Inches(6.6))
    text(s, Inches(0.6), Inches(5.65), Inches(6.6), Inches(0.7),
         [("Главная копии в Edge, кадр теста TC-22 (current_fixed). " + M.SITE_CREDIT_SHORT, 11, {"color": INK2})])
    text(s, Inches(7.6), Inches(1.45), Inches(5.2), Inches(1.6), [
        ("arkoffline.py serve отдаёт копию на 127.0.0.1 и докачивает недостающие файлы. Сайт чужой (автор "
         "Timo), программа — моя: проверяем её.", 16, {"space_after": 6}),
    ])
    faults = ["Нет картинки или музыки", "Нет файла истории", "Битый JSON каталога", "Неверный адрес",
              "Программа выключена", "Обрыв при докачке", "Нет сети при докачке"]
    for k, f in enumerate(faults):
        cx = Inches(7.6 + (k % 2) * 2.65)
        cy = Inches(3.2 + (k // 2) * 0.82)
        c = frame(s, cx, cy, Inches(2.5), Inches(0.68), fill=BAD if k >= 5 else TINT, line=None,
                  shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        box_text(c, [f], 14, color=WHITE if k >= 5 else INK)
    text(s, Inches(7.6), Inches(6.55), Inches(5.2), Inches(0.5),
         [("Красное — где нашлись дефекты программы", 12, {"color": INK2})])
    s.notes_slide.notes_text_frame.text = (
        "Участник 1. Слева — моя офлайн-копия в браузере: страницы и картинки отдаёт моя программа. Сайт чужой, "
        "его сделал Timo, материалы игры принадлежат правообладателям, копия используется локально. Мы проверяли, "
        "что происходит, когда что-то идёт не так: нет файла, битый JSON, программа выключена, обрыв или нет сети "
        "при докачке.")

    # 3. как тестируем ---------------------------------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "Настоящий браузер, всё только на 127.0.0.1")
    bw, bh = Inches(2.5), Inches(1.05)
    y0 = Inches(1.75)
    xs = [Inches(0.6), Inches(3.75), Inches(6.9)]
    labels = [["pytest + Playwright", "%d тестов в Edge" % cs["total"]], ["Microsoft Edge", "своя user_data"],
              ["arkoffline.py serve", "current / current_fixed"]]
    for k, (x, lab) in enumerate(zip(xs, labels)):
        b = frame(s, x, y0, bw, bh, fill=NAVY if k == 0 else TINT, line=None if k == 0 else NAVY, width_pt=1.5,
                  shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        box_text(b, lab, 16, color=WHITE if k == 0 else INK)
    mid = y0 + bh // 2
    arrow(s, xs[0] + bw, mid, xs[1], mid, width_pt=2)
    arrow(s, xs[1] + bw, mid, xs[2], mid, width_pt=2)
    b4 = frame(s, xs[1] + Inches(0.4), y0 + Inches(1.9), bw, Inches(0.95), fill=TINT, line=NAVY, width_pt=1.5,
               shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b4, ["Временная копия", "файлы удалены / испорчены"], 14)
    b5 = frame(s, xs[2] + Inches(0.2), y0 + Inches(1.9), bw, Inches(0.95), fill=TINT, line=BAD, width_pt=1.5,
               shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    box_text(b5, ["Источник докачки", "обрыв или выключен"], 14)
    arrow(s, xs[2] + bw // 2 - Inches(0.4), y0 + bh, xs[1] + Inches(0.4) + bw // 2, y0 + Inches(1.9), width_pt=2)
    arrow(s, xs[2] + bw // 2 + Inches(0.4), y0 + bh, xs[2] + Inches(0.2) + bw // 2 + Inches(0.4), y0 + Inches(1.9), width_pt=2)
    text(s, Inches(0.6), Inches(4.95), Inches(8.6), Inches(1.9), [
        ("Запросы не на 127.0.0.1 блокируются и считаются: в каждом тесте — 0.", 16, {"space_after": 8}),
        ("Каждое падение разобрано: дефект программы, поведение сайта или ошибка теста.", 16, {"space_after": 8}),
        ("Этап отработки: учебный стенд «Библиотека маяка», v1 и v2 — %d тест; теперь они идут и на current."
         % d["v1"]["total"], 14, {"color": INK2}),
    ])
    text(s, Inches(9.75), Inches(1.6), Inches(3.1), Inches(5), [
        ("Наборы", 20, {"bold": True, "color": NAVY, "space_after": 6}),
        ("TC-22…37: офлайн-копия в Edge — 7 позитивных, 9 негативных", 15, {"bullet": True, "space_after": 6}),
        ("TC-01…21: стенд — 404, 429, 500, обрывы, нет сети", 15, {"bullet": True, "space_after": 6}),
        ("Один набор для current и current_fixed", 15, {"bullet": True}),
    ])
    s.notes_slide.notes_text_frame.text = (
        "Участник 2. Тест через Playwright открывает настоящий Edge, а копию отдаёт моя программа. Для сбоев "
        "портится временная копия, а для докачки есть локальный источник, который обрывает передачу или "
        "выключен. Все запросы наружу блокируются, их ноль. Сначала тесты отрабатывались на учебном стенде с "
        "версиями v1 и v2.")

    # 4. результаты current vs current_fixed -----------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "current против current_fixed")
    picture(s, os.path.join(IMG, "chart_main.png"), Inches(0.4), Inches(1.35), w=Inches(7.3))
    picture(s, os.path.join(IMG, "chart_d3.png"), Inches(7.85), Inches(1.35), w=Inches(5.1))
    text(s, Inches(7.95), Inches(3.35), Inches(5), Inches(0.9),
         [("D3: докачка без сети, ответ на отсутствующую картинку — реальное время в Edge (TC-36)", 13,
           {"color": INK2})])
    text(s, Inches(0.6), Inches(5.0), Inches(7), Inches(0.4),
         [("Каждая полоса — отдельный прогон; «не применимо» — 0 на обеих версиях", 13, {"color": INK2})])
    sv = d["sev"]
    stat(s, Inches(0.6), Inches(5.55), Inches(3.8), "%d дефектов" % d["n_def"],
         "высокая %d · средняя %d · низкая %d; исправлено %d из %d" % (
             sv.get("высокая", 0), sv.get("средняя", 0), sv.get("низкая", 0), d["fixed"], d["n_def"]), BAD)
    stat(s, Inches(4.75), Inches(5.55), Inches(3.8), "%d / %d" % (d["req_all"]["covered"], d["req_all"]["total"]),
         "требований покрыто тестами")
    stat(s, Inches(8.9), Inches(5.55), Inches(3.8), "0", "запросов наружу в TC-22…37")
    s.notes_slide.notes_text_frame.text = (
        "Участник 2. В браузере на current прошло %d из %d, упали три теста — это дефекты D1, D3 и D6. На "
        "старом наборе current проходит %d из %d. После исправлений current_fixed проходит все: %d из %d и %d из "
        "%d. Справа D3: без сети картинка отвечала %s секунды, после исправления %s." % (
            cs["passed"], cs["total"], co["passed"], co["total"], fs["passed"], fs["total"], fo["passed"],
            fo["total"], ru(d["d3"]["current"]), ru(d["d3"]["current_fixed"])))

    # 5. D1 до и после ---------------------------------------------------------
    s = prs.slides.add_slide(blank)
    title(s, "D1: оборванная картинка сохранялась как целая")
    picture(s, os.path.join(IMG, "d1_compare.png"), Inches(0.6), Inches(1.35), w=Inches(12.1))
    b, of = d["d1"]["current"]["bytes"], d["d1"]["current"]["of"]
    text(s, Inches(0.6), Inches(5.65), Inches(12.1), Inches(1.4), [
        ("Источник оборвал передачу на середине — current сохранила %s из %s байт и отдаёт половину картинки при "
         "каждом запросе: фона нет. current_fixed сверяет размер с Content-Length и докачивает файл заново." % (
             "{:,}".format(b).replace(",", " "), "{:,}".format(of).replace(",", " ")), 16, {"space_after": 6}),
        ("Тест TC-35 · серьёзность высокая · причина: app/current/arkoffline.py:448 · кадры — из прогона тестов. "
         + M.SITE_CREDIT_SHORT, 12, {"color": INK2}),
    ])
    s.notes_slide.notes_text_frame.text = (
        "Участник 3 (или 2). Самый серьёзный дефект — D1. Мы обрываем докачку фона на середине. Текущая версия "
        "сохраняет половину файла как целый и потом всегда отдаёт её — слева фона нет. Исправленная сверяет "
        "размер с заголовком Content-Length и не сохраняет оборванный файл — справа фон на месте.")

    # 6. выводы -----------------------------------------------------------------
    s = prs.slides.add_slide(blank)
    bg(s, NAVY)
    title(s, "Выводы", dark=True)
    text(s, Inches(0.6), Inches(1.45), Inches(7.4), Inches(5.6), [
        ("Моя программа: 6 дефектов (D1–D6) подтверждены на current и исправлены в current_fixed, по коммиту на "
         "каждый", 17, {"bullet": True, "color": WHITE, "space_after": 8}),
        ("Чужой сайт: портреты, которых нет в его списках; скрипт Cloudflare; понятные сообщения об ошибках "
         "есть — это не дефекты программы", 17, {"bullet": True, "color": WHITE, "space_after": 8}),
        ("Ошибки тестов: 6 найдено и исправлено, все версии перепрогнаны", 17,
         {"bullet": True, "color": WHITE, "space_after": 8}),
        ("Ограничения: выборка копии; «нет сети» = закрытые порты; только Edge; перевод и синхронизация не "
         "тестировались", 17, {"bullet": True, "color": ICE, "space_after": 8}),
        ("100% на current_fixed — это наш набор тестов, а не гарантия, что ошибок нет", 17,
         {"bullet": True, "color": ICE}),
    ])
    paras = [("Вклад участников", 20, {"bold": True, "color": WHITE, "space_after": 8})]
    for n, c in M.members():
        paras.append(("%s — %s" % (n, c), 16, {"color": WHITE, "space_after": 6, "ph": PH_DARK}))
    card = frame(s, Inches(8.4), Inches(1.45), Inches(4.4), Inches(4.6), fill=RGBColor(0x2B, 0x4D, 0x63), line=None,
                 shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    card.adjustments[0] = 0.05
    text(s, Inches(8.7), Inches(1.7), Inches(3.8), Inches(4.2), paras)
    s.notes_slide.notes_text_frame.text = (
        "Участник 3 (или 1). Итог: шесть дефектов моей программы подтверждены на офлайн-копии и на стенде и "
        "исправлены. Отдельно мы перечислили поведение чужого сайта и свои ошибки в тестах. Сто процентов на "
        "исправленной версии — это наш набор тестов, а не доказательство, что ошибок нет. Спасибо.")

    cp = prs.core_properties
    cp.author, cp.last_modified_by, cp.title = "Команда проекта", "", M.TITLE
    prs.save(OUT)
    print("PPTX:", os.path.relpath(OUT, ROOT))
    print("PDF:", os.path.relpath(to_pdf(OUT, OUT[:-5] + ".pdf"), ROOT))


if __name__ == "__main__":
    build()
