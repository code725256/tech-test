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
SUBTITLE = "офлайн-копия Arknights Story Reader и моя программа arkoffline.py · тема 26"

# Источник: подпись везде, где показан сайт
SITE_CREDIT = ("Источник: arknights.timo.beer — Arknights Story Reader, автор сайта Timo. Материалы игры принадлежат "
               "правообладателям. Офлайн-копия используется локально, в учебных целях; в материалы проекта и архив "
               "не входит.")
SITE_CREDIT_SHORT = "Сайт: arknights.timo.beer (автор Timo); материалы игры — правообладателей; копия локальная, учебная"

SHORT_DEFECTS = {
    "D1": "Оборванный файл сохраняется как целый",
    "D2": "Нет повтора при обрыве HTML/JS/CSS",
    "D3": "Докачка без сети отвечает больше минуты",
    "D4": "Остаётся старый errors.txt",
    "D5": "Первый запуск без сети: traceback",
    "D6": "После сбоя сети файл не докачивается",
}

SOURCES = [
    "Arknights Story Reader, arknights.timo.beer (автор Timo) — объект офлайн-копии; материалы игры принадлежат правообладателям",
    "Документация Playwright for Python; Microsoft Edge (channel msedge)",
    "Документация Python 3: urllib.request, http.client, http.server",
    "RFC 9110 HTTP Semantics: коды 404, 429, 500, Content-Length, Range",
    "Документация pytest, pytest-html, coverage.py",
    "ISTQB Foundation Level Syllabus v4.0",
]


def ru(x, nd=1):
    return ("%.*f" % (nd, x)).replace(".", ",")


def load():
    """Всё для материалов из reports/summary.json (и d3_timing.csv стенда). Версии не складываются."""
    with open(os.path.join(ROOT, "reports", "summary.json"), encoding="utf-8") as f:
        s = json.load(f)
    runs = {}
    p = os.path.join(ROOT, "reports", "d3_timing.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                runs.setdefault(r["version"], []).append(float(r["real_seconds"]))
    stand_mean = {v: sum(x) / len(x) for v, x in runs.items()}
    sev = {}
    for d in s["defects"].values():
        sev[d["severity"]] = sev.get(d["severity"], 0) + 1
    present = {v: sum(1 for d in s["defects"].values() if d[v] == "present") for v in ("v1", "v2", "current", "current_fixed")}
    fixed = sum(1 for d in s["defects"].values() if d["current"] == "present" and d["current_fixed"] == "absent")
    with open(os.path.join(ROOT, "app", "current", "arkoffline.py"), encoding="utf-8") as f:
        loc = sum(1 for _ in f)
    t = s["totals"]
    st = s["site_totals"]
    all_req = list(REQUIREMENTS) + [r for r in s["requirements_site"] if r not in REQUIREMENTS]
    used = {c["requirement"] for c in s["cases"] + s["site_cases"]}
    return {
        "s": s, "runs": runs, "stand_mean": stand_mean,
        "old": t, "site": st,                       # old: TC-01…21 по версиям; site: TC-22…37
        "cur_old": t["current"], "fix_old": t["current_fixed"], "cur_site": st["current"], "fix_site": st["current_fixed"],
        "v1": t["v1"], "v2": t["v2"],
        "d3": s["d3_site_real_seconds"], "d1": s["d1_site_refill"],
        "n_def": len(s["defects"]), "sev": sev, "present": present, "fixed": fixed, "loc": loc,
        "density": len(s["defects"]) / loc * 1000, "req": s["requirements_covered"],
        "n_req_site": len(s["requirements_site"]), "sample": s.get("site_sample"),
        "findings": s.get("findings", []),
        "req_all": {"covered": sum(1 for r in all_req if r in used), "total": len(all_req)},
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
