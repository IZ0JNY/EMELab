# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""EVE (Earth–Venus–Earth): where Venus is, how far, echo delay, Doppler and spread, path loss and the
expected echo with the station's own setup, how long one would have to integrate, and the best windows
around inferior conjunction. Also the passive alternative: Venus thermal noise («Venus noise»).

Ephemeris: ERFA eraPlan94 (Simon et al. 1994, Venus to ~1″ over 1000–3000) minus the Earth from eraEpv00,
corrected for light time; topocentric az/el with radio refraction like the Moon in astro.py.

Physics, with the values that are assumptions (shown in orange in the tab) flagged here:
- radar cross-section σ = ρ·π·a², ρ = 0.12 at decimetre waves (Arecibo/Magellan; PRESUNTO);
- two-way absorption of the 90-bar CO₂ atmosphere ∝ f² (collision-induced): 0.5 dB at 2.38 GHz → ~9.5 dB at
  10.4 GHz, ~50 dB at 24 GHz, ~200 dB at 47 GHz (Karp 1964 found 3.6 cm echoes ~10× weaker: PRESUNTO);
- quasi-specular echo: most power in ~1/4 of the limb-to-limb bandwidth (PRESUNTO; DL0SHF expected ~10 Hz at 2.4 GHz);
- Venus rotation: retrograde 243.0185 d, pole RA 272.76°, Dec 67.16° (IAU WG 2015)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from . import astro, sky

R_VENUS_KM = 6051.8
AU_KM = astro.AU_KM
C_KM_S = astro.C_KM_S
RHO = 0.12                       # radar reflectivity (fraction of π a²) — PRESUNTO
ABS_2WAY_REF_DB = 0.5            # two-way atmospheric absorption at the reference frequency — PRESUNTO
ABS_REF_GHZ = 2.38
SPEC_FRACTION = 0.25             # useful echo bandwidth / limb-to-limb bandwidth (quasi-specular) — PRESUNTO
ROT_DAYS = -243.0185             # retrograde
POLE_RA, POLE_DEC = 272.76, 67.16
DETECT_SIGMA = 5.0               # detection threshold of an averaged spectrum (σ) — PRESUNTO
# Venus disk brightness temperature (K) vs frequency: deep hot atmosphere at cm, cooler upper layers at mm — PRESUNTO
TB_TABLE = ((2.4, 700.0), (10.0, 650.0), (24.0, 520.0), (47.0, 450.0), (76.0, 400.0), (134.0, 350.0))

# amateur and professional precedents shown in the tab (all values from the published reports)
PRECEDENTS = [
    {"year": 2009, "who": "DL0SHF (AMSAT-DL, Bochum)", "f": "2.4GHz", "dish": "20 m", "power": "5–6 kW magnetron",
     "result": "prima eco EVE amatoriale, 25/3/2009 10:38 UTC; eco 8–11 dB sotto il rumore in 10 Hz, "
               "circa 50 min di periodi RX da 5 minuti mediati, Tsys ≈ 85 K",
     "url": "https://amsat-dl.org/en/earth-venus-earth-experiment-of-amsat-dl-successful/"},
    {"year": 2009, "who": "DL0SHF, Spectrum Lab (DL4YHF)", "f": "2.4GHz", "dish": "20 m", "power": "6 kW",
     "result": "«HI» in Morse via Venere in circa 2 h (oltre 20 periodi); il piano iniziale era 10GHz",
     "url": "https://www.qsl.net/dl4yhf/speclab/earth_venus_earth.htm"},
    {"year": 1961, "who": "JPL Goldstone, MIT Lincoln, Jodrell Bank, USSR", "f": "0.4–2.4GHz", "dish": "26–85 m",
     "power": "10–500 kW", "result": "prime eco radar da Venere; l'unità astronomica misurata a circa 1000 km",
     "url": "https://en.wikipedia.org/wiki/Radar_astronomy"},
    {"year": 1964, "who": "MIT Haystack (Karp et al.)", "f": "8.3GHz", "dish": "37 m", "power": "100 kW",
     "result": "a 3,6 cm eco circa 10 volte più debole che a onde più lunghe: assorbimento dell'atmosfera di Venere",
     "url": "https://nvlpubs.nist.gov/nistpubs/jres/69D/jresv69Dn12p1617_A1b.pdf"},
]


