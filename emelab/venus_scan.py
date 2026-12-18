# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Drift scans of Venus for the ♀️ EVE tab (Ivan 18/12/2026: the Venus Noise measurement in its own tab).

The dish is parked (tracking OFF) where Venus WILL be at the time tc; the Earth turns and Venus crosses the beam,
peaking at tc. The radiometer (RSP1A in SDRconnect, emelab/sdrconnect.py) keeps reading. Each scan is fitted with a
straight baseline plus the beam shape (a Gaussian of known width centred at tc, from the ephemeris): the height of the
Gaussian over the baseline is Venus. A slow gain drift goes into the baseline; many scans are averaged.
EMELab never moves the dish: it says where to park it and when; Ivan moves it."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from emelab import astro, venus

LEAD_BEAMS = 2.0          # the scan starts and ends 2 beam crossings from the peak: 4 crossings recorded
SETUP_S = 90.0            # time to park the dish before the scan starts


def venus_pos(lat: float, lon: float, h_m: float = 0.0):
    """Position function (UTC → az, radio elevation) of Venus for plan()."""
    def pos(dt):
        v = venus.now(dt, lat, lon, h_m)
        return v.az, v.el_radio
    return pos


def sky_rate_deg_s(dt: datetime, pos, step_s: float = 60.0) -> float:
    """Angular speed of a target across a fixed (az/el) beam, deg/s; pos(dt) → (az, el)."""
    u = []
    for t in (dt, dt + timedelta(seconds=step_s)):
        az, el = pos(t)
        u.append(np.array([math.cos(math.radians(el)) * math.sin(math.radians(az)),
                           math.cos(math.radians(el)) * math.cos(math.radians(az)), math.sin(math.radians(el))]))
    return math.degrees(math.acos(float(np.clip(u[0] @ u[1], -1, 1)))) / step_s


def effective_fwhm_deg(hpbw_deg: float, size_deg: float = 0.0, disk: bool = False) -> float:
    """Width of the drift-scan bump: the beam widened by the source (a uniform disk counts as a Gaussian of 0.589 d)."""
    s = size_deg * (0.589 if disk else 1.0)
    return math.hypot(hpbw_deg, s)


@dataclass
class Plan:
    tc: datetime              # Venus at the centre of the beam
    t0: datetime              # recording starts
    t1: datetime              # recording ends
    az: float                 # where to park the dish (Venus at tc, with radio refraction)
    el: float
    fwhm_s: float             # time to cross the half-power beam
    rate_deg_s: float


def plan(now: datetime, lat: float, lon: float, h_m: float, hpbw_deg: float,
         setup_s: float = SETUP_S, lead_beams: float = LEAD_BEAMS, pos=None) -> Plan:
    """hpbw_deg: the width of the bump (beam, widened for an extended source); pos: position function, Venus
    when None."""
    pos = pos or venus_pos(lat, lon, h_m)
    now = astro.utc(now)
    rate = sky_rate_deg_s(now, pos)
    fwhm = hpbw_deg / max(rate, 1e-6)
    t0 = now + timedelta(seconds=setup_s)
    tc = t0 + timedelta(seconds=lead_beams * fwhm)
    az, el = pos(tc)
    return Plan(tc, t0, tc + timedelta(seconds=lead_beams * fwhm), az, el, fwhm, rate)


def fit(t_s: np.ndarray, db: np.ndarray, tc_s: float, fwhm_s: float) -> dict | None:
    """Baseline a + b·t plus A·beam(t) on the linear power; returns A as a Y (milli-dB over the baseline at tc),
    its 1σ error from the residuals, the SNR and the fitted curve (dB)."""
    t_s, db = np.asarray(t_s, float), np.asarray(db, float)
    ok = np.isfinite(t_s) & np.isfinite(db)
    t_s, db = t_s[ok], db[ok]
    if t_s.size < 12 or fwhm_s <= 0:
        return None
    p = 10 ** ((db - np.median(db)) / 10)
    x = (t_s - tc_s) / fwhm_s
    g = np.exp(-4 * math.log(2) * x ** 2)
    M = np.column_stack([np.ones_like(x), x, g])
    coef, *_ = np.linalg.lstsq(M, p, rcond=None)
    res = p - M @ coef
    dof = max(1, t_s.size - 3)
    s2 = float(res @ res) / dof
    cov = s2 * np.linalg.inv(M.T @ M)
    a, b, A = (float(c) for c in coef)
    eA = math.sqrt(max(cov[2, 2], 0.0))
    if a <= 0:
        return None
    y = 10 * math.log10(max(1e-12, 1 + A / a)) * 1000
    ey = 10 / math.log(10) * eA / a * 1000
    curve = 10 * np.log10(np.clip(M @ coef, 1e-12, None)) + np.median(db)
    return {"y_mdb": y, "err_mdb": ey, "snr": y / ey if ey > 0 else float("inf"), "n": int(t_s.size),
            "rms_mdb": 10 / math.log(10) * math.sqrt(s2) / a * 1000, "curve": curve, "x": x}


def combine(scans: list[dict]) -> dict | None:
    """Weighted mean of the scans' Y (1/σ² weights)."""
    s = [x for x in scans if x.get("err_mdb", 0) > 0]
    if not s:
        return None
    w = np.array([1 / x["err_mdb"] ** 2 for x in s])
    y = np.array([x["y_mdb"] for x in s])
    m = float(np.sum(w * y) / np.sum(w))
    e = float(1 / math.sqrt(np.sum(w)))
    return {"y_mdb": m, "err_mdb": e, "snr": m / e, "n": len(s)}


def scans_needed(y_mdb: float, err_one_mdb: float, snr: float = 5.0) -> int:
    """Scans of this quality to reach the SNR on the expected Y."""
    if y_mdb <= 0 or err_one_mdb <= 0:
        return 0
    return max(1, math.ceil((snr * err_one_mdb / y_mdb) ** 2))
