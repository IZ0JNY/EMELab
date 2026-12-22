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


_lock = threading.RLock()


def _read() -> dict:
    p = config_dir() / "settings.json"
    for i in range(20):                              # Windows: the file can be busy for an instant while it is replaced
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (PermissionError, OSError):
            time.sleep(0.01)
        except ValueError:                           # not JSON
            return {}
    return {}


def load_settings() -> dict:
    with _lock:
        return _read()


def save_settings(**kw) -> dict:
    """Whole or not at all: a reader never sees a half-written file (the dish asks for its limits all the time)."""
    with _lock:
        s = {**_read(), **kw}
        p = config_dir() / "settings.json"
        t = p.with_name("settings.json.tmp")
        t.write_text(json.dumps(s, indent=1), encoding="utf-8")
        for i in range(50):
            try:
                os.replace(t, p)
                break
            except PermissionError:
                if i == 49:
                    raise
                time.sleep(0.01)
    return s
