# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Signal expected from another station and the chance of a QSO.

Bistatic radar equation A → Moon → B with the actual distances of the Moon from both stations, the part of the
Moon both beams illuminate, the atmosphere at both ends and the noise of the receiving station pointed at the Moon:

    P_rx = P_tx·G_tx·G_rx·σ·λ² / ((4π)³ R_A² R_B²) · BWF · L_atm,A · L_atm,B ,   σ = 0.065·π·a²
    SNR(2500 Hz) = P_rx / (k·T_sys·2500 Hz)                                  (the WSJT-X reporting bandwidth)

Decoding thresholds of Q65 against the mutual libration spread are the fits by Charlie Suckling G3WDG (used in the
EME calculator of OE2IGL/DF3GJ). Unknown data of the other station (receiver, efficiency) are typical values for the
band: they are shown as assumptions, and the offset learned from the logged QSOs corrects the whole model."""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta

import numpy as np

from . import astro, atmos, link, sky

K_B = 1.380649e-23
BW_WSJT = 2500.0
BAND_GHZ = {"10G": 10.3682, "24G": 24.0482, "47G": 47.0882, "76G": 76.0322, "122G": 122.2502, "134G": 134.9282}
# typical receive system at 30° elevation without the Moon (LNA + feed loss + sky + spillover), K
TSYS_TYPICAL = {"10G": 75.0, "24G": 160.0, "47G": 420.0, "76G": 750.0, "122G": 1500.0, "134G": 1600.0}
POWER_TYPICAL = {"10G": 30.0, "24G": 15.0, "47G": 5.0, "76G": 2.0, "122G": 0.5, "134G": 0.5}
ETA = {"offset": 0.65, "prime": 0.55}
SIGMA_LOGISTIC_DB = 2.0          # spread of the success probability around the threshold (model + QSB)


def antenna_m(text: str | None) -> tuple[float | None, str]:
    """Dish diameter (m) and kind from texts like '2.4m dish OS', '120 cm', '3,7m dish'."""
    if not text:
        return None, "prime"
    t = text.lower().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(cm|m)\b", t)
    if not m:
        return None, "prime"
    d = float(m.group(1)) / (100 if m.group(2) == "cm" else 1)
    return d, "offset" if re.search(r"\bos\b|offset", t) else "prime"


def gain_dbi(f_ghz: float, D_m: float, eta: float) -> float:
    lam = sky.C / (f_ghz * 1e9)
    return 10 * math.log10(eta * (math.pi * D_m / lam) ** 2)


def station(band: str, D_m: float, power_w: float | None = None, kind: str = "prime", tsys_K: float | None = None,
            eta: float | None = None, line_loss_db: float = 0.0, assumed: tuple = ()) -> dict:
    eta = eta or ETA.get(kind, 0.55)
    f = BAND_GHZ[band]
    return {"band": band, "D_m": D_m, "kind": kind, "eta": eta, "gain_dbi": gain_dbi(f, D_m, eta),
            "hpbw_deg": sky.hpbw_deg(f, D_m, 12.0), "power_w": power_w if power_w else POWER_TYPICAL[band],
            "tsys_K": tsys_K or TSYS_TYPICAL[band], "line_loss_db": line_loss_db,
            "assumed": tuple(assumed) + (() if power_w else ("potenza",)) + (() if tsys_K else ("Tsys",)) +
            (() if eta else ("efficienza",))}


def from_directory(entry: dict, band: str) -> dict | None:
    """Station model from a row of the EME Directory (antenna text and power)."""
    D, kind = antenna_m(entry.get("antenna"))
    if not D:
        return None
    return station(band, D, entry.get("power_w"), kind)


# Q65 submode used in practice on each band (operating habit, not "the lowest threshold"): 120E would often have a
# lower threshold only because it integrates twice as long, but nobody uses it for scheduled QSOs on these bands.
Q65_MODES = ("60D", "60E", "120E")                         # the submodes with a G3WDG threshold fit
Q65_STANDARD = {"10G": "60D", "24G": "60E", "47G": "60E", "76G": "60E", "122G": "60E", "134G": "60E"}
# spread range (Hz) covered by each G3WDG fit: beyond it the mode is out of its tolerance and the threshold is
# extrapolated (it keeps rising), with a warning
Q65_SPREAD_MAX = {"60D": 550.0, "60E": 1300.0, "120E": 550.0}


def _q65_fit(mode: str, x: float) -> float:
    if mode == "60D":
        return 5.6139e-8 * x ** 3 - 6.4781e-5 * x ** 2 + 3.7718e-2 * x - 28.285
    if mode == "60E":
        return -3.6013e-12 * x ** 4 + 1.5565e-8 * x ** 3 - 2.4829e-5 * x ** 2 + 0.022733 * x - 27.483
    if mode == "120E":
        return 3e-8 * x ** 3 - 0.00005 * x ** 2 + 0.0387 * x - 30.751
    raise ValueError(mode)


def q65_threshold_db(mode: str, spread_hz: float) -> float:
    """Q65 decoding threshold (dB in 2500 Hz) vs mutual libration spread — G3WDG fits (OE2IGL calculator). Beyond the
    spread range of the fit the threshold is extrapolated linearly with the slope at the end of the range, so a mode
    pushed beyond its tolerance is penalised instead of looking flat."""
    x = max(spread_hz, 0.0)
    if mode not in Q65_SPREAD_MAX:
        raise ValueError(mode)
    xm = Q65_SPREAD_MAX[mode]
    if x <= xm:
        return _q65_fit(mode, x)
    slope = max((_q65_fit(mode, xm) - _q65_fit(mode, xm - 1.0)), 0.0)
    return _q65_fit(mode, xm) + slope * (x - xm)


def spread_ok(mode: str, spread_hz: float) -> bool:
    """True when the spread is inside the range the submode tolerates (the range of its threshold fit)."""
    return spread_hz <= Q65_SPREAD_MAX.get(mode, float("inf"))


def band_mode(band: str, settings: dict | None = None) -> str:
    """Q65 submode used on the band: the user's choice (settings «q65_modes») or the band's standard."""
    if settings is None:
        from . import settings as _s
        settings = _s.load_settings()
    m = (settings.get("q65_modes") or {}).get(band)
    return m if m in Q65_MODES else Q65_STANDARD.get(band, "60E")


def mode_hint(mode: str, spread_hz: float, min_gain_db: float = 0.3) -> dict | None:
    """The other 60 s submode when it would decode a weaker signal at this spread (DL3WDG, EME 2022: at 10 GHz
    60E beats 60D whenever the spread is above about 70 Hz): {"mode": "60E", "gain_db": 1.2}, else None. Only a
    note: the band keeps the submode the user chose."""
    if mode not in ("60D", "60E"):
        return None
    other = "60E" if mode == "60D" else "60D"
    gain = q65_threshold_db(mode, spread_hz) - q65_threshold_db(other, spread_hz)
    return {"mode": other, "gain_db": gain} if gain >= min_gain_db else None


def best_mode(spread_hz: float) -> tuple[str, float]:
    """The submode with the lowest threshold (for comparison only: EMELab uses the band's mode, see band_mode)."""
    return min(((m, q65_threshold_db(m, spread_hz)) for m in Q65_MODES), key=lambda x: x[1])


def moon_temp_in_beam(f_ghz: float, D_m: float, eta: float, hpbw: float, moon_diam_deg: float, tb: float = 220.0) -> float:
    return sky.antenna_temp_disk(tb, moon_diam_deg, f_ghz, D_m, eta, hpbw)


def snr_2500(tx: dict, rx: dict, f_ghz: float, r_tx_km: float, r_rx_km: float, moon_diam_deg: float,
             atm_tx_db: float, atm_rx_db: float, t_sky_rx: float = 0.0) -> dict:
    """SNR (dB in 2500 Hz) at the receiver of rx for a signal sent by tx."""
    lam = sky.C / (f_ghz * 1e9)
    sigma = link.REFLECTIVITY * math.pi * link.R_MOON_M ** 2
    pl = 10 * math.log10((4 * math.pi) ** 3 * (r_tx_km * 1e3) ** 2 * (r_rx_km * 1e3) ** 2 / (sigma * lam ** 2))
    bwf = 10 * math.log10(link.beam_moon_factor(moon_diam_deg, tx["hpbw_deg"], hpbw_rx=rx["hpbw_deg"]))
    p = (10 * math.log10(tx["power_w"]) - tx.get("line_loss_db", 0.0) + tx["gain_dbi"] + rx["gain_dbi"] - pl + bwf
         - atm_tx_db - atm_rx_db)
    t_moon = moon_temp_in_beam(f_ghz, rx["D_m"], rx["eta"], rx["hpbw_deg"], moon_diam_deg) * 10 ** (-atm_rx_db / 10)
    tsys = rx["tsys_K"] + t_sky_rx + t_moon
    n = 10 * math.log10(K_B * tsys * BW_WSJT)
    return {"p_rx_dbw": p, "path_loss_db": pl, "bwf_db": bwf, "tsys_K": tsys, "t_moon_K": t_moon, "snr_db": p - n}


def pol_angle(lat_deg: float, az_deg: float, el_deg: float) -> float:
    """Position angle (°) of a horizontally polarised antenna's E field as seen on the sky (parallactic form,
    as in WSJT-X lib/astro.f90 by K1JT)."""
    la, az, el = (math.radians(v) for v in (lat_deg, az_deg, el_deg))
    xx = math.sin(la) * math.cos(el) - math.cos(la) * math.cos(az) * math.sin(el)
    yy = math.cos(la) * math.sin(az)
    return math.degrees(math.atan2(yy, xx))


def spatial_pol_offset(p_a: float, p_b: float) -> float:
    """Spatial polarisation offset Dpol between two stations, −90…+90° (linear polarisation, no Faraday:
    negligible at 10 GHz and above)."""
    d = (p_b - p_a + 720.0) % 180.0
    return d - 180.0 if d > 90.0 else d


def default_pol(lat: float, lon: float) -> str:
    """Usual linear polarisation on the microwave EME bands: horizontal in North America, vertical in Europe and the
    rest of the world (the user can change it for any station)."""
    return "H" if (-170.0 <= lon <= -50.0 and lat >= 12.0) else "V"


def pol_mismatch_deg(dpol_deg: float, pol_a: str = "V", pol_b: str = "V") -> float:
    """Angle between the two E fields after the Moon: the spatial offset plus 90° when one is H and the other V.
    A station that can switch H/V («HV») takes the better of the two."""
    def ang(pa, pb):
        return abs(dpol_deg + (90.0 if pa != pb else 0.0))
    opts = [ang(x, y) for x in (("H", "V") if pol_a == "HV" else (pol_a,)) for y in (("H", "V") if pol_b == "HV" else (pol_b,))]
    best = min(opts, key=lambda a: abs(math.cos(math.radians(a))) * -1)
    return best % 180.0


def pol_loss_db(dpol_deg: float) -> float:
    """Loss between two linearly polarised antennas rotated by Dpol (cross-polar floor about −30 dB)."""
    return -10 * math.log10(max(math.cos(math.radians(dpol_deg)) ** 2, 1e-3))


def link_at(t: datetime, a: dict, a_loc: tuple, b: dict, b_loc: tuple, band: str, wx_a: dict | None = None,
            wx_b: dict | None = None, h_a: float = 0.0, h_b: float = 0.0, linear: bool = True,
            mode: str | None = None, atm_a: tuple | None = None, atm_b: tuple | None = None,
            offset_db: float = 0.0) -> dict | None:
    """Both directions at time t: a hears b and b hears a, with margins over the threshold of the band's Q65
    submode (or of the given one). atm_a / atm_b: (one-way slant attenuation dB, sky temperature K) at each end
    computed elsewhere (rain and clouds included, see wxpath), used instead of the gases from wx_a / wx_b. offset_db:
    correction of what a hears, learned from the QSOs of a (learn_offset): it goes into the signal, so that the margin
    is always that of the weaker of the two signals shown."""
    f = BAND_GHZ[band]
    sa = astro.sky(t, a_loc[0], a_loc[1], h_a)
    sb = astro.sky(t, b_loc[0], b_loc[1], h_b)
    if sa.moon.el < 0 or sb.moon.el < 0:
        return None

    def atm(s, wx):
        wx = wx or {}
        z = atmos.zenith_attenuation(f, wx.get("t_c", 15.0) if wx.get("t_c") is not None else 15.0,
                                     wx.get("rh", 60.0) if wx.get("rh") is not None else 60.0,
                                     wx.get("p_hpa") or 1013.25)["total"]
        a_db = atmos.slant_attenuation(z, max(s.moon.el_radio, 0.5))
        return a_db, atmos.sky_temperature(a_db, wx.get("t_c") if wx.get("t_c") is not None else 15.0)
    aa, tska = atm_a if atm_a else atm(sa, wx_a)
    ab, tskb = atm_b if atm_b else atm(sb, wx_b)
    mut = astro.mutual(t, a_loc, b_loc, h_a, h_b)
    spread = mut["spread_hz_per_ghz"] * f
    mode = mode or band_mode(band)
    thr = q65_threshold_db(mode, spread)
    diam = (sa.moon.diam_deg + sb.moon.diam_deg) / 2
    hear_b = snr_2500(b, a, f, sb.moon.dist_km, sa.moon.dist_km, diam, ab, aa, tska)     # at a
    hear_a = snr_2500(a, b, f, sa.moon.dist_km, sb.moon.dist_km, diam, aa, ab, tskb)     # at b
    dpol = spatial_pol_offset(pol_angle(a_loc[0], sa.moon.az, sa.moon.el), pol_angle(b_loc[0], sb.moon.az, sb.moon.el))
    pa = a.get("pol") or default_pol(*a_loc)
    pb = b.get("pol") or default_pol(*b_loc)
    mis = pol_mismatch_deg(dpol, pa, pb)
    lpol = pol_loss_db(mis) if linear else 0.0
    hear_b["snr_db"] += offset_db - lpol
    hear_a["snr_db"] -= lpol
    return {"utc": t, "el_a": sa.moon.el, "el_b": sb.moon.el, "spread_hz": spread,
            "doppler_hz": mut["doppler_hz_per_ghz"] * f, "mode": mode, "threshold_db": thr,
            "spread_ok": spread_ok(mode, spread),
            "dpol_deg": dpol, "pol_loss_db": lpol, "pol_a": pa, "pol_b": pb, "pol_mismatch_deg": mis,
            "snr_a_hears_b": hear_b["snr_db"], "snr_b_hears_a": hear_a["snr_db"],
            "margin_db": min(hear_b["snr_db"], hear_a["snr_db"]) - thr, "detail": (hear_b, hear_a),
            "atm_a_db": aa, "atm_b_db": ab, "t_sky_a": tska, "t_sky_b": tskb}


def probability(margin_db: float, sigma_db: float = SIGMA_LOGISTIC_DB) -> float:
    return 1 / (1 + math.exp(-margin_db / sigma_db))


def percent(p: float) -> str:
    """A QSO probability as every tab writes it: never 100 %, it is an estimate."""
    return f"{min(100 * p, 99):.0f} %"


def best_link(passes: list[list[datetime]], link) -> dict | None:
    """The moment with the highest margin among the times of one or more Moon passes (link(t) → link_at). Along a pass the
    margin changes slowly: one time in four and the last one, then the times around the best of them."""
    seen = {}

    def margin(t):
        if t not in seen:
            seen[t] = link(t)
        return seen[t]["margin_db"] if seen[t] else -math.inf
    rough = [max(sorted({*range(0, len(ts), 4), len(ts) - 1}), key=lambda i: margin(ts[i])) for ts in passes if ts]
    passes = [ts for ts in passes if ts]
    if not passes:
        return None
    top = max(margin(ts[i]) for ts, i in zip(passes, rough))
    best = None
    for ts, i in zip(passes, rough):
        if margin(ts[i]) < top - 1.0:              # a pass clearly worse than another one
            continue
        t = max(ts[max(i - 3, 0):i + 4], key=margin)
        if best is None or margin(t) > margin(best):
            best = t
    return seen[best]


# ------------------------------------------------------------------ fast Moon elevation for many stations
def moon_elevations(times: list[datetime], locs: np.ndarray) -> np.ndarray:
    """Topocentric Moon elevation (°, geometric) for every time × station; locs: N×2 (lat, lon)."""
    la, lo = np.radians(locs[:, 0]), np.radians(locs[:, 1])
    import erfa
    obs = np.array([erfa.gd2gc(1, l2, l1, 0.0) for l1, l2 in zip(la, lo)]) / 1000.0
    up = np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=1)
    out = np.empty((len(times), len(locs)))
    for i, t in enumerate(times):
        moon, _, m = astro._geo_vectors(astro.utc(t))
        v = (m @ moon)[None, :] - obs
        out[i] = np.degrees(np.arcsin(np.sum(v * up, axis=1) / np.linalg.norm(v, axis=1)))
    return out


