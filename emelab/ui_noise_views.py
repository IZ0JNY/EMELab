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

import io
import math
import time
from datetime import datetime, timezone

import plotly.graph_objects as go
import streamlit as _st

from emelab import i18n, net, viewctl
from emelab import settings as openems_local

st = i18n.wrap(_st)
S = _st.session_state
ASSUMED_COLOR = "#e8590c"

# NASA SDO «The Sun now» (public domain), refreshed every few minutes by NASA
# first the extreme UV, where active regions and flares stand out (Ivan 18/12: the visible-light Sun looked «piatto»)
SDO = [("0193", "🟤 Corona 193 Å", "AIA 193 Å: buchi coronali (scuri) e regioni attive (chiare)"),
       ("0131", "💥 Brillamenti 131 Å", "AIA 131 Å: il plasma più caldo, dove si accendono i brillamenti (flare)"),
       ("0304", "🔴 Cromosfera 304 Å", "AIA 304 Å: protuberanze e filamenti"),
       ("0171", "🟡 Corona 171 Å", "AIA 171 Å: gli archi della corona sopra le regioni attive"),
       ("HMIBC", "🧲 Campo magnetico", "HMI magnetogramma colorato: le regioni attive, da dove vengono i brillamenti"),
       ("HMIIC", "☀️ Luce visibile (macchie)", "HMI continuum: le macchie solari come le vedi in un telescopio")]
SDO_URL = "https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_{}.jpg"


@_st.cache_data(ttl=900, show_spinner=False)
def _picture(url: str) -> bytes:
    import urllib.request
    with net.urlopen(urllib.request.Request(url, headers={"User-Agent": "EMELab"}), timeout=8) as r:
        return r.read()


_FAILED: dict[str, float] = {}


def _fetch(url: str) -> bytes | None:
    """The picture, kept for 15 minutes; None without internet, tried again after a minute (not at every click)."""
    if 0 <= time.time() - _FAILED.get(url, 0.0) < 60:
        return None
    try:
        raw = _picture(url)
    except Exception:                                        # noqa: BLE001  (no internet: the box says so)
        _FAILED[url] = time.time()
        return None
    _FAILED.pop(url, None)
    return raw


# solar radius in the 1024 px «latest» pictures, as a fraction of the width (AIA and HMI are framed differently)
R_AIA, R_HMI = 0.403, 0.471
HOT_N, HOT_K = 5, 1.8            # at most 5 marks, each at least 1.8 × the median brightness of the disc


def hot_spots(raw: bytes, n: int = HOT_N, k: float = HOT_K) -> list[tuple[float, float, float]]:
    """Brightest regions of an AIA picture (193 Å: hot corona over active regions, where flares start):
    [(x, y, times the disc median)], x and y in solar radii from the centre (x to the right, y down),
    the brightest first. The limb (outer 5 %) is left out: there the corona is bright everywhere."""
    import numpy as np
    from PIL import Image, ImageFilter
    img = Image.open(io.BytesIO(raw))
    W, H = img.size
    a = np.asarray(img.convert("L").filter(ImageFilter.GaussianBlur(W / 170)), dtype=float)
    R = R_AIA * W
    y, x = np.indices(a.shape)
    cx, cy = (W - 1) / 2, (H - 1) / 2
    disc = np.hypot(x - cx, y - cy) < 0.95 * R
    med = float(np.median(a[disc])) or 1.0
    a = np.where(disc, a, 0.0)
    out = []
    for _ in range(n):
        j = int(a.argmax())
        yy, xx = divmod(j, W)
        v = float(a[yy, xx])
        if v < k * med:
            break
        out.append(((xx - cx) / R, (yy - cy) / R, v / med))
        a[np.hypot(x - xx, y - yy) < 0.12 * W] = 0.0                   # one mark per region
    return out


@_st.cache_data(ttl=900, show_spinner=False)
def _hot_cached(raw: bytes):
    return hot_spots(raw)


