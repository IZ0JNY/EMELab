# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🌐 Dpol: how much the linear polarisation of a DX station is turned against ours, over the whole world.

Spatial polarisation offset (what WSJT-X shows as «Dpol», K1JT lib/astro.f90): a linearly polarised antenna seen
from the Moon has its E field turned by the parallactic angle of the Moon at that station,

    tan q = cos φ · sin Az / (sin φ · cos El − cos φ · cos Az · sin El)          (Meeus, Astronomical Algorithms, eq. 14.1
                                                                                 written with Az/El instead of H/δ)

and the Moon keeps the orientation of a linear polarisation (it only reverses the sense of a circular one), so two
stations with the same kind of antenna (both V or both H) are rotated by Dpol = q_DX − q_me (folded to −90…+90°) and
lose 10·log(cos² Dpol) dB. Dpol does not depend on the frequency: it is pure geometry. It is 0 along the great circle
through us and the point with the Moon at the zenith, and grows to 90° moving away from it, fastest near that point.

Faraday rotation in the ionosphere adds to Dpol and goes as 1/f² (ITU-R P.531-15 §4.1):

    Ω = 2.36·10⁴ · B∥ · N_T / f²   (rad; B∥ in T along the ray, N_T slant electron content in el/m², f in Hz)

At 144 MHz that is several half-turns, at 432 MHz tens of degrees; at 10 GHz and up it is a fraction of a degree,
too small to matter (below 0.01 dB of loss). It is estimated here with a dipole geomagnetic field and a rough
day/night ionosphere (an assumption, shown in orange) only to show the order of magnitude per band."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import astro

R_E_KM = 6371.2
H_IONO_KM = 350.0                      # thin-shell height of the ionosphere (ionospheric pierce point)
B0_T = 3.0e-5                          # dipole field at the geomagnetic equator, Earth surface
GEOMAG_POLE = (80.8, -72.7)            # north geomagnetic pole (IGRF-14 dipole, epoch 2025)
FARADAY_K = 2.36e4                     # e³/(8π²ε₀m²c), SI (ITU-R P.531 §4.1)
FARADAY_BANDS_MHZ = (144.0, 432.0, 1296.0, 10368.0, 24048.0, 47088.0, 76032.0, 134928.0)
# limits of the colour scale (|Dpol|, °) and polarisation loss they mean: 30° → 1.2 dB, 60° → 6 dB
GOOD_DEG, BAD_DEG = 30.0, 60.0


def fold(d):
    """Any angle difference folded to −90…+90° (a linear polarisation has a 180° period). Works on arrays."""
    d = (np.asarray(d, float) + 720.0) % 180.0
    d = np.where(d > 90.0, d - 180.0, d)
    return float(d) if d.ndim == 0 else d


def loss_db(dpol_deg):
    """Polarisation loss of two linear antennas turned by Dpol (cross-polar floor 30 dB). Works on arrays."""
    c2 = np.cos(np.radians(np.asarray(dpol_deg, float))) ** 2
    v = -10.0 * np.log10(np.maximum(c2, 1e-3))
    return float(v) if v.ndim == 0 else v


def _unit(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def moon_itrs(t: datetime) -> np.ndarray:
    """Geocentric position of the Moon in the Earth-fixed frame (km)."""
    moon, _, m = astro._geo_vectors(astro.utc(t))
    return m @ moon


def sublunar(t: datetime) -> tuple[float, float]:
    """Point of the Earth with the Moon at the zenith (geocentric latitude, longitude)."""
    v = moon_itrs(t)
    return math.degrees(math.asin(v[2] / np.linalg.norm(v))), math.degrees(math.atan2(v[1], v[0]))


def moon_azel_pa(t: datetime, lat, lon):
    """Moon azimuth, geometric elevation and parallactic (polarisation) angle for one or many places (arrays of
    lat/lon in degrees, height 0). Topocentric, WGS84."""
    import erfa
    lat = np.asarray(lat, float)
    lon = np.asarray(lon, float)
    la, lo = np.radians(lat), np.radians(lon)
    obs = np.asarray(erfa.gd2gc(1, lo, la, np.zeros_like(la))) / 1000.0           # (..., 3) km
    v = moon_itrs(t) - obs
    e = np.stack([-np.sin(lo), np.cos(lo), np.zeros_like(lo)], axis=-1)
    n = np.stack([-np.sin(la) * np.cos(lo), -np.sin(la) * np.sin(lo), np.cos(la)], axis=-1)
    u = np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)
    ve, vn, vu = (np.sum(v * b, axis=-1) for b in (e, n, u))
    r = np.sqrt(ve ** 2 + vn ** 2 + vu ** 2)
    el = np.arcsin(vu / r)
    az = np.arctan2(ve, vn)
    # same expression as dx.pol_angle (WSJT-X astro.f90)
    xx = np.sin(la) * np.cos(el) - np.cos(la) * np.cos(az) * np.sin(el)
    yy = np.cos(la) * np.sin(az)
    pa = np.degrees(np.arctan2(yy, xx))
    return np.degrees(az) % 360.0, np.degrees(el), pa


