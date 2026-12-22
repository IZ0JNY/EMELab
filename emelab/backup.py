# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Backup and restore of all EMELab data in one dated .zip archive (Ivan, 28/11/2026).

What goes in: everything of the user in EMELab's settings folder (%APPDATA%\\EMELab): the SQLite database (station,
setups, measurements, QSO, EME stations…), settings.json (presets, tabs, horizon, nanoHam…), Device Library
and its datasheet PDFs, the user literature, the market survey, the rotor log, the nanoHam logs, the Q65 Lab files.
What stays out: caches that come back by themselves (the WebView profile, the Copernicus terrain tiles, server.log),
the SQLite -wal/-shm side files and the safety backups themselves.

The database is copied with SQLite's own backup API, never as a file: it may be open (WSJT-X listener, watchdogs),
in WAL mode, and a plain file copy of an open database can be inconsistent or fail on Windows («database is
locked», the trouble of 25/11/2026). A restore writes the archived database *into* the open one with the same API,
so no file is replaced under the feet of the running app; before that a safety backup of the current data is made in
%APPDATA%\\EMELab\\backups (the last few are kept)."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from emelab import __version__

MANIFEST = "emelab_backup.json"
DB_NAME = "emelab.sqlite"
PREFIX = "EMELab-backup-"
SAFETY_DIR = "backups"
SAFETY_KEEP = 5
# folders and files of the settings folder that are caches or temporary, never backed up nor touched by a restore
EXCLUDE_DIRS = {"webview", "windows", "terrain", SAFETY_DIR, "__pycache__"}
EXCLUDE_FILES = {"server.log"}
EXCLUDE_SUFFIX = ("-wal", "-shm", "-journal", ".tmp", ".lock")
Q65_DIR = "q65lab"
# what the user is shown, by first path component (anything else: «Altri file»)
PARTS = [("db", "🗄️ Database (stazione, configurazioni, misure, QSO, stazioni EME)"),
         ("settings.json", "⚙️ Impostazioni (preset WSJT-X, schede, orizzonte, nanoHam…)"),
         ("datasheets", "📚 Libreria Componenti: datasheet PDF"),
         ("nanoham", "🧩 nanoHam: registrazioni"),
         (Q65_DIR, "🧪 Q65 Lab: file WAV e risultati"),
         ("other", "📄 Altri file (letteratura, market survey, log del rotore…)")]


def config_dir() -> Path:
    from emelab.settings import config_dir as cd
    return cd()


def safety_dir() -> Path:
    p = config_dir() / SAFETY_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def _excluded(rel: Path) -> bool:
    parts = rel.parts
    if not parts:
        return True
    if parts[0] in EXCLUDE_DIRS or (parts[0] == Q65_DIR and len(parts) > 1 and parts[1] == "upload"):
        return True
    if len(parts) == 1 and (parts[0] in EXCLUDE_FILES or parts[0] == DB_NAME):
        return True                       # the database goes in through the backup API, not as a file
    n = parts[-1]
    return n.endswith(EXCLUDE_SUFFIX) or (n.startswith(PREFIX) and n.endswith(".zip"))


def user_files(root: Path | None = None) -> list[Path]:
    """The files of the settings folder that a backup carries (relative paths), the database aside."""
    root = Path(root or config_dir())
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        dirnames[:] = [x for x in dirnames if not _excluded((d / x).relative_to(root))]
        for f in filenames:
            rel = (d / f).relative_to(root)
            if not _excluded(rel):
                out.append(rel)
    return sorted(out)


def _part_of(rel: Path) -> str:
    keys = {k for k, _ in PARTS}
    return rel.parts[0] if rel.parts[0] in keys else "other"


