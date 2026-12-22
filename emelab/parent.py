# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The EMELab server never outlives its window: a server left alone would keep the COM port of the dish controller and
the next start would find it busy (Ivan, 22/12/2026). When the program that opened the window is gone, whatever the
reason, the dish is stopped, the port is given back and the server ends."""
from __future__ import annotations

import os
import threading
import time

_started = False


def _wait_gone(pid: int) -> None:
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)                    # SYNCHRONIZE
        if h:
            k.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF)
        return
    while True:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(0.5)


def _end(pid: int) -> None:
    _wait_gone(pid)
    t = threading.Thread(target=_release, daemon=True)               # a link that does not answer must not hold us here
    t.start()
    t.join(6)
    os._exit(0)


def _release() -> None:
    try:
        from emelab import dish
        if dish._one is not None and dish._one.open:
            dish._one.disconnect()                                   # with a STOP first, if something moves
    except Exception:                                                # noqa: BLE001 - the server ends anyway
        pass
    try:
        from emelab import sdrconnect
        sdrconnect.stop(3.0)                                         # SDRconnect gets its IQ stream back
    except Exception:                                                # noqa: BLE001
        pass


def watch() -> None:
    """Once per server, from the first page."""
    global _started
    pid = os.environ.get("EMELAB_PARENT", "")
    if _started or not pid.isdigit():
        return
    _started = True
    threading.Thread(target=_end, args=(int(pid),), name="ParentWatch", daemon=True).start()
