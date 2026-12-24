# -*- coding: utf-8 -*-
"""Для показа: живой замер D3 на v2 (реальное время) и сохранённые замеры v1/v2 из reports/d3_timing.csv.
v1 живьём не запускается: один её ответ идёт около 76 секунд."""
import csv
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure_d3 import ROOT, measure  # noqa: E402


def main():
    with tempfile.TemporaryDirectory(prefix="d3 demo ", ignore_cleanup_errors=True) as work:
        real, code = measure("v2", 1, work)
    print("Живой замер v2: ответ %d через %.2f с (реальное время)" % (code, real))
    path = os.path.join(ROOT, "reports", "d3_timing.csv")
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    print("Сохранённые замеры (reports\\d3_timing.csv, реальное время):")
    for v in ("v1", "v2"):
        xs = [float(r["real_seconds"]) for r in rows if r["version"] == v]
        print("  %s: %s  -> среднее %.1f с" % (v, ", ".join("%.2f" % x for x in xs), sum(xs) / len(xs)))


if __name__ == "__main__":
    main()
