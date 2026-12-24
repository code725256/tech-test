# -*- coding: utf-8 -*-
"""Мелкие помощники python-pptx: текст с заглушками, рамки, таблицы."""
import re

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Pt

INK = RGBColor(0x19, 0x19, 0x19)
INK2 = RGBColor(0x55, 0x55, 0x55)
NAVY = RGBColor(0x1F, 0x3A, 0x4D)
GOOD = RGBColor(0x0A, 0xAC, 0x23)
BAD = RGBColor(0xDC, 0x3C, 0x3D)
PH = RGBColor(0xC0, 0x00, 0x00)        # цвет заглушек [ФИО] и т.п.
PH_DARK = RGBColor(0xFF, 0xD5, 0x4F)   # заглушки на тёмном фоне
TINT = RGBColor(0xEE, 0xF3, 0xF6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
HEAD_FONT, BODY_FONT = "Cambria", "Calibri"
_PH_RE = re.compile(r"(\[[^\]]+\])")


def add_runs(par, text, size, bold=False, color=INK, font=BODY_FONT, italic=False, ph=PH):
    """Текст абзаца; фрагменты в [квадратных скобках] — красные жирные заглушки."""
    for part in _PH_RE.split(text):
        if not part:
            continue
        r = par.add_run()
        r.text = part
        f = r.font
        f.size, f.name, f.italic = Pt(size), font, italic
        is_ph = bool(_PH_RE.fullmatch(part))
        f.bold = bold or is_ph
        f.color.rgb = ph if is_ph else color


def text(slide, x, y, w, h, paras, anchor=MSO_ANCHOR.TOP, margin=0, name=None):
    """paras: список (текст, размер, {опции: bold, color, font, align, bullet, space_after})."""
    tb = slide.shapes.add_textbox(x, y, w, h)
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = margin
    for i, p in enumerate(paras):
        t, size = p[0], p[1]
        o = p[2] if len(p) > 2 else {}
        par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        par.alignment = o.get("align", PP_ALIGN.LEFT)
        if o.get("space_after") is not None:
            par.space_after = Pt(o["space_after"])
        if o.get("space_before") is not None:
            par.space_before = Pt(o["space_before"])
        if o.get("bullet"):
            _bullet(par, size)
        add_runs(par, t, size, o.get("bold", False), o.get("color", INK), o.get("font", BODY_FONT),
                 o.get("italic", False), o.get("ph", PH))
    return tb


def _bullet(par, size):
    pPr = par._p.get_or_add_pPr()
    indent = int(Pt(size) * 0.9)
    pPr.set("marL", str(indent))
    pPr.set("indent", str(-indent))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    bu = pPr.makeelement(qn("a:buChar"), {"char": "•"})
    pPr.append(bu)


def frame(slide, x, y, w, h, line=NAVY, width_pt=3, fill=None, shape=MSO_SHAPE.RECTANGLE, name=None, dash=False):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    if name:
        s.name = name
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(width_pt)
        if dash:
            from pptx.enum.dml import MSO_LINE
            s.line.dash_style = MSO_LINE.DASH
    s.shadow.inherit = False
    s.text_frame.text = ""
    return s


def box_text(shape, lines, size, color=INK, bold_first=True, align=PP_ALIGN.CENTER):
    tf = shape.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Pt(4)
    tf.margin_top = tf.margin_bottom = Pt(2)
    for i, t in enumerate(lines):
        par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        par.alignment = align
        add_runs(par, t, size, bold=(bold_first and i == 0), color=color)


def arrow(slide, x1, y1, x2, y2, color=NAVY, width_pt=3, dash=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2)
    c.line.color.rgb = color
    c.line.width = Pt(width_pt)
    if dash:
        from pptx.enum.dml import MSO_LINE
        c.line.dash_style = MSO_LINE.DASH
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


def table(slide, x, y, col_w, row_h, rows, size, header_fill=NAVY, bold_last=False, align=None, colors=None):
    """rows[0] — заголовок. align: список PP_ALIGN по колонкам. colors: {(r, c): RGBColor} для текста."""
    nr, nc = len(rows), len(rows[0])
    gt = slide.shapes.add_table(nr, nc, x, y, sum(col_w), row_h * nr)
    tbl = gt.table
    tbl.first_row = True
    for j, w in enumerate(col_w):
        tbl.columns[j].width = w
    for i in range(nr):
        tbl.rows[i].height = row_h
        for j in range(nc):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = Pt(6)
            cell.margin_top = cell.margin_bottom = Pt(1)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_fill if i == 0 else (TINT if i % 2 == 0 else WHITE)
            tf = cell.text_frame
            tf.word_wrap = True
            par = tf.paragraphs[0]
            par.alignment = align[j] if align else PP_ALIGN.LEFT
            color = WHITE if i == 0 else (colors or {}).get((i, j), INK)
            add_runs(par, str(rows[i][j]), size, bold=(i == 0 or (bold_last and i == nr - 1)), color=color)
    return gt