def rank(me: dict, my_loc: tuple, others: list[dict], band: str, start: datetime, hours: float = 48.0,
         step_min: float = 15.0, min_el: float = 10.0, offset_db: float = 0.0, my_ok=None,
         mode: str | None = None, h_me: float = 0.0) -> list[dict]:
    """For every station (dicts with call, loc (lat, lon), model), the common moment of the period with the best
    margin (the same choice as planner.qso_chances) and the estimated QSO probability there (on the band's Q65 submode,
    or the given one), best first."""
    mode = mode or band_mode(band)
    t0 = astro.utc(start)                          # on the round minutes, plus the start itself: the best moment stays put
    grid = t0.replace(minute=0, second=0, microsecond=0)
    times = [grid + timedelta(minutes=step_min * i) for i in range(int((hours + 1) * 60 / step_min) + 1)]
    times = [t0] + [t for t in times if t0 < t <= t0 + timedelta(hours=hours)]
    others = [o for o in others if o.get("loc") and o.get("model")]
    if not others:
        return []
    el = moon_elevations(times, np.array([my_loc] + [o["loc"] for o in others], float))
    clear = None if my_ok is None else np.asarray(my_ok(times), bool)      # my free horizon (Moon not behind obstacles)
    out = []
    for j, o in enumerate(others, start=1):
        ok = np.minimum(el[:, 0], el[:, j]) >= min_el
        if clear is not None:
            ok &= clear
        if not ok.any():
            out.append({**o, "best": None, "hours_common": 0.0, "probability": 0.0})
            continue
        idx = np.flatnonzero(ok)
        passes = [[times[i] for i in p] for p in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)]
        r = best_link(passes, lambda t: link_at(t, me, my_loc, o["model"], o["loc"], band, h_a=h_me, mode=mode,
                                                offset_db=offset_db))
        out.append({**o, "best": r, "hours_common": float(ok[1:].sum() * step_min / 60),
                    "probability": probability(r["margin_db"]) if r else 0.0})
    return sorted(out, key=lambda x: (-x["probability"], -(x["best"] or {}).get("margin_db", -99)))


