# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""COM ports shared by the tabs of EMELab. The user chooses every port freely (Ivan, 22/12/2026); if the dish connects on
a port another tab is using, that tab lets go of it and keeps away while the dish is connected; everything else goes on.
(The 24GHz nanoHam board was set to the controller's port and kept it open, so the dish could not connect.)"""
from __future__ import annotations

import csv
import io
import subprocess
import sys

RESERVED = "porta in uso dal Controller della parabola (scheda Tracking)"
_dish = ""                 # the port the dish is connecting or connected to ("" = none)

# programs that can hold a serial port on an EME PC: start of the process name → name shown
PROGRAMS = {"driverdish": "DriverDish", "controllerdish": "ControllerDishTool", "nanoham": "nanoHam Console",
            "wsjtx": "WSJT-X", "rigctld": "rigctld", "sdrconsole": "SDR Console", "sdr console": "SDR Console",
            "hdsdr": "HDSDR", "log4om": "Log4OM", "putty": "PuTTY", "arduino": "Arduino IDE", "omnirig": "OmniRig",
            "ham radio deluxe": "Ham Radio Deluxe", "hamradiodeluxe": "Ham Radio Deluxe", "jtdx": "JTDX"}


def _key(port) -> str:
    return str(port or "").strip().upper()


def is_dish(port) -> bool:
    return bool(_dish) and _key(port) == _dish


def dish_takes(port: str) -> str:
    """The dish connects on this port: the other tabs let go of it. Returns who had it («nanoHam 24GHz»), or ""."""
    global _dish
    _dish = _key(port)
    if not _dish:
        return ""
    from emelab import nanoham
    return nanoham.release_port(port)


def dish_leaves():
    global _dish
    _dish = ""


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
