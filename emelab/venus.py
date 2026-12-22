# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""♀ Venus for the EVE / Venus Noise (VN) tab: where Venus is, how far, how big, which face it shows, and how much
thermal noise a dish collects from it.

Ephemeris from ERFA (IAU SOFA): Venus by eraPlan94 (heliocentric, ~1″ in this century), Earth by eraEpv00, one
light-time iteration; topocentric az/el like emelab/astro.py. Venus rotation from the IAU WGCCRE 2015 model
(pole α0 272.76°, δ0 67.16°, W = 160.20° − 1.4813688°/day: retrograde, 243 days).

Radio Venus is a thermal source whose disc-averaged brightness temperature depends on frequency and NOT on the phase:
the CO₂ atmosphere keeps the night side as hot as the day side. Flux therefore grows as 1/distance², and is largest at
the inferior conjunction (≈ 0.27 AU, disc ≈ 1′), when Venus is also closest to the Sun in the sky."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from emelab import astro

R_VENUS_KM = 6051.8                 # IAU mean radius (solid surface); the radio disc is within ~1 % of it
AU_KM = astro.AU_KM
C_KM_S = astro.C_KM_S
POLE_RA, POLE_DEC = 272.76, 67.16   # IAU 2015 (deg, ICRF)
W0, WDOT = 160.20, -1.4813688       # prime meridian (deg) and rate (deg/day): negative = retrograde

# Disc-averaged brightness temperature (K) per band. Measured: VLA Perley & Butler (8.5–43 GHz), Steffes et al.,
# CLASS (Dahal et al. 2023, 38.8 and 93.7 GHz). 76 and 134 GHz are interpolated between CLASS points → assumed.
VENUS_TB = {10: 625.0, 24: 495.0, 47: 405.0, 76: 370.0, 134: 330.0}
VENUS_TB_ASSUMED = {76, 134}
VENUS_TB_SOURCE = "VLA (Perley & Butler), Steffes et al., CLASS (Dahal et al. 2023)"


def tb(f_ghz: float) -> float:
    """Disc brightness temperature at f, log-interpolated between the table points."""
    ks = sorted(VENUS_TB)
    x = math.log(max(min(f_ghz, ks[-1]), ks[0]))
    for a, b in zip(ks, ks[1:]):
        if f_ghz <= b:
            t = (x - math.log(a)) / (math.log(b) - math.log(a))
            return VENUS_TB[a] + t * (VENUS_TB[b] - VENUS_TB[a])
    return VENUS_TB[ks[-1]]


def _rot_body(d_days: float) -> np.ndarray:
    """ICRF → Venus body-fixed (x to the prime meridian, z to the north pole)."""
    a, dlt, w = (math.radians(v) for v in (POLE_RA, POLE_DEC, W0 + WDOT * d_days))

    def rz(t):
        c, s = math.cos(t), math.sin(t)
        return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]])

    def rx(t):
        c, s = math.cos(t), math.sin(t)
        return np.array([[1.0, 0, 0], [0, c, s], [0, -s, c]])

    return rz(w) @ rx(math.pi / 2 - dlt) @ rz(math.pi / 2 + a)


def _helio(tt1: float, tt2: float):
    """Heliocentric ICRF position (km) and velocity (km/s) of Venus and of the Earth at TT."""
    import erfa
    pv_v = erfa.plan94(tt1, tt2, 2)
    pvh, _ = erfa.epv00(tt1, tt2)
    k = AU_KM / 86400.0
    return (np.asarray(pv_v['p']) * AU_KM, np.asarray(pv_v['v']) * k,
            np.asarray(pvh['p']) * AU_KM, np.asarray(pvh['v']) * k)


def geocentric(dt: datetime):
    """Geocentric ICRF vector Earth→Venus (km, light-time corrected), Earth→Sun (km), range rate (km/s), the
    GCRS→ITRS matrix and the light time (s)."""
    tt, ut = astro._jd(dt)
    pv, vv, pe, ve = _helio(*tt)
    g = pv - pe
    tau = float(np.linalg.norm(g)) / C_KM_S
    pv2, vv2, _, _ = _helio(tt[0], tt[1] - tau / 86400.0)
    g = pv2 - pe
    rr = float(g @ (vv2 - ve) / np.linalg.norm(g))
    return g, -pe, rr, np.asarray(astro._gcrs_to_itrs(tt, ut)), tau, tt


