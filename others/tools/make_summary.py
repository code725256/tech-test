# -*- coding: utf-8 -*-
"""Собирает reports/summary.json из junit.xml и coverage.json обеих версий."""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import csv  # noqa: E402

from catalog import CASES, DEFECTS, OBSERVATIONS, REQUIREMENTS  # noqa: E402

REPORTS = os.path.join(ROOT, "reports")


def clean_message(msg):
    """Первая содержательная строка сообщения теста без личных путей.
    Если сообщение — это весь вывод программы, берётся итоговая строка «Готово за … Ошибок: …»."""
    lines = [ln.strip() for ln in msg.splitlines() if ln.strip()]
    if not lines:
        return ""
    first = lines[0].replace("AssertionError: ", "")
    if first.startswith("Папка:"):
        done = [ln[ln.index("Готово за"):] for ln in lines if "Готово за" in ln and "assert" not in ln]
        first = "вывод программы: " + (done[0] if done else "без итоговой строки")
    first = re.sub(r"[A-Za-z]:[\\/][^\s'\"]*", "<путь>", first)
    return first[:300]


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
            f = tc.find("failure")  # в атрибуте message длинный вывод обрезан, полный — в тексте элемента
            res, msg = "failed", f.get("message", "") + "\n" + (f.text or "")
        elif tc.find("error") is not None:
            res, msg = "error", tc.find("error").get("message", "")
        elif tc.find("skipped") is not None:
            res, msg = "skipped", ""
        else:
            res, msg = "passed", ""
        out[tid] = {"result": res, "time_real_s": round(float(tc.get("time", 0)), 3),
                    "message": clean_message(msg) if msg else ""}
    suite = tree.getroot()
    if suite.tag == "testsuites":
        suite = suite[0]
    return out, suite.get("timestamp")