def sked_span(best: datetime, my_loc: tuple, dx_loc: tuple, begin: datetime, min_el: float = 10.0, my_ok=None,
              half_min: int = 30, step_min: int = 5) -> tuple[datetime, datetime]:
    """From when to when to propose a sked around the best moment: half an hour before and after, but only while the
    Moon is up at both ends (and clear of my obstacles) and not before `begin`."""
    n = half_min // step_min
    times = [best + timedelta(minutes=step_min * k) for k in range(-n, n + 1)]
    el = moon_elevations(times, np.array([my_loc, dx_loc], float))
    ok = (el.min(axis=1) >= min_el) & np.array([t >= astro.utc(begin) for t in times])
    if my_ok is not None:
        ok &= np.asarray(my_ok(times), bool)
    a = b = n                                      # the best moment itself is good: go out from there while it lasts
    while a > 0 and ok[a - 1]:
        a -= 1
    while b < 2 * n and ok[b + 1]:
        b += 1
    return times[a], times[b]


def learn_offset(pairs: list[tuple[float, float]]) -> dict:
    """Offset between reported and predicted SNR from logged QSOs (robust: median, with its spread)."""
    if not pairs:
        return {"n": 0, "offset_db": 0.0, "mad_db": None}
    d = np.array([r - p for r, p in pairs])
    med = float(np.median(d))
    return {"n": len(d), "offset_db": med, "mad_db": float(1.4826 * np.median(np.abs(d - med)))}
