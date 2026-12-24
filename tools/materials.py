# -*- coding: utf-8 -*-
"""Данные для материалов (постер, презентация, документы). Числа — только из файлов отчётов."""
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from catalog import CASES, DEFECTS, OBSERVATIONS, REQUIREMENTS  # noqa: E402,F401

# Данные команды: пустое поле -> заметная заглушка
TEAM = {
    "group": "",
    "members": [("", ""), ("", ""), ("", "")],  # (ФИО, вклад); третий — если есть
}
PH_NAME, PH_GROUP, PH_CONTRIB = "[ФИО]", "[Группа]", "[Вклад]"

UNIVERSITY = "ASTANA INTERNATIONAL UNIVERSITY"  # как в макете из задания; проверить перед печатью
DISCIPLINE = "Технология тестирования программного обеспечения"
TITLE = "Тестирование обработки ошибок"
SUBTITLE = "загрузчик офлайн-копии сайта arkoffline.py · тема 26"

SHORT_DEFECTS = {
    "D1": "Оборванный файл сохраняется как целый",
    "D2": "Нет повтора при обрыве HTML/JS/CSS",
    "D3": "serve без сети отвечает больше минуты",
    "D4": "Остаётся старый errors.txt",
    "D5": "Первый запуск без сети: traceback",
    "D6": "serve не докачивает после сбоя сети",
}

SOURCES = [
    "Документация Python 3: urllib.request, http.client, http.server",
    "RFC 9110 HTTP Semantics: коды 404, 429, 500, Content-Length, Range",
    "Документация pytest, pytest-html, coverage.py",
    "ISTQB Foundation Level Syllabus v4.0",
]


def ru(x, nd=1):
    return ("%.*f" % (nd, x)).replace(".", ",")


def load():
    with open(os.path.join(ROOT, "reports", "summary.json"), encoding="utf-8") as f:
        s = json.load(f)
    with open(os.path.join(ROOT, "reports", "d3_timing.csv"), encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    runs = {}
    for r in rows:
        runs.setdefault(r["version"], []).append(float(r["real_seconds"]))
    m = {v: sum(x) / len(x) for v, x in runs.items()}
    sev = {}
    for d in s["defects"].values():
        sev[d["severity"]] = sev.get(d["severity"], 0) + 1
    fixed = sum(1 for d in s["defects"].values() if d["v1"] != "passed" and d["v2"] == "passed")
    with open(os.path.join(ROOT, "app", "v1", "arkoffline.py"), encoding="utf-8") as f:
        loc = sum(1 for _ in f)
    t1, t2 = s["totals"]["v1"], s["totals"]["v2"]
    return {
        "s": s, "runs": runs, "d3_mean": m, "d3_ratio": m["v1"] / m["v2"],
        "v1": t1, "v2": t2, "n_def": len(s["defects"]), "sev": sev, "fixed": fixed, "loc": loc,
        "density": len(s["defects"]) / loc * 1000, "req": s["requirements_covered"],
        "cov1": t1["code_coverage"]["percent"], "cov2": t2["code_coverage"]["percent"],
    }


def members():
    """[(ФИО или заглушка, вклад или заглушка)], третий участник только если указан."""
    out = []
    for i, (name, contrib) in enumerate(TEAM["members"]):
        if i == 2 and not name:
            out.append(("%s (участник 3, если есть)" % PH_NAME, PH_CONTRIB))
            continue
        out.append((name or PH_NAME, contrib or PH_CONTRIB))
    return out


def group():
    return TEAM["group"] or PH_GROUP
