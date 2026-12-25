# -*- coding: utf-8 -*-
"""Тесты обработки ошибок arkoffline.py. Номера TC и требования R — в tests/catalog.py.

Каждый тест описывает ПРАВИЛЬНОЕ поведение. Одни и те же тесты запускаются
для v1 (исходный код) и v2 (исправленный): pytest --app v1 / --app v2.

Время: «виртуальное» — сколько программа собиралась ждать (time.sleep подменён,
см. harness.py); «реальное» — сколько прошло по часам. В проверках это указано явно.
"""
import json
import re
import time

import harness

# содержимое (не оболочки): то, что повторно скачиваться не должно
SHELLS = {"/index.html", "/story.html", "/comic.html", "/manifest.webmanifest"}
# Наблюдение O1: у этих двух файлов нет версии (Job без tag), скрипт качает их при каждом запуске.
TAGLESS = {"/lore/lore_trailers.json", "/game/en/gamedata/limbus/cast.json"}
NETWORK_MSG = re.compile(r"нет (связи|сети|интернета|доступа)|недоступ|не удалось (подключиться|связаться)", re.I)


def disk(app, mirror, path):
    return mirror / app.local_rel(path)


def errors_txt(mirror):
    return mirror / "_state" / "errors.txt"


def full_download(app, site, mirror):
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    return res


def assert_all_files_intact(app, site, mirror, skip=()):
    for p, body in site.files.items():
        if p in skip:
            continue
        f = disk(app, mirror, p)
        assert f.exists(), "не скачан %s" % p
        if not app.needs_patch(p):
            assert f.read_bytes() == body, "файл %s отличается от оригинала" % p


def content_requests(site):
    return {path for _, path, _ in site.log if path not in SHELLS and path not in TAGLESS}


# ------------------------------------------------------------ позитивные --

def test_TC01_full_download(app, site, mirror):
    """R1: первый запуск скачивает весь сайт, ошибок нет."""
    res = full_download(app, site, mirror)
    assert_all_files_intact(app, site, mirror)
    assert "Ошибок: 0, отсутствует на сайте: 0" in res.output, res.output
    assert not errors_txt(mirror).exists()


def test_TC02_repeat_run_no_extra_downloads(app, site, mirror):
    """R2: повторный запуск не трогает неизменённое содержимое."""
    full_download(app, site, mirror)
    site.clear_log()
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    assert content_requests(site) == set(), "лишние загрузки: %s" % sorted(content_requests(site))


def test_TC03_update_only_changed(app, site, mirror):
    """R3: на сайте изменилась глава 2 — из содержимого качаются только её файлы."""
    full_download(app, site, mirror)
    site.set_revision(2)
    site.clear_log()
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    media = {p for p in content_requests(site) if p.startswith(("/stories/", "/covers/", "/skinart/",
                                                                  "/operators/", "/comic-pages/", "/lore/en/"))}
    assert media == {"/stories/en/ch02.json", "/covers/ch02.png"}, sorted(media)
    assert disk(app, mirror, "/covers/ch02.png").read_bytes() == site.files["/covers/ch02.png"]
    story = json.loads(disk(app, mirror, "/stories/en/ch02.json").read_text(encoding="utf-8"))
    assert len(story["lines"]) == 4


def test_TC04_serve_reads_copy(app, site, mirror):
    """R4: локальный сервер отдаёт страницы, файлы и части файлов."""
    full_download(app, site, mirror)
    with harness.serving(app, mirror, site, fill=False) as base:
        code, _, body = harness.raw_get(base, "/")
        assert code == 200 and "Библиотека маяка" in body.decode("utf-8")
        code, _, body = harness.raw_get(base, "/story.html?id=ch02")
        assert code == 200 and b"reader.js" in body
        code, _, body = harness.raw_get(base, "/covers/ch01.png")
        assert code == 200 and body == site.files["/covers/ch01.png"]
        code, hdr, body = harness.raw_get(base, "/covers/ch01.png", {"Range": "bytes=0-7"})
        assert code == 206 and body == b"\x89PNG\r\n\x1a\n"
        assert hdr["Content-Range"] == "bytes 0-7/%d" % len(site.files["/covers/ch01.png"])


# ------------------------------------------------------------ негативные --

def test_TC05_missing_file_404(app, site, mirror):
    """R5: файла нет на сайте — он в списке отсутствующих, остальное скачано."""
    site.add_fault("/covers/ch03.png", "404")
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    assert "отсутствует на сайте: 1" in res.output, res.output
    assert "/covers/ch03.png" in errors_txt(mirror).read_text(encoding="utf-8")
    assert not disk(app, mirror, "/covers/ch03.png").exists()
    assert_all_files_intact(app, site, mirror, skip={"/covers/ch03.png"})


def test_TC06_temporary_500(app, site, mirror):
    """R6: два ответа 500 подряд, затем успех — файл скачан, ошибок нет."""
    site.add_fault("/covers/ch01.png", "500", count=2)
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    assert "Ошибок: 0" in res.output, res.output
    assert_all_files_intact(app, site, mirror)