def world(t: datetime, me: tuple[float, float], step_deg: float = 0.5) -> dict:
    """Dpol against `me` on a world grid at time t: lon/lat axes, Moon elevation and Dpol (NaN where the Moon is
    below the horizon), plus our own Moon position and the sub-lunar point."""
    lons = np.arange(-180.0 + step_deg / 2, 180.0, step_deg)
    lats = np.arange(-90.0 + step_deg / 2, 90.0, step_deg)
    LO, LA = np.meshgrid(lons, lats)
    _, el, pa = moon_azel_pa(t, LA, LO)
    az0, el0, pa0 = moon_azel_pa(t, np.array([me[0]]), np.array([me[1]]))
    d = fold(pa - pa0[0])
    d = np.where(el > 0, d, np.nan)
    return {"lon": lons, "lat": lats, "el": el, "dpol": d, "me_az": float(az0[0]), "me_el": float(el0[0]),
            "me_el_radio": float(el0[0]) + (astro.radio_refraction_deg(float(el0[0])) if el0[0] > -1 else 0.0),
            "me_pa": float(pa0[0]), "sub": sublunar(t), "t": astro.utc(t)}


def horizon_line(t: datetime, n: int = 361) -> tuple[np.ndarray, np.ndarray]:
    """The line on the Earth where the Moon is on the horizon (small circle 90° − parallax from the sub-lunar point),
    as lon/lat arrays broken (NaN) where it wraps at ±180°."""
    v = moon_itrs(t)
    d = np.linalg.norm(v)
    sub = v / d
    ang = math.pi / 2 - math.asin(R_E_KM / d)                                      # parallax: a bit less than 90°
    a = np.cross(sub, [0.0, 0.0, 1.0])
    if np.linalg.norm(a) < 1e-9:
        a = np.array([1.0, 0.0, 0.0])
    a /= np.linalg.norm(a)
    b = np.cross(sub, a)
    th = np.linspace(0, 2 * math.pi, n)
    p = (math.cos(ang) * sub[None, :] + math.sin(ang) * (np.cos(th)[:, None] * a + np.sin(th)[:, None] * b))
    lat = np.degrees(np.arcsin(np.clip(p[:, 2], -1, 1)))
    lon = np.degrees(np.arctan2(p[:, 1], p[:, 0]))
    out_lo, out_la = [lon[0]], [lat[0]]
    for i in range(1, n):
        if abs(lon[i] - lon[i - 1]) > 180:
            out_lo.append(np.nan)
            out_la.append(np.nan)
        out_lo.append(lon[i])
        out_la.append(lat[i])
    return np.array(out_lo), np.array(out_la)


def at(t: datetime, me: tuple[float, float], others: list[tuple[float, float]]) -> list[dict]:
    """Dpol, loss and Moon elevations for a list of DX places at time t."""
    if not others:
        return []
    locs = np.array([me] + list(others), float)
    _, el, pa = moon_azel_pa(t, locs[:, 0], locs[:, 1])
    out = []
    for i in range(1, len(locs)):
        d = fold(pa[i] - pa[0])
        out.append({"dpol": d, "loss_db": loss_db(d), "el_me": float(el[0]), "el_dx": float(el[i]),
                    "common": bool(el[0] > 0 and el[i] > 0)})
    return out


