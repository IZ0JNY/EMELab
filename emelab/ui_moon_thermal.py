# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🌡️ Heat map of the Moon in the 🌙 Moon tab (Ivan, 18-12-2026): the disc as seen from the station at a chosen date
and time, surface (infrared) or microwave brightness per band, the whole Moon unrolled with the hot zone moving
round, the disc average over the lunar day, and per band how far the Moon-noise peak sits from the centre of the
disc (sky degrees) with the AZ/EL correction to add after centring on the noise. Model: emelab/moon_thermal.py."""
from __future__ import annotations

import functools
import html
import math
from datetime import datetime, timedelta, timezone

import numpy as np
import plotly.graph_objects as go
import streamlit as _st

from emelab import i18n, logbook as lb, moon, moon_thermal as mt, sky
from emelab.stations import band_label

st = i18n.wrap(_st)
ASSUMED_COLOR = "#e8590c"
ASSUMED_DISH_M = 2.4
# cold blue → cyan → green → yellow → orange → red: every temperature stays readable on black, the night side too
# (Ivan, 18/12: «scegli una combinazione di colori che permetta di vedere tutto»)
SCALE = [[0.0, "#3b4cc0"], [0.15, "#2f7fd8"], [0.32, "#22b8c9"], [0.48, "#4fcf6b"], [0.64, "#d9d63f"],
         [0.8, "#f59a2e"], [1.0, "#d7301f"]]
TEXTURE = 0.38                   # how much the maria and craters darken the colours (0 = flat colours)
SURFACE = "ir"


def hpbw_for(key: str, sets: dict) -> tuple[float, bool]:
    """Half-power beamwidth of the band (from its setup) and whether it is assumed (2.4 m dish, no setup)."""
    from emelab import analysis
    f = dict(moon.BANDS)[key]
    s = sets.get(key)
    if s and s.get("D_m"):
        try:
            return analysis.hpbw_of(s), False
        except Exception:                                    # noqa: BLE001
            pass
    return sky.hpbw_deg(f, ASSUMED_DISH_M), True


@functools.lru_cache(maxsize=64)
def offset(t_iso: str, lat: float, lon: float, h: float, f_ghz: float, hp: float) -> dict:
    """Moon-noise peak offset for a band at a minute (cached): sky degrees x (towards higher AZ), y (up), the
    cross balance point of recenter.py, and the correction in DriverDish axis degrees (to ADD after the cross)."""
    from emelab import astro, recenter as rc
    t = datetime.fromisoformat(t_iso)
    r = mt.beam_offset(t, lat, lon, h, f_ghz, hp, n=181, cross_step_deg=rc.step_deg(hp))
    el = astro.sky(t, lat, lon, h).moon.el_radio
    c = math.cos(math.radians(min(abs(el), 80.0)))
    loss = mt.echo_loss_db(round(r["r_deg"], 4), round(hp, 4), round(r["radius_deg"], 4))
    return {"x": r["x_deg"], "y": r["y_deg"], "r": r["r_deg"], "az_axis": -r["x_deg"] / c, "el_axis": -r["y_deg"],
            "loss_db": loss,
            "mean": r["disc"]["mean"], "hot": float(np.nanmax(r["disc"]["map"])), "el": el}


@functools.lru_cache(maxsize=16)
def _disc(t_iso: str, lat: float, lon: float, h: float, layer: str, n: int = 321):
    t = datetime.fromisoformat(t_iso)
    f = None if layer == SURFACE else dict(moon.BANDS)[layer]
    return mt.disc(t, lat, lon, h, f, n)


@functools.lru_cache(maxsize=16)
def _globe(t_iso: str, layer: str):
    """Whole Moon, simple cylindrical (1° cells), seen from straight above each point."""
    from emelab import moon_map
    t = datetime.fromisoformat(t_iso)
    g = moon_map.geometry(t, 0.0, 0.0, 0.0)
    lats = np.arange(-89.5, 90.0, 1.0)
    lons = np.arange(-179.5, 180.0, 1.0)
    LO, LA = np.meshgrid(lons, lats)
    lt = (LO - g["sub_sun"][1] + 180) % 360 - 180
    prof = mt._lookup(LA - g["sub_sun"][0], lt)
    if layer == SURFACE:
        z = prof[..., 0]
    else:
        f = dict(moon.BANDS)[layer]
        z = mt.brightness(prof, np.ones_like(LA), f) * mt.scale_factor(f)
    return lons, lats, z, g["sub_sun"], g["sub_obs"]


def _layer_name(k: str) -> str:
    return i18n.tr("🌡️ Superficie (infrarosso)") if k == SURFACE else "📡 " + band_label(k)


def _range(z) -> tuple[float, float]:
    """Colour range from the map itself (10 K steps, at least 40 K wide): the whole scale is used every time."""
    v = np.asarray(z)[np.isfinite(z)]
    lo, hi = (float(x) for x in np.percentile(v, [1.0, 99.8]))    # not the grazing limb, where Tb falls to 0
    lo, hi = math.floor(lo / 10) * 10, math.ceil(hi / 10) * 10
    if hi - lo < 40:
        mid = (hi + lo) / 2
        lo, hi = mid - 20, mid + 20
    return lo, hi


def _rgb(z, albedo, zmin: float, zmax: float) -> np.ndarray:
    """Colours of SCALE for z, shaded by the albedo map (maria darker) so the Moon is recognisable everywhere."""
    pos = np.array([p for p, _ in SCALE])
    cols = np.array([[int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)] for _, c in SCALE], dtype=float)
    t = np.clip((np.nan_to_num(z, nan=zmin) - zmin) / (zmax - zmin), 0, 1)
    rgb = np.stack([np.interp(t, pos, cols[:, k]) for k in range(3)], axis=-1)
    if albedo is not None:
        a = np.nan_to_num(albedo, nan=0.0)
        ok = np.isfinite(albedo)
        if ok.any():
            lo, hi = np.percentile(albedo[ok], [2, 98])
            a = np.clip((a - lo) / max(hi - lo, 1e-6), 0, 1)
        rgb *= (1 - TEXTURE + TEXTURE * a)[..., None]
    rgb[~np.isfinite(z)] = 0
    return rgb.astype(np.uint8)


def _disc_fig(d: dict, layer: str, beam: dict | None, zoom: int = 0) -> go.Figure:
    n = d["n"]
    zmin, zmax = _range(d["map"])
    fig = go.Figure(go.Image(z=_rgb(d["map"], d.get("albedo"), zmin, zmax), hoverinfo="skip"))
    fig.add_trace(go.Heatmap(z=d["map"], colorscale=SCALE, zmin=zmin, zmax=zmax, opacity=0, showlegend=False,
                             colorbar=dict(title="K", thickness=12, len=0.85),
                             hovertemplate="%{z:.0f} K<extra></extra>"))
    c = (n - 1) / 2
    rl = n / 2 / 1.04                                         # limb of the disc, faint, so the dark side has an edge
    a = np.linspace(0, 2 * math.pi, 181)
    fig.add_trace(go.Scatter(x=c + rl * np.cos(a), y=c + rl * np.sin(a), mode="lines", hoverinfo="skip",
                             line=dict(color="rgba(170,170,200,0.45)", width=1), showlegend=False))
    fig.add_trace(go.Scatter(x=[c], y=[c], mode="markers", marker=dict(symbol="cross-thin", size=18,
                             line=dict(color="#22b8cf", width=2)), name=i18n.tr("Centro della Luna"),
                             hovertemplate=i18n.tr("Centro della Luna") + "<extra></extra>"))
    hx, hy = d["hot_px"]
    fig.add_trace(go.Scatter(x=[hx], y=[hy], mode="markers", marker=dict(symbol="star", size=12, color="#fff",
                             line=dict(color="#000", width=1)), name=i18n.tr("Punto più caldo"),
                             hovertemplate=i18n.tr("Punto più caldo") + "<extra></extra>"))
    if beam:
        px = beam["x"] / beam["pix"] + c
        py = c - beam["y"] / beam["pix"]
        rr = beam["hpbw"] / 2 / beam["pix"]
        a = np.linspace(0, 2 * math.pi, 90)
        fig.add_trace(go.Scatter(x=px + rr * np.cos(a), y=py + rr * np.sin(a), mode="lines",
                                 line=dict(color="#40c057", width=1.5, dash="dot"), hoverinfo="skip",
                                 name=i18n.tr("Fascio (−3 dB) sul massimo del rumore")))
        fig.add_trace(go.Scatter(x=[px], y=[py], mode="markers", marker=dict(symbol="x-thin", size=16,
                                 line=dict(color="#40c057", width=3)), name=i18n.tr("Massimo del rumore lunare"),
                                 hovertemplate=i18n.tr("Massimo del rumore lunare") + "<extra></extra>"))
    m = n * 0.02
    from emelab import viewctl
    fig.update_xaxes(visible=False, range=viewctl.zoom_range(-m, n + m, zoom))
    fig.update_yaxes(visible=False, range=viewctl.zoom_range(-m, n + m, zoom)[::-1], scaleanchor="x")
    fig.update_layout(uirevision=f"mt_disc{zoom}")
    fig.update_layout(height=470, margin=dict(l=0, r=0, t=4, b=0), plot_bgcolor="#000", paper_bgcolor="#000",
                      font=dict(color="#ddd"), legend=dict(orientation="h", y=-0.01, font=dict(size=11)))
    return fig


def _globe_fig(lons, lats, z, sub_sun, sub_obs, layer, zoom: int = 0) -> go.Figure:
    from emelab import moon_map, viewctl
    zmin, zmax = _range(z)
    alb = moon_map._albedo()
    H, W = alb.shape
    LO, LA = np.meshgrid(lons, lats)
    a = alb[np.clip(((90 - LA) / 180 * H).astype(int), 0, H - 1), np.clip(((LO + 180) / 360 * W).astype(int), 0, W - 1)]
    img = _rgb(z, a, zmin, zmax)[::-1]                            # image rows go from the north pole down
    fig = go.Figure(go.Image(z=img, x0=float(lons[0]), dx=float(lons[1] - lons[0]), y0=float(lats[-1]),
                             dy=-float(lats[1] - lats[0]), hoverinfo="skip"))
    fig.add_trace(go.Heatmap(x=lons, y=lats, z=z, colorscale=SCALE, zmin=zmin, zmax=zmax, opacity=0, showscale=False,
                             hovertemplate="lat %{y:.0f}° · lon %{x:.0f}° · %{z:.0f} K<extra></extra>"))
    # the face turned towards the Earth (within 90° of the sub-observer point)
    a = np.linspace(0, 2 * math.pi, 361)
    la0, lo0 = math.radians(sub_obs[0]), math.radians(sub_obs[1])
    pts = []
    for t in a:                                               # great circle 90° from the sub-observer point
        lat = math.asin(math.cos(la0) * math.cos(t))
        lon = lo0 + math.atan2(math.sin(t), -math.sin(la0) * math.cos(t))
        pts.append((math.degrees(lat), (math.degrees(lon) + 180) % 360 - 180))
    xs, ys = [], []
    for i, (la, lo) in enumerate(pts):
        if i and abs(lo - pts[i - 1][1]) > 180:
            xs.append(None)
            ys.append(None)
        xs.append(lo)
        ys.append(la)
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="#22b8cf", width=1.5, dash="dash"),
                             name=i18n.tr("Bordo della faccia verso la Terra"), hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=[sub_sun[1]], y=[sub_sun[0]], mode="markers", marker=dict(symbol="circle", size=11,
                             color="#ffd43b", line=dict(color="#000", width=1)), name=i18n.tr("Sole allo zenit"),
                             hovertemplate=i18n.tr("Sole allo zenit") + "<extra></extra>"))
    fig.update_layout(height=300, margin=dict(l=40, r=10, t=4, b=30), plot_bgcolor="#000",
                      legend=dict(orientation="h", y=-0.18, font=dict(size=11)),
                      xaxis=dict(title=None, range=viewctl.zoom_range(-180, 180, zoom, sub_sun[1]), ticksuffix="°"),
                      yaxis=dict(title=None, range=viewctl.zoom_range(-90, 90, zoom), ticksuffix="°", scaleanchor=False),
                      uirevision=f"mt_globe{zoom}")
    return fig


def _curve_fig(t: datetime, phase_signed: float, cur: str) -> go.Figure:
    fig = go.Figure()
    for key, f in moon.BANDS:
        ph, tb = mt.day_curve(f)
        fig.add_trace(go.Scatter(x=ph, y=tb, mode="lines", name=band_label(key),
                                 line=dict(color=lb.BAND_COLORS.get(key, "#777"), width=3 if key == cur else 1.5),
                                 hovertemplate=band_label(key) + " %{y:.0f} K<extra></extra>"))
    fig.add_vline(x=phase_signed, line=dict(color="#868e96", dash="dot"))
    fig.add_annotation(x=phase_signed, y=1, yref="paper", text=i18n.tr("adesso"), showarrow=False, yanchor="bottom")
    fig.update_layout(height=300, margin=dict(l=50, r=10, t=18, b=40), legend=dict(orientation="h", y=-0.25),
                      xaxis=dict(title=i18n.tr("Fase (° dalla Luna piena, − crescente)"), range=[-180, 180], dtick=45),
                      yaxis=dict(title=i18n.tr("Tb media del disco (K)")))
    return fig


def box(D, lat: float, lon: float, h: float, sets: dict, cur: str):
    st.markdown("#### " + i18n.tr("🌡️ Mappa termica della Luna"))
    from emelab import viewctl
    c = st.columns([2.6, 2.4])
    t = viewctl.time_bar("mt", c[0], steps=(-1440, -360, -60, 60, 360, 1440))
    layers = [SURFACE] + [k for k, _ in moon.BANDS]
    layer = c[1].radio("Mostra", layers, index=layers.index(cur) if cur in layers else 1, horizontal=True,
                       key="mt_layer", format_func=_layer_name)
    t_iso = t.isoformat()
    key = (round(lat, 4), round(lon, 4), round(h, 0))
    d = _disc(t_iso, *key, layer)
    beam = None
    if layer != SURFACE:
        hp, _assumed = hpbw_for(layer, sets)
        o = offset(t_iso, *key, dict(moon.BANDS)[layer], round(hp, 4))
        from emelab import astro
        radius = astro.sky(t, lat, lon, h).moon.diam_deg / 2
        beam = {"x": o["x"], "y": o["y"], "hpbw": hp, "pix": 2 * 1.04 * radius / d["n"]}
    cols = st.columns([1.05, 1.25])
    with cols[0]:
        zd = viewctl.zoom_bar("mt_disc")
        st.plotly_chart(_disc_fig(d, layer, beam, zd), width="stretch", key="mt_disc", theme=None,
                        config=viewctl.CONFIG_NO_WHEEL)
        st.caption(i18n.tr("Come la vedi dalla stazione, zenit in alto: a destra = azimut maggiore.") + " " +
                   (i18n.tr("Temperatura della superficie (quella che vede una termocamera).") if layer == SURFACE else
                    i18n.tr("Temperatura di brillanza alla frequenza della banda: viene da qualche centimetro sotto la "
                            "superficie, per questo segue il Sole in ritardo.")))
    phase_signed = moon.now(t, lat, lon, h, None, {})["phase_signed_deg"]
    lons, lats, z, sub_sun, sub_obs = _globe(t_iso, layer)
    with cols[1]:
        st.markdown("**" + i18n.tr("Tutta la Luna, srotolata") + "** · " + html.escape(_layer_name(layer)))
        zg = viewctl.zoom_bar("mt_globe")
        st.plotly_chart(_globe_fig(lons, lats, z, sub_sun, sub_obs, layer, zg), width="stretch", key="mt_globe", theme=None,
                        config=viewctl.CONFIG_NO_WHEEL)
        _table(t_iso, key, sets, cur)
    st.markdown("**" + i18n.tr("Durante il mese lunare") + "**")
    st.plotly_chart(_curve_fig(t, phase_signed, cur), width="stretch", key="mt_curve", theme=None,
                    config=viewctl.CONFIG_NO_WHEEL)
    st.caption(i18n.tr("Modello termico della regolite tarato sulle misure Diviner di LRO (Hayne et al. 2017): a "
                       "mezzogiorno lunare 385 K, prima dell'alba 95 K, a un metro 255 K. A microonde la profondità di "
                       "emissione per banda è tarata sulle misure del disco (Krotikov e Troitskii; Linsky).") + " " +
               i18n.tr("Il massimo del rumore lunare è dove la croce di centratura col rumore porta la parabola: con un "
                       "lato più caldo non è il centro della Luna. La correzione va aggiunta dopo la croce."))


def _table(t_iso: str, key: tuple, sets: dict, cur: str):
    rows = []
    assumed_any = False
    for k, f in moon.BANDS:
        hp, assumed = hpbw_for(k, sets)
        assumed_any |= assumed
        o = offset(t_iso, *key, f, round(hp, 4))
        col = ASSUMED_COLOR if assumed else "inherit"
        name = f"<b style='color:{lb.BAND_COLORS.get(k, '#777')}'>{html.escape(band_label(k))}</b>" + \
               (" · " + html.escape(i18n.tr("in uso")) if k == cur else "")
        rows.append(f"<tr><td>{name}</td><td style='color:{col}'>{hp:.2f}°</td><td>{o['mean']:.0f} K</td>"
                    f"<td>{o['hot']:.0f} K</td><td>{o['r']:.3f}°</td>"
                    f"<td style='color:{ASSUMED_COLOR}'>{o['loss_db']:.2f} dB</td>"
                    f"<td><b>{o['az_axis']:+.3f}°</b></td><td><b>{o['el_axis']:+.3f}°</b></td></tr>")
    hdr = "".join(f"<th>{html.escape(i18n.tr(x))}</th>" for x in
                  ("Banda", "Fascio", "Tb media", "Tb max", "Rumore fuori centro", "Eco persa", "Correz. AZ", "Correz. EL"))
    st.markdown("<table style='width:100%;font-size:0.9em'><tr>" + hdr + "</tr>" + "".join(rows) + "</table>",
                unsafe_allow_html=True)
    note = i18n.tr("Correzione = da aggiungere agli offset di DriverDish dopo aver centrato col rumore (gradi d'asse).")
    note += f" <span style='color:{ASSUMED_COLOR}'>" + html.escape(
        i18n.tr("Eco persa presunta: quanto perdi sull'eco (andata e ritorno) puntando il massimo del rumore invece del "
                "centro, con la Luna che riflette soprattutto dal centro del disco.")) + "</span>"
    if assumed_any:
        note += f" <span style='color:{ASSUMED_COLOR}'>" + html.escape(
            i18n.tr("In arancio il fascio presunto (parabola da 2,4 m): nessuna configurazione per quella banda.")) + "</span>"
    st.markdown(f"<span style='font-size:0.85em'>{note}</span>", unsafe_allow_html=True)
