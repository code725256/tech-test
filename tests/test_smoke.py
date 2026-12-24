# -*- coding: utf-8 -*-
"""Проверка окружения (этап 1): учебный сайт отвечает, скрипт скачивает его целиком."""
import json
from urllib.request import urlopen

import harness


def test_training_site_answers(site):
    with urlopen(site.site_url + "/index.html", timeout=5) as r:
        assert r.status == 200
        assert "Библиотека маяка" in r.read().decode("utf-8")
    with urlopen(site.assets_url + "/covers/ch01.png", timeout=5) as r:
        assert r.read(8) == b"\x89PNG\r\n\x1a\n"


def test_full_update_smoke(app, site, mirror):
    res = harness.update(app, mirror, site)
    assert res.error is None, res
    for p in site.files:
        disk = mirror / app.local_rel(p)
        assert disk.exists(), "не скачан %s" % p
    state = json.loads((mirror / "_state" / "state.json").read_text(encoding="utf-8"))
    assert state["files"]
    assert "Ошибок: 0" in res.output, res.output
