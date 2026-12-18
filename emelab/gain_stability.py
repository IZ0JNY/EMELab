# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Gain-stability test for the ♀️ EVE tab (Ivan 18/12/2026: «come facciamo a misurare millesimi con l'SDR?»).

The dish stays parked on cold sky (tracking OFF) for a long time (e.g. 1 h) while the RSP1A radiometer reads.
White noise alone would give 4343/√(B·τ) milli-dB, far below Venus; what limits a drift scan is the slow wander
of the gain. Two numbers come out:

* the Allan deviation of the readings (milli-dB) versus averaging time: it falls as 1/√τ while the noise is white and
  turns up where the gain drift starts;
* the scan floor: the record is cut into windows as long as one drift scan and each window is fitted exactly like a
  real scan (venus_scan.fit: straight baseline + beam bump at the window centre). Nothing is there, so the spread
  of the fitted Y is the error of one scan, drift included. From it: scans needed for 5σ on each target.
EMELab never moves the dish."""
from __future__ import annotations

import math

import numpy as np

from emelab import venus_scan


def to_series(readings, t0=None, t1=None) -> tuple[np.ndarray, np.ndarray]:
    """[(utc, dBFS)] → seconds from the first reading, dB (finite values only)."""
    r = [x for x in readings if (t0 is None or x[0] >= t0) and (t1 is None or x[0] <= t1)]
    if not r:
        return np.zeros(0), np.zeros(0)
    a = r[0][0]
    t = np.array([(x[0] - a).total_seconds() for x in r], float)
    d = np.array([x[1] for x in r], float)
    ok = np.isfinite(t) & np.isfinite(d)
    return t[ok], d[ok]


def ideal_mdb(bw_hz: float, tau_s: float) -> float:
    """Radiometer equation: 1σ of a power reading averaged over tau_s, in milli-dB."""
    return 1000 * 10 / math.log(10) / math.sqrt(max(bw_hz * tau_s, 1.0))


def allan(t_s: np.ndarray, db: np.ndarray, n_points: int = 24) -> list[tuple[float, float, int]]:
    """Overlapping Allan deviation of the linear power, expressed in milli-dB: [(tau_s, adev_mdb, n_pairs)].
    The readings are put on a regular grid of their median spacing first (short gaps are filled)."""
    t_s, db = np.asarray(t_s, float), np.asarray(db, float)
    if t_s.size < 8:
        return []
    dt = float(np.median(np.diff(t_s)))
    if dt <= 0:
        return []
    grid = np.arange(t_s[0], t_s[-1] + dt / 2, dt)
    p = np.interp(grid, t_s, 10 ** ((db - np.median(db)) / 10))
    n = p.size
    c = np.cumsum(np.insert(p, 0, 0.0))
    out = []
    ms = np.unique(np.round(np.logspace(0, math.log10(max(1, n // 3)), n_points)).astype(int))
    for m in ms:
        if 2 * m >= n:
            break
        avg = (c[m:] - c[:-m]) / m                      # running means of m samples
        d = avg[m:] - avg[:-m]                          # consecutive (overlapping) means
        if d.size < 2:
            continue
        av = math.sqrt(0.5 * float(np.mean(d ** 2)))
        out.append((m * dt, 1000 * 10 / math.log(10) * av, int(d.size)))
    return out


def scan_floor(t_s: np.ndarray, db: np.ndarray, win_s: float, fwhm_s: float, step_s: float | None = None) -> dict | None:
    """Fit an empty drift scan in every window of win_s (sliding by step_s, default win_s/4).
    Returns the spread of the fitted Y (the true error of one scan), the median formal error, the bias
    and the number of windows (independent ones: duration / win_s)."""
    t_s, db = np.asarray(t_s, float), np.asarray(db, float)
    if t_s.size < 24 or win_s <= 0 or t_s[-1] - t_s[0] < win_s:
        return None
    step = step_s or win_s / 4
    ys, es = [], []
    a = t_s[0]
    while a + win_s <= t_s[-1] + 1e-6:
        m = (t_s >= a) & (t_s <= a + win_s)
        f = venus_scan.fit(t_s[m], db[m], a + win_s / 2, fwhm_s)
        if f:
            ys.append(f["y_mdb"])
            es.append(f["err_mdb"])
        a += step
    if len(ys) < 2:
        return None
    ys = np.array(ys)
    indep = max(1, int((t_s[-1] - t_s[0]) // win_s))
    sd = float(np.std(ys, ddof=1))
    formal = float(np.median(es))
    return {"sigma_mdb": max(sd, formal), "spread_mdb": sd, "formal_mdb": formal, "bias_mdb": float(np.mean(ys)),
            "windows": len(ys), "independent": indep, "win_s": win_s, "fwhm_s": fwhm_s,
            "drift_factor": sd / formal if formal > 0 else float("inf")}


def drift_mdb_per_min(t_s: np.ndarray, db: np.ndarray) -> float:
    """Straight-line slope of the whole record, milli-dB per minute."""
    t_s, db = np.asarray(t_s, float), np.asarray(db, float)
    if t_s.size < 2 or t_s[-1] == t_s[0]:
        return 0.0
    return float(np.polyfit(t_s, db, 1)[0]) * 60 * 1000


def verdict(y_mdb: float, sigma_scan_mdb: float, scan_s: float, setup_s: float = venus_scan.SETUP_S,
            snr: float = 5.0) -> dict:
    """Scans and hours to reach snr on a target with expected Y, given the error of one scan."""
    n = venus_scan.scans_needed(y_mdb, sigma_scan_mdb, snr)
    hours = n * (scan_s + setup_s) / 3600
    level = "ok" if n <= 20 else ("hard" if n <= 200 else "no")
    return {"scans": n, "hours": hours, "level": level, "snr_one": y_mdb / sigma_scan_mdb if sigma_scan_mdb else 0.0}