def summary(db_path: Path | str | None = None, include_q65: bool = True) -> list[dict]:
    """What a backup would carry, by part: {"key", "label", "files", "bytes"} (only the parts that have something)."""
    root = config_dir()
    acc = {k: {"key": k, "label": lab, "files": 0, "bytes": 0} for k, lab in PARTS}
    dbp = Path(db_path) if db_path else root / DB_NAME
    if dbp.exists():
        acc["db"]["files"] = 1
        acc["db"]["bytes"] = sum(p.stat().st_size for p in (dbp, Path(str(dbp) + "-wal")) if p.exists())
    for rel in user_files(root):
        k = _part_of(rel)
        if k == Q65_DIR and not include_q65:
            continue
        try:
            acc[k]["bytes"] += (root / rel).stat().st_size
            acc[k]["files"] += 1
        except OSError:
            pass
    return [v for v in acc.values() if v["files"]]


def archive_name(now: datetime | None = None) -> str:
    return f"{PREFIX}{(now or datetime.now()):%Y%m%d-%H%M}.zip"


def _copy_db(src: Path | str, dst: Path | str) -> None:
    """Consistent copy of a (possibly open, WAL) SQLite database with the backup API."""
    s = sqlite3.connect(str(src), timeout=30)
    d = sqlite3.connect(str(dst))
    try:
        s.execute("PRAGMA busy_timeout=30000")
        s.backup(d)
        d.execute("PRAGMA journal_mode=DELETE")          # one self-contained file in the archive
        d.commit()
    finally:
        d.close()
        s.close()


