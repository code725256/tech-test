"""Данные читалки: где они лежат (папка или VHDX), user_data, манифест и проверка целостности.

Данные (копия сайта, перевод) могут лежать в обычной папке или в ARKNIGHTS_DATA.vhdx.
VHDX подключается только для чтения, поэтому всё изменяемое лежит отдельно,
в user_data\\ рядом с кодом:

    user_data\\config.json        настройки (путь к данным, докачка, проверки)
    user_data\\progress.json      общий прогресс чтения
    user_data\\progress_backups\\  его резервные копии
    user_data\\extra\\             докачанные из интернета файлы сайта

Другую папку для user_data можно указать в config.json рядом с кодом: {"user_data": "D:\\\\ark_user"}
(или переменной окружения ARK_USER_DATA — так делают тесты).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_CONFIG = os.path.join(CODE_DIR, "config.json")
MARKER = "ARKNIGHTS_DATA"
MANIFEST = "manifest.sha256"
MANIFEST_FORMAT = "# arkoffline-manifest 1"
VHDX_PS1 = os.path.join(CODE_DIR, "tools", "vhdx.ps1")
DEFAULTS = {"fill": False, "quick_check": True}

# не данные: служебные папки диска и всё изменяемое (оно живёт в user_data)
SKIP_DIRS = {"system volume information", "$recycle.bin", "progress_backups", "__pycache__"}
SKIP_FILES = {MANIFEST.lower(), "progress.json", "desktop.ini", "thumbs.db"}
SKIP_SUFFIX = (".part", ".tmp")


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- настройки --
def _read_json(p):
    try:
        with open(p, encoding="utf-8-sig") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log("! %s не читается (%s), беру настройки по умолчанию" % (p, e))
        return {}


def _abs(p):
    p = os.path.expandvars(os.path.expanduser(str(p)))
    return os.path.normpath(os.path.join(CODE_DIR, p))


def full_path(p):
    """Полный путь в одном написании: короткие имена 8.3 (KAZAKH~1) развёрнуты, ссылки раскрыты.
    Один и тот же файл Python и PowerShell иначе могут записать по-разному."""
    try:
        return os.path.realpath(_abs(p))
    except (OSError, ValueError):
        return _abs(p)


def same_path(a, b):
    return bool(a) and bool(b) and os.path.normcase(full_path(a)) == os.path.normcase(full_path(b))


def root_config():
    if os.environ.get("ARK_USER_DATA"):
        return {}  # тесты: всё своё, настоящие настройки не трогаем
    return _read_json(ROOT_CONFIG) or {}


def user_data_dir():
    return _abs(os.environ.get("ARK_USER_DATA") or root_config().get("user_data") or "user_data")


def config_path():
    return os.path.join(user_data_dir(), "config.json")


def load_config():
    """Настройки: по умолчанию ← config.json рядом с кодом (старый формат) ← user_data\\config.json."""
    cfg = dict(DEFAULTS)
    cfg.update({k: v for k, v in root_config().items() if k != "user_data"})
    cfg.update(_read_json(config_path()) or {})
    return cfg


def save_config(cfg):
    p = config_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, p)


def update_config(**kw):
    cfg = load_config()
    cfg.update(kw)
    save_config(cfg)
    return cfg


# ---------------------------------------------------------------------- VHDX --
class DataError(Exception):
    pass


def is_vhdx(p):
    return str(p).lower().endswith((".vhdx", ".vhd"))


def vhdx_signature(p):
    """True, если файл действительно VHDX/VHD."""
    try:
        with open(p, "rb") as f:
            if f.read(8) == b"vhdxfile":
                return True
            f.seek(-512, os.SEEK_END)
            return f.read(8) == b"conectix"
    except OSError:
        return False


def _ps(action, path, timeout=180):
    """tools\\vhdx.ps1: Status / Mount (только чтение) / Dismount. Если нужны права
    администратора, скрипт сам их запросит (окно UAC)."""
    if os.name != "nt":
        raise DataError("VHDX подключается только в Windows")
    fd, out = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        # полный путь: с коротким именем 8.3 Get-DiskImage падает («Файл или папка повреждены»)
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", VHDX_PS1,
                            "-Action", action, "-Path", full_path(path), "-Out", out],
                           capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ans = _read_json(out) or {}
        if not ans:
            raise DataError("vhdx.ps1 %s: %s" % (action, (r.stderr or r.stdout or "нет ответа").strip()[-400:]))
        return ans
    except subprocess.TimeoutExpired:
        raise DataError("vhdx.ps1 %s: нет ответа за %d с (окно UAC не подтвердили?)" % (action, timeout))
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def vhdx_status(path):
    st = _ps("Status", path, 60)
    if st.get("attached") and not st.get("root"):
        st["root"] = find_vhdx_root(path, st.get("disk"), st.get("size"), timeout=0)
    return st


def drive_disk_number(root):
    """Номер физического диска, на котором том (например 'E:\\'). Без прав администратора."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes as W

    class SDN(ctypes.Structure):
        _fields_ = [("DeviceType", W.DWORD), ("DeviceNumber", W.DWORD), ("PartitionNumber", W.DWORD)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = W.HANDLE
    h = k.CreateFileW("\\\\.\\" + root[:2], 0, 3, None, 3, 0, None)  # без прав доступа: только IOCTL
    if not h or h == W.HANDLE(-1).value:
        return None
    try:
        d, n = SDN(), W.DWORD()
        ok = k.DeviceIoControl(h, 0x2D1080, None, 0, ctypes.byref(d), ctypes.sizeof(d), ctypes.byref(n), None)
        return d.DeviceNumber if ok else None  # IOCTL_STORAGE_GET_DEVICE_NUMBER
    finally:
        k.CloseHandle(h)


def volume_label(root):
    if os.name != "nt":
        return None
    import ctypes
    buf = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, buf, 261, None, None, None, None, 0)
    return buf.value if ok else None