@dataclass
class VenusNow:
    t: datetime
    az: float
    el: float
    el_radio: float
    ra: float
    dec: float
    dist_km: float
    dist_au: float
    diam_arcsec: float
    elong_deg: float          # angle Sun–Venus seen from the station
    sun_az: float
    sun_el: float
    phase_deg: float          # Sun–Venus–Earth angle (180 = new, at inferior conjunction)
    illum: float              # illuminated fraction (optical; radio noise does not depend on it)
    range_rate_km_s: float
    light_time_s: float
    sub_lon: float            # sub-Earth point on Venus, east longitude (deg)
    sub_lat: float
    sun_lon: float            # sub-solar point
    sun_lat: float
    pole_pa: float            # position angle of Venus' north pole on the sky (deg, from celestial north via east)


def now(dt: datetime, lat: float, lon: float, h_m: float = 0.0) -> VenusNow:
    dt = astro.utc(dt)
    g, sun, rr, m, tau, tt = geocentric(dt)
    enu = astro._enu(lat, lon)
    vb = astro._body(g, R_VENUS_KM, lat, lon, h_m, m, enu, R_VENUS_KM)
    sb = astro._body(sun, astro.R_SUN_KM, lat, lon, h_m, m, enu, astro.R_SUN_KM)
    obs = astro._observer_itrs(lat, lon, h_m)
    a, b = m @ g - obs, m @ sun - obs
    el = math.degrees(math.acos(np.clip(a @ b / np.linalg.norm(a) / np.linalg.norm(b), -1, 1)))
    to_sun = sun - g
    to_earth = -g
    ph = math.degrees(math.acos(np.clip(to_sun @ to_earth / np.linalg.norm(to_sun) / np.linalg.norm(to_earth), -1, 1)))
    d_days = (tt[0] - 2451545.0) + tt[1] - tau / 86400.0
    R = _rot_body(d_days)
    e = R @ (to_earth / np.linalg.norm(to_earth))
    s = R @ (to_sun / np.linalg.norm(to_sun))
    # position angle of the pole: pole and north celestial pole projected on the sky plane
    u = g / np.linalg.norm(g)
    pole = np.array([math.cos(math.radians(POLE_DEC)) * math.cos(math.radians(POLE_RA)),
                     math.cos(math.radians(POLE_DEC)) * math.sin(math.radians(POLE_RA)), math.sin(math.radians(POLE_DEC))])
    n_cel = np.array([0, 0, 1.0]) - u * u[2]
    n_cel /= np.linalg.norm(n_cel)
    e_cel = np.cross(n_cel, u)        # east on the sky (towards increasing RA) for a viewer looking along u
    e_cel = -e_cel if e_cel @ np.array([-u[1], u[0], 0]) < 0 else e_cel
    pp = pole - u * (pole @ u)
    pa = math.degrees(math.atan2(pp @ e_cel, pp @ n_cel)) % 360
    d = float(np.linalg.norm(g))
    return VenusNow(dt, vb.az, vb.el, vb.el_radio, vb.ra, vb.dec, vb.dist_km, d / AU_KM,
                    math.degrees(2 * math.asin(R_VENUS_KM / vb.dist_km)) * 3600, el, sb.az, sb.el, ph,
                    (1 + math.cos(math.radians(ph))) / 2, rr, tau,
                    math.degrees(math.atan2(e[1], e[0])) % 360, math.degrees(math.asin(e[2])),
                    math.degrees(math.atan2(s[1], s[0])) % 360, math.degrees(math.asin(s[2])), pa)


def distance_au(dt: datetime) -> float:
    return float(np.linalg.norm(geocentric(astro.utc(dt))[0])) / AU_KM


