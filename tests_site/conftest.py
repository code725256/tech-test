# -*- coding: utf-8 -*-
"""Браузерные тесты офлайн-читалки: настоящий Edge (Playwright, channel=msedge)."""
import json
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import site_harness as H  # noqa: E402
from sample_source import SampleSource  # noqa: E402

REPORTS = os.path.join(H.ROOT, "reports", "site")


def pytest_addoption(parser):
    parser.addoption("--app", default="current", choices=["current", "current_fixed"],
                     help="какую версию программы тестировать")


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    setattr(item, "rep_" + rep.when, rep)


@pytest.fixture(scope="session")
def app_version(request):
    return request.config.getoption("--app")


@pytest.fixture(scope="session")
def out_dir(app_version):
    d = os.path.join(REPORTS, app_version)
    os.makedirs(d, exist_ok=True)
    return d


@pytest.fixture(scope="session")
def sample_sums():
    """Контрольные суммы site_sample до прогона; в конце сверяются для всех тронутых путей."""
    sums = {}
    yield sums
    bad = []
    for rel in sorted(H.SiteCopy.touched):
        p = os.path.join(H.SAMPLE, rel.replace("/", os.sep))
        if rel in sums and (not os.path.exists(p) or H.sha256(p) != sums[rel]):
            bad.append(rel)
    with open(os.path.join(REPORTS, "sample_check.json"), "w", encoding="utf-8") as f:
        json.dump({"checked": sorted(H.SiteCopy.touched), "changed": bad}, f, ensure_ascii=False, indent=1)
    assert not bad, "site_sample изменился: %s" % bad


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True,
                              args=["--autoplay-policy=no-user-gesture-required"])
        yield b
        b.close()


