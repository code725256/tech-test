# -*- coding: utf-8 -*-
"""Управление запущенным учебным сайтом из командной строки.

  python training_site/ctl.py fault path=/img/stamp.png mode=cut count=1
  python training_site/ctl.py clear
  python training_site/ctl.py revision n=2
  python training_site/ctl.py log
  python training_site/ctl.py shutdown
Порт основного сайта: переменная TRAINING_SITE_PORT (по умолчанию 8100).
"""
import os
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    port = int(os.environ.get("TRAINING_SITE_PORT", "8100"))
    if sys.argv[1] == "wait":  # дождаться запуска сайта (до 15 с)
        for _ in range(50):
            try:
                with urlopen("http://127.0.0.1:%d/__ctl/log" % port, timeout=1):
                    print("учебный сайт запущен")
                    return 0
            except OSError:
                time.sleep(0.3)
        print("учебный сайт не запустился")
        return 1
    params = dict(a.split("=", 1) for a in sys.argv[2:])
    url = "http://127.0.0.1:%d/__ctl/%s" % (port, sys.argv[1])
    if params:
        url += "?" + urlencode(params)
    try:
        with urlopen(url, timeout=5) as r:
            print(r.read().decode("utf-8"))
    except OSError as e:
        print("учебный сайт не отвечает: %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