def series(me: tuple[float, float], others: list[tuple[float, float]], start: datetime, hours: float = 24.0,
           step_min: float = 10.0) -> dict:
    """Dpol over time for many DX places (NaN when the Moon is not up at both ends): times, my elevation, and per DX
    Dpol and its elevation."""
    times = [astro.utc(start) + timedelta(minutes=step_min * i) for i in range(int(hours * 60 / step_min) + 1)]
    locs = np.array([me] + list(others), float)
    el_me, dp, el_dx = [], [], []
    for t in times:
        _, el, pa = moon_azel_pa(t, locs[:, 0], locs[:, 1])
        el_me.append(el[0])
        d = fold(pa[1:] - pa[0]) if len(locs) > 1 else np.zeros(0)
        d = np.atleast_1d(d)
        d = np.where((el[1:] > 0) & (el[0] > 0), d, np.nan)
        dp.append(d)
        el_dx.append(el[1:])
    return {"t": times, "el_me": np.array(el_me), "dpol": np.array(dp).reshape(len(times), -1),
            "el_dx": np.array(el_dx).reshape(len(times), -1)}


def pass_times(me: tuple[float, float], start: datetime, hours: float = 30.0, step_min: float = 15.0,
               min_el: float = 0.0) -> list[datetime]:
    """Times (every step) of our next Moon pass: from now if the Moon is up, else from the next rise, to the set."""
    s = series(me, [], start, hours, step_min)
    up = s["el_me"] > min_el
    out = []
    for t, u in zip(s["t"], up):
        if u:
            out.append(t)
        elif out:
            break
    return out


def pass_around(me: tuple[float, float], t: datetime, step_min: float = 10.0) -> list[datetime]:
    """Times (every step) of our Moon pass that holds t, or of the next one when the Moon is down at t."""
    t = astro.utc(t)
    s = series(me, [], t - timedelta(hours=16), 46.0, step_min)
    up = s["el_me"] > 0
    k = min(range(len(s["t"])), key=lambda i: abs((s["t"][i] - t).total_seconds()))
    if not up[k]:
        nxt = [i for i in range(k, len(up)) if up[i]]
        if not nxt:
            return []
        k = nxt[0]
    a = k
    while a > 0 and up[a - 1]:
        a -= 1
    b = k
    while b < len(up) - 1 and up[b + 1]:
        b += 1
    return s["t"][a:b + 1]


# ------------------------------------------------------------------ Faraday rotation (order of magnitude)
def _dipole_b(p_km: np.ndarray) -> np.ndarray:
    """Geomagnetic dipole field (T) at an Earth-fixed position (km)."""
    r = np.linalg.norm(p_km)
    rh = p_km / r
    m = -_unit(*GEOMAG_POLE)                                  # the dipole points to the south geomagnetic pole
    return B0_T * (R_E_KM / r) ** 3 * (3 * np.dot(m, rh) * rh - m)


def vtec_tecu(sun_el_deg: float) -> float:
    """Rough vertical electron content (TECU = 10¹⁶ el/m²): about 5 at night and up to 35 with the Sun high, a
    middle-of-the-cycle mid-latitude ionosphere. An assumption: the real value changes with the solar cycle, season
    and magnetic storms (it can double)."""
    return 5.0 + 30.0 * max(math.sin(math.radians(sun_el_deg)), 0.0) ** 0.8


def faraday_one_way(t: datetime, lat: float, lon: float, f_mhz: float, vtec: float | None = None) -> dict:
    """One-way Faraday rotation (°) on the path to the Moon from one station at time t, and what it is made of."""
    import erfa
    s = astro.sky(t, lat, lon)
    el = max(s.moon.el, 3.0)
    obs = np.asarray(erfa.gd2gc(1, math.radians(lon), math.radians(lat), 0.0)) / 1000.0
    k = moon_itrs(t) - obs
    k /= np.linalg.norm(k)
    # ionospheric pierce point: where the ray crosses the sphere of radius R + h
    b = 2 * np.dot(obs, k)
    c = np.dot(obs, obs) - (R_E_KM + H_IONO_KM) ** 2
    ipp = obs + k * (-b + math.sqrt(b * b - 4 * c)) / 2
    bpar = float(np.dot(_dipole_b(ipp), k))
    mapf = 1 / math.sqrt(1 - (R_E_KM * math.cos(math.radians(el)) / (R_E_KM + H_IONO_KM)) ** 2)
    v = vtec_tecu(s.sun.el) if vtec is None else vtec
    stec = v * mapf * 1e16
    om = FARADAY_K * bpar * stec / (f_mhz * 1e6) ** 2
    return {"deg": math.degrees(om), "b_par_t": bpar, "vtec": v, "stec_tecu": stec / 1e16, "el": s.moon.el}


