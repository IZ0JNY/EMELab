# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The COM port of the dish controller belongs to the dish only: nanoHam, Radio and GPSDO never open it. (22/12/2026: the
24GHz nanoHam board had been given the controller's port and kept it open, so the dish could not connect.)"""
from __future__ import annotations

import contextlib
import csv
import io
import subprocess
import sys

RESERVED = "porta riservata al Controller della parabola"
_saved = ""                # the port that answered as the dish controller (settings «dish_port»)
_trying = ""               # the port the dish is being connected to right now

# programs that can hold a serial port on an EME PC: start of the process name → name shown
PROGRAMS = {"driverdish": "DriverDish", "controllerdish": "ControllerDishTool", "nanoham": "nanoHam Console",
            "wsjtx": "WSJT-X", "rigctld": "rigctld", "sdrconsole": "SDR Console", "sdr console": "SDR Console",
            "hdsdr": "HDSDR", "log4om": "Log4OM", "putty": "PuTTY", "arduino": "Arduino IDE", "omnirig": "OmniRig",
            "ham radio deluxe": "Ham Radio Deluxe", "hamradiodeluxe": "Ham Radio Deluxe", "jtdx": "JTDX"}


def _key(port) -> str:
    return str(port or "").strip().upper()


def set_dish(port: str = ""):
    global _saved
    _saved = _key(port)


def is_dish(port) -> bool:
    k = _key(port)
    return bool(k) and k in (_saved, _trying)


@contextlib.contextmanager
def dish_claims(port: str):
    """While the dish connects: the other tabs of EMELab let go of this port and stay away from it."""
    global _trying
    _trying = _key(port)
    try:
        if _trying:
            from emelab import nanoham
            nanoham.release_port(port)
        yield
    finally:
        _trying = ""


def running_programs(listing: str | None = None) -> list[str]:
    """Known programs open now that may hold a COM port (Windows; [] elsewhere or if the list cannot be read)."""
    if listing is None:
        if sys.platform != "win32":
            return []
        try:
            listing = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, timeout=5, errors="replace",
                                     text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    names = [r[0].lower() for r in csv.reader(io.StringIO(listing)) if r]
    return list(dict.fromkeys(v for k, v in PROGRAMS.items() if any(n.startswith(k) for n in names)))