def mark_spots(img, spots, hmi: bool, colour: str):
    """▼ with its number just above each spot, pointing at it."""
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(img)
    W, H = img.size
    R = (R_HMI if hmi else R_AIA) * W
    s = W * 0.022
    try:
        font = ImageFont.load_default(size=int(W * 0.03))
    except TypeError:                                          # old Pillow
        font = ImageFont.load_default()
    for n, (dx, dy, _v) in enumerate(spots, 1):
        x, y = (W - 1) / 2 + dx * R, (H - 1) / 2 + dy * R
        tip = y - s * 0.6
        tri = [(x, tip), (x - s * 0.75, tip - s * 1.3), (x + s * 0.75, tip - s * 1.3)]
        d.polygon(tri, fill=colour, outline="#000000", width=max(1, int(W / 512)))
        d.text((x, tip - s * 1.45), str(n), fill=colour, anchor="md", font=font,
               stroke_width=max(1, int(W / 400)), stroke_fill="#000000")
    return img


def _where(dx: float, dy: float) -> str:
    """Rough place on the disc as seen in the picture (north up, east left)."""
    ns = i18n.tr("nord") if dy < -0.2 else i18n.tr("sud") if dy > 0.2 else ""
    ew = i18n.tr("est") if dx < -0.2 else i18n.tr("ovest") if dx > 0.2 else ""
    part = " ".join(p for p in (ns, ew) if p) or i18n.tr("centro")
    edge = i18n.tr("vicino al bordo") if math.hypot(dx, dy) > 0.75 else ""
    return part + (", " + edge if edge else "")


def sun_images():
    from PIL import Image
    with st.container(border=True):
        st.markdown("#### ☀️ " + i18n.tr("Il Sole adesso (NASA SDO)"))
        c = st.columns([4.4, 1.6])
        i = c[0].radio("Vista", range(len(SDO)), horizontal=True, key="sv_sun_view", label_visibility="collapsed",
                       format_func=lambda k: SDO[k][1])
        code, name, why = SDO[i]
        z = viewctl.zoom_bar("sv_sun", c[1])
        raw = _fetch(SDO_URL.format(code))
        if not raw:
            st.info(i18n.tr("Immagine del Sole non disponibile: serve internet (sdo.gsfc.nasa.gov)."))
            return
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        ref = raw if code == "0193" else _fetch(SDO_URL.format("0193"))   # the marks come from 193 Å on every view
        spots = _hot_cached(ref) if ref else []
        if spots:
            img = mark_spots(img, spots, code.startswith("HMI"), "#ffd43b" if code == "0131" else "#22d3ee")
        img = viewctl.crop(img, z)
        cc = st.columns([1, 1.4])
        cc[0].image(img, width="stretch")
        cc[1].caption(i18n.tr(why) + ". " + i18n.tr("Immagini NASA SDO (pubblico dominio), aggiornate ogni pochi minuti. "
                                                     "Le regioni attive grandi alzano il flusso a microonde e il rumore "
                                                     "solare che misuri."))
        if spots:
            cc[1].markdown("**▼ " + i18n.tr("I punti più caldi") + "**")
            cc[1].markdown("\n".join(
                f"- **{n}** · " + i18n.tr("{x} volte più brillante del disco").format(x=f"{v:.1f}".replace(".", ",")
                                                                                     if i18n.get_lang() == "it" else f"{v:.1f}")
                + " · " + _where(dx, dy) for n, (dx, dy, v) in enumerate(spots, 1)))
            cc[1].caption(i18n.tr("Trovati sull'immagine a 193 Å (corona calda sopra le regioni attive, dove partono i "
                                  "brillamenti) e segnati su tutte le viste. 1 = il più brillante. Solo un'indicazione: "
                                  "il puntamento resta sul centro del Sole."))
        else:
            cc[1].caption(i18n.tr("Nessuna regione attiva molto brillante sul disco in questo momento."))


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
        lo, hi = viewctl.zoom_range(0, 360, z, az)
        part = (az - lo) / (hi - lo)                         # near an edge the name goes inwards: the frame would cut it
        fig.add_trace(go.Scatter(x=[az], y=[el], mode="markers+text", text=["🎯 " + i18n.tr("Parabola")],
                                 textposition="top right" if part < 0.05 else "top left" if part > 0.95 else "top center", marker=dict(size=14, color="#e03131", symbol="x"),
                                 hovertemplate="AZ %{x:.1f}° · EL %{y:.1f}°<extra></extra>", name=i18n.tr("Parabola")))
        top = max(max(hz["el"]) + 2, el + 3, 5.0)
        fig.update_layout(height=300, margin=dict(l=50, r=10, t=10, b=40), showlegend=False, plot_bgcolor="#dbe9f6",
                          xaxis=dict(title="AZ (°)", range=[lo, hi], dtick=30 if z < 2 else 5),
                          yaxis=dict(title="EL (°)", range=[min(-5.0, el - 2), top]), uirevision=f"sv_gnd{z}")
        st.plotly_chart(fig, width="stretch", key="sv_gnd_fig", theme=None, config=viewctl.CONFIG_NO_WHEEL)
        i = int(round(az)) % len(hz["az"])
        st.caption(f"{src} · " + i18n.tr("in quella direzione il terreno sale a") + f" {hz['el'][i]:.1f}° " +
                   i18n.tr("a") + f" {hz['dist_km'][i]:.1f} km. " +
                   i18n.tr("Per la misura ⛰️ Terra punta la parabola sotto il profilo, sul terreno vicino (EL negativa o "
                           "sul pendio): il terreno vale circa 290 K e riempie tutto il fascio."))