def inferior_conjunctions(start: datetime, years: float = 12.0) -> list[datetime]:
    """Dates of minimum Earth–Venus distance (≈ inferior conjunctions, within a day) from start."""
    start = astro.utc(start)
    days = int(years * 365.25)
    d = [distance_au(start + timedelta(days=i)) for i in range(0, days, 2)]
    out = []
    for i in range(1, len(d) - 1):
        if d[i] <= d[i - 1] and d[i] < d[i + 1]:
            lo, hi = start + timedelta(days=2 * i - 2), start + timedelta(days=2 * i + 2)
            for _ in range(30):       # golden-section refine to the minute
                m1 = lo + (hi - lo) * 0.382
                m2 = lo + (hi - lo) * 0.618
                if distance_au(m1) < distance_au(m2):
                    hi = m2
                else:
                    lo = m1
            out.append(lo + (hi - lo) / 2)
    return out


# ------------------------------------------------------------------ what the dish collects
def delta_ta(f_ghz: float, D_m: float, eta_ap: float, diam_arcsec: float, tb_k: float | None = None) -> float:
    """Antenna temperature (K) from the Venus disc: S·Ae/2k with the disc much smaller than the beam."""
    from emelab import sky
    hp = sky.hpbw_deg(f_ghz, D_m)
    return sky.antenna_temp_disk(tb_k if tb_k is not None else tb(f_ghz), diam_arcsec / 3600, f_ghz, D_m, eta_ap, hp)


def flux_jy(f_ghz: float, diam_arcsec: float, tb_k: float | None = None) -> float:
    lam = C_KM_S * 1e3 / (f_ghz * 1e9)
    om = math.pi * (math.radians(diam_arcsec / 3600) / 2) ** 2
    return 2 * 1.380649e-23 * (tb_k if tb_k is not None else tb(f_ghz)) * om / lam ** 2 / 1e-26


def sun_sidelobe_k(t_sun_main_k: float, gain_dbi: float, elong_deg: float) -> float:
    """Sun noise picked up in the sidelobes with the beam on Venus, from the ITU-R reference envelope 29−25·log θ dBi
    (θ ≥ 1°), as a fraction of the Sun's on-axis antenna temperature. An estimate: real sidelobes depend on the feed,
    the struts and the surface."""
    th = max(elong_deg, 1.0)
    g_side = min(29 - 25 * math.log10(th), gain_dbi)
    return t_sun_main_k * 10 ** ((g_side - gain_dbi) / 10)


def t_to_snr(dt_k: float, t_sys_k: float, bw_hz: float, snr: float = 5.0, switched: bool = True) -> float:
    """Seconds on source for a given SNR (ideal radiometer; ON/OFF switching costs ×4 in time: ×2 noise, half time)."""
    if dt_k <= 0:
        return float("inf")
    k = 2.0 if switched else 1.0
    return (snr * k * t_sys_k / dt_k) ** 2 / bw_hz


# ---------------------------------------------------------------- her sign in the menu and in the titles
_DISC = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64"><defs>'
         '<radialGradient id="g" cx=".36" cy=".32" r=".78"><stop offset="0" stop-color="#fff3c9"/><stop offset=".35" stop-color="#f6cf6c"/>'
         '<stop offset=".72" stop-color="#d99a2b"/><stop offset="1" stop-color="#94590f"/></radialGradient>'
         '<clipPath id="c"><circle cx="32" cy="32" r="29"/></clipPath></defs><circle cx="32" cy="32" r="29" fill="url(#g)"/>'
         '<g clip-path="url(#c)" fill="none" stroke="#fff6dc" stroke-opacity=".5" stroke-linecap="round">'
         '<path d="M2 22Q24 12 36 20T64 14" stroke-width="4"/><path d="M0 36Q20 27 34 35T66 29" stroke-width="5"/>'
         '<path d="M4 50Q24 41 38 48T64 44" stroke="#a8671a" stroke-width="4"/></g></svg>')


def icon_uri() -> str:
    """Venus as a small golden planet (Ivan, 22/12: not the ♀ sign), like the Moon and the Sun of the other tabs."""
    import base64
    return "data:image/svg+xml;base64," + base64.b64encode(_DISC.encode()).decode()