def _jd_tt(dt: datetime):
    tt, ut = astro._jd(dt)
    return tt, ut


def _venus_geo_km(dt: datetime) -> np.ndarray:
    """Geocentric (BCRS-aligned, ≈ GCRS) position of Venus (km), light-time corrected."""
    import erfa
    tt, _ = _jd_tt(dt)
    pvh, _ = erfa.epv00(tt[0], tt[1])
    earth = np.asarray(pvh["p"]) * AU_KM
    tau = 0.0
    for _ in range(3):
        pv = erfa.plan94(tt[0], tt[1] - tau / 86400.0, 2)
        ven_h = np.asarray(pv[0] if isinstance(pv, tuple) else pv["p"]).reshape(-1)[:3] * AU_KM
        geo = ven_h - earth
        tau = float(np.linalg.norm(geo)) / C_KM_S
    return geo


@dataclass
class VenusNow:
    t: datetime
    az: float
    el: float
    el_radio: float
    dist_km: float
    dist_au: float
    diam_arcsec: float
    ra: float
    dec: float
    delay_s: float               # round-trip light time
    sun_sep_deg: float           # Sun–Venus angle seen from the station
    elong_side: str              # "E" (evening) / "W" (morning)
    doppler_hz_per_ghz: float    # own-echo Doppler (two-way) per GHz
    spread_hz_per_ghz: float     # limb-to-limb echo bandwidth per GHz
    sun_el: float


def _topo(dt, lat, lon, h_m):
    """Topocentric Venus vector in GCRS (km), the GCRS→ITRS matrix and the Sun geocentric vector."""
    _, sun, m = astro._geo_vectors(dt)
    geo = _venus_geo_km(dt)
    obs_gcrs = m.T @ astro._observer_itrs(lat, lon, h_m)
    return geo - obs_gcrs, geo, sun, m, obs_gcrs


def now(dt: datetime, lat: float, lon: float, h_m: float = 0.0, step_s: float = 60.0) -> VenusNow:
    dt = astro.utc(dt)
    topo, geo, sun, m, obs = _topo(dt, lat, lon, h_m)
    enu = astro._enu(lat, lon)
    b = astro._body(geo, R_VENUS_KM, lat, lon, h_m, m, enu, R_VENUS_KM)
    s = astro._body(sun, astro.R_SUN_KM, lat, lon, h_m, m, enu, astro.R_SUN_KM)
    so = sun - obs
    sep = math.degrees(math.acos(np.clip(topo @ so / np.linalg.norm(topo) / np.linalg.norm(so), -1, 1)))
    side = "E" if ((b.ra - s.ra) % 360) < 180 else "W"
    dop, spr = _doppler_spread(dt, lat, lon, h_m, step_s)
    d = float(np.linalg.norm(topo))
    return VenusNow(dt, b.az, b.el, b.el_radio, d, d / AU_KM, 2 * math.degrees(math.asin(R_VENUS_KM / d)) * 3600,
                    b.ra, b.dec, 2 * d / C_KM_S, sep, side, dop, spr, s.el)


def _pole() -> np.ndarray:
    ra, de = math.radians(POLE_RA), math.radians(POLE_DEC)
    return np.array([math.cos(de) * math.cos(ra), math.cos(de) * math.sin(ra), math.sin(de)])


def _doppler_spread(dt, lat, lon, h_m, step_s=60.0):
    """Two-way Doppler (Hz/GHz) and limb-to-limb spread (Hz/GHz), same method as astro._doppler_spread."""
    vecs = [_topo(dt + timedelta(seconds=s), lat, lon, h_m)[0] for s in (-step_s, 0.0, step_s)]
    r0, r1, r2 = vecs
    rng = [float(np.linalg.norm(v)) for v in vecs]
    vr = (rng[2] - rng[0]) / (2 * step_s)
    dop = -2 * vr / C_KM_S * 1e9
    u0, u1, u2 = (v / n for v, n in zip(vecs, rng))
    w_los = np.cross(u1, (u2 - u0) / (2 * step_s))
    spin = 2 * math.pi / (ROT_DAYS * 86400) * _pole()           # ROT_DAYS < 0: retrograde, ω opposite the IAU north pole
    omega = spin - w_los
    perp = omega - (omega @ u1) * u1
    spread = 4 * R_VENUS_KM * float(np.linalg.norm(perp)) / C_KM_S * 1e9
    return float(dop), float(spread)