def manifest_total(root):
    """Общий хэш манифеста из последней строки manifest.sha256 (без проверки)."""
    try:
        with open(os.path.join(root, MANIFEST), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 200))
            last = f.read().decode("utf-8", "replace").strip().split("\n")[-1]
        return last.split()[-1] if last.startswith("# total-sha256 ") else None
    except OSError:
        return None


def data_drives():
    """Корни дисков с данными читалки: маркер ARKNIGHTS_DATA и manifest.sha256 (или метка тома ARKNIGHTS_DATA)."""
    out = []
    for c in "DEFGHIJKLMNOPQRSTUVWXYZ" if os.name == "nt" else "":
        root = c + ":\\"
        if not os.path.exists(os.path.join(root, MARKER)):
            continue
        if os.path.exists(os.path.join(root, MANIFEST)) or volume_label(root) == MARKER:
            out.append(root)
    return out


def find_vhdx_root(path, disk=None, size=None, timeout=15.0):
    """Буква диска подключённого VHDX, когда Windows не сказала её сама (нет прав администратора
    или буква появилась не сразу). Кандидаты — диски с данными читалки; если их несколько,
    сверяем по номеру физического диска, потом по хэшу манифеста из эталона, потом по размеру."""
    ref = load_config().get("vhdx_ref") or {}
    want_manifest = ref.get("manifest") if same_path(ref.get("path"), path) else None
    t_end = time.time() + timeout
    while True:
        cands = data_drives()
        pick = None
        if disk is not None:
            pick = next((c for c in cands if drive_disk_number(c) == disk), None)
        if not pick and want_manifest:
            pick = next((c for c in cands if manifest_total(c) == want_manifest), None)
        if not pick and len(cands) == 1 and disk is None:
            pick = cands[0]
        if not pick and size and len(cands) > 1 and disk is None:
            # том чуть меньше виртуального диска (служебные разделы): берём подходящий по размеру
            fit = []
            for c in cands:
                try:
                    total = shutil.disk_usage(c).total
                except OSError:
                    continue
                if total <= size and size - total < (1 << 30):
                    fit.append(c)
            if len(fit) == 1:
                pick = fit[0]
        if pick or time.time() >= t_end:
            return pick
        time.sleep(0.5)


def mount_vhdx(path):
    """Подключить только для чтения (или взять уже подключённый); вернуть корень диска, например 'X:\\'."""
    st = _ps("Mount", path)
    if not st.get("root") and st.get("attached"):
        st["root"] = find_vhdx_root(path, st.get("disk"), st.get("size"))
        if st["root"]:
            st["ok"] = True
    if not st.get("ok") or not st.get("root"):
        raise DataError(st.get("error") or "VHDX подключён, но буква диска не найдена (диски с данными: %s)"
                        % (", ".join(data_drives()) or "нет"))
    if st.get("readonly") is False:
        log("! VHDX подключён не только для чтения (так его подключили раньше). Хэш файла может измениться.")
    return st["root"], bool(st.get("mounted_now"))