def test_TC07_permanent_500(app, site, mirror):
    """R7: постоянная 500 — файл в errors.txt, остальное скачано, программа не упала."""
    site.add_fault("/covers/ch01.png", "500")
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    assert "Ошибок: 1" in res.output, res.output
    assert "/covers/ch01.png" in errors_txt(mirror).read_text(encoding="utf-8")
    assert not disk(app, mirror, "/covers/ch01.png").exists()
    assert_all_files_intact(app, site, mirror, skip={"/covers/ch01.png"})


def test_TC08_rate_limit_429(app, site, mirror):
    """R8: ответ 429 — пауза не меньше 60 с (по коду Fetcher.BACKOFF), затем успех.
    Часы программы = реальное время + виртуальное, поэтому пауза = виртуальная часть + реальное время запуска."""
    site.add_fault("/stories/en/ch01.json", "429", count=1)
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    waited = app.clock.slept + res.elapsed
    assert waited >= 60, "пауза %.2f с (виртуальная %.2f + реальная %.2f)" % (waited, app.clock.slept, res.elapsed)
    assert "Ошибок: 0" in res.output, res.output
    assert_all_files_intact(app, site, mirror)


def test_TC09_timeout_hang(app, site, mirror):
    """R6: сервер завис на одном файле — таймаут (реальный, 1 с в тестах) и повтор."""
    site.add_fault("/covers/ch02.png", "hang", count=1)
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    assert "Ошибок: 0" in res.output, res.output
    assert_all_files_intact(app, site, mirror)


def test_TC10_D1_cut_unknown_size(app, site, mirror):
    """R9: обрыв файла, размер которого заранее неизвестен (sitecore без размера).
    Правильно: повторить и сохранить целый файл, либо не сохранять и записать ошибку."""
    site.add_fault("/img/stamp.png", "cut", count=1)
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    f = disk(app, mirror, "/img/stamp.png")
    full = site.files["/img/stamp.png"]
    if f.exists():
        assert f.read_bytes() == full, "сохранён оборванный файл: %d байт из %d" % (f.stat().st_size, len(full))
    else:
        assert "/img/stamp.png" in errors_txt(mirror).read_text(encoding="utf-8")


def test_TC11_D2_cut_text_file(app, site, mirror):
    """R6: обрыв при передаче CSS — повтор, файл цел, ошибок нет."""
    site.add_fault("/css/site.css", "cut", count=1)
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    assert "Ошибок: 0" in res.output, res.output
    assert disk(app, mirror, "/css/site.css").read_bytes() == site.files["/css/site.css"]
    assert len(site.requests_for("/css/site.css")) >= 2, "повторной попытки не было"


def test_TC12_cut_known_size(app, site, mirror):
    """R9: обрыв файла с известным размером — повтор, файл цел."""
    site.add_fault("/covers/ch03.png", "cut", count=1)
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    assert "Ошибок: 0" in res.output, res.output
    assert disk(app, mirror, "/covers/ch03.png").read_bytes() == site.files["/covers/ch03.png"]


def test_TC13_H1_no_network_first_run(app, site, mirror):
    """R10: первый запуск без сети — понятное сообщение о сети, без исключения (traceback)."""
    site.stop()
    res = harness.update(app, mirror, site)
    ok_exit = res.error is None or (isinstance(res.error, SystemExit) and res.error.code not in (0, None))
    assert ok_exit, "программа завершилась исключением %r — в консоли был бы traceback" % (res.error,)
    assert NETWORK_MSG.search(res.output), "нет понятного сообщения о сети:\n" + res.output


def test_TC14_no_network_during_update(app, site, mirror):
    """R10: обновление без сети — без исключения, скачанное не испорчено, state.json сохранён."""
    full_download(app, site, mirror)
    before = {p: disk(app, mirror, p).read_bytes() for p in site.files}
    state_before = json.loads((mirror / "_state" / "state.json").read_text(encoding="utf-8"))["files"]
    site.stop()
    res = harness.update(app, mirror, site)
    assert res.error is None or (isinstance(res.error, SystemExit) and res.error.code not in (0, None)), res
    for p, b in before.items():
        assert disk(app, mirror, p).read_bytes() == b, "испорчен %s" % p
    state_after = json.loads((mirror / "_state" / "state.json").read_text(encoding="utf-8"))["files"]
    assert set(state_before) <= set(state_after)


