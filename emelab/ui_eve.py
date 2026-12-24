# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""♀ EVE tab — Venus Noise (VN): hearing the thermal noise of Venus with the station's own dish.

Ivan (18/12/2026): «a me interessa sentire il rumore di Venere … l'eco non ce la possiamo fare: solo rumore».
The tab shows Venus at the chosen moment (Magellan radar picture turned as it faces us, phase, position, distance),
the antenna temperature and Y expected band by band with the station's setups, the Sun in the sidelobes (Venus is
loudest at inferior conjunction, when it is also next to the Sun), the integration needed, and the calendar of the
best windows. Physics in emelab/venus.py, picture in emelab/venus_map.py. Assumed values in orange. No simulated data;
the dish never moves from here; time and zoom with buttons, never the mouse wheel."""
from __future__ import annotations

import functools
import html
import math
from datetime import datetime, timedelta, timezone

import numpy as np
import plotly.graph_objects as go
import streamlit as _st

from emelab import active, analysis, astro, atmos, i18n, sky, skydome, venus, venus_map, viewctl
from emelab.stations import band_label

st = i18n.wrap(_st)
S = _st.session_state
ASSUMED_COLOR = "#e8590c"
OK, WARN, BAD = "#2f9e44", "#f08c00", "#e03131"
BAND_COLORS = {"10G": "#1c7ed6", "24G": "#f76707", "47G": "#e03131", "76G": "#f2c200", "134G": "#2f9e44"}
SUN_SFU_ASSUMED = skydome.QUIET_SUN_SFU_15G4     # Sun at 15.4 GHz (SFU), the same as in the Sky dome — assumed
SIDE_RATIO_OK = 0.3              # Sun in the sidelobes at most 30 % of the Venus signal — assumed
ELONG_MIN = 5.0                  # and never closer than 5° to the Sun (first sidelobes, feed spillover) — assumed
BW_HZ_DEFAULT = 2e6              # measurement bandwidth of the radiometer when not set (Hz)
NEAR_DAYS = 60                   # days tried before and after a conjunction: Y falls to half within about 35
CAL_DAYS = 8 * 366
DEFAULT_SETUP = {"D_m": 2.4, "eta_ap": 0.55, "nf_db": 1.0}       # when a band has no setup: assumed
STEPS = (-30 * 1440, -1440, 1440, 30 * 1440)


def _o(txt: str, assumed: bool = True) -> str:
    return f"<span style='color:{ASSUMED_COLOR}'>{txt}</span>" if assumed else txt


def _station(D):
    stn = D.station() or {}
    if stn.get("lat") is None or stn.get("lon") is None:
        return None
    return float(stn["lat"]), float(stn["lon"]), float(stn.get("height_m") or 0.0)


def _setups(D) -> dict:
    """One setup per band (the one in use first), only bands the station has."""
    out, cur = {}, active.setup(D)
    for s in D.setups():
        k = active.band_key_of(s.get("band_ghz"))
        if k and (k not in out or (cur and s.get("id") == cur.get("id"))):
            out[k] = s
    return dict(sorted(out.items(), key=lambda kv: active.BAND_GHZ[kv[0]]))


def _bw_hz() -> float:
    try:
        from emelab import settings
        p = (settings.load_settings().get("noise") or {}).get("params") or {}
        return float(p.get("bw_hz") or BW_HZ_DEFAULT)
    except Exception:
        return BW_HZ_DEFAULT


def band_row(key: str, s: dict | None, v: venus.VenusNow, sfu: float, bw_hz: float) -> dict:
    """What a band hears from Venus at v: antenna temperature, Y, Sun in the sidelobes, seconds to 5σ."""
    f = active.BAND_GHZ[key]
    assumed = set()
    s = dict(s or {})
    for k, d in DEFAULT_SETUP.items():
        if not s.get(k):
            s[k] = d
            assumed.add(k)
    s.setdefault("band_ghz", f)
    D_m, eta = float(s["D_m"]), float(s["eta_ap"])
    hp = analysis.hpbw_of(s)
    el = max(v.el_radio, 5.0)
    a = atmos.slant_attenuation(atmos.zenith_attenuation(f, 15.0, 60.0)["total"], el)
    tsys = analysis.tsys_cold(s, atmos.sky_temperature(a, 15.0))["sys"]
    tb = venus.tb(f)
    dta = venus.delta_ta(f, D_m, eta, v.diam_arcsec, tb) * 10 ** (-a / 10)
    g_dbi = 10 * math.log10(eta * (math.pi * D_m * f * 1e9 / 2.99792458e8) ** 2)
    t_sun = sky.antenna_temp_disk(sky.sun_tb_from_flux(sfu, f), 0.533, f, D_m, eta, hp)
    side = venus.sun_sidelobe_k(t_sun, g_dbi, v.elong_deg)
    y_mdb = 1000 * 10 * math.log10(1 + dta / tsys)
    t5 = venus.t_to_snr(dta, tsys, bw_hz)
    # the Moon as a yardstick: the same dish on the Moon (mean temperature)
    t_moon = sky.antenna_temp_disk(sky.MOON_TB[sky.band_key(f)][0], 0.52, f, D_m, eta, hp)
    return {"key": key, "f": f, "D": D_m, "eta": eta, "hp": hp, "tsys": tsys, "tb": tb, "dta": dta, "y_mdb": y_mdb,
            "side": side, "t5": t5, "vs_moon_db": 10 * math.log10(dta / t_moon) if dta > 0 else None,
            "assumed": assumed, "tb_assumed": sky.band_key(f) in venus.VENUS_TB_ASSUMED or round(f) in venus.VENUS_TB_ASSUMED,
            "sun_ok": side <= SIDE_RATIO_OK * dta and v.elong_deg >= ELONG_MIN, "atm_db": a}


@_st.cache_data(ttl=6 * 3600, show_spinner=False)
def _calendar(lat: float, lon: float, h: float, day0: str):
    """Every 2 days at 12 UTC: (date, distance AU, diameter ″, elongation °, transit elevation °), and the inferior
    conjunctions in the period."""
    t0 = datetime.fromisoformat(day0)
    rows = []
    for i in range(0, CAL_DAYS, 2):
        v = venus.now(t0 + timedelta(days=i, hours=12), lat, lon, h)
        rows.append((t0 + timedelta(days=i), v.dist_au, v.diam_arcsec, v.elong_deg, 90 - abs(lat - v.dec)))
    return rows, venus.inferior_conjunctions(t0, CAL_DAYS / 365.25)


def windows(day0: datetime, conj, key: str, s: dict | None, lat, lon, h, sfu: float, bw_hz: float) -> list[dict]:
    """Around each inferior conjunction: the days with the Sun quiet enough in the sidelobes and Y ≥ 50 % of its
    best, split into the window before (evening Venus) and after (morning Venus) the conjunction. Every single day is
    tried: with one day in two the best day changed with the day the page was opened."""
    out = []
    for c in conj:
        noon = c.replace(tzinfo=None, hour=12, minute=0, second=0, microsecond=0)
        ys = []
        for i in range(-NEAR_DAYS, NEAR_DAYS + 1):
            t = noon + timedelta(days=i)
            if t < day0:
                continue
            v = venus.now(t, lat, lon, h)
            v.el_radio = astro.shown_el(90 - abs(lat - v.dec))             # at transit
            ys.append(((t - timedelta(hours=12), v.dist_au, v.diam_arcsec, v.elong_deg, v.el_radio), band_row(key, s, v, sfu, bw_hz)))
        if not ys:
            continue
        top = max(b["y_mdb"] for _, b in ys)
        for side, sel in (("before", [x for x in ys if x[0][0] < c.replace(tzinfo=None)]),
                          ("after", [x for x in ys if x[0][0] >= c.replace(tzinfo=None)])):
            good = [x for x in sel if x[1]["sun_ok"] and x[1]["y_mdb"] >= 0.5 * top]
            if not good:
                continue
            best = max(good, key=lambda x: x[1]["y_mdb"])
            out.append({"conj": c, "side": side, "from": good[0][0][0], "to": good[-1][0][0], "best": best[0][0],
                        "y_best": best[1]["y_mdb"], "dta": best[1]["dta"], "elong": best[0][3], "el": best[0][4],
                        "diam": best[0][2], "t5": best[1]["t5"]})
    return out


@_st.cache_data(ttl=6 * 3600, show_spinner=False)
def _windows(lat, lon, h, day0: str, key: str, setup: dict | None, sfu: float, bw_hz: float) -> list[dict]:
    conj = _calendar(lat, lon, h, day0)[1]
    return windows(datetime.fromisoformat(day0), conj, key, setup, lat, lon, h, sfu, bw_hz)


def _fmt_t(s: float) -> str:
    if not math.isfinite(s):
        return "∞"
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.1f} h"


# ---------------------------------------------------------------- page
def tab(D):
    pos = _station(D)
    st.markdown(f"### <img src='{venus.icon_uri()}' style='height:1.05em;vertical-align:-.15em'> EVE · Venus Noise (VN)", unsafe_allow_html=True)
    if not pos:
        st.info("Inserisci nominativo e locator nella scheda 🏠 Stazione: la scheda EVE parte dalla tua posizione.")
        return
    lat, lon, h = pos
    st.caption("Il rumore termico di Venere: un disco di circa un primo d'arco al massimo, a 620 K (10GHz), che con la "
               "parabola della stazione dà qualche centesimo o decimo di kelvin. Più vicina è Venere più rumore "
               "arriva, ma vicino alla congiunzione inferiore è anche accanto al Sole.")
    left, right = st.columns([1.0, 1.6], gap="large")
    with left:
        t = viewctl.time_bar("eve", steps=STEPS)
        v = venus.now(t, lat, lon, h)
        v.el_transit = next_top("venus", t, lat, lon, h)[1]
        up = st.radio("Orientamento", ["zenith", "north"], horizontal=True, key="eve_up",
                      format_func=lambda k: i18n.tr({"zenith": "Zenit in alto (come la vedi)",
                                                     "north": "Nord celeste in alto"}[k]),
                      label_visibility="collapsed")
        _picture(t, lat, lon, h, up, v)
    with right:
        _now_box(v)
        setups = _setups(D)
        bw = _bw_hz()
        sfu = SUN_SFU_ASSUMED
        _band_table(setups, v, sfu, bw)
        _calendar_box(D, setups, lat, lon, h, sfu, bw, t)
        _scale_box(setups, v, t, lat, lon, h)
    _measure_box(D, setups, lat, lon, h, sfu, bw)
    _stability_box(D, setups, lat, lon, h, sfu, bw)
    _windows_box(D, setups, lat, lon, h, sfu, bw)
    _method_box()


def name_places(feats, size, width, taken=()) -> list:
    """Top left corner of each name so that none covers another name, a point or what is already drawn (`taken`):
    right of its point, or the first free side. The disc turns, so no fixed side is right for long."""
    h, out = 18, []
    boxes = [(f["x"] - 3, f["y"] - 3, 6, 6) for f in feats] + list(taken)
    for i, f in enumerate(feats):
        w, x, y = width(f["name"]), f["x"], f["y"]
        spots = [(x + 6, y - 9), (x - 6 - w, y - 9), (x - w / 2, y - 4 - h), (x - w / 2, y + 4),
                 (x + 4, y - 4 - h), (x + 4, y + 4), (x - 4 - w, y - 4 - h), (x - 4 - w, y + 4)]
        spots = [p for p in spots if p[0] >= 4 and p[0] + w <= size - 4 and p[1] >= 0 and p[1] + h <= size] or spots

        def covered(p):
            return sum(max(0.0, min(p[0] + w, b[0] + b[2]) - max(p[0], b[0])) * max(0.0, min(p[1] + h, b[1] + b[3]) - max(p[1], b[1]))
                       for j, b in enumerate(boxes) if j != i)
        best = min(spots, key=covered)
        boxes.append((*best, w, h))
        out.append(best)
    return out


def _picture(t, lat, lon, h, up, v):
    from PIL import Image, ImageDraw, ImageFont
    img, info = venus_map.render(t, lat, lon, h, size=560, up=up)
    im = Image.fromarray(img)
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=15)
    except TypeError:
        font = ImageFont.load_default()
    xn, yn, vis = info["north"]
    taken = []
    if vis:
        taken.append((xn - 5, yn - 9, 12, 18))
        dr.text((xn - 5, yn - 9), "N", fill=(120, 200, 255), font=font, stroke_width=2, stroke_fill=(0, 0, 0))
    sx, sy = info["sun_dir"]
    r = math.hypot(sx, sy)
    if r > 1:
        n = info["size"]
        cx, cy = n / 2 + sx / r * n * 0.47, n / 2 + sy / r * n * 0.47
        dr.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=(255, 200, 40), outline=(255, 240, 160))
        tw = dr.textlength(i18n.tr("Sole"), font=font)
        tx, ty = min(max(cx - tw / 2, 4), n - tw - 4), cy + 9 if cy < n / 2 else cy - 26
        dr.text((tx, ty), i18n.tr("Sole"), fill=(255, 210, 60), font=font, stroke_width=2, stroke_fill=(0, 0, 0))
        taken += [(tx, ty, tw, 18), (cx - 7, cy - 7, 14, 14)]
    feats = info["features"]
    for m, (tx, ty) in zip(feats, name_places(feats, info["size"], lambda x: dr.textlength(x, font=font), taken), strict=True):
        dr.ellipse((m["x"] - 2.5, m["y"] - 2.5, m["x"] + 2.5, m["y"] + 2.5), outline=(255, 240, 200))
        dr.text((tx, ty), m["name"], fill=(255, 240, 200) if m["lit"] else (215, 200, 170), font=font,
                stroke_width=2, stroke_fill=(0, 0, 0))
    _st.image(im, width="stretch")
    lat0, lon0 = info["sub_obs"]
    st.caption(f"{t.astimezone().strftime('%d/%m/%Y %H:%M')} · " +
               i18n.tr("faccia verso la Terra") + f": {lon0 % 360:.0f}° E, {lat0:+z.0f}° · " +
               i18n.tr("illuminata") + f" {100 * v.illum:.0f} % · " +
               i18n.tr("ruota al contrario in 243 giorni") + ". " +
               i18n.tr("Superficie: mappa radar Magellan (NASA/JPL, PIA00255–PIA00256): le nuvole la nascondono alla "
                       "luce ma non alle microonde."))


def _venus_png(t, lat, lon, h) -> str:
    import base64
    import io
    from PIL import Image
    img, _ = venus_map.render(t, lat, lon, h, size=160, up="north")
    a = np.dstack([img, np.where(img.sum(axis=2) > 12, 255, 0).astype(np.uint8)])
    buf = io.BytesIO()
    Image.fromarray(a, "RGBA").save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _scale_box(setups, v, t, lat, lon, h):
    """Venus at its true apparent size inside the half-power beams of the station's dishes, with the Moon for
    comparison (Ivan 18/12: «una foto con angolo apparente di Venere e nostri HPBW»). Zoom with buttons."""
    keys = list(setups) or ["10G", "24G", "47G"]
    beams = [(k, _band_hp(setups, k) * 60) for k in keys]                       # arc-minutes
    try:
        moon = astro.sky(t, lat, lon, h).moon.diam_deg * 60
    except Exception:
        moon = 31.0
    st.markdown("<div style='font-weight:600;margin-top:4px'>🔭 " + html.escape(i18n.tr(
        "Venere in scala con i fasci a metà potenza delle tue parabole")) + "</div>", unsafe_allow_html=True)
    z = viewctl.zoom_bar("eve_scale")
    big = max([b for _, b in beams] + [moon]) / 2 * 1.12
    r = big / 2 ** z
    fig = go.Figure()
    th = np.linspace(0, 2 * np.pi, 361)

    def ring(d, color, name, dash=None, width=2):
        fig.add_trace(go.Scatter(x=d / 2 * np.cos(th), y=d / 2 * np.sin(th), mode="lines", name=name,
                                 line=dict(color=color, width=width, dash=dash), hoverinfo="name"))

    ring(moon, "#adb5bd", i18n.tr("Luna") + f" {moon:.0f}′", dash="dot")
    for k, b in beams:
        ring(b, BAND_COLORS.get(k, "#495057"), f"HPBW {band_label(k)} {b:.1f}′")
    d = v.diam_arcsec / 60
    fig.add_layout_image(dict(source=_venus_png(t, lat, lon, h), xref="x", yref="y", x=-d / 2 * 1.10,
                              y=d / 2 * 1.10, sizex=d * 1.10, sizey=d * 1.10,
                              sizing="stretch", layer="above"))
    fig.add_trace(go.Scatter(x=[0], y=[0], mode="markers", name=i18n.tr("Venere") + f" {v.diam_arcsec:.0f}″",
                             marker=dict(size=7, color="#f59f00", line=dict(color="#7f4f00", width=1)),
                             visible=True if z < 3 else "legendonly"))
    fig.update_layout(height=330, margin=dict(l=10, r=10, t=10, b=10), dragmode=False,
                      xaxis=dict(range=[-r, r], title=i18n.tr("primi d'arco (′)"), zeroline=False, scaleanchor="y", scaleratio=1),
                      yaxis=dict(range=[-r, r], zeroline=False), legend=dict(x=1.02, y=1),
                      plot_bgcolor="#0b1020")
    fig.update_xaxes(gridcolor="#1f2a44")
    fig.update_yaxes(gridcolor="#1f2a44")
    st.plotly_chart(fig, config=viewctl.CONFIG_NO_WHEEL, width="stretch", key="eve_scale_chart")
    hp10 = beams[0][1]
    st.caption(i18n.tr("Venere riempie") + f" {100 * (d / hp10) ** 2:.2f} % " + i18n.tr("del fascio a") +
               f" {band_label(beams[0][0])}: " + i18n.tr("per questo il segnale è così piccolo. Usa 🔍 + per vedere il disco."))


def _now_box(v: venus.VenusNow):
    m = st.columns([1.25, 1, 1, 0.9, 1, 1.15])
    m[0].metric("Distanza", f"{v.dist_au:.3f} AU", help=f"{v.dist_km / 1e6:,.1f} " + i18n.tr("milioni di km"))
    m[1].metric("Diametro", f"{v.diam_arcsec:.1f}″")
    m[2].metric("Dal Sole", f"{v.elong_deg:.1f}°", help=i18n.tr("Angolo Sole–Venere visto dalla stazione"))
    m[3].metric("Azimut", f"{v.az:.0f}°")
    m[4].metric("Elevazione", f"{v.el_radio:z.0f}°")
    m[5].metric("Luce (andata)", f"{v.light_time_s / 60:.1f} min",
                help=i18n.tr("Il rumore che senti adesso è partito da Venere questi minuti fa"))
    if v.el_radio <= 0:
        st.caption("🌑 " + i18n.tr("Venere è sotto l'orizzonte in questo momento: la tabella usa l'elevazione al "
                                   "prossimo passaggio in meridiano") + f" ({v.el_transit:.0f}°).")


def _band_table(setups, v, sfu, bw):
    if v.el_radio <= 0:
        import copy
        v = copy.copy(v)
        v.el_radio = v.el_transit
    keys = list(setups) or ["10G", "24G", "47G"]
    rows = [band_row(k, setups.get(k), v, sfu, bw) for k in keys]
    head = ["Banda", "Parabola", "T sistema", "T Venere", "ΔT antenna", "Y atteso", "rispetto alla Luna",
            "Sole nei lobi", "5σ in (teorico)"]
    th = "".join(f"<th style='text-align:right;padding:3px 10px'>{html.escape(i18n.tr(x))}</th>" for x in head)
    tr = ""
    for r in rows:
        a = r["assumed"]
        sun_col = OK if r["sun_ok"] else BAD
        tr += ("<tr>"
               f"<td style='padding:3px 10px;color:{BAND_COLORS.get(r['key'], '#000')};font-weight:600'>{band_label(r['key'])}</td>"
               f"<td style='text-align:right;padding:3px 10px'>{_o(f'{r['D']:.1f} m', 'D_m' in a)} · "
               f"{_o(f'η {100 * r['eta']:.0f} %', 'eta_ap' in a)}</td>"
               f"<td style='text-align:right;padding:3px 10px'>{_o(f'{r['tsys']:.0f} K', bool(a & {'nf_db'}))}</td>"
               f"<td style='text-align:right;padding:3px 10px'>{_o(f'{r['tb']:.0f} K', r['tb_assumed'])}</td>"
               f"<td style='text-align:right;padding:3px 10px;font-weight:600'>{r['dta']:.3f} K</td>"
               f"<td style='text-align:right;padding:3px 10px;font-weight:600'>{r['y_mdb']:.1f} mdB</td>"
               f"<td style='text-align:right;padding:3px 10px'>{r['vs_moon_db']:.0f} dB</td>"
               f"<td style='text-align:right;padding:3px 10px;color:{sun_col}'>{_o(f'{r['side']:.2f} K')}</td>"
               f"<td style='text-align:right;padding:3px 10px'>{_fmt_t(r['t5'])}</td></tr>")
    st.markdown(f"<table style='width:100%;border-collapse:collapse;font-size:0.92rem'><tr>{th}</tr>{tr}</table>",
                unsafe_allow_html=True)
    st.markdown(f"<span style='color:{ASSUMED_COLOR};font-size:0.82rem'>● " + html.escape(i18n.tr("presunto")) +
                " · " + html.escape(i18n.tr("atmosfera standard 15 °C, 60 %")) + " · " + html.escape(i18n.tr("Sole a 15.4 GHz")) + f" {sfu:.0f} SFU, " +
                html.escape(i18n.tr("lobi laterali dall'inviluppo ITU-R 29 − 25 log θ")) + " · " +
                html.escape(i18n.tr("5σ con commutazione ON/OFF e banda di misura")) +
                f" {bw / 1e6:g} MHz: " + html.escape(i18n.tr("il limite vero è la stabilità del guadagno")) +
                "</span>", unsafe_allow_html=True)


def _calendar_box(D, setups, lat, lon, h, sfu, bw, t):
    key = active.band(D) if active.band(D) in (setups or {}) else (next(iter(setups)) if setups else "10G")
    day0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    rows, conj = _calendar(lat, lon, h, day0.isoformat())
    s = setups.get(key)
    xs, ys, elong = [], [], []
    for r in rows:
        f = active.BAND_GHZ[key]
        ss = dict(DEFAULT_SETUP, **(s or {}))
        ss.setdefault("band_ghz", f)
        dta = venus.delta_ta(f, float(ss["D_m"]), float(ss["eta_ap"]), r[2])
        xs.append(r[0])
        ys.append(dta)
        elong.append(r[3])
    z = viewctl.zoom_bar("eve_cal")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=xs, y=ys, name=i18n.tr("ΔT di Venere") + f" {band_label(key)} (K)",
                             line=dict(color=BAND_COLORS.get(key), width=2.5)))
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=i18n.tr("finestra buona"),
                             marker=dict(symbol="square", size=12, color="rgba(64,192,87,0.35)")))
    fig.add_trace(go.Scatter(x=xs, y=elong, name=i18n.tr("distanza dal Sole") + " (°)", yaxis="y2",
                             line=dict(color="#fab005", width=1.5, dash="dot")))
    for c in conj:
        fig.add_vline(x=c.replace(tzinfo=None), line=dict(color="#868e96", width=1, dash="dash"))
        fig.add_annotation(x=c.replace(tzinfo=None), y=1, yref="paper", yanchor="bottom", text=c.strftime("%d/%m/%Y"),
                           showarrow=False, font=dict(size=11, color="#495057"))
    for x in _windows(lat, lon, h, day0.isoformat(), key, s, sfu, bw):
        fig.add_vrect(x0=x["from"], x1=x["to"] + timedelta(days=1), fillcolor="#40c057", opacity=0.18, line_width=0)
    fig.add_vline(x=t.replace(tzinfo=None), line=dict(color="#e03131", width=1.5))
    x0, x1 = xs[0], xs[-1]
    if z:
        span = (x1 - x0) / 2 ** z
        a = max(x0, min(x1 - span, t.replace(tzinfo=None) - span / 2))
        fig.update_xaxes(range=[a, a + span])
    fig.update_layout(height=330, margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=-0.18),
                      yaxis=dict(title="ΔT (K)", rangemode="tozero"),
                      yaxis2=dict(title=i18n.tr("distanza dal Sole") + " (°)", overlaying="y", side="right", range=[0, 50],
                                  tickmode="linear", tick0=0, dtick=10, showgrid=False),
                      dragmode=False)
    st.plotly_chart(fig, config=viewctl.CONFIG_NO_WHEEL, width="stretch")


def _windows_box(D, setups, lat, lon, h, sfu, bw):
    key = active.band(D) if active.band(D) in (setups or {}) else (next(iter(setups)) if setups else "10G")
    day0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    w = _windows(lat, lon, h, day0.isoformat(), key, setups.get(key), sfu, bw)
    st.markdown("#### 🗓️ " + i18n.tr("Finestre migliori") + f" · {band_label(key)}")
    if not w:
        st.caption(i18n.tr("Nessuna finestra nei prossimi anni con questi valori."))
        return
    th = "".join(f"<th style='text-align:left;padding:3px 10px'>{html.escape(i18n.tr(x))}</th>" for x in
                 ["Massima vicinanza", "Venere", "Dal", "Al", "Giorno migliore", "Y", "ΔT", "Dal Sole",
                  "Elevazione al transito", "Diametro"])
    tr = ""
    for x in w:
        tr += ("<tr>" + "".join(f"<td style='padding:3px 10px'>{c}</td>" for c in (
            x["conj"].strftime("%d/%m/%Y"),
            i18n.tr("della sera") if x["side"] == "before" else i18n.tr("del mattino"),
            x["from"].strftime("%d/%m/%Y"), x["to"].strftime("%d/%m/%Y"), "<b>" + x["best"].strftime("%d/%m/%Y") + "</b>",
            f"{x['y_best']:.1f} mdB", f"{x['dta']:.3f} K", f"{x['elong']:.0f}°", f"{x['el']:z.0f}°", f"{x['diam']:.0f}″")) +
            "</tr>")
    st.markdown(f"<table style='width:100%;border-collapse:collapse;font-size:0.92rem'><tr>{th}</tr>{tr}</table>",
                unsafe_allow_html=True)
    st.caption(i18n.tr("Finestra: Venere ad almeno 5° dal Sole, Sole nei lobi laterali sotto il 30 % del segnale di Venere e Y "
                       "almeno metà del massimo. Nei giorni di massima vicinanza Venere passa troppo vicina al Sole."))


def _method_box():
    with st.expander("📏 " + i18n.tr("Come si misura il rumore di Venere"), expanded=False):
        st.markdown(i18n.tr(
            "1. **Banda**: il segnale più forte rispetto al rumore di sistema è a 24GHz; a 10GHz il sistema è più "
            "stabile e Venere è più calda (620 K).\n"
            "2. **Scansione in deriva**: premi «Prepara una scansione», porta la parabola all'AZ/EL indicato con "
            "l'inseguimento spento e lasciala ferma: Venere passa nel fascio da sola. Non serve "
            "inseguire Venere.\n"
            "3. **Stabilità**: Y atteso va da pochi millesimi a circa due centesimi di dB; il guadagno di LNA e transverter deve restare "
            "stabile entro 0,001 dB durante la scansione (LNA in temperatura, niente sole diretto sull'illuminatore). "
            "La deriva lenta e lineare la toglie il calcolo.\n"
            "4. **Quante**: ogni scansione dà Y con il suo errore; la media pesata di molte scansioni arriva a 5σ.\n"
            "5. **Precedente**: DL0SHF con 7 m a 10GHz (gennaio 2014) ha misurato 0,03 dB, in accordo con le "
            "previsioni (portia.astrophysik.uni-kiel.de). Eco: il 17/10/2026 Dwingeloo (25 m, 1299.5 MHz) ha "
            "trasmesso e Effelsberg, Stockert, Westerbork e Lovell hanno ricevuto «VENUS ECHO» (Open Research "
            "Institute, EVE2026): servono antenne da 20–100 m, per una 2,4 m resta il rumore."))


# ---------------------------------------------------------------- measurement (drift scans)
def _frag(run_every):
    f = getattr(_st, "fragment", None)
    return f(run_every=run_every) if f else (lambda fn: fn)


def _radiometer():
    """The same RSP1A radiometer as ☀️ Sun/Moon Noise (one reader for the whole app)."""
    try:
        from emelab import sdrconnect as sc, ui_noise
        cfg = ui_noise.load_cfg()
        return sc.radiometer(cfg["host"], int(cfg["port"]), sc.Params.from_dict(cfg["params"]), cfg["source"] == "demo")
    except Exception:
        return None


def _scans() -> list[dict]:
    from emelab import settings
    return list(settings.load_settings().get("eve_scans") or [])


def _save_scans(sc_list: list[dict]):
    from emelab import settings
    settings.save_settings(eve_scans=sc_list[-200:])


TARGETS = {"venus": "🟡 Venere", "moon": "🌙 Luna", "taua": "Tau A", "casa": "Cas A", "cyga": "Cyg A"}
TARGET_HELP = {"venus": "il bersaglio vero", "moon": "segnale forte: controlla che la catena funzioni",
               "taua": "la radiosorgente più forte: la prima prova", "casa": "più debole di Tau A, sempre sopra l'orizzonte",
               "cyga": "la più debole delle tre: la prova generale"}


def _tsys(s: dict, f: float, el: float) -> tuple[float, float]:
    """Cold-sky system temperature (K) at elevation el and the one-way atmospheric loss (dB)."""
    a = atmos.slant_attenuation(atmos.zenith_attenuation(f, 15.0, 60.0)["total"], max(el, 5.0))
    return analysis.tsys_cold(s, atmos.sky_temperature(a, 15.0))["sys"], a


def target_now(tk: str, t: datetime, lat, lon, h) -> dict:
    """Where the target is: az, radio elevation, size (deg) and whether it is a uniform disk."""
    if tk == "venus":
        v = venus.now(t, lat, lon, h)
        return {"az": v.az, "el": v.el_radio, "size": v.diam_arcsec / 3600, "disk": True}
    if tk == "moon":
        m = astro.sky(t, lat, lon, h).moon
        return {"az": m.az, "el": m.el_radio, "size": m.diam_deg, "disk": True}
    from emelab import radio_sources as rs
    src = rs.SOURCES[tk]
    az, _, el = rs.altaz(src, t, lat, lon, h)
    return {"az": az, "el": el, "size": src.size_arcmin / 60, "disk": False}


def next_top(tk: str, t: datetime, lat, lon, h) -> tuple[datetime, float]:
    """The next highest point of the target after t: time and radio elevation. One value for the whole page."""
    hour = t.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)       # searched once an hour
    at = (float(lat), float(lon), float(h or 0))
    r = _next_top(tk, hour, *at)
    return r if r[0] >= t else _next_top(tk, hour + timedelta(hours=1), *at)


@functools.lru_cache(maxsize=64)
def _next_top(tk, hour, lat, lon, h):
    from emelab import radio_sources as rs
    if tk in rs.SOURCES:
        return rs.transit(rs.SOURCES[tk], hour, lat, lon, h)

    def el_at(when):
        return target_now(tk, when, lat, lon, h)["el"]
    top = astro.culmination(el_at, hour)                               # to the minute, as in the Moon tab
    return top, el_at(top)


def target_expected(tk: str, key: str, s: dict | None, t: datetime, lat, lon, h, sfu: float, bw: float) -> dict:
    """Expected antenna temperature and Y of the target for the band (at its next highest point when it is low)."""
    f = active.BAND_GHZ[key]
    ss = dict(DEFAULT_SETUP, **(s or {}))
    ss.setdefault("band_ghz", f)
    hp = analysis.hpbw_of(ss)
    pos = target_now(tk, t, lat, lon, h)
    el = pos["el"]
    if el < 10:
        el = next_top(tk, t, lat, lon, h)[1]
    tsys, a = _tsys(ss, f, el)
    D_m, eta = float(ss["D_m"]), float(ss["eta_ap"])
    if tk == "venus":
        dta = venus.delta_ta(f, D_m, eta, pos["size"] * 3600)
    elif tk == "moon":
        dta = sky.antenna_temp_disk(sky.MOON_TB[sky.band_key(f)][0], pos["size"], f, D_m, eta, hp)
    else:
        from emelab import radio_sources as rs
        dta = rs.delta_ta(rs.SOURCES[tk], f, D_m, eta, hp, t)
    dta *= 10 ** (-a / 10)
    return {"dta": dta, "y_mdb": 1000 * 10 * math.log10(1 + dta / tsys), "tsys": tsys, "el": el,
            "fwhm_deg": __import__("emelab.venus_scan", fromlist=["x"]).effective_fwhm_deg(hp, pos["size"], pos["disk"])}


def _dec_of(tk, t) -> float:
    if tk == "venus":
        g = venus.geocentric(t)[0]
        return math.degrees(math.asin(g[2] / np.linalg.norm(g)))
    if tk == "moon":
        return astro.sky(t, 0.0, 0.0).moon.dec
    from emelab import radio_sources as rs
    return rs.SOURCES[tk].dec_deg


def _prepare(lat, lon, h, fwhm_deg, key, tk):
    from emelab import venus_scan
    p = venus_scan.plan(datetime.now(timezone.utc), lat, lon, h, fwhm_deg,
                        pos=lambda dt: (lambda q: (q["az"], q["el"]))(target_now(tk, dt, lat, lon, h)))
    _arm_mask()                              # the spur mask is decided again before the recording starts
    S["eve_plan"] = {"tc": p.tc.isoformat(), "t0": p.t0.isoformat(), "t1": p.t1.isoformat(), "az": p.az, "el": p.el,
                     "fwhm_s": p.fwhm_s, "band": key, "hp": fwhm_deg, "target": tk}


def _cancel():
    S.pop("eve_plan", None)


def _forget(i):
    s = _scans()
    if 0 <= i < len(s):
        s.pop(i)
        _save_scans(s)


def _band_hp(setups, key):
    s = dict(DEFAULT_SETUP, **(setups.get(key) or {}))
    s.setdefault("band_ghz", active.BAND_GHZ[key])
    return analysis.hpbw_of(s)


def _measure_box(D, setups, lat, lon, h, sfu, bw):
    key = active.band(D) if active.band(D) in (setups or {}) else (next(iter(setups)) if setups else "10G")
    st.markdown(f"#### 📡 {i18n.tr('Misura del rumore di Venere')} · {band_label(key)}")
    st.caption("Scansione in deriva: parcheggi la parabola (inseguimento OFF) dove Venere passerà, la Terra gira e "
               "Venere attraversa il fascio. EMELab legge l'RSP1A come in Sun/Moon Noise, toglie la deriva lenta e "
               "misura la gobba. Ogni scansione dà un Y con il suo errore; sommandone tante l'errore scende. "
               "EMELab non muove mai la parabola.")
    if S.get("eve_plan"):                       # a scan in progress keeps its target
        S["eve_target"] = S["eve_plan"].get("target", "venus")
    S.setdefault("eve_target", "venus")
    tk = st.radio("Bersaglio", list(TARGETS), key="eve_target", horizontal=True,
                  format_func=lambda k: i18n.tr(TARGETS[k]), disabled=bool(S.get("eve_plan")))
    now = datetime.now(timezone.utc)
    rows = []
    for k in TARGETS:
        e = target_expected(k, key, setups.get(key), now, lat, lon, h, sfu, bw)
        p = target_now(k, now, lat, lon, h)
        rows.append((k, e, p))
    _targets_table(rows, key, lat, lon, h)
    exp = next(e for k, e, _ in rows if k == tk)
    pos = next(p for k, _, p in rows if k == tk)
    _bw_box(tk, exp["fwhm_deg"])
    c = st.columns([1.05, 1.6, 1.15], gap="medium")
    with c[0]:
        _plan_box(key, exp["fwhm_deg"], lat, lon, h, pos, tk)
    with c[1]:
        _scan_chart(key, tk)
    with c[2]:
        _results(key, exp, tk)


def _targets_table(rows, key, lat, lon, h):
    now = datetime.now(timezone.utc)
    th = "".join(f"<th style='text-align:left;padding:2px 10px'>{html.escape(i18n.tr(x))}</th>" for x in
                 ["Bersaglio", "Adesso", "Prossimo punto più alto", "ΔT antenna", "Y atteso", "A cosa serve"])
    tr = ""
    for k, e, p in rows:
        top, el = next_top(k, now, lat, lon, h)
        hi = f"{top.astimezone():%d/%m %H:%M} · {el:z.0f}°"
        now_txt = f"AZ {p['az']:.0f}° EL {p['el']:z.0f}°" if p["el"] > 0 else i18n.tr("sotto l'orizzonte")
        assumed = k != "venus"
        bold = "font-weight:600;" if k == S.get("eve_target") else ""
        dt_txt = f"{e['dta']:.3f} K" if e["dta"] < 10 else f"{e['dta']:.0f} K"
        y_txt = f"{e['y_mdb']:.1f} mdB" if e["y_mdb"] < 100 else f"{e['y_mdb'] / 1000:.2f} dB"
        tr += (f"<tr style='{bold}'><td style='padding:2px 10px'>{html.escape(i18n.tr(TARGETS[k]))}</td>"
               f"<td style='padding:2px 10px'>{now_txt}</td><td style='padding:2px 10px'>{hi}</td>"
               f"<td style='padding:2px 10px'>{_o(dt_txt, assumed)}</td>"
               f"<td style='padding:2px 10px'>{_o(y_txt, assumed)}</td>"
               f"<td style='padding:2px 10px;color:#868e96'>{html.escape(i18n.tr(TARGET_HELP[k]))}</td></tr>")
    st.markdown(f"<table style='width:100%;border-collapse:collapse;font-size:0.9rem'><tr>{th}</tr>{tr}</table>",
                unsafe_allow_html=True)
    st.markdown(f"<span style='color:{ASSUMED_COLOR};font-size:0.8rem'>● " + html.escape(i18n.tr(
        "presunto: flussi di Baars et al. 1977 con il calo secolare di Cas A e Tau A; Luna a temperatura media; sotto i 10° di elevazione ΔT e Y sono quelli del prossimo punto più alto")) +
        " · " + html.escape(i18n.tr("atmosfera standard 15 °C, 60 %")) + "</span>", unsafe_allow_html=True)


@_frag(2)
def _plan_box(key, hp, lat, lon, h, pos, tk):
    rad = _radiometer()
    w = rad.window(2) if rad else None
    if rad and w:
        st.markdown(f"🟢 RSP1A · {w['db']:.3f} dBFS")
    else:
        st.markdown("🔴 " + i18n.tr("RSP1A non collegato: apri SDRconnect come per ☀️ Sun/Moon Noise."))
    pl = S.get("eve_plan")
    now = datetime.now(timezone.utc)
    if not pl:
        low = pos["el"] < 5
        if low:
            st.info(i18n.tr("Il bersaglio è sotto l'orizzonte o troppo basso adesso."))
        elif tk == "venus" and venus.now(now, lat, lon, h).elong_deg < ELONG_MIN:
            st.warning(i18n.tr("Venere è troppo vicina al Sole adesso."))
        st.button("🎯 " + i18n.tr("Prepara una scansione"), key="eve_prep", type="primary", width="stretch",
                  on_click=_prepare, args=(lat, lon, h, hp, key, tk), disabled=low)
        st.caption(i18n.tr("Ti dico dove parcheggiare la parabola e a che ora il bersaglio passa al centro del fascio") +
                   f" ({i18n.tr('larghezza della gobba')} {hp:.2f}°).")
        return
    tc, t0, t1 = (datetime.fromisoformat(pl[k]) for k in ("tc", "t0", "t1"))
    st.markdown(f"<div style='font-size:1.35rem;font-weight:600'>AZ {pl['az']:.2f}° · EL {pl['el']:z.2f}°</div>",
                unsafe_allow_html=True)
    st.caption(i18n.tr(TARGETS[pl.get("target", "venus")]) + " · " +
               i18n.tr("Inseguimento OFF, parabola ferma qui. Al centro del fascio alle") +
               f" {tc.astimezone().strftime('%H:%M:%S')} · " + i18n.tr("registrazione") +
               f" {t0.astimezone().strftime('%H:%M:%S')}–{t1.astimezone().strftime('%H:%M:%S')}")
    if now < t0:
        st.progress(0.0, text=i18n.tr("Parcheggia la parabola: si parte tra") + f" {(t0 - now).total_seconds():.0f} s")
    elif now < t1:
        f = (now - t0).total_seconds() / (t1 - t0).total_seconds()
        st.progress(min(1.0, f), text="⏺ " + i18n.tr("Registrazione") +
                    f" · {(tc - now).total_seconds():+z.0f} s " + i18n.tr("al centro"))
        if rad:
            _show_quality(rad.quality(t0))
    else:
        _finish_scan(pl, rad)
    st.button("✖ " + i18n.tr("Annulla la scansione"), key="eve_cancel", on_click=_cancel, width="stretch")


def _finish_scan(pl, rad):
    from emelab import venus_scan
    tc, t0, t1 = (datetime.fromisoformat(pl[k]) for k in ("tc", "t0", "t1"))
    S.pop("eve_plan", None)
    if rad is None:
        S["eve_msg"] = i18n.tr("Nessuna lettura dell'RSP1A durante la scansione.")
        return
    with rad._lock:
        r = [x for x in rad.readings if t0 <= x[0] <= t1]
    t = np.array([(x[0] - tc).total_seconds() for x in r])
    db = np.array([x[1] for x in r])
    f = venus_scan.fit(t, db, 0.0, pl["fwhm_s"])
    if not f:
        S["eve_msg"] = i18n.tr("Troppe poche letture per questa scansione.")
        return
    qd = rad.quality(t0, t1)
    sc_list = _scans()
    step = max(1, len(t) // 400)
    sc_list.append({"band": pl["band"], "target": pl.get("target", "venus"), "tc": pl["tc"], "az": pl["az"], "el": pl["el"], "y_mdb": round(f["y_mdb"], 3),
                    "err_mdb": round(f["err_mdb"], 3), "n": f["n"], "fwhm_s": pl["fwhm_s"], "q": qd,
                    "x": [round(float(a), 3) for a in (t / pl["fwhm_s"])[::step]],
                    "db": [round(float(a), 4) for a in db[::step]]})
    _save_scans(sc_list)
    S["eve_msg"] = i18n.tr("Scansione salvata") + f": Y {f['y_mdb']:.1f} ± {f['err_mdb']:.1f} mdB"
    S["eve_msg_q"] = qd


@_frag(4)
def _scan_chart(key, tk):
    from emelab import venus_scan
    fig = go.Figure()
    pl = S.get("eve_plan")
    rad = _radiometer()
    title = ""
    if pl and rad:
        tc, t0 = datetime.fromisoformat(pl["tc"]), datetime.fromisoformat(pl["t0"])
        with rad._lock:
            r = [x for x in rad.readings if x[0] >= t0]
        if r:
            x = [(a[0] - tc).total_seconds() / pl["fwhm_s"] for a in r]
            y = np.array([a[1] for a in r])
            fig.add_trace(go.Scatter(x=x, y=1000 * (y - np.median(y)), mode="lines", name=i18n.tr("adesso"),
                                     line=dict(color=BAND_COLORS.get(key), width=1)))
        title = i18n.tr("Scansione in corso")
    else:
        mine = [s for s in _scans() if s.get("band") == key and s.get("target", "venus") == tk and s.get("x")]
        if mine:
            # every scan of the band, each without its own baseline, averaged in bins of 0.1 beam
            bins = np.arange(-2.0, 2.05, 0.1)
            acc = np.zeros(len(bins) - 1)
            cnt = np.zeros(len(bins) - 1)
            for s in mine:
                x = np.array(s["x"])
                d = np.array(s["db"])
                f = venus_scan.fit(x * s["fwhm_s"], d, 0.0, s["fwhm_s"])
                if not f:
                    continue
                gx = np.exp(-4 * math.log(2) * f["x"] ** 2)
                base = f["curve"] - 10 * np.log10(1 + (10 ** (f["y_mdb"] / 10000) - 1) * gx)
                rel = 1000 * (d - base)
                k = np.digitize(x, bins) - 1
                m = (k >= 0) & (k < len(acc))
                np.add.at(acc, k[m], rel[m])
                np.add.at(cnt, k[m], 1)
            xc = (bins[:-1] + bins[1:]) / 2
            yy = np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan)
            fig.add_trace(go.Bar(x=xc, y=yy, name=i18n.tr("media delle scansioni"),
                                 marker_color=BAND_COLORS.get(key), opacity=0.55))
            comb = venus_scan.combine([s for s in mine])
            if comb:
                xs = np.linspace(-2, 2, 200)
                fig.add_trace(go.Scatter(x=xs, y=comb["y_mdb"] * np.exp(-4 * math.log(2) * xs ** 2),
                                         name=i18n.tr("misurato"), line=dict(color="#212529", width=2)))
            title = i18n.tr("Media di") + f" {len(mine)} " + i18n.tr("scansioni")
    if fig.data:
        fig.add_vline(x=0, line=dict(color="#868e96", width=1, dash="dash"))
    fig.update_layout(height=290, margin=dict(l=10, r=10, t=30, b=10), title=dict(text=title, font=dict(size=13)),
                      xaxis=dict(title=i18n.tr("fasci dal centro"), range=[-2.1, 2.1]),
                      yaxis=dict(title="mdB"), legend=dict(orientation="h", y=-0.3), dragmode=False)
    if not fig.data:
        fig.add_annotation(text=i18n.tr("Nessuna scansione ancora"), x=0, y=0.5, yref="paper", showarrow=False,
                           font=dict(size=14, color="#868e96"))
    st.plotly_chart(fig, config=viewctl.CONFIG_NO_WHEEL, width="stretch", key="eve_scan_chart")


def _results(key, exp, tk):
    from emelab import venus_scan
    if S.get("eve_msg"):
        st.success(S.pop("eve_msg"))
        _show_quality(S.pop("eve_msg_q", None))
    mine = [s for s in _scans() if s.get("band") == key and s.get("target", "venus") == tk]
    comb = venus_scan.combine(mine)
    m = st.columns(2)
    m[0].metric("Y atteso", f"{exp['y_mdb']:.1f} mdB" if exp["y_mdb"] < 100 else f"{exp['y_mdb'] / 1000:.2f} dB",
                help=i18n.tr("Per la configurazione in uso e il bersaglio scelto"))
    if comb:
        col = OK if comb["snr"] >= 5 else (WARN if comb["snr"] >= 3 else BAD)
        m[1].metric("Y misurato", f"{comb['y_mdb']:.1f} ± {comb['err_mdb']:.1f} mdB" if comb["y_mdb"] < 100 else
                    f"{comb['y_mdb'] / 1000:.3f} ± {comb['err_mdb'] / 1000:.3f} dB",
                    help=f"{comb['n']} " + i18n.tr("scansioni"))
        st.markdown(f"<span style='color:{col};font-weight:600'>SNR {comb['snr']:.1f}σ</span> · " +
                    html.escape(i18n.tr("scansioni")) + f": {comb['n']}", unsafe_allow_html=True)
        if comb["snr"] < 5 and mine:
            e1 = float(np.median([s["err_mdb"] for s in mine]))
            n = venus_scan.scans_needed(exp["y_mdb"], e1)
            st.caption(i18n.tr("Con scansioni come queste per 5σ ne servono circa") + f" {n}.")
    else:
        m[1].metric("Y misurato", "—")
    if mine:
        rows = "".join(
            f"<tr><td style='padding:1px 8px'>{datetime.fromisoformat(x['tc']).astimezone().strftime('%d/%m %H:%M')}</td>"
            f"<td style='padding:1px 8px;text-align:right'>{x['y_mdb']:.1f} ± {x['err_mdb']:.1f}</td>"
            f"<td style='padding:1px 8px;text-align:right'>{x['el']:z.0f}°</td></tr>" for x in reversed(mine[-8:]))
        st.markdown("<table style='font-size:0.85rem;border-collapse:collapse'><tr><th style='padding:1px 8px'>" +
                    html.escape(i18n.tr("Ora")) + "</th><th style='padding:1px 8px'>Y (mdB)</th><th style='padding:1px 8px'>EL"
                    "</th></tr>" + rows + "</table>", unsafe_allow_html=True)
        allsc = _scans()
        last = max(i for i, x in enumerate(allsc) if x.get("band") == key and x.get("target", "venus") == tk)
        st.button("🗑 " + i18n.tr("Togli l'ultima scansione"), key="eve_del_last", on_click=_forget, args=(last,))


# ---------------------------------------------------------------- gain-stability test (cold sky, long record)
STAB_TARGETS = ("venus", "taua", "casa", "cyga")
SIDEREAL_DEG_S = 360 / 86164.0905
LEVEL_TXT = {"ok": ("🟢", "alla portata"), "hard": ("🟠", "possibile ma lunga"), "no": ("🔴", "fuori portata")}


def _stab_run() -> dict | None:
    from emelab import settings
    return settings.load_settings().get("eve_stab_run") or None


def _stab_results() -> list[dict]:
    from emelab import settings
    return list(settings.load_settings().get("eve_stab_results") or [])


def _stab_start(dur_min: int, key: str):
    from emelab import settings
    _arm_mask()
    settings.save_settings(eve_stab_run={"t0": datetime.now(timezone.utc).isoformat(), "dur_min": int(dur_min),
                                         "band": key})


def _stab_cancel():
    from emelab import settings
    settings.save_settings(eve_stab_run=None)


def _stab_stop():
    S["eve_stab_stop"] = True


def _scan_geometry(tk: str, fwhm_deg: float, t: datetime) -> tuple[float, float]:
    """Bump width (s) and scan length (s) of a drift scan on the target: the sky drifts at 15.04″/s · cos δ."""
    from emelab import venus_scan
    rate = SIDEREAL_DEG_S * max(0.05, math.cos(math.radians(_dec_of(tk, t))))
    fwhm_s = fwhm_deg / rate
    return fwhm_s, 2 * venus_scan.LEAD_BEAMS * fwhm_s


def stability_analysis(readings, t0, t1, key: str, s: dict | None, bw: float, lat, lon, h, sfu: float) -> dict | None:
    """Everything the test shows: Allan deviation, drift, and per target the error of one empty scan and the
    scans/hours needed for 5σ."""
    from emelab import gain_stability as gs
    t, db = gs.to_series(readings, t0, t1)
    if t.size < 60:
        return None
    now = datetime.now(timezone.utc)
    targets = {}
    for tk in STAB_TARGETS:
        e = target_expected(tk, key, s, now, lat, lon, h, sfu, bw)
        fwhm_s, scan_s = _scan_geometry(tk, e["fwhm_deg"], now)
        f = gs.scan_floor(t, db, scan_s, fwhm_s)
        if not f:
            targets[tk] = {"y_mdb": e["y_mdb"], "scan_s": scan_s, "short": True}
            continue
        v = gs.verdict(e["y_mdb"], f["sigma_mdb"], scan_s)
        targets[tk] = {"y_mdb": e["y_mdb"], "scan_s": scan_s, "sigma_mdb": f["sigma_mdb"],
                       "formal_mdb": f["formal_mdb"], "drift_factor": f["drift_factor"],
                       "windows": f["independent"], **v}
    dt = float(np.median(np.diff(t))) if t.size > 1 else 1.0
    return {"t0": t0.isoformat(), "t1": (t1 or now).isoformat(), "band": key, "bw_hz": bw, "n": int(t.size),
            "dur_s": float(t[-1] - t[0]), "dt_s": dt, "allan": [list(a) for a in gs.allan(t, db)],
            "drift_mdb_min": gs.drift_mdb_per_min(t, db), "rms_mdb": float(np.std(db) * 1000),
            "white_mdb": gs.ideal_mdb(bw, dt), "targets": targets}


def _stability_box(D, setups, lat, lon, h, sfu, bw):
    key = active.band(D) if active.band(D) in (setups or {}) else (next(iter(setups)) if setups else "10G")
    st.markdown(f"#### 🧪 {i18n.tr('Test di stabilità del guadagno')} · {band_label(key)}")
    st.caption(i18n.tr(
        "Per sentire millesimi di dB il guadagno deve restare fermo per la durata di una scansione. Parcheggia la "
        "parabola sul cielo freddo (la vista ❄️ Cold Sky in Sun/Moon Noise ti dà il punto), inseguimento OFF, catena "
        "accesa da almeno mezz'ora, guadagno dell'RSP1A fisso. EMELab registra, taglia la registrazione in pezzi "
        "lunghi come una scansione e li tratta come scansioni vere: quello che misura dove non c'è niente è l'errore "
        "di una scansione, deriva compresa. EMELab non muove mai la parabola."))
    _stab_live(key, dict(setups.get(key) or {}), bw, lat, lon, h, sfu)


@_frag(5)
def _stab_live(key, s, bw, lat, lon, h, sfu):
    from emelab import settings
    rad = _radiometer()
    run = _stab_run()
    now = datetime.now(timezone.utc)
    if not run:
        c = st.columns([1, 1, 2.2])
        dur = c[0].selectbox("Durata", [30, 60, 120], index=1, key="eve_stab_dur",
                             format_func=lambda m: f"{m} min")
        ok = bool(rad and rad.window(2))
        c[1].markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
        c[1].button("▶ " + i18n.tr("Avvia il test"), key="eve_stab_go", type="primary", width="stretch",
                    on_click=_stab_start, args=(dur, key), disabled=not ok)
        if not ok:
            c[2].markdown("🔴 " + i18n.tr("RSP1A non collegato: apri SDRconnect come per ☀️ Sun/Moon Noise."))
        res = [r for r in _stab_results() if r.get("band") == key]
        if res:
            _stab_show(res[-1])
        return
    t0 = datetime.fromisoformat(run["t0"])
    t1 = t0 + timedelta(minutes=run["dur_min"])
    el = (now - t0).total_seconds()
    stop = S.pop("eve_stab_stop", False)
    if now >= t1 or stop:
        res = None
        if rad is not None:
            with rad._lock:
                r = list(rad.readings)
            res = stability_analysis(r, t0, min(now, t1), run.get("band", key), s, bw, lat, lon, h, sfu)
            if res:
                res["q"] = rad.quality(t0, min(now, t1))
        settings.save_settings(eve_stab_run=None)
        if res:
            settings.save_settings(eve_stab_results=(_stab_results() + [res])[-20:])
            S["eve_stab_msg"] = i18n.tr("Test finito") + f": {res['dur_s'] / 60:.0f} min, {res['n']} " + \
                i18n.tr("letture")
        else:
            S["eve_stab_msg"] = i18n.tr("Troppe poche letture per il test.")
        st.rerun(scope="fragment")
        return
    c = st.columns([2.2, 1, 1])
    c[0].progress(min(1.0, el / (run["dur_min"] * 60)),
                  text="⏺ " + i18n.tr("Registrazione del cielo freddo") + f" · {el / 60:.0f}/{run['dur_min']} min")
    c[1].button("⏹ " + i18n.tr("Ferma e analizza"), key="eve_stab_stop_b", on_click=_stab_stop, width="stretch",
                disabled=el < 600)
    c[2].button("✖ " + i18n.tr("Annulla"), key="eve_stab_cancel", on_click=_stab_cancel, width="stretch")
    if rad is not None:
        with rad._lock:
            r = [x for x in rad.readings if x[0] >= t0]
        if len(r) > 2:
            step = max(1, len(r) // 1500)
            y = np.array([x[1] for x in r[::step]])
            fig = go.Figure(go.Scatter(x=[x[0] for x in r[::step]], y=1000 * (y - np.median(y)), mode="lines",
                                       line=dict(color=BAND_COLORS.get(key), width=1)))
            fig.update_layout(height=220, margin=dict(l=10, r=10, t=10, b=10), yaxis=dict(title="mdB"),
                              dragmode=False, showlegend=False)
            st.plotly_chart(fig, config=viewctl.CONFIG_NO_WHEEL, width="stretch", key="eve_stab_live")
        _show_quality(rad.quality(t0))
    st.caption(i18n.tr("Tieni EMELab aperta durante il test: le letture restano in memoria (fino a 4 ore)."))


def _stab_show(res: dict):
    from emelab import gain_stability as gs
    if S.get("eve_stab_msg"):
        st.success(S.pop("eve_stab_msg"))
    key = res["band"]
    t0 = datetime.fromisoformat(res["t0"]).astimezone()
    _show_quality(res.get("q"))
    st.caption(i18n.tr("Ultimo test") + f": {t0.strftime('%d/%m %H:%M')} · {res['dur_s'] / 60:.0f} min · "
               f"{res['n']} " + i18n.tr("letture") + f" · {i18n.tr('banda')} {res['bw_hz'] / 1e6:.2f} MHz")
    c = st.columns([1.25, 1.0], gap="large")
    with c[0]:
        fig = go.Figure()
        al = res.get("allan") or []
        if al:
            tau = [a[0] for a in al]
            fig.add_trace(go.Scatter(x=tau, y=[a[1] for a in al], mode="lines+markers", name=i18n.tr("misurato"),
                                     line=dict(color=BAND_COLORS.get(key), width=2)))
            fig.add_trace(go.Scatter(x=tau, y=[gs.ideal_mdb(res["bw_hz"], x) for x in tau], mode="lines",
                                     name=i18n.tr("solo rumore (ideale)"), line=dict(color="#868e96", dash="dot")))
        sv = res["targets"].get("venus", {}).get("scan_s")
        if sv:
            fig.add_vline(x=sv, line=dict(color="#e8590c", dash="dash", width=1))
            fig.add_annotation(x=math.log10(sv), y=1, yref="paper", text=i18n.tr("una scansione"),
                               showarrow=False, font=dict(size=11, color="#e8590c"), xanchor="right")
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=30, b=10), dragmode=False,
                          title=dict(text=i18n.tr("Deviazione di Allan"), font=dict(size=13)),
                          xaxis=dict(type="log", title=i18n.tr("tempo di media (s)")),
                          yaxis=dict(type="log", title="mdB"), legend=dict(orientation="h", y=-0.3))
        st.plotly_chart(fig, config=viewctl.CONFIG_NO_WHEEL, width="stretch", key="eve_stab_allan")
    with c[1]:
        m = st.columns(2)
        m[0].metric(i18n.tr("Deriva"), f"{res['drift_mdb_min']:+z.1f} mdB/min",
                    help=i18n.tr("Pendenza della registrazione intera"))
        tv = res["targets"].get("venus", {})
        if tv.get("sigma_mdb"):
            m[1].metric(i18n.tr("Errore di una scansione"), f"{tv['sigma_mdb']:.2f} mdB",
                        help=i18n.tr("Scarto del Y su pezzi vuoti lunghi come una scansione su Venere; "
                                     "solo rumore sarebbe") + f" {tv['formal_mdb']:.2f} mdB")
            fx = tv["drift_factor"]
            col = OK if fx < 1.5 else (WARN if fx < 3 else BAD)
            st.markdown(f"<span style='color:{col};font-weight:600'>" + html.escape(
                i18n.tr("La deriva moltiplica l'errore per")) + f" {fx:.1f}</span>", unsafe_allow_html=True)
            if tv.get("windows", 0) < 6:
                st.caption(f"⚠ {tv['windows']} " + i18n.tr("scansioni vuote indipendenti: stima grezza, allunga "
                                                            "il test (a 10GHz una scansione dura più di 10 minuti)."))
        th = "".join(f"<th style='text-align:left;padding:2px 8px'>{html.escape(i18n.tr(x))}</th>" for x in
                     ["Bersaglio", "Y atteso", "Scansione", "Per 5σ", "Verdetto"])
        tr = ""
        for tk in STAB_TARGETS:
            v = res["targets"].get(tk)
            if not v:
                continue
            if v.get("short"):
                cells = [f"{v['scan_s'] / 60:.1f} min", i18n.tr("registrazione troppo corta"), ""]
            else:
                ic, txt = LEVEL_TXT[v["level"]]
                cells = [f"{v['scan_s'] / 60:.1f} min",
                         f"{v['scans']} " + i18n.tr("scansioni") + f" · {v['hours']:.1f} h",
                         f"{ic} {i18n.tr(txt)}"]
            y_txt = _o(f"{v['y_mdb']:.1f} mdB", tk != "venus")
            tr += (f"<tr><td style='padding:2px 8px'>{html.escape(i18n.tr(TARGETS[tk]))}</td>"
                   f"<td style='padding:2px 8px'>{y_txt}</td>"
                   + "".join(f"<td style='padding:2px 8px'>{html.escape(x)}</td>" for x in cells) + "</tr>")
        st.markdown(f"<table style='width:100%;border-collapse:collapse;font-size:0.9rem'><tr>{th}</tr>{tr}</table>",
                    unsafe_allow_html=True)
        st.caption(i18n.tr("🟢 fino a 20 scansioni · 🟠 fino a 200 · 🔴 oltre. Venere con la distanza di adesso: "
                           "vicino alla congiunzione il Y cresce e le scansioni calano col quadrato."))


# ---------------------------------------------------------------- measurement bandwidth (shared with Sun/Moon Noise)
def bw_options_khz(fs_hz: float, current_hz: float) -> list[float]:
    """The same round widths as ☀️ Sun/Moon Noise, up to 90 % of the SDR sample rate."""
    from emelab import sdrconnect as sc
    return sc.bw_steps_khz(fs_hz * 0.9 / 1e3, current_hz / 1e3)


def scan_noise_mdb(bw_hz: float, integ_s: float, scan_s: float) -> tuple[float, float]:
    """White-noise 1σ of one reading and of a whole scan (all readings of the scan averaged), milli-dB."""
    from emelab import gain_stability as gs
    return gs.ideal_mdb(bw_hz, integ_s), gs.ideal_mdb(bw_hz, max(scan_s, integ_s))


def _bw_box(tk: str, fwhm_deg: float):
    from emelab import sdrconnect as sc, ui_noise
    cfg = ui_noise.load_cfg()
    p = sc.Params.from_dict(cfg["params"])
    rad = sc.current()
    fs = rad.fs if rad else p.sample_rate
    busy = bool(S.get("eve_plan")) or bool(_stab_run())
    opts = bw_options_khz(fs, p.bw_hz)
    cur = sc.round_bw(p.bw_hz) / 1e3
    c = st.columns([1, 3.2], gap="medium")
    bw = c[0].selectbox("Larghezza di banda dell'RSP1A (kHz)", opts, index=opts.index(cur) if cur in opts else 0,
                        format_func=lambda v: f"{v:g}", key="eve_bw", disabled=busy,
                        help=i18n.tr("La stessa di ☀️ Sun/Moon Noise: cambiarla qui la cambia anche lì. Più larga = "
                                     "meno rumore. Tienila lontana da portanti e spurie: la zona e i notch si scelgono "
                                     "trascinando sullo spettro in Sun/Moon Noise."))
    if not busy and abs(bw * 1e3 - p.bw_hz) > 1:
        cfg["params"] = sc.Params.from_dict(dict(p.to_dict(), bw_hz=bw * 1e3)).to_dict()
        ui_noise.save_cfg(cfg)
        if rad:
            rad.set_params(sc.Params.from_dict(cfg["params"]))
        p = sc.Params.from_dict(cfg["params"])
    from emelab import settings
    fx0 = bool(settings.load_settings().get("eve_fixmask", True))
    fx = c[0].toggle("Maschera fissa sulle spurie", value=fx0, key="eve_fixmask", disabled=busy,
                     help=i18n.tr("Le righe fisse (e 4 bin per lato) sono tolte una volta all'inizio di ogni scansione "
                                  "e poi la banda non cambia più: una spuria ferma non dà fastidio. Vale anche per "
                                  "☀️ Sun/Moon Noise."))
    if fx != fx0:
        settings.save_settings(eve_fixmask=fx)
    _, scan_s = _scan_geometry(tk, fwhm_deg, datetime.now(timezone.utc))
    one, scan = scan_noise_mdb(p.bw_hz, p.integ_s, scan_s)
    last = getattr(rad, "last", None) if rad else None
    c[1].markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if last and last.get("bins"):
        c[1].caption(f"{i18n.tr('Bin usati')} {last['bins']} · {i18n.tr('bin tolti per spurie')} {last.get('spurs', 0)} · "
                     f"{i18n.tr('riga più forte')} {last.get('spur_max_db', 0):.0f} dB " +
                     i18n.tr("sopra il rumore della banda"))
    c[1].caption(f"{i18n.tr('Rumore di una lettura')} ({p.integ_s:g} s) σ ≈ {one:.1f} mdB · "
                 f"{i18n.tr('di una scansione intera')} ({scan_s / 60:.0f} min) ≈ {scan:.2f} mdB · " +
                 i18n.tr("solo rumore bianco: la deriva del guadagno la misura il 🧪 test di stabilità.") +
                 (" " + i18n.tr("Bloccata durante una scansione o un test.") if busy else ""))


def quality_warnings(qd: dict | None) -> list[tuple[str, str]]:
    """(level, text) of what can spoil a weak measurement: «bad» spoils it, «warn» is worth a look."""
    from emelab import sdrconnect as sc
    out = []
    if not qd:
        return out
    if qd.get("overloads", 0) > 0 or qd.get("gain_changes", 0) > 0:
        out.append(("bad", i18n.tr("Sovraccarico o guadagno dell'RSP1A cambiato durante la misura: non è valida.")))
    if qd.get("new_spur_readings", 0) > 0:
        f = qd["new_spur_readings"] / max(qd["n"], 1)
        out.append(("bad" if f > 0.05 else "warn",
                    i18n.tr("Una spuria è comparsa o ha cambiato ampiezza nella banda in") +
                    f" {qd['new_spur_readings']}/{qd['n']} " + i18n.tr("letture: è l'unico caso che falsa la misura.")))
    if qd.get("spur_max_db", 0) >= sc.STRONG_SPUR_DB:
        out.append(("warn", i18n.tr("Riga forte") + f" {qd['spur_max_db']:.0f} dB " +
                    i18n.tr("sopra il rumore: controlla che l'RSP1A non comprima (guadagno più basso o banda "
                            "lontana dalla riga).")))
    return out


def _show_quality(qd: dict | None):
    for lvl, txt in quality_warnings(qd):
        (st.error if lvl == "bad" else st.warning)("⚠ " + txt)


def _arm_mask():
    """Before a scan or a test: the fixed spur mask (when ticked) and a fresh start of the mask."""
    from emelab import sdrconnect as sc, settings, ui_noise
    rad = sc.current()
    if settings.load_settings().get("eve_fixmask", True):
        cfg = ui_noise.load_cfg()
        p = sc.Params.from_dict(cfg["params"])
        if not (p.fixed_mask and p.spur_filter):
            cfg["params"] = sc.Params.from_dict(dict(p.to_dict(), fixed_mask=True, spur_filter=True)).to_dict()
            ui_noise.save_cfg(cfg)
            if rad:
                rad.set_params(sc.Params.from_dict(cfg["params"]))
    if rad:
        rad.reset_mask()
