# -*- coding: utf-8 -*-
"""Локальный источник: отдаёт файлы из site_sample с теми же сбоями, что и учебный сайт.

Заменяет настоящий сайт в тестах докачки: программа качает с 127.0.0.1, наружу ничего не идёт.
Пути переводятся в имена на диске так же, как это делает arkoffline.py (local_rel):
символы, запрещённые в Windows (например «:»), лежат на диске как %XX.

  python training_site/sample_source.py --root site_sample --site-port 8110 --assets-port 8111
  python training_site/sample_source.py --root site_sample --fault "*.mp3=404"
Управление на лету: те же /__ctl/fault, /__ctl/clear, /__ctl/log, /__ctl/shutdown.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server import TrainingSite  # noqa: E402

_BAD = re.compile(r'[<>:"\\|?*\x00-\x1f%]')
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}


def local_rel(urlpath):
    out = []
    for p in urlpath.split("/"):
        if p in ("", ".", ".."):
            continue
        p = _BAD.sub(lambda m: "%%%02X" % ord(m.group()), p)
        if p[-1] in ". ":
            p = p[:-1] + "%%%02X" % ord(p[-1])
        if p.split(".")[0].upper() in _WIN_RESERVED:
            p = "%5F" + p
        out.append(p)
    return os.path.join(*out) if out else ""


class SampleSource(TrainingSite):
    """Источник файлов из папки. Служебная папка _state не отдаётся."""

    def __init__(self, root, site_port=8110, assets_port=8111, hang_seconds=5.0):
        self.root = os.path.abspath(root)
        super().__init__(site_port, assets_port, revision=1, hang_seconds=hang_seconds)

    def set_revision(self, n):
        with self.lock:
            self.revision = n
            self.files = {}

    def get_file(self, path):
        rel = local_rel(path)
        if not rel or rel.split(os.sep)[0] == "_state":
            return None
        disk = os.path.join(self.root, rel)
        if not os.path.abspath(disk).startswith(self.root + os.sep) or not os.path.isfile(disk):
            return None
        with open(disk, "rb") as f:
            return f.read()


def main():
    ap = argparse.ArgumentParser(description="Локальный источник из site_sample со сбоями")
    ap.add_argument("--root", required=True)
    ap.add_argument("--site-port", type=int, default=8110)
    ap.add_argument("--assets-port", type=int, default=8111)
    ap.add_argument("--hang-seconds", type=float, default=5.0)
    ap.add_argument("--fault", action="append", default=[], help="путь=режим[:сколько раз]")
    a = ap.parse_args()
    src = SampleSource(a.root, a.site_port, a.assets_port, a.hang_seconds)
    for spec in a.fault:
        path, _, rule = spec.partition("=")
        mode, _, cnt = rule.partition(":")
        src.add_fault(path, mode, int(cnt) if cnt else None)
    src.start()
    print("Локальный источник: %s (ассеты %s), папка %s" % (src.site_url, src.assets_url, os.path.basename(src.root)),
          flush=True)
    try:
        while not src.exit_requested.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    src.stop()


if __name__ == "__main__":
    main()
