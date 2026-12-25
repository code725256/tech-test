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
    parser.addoption("--app", default="v1", choices=["v1", "v2", "current", "current_fixed"], help="какую версию скрипта тестировать")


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
def app(app_version, monkeypatch, tmp_path_factory):
    """Модуль приложения с виртуальными паузами. Атрибут .clock — часы."""
    if app_version not in _loaded:
        _loaded[app_version] = harness.load_app(app_version)
    mod = _loaded[app_version]
    if hasattr(mod, "arkdata"):
        _isolate_data(mod, tmp_path_factory.mktemp("ark_data"), monkeypatch)
    mod.clock = harness.install(mod, monkeypatch)
    return mod


def _isolate_data(mod, base, monkeypatch):
    """Только для новой версии (с arkdata.py): своя user_data и своя папка данных.

    Новая версия берёт папку данных из user_data\\config.json; без неё она ищет
    папку по всем дискам и может выбрать настоящую. Здесь задаётся временная
    папка с маркером, а поиск по дискам запрещён: если программа к нему
    обратится, тест упадёт с понятной причиной. Тексты тестов не меняются."""
    import json
    user = base / "user_data"
    data = base / "data"
    user.mkdir()
    data.mkdir()
    (data / mod.MARKER).write_text("test data folder\n", encoding="utf-8")
    (user / "config.json").write_text(json.dumps(
        {"data_dir": str(data), "fill": False, "quick_check": False}), encoding="utf-8")
    monkeypatch.setenv("ARK_USER_DATA", str(user))

    def forbidden(*a, **kw):
        raise AssertionError("программа начала искать папку данных по дискам")

    monkeypatch.setattr(mod, "find_data_dirs", forbidden)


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