# ------------------------------------------------------------------ link budget
def absorption_2way_db(f_ghz: float) -> float:
    """Two-way absorption of the Venus atmosphere (dB), ∝ f² — PRESUNTO."""
    return ABS_2WAY_REF_DB * (f_ghz / ABS_REF_GHZ) ** 2


def path_loss_db(f_ghz: float, dist_km: float, rho: float = RHO) -> float:
    """Isotropic two-way path loss via Venus (dB): (4π)³R⁴/(σλ²), without the atmosphere of Venus."""
    lam = sky.C / (f_ghz * 1e9)
    sigma = rho * math.pi * (R_VENUS_KM * 1e3) ** 2
    R = dist_km * 1e3
    return 10 * math.log10((4 * math.pi) ** 3 * R ** 4 / (sigma * lam ** 2))


def moon_path_loss_db(f_ghz: float, dist_km: float = 384400.0) -> float:
    from . import link
    return link.path_loss_db(f_ghz, dist_km)


def gain_dbi(f_ghz: float, D_m: float, eta: float) -> float:
    lam = sky.C / (f_ghz * 1e9)
    return 10 * math.log10(eta * (math.pi * D_m / lam) ** 2)


def tb_venus(f_ghz: float) -> float:
    xs = [math.log(f) for f, _ in TB_TABLE]
    ys = [t for _, t in TB_TABLE]
    return float(np.interp(math.log(f_ghz), xs, ys))


def budget(f_ghz: float, dist_km: float, p_w: float, D_m: float, eta: float, tsys_k: float, spread_hz: float,
           line_loss_db: float = 0.0, rx_hours_per_day: float = 4.0) -> dict:
    """Expected EVE echo and the integration it needs (one dish, TX one round trip / RX one round trip)."""
    g = gain_dbi(f_ghz, D_m, eta)
    pl = path_loss_db(f_ghz, dist_km)
    ab = absorption_2way_db(f_ghz)
    p_dbm = 10 * math.log10(p_w * 1000)
    echo = p_dbm + 2 * g - pl - ab - line_loss_db
    n0 = 10 * math.log10(sky.K_B * tsys_k * 1000)            # dBm/Hz
    b_eff = max(spread_hz * SPEC_FRACTION, 1.0)
    snr_1 = echo - n0
    snr_b = snr_1 - 10 * math.log10(b_eff)
    # averaged spectrum: σ-detection d = SNR_B·√(B·T) → T = (d/SNR_B)²/B
    snr_lin = 10 ** (snr_b / 10)
    t_need = (DETECT_SIGMA / snr_lin) ** 2 / b_eff
    days = t_need / 3600 / rx_hours_per_day
    # what is missing with one day of RX
    t_day = rx_hours_per_day * 3600
    snr_needed_b = DETECT_SIGMA / math.sqrt(b_eff * t_day)
    gap = 10 * math.log10(snr_needed_b) - snr_b
    moon = p_dbm + 2 * g - moon_path_loss_db(f_ghz) - line_loss_db
    return {"gain_dbi": g, "path_loss_db": pl, "abs_db": ab, "echo_dbm": echo, "noise_dbm_hz": n0,
            "snr_1hz_db": snr_1, "b_eff_hz": b_eff, "snr_beff_db": snr_b, "t_need_s": t_need, "days": days,
            "gap_db": gap, "vs_moon_db": echo - moon, "p_dbm": p_dbm}


