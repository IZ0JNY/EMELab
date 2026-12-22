# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""New WSJT-X version notice: when EMELab opens, it compares the WSJT-X installed on this PC with the newest one on
github.com/WSJTX/wsjtx, betas included, and says so with the link to the Windows installer. EMELab downloads and
installs nothing.

The question to GitHub is asked once per EMELab start, in a thread: the app never waits for it, and any network
problem is silent. Set EMELAB_NO_UPDATE_CHECK=1 to switch the check off (as for updates.py).
The installed version is the one WSJT-X says in its UDP heartbeat or, when it is closed, the one in the Windows
«installed programs» list. If neither is known there is no notice.
"""
from __future__ import annotations

import os
import re
import threading

API_URL = "https://api.github.com/repos/WSJTX/wsjtx/releases?per_page=30"
_DOWNLOADS = "https://github.com/WSJTX/wsjtx/releases/download/"

_STAGE = {"devel": 0, "alpha": 1, "beta": 2, "rc": 3}
_FINAL = 9


def version_key(v: str | None) -> tuple | None:
    """'v3.3.0-beta13' → ((3, 3, 0, 0), 2, 13): beta8 < beta13 < rc1 < final version. None if it is not a version."""
    m = re.fullmatch(r"\s*v?(\d+(?:\.\d+){1,3})(?:-(devel|alpha|beta|rc)\.?(\d*))?\s*", v or "", re.I)
    if not m:
        return None
    nums = tuple(int(x) for x in m.group(1).split("."))
    stage = _STAGE[m.group(2).lower()] if m.group(2) else _FINAL
    return nums + (0,) * (4 - len(nums)), stage, int(m.group(3) or 0)


def newest(releases) -> dict | None:
    """{'version', 'url'} of the highest version with a 64-bit Windows installer, from the GitHub list of releases."""
    best = None
    for r in releases if isinstance(releases, list) else []:
        key = version_key(r.get("tag_name"))
        if key is None or r.get("draft"):
            continue
        url = next((a["browser_download_url"] for a in r.get("assets") or []
                    if str(a.get("browser_download_url", "")).startswith(_DOWNLOADS)
                    and a["browser_download_url"].lower().endswith("win64.exe")), None)
        if url and (best is None or key > best[0]):
            best = key, {"version": r["tag_name"].strip().lstrip("v"), "url": url}
    return best[1] if best else None


def installed() -> str | None:
    """WSJT-X version in the Windows «installed programs» list (registry, read only); the highest if there are more."""
    try:
        import winreg
    except ImportError:                            # not Windows
        return None
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    found = []
    for hive, path in ((winreg.HKEY_LOCAL_MACHINE, base),
                       (winreg.HKEY_LOCAL_MACHINE, base.replace("SOFTWARE", r"SOFTWARE\WOW6432Node", 1)),
                       (winreg.HKEY_CURRENT_USER, base)):
        try:
            k = winreg.OpenKey(hive, path)
            names = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        except OSError:
            continue
        for name in names:
            try:
                sk = winreg.OpenKey(k, name)
                label = f"{name} {winreg.QueryValueEx(sk, 'DisplayName')[0]}".lower()
                ver = str(winreg.QueryValueEx(sk, "DisplayVersion")[0])
            except OSError:
                continue
            if re.search(r"wsjt-?x", label) and "improved" not in label and version_key(ver):
                found.append(ver)
    return max(found, key=version_key, default=None)


_state: dict = {"started": False, "done": False, "latest": None, "installed": None}


def _run():
    try:
        from .lna_market import _get_json
        _state["installed"] = installed()
        _state["latest"] = newest(_get_json(API_URL, 8.0))
    except Exception:
        pass
    finally:
        _state["done"] = True


def start():
    """Asks GitHub in a thread, once per EMELab start."""
    if _state["started"] or os.environ.get("EMELAB_NO_UPDATE_CHECK"):
        return
    _state["started"] = True
    threading.Thread(target=_run, daemon=True, name="emelab-wsjtx-update").start()


def pending() -> bool:
    return _state["started"] and not _state["done"]


def notice(heartbeat: str | None = None) -> dict | None:
    """{'version', 'url', 'installed'} when a newer WSJT-X exists, else None. heartbeat: version said by WSJT-X."""
    cur = heartbeat if version_key(heartbeat) else _state["installed"]
    new = _state["latest"]
    if not new or version_key(cur) is None or version_key(new["version"]) <= version_key(cur):
        return None
    return dict(new, installed=cur.strip().lstrip("v"))