def dismount_vhdx(path):
    st = _ps("Dismount", path)
    if not st.get("ok"):
        raise DataError(st.get("error") or "не удалось отключить")
    return st


def looks_like_data(p):
    return os.path.isdir(p) and any(
        os.path.exists(os.path.join(p, x)) for x in (MARKER, "arknights_offline", "game_ru", MANIFEST))


def probe_path(raw):
    """Проверка пути для страницы настроек: что там лежит. Ничего не подключает."""
    if not str(raw or "").strip():
        return {"ok": False, "message": "Путь не указан"}
    p = full_path(raw.strip().strip('"'))
    out = {"path": p, "kind": "vhdx" if is_vhdx(p) else "folder"}
    if is_vhdx(p):
        if not os.path.isfile(p):
            return dict(out, ok=False, message="Файла нет: %s" % p)
        if not vhdx_signature(p):
            return dict(out, ok=False, message="Это не VHDX-файл")
        out["size"] = os.path.getsize(p)
        try:
            st = vhdx_status(p)
        except DataError as e:
            st = {"error": str(e)}
        root = st.get("root")
        if root:
            out.update(marker=os.path.exists(os.path.join(root, MARKER)),
                       manifest=os.path.exists(os.path.join(root, MANIFEST)), root=root)
            ok = out["marker"]
            msg = "VHDX подключён как %s: маркер %s, манифест %s" % (
                root.rstrip("\\"), "есть" if out["marker"] else "НЕТ", "есть" if out["manifest"] else "нет")
        else:
            ok, msg = True, "VHDX-файл найден (%.1f ГБ). Маркер и манифест проверятся при подключении." % (out["size"] / 1e9)
        return dict(out, ok=ok, message=msg)
    if not os.path.isdir(p):
        return dict(out, ok=False, message="Папки нет: %s" % p)
    out.update(marker=os.path.exists(os.path.join(p, MARKER)), manifest=os.path.exists(os.path.join(p, MANIFEST)),
               site=os.path.exists(os.path.join(p, "arknights_offline", "index.html")))
    if not out["marker"] and not out["site"]:
        return dict(out, ok=False, message="Это не папка данных: нет файла %s и копии сайта" % MARKER)
    return dict(out, ok=True, message="Папка данных: маркер %s, копия сайта %s, манифест %s" % (
        "есть" if out["marker"] else "НЕТ", "есть" if out["site"] else "НЕТ", "есть" if out["manifest"] else "нет"))


# ------------------------------------------------------------------ манифест --
def data_files(root):
    """(относительный путь с /, полный путь, размер) всех файлов данных, по порядку.
    Один проход scandir: в Windows размер приходит вместе со списком папки, без запроса на файл."""
    out = []
    root = os.path.abspath(root)

    def walk(d, prefix):
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            low = e.name.lower()
            try:
                if e.is_dir(follow_symlinks=False):
                    if low not in SKIP_DIRS:
                        walk(e.path, prefix + e.name + "/")
                    continue
                if low in SKIP_FILES or low.endswith(SKIP_SUFFIX) or low.startswith("progress.json."):
                    continue
                out.append((prefix + e.name, e.path, e.stat(follow_symlinks=False).st_size))
            except OSError:
                pass
    walk(root, "")
    return out


