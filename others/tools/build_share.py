# -*- coding: utf-8 -*-
"""Папка share\\ для QR-кода: презентация, архив кода, инструкция запуска, место под видео.

  python tools/build_share.py
В архив не попадают: .venv, .git, app/original (адрес настоящего сайта), временные файлы, файлы
с абсолютными путями (HTML/XML-отчёты прогонов) и всё, что относится к чужому сайту и игре:
site_sample (офлайн-копия), reports/site (логи с репликами историй и кадры), кадры читалки в poster/img и
presentation/img, config.json, user_data, переводы и прогресс чтения.
Текстовые файлы архива проверяются на личные пути; короткое имя 8.3 учётной записи в комментарии
arkdata.py заменяется в архиве на нейтральное.
"""
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARE = os.path.join(ROOT, "share")
ZIP = os.path.join(SHARE, "code", "arkoffline-error-testing.zip")

EXCLUDE_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache", "demo_run", "share", "_archive_check",
                "site_sample", "user_data", "site_runs", "translations", "ru"}
EXCLUDE_PATHS = {"app/original", "reports/site"}
# отчёты прогонов с абсолютными путями временных папок; кадры чужого сайта; настройки и данные читателя
EXCLUDE_FILES = re.compile(r"^reports/(v1|v2|current|current_fixed)/(report\.html|junit\.xml|coverage/.*|\.coverage.*)$"
                           r"|^(poster|presentation)/img/(screen_site|d1_before|d1_after|d1_compare)\.png$"
                           r"|(^|/)(config\.json|progress\.json)$|\.(vhdx|txt\.ru|ru\.json)$"
                           r"|^Экзамен .*\.docx$")  # исходное задание экзамена: преподавателю не нужно
TEXT_EXT = {".py", ".bat", ".md", ".txt", ".json", ".csv", ".ps1", ".gitignore", ".gitattributes"}
_name = os.environ.get("USERNAME", "")
_user = re.escape(_name) or "(?!)"
# короткое имя 8.3 профиля (первые 6 знаков без пробелов + ~1), как его показывает Windows
_short = re.sub(r"[^A-Za-z0-9]", "", _name)[:6].upper()
SHORT = (_short + "~1") if _short else None
# абсолютные пути к профилю, папке AppData, имя текущей учётной записи Windows и её короткое имя
PERSONAL = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+|AppData[\\/]|" + _user +
                      ("|" + re.escape(SHORT) if SHORT else ""), re.I)
# в архиве заменяем только известный комментарий-пример в arkdata.py; любое другое совпадение — ошибка
SANITIZE = {"app/current/arkdata.py", "app/current_fixed/arkdata.py"}


def files_for_archive():
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = os.path.relpath(dirpath, ROOT).replace("\\", "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS
                       and (rel_dir + "/" + d).lstrip("/") not in EXCLUDE_PATHS]
        for fn in filenames:
            rel = (rel_dir + "/" + fn).lstrip("/")
            if EXCLUDE_FILES.search(rel) or fn.startswith("~$"):
                continue
            out.append(rel)
    return sorted(out)


def sanitized(rel):
    """Байты файла для архива: в SANITIZE короткое имя 8.3 заменяется на USERNA~1."""
    with open(os.path.join(ROOT, rel), "rb") as f:
        data = f.read()
    if rel in SANITIZE and SHORT:
        data = re.sub(re.escape(SHORT).encode(), b"USERNA~1", data, flags=re.I)
    return data


def check_personal(rel):
    ext = os.path.splitext(rel)[1] or os.path.basename(rel)
    if ext not in TEXT_EXT:
        return None
    text = sanitized(rel).decode("utf-8", errors="replace")
    for n, line in enumerate(text.splitlines(), 1):
        if PERSONAL.search(line):
            return "%s:%d" % (rel, n)
    return None


def main():
    if os.path.exists(SHARE):
        shutil.rmtree(SHARE)
    for d in ("presentation", "code", "video"):
        os.makedirs(os.path.join(SHARE, d))
    files = files_for_archive()
    lf = [r for r in files if r.endswith(".bat") and sanitized(r).replace(b"\r\n", b"").count(b"\n")]
    if lf:
        print("bat-файлы без CRLF (cmd прочитает их неправильно), архив не собран:\n  " + "\n  ".join(lf))
        return 1
    bad = [hit for hit in (check_personal(r) for r in files) if hit]
    if bad:
        print("Найдены личные пути, архив не собран:\n  " + "\n  ".join(bad))
        return 1
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            z.writestr("arkoffline-error-testing/" + rel, sanitized(rel))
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
