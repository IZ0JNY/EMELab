# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Weather along the path to the Moon, hour by hour, at one end of an EME link.

Attenuation of the slant path through the atmosphere split into its parts and the sky noise it adds:

* oxygen and water vapour: ITU-R P.676 Annex 2 from the surface temperature, humidity and pressure (emelab.atmos);
* clouds: ITU-R P.840 (liquid water coefficient K_l) with the cloud liquid water estimated from the forecast low
  and middle cloud cover (Open-Meteo gives no liquid water path: an assumed value, shown in orange);
* rain: ITU-R P.838-3 specific attenuation γ = k·R^α (k, α from the regression of the Recommendation, for the
  polarisation of the station) over the slant path below the rain height of ITU-R P.839 (freezing level of the
  forecast + 0.36 km), reduced with the horizontal and vertical factors of ITU-R P.618 (§2.2.1.1). P.618 is
  meant for statistics (R0.01); with the hourly forecast rain rate it is an estimate, good enough to tell a dry
  hour from a wet one, especially at 24 GHz and above;
* sky noise: T_sky = T_m·(1 − 1/L) + T_bg/L over the whole attenuation (ITU-R P.618 §3, T_m from the surface
  temperature).

Reference tables of rain and cloud loss: the EME Link Budget & Analysis Tool of OE2IGL/DF3GJ
(https://wettersat.bplaced.net/EME/EME.html), e.g. 10 mm/h → 0.21 dB/km at 10 GHz."""
from __future__ import annotations

import math

from . import atmos

RE_KM = 8500.0                   # effective Earth radius for the slant path at low elevation (P.618)
# cloud liquid water path (kg/m²) of a sky fully covered by low / middle clouds and of a raining sky: typical values
# (stratocumulus 0.1–0.3, nimbostratus ≥ 0.5) because the forecast does not give it
LWC_LOW = 0.30
LWC_MID = 0.10
LWC_RAIN = 0.50

# ITU-R P.838-3 regression coefficients: log10 k = Σ a·exp(−((log10 f − b)/c)²) + m·log10 f + c0, α the same
_KH = ([-5.33980, -0.35351, -0.23789, -0.94158], [-0.10008, 1.26970, 0.86036, 0.64552],
       [1.13098, 0.45400, 0.15354, 0.16817], -0.18961, 0.71147)
_KV = ([-3.80595, -3.44965, -0.39902, 0.50167], [0.56934, -0.22911, 0.73042, 1.07319],
       [0.81061, 0.51059, 0.11899, 0.27195], -0.16398, 0.63297)
_AH = ([-0.14318, 0.29591, 0.32177, -5.37610, 16.1721], [1.82442, 0.77564, 0.63773, -0.96230, -3.29980],
       [-0.55187, 0.19822, 0.13164, 1.47828, 3.43990], 0.67849, -1.95537)
_AV = ([-0.07771, 0.56727, -0.20238, -48.2991, 48.5833], [2.33840, 0.95545, 1.14520, 0.791669, 0.791459],
       [-0.76284, 0.54039, 0.26809, 0.116226, 0.116479], -0.053739, 0.83433)


def _reg(c, f):
    a, b, cc, m, c0 = c
    x = math.log10(f)
    return sum(ai * math.exp(-((x - bi) / ci) ** 2) for ai, bi, ci in zip(a, b, cc)) + m * x + c0


def rain_coeffs(f_ghz: float, el_deg: float = 90.0, tau_deg: float = 90.0) -> tuple[float, float]:
    """k and α of ITU-R P.838-3 for frequency f (1–1000 GHz), path elevation θ and polarisation tilt τ
    (0° horizontal, 90° vertical, 45° circular)."""
    kh, kv = 10 ** _reg(_KH, f_ghz), 10 ** _reg(_KV, f_ghz)
    ah, av = _reg(_AH, f_ghz), _reg(_AV, f_ghz)
    q = math.cos(math.radians(el_deg)) ** 2 * math.cos(math.radians(2 * tau_deg))
    k = (kh + kv + (kh - kv) * q) / 2
    a = (kh * ah + kv * av + (kh * ah - kv * av) * q) / (2 * k)
    return k, a


def rain_specific(f_ghz: float, r_mmh: float, el_deg: float = 90.0, tau_deg: float = 90.0) -> float:
    """Specific attenuation of rain (dB/km)."""
    if not r_mmh or r_mmh <= 0:
        return 0.0
    k, a = rain_coeffs(f_ghz, el_deg, tau_deg)
    return k * r_mmh ** a


def rain_height_km(freezing_m: float | None, lat: float) -> tuple[float, bool]:
    """Rain height h_R (km) of ITU-R P.839: freezing level + 0.36 km. Without the forecast freezing level, the old
    P.839 latitude formula (assumed: True in the second value)."""
    if freezing_m is not None:
        return freezing_m / 1000.0 + 0.36, False
    a = abs(lat)
    h0 = 5.0 if a <= 23 else max(5.0 - 0.075 * (a - 23), 0.0)
    return h0 + 0.36, True


def rain_slant(f_ghz: float, r_mmh: float, el_deg: float, h_s_km: float, h_r_km: float, lat: float,
               tau_deg: float = 90.0) -> dict:
    """Rain attenuation (dB) on the slant path, P.618 §2.2.1.1 steps 2–9 with the given rain rate."""
    dh = h_r_km - h_s_km
    out = {"a_db": 0.0, "gamma_db_km": 0.0, "l_slant_km": 0.0, "l_eff_km": 0.0}
    if not r_mmh or r_mmh <= 0 or dh <= 0:
        return out
    th = max(el_deg, 0.5)
    s = math.sin(math.radians(th))
    ls = dh / s if th >= 5 else 2 * dh / (math.sqrt(s ** 2 + 2 * dh / RE_KM) + s)
    lg = ls * math.cos(math.radians(th))
    g = rain_specific(f_ghz, r_mmh, th, tau_deg)
    r = 1 / (1 + 0.78 * math.sqrt(lg * g / f_ghz) - 0.38 * (1 - math.exp(-2 * lg)))
    zeta = math.degrees(math.atan2(dh, lg * r))
    lr = lg * r / math.cos(math.radians(th)) if zeta > th else dh / s
    chi = 36 - abs(lat) if abs(lat) < 36 else 0.0
    v = 1 / (1 + math.sqrt(s) * (31 * (1 - math.exp(-th / (1 + chi))) * math.sqrt(lr * g) / f_ghz ** 2 - 0.45))
    le = lr * v
    out.update(a_db=g * le, gamma_db_km=g, l_slant_km=ls, l_eff_km=le)
    return out


def cloud_lwc(cloud_low_pct: float | None, cloud_mid_pct: float | None, rain_mmh: float | None,
              cloud_pct: float | None = None) -> float:
    """Assumed cloud liquid water path (kg/m²) from the forecast cloud cover."""
    if cloud_low_pct is None and cloud_mid_pct is None:
        lw = LWC_LOW * (cloud_pct or 0) / 100.0 * 0.6          # only the total cover: part of it is high (ice) cloud
    else:
        lw = LWC_LOW * (cloud_low_pct or 0) / 100.0 + LWC_MID * (cloud_mid_pct or 0) / 100.0
    if rain_mmh and rain_mmh > 0:
        lw = max(lw, LWC_RAIN)
    return lw


def pol_tilt(pol: str | None) -> float:
    """Polarisation tilt τ for P.838: V → 90°, H → 0°, circular or switchable → 45°."""
    return {"H": 0.0, "V": 90.0}.get((pol or "V").upper(), 45.0)


def side(f_ghz: float, el_deg: float, wx: dict | None, lat: float, h_s_m: float = 0.0, pol: str | None = "V") -> dict:
    """One end of the link at one hour: slant attenuation by cause (dB), total, sky temperature (K) and the same for
    a clear sky (gases only), with the list of assumed inputs."""
    wx = wx or {}
    assumed = []
    t_c, rh, p = wx.get("t_c"), wx.get("rh"), wx.get("p_hpa")
    if t_c is None or rh is None:
        assumed.append("meteo tipico (15 °C, 60 %)")
        t_c = 15.0 if t_c is None else t_c
        rh = 60.0 if rh is None else rh
    p = p or 1013.25
    el = max(el_deg, 0.5)
    m = atmos.airmass(el)
    z = atmos.zenith_attenuation(f_ghz, t_c, rh, p)
    a_o2, a_h2o = z["oxygen"] * m, z["vapour"] * m
    lw = cloud_lwc(wx.get("cloud_low"), wx.get("cloud_mid"), wx.get("rain_mmh"), wx.get("cloud_pct"))
    a_cl = lw * atmos.cloud_specific(f_ghz, 0.0) * m
    if lw > 0:
        assumed.append("acqua liquida delle nubi")
    h_r, h_ass = rain_height_km(wx.get("freezing_m"), lat)
    rr = wx.get("rain_mmh") or 0.0
    rn = rain_slant(f_ghz, rr, el, h_s_m / 1000.0, h_r, lat, pol_tilt(pol))
    if rr > 0 and h_ass:
        assumed.append("altezza della pioggia")
    a_gas = a_o2 + a_h2o
    a_tot = a_gas + a_cl + rn["a_db"]
    return {"el": el_deg, "a_o2_db": a_o2, "a_h2o_db": a_h2o, "a_cloud_db": a_cl, "a_rain_db": rn["a_db"],
            "a_gas_db": a_gas, "a_db": a_tot, "t_sky": atmos.sky_temperature(a_tot, t_c),
            "a_clear_db": a_gas, "t_sky_clear": atmos.sky_temperature(a_gas, t_c), "lwc_kg_m2": lw,
            "rain_mmh": rr, "rain_height_km": h_r, "gamma_rain_db_km": rn["gamma_db_km"], "l_rain_km": rn["l_eff_km"],
            "t_c": t_c, "rh": rh, "rain_prob": wx.get("rain_prob"), "cloud_pct": wx.get("cloud_pct"),
            "gust_ms": wx.get("gust_ms"), "assumed": assumed}


def hour_key(t):
    return t.replace(minute=0, second=0, microsecond=0)


def wx_at(series: dict, t) -> dict | None:
    """Forecast at time t: linear between the two hours around it (series: {hour: values})."""
    h0 = hour_key(t)
    a = series.get(h0)
    if a is None:
        return None
    from datetime import timedelta
    b = series.get(h0 + timedelta(hours=1))
    w = (t - h0).total_seconds() / 3600.0
    if b is None or w == 0:
        return a
    out = dict(a)
    for k, v in a.items():
        if isinstance(v, (int, float)) and isinstance(b.get(k), (int, float)):
            out[k] = v + (b[k] - v) * w
    return out


def wx_of(rows: list[dict] | None, t) -> dict | None:
    """The same from the list of hourly values as Open-Meteo gives it (weather.open_meteo_series)."""
    return wx_at({w["utc"]: w for w in rows or [] if w.get("utc")}, t)


def timeline(t0, hours: float, step_min: float, me: dict, my_loc: tuple, other: dict, dx_loc: tuple, band: str,
             series_me: dict, series_dx: dict, h_me: float = 0.0, mode: str | None = None, min_el: float = 5.0,
             visible=None, offset_db: float = 0.0) -> list[dict]:
    """Every step of the next hours with the Moon above min_el at both ends (and above your free horizon when
    visible(az, el) is given): both sides of the path, the two directions of the link with the weather and with a
    clear sky, and your own echo. Weather from the hourly forecasts {hour: values} of the two places."""
    from datetime import timedelta
    from . import astro, dx
    f = dx.BAND_GHZ[band]
    out = []
    for i in range(int(hours * 60 / step_min) + 1):
        t = t0 + timedelta(minutes=step_min * i)
        sa = astro.sky(t, my_loc[0], my_loc[1], h_me)
        sb = astro.sky(t, dx_loc[0], dx_loc[1], 0.0)
        if sa.moon.el < min_el or sb.moon.el < min_el:
            continue
        if visible is not None and not visible(sa.moon.az, sa.moon.el):
            continue
        wa, wb = wx_at(series_me, t), wx_at(series_dx, t)
        pa = me.get("pol") or dx.default_pol(*my_loc)
        pb = other.get("pol") or dx.default_pol(*dx_loc)
        A = side(f, sa.moon.el_radio, wa, my_loc[0], h_me, pa)
        B = side(f, sb.moon.el_radio, wb, dx_loc[0], 0.0, pb)
        k = dx.link_at(t, me, my_loc, other, dx_loc, band, h_a=h_me, mode=mode,
                       atm_a=(A["a_db"], A["t_sky"]), atm_b=(B["a_db"], B["t_sky"]), offset_db=offset_db)
        kc = dx.link_at(t, me, my_loc, other, dx_loc, band, h_a=h_me, mode=mode,
                        atm_a=(A["a_clear_db"], A["t_sky_clear"]), atm_b=(B["a_clear_db"], B["t_sky_clear"]), offset_db=offset_db)
        if not k or not kc:
            continue
        diam = sa.moon.diam_deg
        echo = dx.snr_2500(me, me, f, sa.moon.dist_km, sa.moon.dist_km, diam, A["a_db"], A["a_db"], A["t_sky"])
        echo_c = dx.snr_2500(me, me, f, sa.moon.dist_km, sa.moon.dist_km, diam, A["a_clear_db"], A["a_clear_db"],
                             A["t_sky_clear"])
        out.append({"utc": t, "az_me": sa.moon.az, "az_dx": sb.moon.az, "me": A, "dx": B, "wx_me": wa, "wx_dx": wb,
                    "link": k, "clear": kc, "rx_db": k["snr_a_hears_b"], "tx_db": k["snr_b_hears_a"],
                    "rx_clear_db": kc["snr_a_hears_b"], "tx_clear_db": kc["snr_b_hears_a"],
                    "echo_db": echo["snr_db"], "echo_clear_db": echo_c["snr_db"],
                    "margin_db": k["margin_db"], "margin_clear_db": kc["margin_db"], "threshold_db": k["threshold_db"],
                    "a_link_db": A["a_db"] + B["a_db"], "wx_loss_rx_db": kc["snr_a_hears_b"] - k["snr_a_hears_b"],
                    "wx_loss_tx_db": kc["snr_b_hears_a"] - k["snr_b_hears_a"]})
    return out


def best_hours(rows: list[dict], within_db: float = 1.0, gap_min: float = 45.0) -> list[bool]:
    """Per row: True when its margin is within within_db of the best margin of its common Moon window (consecutive
    rows; a gap longer than gap_min starts a new window)."""
    flags = [False] * len(rows)
    start = 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or (rows[i]["utc"] - rows[i - 1]["utc"]).total_seconds() > gap_min * 60:
            seg = range(start, i)
            top = max(rows[j]["margin_db"] for j in seg)
            for j in seg:
                flags[j] = rows[j]["margin_db"] >= top - within_db
            start = i
    return flags


def windows(rows: list[dict], gap_min: float = 45.0) -> list[dict]:
    """Common Moon windows in rows, with their best moment."""
    out, cur = [], []
    for r in rows + [None]:
        if cur and (r is None or (r["utc"] - cur[-1]["utc"]).total_seconds() > gap_min * 60):
            b = max(cur, key=lambda x: x["margin_db"])
            out.append({"start": cur[0]["utc"], "end": cur[-1]["utc"], "best": b,
                        "wx_loss_max_db": max(max(x["wx_loss_rx_db"], x["wx_loss_tx_db"]) for x in cur)})
            cur = []
        if r is not None:
            cur.append(r)
    return out
