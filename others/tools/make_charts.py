# -*- coding: utf-8 -*-
"""Графики для постера и презентации. Данные — только из reports/summary.json.

  python tools/make_charts.py      -> poster/img/*.png и presentation/img/*.png
"""
import csv
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOOD, CRITICAL, SERIES = "#0aac23", "#dc3c3d", "#257de0"
TEXT, TEXT2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def load():
    with open(os.path.join(ROOT, "reports", "summary.json"), encoding="utf-8") as f:
        s = json.load(f)
    with open(os.path.join(ROOT, "reports", "d3_timing.csv"), encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    runs = {}
    for r in rows:
        runs.setdefault(r["version"], []).append(float(r["real_seconds"]))
    return s, runs


def ru(x, nd=1):
    return ("%.*f" % (nd, x)).replace(".", ",")


def style(ax):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.tick_params(colors=TEXT2, length=0)
    ax.xaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)


NA = "#9aa3ad"


def chart_main(s, path, w_cm, h_cm, fs):
    """Главный график: current против current_fixed, каждый набор тестов отдельно (версии не складываются)."""
    plt.rcParams["font.family"] = "Calibri"
    fig, ax = plt.subplots(figsize=(w_cm / 2.54, h_cm / 2.54), dpi=200)
    rows = [  # сверху вниз
        ("current · TC-01…21", s["totals"]["current"]),
        ("current_fixed · TC-01…21", s["totals"]["current_fixed"]),
        ("current · TC-22…37 (Edge)", s["site_totals"]["current"]),
        ("current_fixed · TC-22…37 (Edge)", s["site_totals"]["current_fixed"]),
    ]
    ys = [3.3, 2.3, 1.0, 0.0]
    for (label, t), y in zip(rows, ys):
        left = 0
        for n, color, word in ((t["passed"], GOOD, "пройдено"), (t["failed"], CRITICAL, "упало"),
                               (t.get("not_applicable", 0), NA, "не прим.")):
            if not n:
                continue
            ax.barh(y, n, left=left, color=color, height=0.62, edgecolor="white", linewidth=2)
            ax.text(left + n / 2, y, str(n) if n < 4 else "%d %s" % (n, word), ha="center", va="center",
                    color="white", fontsize=fs, fontweight="bold")
            left += n
        ax.text(t["total"] + 0.4, y, "из %d" % t["total"], va="center", color=TEXT, fontsize=fs * 0.9)
    ax.set_yticks(ys, [r[0] for r in rows], fontsize=fs * 0.9, color=TEXT)
    ax.set_xlim(0, 25.5)
    ax.set_xticks([0, 5, 10, 16, 21])
    ax.tick_params(axis="x", labelsize=fs * 0.75)
    ax.set_xlabel("тест-кейсы; зелёный — пройдено, красный — упало", fontsize=fs * 0.75, color=TEXT2)
    style(ax)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def chart_d3(s, path, w_cm, h_cm, fs):
    """D3 в браузере: ответ на отсутствующую картинку при докачке без сети, реальное время (TC-36)."""
    plt.rcParams["font.family"] = "Calibri"
    fig, ax = plt.subplots(figsize=(w_cm / 2.54, h_cm / 2.54), dpi=200)
    d3 = s["d3_site_real_seconds"]
    vers = [("current_fixed", "current_fixed"), ("current", "current")]
    for i, (v, label) in enumerate(vers):
        x = d3[v]
        ax.barh(i, x, color=CRITICAL if x > 5 else GOOD, height=0.55)
        ax.text(x + 1.5, i, ru(x) + " с", va="center", color=TEXT, fontsize=fs, fontweight="bold")
    ax.axvline(5, color=TEXT2, linestyle="--", linewidth=1.2)
    ax.text(5.8, 1.45, "порог 5 с (R14)", color=TEXT2, fontsize=fs * 0.75, va="center")
    ax.set_yticks(range(len(vers)), [l for _, l in vers], fontsize=fs, color=TEXT)
    ax.set_ylim(-0.6, 1.75)
    ax.set_xlim(0, max(d3.values()) * 1.25)
    ax.tick_params(axis="x", labelsize=fs * 0.8)
    ax.set_xlabel("реальное время ответа, с (TC-36, Edge)", fontsize=fs * 0.8, color=TEXT2)
    style(ax)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def main():
    s, runs = load()
    for d in ("poster/img", "presentation/img"):
        os.makedirs(os.path.join(ROOT, d), exist_ok=True)
    chart_main(s, os.path.join(ROOT, "poster/img/chart_main.png"), 26, 12, 24)
    chart_d3(s, os.path.join(ROOT, "poster/img/chart_d3.png"), 26, 9, 24)
    chart_main(s, os.path.join(ROOT, "presentation/img/chart_main.png"), 17, 8.5, 14)
    chart_d3(s, os.path.join(ROOT, "presentation/img/chart_d3.png"), 17, 6.5, 14)
    print("графики готовы")


if __name__ == "__main__":
    main()
