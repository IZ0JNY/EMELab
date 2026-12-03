# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Doppler correction modes for CW on EME, with the same formulas as WSJT-X (widgets/astro.cpp, Astro::astroUpdate).

D0 = Doppler of one's own echo, D = Doppler of the path me → Moon → correspondent (both in Hz at the RF frequency).
Correction added to the dial frequency: RX (what I listen to) and TX (what I transmit)."""
from __future__ import annotations

MODES = ("None", "Full", "CFOM", "OwnEcho", "OnDxEcho", "CallDx")
LABELS = {"None": "Nessuna", "Full": "Full sul DX", "CFOM": "CFOM", "OwnEcho": "Own Echo", "OnDxEcho": "On DX Echo",
          "CallDx": "Call DX"}
WHEN = {"None": "il corrispondente fa tutto lui (Full)",
        "Full": "lui non corregge niente",
        "CFOM": "lui usa CFOM (il caso normale in 10GHz)",
        "OwnEcho": "sentire il proprio eco sulla frequenza",
        "OnDxEcho": "lui usa Own Echo: ti sente dove sente il suo eco",
        "CallDx": "chiamare chi ascolta in Own Echo sulla sua frequenza"}
# what the correspondent does → what I choose
PARTNER = {"CFOM": "CFOM", "None": "Full", "OwnEcho": "OnDxEcho", "?": "CFOM"}
PARTNER_LABELS = {"CFOM": "CFOM", "None": "Nessuna", "OwnEcho": "Proprio eco", "?": "Non so"}


def corrections(mode: str, d0: float, d: float | None = None) -> tuple[float, float]:
    """(RX, TX) corrections in Hz for a mode; d (to the correspondent) defaults to d0 when unknown."""
    d = d0 if d is None else d
    if mode == "Full":
        return d, -d
    if mode == "CFOM":
        return d0 / 2, -d0 / 2
    if mode == "OwnEcho":
        return d0, 0.0
    if mode == "OnDxEcho":
        return d, 2 * (d - d0 / 2) - d                  # = d − d0, written as in WSJT-X
    if mode == "CallDx":
        return 0.0, -d0
    return 0.0, 0.0


def own_echo_offset(mode: str, d0: float, d: float | None = None) -> float:
    """Where my own echo lands relative to my RX frequency (Hz): 0 = exactly on the pitch."""
    rx, tx = corrections(mode, d0, d)
    return tx + d0 - rx
