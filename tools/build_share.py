# -*- coding: utf-8 -*-
"""Папка share\\ для QR-кода: презентация, архив кода, инструкция запуска, место под видео.

  python tools/build_share.py
В архив не попадают: .venv, .git, app/original (адрес настоящего сайта), временные файлы и файлы
с абсолютными путями (HTML/XML-отчёты прогонов). Текстовые файлы архива проверяются на личные пути.
"""
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARE = os.path.join(ROOT, "share")
ZIP = os.path.join(SHARE, "code", "arkoffline-error-testing.zip")

EXCLUDE_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache", "demo_run", "share", "_archive_check"}
EXCLUDE_PATHS = {"app/original"}
# отчёты прогонов с абсолютными путями временных папок — в архив не кладём
EXCLUDE_FILES = re.compile(r"^reports/v[12]/(report\.html|junit\.xml|coverage/.*|\.coverage.*)$")
TEXT_EXT = {".py", ".bat", ".md", ".txt", ".json", ".csv", ".ps1", ".gitignore", ".gitattributes"}
_user = re.escape(os.environ.get("USERNAME", "")) or "(?!)"
# абсолютные пути к профилю, папке AppData и имя текущей учётной записи Windows
PERSONAL = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+|AppData[\\/]|" + _user, re.I)


def files_for_archive():
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = os.path.relpath(dirpath, ROOT).replace("\\", "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS
                       and (rel_dir + "/" + d).lstrip("/") not in EXCLUDE_PATHS]
        for fn in filenames:
            rel = (rel_dir + "/" + fn).lstrip("/")
            if EXCLUDE_FILES.match(rel) or fn.startswith("~$"):
                continue
            out.append(rel)
    return sorted(out)


def check_personal(rel):
    ext = os.path.splitext(rel)[1] or os.path.basename(rel)
    if ext not in TEXT_EXT:
        return None
    with open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f, 1):
            if PERSONAL.search(line):
                return "%s:%d" % (rel, n)
    return None


def main():
    if os.path.exists(SHARE):
        shutil.rmtree(SHARE)
    for d in ("presentation", "code", "video"):
        os.makedirs(os.path.join(SHARE, d))
    files = files_for_archive()
    bad = [hit for hit in (check_personal(r) for r in files) if hit]
    if bad:
        print("Найдены личные пути, архив не собран:\n  " + "\n  ".join(bad))
        return 1
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            z.write(os.path.join(ROOT, rel), "arkoffline-error-testing/" + rel)
    for name in ("presentation.pptx", "presentation.pdf"):
        shutil.copy(os.path.join(ROOT, "presentation", name), os.path.join(SHARE, "presentation", name))
    shutil.copy(os.path.join(ROOT, "poster", "poster_A1.pdf"), os.path.join(SHARE, "presentation", "poster_A1.pdf"))
    shutil.copy(os.path.join(ROOT, "docs", "test_documentation.pdf"),
                os.path.join(SHARE, "presentation", "test_documentation.pdf"))
    shutil.copy(os.path.join(ROOT, "README.md"), os.path.join(SHARE, "ИНСТРУКЦИЯ ЗАПУСКА.md"))
    with open(os.path.join(SHARE, "video", "ПОЛОЖИТЕ СЮДА ВИДЕО.txt"), "w", encoding="utf-8") as f:
        f.write("Сюда положить запись экрана (MP4, 2–3 минуты) по сценарию video/script.md из архива.\n")
    print("Архив: %s, файлов %d, %.0f КБ" % (os.path.relpath(ZIP, ROOT), len(files), os.path.getsize(ZIP) / 1024))
    for dirpath, _, fns in os.walk(SHARE):
        for fn in fns:
            print("  share/" + os.path.relpath(os.path.join(dirpath, fn), SHARE).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