def faraday_table(t: datetime, me: tuple[float, float], f_mhz: float | None = None) -> list[dict]:
    """|Ω| one way from our station per band, and the worst sum for a path with a DX station on a similar
    ionosphere (both ends turn the same way in the worst case): the order of magnitude per band."""
    base = faraday_one_way(t, me[0], me[1], 1000.0)
    bands = list(FARADAY_BANDS_MHZ)
    if f_mhz and all(abs(f_mhz - b) > 1 for b in bands):
        bands = sorted(bands + [f_mhz])
    out = []
    for fb in bands:
        one = abs(base["deg"]) * (1000.0 / fb) ** 2
        tot = 2 * one
        out.append({"f_mhz": fb, "one_way_deg": one, "path_deg": tot, "path_mod180": tot % 180.0,
                    "loss_db": loss_db(min(tot, 90.0)) if tot < 90 else None, "current": bool(f_mhz and abs(fb - f_mhz) < 1)})
    return out


# ------------------------------------------------------------------ frequency in use
def real_freq(dial_hz: int | float | None, trvs: list[dict], setup_ghz: float) -> tuple[float, str, str | None]:
    """The real (RF) frequency in MHz for the Dpol tab and where it comes from:
    WSJT-X on an RF band (its own transverter offset) → that; WSJT-X on a transverter IF (144 MHz) → IF + the LO of
    the transverter of the setup's band (all of them have the same IF, so the setup in use tells which one is on);
    WSJT-X off → the setup in use. Returns (MHz, source «wsjtx» / «wsjtx_if» / «setup», transverter name)."""
    from . import stations
    if dial_hz:
        mhz = float(dial_hz) / 1e6
        if stations.band_of(mhz):
            return mhz, "wsjtx", None
        on_if = [x for x in trvs if x.get("on", True)
                 and float(x["if_mhz"]) <= mhz <= float(x["if_mhz"]) + 2.0]
        if on_if:
            trv = min(on_if, key=lambda x: abs(float(x["rf_mhz"]) - setup_ghz * 1000.0))
            return mhz + float(trv["rf_mhz"]) - float(trv["if_mhz"]), "wsjtx_if", trv.get("name")
    return setup_ghz * 1000.0, "setup", None


# ------------------------------------------------------------------ land mask for the map
@lru_cache(maxsize=4)
def land_mask(width: int, height: int) -> np.ndarray:
    """Boolean image (height × width, row 0 = north) of the land of Natural Earth 110 m (public domain)."""
    from PIL import Image, ImageDraw
    p = Path(__file__).resolve().parent / "data" / "ne_110m_land.json"
    img = Image.new("L", (width, height), 0)
    if p.exists():
        dr = ImageDraw.Draw(img)
        for poly in json.loads(p.read_text())["polygons"]:
            xy = [((x + 180.0) / 360.0 * width, (90.0 - y) / 180.0 * height) for x, y in poly]
            if len(xy) > 2:
                dr.polygon(xy, fill=255)
    return np.asarray(img) > 127


@lru_cache(maxsize=1)
def coastlines() -> tuple[list, list]:
    """Coast outline as lon/lat lists broken by None (for a plotly line)."""
    p = Path(__file__).resolve().parent / "data" / "ne_110m_land.json"
    xs, ys = [], []
    if p.exists():
        for poly in json.loads(p.read_text())["polygons"]:
            for x, y in poly:
                xs.append(x)
                ys.append(y)
            xs.append(None)
            ys.append(None)
    return xs, ys
