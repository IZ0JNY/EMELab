# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🌌 Sky dome tab: the sky seen from the station (azimuth across, elevation up) coloured by the sky noise of the
atmosphere at the chosen band, with Sun, Moon, planets, strong radio sources, galactic plane and ecliptic; when the
dish points at the Moon or at the Sun, which bodies are near the beam and how many kelvin they add; the passes of
the coming 30 days."""
from __future__ import annotations

import html
import math
from datetime import datetime, timedelta, timezone

import numpy as np
import plotly.graph_objects as go
import streamlit as _st

from emelab import atmos, i18n, moon, skydome, sky, wizard, wxpath
from emelab import settings as openems_local
from emelab.stations import band_label

st = i18n.wrap(_st)
ASSUMED_COLOR = "#e8590c"
MARK = {"moon": ("#f5f0d0", 18), "sun": ("#ffb300", 18), "planet": ("#26a69a", 9), "source": ("#ab47bc", 9)}
ICON = {"Luna": "🌙", "Sole": "☀️"}


def _compass():
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "N"] if i18n.get_lang() == "en" else \
        ["N", "NE", "E", "SE", "S", "SO", "O", "NO", "N"]


def _local_tz():
    """None: astimezone(None) uses the time zone of this PC with the summer or winter time of each date."""
    return None


def _setup(D, f):
    for s in D.setups():
        if abs(float(s.get("band_ghz") or 0) - f) < 1.5 and s.get("D_m"):
            return s, False
    return {"D_m": 2.4, "eta_ap": 0.65, "edge_taper_db": 12.0}, True


def _weather():
    fc = _st.session_state.get("wz_fc") or []
    w = wxpath.wx_of(fc, datetime.now(timezone.utc))
    if w and w.get("t_c") is not None and w.get("rh") is not None:
        return {"t_c": w["t_c"], "rh": w["rh"], "p_hpa": w.get("p_hpa") or 1013.25}, False
    return dict(moon.STD_WX), True


def _t_atm(f, wx, el):
    z = atmos.zenith_attenuation(f, wx["t_c"], wx["rh"], wx["p_hpa"])["total"]
    return atmos.sky_temperature(atmos.slant_attenuation(z, max(el, 0.5)), wx["t_c"])


SKY_SCALE = [[0.0, "#050b1a"], [0.25, "#0b1736"], [0.5, "#1d1f4d"], [0.7, "#4a2160"], [0.85, "#a8396b"], [1.0, "#f08c4a"]]
PLANET_COL = {"Venere": "#fff3c4", "Marte": "#ff6b4a", "Giove": "#e9c99a", "Saturno": "#f2d27a"}
BG, FG = "#050b1a", "#dfe6ff"
# daytime sky: the same steps as SKY_SCALE, blue above and a pale warm horizon (atmosphere noise) below
DAY_SCALE = [[0.0, "#5fb2ee"], [0.25, "#6dbaf0"], [0.5, "#84c6f3"], [0.7, "#a6d6f6"], [0.85, "#e6c3a4"], [1.0, "#f4b26e"]]
DAY_BG = "#5fb2ee"
DAY_FG = "#0b2545"                   # dark labels on the light daytime sky


def phase_name(sun_el: float) -> str:
    """Day with the Sun up, night below −18° (end of the astronomical twilight), in agreement with the whole degrees written beside it."""
    el = round(sun_el)
    return "☀️ " + i18n.tr("giorno") if el >= 0 else "🌙 " + i18n.tr("notte") if el <= -18 else "🌆 " + i18n.tr("crepuscolo")


def daylight(sun_el: float) -> float:
    """0 = night (Sun below −18°, astronomical twilight over), 1 = full day (Sun above +6°), smooth in between."""
    x = min(1.0, max(0.0, (sun_el + 18.0) / 24.0))
    return x * x * (3 - 2 * x)


def _mix(c1: str, c2: str, k: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(a, b))


def _icon(b):
    if b["name"] in ICON:
        return ICON[b["name"]]
    if b.get("bh"):
        return "⚫"
    return "🪐" if b["kind"] == "planet" else "📡"


TRACK_BACK_H, TRACK_FWD_H = 12.0, 12.0          # Sun and Moon paths: where they were and where they will be


def _split(pts):
    """Az/El polyline with breaks below the horizon and across north (0/360°)."""
    xs, ys = [], []
    for a, e in pts:
        if e < 0 or (xs and xs[-1] is not None and abs(a - xs[-1]) > 180):
            xs.append(None)
            ys.append(None)
            if e < 0:
                continue
        xs.append(a)
        ys.append(e)
    return xs, ys


def _label_sides(pts, stars=(), cross=()) -> dict:
    """{name: textposition}: the name above its body, or on the first free side when it would cover another name.
    pts: [(name, az, el)], the most important first (degrees; a letter is about 1.6° × 5° on the page).
    stars: [(az, el)], left uncovered too when a side is free (the belt of Orion over «Ori A»).
    cross: the names under a crosshair, whose arms are longer than a body: see _off_cross()."""
    boxes = [(az - 6.0, el - 5.0, 12.0, 10.0) if n in cross else (az - 2.0, el - 1.5, 4.0, 5.0) for n, az, el in pts]
    names, sides, tight = [], [], False                                      # the bodies themselves are not covered
    for name, az, el in pts:
        w = 1.6 * (len(name) + 1)
        up, dn, sd = (5.2, 10.2, 6.1) if name in cross else (3.6, 8.6, 2.1)
        sides.append([(s, x, y, w, 5.0) for s, x, y in (
            ("top center", az - w / 2, el + up), ("bottom center", az - w / 2, el - dn),
            ("middle right", az + sd, el - 2.5), ("middle left", az - sd - w, el - 2.5),
            ("top left", az - w, el + up), ("top right", az, el + up))])

    def over(a, b):
        return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]

    def inside(f):
        return (-0.75 if f[0].startswith("middle") else 0) <= f[2] <= 88 and 0 <= f[1] <= 360 - f[3]   # 0.75: empty margin

    def on_body(i, f):
        return sum(over(f[1:], b) for j, b in enumerate(boxes) if not (pts[i][0] in cross and pts[j][0] in cross))

    def on_star(f):
        return any(f[1] - 0.4 < a < f[1] + f[3] + 0.4 and f[2] < e < f[2] + 5 for a, e in stars)

    for i, (name, az, el) in enumerate(pts):
        w = 1.6 * (len(name) + 1)
        free = [f for f in sides[i] if inside(f) and not on_body(i, f) and not any(over(f[1:], n[1:]) for n in names)]
        if not free:
            tight = True
            free = [sides[i][3 if az > 360 - w else 2 if az < w else 1 if el > 84 else -1]]
        names.append(next((f for f in free if not on_star(f)), free[0]))
    if tight:                                         # a crowd: two names at a time change side until none is covered
        def share(a, b):                              # how much of the name is covered: a hair is only the margin
            return (min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * \
                (min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])) if over(a, b) else 0.0

        def cost(i, f, j):
            return (20 * sum(share(f[1:], n[1:]) for k, n in enumerate(names) if k not in (i, j)) + 5 * on_body(i, f) +
                    0.5 * on_star(f) + 0.1 * [s[0] for s in sides[i]].index(f[0]))

        ok = [[f for f in s if inside(f)] or [n] for s, n in zip(sides, names)]
        for _ in range(3):
            before = list(names)
            for i in range(len(pts)):
                for j in range(i):
                    if abs(pts[i][1] - pts[j][1]) > 30 or abs(pts[i][2] - pts[j][2]) > 25:
                        continue
                    fi, fj = [[(cost(a, f, b), f) for f in ok[a]] for a, b in ((i, j), (j, i))]
                    names[i], names[j] = min(((ca + cb + 20 * share(a[1:], b[1:]), a, b) for ca, a in fi for cb, b in fj),
                                             key=lambda t: t[0])[1:]
            if names == before:
                break
    return {p[0]: n[0] for p, n in zip(pts, names)}


def _off_cross(text: str, side: str) -> str:
    """The text beyond the arms of the crosshair (Plotly leaves only the ring free)."""
    if side.startswith("top"):
        return text + "<br>\u00a0"
    if side.startswith("bottom"):
        return "\u00a0<br>" + text
    pad = "\u00a0" * 5
    return pad + text if side.endswith("right") else text + pad


def _glow(fig, x, y, color, sizes, opac, name=None, text=None, hover=None, symbol="circle", line=None, side="top center"):
    for i, (sz, op) in enumerate(zip(sizes, opac)):
        last = i == len(sizes) - 1
        fig.add_trace(go.Scatter(x=x, y=y, mode="markers+text" if (last and text) else "markers",
                                 marker=dict(size=sz, color=color, opacity=op, symbol=symbol,
                                             line=line if last and line else dict(width=0)),
                                 text=text if last else None, textposition=side,
                                 textfont=dict(color=FG, size=11), name=name, showlegend=bool(last and name),
                                 hovertext=hover if last else None, hoverinfo="text" if (last and hover) else "skip"))


def _dome(bl, f, wx, tracks, hz, tgt, hp, mw, stars, ecl, point=None, degrees=False, mark=None):
    fig = go.Figure()
    sun = next((b for b in bl if b["kind"] == "sun"), None)
    day = daylight(sun["el"]) if sun else 0.0          # night ↔ day from the real Sun at your station
    scale = [[a, _mix(c, d, day)] for (a, c), (_, d) in zip(SKY_SCALE, DAY_SCALE)]
    bg = _mix(BG, DAY_BG, day)
    night = 1.0 - day
    els = np.arange(0, 91, 1.0)
    tsky = [[_t_atm(f, wx, e)] * 2 for e in els]
    fig.add_trace(go.Heatmap(x=[0.0, 360.0], y=els, z=tsky, colorscale=scale, zmin=2.7, zmax=max(30.0, tsky[0][0]),
                             colorbar=dict(title=dict(text="Rumore<br>atmosfera (K)", font=dict(color=FG, size=11)),
                                           len=0.75, thickness=10, tickfont=dict(color=FG, size=10), outlinewidth=0),
                             hoverinfo="skip"))
    up = [(a, e, w) for a, e, w in mw if e > 0]                       # Milky Way: overlapping soft dots
    fig.add_trace(go.Scatter(x=[a for a, _, _ in up], y=[e for _, e, _ in up], mode="markers", hoverinfo="skip",
                             marker=dict(size=24, color=[f"rgba(190,205,255,{(0.04 + 0.09 * w) * (0.15 + 0.85 * night):.3f})" for _, _, w in up],
                                         line=dict(width=0)), name=i18n.tr("Via Lattea")))
    st_up = [s for s in stars if s[2] > 0 and (night > 0.25 or s[3] < 0.5)]   # by day only the brightest show
    sz = [max(2.0, 2.2 + (2.2 - s[3]) * 1.6) for s in st_up]
    fig.add_trace(go.Scatter(x=[s[1] for s in st_up], y=[s[2] for s in st_up], mode="markers", showlegend=False,
                             marker=dict(size=[z * 2.6 for z in sz], color=f"rgba(255,255,255,{0.10 * night:.3f})", line=dict(width=0)),
                             hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=[s[1] for s in st_up], y=[s[2] for s in st_up], mode="markers", name=i18n.tr("Stelle"),
                             marker=dict(size=sz, color=f"rgba(255,255,255,{0.25 + 0.75 * night:.2f})", line=dict(width=0)),
                             hovertext=[s[0] for s in st_up], hoverinfo="text"))
    xs, ys = _split(ecl)
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="rgba(255,214,102,0.55)", dash="dot", width=1.2),
                             name=i18n.tr("Eclittica"), hoverinfo="skip"))
    tz = _local_tz()
    for name, tr in tracks.items():
        # one continuous line through the body (Ivan 18/12: no broken Moon line): the last 12 h paler, the next 12 h full
        t_now = tr[0][0] + timedelta(hours=TRACK_BACK_H)
        col = "rgba(220,225,240,{})" if name == "Luna" else "rgba(255,190,60,{})"
        fut = [(a, e) for t, a, e in tr if t >= t_now]
        past = [(a, e) for t, a, e in tr if t < t_now] + fut[:1]
        for pts, alpha, label in ((past, 0.38, "ultime 12 ore"), (fut, 0.85, "prossime 12 ore")):
            xs, ys = _split(pts)
            if not any(x is not None for x in xs):
                continue
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=col.format(0.18 * alpha / 0.85), width=7),
                                     hoverinfo="skip", showlegend=False))
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=col.format(alpha), width=1.6),
                                     name=f"{ICON[name]} " + i18n.tr(label), hoverinfo="skip", legendgroup=name + label))
        marks = [(t, a, e) for t, a, e in tr if e > 4 and t.minute < 10 and t.hour % 3 == 0          # lower, the horizon cuts it
                 and not any(b["el_radio"] > 0 and abs(b["az"] - a) < 12 and -4 < e - b["el_radio"] < 12 for b in bl)]   # not under a name
        marks = [m for i, m in enumerate(marks)       # 24 h: the first and the last hour are the same, one over the other
                 if not any(n[0].hour == m[0].hour and abs(n[1] - m[1]) < 6 for n in marks[i + 1:])]
        fig.add_trace(go.Scatter(x=[a for _, a, _ in marks], y=[e for _, _, e in marks], mode="text", showlegend=False,
                                 text=[f"{t.astimezone(tz):%H}" for t, _, _ in marks], textposition="bottom center",
                                 textfont=dict(color=col.format(0.8), size=9), hoverinfo="skip"))
    if hz:                         # what is not free: a dark veil at night, a light grey one by day (the sky stays blue)
        a = list(range(0, 361))
        veil = _mix("#02040a", "#1b3a5c", day)
        rgb = ",".join(str(int(veil[i:i + 2], 16)) for i in (1, 3, 5))
        fig.add_trace(go.Scatter(x=a, y=[min(wizard.el_min(hz, x), 90) for x in a], fill="tozeroy", mode="lines",
                                 line=dict(color="#6d4c41", width=1.5), fillcolor=f"rgba({rgb},{0.85 * night + 0.22 * day:.2f})",
                                 name=i18n.tr("Orizzonte libero"), hoverinfo="skip"))
    vis = [b for b in bl if b["el_radio"] > 0]        # drawn at the elevation the pages show
    rank = {"sun": 0, "moon": 1, "planet": 2}
    near = [("🎯 " + "x" * len(point[2]), point[0], point[1])] if point and point[1] > -1 else []      # the dish first
    cross = [n[0] for n in near]
    if mark:                                          # the suggested point, often right under the dish
        near.append((mark[2], mark[0], mark[1]))
        if point and abs(point[0] - mark[0]) < 8 and abs(point[1] - mark[1]) < 8:
            cross.append(mark[2])
    side = _label_sides(near + [(b["name"], b["az"], b["el_radio"]) for b in
                                sorted(vis, key=lambda b: (rank.get(b["kind"], 3), -(b.get("flux_jy") or 0)))],
                        [(s[1], s[2]) for s in st_up], cross)
    for b in vis:
        hov = f"{_icon(b)} {i18n.tr(b['name'])}<br>AZ {b['az']:.1f}° · EL {b['el_radio']:z.1f}°"
        if b["kind"] == "sun":
            _glow(fig, [b["az"]], [b["el_radio"]], "#ffb300", [70, 44, 26], [0.10, 0.25, 1.0], i18n.tr("Sole"),
                  ["☀️ " + i18n.tr("Sole")], hov, side=side[b["name"]])
        elif b["kind"] == "moon":
            _glow(fig, [b["az"]], [b["el_radio"]], "#f2efe2", [56, 34, 22], [0.08, 0.22, 1.0], i18n.tr("Luna"),
                  ["🌙 " + i18n.tr("Luna")], hov, line=dict(color="#bdbdbd", width=1), side=side[b["name"]])
        elif b["kind"] == "planet":
            _glow(fig, [b["az"]], [b["el_radio"]], PLANET_COL.get(b["name"], "#26a69a"), [22, 9], [0.25, 1.0], None,
                  [i18n.tr(b["name"])], hov, side=side[b["name"]])
        elif b.get("bh"):
            _glow(fig, [b["az"]], [b["el_radio"]], "#ff8c1a", [30, 20], [0.12, 0.28], None, None, None)
            _glow(fig, [b["az"]], [b["el_radio"]], "#000000", [12], [1.0], None, [b["name"]],
                  hov + "<br>" + i18n.tr(b.get("bh_note", "")), line=dict(color="#ffb347", width=2.5), side=side[b["name"]])
        else:
            _glow(fig, [b["az"]], [b["el_radio"]], "#c77dff", [22, 10], [0.25, 1.0], None, [b["name"]],
                  hov + f"<br>{b['flux_jy']:.0f} Jy", symbol="diamond", side=side[b["name"]])
    for tr in [t for t in fig.data if t.type == "scatter" and t.mode == "markers+text"]:   # names over every symbol
        fig.add_trace(go.Scatter(x=tr.x, y=tr.y, mode="markers+text", text=tr.text, textposition=tr.textposition,
                                 textfont=tr.textfont, marker=dict(size=tr.marker.size, opacity=0), showlegend=False, hoverinfo="skip"))
        tr.mode, tr.text = "markers", None
    if point and point[1] > -1:                       # the dish: crosshair and beam ring (×3 so that it shows)
        _glow(fig, [point[0]], [point[1]], "#00e5ff", [34], [0.18], None)
        fig.add_trace(go.Scatter(x=[point[0]], y=[point[1]], mode="markers+text", text=[_off_cross(point[2], side[near[0][0]])],
                                 textposition=side[near[0][0]], textfont=dict(color="#00e5ff" if day < 0.5 else "#00566b", size=12),
                                 marker=dict(size=22, symbol="circle-open", color="#00e5ff", line=dict(width=2)),
                                 name=point[2], hovertext=f"{point[2]} AZ {point[0]:.2f}° · EL {point[1]:.2f}°",
                                 hoverinfo="text"))
        fig.add_trace(go.Scatter(x=[point[0]], y=[point[1]], mode="markers", showlegend=False, hoverinfo="skip",
                                 marker=dict(size=30, symbol="cross-thin-open", color="#00e5ff", line=dict(width=1.5))))
    if mark:
        ice = "#a5d8ff" if day < 0.5 else "#003a5c"                      # readable on the blue sky too
        fig.add_trace(go.Scatter(x=[mark[0]], y=[mark[1]], mode="markers+text", textposition=side[mark[2]],
                                 text=[_off_cross(mark[2], side[mark[2]]) if mark[2] in cross else mark[2]],
                                 textfont=dict(color=ice),
                                 marker=dict(size=16, color="rgba(0,0,0,0)", line=dict(color=ice, width=2), symbol="circle"),
                                 name=i18n.tr("Punto consigliato"),
                                 hovertemplate="❄️ AZ %{x:.0f}° · EL %{y:.1f}°<extra></extra>"))
    # legend entries for the kinds drawn without a legend of their own
    for lab, col, sym, ln in ((i18n.tr("Pianeti"), "#e9c99a", "circle", None), (i18n.tr("Radiosorgenti"), "#c77dff", "diamond", None),
                              (i18n.tr("Buchi neri"), "#000000", "circle", dict(color="#ffb347", width=2.5))):
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=lab,
                                 marker=dict(color=col, size=10, symbol=sym, line=ln or dict(width=0))))
    if sun:
        phase = phase_name(sun["el"])
        fig.add_annotation(x=0.005, y=0.99, xref="paper", yref="paper", xanchor="left", yanchor="top", showarrow=False,
                           text=f"{phase} · {i18n.tr('Sole a')} {sun['el_radio']:+z.0f}°", font=dict(color=FG, size=12),
                           bgcolor="rgba(0,0,0,0.25)" if day < 0.5 else "rgba(255,255,255,0.45)")
    fig.update_layout(height=560, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor=bg, paper_bgcolor=bg, uirevision="sd",
                      font=dict(color=FG), hoverlabel=dict(bgcolor="#111a33", font=dict(color=FG)),
                      xaxis=dict(range=[0, 360], tickvals=list(range(0, 361, 15 if degrees else 45)),
                                 ticktext=[f"{a}°" for a in range(0, 361, 15)] if degrees else _compass(),
                                 title="Azimut (°)" if degrees else "Azimut",
                                 showgrid=True, gridcolor="rgba(255,255,255,0.06)", zeroline=False, automargin=True),
                      yaxis=dict(range=[0, 90], automargin=True, title="Elevazione (°)", showgrid=True,
                                 gridcolor="rgba(255,255,255,0.06)", zeroline=False),
                      legend=dict(orientation="h", y=-0.16, font=dict(color=FG), bgcolor="rgba(0,0,0,0)"))
    if day >= 0.5:                 # light sky: dark text and grid
        fg = DAY_FG
        for tr in fig.data:
            if getattr(tr, "textfont", None) is not None and tr.textfont.color == FG:
                tr.textfont.color = fg
        fig.update_traces(selector=dict(type="heatmap"), colorbar=dict(title=dict(font=dict(color=fg)), tickfont=dict(color=fg)))
        fig.update_annotations(font=dict(color=fg))
        fig.update_layout(font=dict(color=fg), legend=dict(font=dict(color=fg)),
                          xaxis=dict(gridcolor="rgba(11,37,69,0.10)"), yaxis=dict(gridcolor="rgba(11,37,69,0.10)"))
    return i18n.translate_plotly(fig)


def _zoom_side(x: float, y: float, size: float, others, span: float) -> str:
    """Where the name goes in the view around the pointing: above, below near the top edge or when another name is there.
    x, y: in units of the span; the half height is about 110 px. others: [(dx, dy, size, side)] already placed."""
    def middle(yy, sz, s):
        return yy * 110 + (sz / 2 + 8) * (1 if s.startswith("top") else -1)
    taken = [(ox / span * 110, middle(oy / span, os, s)) for ox, oy, os, s in others]
    for s in ("top center", "bottom center"):
        m = middle(y, size, s)
        if abs(m) < 102 and not any(abs(x * 110 - tx) < 80 and abs(m - tm) < 15 for tx, tm in taken):
            return s
    return "bottom center" if y > 0 else "top center"


def _zoom(res, bl, span):
    """Around the beam axis: offsets in cross-elevation and elevation, circles at 1, 3 and 10 beamwidths."""
    tgt, hp = res["target"], res["hpbw"]
    fig = go.Figure()
    th = np.linspace(0, 2 * math.pi, 120)
    for k, lab in ((0.5, "HPBW"), (1.5, "3 HPBW"), (5.0, "10 HPBW")):
        r = k * hp
        if r < span * 1.2:
            fig.add_trace(go.Scatter(x=r * np.cos(th), y=r * np.sin(th), mode="lines", name=lab,
                                     line=dict(color="#90caf9", dash="dot" if k > 0.5 else "solid", width=1),
                                     hoverinfo="skip"))
    xs, ys, txt, cols, sizes, side = [], [], [], [], [], []
    for b in bl:
        dx = ((b["az"] - tgt["az"] + 180) % 360 - 180) * math.cos(math.radians(tgt["el"]))
        dy = b["el"] - tgt["el"]
        if abs(dx) <= span and abs(dy) <= span:
            xs.append(dx)
            ys.append(dy)
            txt.append(_icon(b) + " " + i18n.tr(b["name"]))
            cols.append("#000000" if b.get("bh") else MARK[b["kind"]][0])
            sizes.append(max(8, min(60, b["diam_deg"] / span * 400)) if b["kind"] in ("sun", "moon") else 9)
            side.append(_zoom_side(dx / span, dy / span, sizes[-1], list(zip(xs, ys, sizes, side)), span))
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers+text", text=txt, textposition=side or "top center",
                             textfont=dict(color=FG),
                             marker=dict(color=cols, size=sizes, line=dict(color="#ffb347", width=1)), showlegend=False,
                             hovertemplate="%{text}: %{x:+.2f}°, %{y:+.2f}°<extra></extra>"))
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor=BG, paper_bgcolor=BG,
                      font=dict(color=FG),
                      title=dict(text=i18n.tr("Intorno al puntamento") + f" (±{span:.0f}°)", font=dict(color=FG), y=0.97, yanchor="top"),
                      xaxis=dict(range=[-span, span], title="ΔAZ·cos EL (°)", zeroline=False, showgrid=False),
                      yaxis=dict(range=[-span, span], title="ΔEL (°)", scaleanchor="x", zeroline=False, showgrid=False,
                                 automargin=True),
                      legend=dict(orientation="h", y=-0.2, font=dict(color=FG)))
    return i18n.translate_plotly(fig)


TRACK_FRESH_S = 10.0          # dish reading older than this: tracking considered not active
LIVE_REFRESH_S = 3
WATCH_S = 10                         # how often the still dome checks whether the dish started tracking


def _norm(x: str) -> str:
    return "".join(ch for ch in (x or "").lower() if ch.isalnum())


def _tracked_name(target: str, bl: list[dict]) -> str | None:
    """Tracking target («Moon», «Sun», «CasA», …) → name of a body on the dome, or None."""
    t = _norm(target)
    if not t:
        return None
    if t in ("moon", "luna", "lua", "lune", "mond"):
        return "Luna"
    if t in ("sun", "sole", "sol", "soleil", "sonne"):
        return "Sole"
    for b in bl:
        n = _norm(b["name"].split("(")[0])
        if n and (n == t or n in t or t in n):
            return b["name"]
    return None


@_st.cache_data(max_entries=4, show_spinner=False)
def _background(t, lat, lon, h):
    """Sun/Moon paths (last and next 12 h), Milky Way, stars and ecliptic: they move slowly, computed once a minute, so the live
    refresh every 3 s only moves the dish and the bodies near it."""
    from emelab import astro
    trk = astro.track(t - timedelta(hours=TRACK_BACK_H), TRACK_BACK_H + TRACK_FWD_H, 10.0, lat, lon, h)
    tracks = {"Luna": [(s.t, s.moon.az, s.moon.el_radio) for s in trk], "Sole": [(s.t, s.sun.az, s.sun.el_radio) for s in trk]}
    mw_rd = skydome.milky_way()
    mw = [(a, e, w) for (a, e), (_, _, w) in zip(skydome.radec_to_azel([(r, d) for r, d, _ in mw_rd], t, lat, lon), mw_rd)]
    stars = [(n, a, e, m) for (n, _, _, m), (a, e) in
             zip(skydome.STARS, skydome.radec_to_azel([(r, d) for _, r, d, _ in skydome.STARS], t, lat, lon))]
    ecl = skydome.radec_to_azel(skydome.ecliptic(t), t, lat, lon)
    return tracks, mw, stars, ecl


def _tracking() -> dict | None:
    """What the dish is tracking now (🎯 Tracking tab): target text and dish AZ/EL. None when the controller is not
    connected or does not answer, the data are old or the tracking is off."""
    from emelab import dish
    if not dish.linked():
        return None
    last = dish.get().last
    if not last or not last.get("tracking") or last.get("dish_az") is None or last.get("dish_el") is None:
        return None
    if (datetime.now(timezone.utc) - last["utc"]).total_seconds() > TRACK_FRESH_S:
        return None
    return {"target": last.get("target") or "", "az": float(last["dish_az"]), "el": float(last["dish_el"]),
            "utc": last["utc"]}


def tab(D):
    stn = D.station()
    if not stn.get("lat"):
        st.info("Inserisci nominativo e locator nella scheda Stazione: la volta celeste parte dalla tua posizione.")
        return
    st.markdown("### 🌌 Volta celeste")
    st.caption("Il cielo visto dalla tua stazione: azimut in orizzontale, elevazione in verticale. I colori sono il "
               "rumore del cielo dovuto all'atmosfera alla banda scelta (alle microonde è quasi tutto lì, più forte "
               "in basso). Sopra: Sole, Luna, i pianeti e le radiosorgenti più forti. Sotto: chi è vicino al fascio "
               "quando punti la Luna o il Sole, e quanti kelvin aggiunge.")
    from emelab import dish
    live = dish.linked()
    f = getattr(_st, "fragment", None)
    if live and f and _tracking():       # the dish is tracking: the dome follows the dish every 3 s
        f(run_every=LIVE_REFRESH_S)(_live_body)(D, stn)
    else:                                # not tracking: drawn once, still; a tiny watcher notices when tracking starts
        _body(D, stn)
        if live and f:
            f(run_every=WATCH_S)(_watch)()


def _watch():
    if _tracking():
        _st.rerun()


def _live_body(D, stn):
    if not _tracking():                  # tracking stopped: back to the still dome
        _st.rerun()
    _body(D, stn)


def _follow_now():
    _st.session_state["sd_follow"] = True


def _pinned():
    _st.session_state["sd_follow"] = False


def _shift(minutes):
    S = _st.session_state
    dt = datetime.combine(S["sd_day"], S["sd_time"]) + timedelta(minutes=minutes)
    S["sd_day"], S["sd_time"], S["sd_follow"] = dt.date(), dt.time(), False


def _utc_of(day_l, time_l) -> datetime:
    return datetime.combine(day_l, time_l).astimezone().astimezone(timezone.utc)


def _from_utc():
    """The UTC field was changed: same UTC day, new UTC time → local day and time of the dome."""
    S = _st.session_state
    u = datetime.combine(_utc_of(S["sd_day"], S["sd_time"]).date(), S["sd_time_utc"], tzinfo=timezone.utc)
    loc = u.astimezone().replace(tzinfo=None)
    S["sd_day"], S["sd_time"], S["sd_follow"] = loc.date(), loc.time(), False


def _when(box) -> datetime:
    """Day and local time of the dome: now (following the clock) until you change them with the calendar, the clock,
    by typing, or with the −60/−10/+10/+60 min buttons; «Adesso» goes back to the clock."""
    S = _st.session_state
    if S.get("sd_follow", True):
        now_l = datetime.now().astimezone().replace(second=0, microsecond=0, tzinfo=None)
        S["sd_day"], S["sd_time"] = now_l.date(), now_l.time()
    S["sd_time_utc"] = _utc_of(S["sd_day"], S["sd_time"]).time()      # always the same instant as the local one
    cc = box.columns([1.3, 1, 1])
    day_l = cc[0].date_input("Giorno", key="sd_day", format="DD/MM/YYYY", on_change=_pinned)
    time_l = cc[1].time_input("Ora (locale)", key="sd_time", step=60, on_change=_pinned,
                              help="ora del tuo PC (UTC+1 in inverno, UTC+2 in estate): scrivila o sceglila dall'elenco")
    cc[2].time_input("Ora (UTC)", key="sd_time_utc", step=60, on_change=_from_utc,
                     help="la stessa ora in UTC, come in WSJT-X e nei log: puoi scrivere anche qui")
    b = box.columns(5)
    for col, m in zip((b[0], b[1], b[3], b[4]), (-60, -10, 10, 60)):
        col.button(f"{m:+d} min", key=f"sd_dt{m}", on_click=_shift, args=(m,), width="stretch")
    b[2].button("🕒 Adesso", key="sd_now", on_click=_follow_now, width="stretch",
                type="primary" if not S.get("sd_follow", True) else "secondary")
    return _utc_of(day_l, time_l)


def _body(D, stn):
    S = _st.session_state
    lat, lon, h = float(stn["lat"]), float(stn["lon"]), float(stn.get("height_m") or 0.0)
    trk_dd = _tracking()
    c = st.columns([1.35, 1.25, 1.9])
    bands = {k: f for k, f in moon.BANDS}
    from emelab import active
    active.follow("sd_band", active.nearest(bands, D, bands.get), D)
    bk = c[0].radio("Banda", list(bands), format_func=band_label, horizontal=True, key="sd_band")
    f = bands[bk]
    opts = ["Luna", "Sole", "AZ/EL"]
    labels = {"Luna": "🌙 " + i18n.tr("Luna"), "Sole": "☀️ " + i18n.tr("Sole"), "AZ/EL": "✍️ " + i18n.tr("AZ/EL a mano")}
    t = datetime.now(timezone.utc).replace(microsecond=0)
    if trk_dd:
        bl = skydome.bodies(t, lat, lon, h, f)
        tracked = _tracked_name(trk_dd["target"], bl)
        if tracked in ("Luna", "Sole"):
            S["sd_tgt"] = tracked                       # «Punto verso» follows what the dish is tracking
        c[1].radio("Punto verso", opts, horizontal=True, key="sd_tgt", format_func=lambda k: labels[k], disabled=True,
                   help="il corpo che la parabola sta inseguendo")
        c[2].markdown(f"🎯 **{i18n.tr("Tracking")}**: {html.escape(trk_dd['target'] or '?')} · "
                      f"{i18n.tr('parabola')} AZ {trk_dd['az']:.2f}° · EL {trk_dd['el']:z.2f}° · "
                      f"{trk_dd['utc'].astimezone(_local_tz()):%H:%M:%S}")
        target = tracked if tracked in ("Luna", "Sole") else None
        az_el, exclude = (trk_dd["az"], trk_dd["el"]), tracked
    else:
        bl = None
        target = c[1].radio("Punto verso", opts, horizontal=True, key="sd_tgt", format_func=lambda k: labels[k],
                            help="con il tracking attivo (🎯 Tracking) si sceglie da solo")
        az_el, exclude, tracked = None, None, None
        if target == "AZ/EL":                 # simulation: where the dish points, on the day and at the time you choose
            cc = c[2].columns(2)
            az_el = (cc[0].number_input("AZ (°)", 0.0, 360.0, float(S.get("sd_man_az", 180.0)), 0.1, key="sd_man_az"),
                     cc[1].number_input("EL (°)", -5.0, 90.0, float(S.get("sd_man_el", 30.0)), 0.1, key="sd_man_el"))
            target = None
        t = _when(c[2])
    su, su_assumed = _setup(D, f)
    wx, wx_assumed = _weather()
    sfu = S.get("em_flux")
    D_m, eta, taper = float(su["D_m"]), float(su.get("eta_ap") or 0.65), float(su.get("edge_taper_db") or 12.0)
    tsys = su.get("feedlab_tsys")
    info = [f"⌀ {D_m:.2f} m · η {eta * 100:.0f} %",
            f"{t.astimezone(_local_tz()):%d/%m/%Y %H:%M:%S} ({t:%H:%M} UTC)"]
    assumed = []
    if su_assumed:
        assumed.append(i18n.tr("parabola 2,4 m η 65 % (nessuna configurazione per questa banda)"))
    if wx_assumed:
        assumed.append(i18n.tr("atmosfera standard 15 °C, 60 %"))
    if not sfu:
        assumed.append(i18n.tr("Sole") + f" {skydome.QUIET_SUN_SFU_15G4:.0f} SFU " + i18n.tr("a 15,4 GHz"))
    if not tsys:
        assumed.append("Tsys 80 K")
    st.markdown(" · ".join(info) + ("" if not assumed else f" · <span style='color:{ASSUMED_COLOR}'>" +
                                    i18n.tr("presunto") + ": " + ", ".join(assumed) + "</span>"), unsafe_allow_html=True)
    tsys = float(tsys or 80.0)

    bl = bl or skydome.bodies(t, lat, lon, h, f)
    res = skydome.noise_when_pointing(target or "Luna", t, lat, lon, h, f, D_m, eta, taper, sfu, bl=bl,
                                      az_el=az_el, exclude=exclude)
    tg = res["target"]
    vis_rows = [r for r in res["rows"] if not r["hidden"]]
    near = [r for r in vis_rows if r["dt_k"] >= 0.5 or r["sep_hpbw"] <= 3]
    if trk_dd:                                          # the alarm first, where the eye goes while tracking
        if near:
            st.error("⚠️ " + i18n.tr("Vicino al fascio adesso") + ": " + " · ".join(
                f"{_icon(next(b for b in bl if b['name'] == r['name']))} {i18n.tr(r['name'])} {r['sep_deg']:.2f}° "
                f"(+{r['dt_k']:.2f} K)" for r in near[:4]))
        else:
            st.success("🎯 " + i18n.tr("Tracking in corso: nessun oggetto vicino al fascio") +
                       f" ({sum(r['dt_k'] for r in vis_rows):.2f} K " + i18n.tr("in tutto") + ").")
    tracks, mw, stars, ecl = _background(t.replace(second=0), lat, lon, h)
    hz = openems_local.load_settings().get("horizon") or None
    point = (tg["az"], tg["el_radio"], "🎯 " + i18n.tr("Parabola")) if az_el is not None else None
    st.plotly_chart(_dome(bl, f, wx, tracks, hz, tg, res["hpbw"], mw, stars, ecl, point,
                          degrees=az_el is not None), width="stretch", key="sd_dome", theme=None)

    tot = sum(r["dt_k"] for r in res["rows"])
    t_atm = _t_atm(f, wx, tg["el_radio"])
    m = st.columns(4)
    lab = (f"{ICON[target]} " + i18n.tr(target)) if target and az_el is None else \
        ("🎯 " + i18n.tr("Parabola") if trk_dd else "✍️ " + i18n.tr("Puntamento a mano"))
    m[0].metric(lab, f"AZ {tg['az']:.1f}° · EL {tg['el_radio']:z.1f}°")
    m[1].metric("Fascio a −3 dB", f"{res['hpbw']:.2f}°", f"G {res['gmax_dbi']:.1f} dBi", delta_color="off")
    m[2].metric("Rumore dagli altri corpi", f"{tot:.2f} K", f"{10 * math.log10((tsys + tot) / tsys):+z.2f} dB " +
                i18n.tr("su Tsys"), delta_color="inverse" if tot > 1 else "off")
    m[3].metric("Cielo (atmosfera) a quella EL", f"{t_atm:.0f} K", delta_color="off")
    if tg["el_radio"] < 0:
        st.warning(i18n.tr("Il puntamento è sotto l'orizzonte") + f" (EL {tg['el_radio']:z.1f}°).")
    if not trk_dd:
        worst = vis_rows[0] if vis_rows else None
        if worst and worst["dt_k"] >= 1:
            st.warning(f"{ICON.get(worst['name'], '')} {i18n.tr(worst['name'])} " + i18n.tr("a") +
                       f" {worst['sep_deg']:.1f}° " + i18n.tr("dal fascio aggiunge") + f" {worst['dt_k']:.1f} K.")
        else:
            st.success(i18n.tr("Nessun corpo rumoroso vicino al fascio: meno di 1 K in tutto."))

    c = st.columns([1, 1])
    span = max(5.0, min(20.0, 12 * res["hpbw"]))
    c[0].plotly_chart(_zoom(res, bl, span), width="stretch", key="sd_zoom", theme=None)
    by = {b["name"]: b for b in bl}
    rows = [{"Corpo": f"{_icon(by[r['name']])} {i18n.tr(r['name'])}", "Distanza (°)": round(r["sep_deg"], 2),
             "In fasci": round(r["sep_hpbw"], 1), "T se puntato (K)": round(r["t_on_axis_k"], 2),
             "Attenuazione (dB)": round(r["rel_db"], 1), "Aggiunge (K)": round(r["dt_k"], 3),
             "EL (°)": round(r["el_radio"], 1)} for r in vis_rows]
    c[1].dataframe(rows, hide_index=True, width="stretch", height=360)
    st.caption("«T se puntato»: temperatura d'antenna con la parabola puntata proprio su quel corpo. «Attenuazione»: "
               "lobo principale gaussiano, poi l'inviluppo dei lobi laterali ITU-R S.465 (32 − 25 log θ dBi): è un "
               "limite alto, i lobi veri sono quasi sempre più bassi. Alle microonde solo il Sole conta davvero: "
               "radiosorgenti e pianeti danno meno di 1 K a una parabola di 2–3 m.")
    if trk_dd:
        st.caption("Con il tracking attivo, il centro del fascio è la posizione vera della parabola letta dal "
                   "Controller e la pagina si aggiorna ogni 3 secondi. Il corpo tracciato non è "
                   "nell'elenco.")

    with st.expander("⚫ " + i18n.tr("I buchi neri nel cielo")):
        moon_b = by["Luna"]
        st.dataframe([{"Buco nero": f"⚫ {b['name']}", "Cos'è": i18n.tr(b["bh_note"]), "AZ (°)": round(b["az"], 1),
                       "EL (°)": round(b["el_radio"], 1), "Dalla Luna (°)": round(skydome._sep(b["u"], moon_b["u"]), 1),
                       "Flusso (Jy)": round(b["flux_jy"], 3)} for b in bl if b.get("bh")], hide_index=True, width="stretch")
        st.caption("Alle microonde i buchi neri non disturbano l'EME: Sgr A* dà al massimo qualche decimo di kelvin, M87 "
                   "qualche centesimo, quelli stellari (Cyg X-1, V404 Cyg, GRS 1915+105) sono millesimi o centesimi di jansky. Si vedono nella volta per "
                   "curiosità; Sgr A* e Cen A da qui restano bassi, a sud.")
    if target in ("Luna", "Sole"):
        st.markdown("#### 📅 " + i18n.tr("Prossimi 30 giorni") + f": {ICON[target]} " + i18n.tr(target) + " " +
                    i18n.tr("vicino a corpi rumorosi"))
        ev = _approaches(t.replace(minute=0, second=0).isoformat(), lat, lon, h, f, D_m, eta, taper, target, sfu)
        if not ev:
            st.info("Nessun passaggio vicino con il bersaglio sopra l'orizzonte.")
        else:
            tz = _local_tz()
            st.dataframe([{"Quando": f"{e['t'].astimezone(tz):%d/%m %H:%M}", "Corpo": f"{_icon(by[e['name']])} {i18n.tr(e['name'])}",
                           "Distanza min (°)": round(e["sep_deg"], 2), "Aggiunge (K)": round(e["dt_k"], 2),
                           "EL bersaglio (°)": round(e["target_el"], 1)} for e in ev], hide_index=True, width="stretch")
    st.caption(i18n.tr("Sorgenti: Baars et al. 1977 (Cas A, Tau A, Cyg A, Vir A, con il calo secolare); Ori A e Sgr A "
                       "indicativi; pianeti de Pater 1990.") + " " + i18n.tr("Idea da YAEC di IC8TEM."))


@_st.cache_data(ttl=3600, show_spinner=False)
def _approaches(t_iso, lat, lon, h, f, D_m, eta, taper, target, sfu):
    return skydome.close_approaches(datetime.fromisoformat(t_iso), 30, lat, lon, h, f, D_m, eta, taper,
                                    step_min=30.0, min_dt_k=0.5, near_deg=2.0, target=target, sun_sfu=sfu)
