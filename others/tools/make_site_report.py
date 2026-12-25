# -*- coding: utf-8 -*-
"""Отчёт этапа 4: reports/site/index.html — тесты офлайн-читалки в Edge, скриншоты и логи.

Берёт только результаты реальных прогонов:
  reports/site/<версия>/TC-xx.json, .png, .log   (tests_site, Playwright + Edge)
  reports/<версия>/junit.xml                      (старые TC-01…TC-21 на новой версии)
  reports/site/sample_check.json                  (сверка site_sample после прогона)
"""
import datetime
import html
import json
import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "reports", "site")
sys.path.insert(0, os.path.join(ROOT, "tests_site"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import catalog_site as CS  # noqa: E402
import catalog as C  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "tools"))
from make_summary import clean_message  # noqa: E402  (без личных путей)

VERSIONS = ["current", "current_fixed"]
NAMES = {"current": "текущая (app\\current)", "current_fixed": "исправленная (app\\current_fixed)"}
KIND = {"program": "дефект программы", "site": "поведение сайта", "test": "ошибка теста", "note": "наблюдение"}


def esc(s):
    return html.escape(str(s))


def load_site(v):
    out = {}
    d = os.path.join(SITE, v)
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if name.endswith(".json"):
            with open(os.path.join(d, name), encoding="utf-8") as f:
                r = json.load(f)
            out[r["tc"]] = r
    return out


def load_junit(v):
    p = os.path.join(ROOT, "reports", v, "junit.xml")
    out = {}
    if not os.path.exists(p):
        return out
    for tc in ET.parse(p).getroot().iter("testcase"):
        name = tc.get("name")
        key = "TC-" + name.split("_")[1][2:]
        fail = tc.find("failure")
        err = tc.find("error")
        msg = ""
        if fail is not None or err is not None:
            node = fail if fail is not None else err
            msg = clean_message(node.get("message") or "")
            if "без итоговой строки" in msg:   # итог программы есть только в полном тексте
                done = [ln for ln in (node.text or "").splitlines() if "Готово за" in ln and "assert" not in ln]
                msg = "вывод программы: " + (done[0][done[0].index("Готово за"):] if done else "без итоговой строки")
            msg = msg[:200]
        out[key] = ("passed" if fail is None and err is None else "failed", msg)
    return out


def badge(outcome):
    cls = {"passed": "ok", "failed": "bad"}.get(outcome, "warn")
    text = {"passed": "пройден", "failed": "не пройден"}.get(outcome, outcome or "нет данных")
    return '<span class="b %s">%s</span>' % (cls, text)