def noise_detection(f_ghz: float, dist_km: float, D_m: float, eta: float, tsys_k: float, bw_hz: float = 2e6,
                    hpbw: float | None = None) -> dict:
    """Passive «Venus noise»: antenna temperature increase and on/off integration for 5σ (ideal radiometer)."""
    hp = hpbw or sky.hpbw_deg(f_ghz, D_m)
    diam = 2 * math.degrees(math.asin(R_VENUS_KM / dist_km))
    tb = tb_venus(f_ghz)
    dt_k = sky.antenna_temp_disk(tb, diam, f_ghz, D_m, eta, hp)
    y = 10 * math.log10(1 + dt_k / tsys_k)
    # on/off: σ_ΔT = 2·Tsys/√(B·τ) (τ total, half on half off) → τ for DETECT_SIGMA
    tau = (DETECT_SIGMA * 2 * tsys_k / dt_k) ** 2 / bw_hz if dt_k > 0 else float("inf")
    return {"tb": tb, "diam_deg": diam, "hpbw": hp, "dT_k": dt_k, "y_db": y, "tau_s": tau}


# ------------------------------------------------------------------ calendar
def inferior_conjunctions(start: datetime, years: float = 4.0) -> list[datetime]:
    """Dates (UTC) of minimum Earth–Venus distance (≈ inferior conjunction) after start."""
    start = astro.utc(start)
    out, prev, prev2 = [], None, None
    days = int(years * 365)
    d = [float(np.linalg.norm(_venus_geo_km(start + timedelta(days=i)))) for i in range(days)]
    for i in range(1, days - 1):
        if d[i] < d[i - 1] and d[i] <= d[i + 1]:
            # refine to the hour
            best = min(range(-36, 37), key=lambda h: np.linalg.norm(_venus_geo_km(start + timedelta(days=i, hours=h))))
            out.append(start + timedelta(days=i, hours=best))
    return out


def daily(start: datetime, days: int, lat: float, lon: float, h_m: float = 0.0, min_el: float = 10.0,
          step_min: float = 20.0) -> list[dict]:
    """Per day: distance at 12 UTC, Sun separation, hours with Venus above min_el (and with the Sun far)."""
    out = []
    start = astro.utc(start).replace(hour=0, minute=0, second=0, microsecond=0)
    for i in range(days):
        d0 = start + timedelta(days=i)
        hours = 0.0
        best_el = -90.0
        for k in range(int(24 * 60 / step_min)):
            t = d0 + timedelta(minutes=k * step_min)
            v = _alt_only(t, lat, lon, h_m)
            if v > min_el:
                hours += step_min / 60
            best_el = max(best_el, v)
        noon = now(d0 + timedelta(hours=12), lat, lon, h_m)
        out.append({"date": d0, "dist_km": noon.dist_km, "dist_au": noon.dist_au, "delay_s": noon.delay_s,
                    "sun_sep_deg": noon.sun_sep_deg, "hours_up": hours, "max_el": best_el,
                    "diam_arcsec": noon.diam_arcsec})
    return out


def _alt_only(t, lat, lon, h_m) -> float:
    topo, geo, sun, m, obs = _topo(t, lat, lon, h_m)
    loc = astro._enu(lat, lon) @ (m @ topo)
    return math.degrees(math.asin(loc[2] / np.linalg.norm(loc)))


def track(start: datetime, hours: float, step_min: float, lat: float, lon: float, h_m: float = 0.0) -> list[dict]:
    """Az/el of Venus, Sun elevation and Sun separation every step_min minutes."""
    out = []
    for k in range(int(hours * 60 / step_min) + 1):
        t = astro.utc(start) + timedelta(minutes=k * step_min)
        topo, geo, sun, m, obs = _topo(t, lat, lon, h_m)
        enu = astro._enu(lat, lon)
        b = astro._body(geo, R_VENUS_KM, lat, lon, h_m, m, enu, R_VENUS_KM)
        s = astro._body(sun, astro.R_SUN_KM, lat, lon, h_m, m, enu, astro.R_SUN_KM)
        so = sun - obs
        sep = math.degrees(math.acos(np.clip(topo @ so / np.linalg.norm(topo) / np.linalg.norm(so), -1, 1)))
        out.append({"t": t, "az": b.az, "el": b.el, "sun_el": s.el, "sun_az": s.az, "sun_sep": sep})
    return out
