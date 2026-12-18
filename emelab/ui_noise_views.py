# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Pictures under the ☀️ Sun / ⛰️ GND / ❄️ Cold Sky choices of the ☀️ Sun/Moon Noise tab (Ivan, 18-12-2026):

- ☀️ Sun Noise: today's Sun from NASA SDO (visible light, magnetogram, extreme UV), to see spots and active regions;
- ⛰️ GND Noise: the terrain around the station (🏔️ Orizzonte, Copernicus) with the direction of the dish;
- ❄️ Cold Sky: the sky dome of 🌌 Volta celeste with the warm spots (Sun, Moon, planets, radio sources, Milky Way,
  low sky and terrain), a suggested cold-sky point (at the Moon's elevation, away in azimuth) and a warning when the
  dish is close to something warm. Nothing moves the dish: Ivan points it himself.
Every view has the button controls of emelab/viewctl.py (zoom, back/forward), never the mouse wheel."""
from __future__ import annotations

import html
import io
import math
from datetime import datetime, timezone

import plotly.graph_objects as go
import streamlit as _st

from emelab import i18n, viewctl
from emelab import settings as openems_local

st = i18n.wrap(_st)
S = _st.session_state
ASSUMED_COLOR = "#e8590c"

# NASA SDO «The Sun now» (public domain), refreshed every few minutes by NASA
SDO = [("HMIIC", "☀️ Luce visibile (macchie)", "HMI continuum: le macchie solari come le vedi in un telescopio"),
       ("HMIBC", "🧲 Campo magnetico", "HMI magnetogramma colorato: le regioni attive, da dove vengono i brillamenti"),
       ("0171", "🟡 Corona 171 Å", "AIA 171 Å: gli archi della corona sopra le regioni attive"),
       ("0304", "🔴 Cromosfera 304 Å", "AIA 304 Å: protuberanze e filamenti"),
       ("0193", "🟤 Corona 193 Å", "AIA 193 Å: buchi coronali (scuri) e regioni attive (chiare)")]
SDO_URL = "https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_{}.jpg"


@_st.cache_data(ttl=900, show_spinner=False)
def _fetch(url: str) -> bytes | None:
    import urllib.request
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "EMELab"}), timeout=8) as r:
            return r.read()
    except Exception:                                        # noqa: BLE001  (no internet: the box says so)
        return None


def _step(key, n, d):
    S[key] = (int(S.get(key, 0)) + d) % n


def sun_images():
    from PIL import Image
    with st.container(border=True):
        st.markdown("#### ☀️ " + i18n.tr("Il Sole adesso (NASA SDO)"))
        i = int(S.get("sv_sun_i", 0)) % len(SDO)
        code, name, why = SDO[i]
        c = st.columns([0.7, 2.2, 0.7, 2.6])
        c[0].button("◀", key="sv_sun_prev", on_click=_step, args=("sv_sun_i", len(SDO), -1), width="stretch")
        c[1].markdown(f"<div style='text-align:center;padding-top:6px'><b>{html.escape(i18n.tr(name))}</b> "
                      f"({i + 1}/{len(SDO)})</div>", unsafe_allow_html=True)
        c[2].button("▶", key="sv_sun_next", on_click=_step, args=("sv_sun_i", len(SDO), 1), width="stretch")
        z = viewctl.zoom_bar("sv_sun", c[3])
        raw = _fetch(SDO_URL.format(code))
        if not raw:
            st.info(i18n.tr("Immagine del Sole non disponibile: serve internet (sdo.gsfc.nasa.gov)."))
            return
        img = viewctl.crop(Image.open(io.BytesIO(raw)).convert("RGB"), z)
        cc = st.columns([1, 1.4])
        cc[0].image(img, width="stretch")
        cc[1].caption(i18n.tr(why) + ". " + i18n.tr("Immagini NASA SDO (pubblico dominio), aggiornate ogni pochi minuti. "
                                                     "Le regioni attive grandi alzano il flusso a microonde e il rumore "
                                                     "solare che misuri."))


# ---------------------------------------------------------------------------------------------------- terrain
def ground(D):
    from emelab import terrain
    stn = D.station()
    with st.container(border=True):
        st.markdown("#### ⛰️ " + i18n.tr("Il terreno intorno a te"))
        if not stn.get("lat"):
            return
        lat, lon = float(stn["lat"]), float(stn["lon"])
        cfg = openems_local.load_settings()
        agl = float(cfg.get("terrain_agl_m", 3.0))
        max_km = 60.0
        if not terrain.is_cached(round(lat, 5), round(lon, 5), agl, max_km):
            st.info(i18n.tr("Il profilo del terreno non è ancora stato calcolato: aprilo una volta nella scheda 🏔️ "
                            "Orizzonte (scarica il terreno Copernicus) e qui vedrai dove punta la parabola."))
            return
        hz = terrain.cached_horizon(round(lat, 5), round(lon, 5), agl, max_km)
        az, el, src = _dish(key="sv_gnd", default_el=-2.0)
        z = viewctl.zoom_bar("sv_gnd")
        fig = go.Figure(go.Bar(x=hz["az"], y=hz["el"], width=1.02, offset=0, marker=dict(color="#6b8e4e", line=dict(width=0)),
                               hovertemplate="AZ %{x:.0f}° · %{y:.1f}°<extra></extra>", name=i18n.tr("Terreno")))
        fig.add_trace(go.Scatter(x=[az], y=[el], mode="markers+text", text=["🎯 " + i18n.tr("Parabola")],
                                 textposition="top center", marker=dict(size=14, color="#e03131", symbol="x"),
                                 hovertemplate="AZ %{x:.1f}° · EL %{y:.1f}°<extra></extra>", name=i18n.tr("Parabola")))
        top = max(max(hz["el"]) + 2, el + 3, 5.0)
        fig.update_layout(height=300, margin=dict(l=50, r=10, t=10, b=40), showlegend=False, plot_bgcolor="#dbe9f6",
                          xaxis=dict(title="AZ (°)", range=viewctl.zoom_range(0, 360, z, az), dtick=30 if z < 2 else 5),
                          yaxis=dict(title="EL (°)", range=[min(-5.0, el - 2), top]), uirevision=f"sv_gnd{z}")
        st.plotly_chart(fig, width="stretch", key="sv_gnd_fig", theme=None, config=viewctl.CONFIG_NO_WHEEL)
        i = int(round(az)) % len(hz["az"])
        st.caption(f"{src} · " + i18n.tr("in quella direzione il terreno sale a") + f" {hz['el'][i]:.1f}° " +
                   i18n.tr("a") + f" {hz['dist_km'][i]:.1f} km. " +
                   i18n.tr("Per la misura ⛰️ Terra punta la parabola sotto il profilo, sul terreno vicino (EL negativa o "
                           "sul pendio): il terreno vale circa 290 K e riempie tutto il fascio."))


def _dish(key: str, default_el: float, default_az: float | None = None):
    """Where the dish points: DriverDish while tracking, else typed here (the suggested point as default)."""
    from emelab import ui_skydome
    trk = ui_skydome._tracking()
    if trk:
        return trk["az"], trk["el"], "🎯 " + i18n.tr("DriverDish") + f" AZ {trk['az']:.1f}° EL {trk['el']:.1f}°"
    c = st.columns([1, 1, 3])
    az = c[0].number_input("AZ parabola (°)", 0.0, 360.0, float(S.get(key + "_az", default_az if default_az is not None else 180.0)),
                           0.5, key=key + "_az")
    el = c[1].number_input("EL parabola (°)", -10.0, 90.0, float(S.get(key + "_el", default_el)), 0.5, key=key + "_el")
    c[2].caption(i18n.tr("DriverDish non sta tracciando: scrivi dove punta la parabola."))
    return az, el, "✍️ " + i18n.tr("scritta a mano")


# --------------------------------------------------------------------------------------------------- cold sky
GAL_MIN_DEG = 10.0               # away from the Milky Way plane
SUN_MIN_DEG, MOON_MIN_DEG = 20.0, 10.0


def _horizon_el(az: float, hz_rows) -> float:
    from emelab import wizard
    return float(wizard.el_min(hz_rows, az)) if hz_rows else 0.0


def suggest(t: datetime, lat: float, lon: float, h: float, f: float, D_m: float, eta: float, taper: float,
            hz_rows=None, gal=None) -> dict:
    """A cold-sky point at the Moon's elevation (the same atmosphere, as a Y needs), ≥ 10 beams and ≥ 10° away in
    azimuth, clear of the Sun, the Moon, the Milky Way plane and the horizon, with the least noise from the bodies;
    when the Moon is low, at 40° of elevation."""
    from emelab import sky, skydome
    bl = skydome.bodies(t, lat, lon, h, f)
    mo = next(b for b in bl if b["kind"] == "moon")
    hp = sky.hpbw_deg(f, D_m, taper)
    el = mo["el"] if mo["el"] >= 20 else 40.0
    ref_az = mo["az"] if mo["el"] >= 20 else 180.0
    gal = gal if gal is not None else skydome.radec_to_azel(skydome.galactic_plane(361), t, lat, lon)
    best = None
    for k in range(72):
        az = (ref_az + 5.0 * k) % 360.0
        daz = min(abs(az - ref_az), 360 - abs(az - ref_az))
        if mo["el"] >= 20 and daz < max(10.0, 10 * hp):
            continue
        if el < _horizon_el(az, hz_rows) + 10:
            continue
        res = skydome.noise_when_pointing("Luna", t, lat, lon, h, f, D_m, eta, taper, bl=bl, az_el=(az, el))
        rows = [r for r in res["rows"] if not r["hidden"]]
        sun = next((r for r in rows if r["kind"] == "sun"), None)
        moo = next((r for r in rows if r["kind"] == "moon"), None)
        if (sun and sun["sep_deg"] < SUN_MIN_DEG) or (moo and moo["sep_deg"] < MOON_MIN_DEG):
            continue
        g = min((math.hypot(((a - az + 180) % 360 - 180) * math.cos(math.radians(el)), e - el) for a, e in gal),
                default=99.0)
        if g < GAL_MIN_DEG:
            continue
        score = sum(r["dt_k"] for r in rows) + 0.002 * daz
        if best is None or score < best["score"]:
            best = {"az": az, "el": el, "score": score, "dt_k": sum(r["dt_k"] for r in rows), "gal_deg": g,
                    "daz": daz}
    return {"best": best, "moon": mo, "hpbw": hp, "bodies": bl}


def check(az: float, el: float, t: datetime, lat: float, lon: float, h: float, f: float, D_m: float, eta: float,
          taper: float, hz_rows=None, gal=None) -> list[str]:
    """Why the dish is NOT on cold sky (empty list: it is)."""
    from emelab import skydome
    why = []
    res = skydome.noise_when_pointing("Luna", t, lat, lon, h, f, D_m, eta, taper, az_el=(az, el))
    for r in res["rows"]:
        if r["hidden"]:
            continue
        lim = SUN_MIN_DEG if r["kind"] == "sun" else MOON_MIN_DEG if r["kind"] == "moon" else 0.0
        if r["dt_k"] >= 0.5 or r["sep_hpbw"] <= 3 or r["sep_deg"] < lim:
            why.append(f"{i18n.tr(r['name'])} {i18n.tr('a')} {r['sep_deg']:.1f}° (+{r['dt_k']:.2f} K)")
    hz = _horizon_el(az, hz_rows)
    if el < hz + 10:
        why.append(i18n.tr("troppo vicina all'orizzonte") + f" (EL {el:.1f}°, " + i18n.tr("ostacoli a") + f" {hz:.0f}°)")
    gal = gal if gal is not None else skydome.radec_to_azel(skydome.galactic_plane(361), t, lat, lon)
    g = min((math.hypot(((a - az + 180) % 360 - 180) * math.cos(math.radians(el)), e - el) for a, e in gal), default=99.0)
    if g < GAL_MIN_DEG:
        why.append(i18n.tr("sulla Via Lattea") + f" ({g:.0f}° " + i18n.tr("dal piano galattico") + ")")
    return why


def cold_sky(D):
    from emelab import active, moon, skydome, ui_skydome
    stn = D.station()
    if not stn.get("lat"):
        return
    lat, lon, h = float(stn["lat"]), float(stn["lon"]), float(stn.get("height_m") or 0.0)
    f = float(active.band_ghz(D))
    su, su_assumed = ui_skydome._setup(D, f)
    D_m, eta, taper = float(su["D_m"]), float(su.get("eta_ap") or 0.65), float(su.get("edge_taper_db") or 12.0)
    wx, _ = ui_skydome._weather()
    hz_rows = openems_local.load_settings().get("horizon") or None
    with st.container(border=True):
        st.markdown("#### 🌌 " + i18n.tr("Dove misurare il cielo freddo"))
        t = viewctl.time_bar("sv_cs", steps=(-60, -10, 10, 60), pick=False)
        gal = skydome.radec_to_azel(skydome.galactic_plane(361), t, lat, lon)
        sg = suggest(t, lat, lon, h, f, D_m, eta, taper, hz_rows, gal)
        best, bl, hp = sg["best"], sg["bodies"], sg["hpbw"]
        az, el, src = _dish("sv_cs", best["el"] if best else 40.0, best["az"] if best else None)
        why = check(az, el, t, lat, lon, h, f, D_m, eta, taper, hz_rows, gal)
        if why:
            st.error("⚠️ " + i18n.tr("La parabola non è su cielo freddo") + ": " + " · ".join(why))
        else:
            st.success("❄️ " + i18n.tr("Parabola su cielo freddo: niente di caldo vicino al fascio") + f" ({src}).")
        if best:
            st.markdown(f"❄️ **{i18n.tr('Punto consigliato')}: AZ {best['az']:.0f}° · EL {best['el']:.1f}°** · " +
                        (i18n.tr("stessa elevazione della Luna") + f", {best['daz']:.0f}° " + i18n.tr("in azimut") + " · "
                         if sg["moon"]["el"] >= 20 else "") +
                        f"{best['gal_deg']:.0f}° " + i18n.tr("dalla Via Lattea") + f" · +{best['dt_k']:.2f} K " +
                        i18n.tr("dai corpi celesti"))
        else:
            st.warning(i18n.tr("Nessun punto libero trovato a questa elevazione: prova più tardi o più in alto."))
        tracks, mw, stars, ecl = ui_skydome._background(t.replace(second=0), lat, lon, h)
        res = skydome.noise_when_pointing("Luna", t, lat, lon, h, f, D_m, eta, taper, bl=bl, az_el=(az, el))
        z = viewctl.zoom_bar("sv_cs_z")
        fig = ui_skydome._dome(bl, f, wx, tracks, hz_rows, res["target"], res["hpbw"], mw, stars, ecl,
                               (az, el, "🎯 " + i18n.tr("Parabola")), degrees=True)
        if best:
            fig.add_trace(go.Scatter(x=[best["az"]], y=[best["el"]], mode="markers+text", text=["❄️ " + i18n.tr("cielo freddo")],
                                     textposition="bottom center", textfont=dict(color="#a5d8ff"),
                                     marker=dict(size=16, color="rgba(0,0,0,0)", line=dict(color="#a5d8ff", width=2),
                                                 symbol="circle"), name=i18n.tr("Punto consigliato"),
                                     hovertemplate="❄️ AZ %{x:.0f}° · EL %{y:.1f}°<extra></extra>"))
        if z:
            fig.update_xaxes(range=viewctl.zoom_range(0, 360, z, az))
            fig.update_yaxes(range=viewctl.zoom_range(0, 90, z, el))
        fig.update_layout(uirevision=f"sv_cs{z}")
        st.plotly_chart(i18n.translate_plotly(fig), width="stretch", key="sv_cs_dome", theme=None,
                        config=viewctl.CONFIG_NO_WHEEL)
        st.caption(i18n.tr("Come in 🌌 Volta celeste: Sole, Luna, pianeti, radiosorgenti e Via Lattea; i colori sono il "
                           "rumore dell'atmosfera, più forte in basso. Il cerchio ❄️ è il punto di cielo freddo consigliato, "
                           "alla stessa elevazione della Luna come serve per il Y. La parabola la sposti tu.") +
                   (f" <span style='color:{ASSUMED_COLOR}'>" + i18n.tr("parabola 2,4 m η 65 % (nessuna configurazione per questa banda)") +
                    "</span>" if su_assumed else ""), unsafe_allow_html=True)