def test_TC15_corrupted_state_json(app, site, mirror):
    """R11: state.json обрезан (сбой питания) или пуст — запуск проходит, копия восстановлена."""
    full_download(app, site, mirror)
    st = mirror / "_state" / "state.json"
    for broken in (st.read_bytes()[: st.stat().st_size // 2], b""):
        st.write_bytes(broken)
        res = harness.update(app, mirror, site)
        assert res.error is None, res
        assert "Ошибок: 0" in res.output, res.output
        assert json.loads(st.read_text(encoding="utf-8"))["files"]
        assert_all_files_intact(app, site, mirror)


def test_TC16_serve_path_traversal(app, site, mirror):
    """R12: запросы с ../ и %2e%2e не отдают файлы вне папки копии."""
    full_download(app, site, mirror)
    secret = mirror.parent / "secret.txt"
    secret.write_text("SECRET-DATA", encoding="utf-8")
    with harness.serving(app, mirror, site, fill=False) as base:
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt", "/%2e%2e%5csecret.txt",
                     "/....//secret.txt", "/%2e%2e%2fsecret.txt", "/..%2f..%2f..%2fsecret.txt"):
            code, _, body = harness.raw_get(base, path)
            assert b"SECRET-DATA" not in body, "файл вне копии отдан по %s" % path
            assert code == 404, "%s: код %d" % (path, code)
        code, _, _ = harness.raw_get(base, "/index.html")
        assert code == 200


def test_TC17_download_path_traversal(app, site, mirror):
    """R12: список файлов с сайта содержит ../ — файл не пишется за пределы папки копии."""
    evil = b"EVIL"
    man = "/offline/en/lore:bay.l1.json"
    data = json.loads(site.files[man])
    data["files"] += [["/../../escape.txt", len(evil), "x"], ["/..\\..\\escape2.txt", len(evil), "x"]]
    with site.lock:
        site.files[man] = json.dumps(data).encode("utf-8")
        site.files["/../../escape.txt"] = evil
        site.files["/..\\..\\escape2.txt"] = evil
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    root = mirror.parent.parent
    outside = [p for p in root.rglob("escape*") if mirror not in p.parents]
    assert outside == [], "файл записан вне копии: %s" % outside


def test_TC18_invalid_range(app, site, mirror):
    """R13: неверные Range — 416 или полный ответ, сервер продолжает работать."""
    full_download(app, site, mirror)
    size = len(site.files["/covers/ch01.png"])
    with harness.serving(app, mirror, site, fill=False) as base:
        for rng, expect in (("bytes=999999-", 416), ("bytes=10-5", 416), ("bytes=-0", 416),
                            ("bytes=abc", 200), ("items=0-5", 200), ("bytes=0-1,3-4", 200)):
            code, hdr, body = harness.raw_get(base, "/covers/ch01.png", {"Range": rng})
            assert code == expect, "%s: код %d, ожидали %d" % (rng, code, expect)
            if code == 200:
                assert len(body) == size
            else:
                assert hdr.get("Content-Range") == "bytes */%d" % size
        code, _, body = harness.raw_get(base, "/covers/ch01.png", {"Range": "bytes=%d-" % (size - 4)})
        assert code == 206 and len(body) == 4


def test_TC19_D3_serve_offline_fast_404(app, site, mirror):
    """R14: serve без сети отвечает на отсутствующий файл быстро.
    Порог 5 с = реальное время ответа + виртуальные паузы программы."""
    full_download(app, site, mirror)
    site.stop()
    with harness.serving(app, mirror, site, fill=True) as base:
        app.clock.reset()
        t0 = time.monotonic()
        code, _, _ = harness.raw_get(base, "/covers/ch09.png", timeout=30)
        real = time.monotonic() - t0
    total = real + app.clock.slept
    assert code == 404
    assert total <= 5, "ответ занял бы %.1f с (реально %.2f с + виртуальные паузы %.1f с)" % (
        total, real, app.clock.slept)


def test_TC20_H2_serve_refetch_after_network_back(app, site, mirror):
    """R14: после сбоя сети и её восстановления serve снова пробует докачать файл."""
    full_download(app, site, mirror)
    cover = disk(app, mirror, "/covers/ch02.png")
    cover.unlink()
    site.stop()
    with harness.serving(app, mirror, site, fill=True) as base:
        code, _, _ = harness.raw_get(base, "/covers/ch02.png", timeout=30)
        assert code == 404  # сети нет
        site.start()        # сеть вернулась
        code, _, body = harness.raw_get(base, "/covers/ch02.png", timeout=30)
    assert code == 200, "после восстановления сети файл всё ещё считается отсутствующим (код %d)" % code
    assert body == site.files["/covers/ch02.png"]


def test_TC21_D4_stale_errors_txt(app, site, mirror):
    """R15: после успешного запуска в errors.txt нет ошибок прошлого запуска."""
    site.add_fault("/covers/ch01.png", "500")
    harness.update(app, mirror, site)
    assert "/covers/ch01.png" in errors_txt(mirror).read_text(encoding="utf-8")
    site.clear_faults()
    res = harness.update(app, mirror, site)
    assert res.error is None and "Ошибок: 0" in res.output, res
    f = errors_txt(mirror)
    assert not f.exists() or "/covers/ch01.png" not in f.read_text(encoding="utf-8"), \
        "errors.txt остался от прошлого запуска"
