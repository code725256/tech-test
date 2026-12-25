"""Копирует часть офлайн-копии сайта в site_sample (только чтение источника).

    python tools\\make_site_sample.py <папка arknights_offline>

Берётся: оболочка (html, manifest, favicon), js, css, json, шрифты, картинки сайта,
обложки, миниатюры, карта историй, поиск (lines), списки файлов страниц (offline/en)
и все файлы выбранных страниц по их спискам: 3 истории, 1 комикс, 1 оператор.
Источник не меняется: файлы только читаются и копируются.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEST = os.path.join(ROOT, "site_sample")
LIMIT = 500 * 1000 * 1000

TOP_FILES = ["index.html", "story.html", "comic.html", "manifest.webmanifest", "favicon.ico"]
DIRS = ["js", "css", "json", "fonts", "webfonts", "img", "covers", "thumbs", "storymap", "videoposters",
        "lines", "offline",
        # картинки разделов главной и вводная история (их показывает главная страница)
        "game/en/arts/ui/mainmission", "game/en/arts/ui/storyreview",
        "game/en/gamedata/story/obt/guide", "game/cn/gamedata/story/obt/guide"]
EXTRA_FILES = ["lore/lore_trailers.json", "game/en/gamedata/limbus/cast.json"]
PAGES = ["act5fun", "act17d7", "act3fun", "comic:wandering-records-gold-of-crowns", "op:char_148_nearl"]

sys.path.insert(0, os.path.join(ROOT, "app", "current"))
from arkoffline import local_rel  # noqa: E402  (то же кодирование имён, что у программы)


def main():
    src = os.path.abspath(sys.argv[1])
    if os.path.normcase(os.path.abspath(DEST)).startswith(os.path.normcase(src)):
        sys.exit("site_sample не может лежать внутри источника")
    if not os.path.exists(os.path.join(src, "index.html")):
        sys.exit("в источнике нет index.html")
    plan = {}  # rel -> abs source
    for f in TOP_FILES:
        plan[f] = os.path.join(src, f)
    for f in EXTRA_FILES:
        plan[os.path.normpath(f)] = os.path.join(src, os.path.normpath(f))
    for d in DIRS:
        for r, _, fs in os.walk(os.path.join(src, os.path.normpath(d))):
            for f in fs:
                a = os.path.join(r, f)
                plan[os.path.relpath(a, src)] = a
    plan[os.path.join("_state", "options.json")] = os.path.join(src, "_state", "options.json")
    index = json.load(open(os.path.join(src, "json", "offline.en.json"), encoding="utf-8"))["pages"]
    pages = {}
    for k in PAGES:
        v = index[k]
        man_rel = local_rel("/offline/en/%s.%s.json" % (k, v[2]))
        man = json.load(open(os.path.join(src, man_rel), encoding="utf-8"))
        miss = 0
        for path, size, _fp in man["files"]:
            rel = local_rel(path)
            a = os.path.join(src, rel)
            if os.path.exists(a):
                plan[rel] = a
            else:
                miss += 1
        pages[k] = {"files": len(man["files"]), "missing_in_source": miss, "bytes": sum(x[1] for x in man["files"])}
    total = sum(os.path.getsize(a) for a in plan.values() if os.path.exists(a))
    print("файлов %d, %.1f МБ" % (len(plan), total / 1e6))
    if total > LIMIT:
        sys.exit("больше 500 МБ, не копирую")
    copied = 0
    for rel, a in sorted(plan.items()):
        if not os.path.exists(a):
            continue
        d = os.path.join(DEST, rel)
        if os.path.exists(d) and os.path.getsize(d) == os.path.getsize(a):
            continue
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copy2(a, d)
        copied += 1
    # список путей полной копии (без содержимого): тесты по нему отличают «нет в выборке»
    # от «нет и в полной копии». Берётся из manifest.sha256 папки данных, если он есть.
    man_path = os.path.join(os.path.dirname(src), "manifest.sha256")
    prefix = os.path.basename(src) + "/"
    full = []
    if os.path.exists(man_path):
        with open(man_path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                parts = line.rstrip("\n").split("  ", 2)
                if len(parts) == 3 and parts[2].startswith(prefix):
                    full.append(parts[2][len(prefix):])
    else:
        for r, _, fs in os.walk(src):
            for f in fs:
                full.append(os.path.relpath(os.path.join(r, f), src).replace(os.sep, "/"))
    with open(os.path.join(DEST, "_state", "full_index.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(full)) + "\n")
    print("в полной копии файлов: %d" % len(full))
    info = {"pages": pages, "files": len(plan), "bytes": total,
            "note": "выборка из офлайн-копии сайта; чужие материалы, не публиковать"}
    with open(os.path.join(DEST, "_state", "sample.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print("скопировано %d, страницы:" % copied)
    for k, v in pages.items():
        print("  %-45s файлов %3d, нет в источнике %d, %.1f МБ" % (k, v["files"], v["missing_in_source"], v["bytes"] / 1e6))


if __name__ == "__main__":
    main()
