# -*- coding: utf-8 -*-
"""Общие помощники: экспорт в PDF через Microsoft Office и рендер PDF в картинки для проверки."""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def to_pdf(src, pdf):
    """PPTX/DOCX -> PDF. Нужен установленный Microsoft Office (PowerPoint / Word)."""
    script = os.path.join(ROOT, "tools", "office_pdf.ps1")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, src, pdf],
                       capture_output=True, text=True, encoding="cp866", errors="replace")
    if r.returncode != 0 or not os.path.exists(pdf):
        raise RuntimeError("не удалось сделать PDF (нужен Microsoft Office): %s" % (r.stderr or r.stdout).strip()[-500:])
    return pdf


def pdf_info(pdf):
    """Размер страниц в мм и их количество."""
    import fitz
    with fitz.open(pdf) as d:
        return [(round(p.rect.width / 72 * 25.4, 1), round(p.rect.height / 72 * 25.4, 1)) for p in d]


def render(pdf, out_prefix, dpi=60):
    """Каждая страница PDF -> PNG (для визуальной проверки)."""
    import fitz
    paths = []
    with fitz.open(pdf) as d:
        for i, p in enumerate(d, 1):
            path = "%s-%d.png" % (out_prefix, i)
            p.get_pixmap(dpi=dpi).save(path)
            paths.append(path)
    return paths
