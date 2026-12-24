# -*- coding: utf-8 -*-
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "training_site"))

import harness  # noqa: E402
from server import TrainingSite  # noqa: E402

_loaded = {}


def pytest_addoption(parser):
    parser.addoption("--app", default="v1", choices=["v1", "v2"], help="какую версию скрипта тестировать")


def pytest_configure(config):
    config.stash_app = config.getoption("--app")
    if hasattr(config, "_metadata"):
        config._metadata["Версия скрипта"] = config.stash_app


def pytest_html_report_title(report):
    report.title = "Тестирование обработки ошибок — arkoffline.py"


@pytest.fixture
def app_version(request):
    return request.config.getoption("--app")


@pytest.fixture
def app(app_version, monkeypatch):
    """Модуль приложения с виртуальными паузами. Атрибут .clock — часы."""
    if app_version not in _loaded:
        _loaded[app_version] = harness.load_app(app_version)
    mod = _loaded[app_version]
    mod.clock = harness.install(mod, monkeypatch)
    return mod


@pytest.fixture
def site():
    p1 = harness.free_port(8100)
    p2 = harness.free_port(p1 + 1)
    s = TrainingSite(p1, p2, revision=1, hang_seconds=5.0).start()
    yield s
    s.stop()


@pytest.fixture
def mirror(tmp_path):
    """Папка копии; в имени есть пробелы и кириллица, как у реального пользователя."""
    d = tmp_path / "копия сайта"
    return d
