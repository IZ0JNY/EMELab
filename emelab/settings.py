# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""EMELab's own settings folder (Windows: %APPDATA%\\EMELab, Linux: ~/.config/EMELab, or EMELAB_CONFIG):
settings.json and the measurement database. Nothing here is ever uploaded."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path


def config_dir() -> Path:
    base = os.environ.get("APPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    p = Path(os.environ.get("EMELAB_CONFIG", Path(base or Path.home()) / "EMELab"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_settings() -> dict:
    try:
        return json.loads((config_dir() / "settings.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


_lock = threading.RLock()


def save_settings(**kw) -> dict:
    """Several windows save at the same time: one at a time, and nobody ever reads a half-written file."""
    with _lock:
        s = {**load_settings(), **kw}
        path = config_dir() / "settings.json"
        tmp = path.with_name("settings.json.tmp")
        tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
        for i in range(20):
            try:
                os.replace(tmp, path)
                return s
            except PermissionError:                      # Windows: somebody is reading it just now
                time.sleep(0.02)
        path.write_text(json.dumps(s, indent=1), encoding="utf-8")
        return s
