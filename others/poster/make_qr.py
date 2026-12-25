# -*- coding: utf-8 -*-
"""QR-код на общую папку: создаёт PNG, вставляет в постер на место «QR_PLACE» и пересобирает PDF.

  .venv\\Scripts\\python poster\\make_qr.py https://ссылка-на-папку
Повторный запуск с другой ссылкой заменяет старый QR. PDF собирается через Microsoft PowerPoint.
"""
import os
import sys

import segno
from pptx import Presentation

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
PPTX = os.path.join(HERE, "poster_A1.pptx")
PNG = os.path.join(HERE, "img", "qr.png")


def main():
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("http://", "https://")):
        print("Использование: python poster\\make_qr.py https://ссылка-на-общую-папку")
        return 2
    url = sys.argv[1]
    os.makedirs(os.path.dirname(PNG), exist_ok=True)
    qr = segno.make(url, error="m")
    qr.save(PNG, scale=20, border=2)
    print("QR: %s (версия-уровень коррекции %s)" % (os.path.relpath(PNG, ROOT), qr.designator))

    prs = Presentation(PPTX)
    slide = prs.slides[0]
    target = None
    for sh in list(slide.shapes):
        if sh.name in ("QR_PLACE", "QR_CODE"):
            target = (sh.left, sh.top, sh.width, sh.height)
            sh._element.getparent().remove(sh._element)
    if target is None:
        print("На постере не найдено место QR_PLACE — пересоберите постер: python tools\\build_poster.py")
        return 1
    left, top, w, h = target
    side = min(w, h)
    pic = slide.shapes.add_picture(PNG, left, top, width=side, height=side)
    pic.name = "QR_CODE"
    prs.save(PPTX)
    print("Вставлено в", os.path.relpath(PPTX, ROOT), "(%.0f×%.0f мм)" % (side / 36000, side / 36000))

    try:
        from office import to_pdf
        pdf = to_pdf(PPTX, PPTX[:-5] + ".pdf")
        print("PDF пересобран:", os.path.relpath(pdf, ROOT))
    except Exception as e:  # noqa: BLE001
        print("PDF не пересобран (%s). Откройте PPTX в PowerPoint и сохраните как PDF." % e)
        return 1
    print("Проверьте QR камерой телефона: он должен открыть", url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
