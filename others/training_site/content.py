# -*- coding: utf-8 -*-
"""Контент учебного сайта «Библиотека маяка».

Весь контент придуман для проекта и генерируется кодом (картинки рисуются
стандартной библиотекой). Структура файлов повторяет то, что ожидает
arkoffline.py: страницы-оболочки, js/versions.js, таблицы json, sitecore.json,
offline.<lang>.json со списками пакетов и сами пакеты /offline/<lang>/<страница>.<версия>.json.

build_site(revision) возвращает словарь {путь на сайте: байты}.
Ревизия 2 меняет ровно одну историю и одну обложку: так проверяется
«обновление только изменённого».
"""
import json
import struct
import zlib

# --------------------------------------------------------------- картинки --


def png(width, height, color, stripe=None):
    """Простой PNG: заливка цветом, по желанию горизонтальные полосы."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # фильтр строки: нет
        c = stripe if (stripe and (y // 4) % 2) else color
        raw.extend(bytes(c) * width)

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


# ----------------------------------------------------------------- тексты --

STORIES = {
    "ch01": ("Глава 1. Свет в тумане",
             ["Смотритель Илья зажёг лампу ровно в семь.",
              "Туман над заливом был таким плотным, что луч упирался в него, как в стену.",
              "Где-то внизу скрипнула лодка: кто-то шёл к маяку без огней."]),
    "ch02": ("Глава 2. Гость без фонаря",
             ["Гостья назвалась картографом и попросила переждать шторм.",
              "Её карты были нарисованы на тонкой бумаге и пахли солью.",
              "На одной из них остров был отмечен там, где его никогда не было."]),
    "ch03": ("Глава 3. Остров на карте",
             ["Утром туман ушёл, и на горизонте показалась тёмная полоса берега.",
              "Илья проверил лоцию: этого острова там не было.",
              "Картограф улыбнулась: «Значит, лоцию пора обновить»."]),
}

KEEPER = {"name": "Смотритель Илья", "role": "хранитель маяка",
          "bio": "Двадцать лет следит за огнём и записывает каждое судно в журнал."}

COMIC = {"title": "Комикс «Чайка и ключ»", "pages": 2}
LORE = {"title": "Хроника залива", "text": "Маяк построили после зимы, когда три корабля сели на мель."}


def _j(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")


INDEX_HTML = """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>Библиотека маяка</title>
<link rel="stylesheet" href="/css/site.css?v=3">
<link rel="manifest" href="/manifest.webmanifest">
<script src="/js/versions.js?v={ver}"></script>
<script defer src="/js/app.js?v=2"></script>
</head><body>
<header><img src="/img/logo.png" alt="логотип" width="64" height="64"><h1>Библиотека маяка</h1></header>
<p class="note">Учебный сайт для проекта «Тестирование обработки ошибок».</p>
<main id="list">Загрузка каталога…</main>
</body></html>
"""

STORY_HTML = """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>Чтение — Библиотека маяка</title>
<link rel="stylesheet" href="/css/site.css?v=3">
<script src="/js/versions.js?v={ver}"></script>
<script defer src="/js/reader.js?v=1"></script>
</head><body>
<p><a href="/index.html">← к списку</a></p>
<img id="cover" alt="обложка" width="240" height="120">
<article id="story">Загрузка…</article>
</body></html>
"""

COMIC_HTML = """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>Комикс — Библиотека маяка</title>
<link rel="stylesheet" href="/css/site.css?v=3">
<script src="/js/versions.js?v={ver}"></script>
</head><body>
<h1>Комикс «Чайка и ключ»</h1>
<div id="pages"></div>
<script>[1, 2].forEach(function (n) { var i = new Image(); i.alt = 'страница ' + n;
  i.src = '/comic-pages/gull/p' + n + '.png'; document.getElementById('pages').appendChild(i); });</script>