def db_counts(path: Path | str) -> dict:
    """Rows of the main tables of a database file (shown before a restore)."""
    out = {}
    con = sqlite3.connect(str(path))
    try:
        for t in ("qsos", "measurements", "setups", "stations"):
            try:
                out[t] = int(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
            except sqlite3.DatabaseError:
                pass
        st = con.execute("SELECT callsign, locator FROM station WHERE id = 1").fetchone() \
            if con.execute("SELECT name FROM sqlite_master WHERE name='station'").fetchone() else None
        if st:
            out["callsign"], out["locator"] = st[0], (st[1] or "").upper()
    finally:
        con.close()
    return out


def create(dest_dir: Path | str, db_path: Path | str | None = None, include_q65: bool = True,
           name: str | None = None, note: str = "") -> Path:
    """Write one archive with all the user data into dest_dir; returns its path. Written as .tmp and renamed at the
    end, so a full USB stick or a pulled-out drive never leaves a half archive that looks good."""
    root = config_dir()
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / (name or archive_name())
    tmp = out.with_suffix(".zip.tmp")
    dbp = Path(db_path) if db_path else root / DB_NAME
    files = [r for r in user_files(root) if include_q65 or _part_of(r) != Q65_DIR]
    with tempfile.TemporaryDirectory() as td:
        counts = {}
        if dbp.exists():
            snap = Path(td) / DB_NAME
            _copy_db(dbp, snap)
            counts = db_counts(snap)
        man = {"app": "EMELab", "version": __version__, "created": datetime.now().astimezone().isoformat(timespec="seconds"),
               "db": DB_NAME if dbp.exists() else None, "files": [r.as_posix() for r in files], "counts": counts,
               "q65lab": include_q65, "note": note}
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                z.writestr(MANIFEST, json.dumps(man, indent=1, ensure_ascii=False))
                if dbp.exists():
                    z.write(snap, DB_NAME)
                for r in files:
                    try:
                        z.write(root / r, r.as_posix())
                    except (FileNotFoundError, PermissionError):
                        man["files"].remove(r.as_posix())         # a log rotated meanwhile: not fatal
            with zipfile.ZipFile(tmp) as z:                       # read back: the archive must be whole
                bad = z.testzip()
                if bad:
                    raise OSError(f"archivio rovinato: {bad}")
            os.replace(tmp, out)
        finally:
            if tmp.exists():
                tmp.unlink()
    return out


def read_manifest(archive: Path | str) -> dict:
    """The manifest of an archive, checked: it must be an EMELab backup with safe paths. Raises ValueError."""
    try:
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
            if MANIFEST not in names:
                raise ValueError("non è un backup di EMELab")
            man = json.loads(z.read(MANIFEST).decode("utf-8"))
    except zipfile.BadZipFile as e:
        raise ValueError("file .zip non valido") from e
    for n in names:
        p = Path(n)
        if p.is_absolute() or ".." in p.parts or ":" in n:
            raise ValueError(f"percorso non sicuro nell'archivio: {n}")
    man["_names"] = names
    man["_bytes"] = Path(archive).stat().st_size
    return man


def list_archives(*folders: Path | str | None) -> list[dict]:
    """EMELab backups found in the folders, newest first: {"path", "name", "created", "version", "counts", "bytes"}."""
    out, seen = [], set()
    for f in folders:
        if not f:
            continue
        try:
            cands = list(Path(f).glob(f"{PREFIX}*.zip"))
        except OSError:
            continue
        for p in cands:
            if p.resolve() in seen:
                continue
            seen.add(p.resolve())
            try:
                m = read_manifest(p)
            except (ValueError, OSError):
                continue
            out.append({"path": p, "name": p.name, "created": m.get("created", ""), "version": m.get("version", ""),
                        "counts": m.get("counts") or {}, "bytes": m["_bytes"], "note": m.get("note", ""),
                        "auto": p.parent.resolve() == (config_dir() / SAFETY_DIR / AUTO_DIR).resolve(),
                        "safety": p.parent.resolve() == (config_dir() / SAFETY_DIR).resolve()})
    out.sort(key=lambda r: r["created"] or r["name"], reverse=True)
    return out


def _prune_safety(keep: int = SAFETY_KEEP):
    fs = sorted(safety_dir().glob(f"{PREFIX}*.zip"), key=lambda p: p.name, reverse=True)
    for p in fs[keep:]:
        try:
            p.unlink()
        except OSError:
            pass


def restore(archive: Path | str, db_path: Path | str | None = None) -> dict:
    """Restore an archive over the current data, after a safety backup of them. Returns {"safety": path,
    "files": n, "counts": {...}}. The database is checked (integrity_check) before anything is touched."""
    root = config_dir()
    man = read_manifest(archive)
    dbp = Path(db_path) if db_path else root / DB_NAME
    with tempfile.TemporaryDirectory() as td:
        new_db = None
        with zipfile.ZipFile(archive) as z:
            if man.get("db") and DB_NAME in man["_names"]:
                z.extract(DB_NAME, td)
                new_db = Path(td) / DB_NAME
                con = sqlite3.connect(str(new_db))
                try:
                    ok = con.execute("PRAGMA integrity_check").fetchone()[0]
                finally:
                    con.close()
                if ok != "ok":
                    raise ValueError(f"il database nell'archivio è rovinato ({ok})")
        stamp, i = datetime.now(), 1
        name = f"{PREFIX}{stamp:%Y%m%d-%H%M%S}-prima-del-ripristino.zip"
        while (safety_dir() / name).exists():          # never over an archive (perhaps the very one being restored)
            i += 1
            name = f"{PREFIX}{stamp:%Y%m%d-%H%M%S}-{i}-prima-del-ripristino.zip"
        safety = create(safety_dir(), dbp, include_q65=True, name=name,
                        note="safety copy before restoring " + Path(archive).name)
        _prune_safety()
        # 1) the database, written into the open one (other connections see the new content at once)
        if new_db is not None:
            s = sqlite3.connect(str(new_db))
            d = sqlite3.connect(str(dbp), timeout=30)
            try:
                d.execute("PRAGMA busy_timeout=30000")
                s.backup(d)
                d.commit()
            finally:
                d.close()
                s.close()
        # 2) the other files: what the archive has replaces what is here; what it has not is removed (it is in the
        # safety backup), so that the restored data are exactly those of the archive
        keep = {n for n in man["_names"] if n not in (MANIFEST, DB_NAME) and not n.endswith("/") and not _excluded(Path(n))}
        q65_in = man.get("q65lab", True)
        for rel in user_files(root):
            if rel.as_posix() not in keep and (q65_in or _part_of(rel) != Q65_DIR):
                try:
                    (root / rel).unlink()
                except OSError:
                    pass
        n, failed = 0, []
        with zipfile.ZipFile(archive) as z:
            for name in sorted(keep):
                target = root / Path(name)
                tmp = target.with_name(target.name + ".tmp")
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(name) as src, open(tmp, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    os.replace(tmp, target)       # Windows: fails only if another program holds the file open
                    n += 1
                except OSError:
                    failed.append(name)
                    if tmp.exists():
                        tmp.unlink()
    return {"safety": safety, "files": n, "failed": failed, "counts": man.get("counts") or {},
            "version": man.get("version", "")}


# ------------------------------------------------------------------ automatic backup (0.1.30)
# Made by EMELab itself at the end of every EME session and, when no session ends, once a week at start-up: same
# archive as «Fai il backup», without the Q65 Lab WAV files (they are big), in %APPDATA%\EMELab\backups\auto,
# the last AUTO_KEEP kept; on request also a copy in the backup folder chosen by the user (a USB stick, another disk).
AUTO_DIR = "auto"
AUTO_KEEP = 5
AUTO_DAYS = 7
_auto_lock = threading.Lock()


def auto_dir() -> Path:
    p = safety_dir() / AUTO_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def auto_settings(sets: dict | None = None) -> dict:
    """{"on": bool, "copy": bool, "last": {...} or {}} from settings.json (on by default)."""
    if sets is None:
        from emelab.settings import load_settings
        sets = load_settings()
    return {"on": sets.get("auto_backup_on", True), "copy": bool(sets.get("auto_backup_copy", False)),
            "last": sets.get("auto_backup") or {}}


def auto_due(sets: dict | None = None, now: datetime | None = None) -> bool:
    """True when automatic backups are on and the last backup (automatic or by hand) is older than AUTO_DAYS."""
    if sets is None:
        from emelab.settings import load_settings
        sets = load_settings()
    a = auto_settings(sets)
    if not a["on"]:
        return False
    now = now or datetime.now().astimezone()
    for w in (a["last"].get("when"), (sets.get("backup") or {}).get("when")):
        try:
            if w and (now - datetime.fromisoformat(w).astimezone()).days < AUTO_DAYS:
                return False
        except (TypeError, ValueError):
            continue
    return True


def _prune_auto(keep: int = AUTO_KEEP):
    fs = sorted(auto_dir().glob(f"{PREFIX}*.zip"), key=lambda p: p.name, reverse=True)
    for p in fs[keep:]:
        try:
            p.unlink()
        except OSError:
            pass


def run_auto(reason: str, db_path: Path | str | None = None) -> Path | None:
    """Make an automatic backup now (reason: «fine sessione» or «settimanale») and remember it in settings.json.
    Never raises: a failure is written in settings.json and shown in the backup panel."""
    from emelab.settings import load_settings, save_settings
    if not _auto_lock.acquire(blocking=False):            # one already running (two clicks on «Termina»)
        return None
    try:
        a = auto_settings(load_settings())
        info = {"when": datetime.now().astimezone().isoformat(timespec="seconds"), "reason": reason}
        try:
            out = create(auto_dir(), db_path, include_q65=False, note=f"automatico: {reason}")
            info.update(path=str(out), bytes=out.stat().st_size)
            _prune_auto()
            dest = load_settings().get("backup_dir")
            if a["copy"] and dest:
                try:
                    Path(dest).mkdir(parents=True, exist_ok=True)
                    shutil.copy2(out, Path(dest) / out.name)
                    info["copy"] = str(Path(dest) / out.name)
                except OSError as e:
                    info["copy_error"] = str(e)
        except Exception as e:
            out = None
            info["error"] = str(e)
        save_settings(auto_backup=info)
        return out
    finally:
        _auto_lock.release()


def start_auto(reason: str, db_path: Path | str | None = None) -> threading.Thread | None:
    """run_auto in the background, so that «Termina sessione» or the start of EMELab never wait for the zip."""
    if not auto_settings()["on"]:
        return None
    t = threading.Thread(target=run_auto, args=(reason, db_path), name="emelab-auto-backup", daemon=True)
    t.start()
    return t


_weekly_checked = False


def weekly_once():
    """Called at every run of the app, works once per start of EMELab: the weekly backup when one is due."""
    global _weekly_checked
    if _weekly_checked:
        return
    _weekly_checked = True
    try:
        if auto_due():
            start_auto("settimanale")
    except Exception:
        pass


def last_backup() -> dict | None:
    """The last backup made by the user (not a safety one): {"path", "when"} from settings.json."""
    from emelab.settings import load_settings
    b = load_settings().get("backup") or {}
    return b if b.get("when") else None


def removable_drives() -> list[str]:
    """Windows: the USB sticks and memory cards plugged in now (E:\\, F:\\…)."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        k = ctypes.windll.kernel32
        mask = k.GetLogicalDrives()
        out = []
        for i in range(26):
            if mask >> i & 1:
                d = f"{chr(65 + i)}:\\"
                if k.GetDriveTypeW(ctypes.c_wchar_p(d)) == 2:      # DRIVE_REMOVABLE
                    out.append(d)
        return out
    except Exception:
        return []


def _ps(script: str) -> str | None:
    import subprocess
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True, timeout=600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace").strip()


def pick_folder(initial: str | None = None, title: str = "EMELab") -> str | None:
    """The Windows «choose a folder» dialog; '' when cancelled, None when no dialog can be shown."""
    init = str(initial or Path.home()).replace("'", "''")
    if os.name == "nt":
        out = _ps("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; "
                  "$f=New-Object System.Windows.Forms.Form -Property @{TopMost=$true}; "
                  "$d=New-Object System.Windows.Forms.FolderBrowserDialog; "
                  f"$d.Description='{title.replace(chr(39), '')}'; $d.SelectedPath='{init}'; $d.ShowNewFolderButton=$true; "
                  "if($d.ShowDialog($f) -eq 'OK'){ $d.SelectedPath }")
        return out
    try:
        import tkinter
        from tkinter import filedialog
        r = tkinter.Tk()
        r.withdraw()
        r.attributes("-topmost", True)
        p = filedialog.askdirectory(initialdir=init, title=title)
        r.destroy()
        return p or ""
    except Exception:
        return None


def pick_archive(initial: str | None = None, title: str = "EMELab") -> str | None:
    """The Windows «Open» dialog for an EMELab .zip; '' when cancelled, None when no dialog can be shown."""
    init = str(initial or Path.home()).replace("'", "''")
    if os.name == "nt":
        return _ps("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; "
                   "$f=New-Object System.Windows.Forms.Form -Property @{TopMost=$true}; "
                   "$d=New-Object System.Windows.Forms.OpenFileDialog; $d.Filter='EMELab backup (*.zip)|*.zip'; "
                   f"$d.Title='{title.replace(chr(39), '')}'; $d.InitialDirectory='{init}'; "
                   "if($d.ShowDialog($f) -eq 'OK'){ $d.FileName }")
    try:
        import tkinter
        from tkinter import filedialog
        r = tkinter.Tk()
        r.withdraw()
        r.attributes("-topmost", True)
        p = filedialog.askopenfilename(initialdir=init, title=title, filetypes=[("EMELab backup", "*.zip")])
        r.destroy()
        return p or ""
    except Exception:
        return None


def human_bytes(n: float) -> str:
    for u in ("B", "kB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u in ("B", "kB") else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} GB"