def main():
    site = {v: load_site(v) for v in VERSIONS}
    junit = {v: load_junit(v) for v in VERSIONS}
    check = {}
    p = os.path.join(SITE, "sample_check.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            check = json.load(f)
    stamp = max((os.path.getmtime(os.path.join(SITE, v, n)) for v in VERSIONS if os.path.isdir(os.path.join(SITE, v))
                 for n in os.listdir(os.path.join(SITE, v))), default=None)
    when = datetime.datetime.fromtimestamp(stamp).strftime("%d.%m.%Y %H:%M") if stamp else "—"

    h = []
    h.append("""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>Этап 4 — офлайн-читалка: тестирование обработки ошибок</title>
<style>
body{font:15px/1.45 Segoe UI,Arial,sans-serif;margin:0;color:#1d232b;background:#f6f7f9}
main{max-width:1180px;margin:0 auto;padding:24px 28px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:34px 0 10px;border-bottom:1px solid #d5d9df;padding-bottom:4px}
h3{font-size:16px;margin:0 0 6px}.muted{color:#5b6573}
table{border-collapse:collapse;width:100%;background:#fff;margin:8px 0}
th,td{border:1px solid #d5d9df;padding:6px 8px;text-align:left;vertical-align:top}th{background:#eef1f4}
.b{display:inline-block;padding:1px 7px;border-radius:9px;font-size:13px;white-space:nowrap}
.ok{background:#dcf2e1;color:#145c2b}.bad{background:#f8dcdc;color:#8a1c1c}.warn{background:#fbefd0;color:#6b4d00}
.k-program{background:#f8dcdc}.k-site{background:#e3ebf8}.k-test{background:#fbefd0}.k-note{background:#eceff2}
.card{background:#fff;border:1px solid #d5d9df;border-radius:6px;padding:14px 16px;margin:14px 0}
.shots{display:flex;gap:12px;flex-wrap:wrap}.shots figure{margin:0;flex:1 1 440px}
.shots img{width:100%;border:1px solid #c9ced6}figcaption{font-size:13px;color:#5b6573}
ul.checks{margin:6px 0;padding-left:18px}ul.checks li{margin:1px 0}
.small{font-size:13px}code{background:#eef1f4;padding:0 3px;border-radius:3px}
</style></head><body><main>""")
    h.append("<h1>Этап 4. Офлайн-читалка Arknights Story Reader: тестирование обработки ошибок</h1>")
    h.append('<p class="muted">Тема 26 «Тестирование обработки ошибок». Объект — моя программа arkoffline.py '
             "(serve/update), которая показывает офлайн-копию сайта. Тесты идут в настоящем Edge через Playwright, "
             "всё только на 127.0.0.1. Прогон: %s.</p>" % esc(when))

    # ------------------------------------------------------------ сводка
    h.append("<h2>Сводка</h2><table><tr><th>Набор</th>")
    for v in VERSIONS:
        h.append("<th>%s</th>" % esc(NAMES[v]))
    h.append("</tr>")
    for title, rows in (("Браузерные тесты TC-22…TC-37", site), ):
        h.append("<tr><td>%s</td>" % title)
        for v in VERSIONS:
            r = rows[v]
            ok = sum(1 for x in r.values() if x["outcome"] == "passed")
            h.append("<td>пройдено %d из %d</td>" % (ok, len(r)))
        h.append("</tr>")
    h.append("<tr><td>Старые тесты TC-01…TC-21 на новой версии</td>")
    for v in VERSIONS:
        r = junit[v]
        ok = sum(1 for x in r.values() if x[0] == "passed")
        inc = sum(1 for k in CS.INCOMPATIBLE if k in r)
        h.append("<td>пройдено %d из %d (из них несовместимы с интерфейсом: %d)</td>" % (ok, len(r), inc))
    h.append("</tr></table>")
    if check:
        h.append('<p class="small">Сверка выборки после прогона: проверено файлов, к копиям которых прикасались тесты, — '
                 "%d; изменилось в site_sample — %d.</p>" % (len(check.get("checked", [])), len(check.get("changed", []))))

    # ------------------------------------------------------------ D1–D6
    h.append("<h2>Дефекты D1–D6 в текущей версии</h2><table><tr><th>Дефект</th><th>Суть (этап 2)</th>"
             "<th>Тесты</th><th>current</th><th>current_fixed</th></tr>")
    for d, tcs in CS.DEFECT_EVIDENCE.items():
        info = C.DEFECTS.get(d, {})
        cells = []
        for v in VERSIONS:
            res = []
            for tc in tcs:
                if tc in CS.INCOMPATIBLE:
                    res.append("%s: несовместим" % tc)
                    continue
                src = site[v].get(tc, {}).get("outcome") if tc in CS.CASES else junit[v].get(tc, (None,))[0]
                res.append("%s: %s" % (tc, {"passed": "пройден", "failed": "не пройден"}.get(src, "нет данных")))
            outcomes = [site[v].get(tc, {}).get("outcome") if tc in CS.CASES else junit[v].get(tc, (None,))[0]
                        for tc in tcs if tc not in CS.INCOMPATIBLE]
            present = any(o == "failed" for o in outcomes)
            verdict = '<span class="b bad">есть</span>' if present else (
                '<span class="b ok">нет</span>' if outcomes and all(o == "passed" for o in outcomes)
                else '<span class="b warn">нет данных</span>')
            cells.append("%s<br><span class='small'>%s</span>" % (verdict, esc("; ".join(res))))
        title = info.get("title") if isinstance(info, dict) else info
        h.append("<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            d, esc(title or ""), esc(", ".join(tcs)), cells[0], cells[1]))
    h.append("</table>")

    # ------------------------------------------------------------ старые тесты
    h.append("<h2>Старые тесты TC-01…TC-21 на новой версии</h2>"
             '<p class="small">Тексты тестов не менялись. Новая версия берёт папку данных из настроек, поэтому '
             "для неё тест получает временную user_data и папку данных, а поиск данных по дискам запрещён. "
             "Несовместимые тесты перечислены и не подгонялись.</p>")
    h.append("<table><tr><th>TC</th><th>Название</th><th>current</th><th>current_fixed</th><th>Примечание</th></tr>")
    for tc, (req, kind, title, defect) in C.CASES.items():
        row = []
        for v in VERSIONS:
            o, msg = junit[v].get(tc, (None, ""))
            row.append(badge(o) + ("<div class='small'>%s</div>" % esc(msg) if o == "failed" and tc not in CS.INCOMPATIBLE else ""))
        note = CS.INCOMPATIBLE.get(tc, "")
        h.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class='small'>%s</td></tr>" % (
            tc, esc(title), row[0], row[1], esc("несовместим: " + note if note else "")))
    h.append("</table>")

    # ------------------------------------------------------------ новые тесты
    h.append("<h2>Браузерные тесты TC-22…TC-37</h2>")
    h.append("<table><tr><th>TC</th><th>Треб.</th><th>Вид</th><th>Название</th><th>current</th><th>current_fixed</th></tr>")
    for tc, (req, kind, title, _) in CS.CASES.items():
        cells = []
        for v in VERSIONS:
            r = site[v].get(tc)
            cells.append(badge(r["outcome"] if r else None) + (" <span class='small'>%.0f с</span>" % r["seconds"] if r else ""))
        h.append("<tr><td><a href='#%s'>%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            tc, tc, req, kind, esc(title), cells[0], cells[1]))
    h.append("</table>")
    h.append("<table><tr><th>Треб.</th><th>Требование</th></tr>")
    for k, v in CS.REQUIREMENTS.items():
        h.append("<tr><td>%s</td><td>%s</td></tr>" % (k, esc(v)))
    h.append("</table>")

    # ------------------------------------------------------------ находки
    h.append("<h2>Разбор найденного</h2><table><tr><th>Вид</th><th>№</th><th>Где видно</th><th>Что</th></tr>")
    for kind, num, where, text in CS.FINDINGS:
        h.append("<tr class='k-%s'><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            kind, KIND[kind], esc(num), esc(where), esc(text)))
    h.append("</table>")

    # ------------------------------------------------------------ карточки
    h.append("<h2>Тесты подробно</h2>")
    for tc, (req, kind, title, _) in CS.CASES.items():
        h.append("<div class='card' id='%s'><h3>%s. %s <span class='muted small'>(%s, %s)</span></h3>" % (
            tc, tc, esc(title), req, kind))
        doc = next((site[v][tc]["doc"] for v in VERSIONS if tc in site[v]), "")
        h.append("<p class='small'>%s</p>" % esc(doc))
        h.append("<div class='shots'>")
        for v in VERSIONS:
            r = site[v].get(tc)
            if not r:
                h.append("<figure><figcaption>%s: нет данных</figcaption></figure>" % esc(v))
                continue
            img = ("<a href='%s/%s'><img src='%s/%s' alt='%s %s'></a>" % (v, r["screenshot"], v, r["screenshot"], tc, v)
                   if r.get("screenshot") else "<p>скриншота нет</p>")
            checks = "".join("<li>%s %s <span class='muted'>%s</span></li>" % (
                "✔" if c["ok"] else "✘", esc(c["name"]), esc(c["detail"])) for c in r["checks"])
            notes = "".join("<li>%s</li>" % esc(n) for n in r["notes"])
            fr = ", ".join("%s: %d" % kv for kv in sorted(r["failed_requests"].items())) or "нет"
            h.append("<figure>%s<figcaption><b>%s</b> — %s, %.1f с · <a href='%s/%s.log'>лог</a></figcaption>"
                     "<ul class='checks small'>%s</ul><div class='small'><b>Ход:</b><ul class='checks'>%s</ul>"
                     "<b>Неудачные запросы:</b> %s<br><b>Ошибки JS:</b> %d · <b>Исключения:</b> %d · "
                     "<b>Запросы наружу:</b> %d</div></figure>" % (
                         img, esc(NAMES[v]), badge(r["outcome"]), r["seconds"], v, tc, checks, notes, esc(fr),
                         len(r["js_errors"]), len(r["page_errors"]), len(r["external"])))
        h.append("</div></div>")

    h.append("<h2>Как устроен стенд</h2><ul class='small'>"
             "<li><b>site_sample</b> — часть офлайн-копии: оболочка, js, css, json, шрифты, 3 истории (act3fun, act5fun, "
             "act17d7) со всеми картинками и звуком, комикс Wandering Records: Gold of Crowns, оператор Nearl. "
             "Чужие материалы: в git и в share не попадают.</li>"
             "<li><b>Программа</b> запускается для каждого теста отдельно: <code>arkoffline.py serve --data &lt;временная&gt; "
             "--dir &lt;копия&gt; --no-fill</code>; с докачкой — только из локального источника.</li>"
             "<li><b>Сбои</b> вносятся во временную копию из жёстких ссылок: файл удаляется и пишется заново, site_sample "
             "не меняется (сверка контрольных сумм в конце прогона).</li>"
             "<li><b>Локальный источник</b> (training_site/sample_source.py) отдаёт site_sample с теми же сбоями, что "
             "учебный сайт: 404/500/429/403, обрыв, зависание, сброс, выключение.</li>"
             "<li><b>Проверки в каждом тесте:</b> страница отвечает, не пустая, есть ли понятное сообщение, ошибки "
             "консоли и загрузки (с разбором причины), запросы наружу (блокируются и записываются).</li></ul>")
    h.append("</main></body></html>")
    out = os.path.join(SITE, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(h))
    print("Записано: reports/site/index.html")


if __name__ == "__main__":
    main()
