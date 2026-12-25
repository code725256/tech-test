# -*- coding: utf-8 -*-
"""Для показа: таблица тест-кейсов v1/v2 и метрики из reports/summary.json."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = {"passed": "OK  ", "failed": "FAIL", "error": "ERR ", "not run": "--  "}


def main():
    with open(os.path.join(ROOT, "reports", "summary.json"), encoding="utf-8") as f:
        s = json.load(f)
    print("%-6s %-4s %-4s %-6s %s" % ("TC", "v1", "v2", "дефект", "название"))
    for c in s["cases"]:
        print("%-6s %s %s %-6s %s" % (c["id"], MARK[c["v1"]["result"]], MARK[c["v2"]["result"]],
                                      c["defect"] or "", c["title"]))
    for v in ("v1", "v2"):
        t = s["totals"][v]
        print("%s: пройдено %d из %d (%.1f%%), покрытие кода %.1f%%" % (
            v, t["passed"], t["total"], t["pass_rate_percent"], t["code_coverage"]["percent"]))


if __name__ == "__main__":
    main()