</body></html>
"""

SITE_CSS = """body{font-family:Georgia,serif;max-width:760px;margin:2em auto;background:#f4efe3 url(../img/paper.png);color:#222}
header{display:flex;gap:16px;align-items:center}
h1{font-size:1.6em}.note{color:#666}
a{color:#0b4f6c}article p{line-height:1.6}
"""

APP_JS = """// список историй
fetch('/json/catalog.en.json?v=' + window.CATALOG_VERSIONS.en).then(function (r) { return r.json(); })
  .then(function (cat) {
    var el = document.getElementById('list'); el.innerHTML = '';
    cat.stories.forEach(function (s) {
      var a = document.createElement('a'); a.href = '/story.html?id=' + s.id; a.textContent = s.title;
      var p = document.createElement('p'); p.appendChild(a); el.appendChild(p);
    });
  }).catch(function () { document.getElementById('list').textContent = 'Каталог недоступен.'; });
"""

READER_JS = """// чтение одной истории
var id = new URLSearchParams(location.search).get('id') || 'ch01';
document.getElementById('cover').src = '/covers/' + id + '.png';
fetch('/stories/en/' + id + '.json').then(function (r) { if (!r.ok) throw r.status; return r.json(); })
  .then(function (s) {
    var el = document.getElementById('story'); el.innerHTML = '<h2></h2>';
    el.firstChild.textContent = s.title;
    s.lines.forEach(function (t) { var p = document.createElement('p'); p.textContent = t; el.appendChild(p); });
  }).catch(function (e) { document.getElementById('story').textContent = 'Файл истории недоступен (' + e + ').'; });
"""


def build_site(revision=1):
    """Все файлы сайта для указанной ревизии."""
    f = {}
    stories = {k: (t, list(lines)) for k, (t, lines) in STORIES.items()}
    cover_colors = {"ch01": (40, 90, 140), "ch02": (140, 60, 40), "ch03": (40, 120, 70)}
    story_fp = {"ch01": "a1", "ch02": "b1", "ch03": "c1"}
    if revision >= 2:  # меняется только глава 2 и её обложка
        stories["ch02"][1].append("Утром на столе осталась записка: «Вернусь, когда маяк погаснет».")
        cover_colors["ch02"] = (170, 40, 90)
        story_fp["ch02"] = "b2"

    data_ver = str(revision)  # метка versions.js?v= меняется с ревизией, как на настоящем сайте
    f["/index.html"] = INDEX_HTML.replace("{ver}", data_ver).encode("utf-8")
    f["/story.html"] = STORY_HTML.replace("{ver}", data_ver).encode("utf-8")
    f["/comic.html"] = COMIC_HTML.replace("{ver}", data_ver).encode("utf-8")
    f["/manifest.webmanifest"] = _j({"name": "Библиотека маяка", "start_url": "/index.html",
                                     "icons": [{"src": "icons/icon-192.png", "sizes": "192x192"}]})
    f["/icons/icon-192.png"] = png(192, 192, (11, 79, 108), (240, 200, 80))
    f["/img/logo.png"] = png(64, 64, (240, 200, 80), (11, 79, 108))
    f["/img/paper.png"] = png(32, 32, (244, 239, 227), (236, 229, 212))
    f["/css/site.css"] = SITE_CSS.encode("utf-8")
    f["/js/app.js"] = APP_JS.encode("utf-8")
    f["/js/reader.js"] = READER_JS.encode("utf-8")
    f["/js/versions.js"] = (
        'window.ASSET_VERSIONS = {"js/reader.js": "1", "ui.en.json": "1", "stories.en.json": "%s", '
        '"sitecore.json": "1", "comics.json": "1", "offline.en.json": "%s", "lines/en": "1"};\n'
        'window.CATALOG_VERSIONS = {"en": "%s"};\n' % (revision, revision, revision)).encode("utf-8")

    # таблицы
    f["/json/ui.en.json"] = _j({"back": "к списку", "loading": "Загрузка…"})
    f["/json/stories.en.json"] = _j({k: v[0] for k, v in stories.items()})
    f["/json/catalog.en.json"] = _j({"stories": [{"id": k, "title": v[0]} for k, v in stories.items()]})
    banner = png(320, 80, (11, 79, 108), (20, 100, 130))
    stamp = png(200, 200, (180, 30, 30), (240, 240, 240))  # размер в sitecore не указан
    f["/img/banner.png"] = banner
    f["/img/stamp.png"] = stamp
    f["/json/sitecore.json"] = _j({"files": {"img/banner.png": [len(banner), "1"], "img/stamp.png": "any"}})
    f["/json/comics.json"] = _j({"series": [{"id": "gull", "cover": "gull/cover.png"}]})
    f["/comic-pages/gull/cover.png"] = png(180, 240, (90, 90, 160), (200, 200, 240))
    f["/lore/lore_trailers.json"] = _j({"trailers": []})
    f["/game/en/gamedata/limbus/cast.json"] = _j({"cast": [KEEPER["name"]]})

    # поиск по текстам
    f["/lines/en/index.1.json"] = _j({"groups": [{"file": "g-stories.1.json", "own": {"file": "g-own.1.json"}}],
                                      "fold": "fold.1.json"})
    f["/lines/en/g-stories.1.json"] = _j({k: v[1] for k, v in stories.items()})
    f["/lines/en/g-own.1.json"] = _j({"keeper": KEEPER["bio"]})
    f["/lines/en/fold.1.json"] = _j({"ё": "е"})

    # пакеты «держать офлайн»: страница -> список файлов
    pages = {}
    for k, (title, lines) in stories.items():
        sj = _j({"title": title, "lines": lines})
        cover = png(240, 120, cover_colors[k], (250, 250, 250))
        f["/stories/en/%s.json" % k] = sj
        f["/covers/%s.png" % k] = cover
        ver = story_fp[k]
        pages["story:" + k] = [title, "story", ver]
        f["/offline/en/story:%s.%s.json" % (k, ver)] = _j({"files": [
            ["/stories/en/%s.json" % k, len(sj), "s-" + ver],
            ["/covers/%s.png" % k, len(cover), "c-" + ver],
        ]})
    kj = _j(KEEPER)
    portrait = png(128, 128, (60, 60, 60), (120, 120, 120))
    f["/operators/keeper.json"] = kj
    f["/skinart/keeper.png"] = portrait
    pages["op:keeper"] = [KEEPER["name"], "op", "k1"]
    f["/offline/en/op:keeper.k1.json"] = _j({"files": [["/operators/keeper.json", len(kj), "k1"],
                                                       ["/skinart/keeper.png", len(portrait), "k1"]]})
    p1 = png(300, 200, (230, 230, 230), (30, 30, 30))
    p2 = png(300, 200, (220, 230, 240), (40, 40, 80))
    f["/comic-pages/gull/p1.png"] = p1
    f["/comic-pages/gull/p2.png"] = p2
    pages["comic:gull"] = [COMIC["title"], "comic", "g1"]
    f["/offline/en/comic:gull.g1.json"] = _j({"files": [["/comic-pages/gull/p1.png", len(p1), "g1"],
                                                       ["/comic-pages/gull/p2.png", len(p2), "g1"]]})
    lj = _j(LORE)
    f["/lore/en/bay.json"] = lj
    pages["lore:bay"] = [LORE["title"], "lore", "l1"]
    f["/offline/en/lore:bay.l1.json"] = _j({"files": [["/lore/en/bay.json", len(lj), "l1"]]})
    f["/json/offline.en.json"] = _j({"pages": pages})
    return f


if __name__ == "__main__":
    site = build_site(1)
    print("файлов: %d, байт: %d" % (len(site), sum(len(v) for v in site.values())))