def _dish(key: str, default_el: float, default_az: float | None = None):
    """Where the dish points: the dish while tracking, else typed here (the suggested point as default)."""
    from emelab import ui_skydome
    trk = ui_skydome._tracking()
    if trk:
        return trk["az"], trk["el"], "🎯 " + i18n.tr("Parabola") + f" AZ {trk['az']:.1f}° EL {trk['el']:z.1f}°"
    c = st.columns([1, 1, 3])
    az = c[0].number_input("AZ parabola (°)", 0.0, 360.0, float(S.get(key + "_az", default_az if default_az is not None else 180.0)),
                           0.5, key=key + "_az")
    el = c[1].number_input("EL parabola (°)", -10.0, 90.0, float(S.get(key + "_el", default_el)), 0.5, key=key + "_el")
    c[2].caption(i18n.tr("Il tracking è spento: scrivi dove punta la parabola."))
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
    el = mo["el_radio"] if mo["el"] >= 20 else 40.0            # as the pages and the dish show it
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
        why.append(i18n.tr("troppo vicina all'orizzonte") + f" (EL {el:z.1f}°, " + i18n.tr("ostacoli a") + f" {hz:.0f}°)")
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
            st.markdown(f"❄️ **{i18n.tr('Punto consigliato')}: AZ {best['az']:.0f}° · EL {best['el']:z.1f}°** · " +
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
                               (az, el, "🎯 " + i18n.tr("Parabola")), degrees=True,
                               mark=(best["az"], best["el"], "❄️ " + i18n.tr("cielo freddo")) if best else None)
        if z:
            fig.update_xaxes(range=viewctl.zoom_range(0, 360, z, az))
            fig.update_yaxes(range=viewctl.zoom_range(0, 90, z, el))
        fig.update_layout(uirevision=f"sv_cs{z}")
        st.plotly_chart(i18n.translate_plotly(fig), width="stretch", key="sv_cs_dome", theme=None,
                        config=viewctl.CONFIG_NO_WHEEL)
        st.caption((i18n.tr("Come in 🌌 Volta celeste: Sole, Luna, pianeti, radiosorgenti e Via Lattea; i colori sono il "
                           "rumore dell'atmosfera, più forte in basso. Il cerchio ❄️ è il punto di cielo freddo consigliato, "
                           "alla stessa elevazione della Luna come serve per il Y. La parabola la sposti tu.")
                   if sg["moon"]["el"] >= 20 else
                   i18n.tr("Come in 🌌 Volta celeste: Sole, Luna, pianeti, radiosorgenti e Via Lattea; i colori sono il "
                           "rumore dell'atmosfera, più forte in basso. Il cerchio ❄️ è il punto di cielo freddo consigliato, "
                           "a 40° perché adesso la Luna è sotto i 20°. La parabola la sposti tu.")) +
                   (f" <span style='color:{ASSUMED_COLOR}'>" + i18n.tr("parabola 2,4 m η 65 % (nessuna configurazione per questa banda)") +
                    "</span>" if su_assumed else ""), unsafe_allow_html=True)
