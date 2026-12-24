# -*- coding: utf-8 -*-
"""Собирает reports/summary.json из junit.xml и coverage.json обеих версий."""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from catalog import CASES, REQUIREMENTS  # noqa: E402

REPORTS = os.path.join(ROOT, "reports")


def junit_results(version):
    path = os.path.join(REPORTS, version, "junit.xml")
    if not os.path.exists(path):
        return {}, None
    tree = ET.parse(path)
    out = {}
    for tc in tree.iter("testcase"):
        m = re.match(r"test_TC(\d+)_", tc.get("name", ""))
        if not m:
            continue
        tid = "TC-%s" % m.group(1)
        if tc.find("failure") is not None:
            res, msg = "failed", tc.find("failure").get("message", "")
        elif tc.find("error") is not None:
            res, msg = "error", tc.find("error").get("message", "")
        elif tc.find("skipped") is not None:
            res, msg = "skipped", ""
        else:
            res, msg = "passed", ""
        out[tid] = {"result": res, "time_real_s": round(float(tc.get("time", 0)), 3),
                    "message": msg.splitlines()[0][:300] if msg else ""}
    suite = tree.getroot()
    if suite.tag == "testsuites":
        suite = suite[0]
    return out, suite.get("timestamp")


def coverage(version):
    path = os.path.join(REPORTS, version, "coverage.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        t = json.load(f)["totals"]
    return {"statements": t["num_statements"], "covered": t["covered_lines"], "missing": t["missing_lines"],
            "percent": round(t["percent_covered"], 1)}


def main():
    res = {v: junit_results(v) for v in ("v1", "v2")}
    cases = []
    for tid, (req, kind, title, defect) in CASES.items():
        cases.append({"id": tid, "title": title, "kind": kind, "requirement": req, "defect": defect,
                      "v1": res["v1"][0].get(tid, {"result": "not run"}),
                      "v2": res["v2"][0].get(tid, {"result": "not run"})})
    totals = {}
    for v in ("v1", "v2"):
        if not res[v][0]:
            totals[v] = None  # версия не запускалась
            continue
        rs = [c[v]["result"] for c in cases]
        totals[v] = {"run_at": res[v][1], "total": len(rs), "passed": rs.count("passed"),
                     "failed": rs.count("failed") + rs.count("error"),
                     "pass_rate_percent": round(100.0 * rs.count("passed") / len(rs), 1) if rs else 0,
                     "code_coverage": coverage(v)}
    covered_reqs = sorted({c["requirement"] for c in cases}, key=lambda r: int(r[1:]))
    summary = {
        "note": "Результаты из reports/<версия>/junit.xml и coverage.json. time_real_s — реальное время теста.",
        "requirements": REQUIREMENTS,
        "requirements_covered": {"covered": len(covered_reqs), "total": len(REQUIREMENTS),
                                 "percent": round(100.0 * len(covered_reqs) / len(REQUIREMENTS), 1)},
        "totals": totals,
        "cases": cases,
    }
    out = os.path.join(REPORTS, "summary.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    for v in ("v1", "v2"):
        t = totals[v]
        if t is None:
            print("%s: не запускалась" % v)
            continue
        print("%s: пройдено %d из %d (%.1f%%), покрытие кода %s" % (
            v, t["passed"], t["total"], t["pass_rate_percent"],
            "%.1f%%" % t["code_coverage"]["percent"] if t["code_coverage"] else "нет данных"))
    print("Записано:", out)


if __name__ == "__main__":
    main()