def hash_file(path, on_chunk=None, cancel=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise InterruptedError
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
            if on_chunk:
                on_chunk(len(b))
    return h.hexdigest()


def _total(lines):
    return hashlib.sha256("".join(l + "\n" for l in lines).encode("utf-8")).hexdigest()


def write_manifest(root, workers=4):
    """manifest.sha256 в корне данных: «хэш  размер  путь» на каждый файл и общий хэш манифеста."""
    files = data_files(root)
    total_bytes = sum(s for _, _, s in files)
    log("Манифест: %d файлов, %.2f ГБ, считаю SHA-256..." % (len(files), total_bytes / 1e9))
    done = [0]
    lock = threading.Lock()
    t0 = [time.time(), time.time()]

    def chunk(n):
        with lock:
            done[0] += n
            if time.time() - t0[1] > 5:
                t0[1] = time.time()
                sp = done[0] / max(time.time() - t0[0], 0.001)
                log("  %.1f из %.1f ГБ, %.0f МБ/с" % (done[0] / 1e9, total_bytes / 1e9, sp / 1e6))

    with ThreadPoolExecutor(workers) as ex:
        hashes = list(ex.map(lambda f: hash_file(f[1], chunk), files))
    lines = [MANIFEST_FORMAT, "# created %s" % time.strftime("%Y-%m-%dT%H:%M:%S"),
             "# files %d bytes %d" % (len(files), total_bytes)]
    lines += ["%s  %d  %s" % (h, s, rel) for (rel, _, s), h in zip(files, hashes)]
    total = _total(lines)
    lines.append("# total-sha256 %s" % total)
    tmp = os.path.join(root, MANIFEST + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(l + "\n" for l in lines))
    os.replace(tmp, os.path.join(root, MANIFEST))
    log("Манифест записан: %s (общий хэш %s)" % (os.path.join(root, MANIFEST), total))
    return total


def read_manifest(root):
    """{'files': {путь: (размер, хэш)}, 'total': ..., 'total_ok': bool, 'created': ...} или None."""
    p = os.path.join(root, MANIFEST)
    try:
        with open(p, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        return None
    if lines and lines[-1] == "":
        lines.pop()
    if not lines or lines[0] != MANIFEST_FORMAT:
        return {"files": {}, "total": None, "total_ok": False, "created": None, "error": "неизвестный формат"}
    files, total, created, body = {}, None, None, []
    for l in lines:
        if l.startswith("# total-sha256 "):
            total = l.split()[-1]
            break
        body.append(l)
        if l.startswith("# created "):
            created = l[len("# created "):]
        elif not l.startswith("#") and l:
            h, s, rel = l.split("  ", 2)
            files[rel] = (int(s), h)
    return {"files": files, "total": total, "total_ok": bool(total) and _total(body) == total, "created": created}


# ------------------------------------------------------------ фоновые проверки --
class Jobs:
    """Одна фоновая проверка за раз: quick (размеры), full (SHA-256 по манифесту), vhdx (хэш файла)."""

    def __init__(self, root, vhdx=None):
        self.root, self.vhdx = root, vhdx
        self.lock = threading.Lock()
        self.job = None
        self.cancel_ev = threading.Event()

    def status(self):
        with self.lock:
            j = dict(self.job) if self.job else None
        if j and j["state"] == "running":
            el = max(time.time() - j["started"], 0.001)
            j["elapsed"] = el
            j["speed"] = j["bytes_done"] / el
            left = j["bytes_total"] - j["bytes_done"]
            j["eta"] = left / j["speed"] if j["speed"] > 0 and j["bytes_total"] else None
        return j

    def start(self, mode, announce=False):
        with self.lock:
            if self.job and self.job["state"] == "running":
                raise DataError("уже идёт проверка: %s" % self.job["mode"])
            if mode == "vhdx" and not self.vhdx:
                raise DataError("данные не в VHDX")
            if mode in ("quick", "full") and not os.path.exists(os.path.join(self.root, MANIFEST)):
                raise DataError("в данных нет %s (он создаётся при упаковке в VHDX)" % MANIFEST)
            self.cancel_ev = threading.Event()
            self.job = {"mode": mode, "state": "running", "started": time.time(), "finished": None,
                        "files_total": 0, "files_done": 0, "bytes_total": 0, "bytes_done": 0,
                        "result": None, "error": None}
        threading.Thread(target=self._run, args=(mode, announce), daemon=True).start()

    def cancel(self):
        self.cancel_ev.set()

    def _set(self, **kw):
        with self.lock:
            self.job.update(kw)

    def _add(self, files=0, nbytes=0):
        with self.lock:
            self.job["files_done"] += files
            self.job["bytes_done"] += nbytes

    def _run(self, mode, announce):
        try:
            res = self._vhdx() if mode == "vhdx" else self._check(mode == "full")
            self._set(state="done", result=res, finished=time.time())
            if announce:
                log(summary(mode, res))
        except InterruptedError:
            self._set(state="cancelled", finished=time.time())
        except Exception as e:  # noqa: BLE001
            self._set(state="error", error=str(e), finished=time.time())
            if announce:
                log("! Проверка данных не удалась: %s" % e)

    def _check(self, full):
        man = read_manifest(self.root)
        files = man["files"]
        self._set(files_total=len(files), bytes_total=sum(sz for sz, _ in files.values()) if full else 0)
        present = {rel: (p, sz) for rel, p, sz in data_files(self.root)}  # один проход по диску
        if self.cancel_ev.is_set():
            raise InterruptedError
        missing, changed, to_hash = [], [], []
        for rel, (size, h) in files.items():
            got = present.get(rel)
            if got is None:
                missing.append(rel)
            elif got[1] != size:
                changed.append(rel)
            elif full:
                to_hash.append((rel, got[0], size, h))
                continue
            self._add(1, size if full else 0)
        if full:
            def one(item):
                rel, p, size, h = item
                try:
                    got = hash_file(p, lambda n: self._add(0, n), self.cancel_ev)
                except OSError:
                    got = None
                self._add(1)
                return rel if got != h else None
            with ThreadPoolExecutor(4) as ex:
                changed += [r for r in ex.map(one, to_hash) if r]
        extra = [rel for rel in present if rel not in files]
        res = {"full": full, "files": len(files), "manifest_ok": man["total_ok"], "created": man["created"],
               "changed": sorted(changed), "missing": sorted(missing), "extra": sorted(extra)}
        res["ok"] = res["manifest_ok"] and not (changed or missing or extra)
        return res

    def _vhdx(self):
        size = os.path.getsize(self.vhdx)
        self._set(files_total=1, bytes_total=size)
        h = hash_file(self.vhdx, lambda n: self._add(0, n), self.cancel_ev)
        self._add(1)
        st = os.stat(self.vhdx)
        ref = load_config().get("vhdx_ref") or {}
        same_file = same_path(ref.get("path"), self.vhdx)
        res = {"sha256": h, "size": size, "ref": ref.get("sha256") if same_file else None,
               "ref_at": ref.get("at") if same_file else None}
        res["ok"] = res["ref"] == h if res["ref"] else None
        update_config(vhdx_last={"path": full_path(self.vhdx), "sha256": h, "size": size, "mtime": st.st_mtime, "at": int(time.time())})
        return res


def summary(mode, res):
    if mode == "vhdx":
        if res["ok"] is None:
            return "Хэш VHDX: %s (эталона нет)" % res["sha256"]
        return "Хэш VHDX совпал с эталоном" if res["ok"] else "! Хэш VHDX НЕ совпал с эталоном"
    what = "Проверка данных (%s)" % ("SHA-256" if res["full"] else "быстрая: размеры и наличие")
    if res["ok"]:
        return "%s: всё на месте, %d файлов." % (what, res["files"])
    parts = []
    if not res["manifest_ok"]:
        parts.append("манифест повреждён")
    for k, name in (("changed", "изменено"), ("missing", "нет"), ("extra", "лишних")):
        if res[k]:
            parts.append("%s %d" % (name, len(res[k])))
    return "! %s: %s. Подробности — в меню RU → «Настройки»." % (what, ", ".join(parts))


def save_vhdx_ref(path, sha256, manifest=None):
    st = os.stat(path)
    old = load_config().get("vhdx_ref") or {}
    if not manifest and same_path(old.get("path"), path):
        manifest = old.get("manifest")  # общий хэш манифеста внутри образа: по нему находим букву диска
    ref = {"path": full_path(path), "sha256": sha256, "size": st.st_size, "at": int(time.time())}
    if manifest:
        ref["manifest"] = manifest
    update_config(vhdx_ref=ref)
    return ref


def cli_hash_vhdx(path, save=True, manifest=None):
    """Для make_vhdx.ps1: хэш VHDX-файла целиком; эталон в user_data\\config.json и рядом с файлом."""
    size = os.path.getsize(path)
    t0 = time.time()
    last = [t0, 0]

    def chunk(n):
        last[1] += n
        if time.time() - last[0] > 5:
            last[0] = time.time()
            log("  хэш VHDX: %.1f из %.1f ГБ" % (last[1] / 1e9, size / 1e9))
    h = hash_file(path, chunk)
    log("SHA-256 VHDX: %s (%.0f с)" % (h, time.time() - t0))
    if save:
        save_vhdx_ref(path, h, manifest)
        with open(path + ".sha256", "w", encoding="utf-8", newline="\n") as f:
            f.write("%s  %s\n" % (h, os.path.basename(path)))
    return h


if __name__ == "__main__":
    sys.exit("используйте arkoffline.py")