class Case:
    """Один тест: программа, вкладка, наблюдение и записи для отчёта."""

    def __init__(self, request, browser, app_version, out_dir, tmp_path, sample_sums):
        self.request = request
        self.browser = browser
        self.app_version = app_version
        self.out_dir = out_dir
        self.tmp = tmp_path
        self.sums = sample_sums
        self.tc = request.node.name.split("_")[1].replace("TC", "TC-")
        self.reader = None
        self.source = None
        self.copy = None
        self.context = None
        self.page = None
        self.watch = None
        self.notes = []
        self.checks = []
        self.injected = set()
        self.t0 = time.monotonic()

    # --- окружение ---
    def site_copy(self):
        self.copy = H.SiteCopy(self.tmp)
        return self.copy

    def remove(self, rel):
        self.sums.setdefault(rel, H.sha256(os.path.join(H.SAMPLE, rel.replace("/", os.sep))))
        self.copy.remove(rel)
        self.injected.add(rel)
        self.note("сбой: удалён %s" % rel)

    def replace(self, rel, data, what):
        self.sums.setdefault(rel, H.sha256(os.path.join(H.SAMPLE, rel.replace("/", os.sep))))
        self.copy.replace(rel, data, what)
        self.injected.add(rel)
        self.note("сбой: %s — %s" % (rel, what))

    def start_source(self, root=None):
        p1 = H.free_port(8140)
        p2 = H.free_port(p1 + 1)
        self.source = SampleSource(root or H.SAMPLE, p1, p2, hang_seconds=3.0).start()
        return self.source

    def start_reader(self, fill=False, site_dir=None):
        site_dir = site_dir or (self.copy.root if self.copy else H.SAMPLE)
        self.reader = H.Reader(self.app_version, site_dir, self.tmp / "reader", fill=fill, source=self.source)
        self.reader.start()
        self.note("программа: serve %s, порт %d%s" % (
            "с докачкой из локального источника" if fill else "--no-fill", self.reader.port,
            " (источник %s)" % self.source.site_url if self.source else ""))
        return self.reader

    def open(self, path, wait=2500):
        if self.context is None:
            self.context = self.browser.new_context(viewport={"width": 1280, "height": 800}, locale="ru-RU")
            self.context.add_init_script(H.READER_PREFS)
            self.watch = H.Watch(self.context, self.reader.base)
            self.page = self.watch.attach(self.context.new_page())
        self.page.goto(self.reader.base + path, wait_until="load", timeout=30000)
        if wait:
            self.page.wait_for_timeout(wait)
        return self.page

    # --- записи ---
    def note(self, text):
        self.notes.append(text)

    def check(self, name, ok, detail=""):
        self.checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
        return ok

    def common(self, expect_message=False, min_text=40):
        """Общие проверки этапа: не зависла, не пустая, сообщение, консоль, запросы наружу."""
        ok_resp, t = H.responsive(self.page)
        self.check("страница отвечает (не зависла)", ok_resp, "%.2f с" % t)
        text = H.visible_text(self.page)
        words = H.find_message(text)
        # не пустая: есть содержимое или хотя бы понятное сообщение
        self.check("страница не пустая", len(text.strip()) >= min_text or (expect_message and words),
                   "%d символов текста" % len(text.strip()))
        if expect_message:
            self.check("есть понятное сообщение", bool(words), ", ".join(words) or "слов об ошибке на экране нет")
        self.check("нет запросов наружу", not self.watch.external, self.watch.external[:5])
        return text

    def failures(self):
        return self.watch.classify(self.injected) if self.watch else []

    def finish(self):
        rep = getattr(self.request.node, "rep_call", None)
        shot = os.path.join(self.out_dir, self.tc + ".png")
        if self.page:
            try:
                self.page.screenshot(path=shot)
            except Exception as e:  # noqa: BLE001
                self.note("скриншот не снят: %s" % e)
                shot = None
        else:
            shot = None
        fails = self.failures()
        counts = {}
        for f in fails:
            counts[f["kind"]] = counts.get(f["kind"], 0) + 1
        result = {
            "tc": self.tc,
            "test": self.request.node.name,
            "doc": (self.request.node.function.__doc__ or "").strip(),
            "app": self.app_version,
            "outcome": rep.outcome if rep else "error",
            "error": (rep.longreprtext.splitlines()[-1] if rep and rep.failed and rep.longreprtext else ""),
            "seconds": round(time.monotonic() - self.t0, 2),
            "checks": self.checks,
            "notes": self.notes,
            "failed_requests": counts,
            "js_errors": self.watch.js_errors() if self.watch else [],
            "page_errors": self.watch.page_errors if self.watch else [],
            "external": self.watch.external if self.watch else [],
            "requests": self.watch.requests if self.watch else 0,
            "screenshot": os.path.basename(shot) if shot else None,
        }
        with open(os.path.join(self.out_dir, self.tc + ".json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        lines = ["%s  %s  [%s]  %s" % (self.tc, self.request.node.name, self.app_version, result["outcome"]),
                 result["doc"], ""]
        lines += ["Ход теста:"] + ["  " + n for n in self.notes] + [""]
        lines += ["Проверки:"] + ["  [%s] %s — %s" % ("OK" if c["ok"] else "НЕТ", c["name"], c["detail"])
                                for c in self.checks] + [""]
        lines += ["Неудачные запросы (%d):" % len(fails)]
        lines += ["  %s %s  (%s)" % (f["code"], f["path"], f["kind"]) for f in fails[:200]]
        lines += ["", "Ошибки JS в консоли:"] + ["  " + t for t in result["js_errors"]]
        lines += ["", "Необработанные исключения страницы:"] + ["  " + t for t in result["page_errors"]]
        lines += ["", "Запросы наружу (заблокированы):"] + ["  " + u for u in result["external"]]
        if result["error"]:
            lines += ["", "Причина падения: " + result["error"]]
        if self.reader:
            lines += ["", "Вывод программы:"] + ["  " + x for x in self.reader.lines]
        if self.source:
            lines += ["", "Запросы к локальному источнику:"] + ["  %s %s %s" % r for r in self.source.log]
        text = "\n".join(lines)
        # личные пути в отчёт не попадают
        for p in (str(self.tmp), H.ROOT, os.path.expanduser("~")):
            text = text.replace(p, "<tmp>" if p == str(self.tmp) else "<...>")
        with open(os.path.join(self.out_dir, self.tc + ".log"), "w", encoding="utf-8") as f:
            f.write(text + "\n")

    def close(self):
        try:
            self.finish()
        finally:
            if self.context:
                self.context.close()
            if self.reader:
                self.reader.stop()
            if self.source:
                self.source.stop()


@pytest.fixture
def case(request, browser, app_version, out_dir, tmp_path, sample_sums):
    c = Case(request, browser, app_version, out_dir, tmp_path, sample_sums)
    yield c
    c.close()
