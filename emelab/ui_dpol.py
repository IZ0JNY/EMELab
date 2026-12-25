# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🌐 Dpol tab: a world map of the spatial polarisation offset against our station (green: the same polarisation
arrives, red: turned by up to 90°), the Moon horizon and the point with the Moon at the zenith, the EME stations of
the band in use on it, Dpol over the Moon pass for some DX stations, and the Faraday rotation per band to show why it
does not count from 10 GHz up. Physics in emelab/dpol.py.

The band: from WSJT-X when it is on (an RF dial, or the 144 MHz IF + the transverter of the setup in use), otherwise
the setup in use. Dpol itself does not change with frequency; the band picks the stations and the Faraday row."""
from __future__ import annotations

import base64
import html
import io
import math
from datetime import datetime, timedelta, timezone

import numpy as np
import plotly.graph_objects as go
import streamlit as _st

from emelab import active, astro, dpol, dx, i18n, stations, transverters
from emelab import settings as openems_local

st = i18n.wrap(_st)
ASSUMED_COLOR = "#e8590c"
LAT_MIN, LAT_MAX = -60.0, 84.0           # Antarctica and the far north left out: nobody does EME there
STEP_DEG = 0.25
# |Dpol| colour scale: green (same polarisation) → yellow → orange → red (crossed)
SCALE = [(0.0, "#0b8a4a"), (0.17, "#4cb648"), (0.33, "#b5d936"), (0.45, "#f5d53a"), (0.62, "#f59a23"),
         (0.8, "#e8462a"), (1.0, "#b3122a")]
OCEAN_UP, OCEAN_DOWN = (16, 44, 74), (9, 22, 38)          # sea with the Moon up / below the horizon
LAND_DOWN = (74, 85, 101)                                   # land without the Moon
ISO_DEG = (15, 30, 45, 60, 75)


def _local_tz():
    """None: astimezone(None) uses the time zone of this PC with the summer or winter time of each date."""
    return None


def _hhmm(t):
    return f"{t.astimezone(_local_tz()):%H:%M}"


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _lut() -> np.ndarray:
    """256 colours of SCALE."""
    xs = np.array([p for p, _ in SCALE])
    cs = np.array([_hex(c) for _, c in SCALE], float)
    x = np.linspace(0, 1, 256)
    return np.stack([np.interp(x, xs, cs[:, k]) for k in range(3)], axis=1).astype(np.uint8)


def _wsjtx_dial():
    try:
        from emelab import ui_live
        svc = ui_live._svc()
        return (svc.status or {}).get("dial_hz") if ui_live._wsjtx_live(svc) else None
    except Exception:
        return None


def _freq(D) -> tuple[float, str]:
    """(MHz, text saying where it comes from)."""
    trvs = openems_local.load_settings().get("radio_trvs") or transverters.DEFAULT_TRANSVERTERS
    mhz, src, trv = dpol.real_freq(_wsjtx_dial(), trvs, active.band_ghz(D))
    if src == "wsjtx":
        return mhz, "WSJT-X"
    if src == "wsjtx_if":
        return mhz, "WSJT-X (IF 144 MHz + " + (trv or "transverter") + ")"
    return mhz, i18n.tr("configurazione in uso")


_ST_CACHE: dict = {}


def _stations(D, band: str | None) -> tuple[list[dict], str]:
    """_stations_read, kept until the stations or the log change: the live map redraws every few seconds and going
    through 131,000 stations each time made the tab slow (0.1.30)."""
    try:
        q = tuple(D.con.execute("SELECT COUNT(*), MAX(id) FROM qsos").fetchone())
    except Exception:
        q = None
    ver = D.stations_version() if hasattr(D, "stations_version") else None
    key = (str(getattr(D, "path", "")), band)
    hit = _ST_CACHE.get(key)
    if ver is not None and hit and hit[0] == (ver, q):
        return [dict(x) for x in hit[1][0]], hit[1][1]
    out = _stations_read(D, band)
    if ver is not None:
        _ST_CACHE[key] = ((ver, q), out)
    return [dict(x) for x in out[0]], out[1]


def _stations_read(D, band: str | None) -> tuple[list[dict], str]:
    """EME stations with a locator: those active on the band (EME Directory, heard, or a QSO in the log on it); when
    none is, those with any EME evidence from 10 GHz up. Returns (stations, «band» / «eme» / «none»). Plain CALL3
    entries without any EME evidence are left out: they can be tens of thousands."""
    lab = stations.band_label(band) if band else None
    log_band, log_any = {}, set()
    try:
        for call, b in D.con.execute("SELECT DISTINCT call, band FROM qsos"):
            if stations.band_label(b) in {stations.band_label(k) for k in stations.BANDS_MHZ}:
                log_any.add(call)
                log_band.setdefault(stations.band_label(b), set()).add(call)
    except Exception:
        pass
    on_band, eme = [], []
    for r in D.stations():
        loc = (r.get("locator") or "").strip()
        if len(loc) < 4:
            continue
        d = r.get("data") or {}
        bands = {stations.band_label(b) for b in D.directory_of(d)} | \
                {stations.band_label(b) for b in ((d.get("heard") or {}).get("bands") or [])}
        if not bands and r["call"] not in log_any:
            continue
        try:
            ll = astro.locator_to_latlon(loc)
        except Exception:
            continue
        x = {"call": r["call"], "locator": loc.upper(), "loc": ll,
             "pol": ((d.get("pol") or {}).get(band)) if band else None}
        eme.append(x)
        if lab and (lab in bands or r["call"] in log_band.get(lab, set())):
            on_band.append(x)
    if on_band:
        return on_band, "band"
    return (eme, "eme") if eme else ([], "none")


# ------------------------------------------------------------------ map
def _image(w: dict, mode: str, my_pol: str) -> tuple[str, np.ndarray]:
    """PNG (data URI) of the map: land coloured by |Dpol| (or by the mismatch with the usual V/H polarisations)
    where the Moon is up, grey where it is not, the sea darker where the Moon is below the horizon."""
    lat = w["lat"]
    rows = (lat >= LAT_MIN) & (lat <= LAT_MAX)
    d = w["dpol"][rows][::-1]                                   # row 0 = north
    el = w["el"][rows][::-1]
    h, wd = d.shape
    if mode == "loss":
        LO, LA = np.meshgrid(w["lon"], lat[rows][::-1])
        na = (LO >= -170.0) & (LO <= -50.0) & (LA >= 12.0)      # dx.default_pol: H in North America, V elsewhere
        cross = np.where(na, my_pol != "H", my_pol == "H")
        d = dpol.fold(d + np.where(cross, 90.0, 0.0))
    a = np.abs(d)
    full = dpol.land_mask(int(360 / STEP_DEG), int(180 / STEP_DEG))
    land = full[int((90 - LAT_MAX) / STEP_DEG):int((90 - LAT_MIN) / STEP_DEG)]
    land = land[:h, :wd]
    up = el > 0
    img = np.zeros((h, wd, 3), np.uint8)
    img[:] = OCEAN_DOWN
    img[up] = OCEAN_UP
    img[land & ~up] = LAND_DOWN
    lut = _lut()
    idx = np.clip(np.nan_to_num(a / 90.0 * 255.0), 0, 255).astype(int)
    m = land & up
    img[m] = lut[idx[m]]
    from PIL import Image
    im = Image.fromarray(img).resize((wd * 2, h * 2), Image.BICUBIC)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), a


def _isolines(w: dict, me: tuple | None = None):
    """Lines of equal |Dpol| (where the Moon is up), as plotly traces with a label each, away from each other, from
    your station and from the Moon at the zenith."""
    import contourpy
    z = np.abs(w["dpol"])
    z = np.ma.masked_invalid(z)
    gen = contourpy.contour_generator(w["lon"], w["lat"], z, line_type="SeparateCode")
    tr, labels = [], []
    busy = [(w["sub"][1] + d, w["sub"][0]) for d in (0, 15, 30)] + ([(me[1] + d, me[0]) for d in (0, 15, 30)] if me else [])
    for lev in ISO_DEG:
        xs, ys = [], []
        best = None
        for seg in gen.lines(lev)[0]:
            if len(seg) < 12:
                continue
            xs += seg[:, 0].tolist() + [None]               # tolist: ten times faster than list() of numpy floats
            ys += seg[:, 1].tolist() + [None]
            k = len(seg) // 2
            for j in range(0, len(seg), max(1, len(seg) // 40)):
                x, y = float(seg[j, 0]), float(seg[j, 1])
                if not (LAT_MIN + 5 < y < LAT_MAX - 5 and -172 < x < 172):
                    continue
                room = min([24.0] + [math.hypot((x - a) * 0.6, y - b) for a, b in busy])     # clear of the other names
                score = (room, -abs(j - k) / len(seg))
                if best is None or score > best[0]:
                    best = (score, x, y)
        if xs:
            tr.append(go.Scatter(x=xs, y=ys, mode="lines", hoverinfo="skip", showlegend=False,
                                 line=dict(color="rgba(255,255,255,0.55)", width=1, dash="dot")))
        if best:
            labels.append((best[1], best[2], f"{lev}°"))
            busy.append((best[1], best[2]))
    return tr, labels


def _beside(lon: float, px: int) -> dict:
    """A name on the right of its point; on the left near the east edge of the map, or it covers the colour bar."""
    return dict(xanchor="right", xshift=-px) if lon > 135 else dict(xanchor="left", xshift=px)


def _map(w: dict, mode: str, my_pol: str, me: tuple, my_loc_txt: str, dxs: list[dict], dx_now: list[dict],
         title: str) -> go.Figure:
    uri, _ = _image(w, mode, my_pol)
    dlab = "Dpol" if mode == "dpol" else i18n.tr("Scarto V/H")
    if mode == "loss":                                          # the stations too: their V/H against ours
        dx_now = [dict(v, dpol=dpol.fold(v["dpol"] + (90.0 if (s.get("pol") or dx.default_pol(*s["loc"])) != my_pol else 0.0)))
                  for s, v in zip(dxs, dx_now)]
        dx_now = [dict(v, loss_db=dpol.loss_db(v["dpol"])) for v in dx_now]
    fig = go.Figure()
    fig.add_layout_image(dict(source=uri, xref="x", yref="y", x=-180, y=LAT_MAX, sizex=360, sizey=LAT_MAX - LAT_MIN,
                              sizing="stretch", layer="below"))
    cx, cy = dpol.coastlines()
    fig.add_trace(go.Scatter(x=cx, y=cy, mode="lines", hoverinfo="skip", showlegend=False,
                             line=dict(color="rgba(255,255,255,0.35)", width=0.6)))
    for lat in range(-60, 90, 30):                               # graticule
        fig.add_trace(go.Scatter(x=[-180, 180], y=[lat, lat], mode="lines", hoverinfo="skip", showlegend=False,
                                 line=dict(color="rgba(255,255,255,0.07)", width=1)))
    for lon in range(-150, 180, 30):
        fig.add_trace(go.Scatter(x=[lon, lon], y=[LAT_MIN, LAT_MAX], mode="lines", hoverinfo="skip", showlegend=False,
                                 line=dict(color="rgba(255,255,255,0.07)", width=1)))
    if mode == "dpol":
        iso, labels = _isolines(w, me)
        for t in iso:
            fig.add_trace(t)
        for x, y, txt in labels:
            fig.add_annotation(x=x, y=y, text=txt, showarrow=False, font=dict(size=10, color="rgba(255,255,255,0.9)"),
                               bgcolor="rgba(9,22,38,0.55)", borderpad=1)
    hx, hy = dpol.horizon_line(w["t"])                           # Moon on the horizon: glow + line
    for wdt, alpha in ((7, 0.12), (3, 0.25), (1.4, 0.95)):
        fig.add_trace(go.Scatter(x=hx, y=hy, mode="lines", hoverinfo="skip", showlegend=False,
                                 line=dict(color=f"rgba(255,244,214,{alpha})", width=wdt)))
    # EME stations
    if dxs:
        vis = [(s, v) for s, v in zip(dxs, dx_now) if v["el_dx"] > 0]
        hid = [(s, v) for s, v in zip(dxs, dx_now) if v["el_dx"] <= 0]
        if hid:
            fig.add_trace(go.Scatter(
                x=[s["loc"][1] for s, _ in hid], y=[s["loc"][0] for s, _ in hid], mode="markers",
                marker=dict(size=6, color="rgba(0,0,0,0)", line=dict(color="rgba(220,226,235,0.6)", width=1)),
                name=i18n.tr("Stazioni senza Luna"),
                text=[f"<b>{html.escape(s['call'])}</b> {s['locator']}<br>" + i18n.tr("Luna sotto l'orizzonte") +
                      f" (El {astro.shown_el(v['el_dx']):z.0f}°)" for s, v in hid], hovertemplate="%{text}<extra></extra>"))
        if vis:
            fig.add_trace(go.Scatter(
                x=[s["loc"][1] for s, _ in vis], y=[s["loc"][0] for s, _ in vis], mode="markers",
                marker=dict(size=9, color=[abs(v["dpol"]) for _, v in vis], cmin=0, cmax=90,
                            colorscale=[[p, c] for p, c in SCALE], line=dict(color="white", width=1.2)),
                name=i18n.tr("Stazioni EME con la Luna"),
                text=[f"<b>{html.escape(s['call'])}</b> {s['locator']}<br>{dlab} {v['dpol']:+z.0f}° · " +
                      i18n.tr("perdita") + f" {v['loss_db']:.1f} dB<br>" + i18n.tr("Luna") +
                      f" El {astro.shown_el(v['el_dx']):z.0f}°" + ("" if v["el_me"] > 0 else " · " + i18n.tr("da te non c'è"))
                      for s, v in vis], hovertemplate="%{text}<extra></extra>"))
    # the Moon at the zenith
    sla, slo = w["sub"]
    for size, col in ((34, "rgba(255,244,214,0.12)"), (22, "rgba(255,244,214,0.3)"), (13, "#fff4d6")):
        fig.add_trace(go.Scatter(x=[slo], y=[sla], mode="markers", hoverinfo="skip", showlegend=False,
                                 marker=dict(size=size, color=col, line=dict(width=0))))
    fig.add_trace(go.Scatter(x=[slo], y=[sla], mode="markers", showlegend=False, marker=dict(size=13, opacity=0),
                             hovertemplate=i18n.tr("Luna allo zenit") + f" (El 90°)<br>{sla:.1f}°, {slo:.1f}°<extra></extra>"))
    fig.add_annotation(x=slo, y=sla, text="🌕 " + i18n.tr("Luna allo zenit"), showarrow=False, **_beside(slo, 16),
                       font=dict(size=12, color="#fff4d6"), bgcolor="rgba(9,22,38,0.65)", borderpad=3)
    # our station
    fig.add_trace(go.Scatter(x=[me[1]], y=[me[0]], mode="markers", showlegend=False,
                             marker=dict(symbol="star", size=20, color="#ffd43b", line=dict(color="#1b1b1b", width=1.2)),
                             hovertemplate=f"{html.escape(my_loc_txt)}<br>" + i18n.tr("Luna") +
                                           f" Az {w['me_az']:.0f}° El {w['me_el_radio']:z.1f}°<extra></extra>"))
    fig.add_annotation(x=me[1], y=me[0], text=f"<b>{html.escape(my_loc_txt)}</b> · El {w['me_el_radio']:z.1f}°", showarrow=False,
                       **_beside(me[1], 14), yshift=10, font=dict(size=12, color="#1b1b1b"),
                       bgcolor="rgba(255,212,59,0.92)", borderpad=3)
    # colour bar
    ticks = [0, 15, 30, 45, 60, 75, 90]
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", showlegend=False, hoverinfo="skip",
                             marker=dict(colorscale=[[p, c] for p, c in SCALE], cmin=0, cmax=90, color=[0],
                                         showscale=True, colorbar=dict(
                                             tickvals=ticks, ticktext=[f"{v}° · {dpol.loss_db(v):.1f} dB" if 0 < v < 90 else f"{v}°" for v in ticks],
                                             tickfont=dict(color="#dfe7f1", size=11), thickness=14, len=0.9,
                                             outlinewidth=0, x=1.0, xpad=8))))
    fig.add_annotation(text="|Dpol|" if mode == "dpol" else i18n.tr("|scarto|"), showarrow=False, xref="paper", yref="paper",
                       x=1.0, y=0.95, xanchor="left", yanchor="bottom", xshift=6, yshift=10,          # clear of «90°»
                       font=dict(color="#dfe7f1", size=12))
    fig.update_layout(
        title=dict(text=title, font=dict(color="#eef3f9", size=15), x=0.01, y=0.985),
        height=600, margin=dict(l=8, r=8, t=40, b=8), paper_bgcolor="#091626", plot_bgcolor="#091626",
        xaxis=dict(range=[-180, 180], showgrid=False, zeroline=False, visible=False, constrain="domain"),
        yaxis=dict(range=[LAT_MIN, LAT_MAX], showgrid=False, zeroline=False, visible=False, scaleanchor="x", scaleratio=1),
        legend=dict(orientation="h", x=0.01, y=0.01, bgcolor="rgba(9,22,38,0.6)", font=dict(color="#dfe7f1", size=11)),
        hoverlabel=dict(bgcolor="#0f2238", font=dict(color="#eef3f9")), dragmode="pan",
        uirevision="dpol_map")                  # the zoom stays when the map redraws every minute or at another time
    return fig


def _shown(el) -> np.ndarray:
    return np.array([astro.shown_el(float(e)) for e in el])


def _time_plot(ser: dict, picks: list[dict], t_now: datetime, t_sel: datetime) -> go.Figure:
    fig = go.Figure()
    xs = [t.astimezone(_local_tz()).replace(tzinfo=None) for t in ser["t"]]
    for lo, hi, col in ((0, dpol.GOOD_DEG, "rgba(11,138,74,0.10)"), (dpol.GOOD_DEG, dpol.BAD_DEG, "rgba(245,213,58,0.13)"),
                        (dpol.BAD_DEG, 90, "rgba(232,70,42,0.10)")):
        fig.add_hrect(y0=lo, y1=hi, fillcolor=col, line_width=0, layer="below")
        fig.add_hrect(y0=-hi, y1=-lo, fillcolor=col, line_width=0, layer="below")
    palette = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#8c564b", "#e377c2"]
    for i, s in enumerate(picks):
        y = ser["dpol"][:, i].copy()
        jump = np.abs(np.diff(y)) > 90                       # wrap from +90° to −90°: break the line there
        y[1:][jump] = np.nan
        loss = dpol.loss_db(np.nan_to_num(y))
        fig.add_trace(go.Scatter(x=xs, y=y, mode="lines", name=s["call"], line=dict(width=2.4, color=palette[i % len(palette)]),
                                 customdata=np.stack([loss, _shown(ser["el_dx"][:, i]), _shown(ser["el_me"])], axis=1),
                                 hovertemplate=f"<b>{html.escape(s['call'])}</b> %{{x|%H:%M}}<br>Dpol %{{y:+.0f}}° · " +
                                               i18n.tr("perdita") + " %{customdata[0]:.1f} dB<br>" + i18n.tr("Luna") +
                                               " El DX %{customdata[1]:.0f}° · " + i18n.tr("da te") +
                                               " %{customdata[2]:.0f}°<extra></extra>"))
    fig.add_vline(x=t_now.astimezone(_local_tz()).replace(tzinfo=None), line=dict(color="#555", width=1, dash="dot"))
    fig.add_vline(x=t_sel.astimezone(_local_tz()).replace(tzinfo=None), line=dict(color="#e03131", width=1.5))
    fig.update_layout(uirevision="dpol_timeplot")
    fig.update_layout(height=330, margin=dict(l=8, r=8, t=36, b=8),
                      title=dict(text=i18n.tr("Dpol durante il passaggio della Luna (ore locali, solo con la Luna da tutti e due)"),
                                 font=dict(size=14)),
                      yaxis=dict(range=[-90, 90], tickvals=[-90, -60, -30, 0, 30, 60, 90], ticksuffix="°", title="Dpol"),
                      xaxis=dict(tickformat="%H:%M"), legend=dict(orientation="h", y=-0.15), hovermode="x unified")
    return fig


# ------------------------------------------------------------------ tab
LIVE_REFRESH_S = 60


def _pinned():
    _st.session_state["dpol_follow"] = False


def _follow_now():
    _st.session_state["dpol_follow"] = True


def _shift(minutes):
    S = _st.session_state
    dt = datetime.combine(S["dpol_day"], S["dpol_time"]) + timedelta(minutes=minutes)
    S["dpol_day"], S["dpol_time"], S["dpol_follow"] = dt.date(), dt.time(), False


def _utc_of(day_l, time_l) -> datetime:
    return datetime.combine(day_l, time_l).astimezone().astimezone(timezone.utc)


def _from_utc():
    """The UTC field was changed: same UTC day, new UTC time → local day and time."""
    S = _st.session_state
    u = datetime.combine(_utc_of(S["dpol_day"], S["dpol_time"]).date(), S["dpol_time_utc"], tzinfo=timezone.utc)
    loc = u.astimezone().replace(tzinfo=None)
    S["dpol_day"], S["dpol_time"], S["dpol_follow"] = loc.date(), loc.time(), False


def _when(box, follow: bool) -> datetime:
    """Day and time of the map, as in 🌌 Volta celeste: now (following the clock) until you change the day, the local or
    UTC time or press −60/−10/+10/+60 min; «Adesso» goes back to real time. Any day works: a forecast."""
    S = _st.session_state
    if follow or "dpol_day" not in S:
        now_l = datetime.now().astimezone().replace(second=0, microsecond=0, tzinfo=None)
        S["dpol_day"], S["dpol_time"] = now_l.date(), now_l.time()
    S["dpol_time_utc"] = _utc_of(S["dpol_day"], S["dpol_time"]).time()
    cc = box.columns([1.3, 1, 1])
    day_l = cc[0].date_input("Giorno", key="dpol_day", format="DD/MM/YYYY", on_change=_pinned)
    time_l = cc[1].time_input("Ora (locale)", key="dpol_time", step=60, on_change=_pinned,
                              help="ora del tuo PC: scrivila o sceglila dall'elenco; qualsiasi giorno, anche per una previsione")
    cc[2].time_input("Ora (UTC)", key="dpol_time_utc", step=60, on_change=_from_utc,
                     help="la stessa ora in UTC, come in WSJT-X e nei log: puoi scrivere anche qui")
    b = box.columns(5)
    for col, m in zip((b[0], b[1], b[3], b[4]), (-60, -10, 10, 60)):
        col.button(f"{m:+d} min", key=f"dpol_dt{m}", on_click=_shift, args=(m,), width="stretch")
    b[2].button("🕒 Adesso", key="dpol_now", on_click=_follow_now, width="stretch",
                type="secondary" if follow else "primary",
                help="torna alla Luna di adesso: la mappa si aggiorna da sola ogni minuto")
    return _utc_of(day_l, time_l)


def tab(D):
    """Real time by default: the map is the Moon of this minute and redraws itself every minute; moving the time
    cursor stops it on that moment, «🕒 Adesso» (red while not live) goes back to real time."""
    follow = _st.session_state.get("dpol_follow", True)
    frag = getattr(_st, "fragment", None)
    if follow and frag:
        frag(run_every=LIVE_REFRESH_S)(_body)(D, True)
    else:
        _body(D, False)


def _body(D, live_built: bool):
    S = _st.session_state
    if S.get("dpol_follow", True) != live_built and getattr(_st, "fragment", None):
        _st.rerun()                               # switched live on/off from inside the fragment: redraw the whole tab
    follow = S.get("dpol_follow", True)
    stn = D.station()
    if not stn.get("lat"):
        st.info("Inserisci nominativo e locator nella scheda 🏠 Stazione: la mappa Dpol parte dalla tua posizione.")
        return
    me = (float(stn["lat"]), float(stn["lon"]))
    loc_txt = (stn.get("locator") or "").upper() or f"{me[0]:.2f}, {me[1]:.2f}"
    f_mhz, src = _freq(D)
    band = stations.band_of(f_mhz)
    st.markdown("### 🌐 Dpol · " + i18n.tr("rotazione della polarizzazione"))
    st.caption("Con antenne lineari (V o H) l'antenna di un'altra stazione, vista dalla Luna, è girata rispetto alla tua: "
               "è lo scarto spaziale di polarizzazione, il «Dpol» di WSJT-X. Verde: arriva la stessa polarizzazione; "
               "rosso: girata fino a 90° (incrociata). È geometria pura, uguale su tutte le bande: la rotazione di "
               "Faraday, enorme a 144 MHz, da 10 GHz in su è di qualche decimo di grado al massimo.")

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    c = st.columns([3.6, 2.1, 0.9, 1.1])
    t_sel = _when(c[0], follow)
    if follow:
        t_sel = now
    times = dpol.pass_around(me, t_sel) or [t_sel + timedelta(minutes=10 * i) for i in range(73)]
    mode = c[1].radio("Colore", ["dpol", "loss"], key="dpol_mode", horizontal=True,
                      format_func=lambda m: i18n.tr("Dpol geometrico") if m == "dpol" else i18n.tr("Con V/H usuali"),
                      help="«Con V/H usuali»: V in Europa e nel resto del mondo, H in Nord America; una stazione H e una V "
                           "partono già incrociate (90°) e Dpol le avvicina o le allontana")
    my_pol = c[2].radio("La tua polarizzazione", ["V", "H"], key="dpol_mypol", horizontal=True,
                        index=0 if (openems_local.load_settings().get("my_pol") or dx.default_pol(*me)) != "H" else 1)
    c[3].markdown("<div style='height:1.9rem'></div>", unsafe_allow_html=True)
    show_st = c[3].toggle("Stazioni EME", value=True, key="dpol_show")

    w = dpol.world(t_sel, me, STEP_DEG)
    dxs, scope = _stations(D, band)
    dx_now = dpol.at(t_sel, me, [s["loc"] for s in dxs])
    fara = dpol.faraday_table(t_sel, me, f_mhz)
    cur = next((r for r in fara if r["current"]), fara[-1])
    n_vis = sum(1 for v in dx_now if v["common"])
    n_good = sum(1 for v in dx_now if v["common"] and abs(v["dpol"]) < dpol.GOOD_DEG)
    bl = stations.band_label(band or f_mhz / 1000.0)
    chips = [
        ("📻", i18n.tr("Frequenza"), f"{f_mhz:,.3f} MHz".replace(",", "."), src,
         i18n.tr("WSJT-X acceso: la sua frequenza (con la media frequenza a 144 MHz si aggiunge l'oscillatore del "
                 "transverter della configurazione in uso); WSJT-X spento: la configurazione in uso"), None),
        ("🌙", i18n.tr("Luna da te") + f" {_hhmm(t_sel)}", f"El {w['me_el_radio']:z.1f}°", f"Az {w['me_az']:.0f}°", "", None),
        ("👥", i18n.tr("Luna in comune"), f"{n_vis} " + i18n.tr("stazioni"), f"{n_good} " + i18n.tr("con |Dpol| sotto 30°"),
         i18n.tr("stazioni EME attive su questa banda (EME Directory, ascolti, log)") if scope == "band" else
         i18n.tr("stazioni EME da 10 GHz in su (nessuna risulta attiva su questa banda)"), None),
        ("🧲", f"Faraday {bl}", f"≈ {cur['path_deg']:.2f}°",
         i18n.tr("trascurabile") if cur["path_deg"] < 3 else i18n.tr("da considerare"),
         i18n.tr("rotazione di Faraday andata e ritorno nel caso peggiore, con una ionosfera media: va come 1/f²"),
         ASSUMED_COLOR),
    ]
    st.markdown("<div style='display:flex;gap:10px;flex-wrap:wrap;margin:2px 0 8px'>" + "".join(
        f"<div title='{html.escape(tip, quote=True)}' style='flex:1 1 200px;border:1px solid #e3e7ee;border-radius:12px;"
        f"padding:6px 12px;background:linear-gradient(135deg,#f7f9fc,#eef3f9)'>"
        f"<div style='font-size:.78rem;color:#5c6b7e'>{ic} {html.escape(lab)}</div>"
        f"<div style='font-size:1.25rem;font-weight:600;color:{col or '#14213d'}'>{html.escape(val)}"
        f" <span style='font-size:.8rem;font-weight:400;color:#5c6b7e'>{html.escape(sub)}</span></div></div>"
        for ic, lab, val, sub, tip, col in chips) + "</div>", unsafe_allow_html=True)
    if w["me_el_radio"] <= 0:
        st.warning(i18n.tr("A quest'ora la Luna da te è sotto l'orizzonte: la mappa mostra comunque Dpol rispetto alla tua posizione."))

    title = ("Dpol " + i18n.tr("rispetto a") + f" {loc_txt} · {stations.band_label(band or f_mhz / 1000.0)} · "
             + f"{t_sel.astimezone(_local_tz()):%d/%m %H:%M}"
             + (" · 🟢 " + i18n.tr("in tempo reale") if follow else " · " + i18n.tr("previsione") if t_sel > now else ""))
    fig = _map(w, mode, my_pol, me, loc_txt, dxs if show_st else [], dx_now if show_st else [], title)
    from emelab import charts
    charts.buttons(st, fig, "dpol_map")
    st.plotly_chart(fig, width="stretch", key="dpol_map", theme=None,
                    config={"displaylogo": False, "scrollZoom": False, "doubleClick": "reset", "displayModeBar": True,
                            "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d"]})
    st.caption("Zoom: pulsanti 🔍 − / 🔍 + e ◀ ▶ sopra la mappa, trascina per spostarti, doppio clic per "
               "tornare a tutto il mondo. Grigio: da lì la Luna è sotto l'orizzonte. Linea chiara: la Luna sull'orizzonte. Linee tratteggiate: "
               "|Dpol| 15°, 30°, 45°, 60°, 75°. Perdita con due antenne lineari girate di Dpol: 30° → 1,2 dB, 45° → 3 dB, "
               "60° → 6 dB. Vicino al punto con la Luna allo zenit Dpol cambia in fretta da un posto all'altro.")

    # ---- Dpol over the pass for some stations, and the table
    if dxs:
        ser_all = dpol.series(me, [s["loc"] for s in dxs], times[0], max(1.0, (times[-1] - times[0]).total_seconds() / 3600), 10.0)
        common_min = np.sum(~np.isnan(ser_all["dpol"]), axis=0) * 10
        order = [i for i in np.argsort(-common_min) if common_min[i] > 0]
        calls = [dxs[i]["call"] for i in order] + [s["call"] for i, s in enumerate(dxs) if i not in order]
        default = []
        for i in order:                       # the longest common windows, but from different parts of the world
            if common_min[i] >= 60 and all(abs(dxs[i]["loc"][1] - dxs[j]["loc"][1]) > 25 or
                                           abs(dxs[i]["loc"][0] - dxs[j]["loc"][0]) > 20 for j in default):
                default.append(i)
            if len(default) == 5:
                break
        default = [dxs[i]["call"] for i in default] or [dxs[i]["call"] for i in order[:5]]
        c2 = st.columns([2, 1.2])
        picks = c2[0].multiselect("Stazioni nel grafico", calls, default=default, key="dpol_picks", max_selections=8,
                                  help="all'inizio 5 stazioni da zone diverse del mondo con molta Luna in comune con te in questo passaggio")
        sel = [dxs[[s["call"] for s in dxs].index(c)] for c in picks]
        if sel:
            idx = [[s["call"] for s in dxs].index(c) for c in picks]
            ser = {"t": ser_all["t"], "el_me": ser_all["el_me"], "dpol": ser_all["dpol"][:, idx], "el_dx": ser_all["el_dx"][:, idx]}
            c2[0].plotly_chart(_time_plot(ser, sel, now, t_sel), width="stretch", key="dpol_timeplot")
        rows = []
        for i in order[:40]:
            s, v = dxs[i], dx_now[i]
            rows.append({i18n.tr("Nominativo"): s["call"], "Locator": s["locator"],
                         "Dpol (°)": round(v["dpol"]) if v["common"] else None,
                         i18n.tr("Perdita (dB)"): round(v["loss_db"], 1) if v["common"] else None,
                         i18n.tr("El DX"): round(astro.shown_el(v["el_dx"])), i18n.tr("Luna in comune (min)"): int(common_min[i])})
        c2[1].markdown("**" + i18n.tr("Alle") + f" {_hhmm(t_sel)}**")
        if rows:
            c2[1].dataframe(rows, hide_index=True, height=330, width="stretch")
        else:
            c2[1].caption("Nessuna stazione con la Luna in comune in questo passaggio.")
    else:
        st.caption("Nessuna stazione EME con locator: importale nella scheda 👥 Stazioni EME per vederle sulla mappa.")

    with st.expander("🧲 Rotazione di Faraday per banda (perché da 10 GHz in su non conta)"):
        st.markdown(f"<span style='color:{ASSUMED_COLOR}'>" + i18n.tr("presunto") + "</span>: " +
                    i18n.tr("ionosfera media (5 TECU di notte, fino a 35 TECU col Sole alto) e campo magnetico a dipolo; "
                            "con tempeste magnetiche o al massimo del ciclo solare può raddoppiare.") +
                    f" {i18n.tr('Contenuto elettronico verticale ora')}: {dpol.faraday_one_way(t_sel, *me, 1000.0)['vtec']:.0f} TECU.",
                    unsafe_allow_html=True)
        st.dataframe([{i18n.tr("Banda"): (f"{r['f_mhz']:.0f} MHz" if r["f_mhz"] < 10000 else stations.band_label(r["f_mhz"] / 1000.0))
                       + (" ◀" if r["current"] else ""),
                       i18n.tr("Solo andata (°)"): stations.sig(r['one_way_deg']), i18n.tr("Andata e ritorno, caso peggiore (°)"): stations.sig(r['path_deg']),
                       i18n.tr("Effetto"): (i18n.tr("mezzo giro o più: la polarizzazione arriva a caso") if r["path_deg"] >= 180 else
                                            i18n.tr("da compensare") if r["path_deg"] >= 10 else
                                            i18n.tr("piccolo") if r["path_deg"] >= 1 else i18n.tr("trascurabile"))}
                      for r in fara], hide_index=True, width="stretch")

    with st.expander("📚 La fisica e le fonti"):
        st.markdown(i18n.tr(_PHYSICS))


_PHYSICS = """**Scarto spaziale di polarizzazione (Dpol).** Il campo elettrico di un'antenna lineare, visto dalla Luna, è girato dell'angolo parallattico della Luna in quel posto: tan q = cos φ · sin Az / (sin φ · cos El − cos φ · cos Az · sin El). La Luna conserva l'orientamento di una polarizzazione lineare (inverte solo il senso di quella circolare), quindi tra due stazioni con lo stesso tipo di antenna Dpol = q(DX) − q(tu), riportato tra −90° e +90°, e la perdita è −10·log(cos² Dpol). Dpol è nullo lungo il cerchio massimo che passa per te e per il punto con la Luna allo zenit, e vicino a quel punto cambia rapidamente.

**Rotazione di Faraday.** Nella ionosfera il piano di polarizzazione gira di Ω = 2,36·10⁴ · B∥ · N_T / f² radianti (B∥ in tesla lungo il raggio, N_T contenuto elettronico obliquo in elettroni/m², f in Hz). Con 1/f²: a 144 MHz da mezzo giro a più giri, a 432 MHz da decine a centinaia di gradi, a 1296 MHz da pochi gradi a decine, a 10 GHz da centesimi a decimi di grado: poco di notte, di più col Sole alto.

**Fonti**
- J. Taylor K1JT, WSJT-X, lib/astro.f90 (calcolo di «Dpol» nella finestra Astronomical Data) e WSJT-X User Guide, sezione Astronomical Data.
- J. Meeus, *Astronomical Algorithms*, 2ª ed., cap. 14 (angolo parallattico, eq. 14.1).
- ITU-R P.531-15, *Ionospheric propagation data and prediction methods required for the design of satellite networks and systems*, §4.1 (rotazione di Faraday).
- Coste: Natural Earth 110 m (pubblico dominio)."""