def coverage(version):
    path = os.path.join(REPORTS, version, "coverage.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    t = data["totals"]
    out = {"statements": t["num_statements"], "covered": t["covered_lines"], "missing": t["missing_lines"],
           "percent": round(t["percent_covered"], 1)}
    for name, info in data.get("files", {}).items():
        if name.replace("\\", "/").endswith("/arkoffline.py"):
            ft = info["summary"]
            out["arkoffline_py"] = {"statements": ft["num_statements"], "covered": ft["covered_lines"],
                                    "percent": round(ft["percent_covered"], 1)}
    return out


def d3_timing():
    path = os.path.join(REPORTS, "d3_timing.csv")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for r in rows:
        out.setdefault(r["version"], []).append(float(r["real_seconds"]))
    return {v: {"runs": xs, "mean": round(sum(xs) / len(xs), 2)} for v, xs in out.items()}


OLD_VERSIONS = ("v1", "v2", "current", "current_fixed")
NEW_VERSIONS = ("current", "current_fixed")


def site_results(version):
    """Браузерные тесты: reports/site/<версия>/TC-xx.json."""
    d = os.path.join(REPORTS, "site", version)
    out = {}
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if name.startswith("TC-") and name.endswith(".json"):
            with open(os.path.join(d, name), encoding="utf-8") as f:
                r = json.load(f)
            out[r["tc"]] = r
    return out


def note_number(r, pattern):
    for n in (r or {}).get("notes", []):
        m = re.search(pattern, n)
        if m:
            return m
    return None


def count(results, ids, na=()):
    rs = [results.get(t, {}).get("result", "not run") for t in ids]
    n_na = sum(1 for t in ids if t in na)
    passed = rs.count("passed")
    failed = rs.count("failed") + rs.count("error")
    applicable = len(ids) - n_na
    return {"total": len(ids), "passed": passed, "failed": failed - 0, "not_applicable": n_na,
            "not_run": rs.count("not run"),
            "pass_rate_percent": round(100.0 * passed / applicable, 1) if applicable else 0}


def main():
    sys.path.insert(0, os.path.join(ROOT, "tests_site"))
    import catalog_site as CS
    res = {v: junit_results(v) for v in OLD_VERSIONS}
    na = set(CS.INCOMPATIBLE)
    cases = []
    for tid, (req, kind, title, defect) in CASES.items():
        row = {"id": tid, "title": title, "kind": kind, "requirement": req, "defect": defect}
        for v in OLD_VERSIONS:
            r = res[v][0].get(tid, {"result": "not run"})
            if v in NEW_VERSIONS and tid in na:
                r = dict(r, result="not applicable", reason=CS.INCOMPATIBLE[tid])
            row[v] = r
        cases.append(row)
    totals = {}
    for v in OLD_VERSIONS:
        if not res[v][0]:
            totals[v] = None
            continue
        rr = {c["id"]: c[v] for c in cases}
        t = count(rr, list(CASES), na if v in NEW_VERSIONS else ())
        t.update(run_at=res[v][1], code_coverage=coverage(v))
        totals[v] = t
    site = {v: site_results(v) for v in NEW_VERSIONS}
    site_cases = []
    for tid, (req, kind, title, defect) in CS.CASES.items():
        row = {"id": tid, "title": title, "kind": kind, "requirement": req}
        for v in NEW_VERSIONS:
            r = site[v].get(tid)
            row[v] = {"result": r["outcome"], "seconds": r["seconds"],
                      "failed_checks": [c["name"] for c in r["checks"] if not c["ok"]],
                      "external_requests": len(r["external"])} if r else {"result": "not run"}
        site_cases.append(row)
    site_totals = {}
    for v in NEW_VERSIONS:
        if not site[v]:
            site_totals[v] = None
            continue
        rr = {c["id"]: c[v] for c in site_cases}
        t = count(rr, list(CS.CASES))
        t["external_requests"] = sum(len(r["external"]) for r in site[v].values())
        site_totals[v] = t
    # В архиве reports/site нет (логи содержат тексты игры): браузерные результаты берём из прежней сводки
    site_note = ""
    prev_path = os.path.join(REPORTS, "summary.json")
    if not any(site.values()) and os.path.exists(prev_path):
        with open(prev_path, encoding="utf-8") as f:
            prev = json.load(f)
        if prev.get("site_cases") and any((prev.get("site_totals") or {}).values()):
            site_cases, site_totals = prev["site_cases"], prev["site_totals"]
            site_note = prev.get("site_note") or ("TC-22…TC-37 здесь не запускались (нужна локальная офлайн-копия): "
                                                  "результаты браузерных тестов перенесены из прежней сводки.")
    # дефекты: есть ли в каждой версии (по тестам-свидетельствам)
    old_by = {c["id"]: c for c in cases}
    site_by = {c["id"]: c for c in site_cases}
    defects = {}
    for k, d in DEFECTS.items():
        ev = CS.DEFECT_EVIDENCE.get(k, [d["tc"]])
        row = dict(d, evidence=ev)
        for v in OLD_VERSIONS:
            outs = []
            for t in ev:
                src = site_by.get(t) if t in CS.CASES else old_by.get(t)
                if src is None or v not in src:
                    continue
                outs.append(src[v]["result"])
            outs = [o for o in outs if o in ("passed", "failed", "error")]
            row[v] = ("present" if any(o != "passed" for o in outs) else "absent") if outs else "not run"
        defects[k] = row
    # реальное время D3 и размер файла D1 в браузере (из логов тестов)
    d3_site, d1_site = {}, {}
    for v in NEW_VERSIONS:
        m = note_number(site[v].get("TC-36"), r"404 за ([\d.]+) с")
        if m:
            d3_site[v] = float(m.group(1))
        m = note_number(site[v].get("TC-35"), r"повторный запрос: (\d+), (\d+) из (\d+) байт")
        if m:
            d1_site[v] = {"code": int(m.group(1)), "bytes": int(m.group(2)), "of": int(m.group(3))}
    if site_note:
        d3_site, d1_site = prev.get("d3_site_real_seconds", {}), prev.get("d1_site_refill", {})
    sample = None
    sp = os.path.join(ROOT, "site_sample", "_state", "sample.json")
    if os.path.exists(sp):
        with open(sp, encoding="utf-8") as f:
            sample = json.load(f)
    elif os.path.exists(os.path.join(REPORTS, "summary.json")):
        with open(os.path.join(REPORTS, "summary.json"), encoding="utf-8") as f:
            sample = json.load(f).get("site_sample")  # в архиве выборки нет: берём прежние сведения
    covered_reqs = sorted({c["requirement"] for c in cases}, key=lambda r: int(r[1:]))
    summary = {
        "note": "Результаты из reports/<версия>/junit.xml, coverage.json и reports/site/<версия>/TC-xx.json. "
                "Версии не складываются. time_real_s и seconds — реальное время.",
        "requirements": REQUIREMENTS,
        "requirements_site": CS.REQUIREMENTS,
        "requirements_covered": {"covered": len(covered_reqs), "total": len(REQUIREMENTS),
                                 "percent": round(100.0 * len(covered_reqs) / len(REQUIREMENTS), 1)},
        "totals": totals,
        "cases": cases,
        "site_note": site_note or None,
        "site_totals": site_totals,
        "site_cases": site_cases,
        "defects": defects,
        "findings": [{"kind": k, "id": n, "where": w, "text": t} for k, n, w, t in CS.FINDINGS],
        "observations": OBSERVATIONS,
        "d3_timing_real_seconds": d3_timing(),
        "d3_site_real_seconds": d3_site,
        "d1_site_refill": d1_site,
        "site_sample": sample,
    }
    out = os.path.join(REPORTS, "summary.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    for v in OLD_VERSIONS:
        t = totals[v]
        if t is None:
            print("%s: TC-01…TC-21 не запускались" % v)
            continue
        print("%s: TC-01…TC-21 пройдено %d из %d, упало %d, не применимо %d; покрытие %s" % (
            v, t["passed"], t["total"], t["failed"], t["not_applicable"],
            "%.1f%%" % t["code_coverage"]["percent"] if t["code_coverage"] else "нет данных"))
    for v in NEW_VERSIONS:
        t = site_totals[v]
        if t:
            print("%s: TC-22…TC-37 пройдено %d из %d, упало %d, запросов наружу %d" % (
                v, t["passed"], t["total"], t["failed"], t["external_requests"]))
    if site_note:
        print(site_note)
    print("D3 в браузере (реальное время):", d3_site, "· D1 при докачке:", d1_site)
    print("Записано:", out)


if __name__ == "__main__":
    main()
