# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Picture of Venus as seen from the station at a given time: which face is turned towards us (IAU 2015 rotation,
retrograde, 243 days), the phase (terminator from the Sun direction) and the orientation in the sky (zenith up, or
celestial north up).

The surface is the Magellan radar map (no optical camera sees it through the clouds; a radio wave does — the same
surface that makes the 10GHz noise): emelab/data/venus_magellan_2k.jpg, simple cylindrical, east longitude −180…180,
made from the NASA/JPL Photojournal mosaics PIA00255 and PIA00256 (NASA/JPL, public domain). Gaps in the coverage are
filled with the mean colour. The night side is darkened but kept readable: for the radio noise both sides count the
same (the atmosphere keeps them at the same temperature)."""
from __future__ import annotations

import functools
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from . import astro, venus

MAP_FILE = Path(__file__).resolve().parent / "data" / "venus_magellan_2k.jpg"
NIGHT = 0.30

# Main features (name, latitude, east longitude −180…180) — IAU Gazetteer of Planetary Nomenclature
FEATURES = [
    ("Maxwell Montes", 65.2, 3.3), ("Ishtar Terra", 70.4, 27.5), ("Aphrodite Terra", -5.8, 104.8),
    ("Beta Regio", 25.3, -77.2), ("Alpha Regio", -22.0, 4.6), ("Atla Regio", 9.2, -160.6),
    ("Lada Terra", -60.0, 20.0), ("Phoebe Regio", -6.0, -77.0), ("Themis Regio", -37.0, -75.0),
    ("Lakshmi Planum", 68.6, -20.6), ("Ovda Regio", -2.8, 85.8), ("Thetis Regio", -11.4, 129.9),
]


@functools.lru_cache(maxsize=1)
def _surface() -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.open(MAP_FILE).convert("RGB"), dtype=np.float32) / 255.0


def geometry(dt: datetime, lat: float, lon: float, h_m: float = 0.0, up: str = "zenith") -> dict:
    dt = astro.utc(dt)
    g, sun, rr, m, tau, tt = venus.geocentric(dt)
    obs = m.T @ astro._observer_itrs(lat, lon, h_m)
    v = obs - g                                   # from Venus towards the station
    v /= np.linalg.norm(v)
    ref = m.T @ astro._enu(lat, lon)[2] if up == "zenith" else np.array([0.0, 0.0, 1.0])
    upv = ref - (ref @ v) * v
    upv /= np.linalg.norm(upv)
    right = np.cross(upv, v)
    s = sun - g
    s /= np.linalg.norm(s)
    d_days = (tt[0] - 2451545.0) + tt[1] - tau / 86400.0
    B = venus._rot_body(d_days)                   # rows: body x, y, z in ICRF

    def geo(p):
        q = B @ p
        return math.degrees(math.asin(max(-1.0, min(1.0, q[2])))), math.degrees(math.atan2(q[1], q[0]))

    return {"v": v, "right": right, "up": upv, "sun": s, "axes": B, "sub_obs": geo(v), "sub_sun": geo(s)}


def render(dt: datetime, lat: float, lon: float, h_m: float = 0.0, size: int = 520, up: str = "zenith") -> tuple:
    """RGB image (size × size, uint8) of Venus, and the screen positions of the features on the visible face and of
    the north pole."""
    gm = geometry(dt, lat, lon, h_m, up)
    surf = _surface()
    H, W, _ = surf.shape
    n = size
    pad = 1.10                                                   # room for the atmosphere glow
    c = (np.arange(n) + 0.5) / n * 2 - 1
    sx, sy = np.meshgrid(c * pad, -c * pad)
    r2 = sx ** 2 + sy ** 2
    inside = r2 < 1.0
    sz = np.sqrt(np.clip(1 - r2, 0, 1))
    P = sx[..., None] * gm["right"] + sy[..., None] * gm["up"] + sz[..., None] * gm["v"]
    q = P @ gm["axes"].T
    la = np.degrees(np.arcsin(np.clip(q[..., 2], -1, 1)))
    lo = np.degrees(np.arctan2(q[..., 1], q[..., 0]))
    col = np.clip(((lo + 180) / 360 * W).astype(int), 0, W - 1)
    row = np.clip(((90 - la) / 180 * H).astype(int), 0, H - 1)
    a = surf[row, col]
    mu0 = P @ gm["sun"]
    day = np.clip((mu0 + 0.04) / 0.08, 0, 1)                    # soft terminator (thick atmosphere)
    shade = NIGHT + (1.25 - NIGHT) * day * (0.6 + 0.4 * np.clip(mu0, 0, 1))
    limb = 0.75 + 0.25 * sz                                      # a little limb darkening
    img = a * (shade * limb)[..., None]
    out = np.zeros((n, n, 3), dtype=np.float32)
    out[inside] = img[inside]
    # atmosphere glow just outside the limb, brighter on the sunlit side
    r = np.sqrt(r2)
    ring = (r >= 1.0) & (r < pad)
    if ring.any():
        glow = np.exp(-((r - 1.0) / 0.025) ** 2)
        sun2 = np.array([gm["sun"] @ gm["right"], gm["sun"] @ gm["up"]])
        lit = 0.35 + 0.65 * np.clip((sx * sun2[0] + sy * sun2[1]) / (r + 1e-9) * 0.5 + 0.5, 0, 1)
        out[ring] = (glow[ring] * lit[ring])[:, None] * np.array([1.0, 0.82, 0.5])
    out = (np.clip(out, 0, 1) * 255).astype(np.uint8)

    def to_px(p):
        x, y = p @ gm["right"], p @ gm["up"]
        return (x / pad + 1) / 2 * n, (1 - y / pad) / 2 * n, p @ gm["v"]

    marks = []
    for name, flat, flon in FEATURES:
        p = gm["axes"].T @ np.array([math.cos(math.radians(flat)) * math.cos(math.radians(flon)),
                                     math.cos(math.radians(flat)) * math.sin(math.radians(flon)),
                                     math.sin(math.radians(flat))])
        x, y, z = to_px(p)
        if z > 0.2:
            marks.append({"name": name, "x": x, "y": y, "lit": float(p @ gm["sun"]) > 0, "lat": flat, "lon": flon})
    xp, yp, zp = to_px(gm["axes"][2])
    sun_px = to_px(gm["sun"])
    return out, {"features": marks, "north": (xp, yp, zp > 0), "sub_obs": gm["sub_obs"], "sub_sun": gm["sub_sun"],
                 "sun_dir": (sun_px[0] - n / 2, sun_px[1] - n / 2), "size": n}
