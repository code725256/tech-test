# -*- coding: utf-8 -*-
"""Графики для постера и презентации. Данные — только из reports/summary.json и reports/d3_timing.csv.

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


def chart_pass(s, path, w_cm, h_cm, fs):
    plt.rcParams["font.family"] = "Calibri"
    fig, ax = plt.subplots(figsize=(w_cm / 2.54, h_cm / 2.54), dpi=200)
    vers = ["v2", "v1"]  # сверху вниз: v1, v2
    labels = {"v1": "v1 (исходный)", "v2": "v2 (исправленный)"}
    for i, v in enumerate(vers):
        t = s["totals"][v]
        p, fl = t["passed"], t["failed"]
        ax.barh(i, p, color=GOOD, height=0.55, edgecolor="white", linewidth=2)
        ax.text(p / 2, i, "%d пройдено" % p, ha="center", va="center", color="white", fontsize=fs, fontweight="bold")
        if fl:
            ax.barh(i, fl, left=p, color=CRITICAL, height=0.55, edgecolor="white", linewidth=2)
            ax.text(p + fl / 2, i, "%d упало" % fl, ha="center", va="center", color="white", fontsize=fs, fontweight="bold")
        ax.text(t["total"] + 0.4, i, ru(t["pass_rate_percent"]) + "%", va="center", color=TEXT, fontsize=fs, fontweight="bold")
    ax.set_yticks(range(len(vers)), [labels[v] for v in vers], fontsize=fs, color=TEXT)
    ax.set_xlim(0, s["totals"]["v1"]["total"] + 4.5)
    ax.set_xticks([0, 5, 10, 15, 21])
    ax.tick_params(axis="x", labelsize=fs * 0.8)
    ax.set_xlabel("тест-кейсы, из %d" % s["totals"]["v1"]["total"], fontsize=fs * 0.8, color=TEXT2)
    style(ax)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def chart_d3(runs, path, w_cm, h_cm, fs):
    plt.rcParams["font.family"] = "Calibri"
    fig, ax = plt.subplots(figsize=(w_cm / 2.54, h_cm / 2.54), dpi=200)
    vers = ["v2", "v1"]
    labels = {"v1": "v1 (исходный)", "v2": "v2 (исправленный)"}
    for i, v in enumerate(vers):
        xs = runs[v]
        mean = sum(xs) / len(xs)
        ax.barh(i, mean, color=SERIES, height=0.55)
        ax.scatter(xs, [i] * len(xs), s=60, color="white", edgecolor=TEXT, linewidth=1.5, zorder=3)
        ax.text(mean + max(runs["v1"]) * 0.04, i, ru(mean) + " с", va="center", color=TEXT, fontsize=fs, fontweight="bold")
    ax.set_yticks(range(len(vers)), [labels[v] for v in vers], fontsize=fs, color=TEXT)
    ax.set_xlim(0, max(runs["v1"]) * 1.25)
    ax.tick_params(axis="x", labelsize=fs * 0.8)
    ax.set_xlabel("реальное время, с · полоса — среднее, точки — 3 замера", fontsize=fs * 0.8, color=TEXT2)
    style(ax)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def main():
    s, runs = load()
    for d in ("poster/img", "presentation/img"):
        os.makedirs(os.path.join(ROOT, d), exist_ok=True)
    # постер: размер на листе в см, шрифт 26 пт на печати
    chart_pass(s, os.path.join(ROOT, "poster/img/chart_pass.png"), 26, 11, 26)
    chart_d3(runs, os.path.join(ROOT, "poster/img/chart_d3.png"), 26, 11, 26)
    # слайды 16:9: шрифт 16 пт
    chart_pass(s, os.path.join(ROOT, "presentation/img/chart_pass.png"), 17, 8, 16)
    chart_d3(runs, os.path.join(ROOT, "presentation/img/chart_d3.png"), 17, 8, 16)
    print("графики готовы")


if __name__ == "__main__":
    main()
