# -*- coding: utf-8 -*-
"""Скриншоты для постера и презентации — только кадры, снятые браузерными тестами (reports/site).

  screen_site.png  — главная офлайн-копии в норме (current_fixed, TC-22);
  d1_before.png    — TC-35 на current: после обрыва докачки фон сцены не показан (D1);
  d1_after.png     — TC-35 на current_fixed: тот же шаг, фон на месте;
  d1_compare.png   — оба кадра рядом с подписями.

Кадры не перерисовываются и не правятся: только копирование, уменьшение и подписи сверху.
  python tools/make_screenshots.py
"""
import os
import shutil
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "reports", "site")
OUT = [os.path.join(ROOT, "poster", "img"), os.path.join(ROOT, "presentation", "img")]

SOURCES = {
    "screen_site.png": ("current_fixed", "TC-22"),
    "d1_before.png": ("current", "TC-35"),
    "d1_after.png": ("current_fixed", "TC-35"),
}


def font(size, bold=False):
    for name in (("calibrib.ttf" if bold else "calibri.ttf"), "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def compare(before, after, out):
    a, b = Image.open(before).convert("RGB"), Image.open(after).convert("RGB")
    w, h = a.size
    gap, head = 24, 92
    img = Image.new("RGB", (w * 2 + gap, h + head), "white")
    img.paste(a, (0, head))
    img.paste(b, (w + gap, head))
    d = ImageDraw.Draw(img)
    for x, title, note, color in ((0, "current — до исправления", "картинка отдана обрезанной: фона нет", (200, 40, 40)),
                                  (w + gap, "current_fixed — после", "та же сцена, фон на месте", (10, 130, 35))):
        d.text((x + 8, 6), title, fill=color, font=font(40, True))
        d.text((x + 8, 52), note, fill=(60, 60, 60), font=font(30))
    img.save(out, optimize=True)


def main():
    for d in OUT:
        os.makedirs(d, exist_ok=True)
        for old in ("screen_reader.png", "screen_report.png"):
            if os.path.exists(os.path.join(d, old)):
                os.remove(os.path.join(d, old))
    for name, (ver, tc) in SOURCES.items():
        src = os.path.join(SITE, ver, tc + ".png")
        if not os.path.exists(src):
            sys.exit("нет кадра %s — сначала run_site_tests.bat" % os.path.relpath(src, ROOT))
        for d in OUT:
            shutil.copy(src, os.path.join(d, name))
        print("скриншот:", name, "<-", ver, tc)
    for d in OUT:
        compare(os.path.join(d, "d1_before.png"), os.path.join(d, "d1_after.png"), os.path.join(d, "d1_compare.png"))
    print("скриншот: d1_compare.png")


if __name__ == "__main__":
    main()
