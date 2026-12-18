# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🪐 EVE tab (Earth–Venus–Earth): Venus now (position, distance, echo delay, Doppler and spread on the band in
use), the echo budget with the station's own setups band by band (how far from a detection, how much
integration), what would be needed (dish × power), the calendar of the best windows around inferior conjunction
with the Sun separation, the TX/RX cycle set by the round-trip time, the passive alternative («Venus noise») and
the precedents. Physics in emelab/venus.py; assumed values in orange like everywhere in EMELab. No simulated data."""
from __future__ import annotations

import html
import math
from datetime import datetime, timedelta, timezone

import numpy as np
import plotly.graph_objects as go
import streamlit as _st

from emelab import active, analysis, atmos, i18n, sky, stations, venus

st = i18n.wrap(_st)
ASSUMED_COLOR = "#e8590c"
OK, BAD, WARN = "#2b8a3e", "#c92a2a", "#e67700"
BAND_COLORS = {"10G": "#1c7ed6", "24G": "#f76707", "47G": "#e03131", "76G": "#f2c200", "134G": "#2f9e44"}
CAL_MONTHS = 40
SUN_SEP_MIN_HPBW = 10.0          # Sun farther than 10 beamwidths: its sidelobes stay below the noise — PRESUNTO
RX_HOURS_DAY = 4.0               # half of ~8 h with Venus high: one dish transmits, then listens


def _tz():
    return datetime.now().astimezone().tzinfo


def _o(txt: str) -> str:
    return f"<span style='color:{ASSUMED_COLOR}'>{txt}</span>"


def _fmt_t(s: float) -> str:
    if not math.isfinite(s):
        return "∞"
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return f"{s / 60:.0f} min"
    if s < 2 * 86400:
        return f"{s / 3600:.1f} h"
    d = s / 86400
    if d < 365 * 3:
        return f"{d:.0f} " + i18n.tr("giorni")
    y = d / 365.25
    return f"{y:,.0f} " + i18n.tr("anni") if y < 1e6 else f"10<sup>{math.log10(y):.0f}</sup> " + i18n.tr("anni")


@_st.cache_data(ttl=6 * 3600, show_spinner=False)
def _calendar(lat, lon, day0: str):
    t0 = datetime.fromisoformat(day0)
    rows = []
    for i in range(0, CAL_MONTHS * 31, 2):
        v = venus.now(t0 + timedelta(days=i, hours=12), lat, lon)
        rows.append((t0 + timedelta(days=i), v.dist_au, v.sun_sep_deg, v.spread_hz_per_ghz))
    conj = venus.inferior_conjunctions(t0, CAL_MONTHS / 12)
    return rows, conj


@_st.cache_data(ttl=600, show_spinner=False)
def _today(lat, lon, h, day0: str):
    return venus.track(datetime.fromisoformat(day0), 24, 10, lat, lon, h)


def _setup_for(D, key):
    rows = [s for s in D.setups() if active.band_key_of(s.get("band_ghz")) == key]
    if not rows:
        return None
    cur = active.setup(D)
    return next((s for s in rows if cur and s.get("id") == cur.get("id")), rows[0])


def _best(cal, f):
    """Closest day with the Sun far enough (calendar rows): (date, distance km, spread per GHz)."""
    min_sep = SUN_SEP_MIN_HPBW * sky.hpbw_deg(f, 2.4)
    ok = [r for r in cal if r[2] >= min_sep]
    if not ok:
        return None
    r = min(ok, key=lambda x: x[1])
    return r[0], r[1] * venus.AU_KM, r[3]


def _budget_row(key, s, dist_km, spread_per_ghz, el, best=None):
    f = active.BAND_GHZ[key]
    D_m = float(s.get("D_m") or 2.4)
    eta = float(s.get("eta_ap") or 0.6)
    p = float(s.get("tx_w") or 0.0)
    z = atmos.zenith_attenuation(f, 15.0, 60.0)["total"]
    a = atmos.slant_attenuation(z, max(el, 20.0))
    tsys = analysis.tsys_cold(s, atmos.sky_temperature(a, 15.0))["sys"]
    b = venus.budget(f, dist_km, max(p, 0.001), D_m, eta, tsys, spread_per_ghz * f,
                     line_loss_db=2 * a, rx_hours_per_day=RX_HOURS_DAY)
    nz = venus.noise_detection(f, dist_km, D_m, eta, tsys, hpbw=analysis.hpbw_of(s))
    bb = None
    if best:
        bb = venus.budget(f, best[1], max(p, 0.001), D_m, eta, tsys, best[2] * f, line_loss_db=2 * a,
                          rx_hours_per_day=RX_HOURS_DAY)
    return {"key": key, "f": f, "D": D_m, "p": p, "tsys": tsys, "b": b, "nz": nz, "hp": analysis.hpbw_of(s),
            "best": bb, "best_date": best[0] if best else None}


def tab(D):
    stn = D.station()
    if not stn.get("lat"):
        st.info("Inserisci nominativo e locator nella scheda 🏠 Stazione: la scheda EVE parte dalla tua posizione.")
        return
    lat, lon, h = float(stn["lat"]), float(stn["lon"]), float(stn.get("height_m") or 0.0)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    v = venus.now(now, lat, lon, h)
    key = active.band(D)
    f = active.band_ghz(D)
    st.markdown("### 🪐 EVE · " + i18n.tr("Terra-Venere-Terra"))
    st.caption("L'eco più lontana che un radioamatore possa cercare: Venere, da 38 a 260 milioni di km. Qui vedi dove "
               "si trova adesso, quanto tarda l'eco, quanto è debole con la tua stazione banda per banda e quanto "
               "bisognerebbe integrare; le finestre migliori sono vicino alla congiunzione inferiore, quando Venere è "
               "più vicina ma anche vicina al Sole.")

    # ---------------------------------------------------------------- Venus now
    c = st.columns(7)
    c[0].metric("Venere adesso", f"{v.az:.0f}° / {v.el:+.0f}°", i18n.tr("AZ / EL"), delta_color="off", delta_arrow="off")
    c[1].metric("Distanza", f"{v.dist_km / 1e6:.1f} M km", f"{v.dist_au:.3f} AU", delta_color="off", delta_arrow="off")
    m, s_ = divmod(int(round(v.delay_s)), 60)
    c[2].metric("Ritardo dell'eco", f"{m}:{s_:02d}", i18n.tr("min:s andata e ritorno"), delta_color="off", delta_arrow="off")
    c[3].metric("Diametro apparente", f"{v.diam_arcsec:.1f}″", i18n.tr("la Luna: 1800″"), delta_color="off", delta_arrow="off")
    sep_ok = v.sun_sep_deg >= SUN_SEP_MIN_HPBW * sky.hpbw_deg(f, 2.4)
    c[4].metric("Distanza dal Sole", f"{v.sun_sep_deg:.1f}°", i18n.tr("ok") if sep_ok else i18n.tr("troppo vicina"),
                delta_color="normal" if sep_ok else "inverse", delta_arrow="off")
    c[5].metric("Doppler dell'eco", f"{v.doppler_hz_per_ghz * f / 1e3:+.1f} kHz", stations.band_label(key),
                delta_color="off", delta_arrow="off")
    lim = v.spread_hz_per_ghz * f
    c[6].metric("Allargamento dell'eco", f"{lim:.0f} Hz", i18n.tr("utile ≈ {x:.0f} Hz").format(x=lim * venus.SPEC_FRACTION),
                delta_color="off", delta_arrow="off")
    up = "▲ " + i18n.tr("sopra l'orizzonte") if v.el > 0 else "▼ " + i18n.tr("sotto l'orizzonte")
    side = i18n.tr("stella del mattino (a ovest del Sole)") if v.elong_side == "W" else i18n.tr("stella della sera (a est del Sole)")
    st.caption(f"{up} · {side} · " + i18n.tr("ora locale") + f" {now.astimezone(_tz()):%H:%M} · " +
               i18n.tr("allargamento utile") + " " + _o(i18n.tr("presunto")) + ": " +
               i18n.tr("Venere riflette quasi a specchio, il grosso dell'eco sta in circa un quarto della banda da bordo a bordo"),
               unsafe_allow_html=True)

    day0 = now.replace(hour=0, minute=0, second=0).isoformat()
    cal, conj = _calendar(round(lat, 2), round(lon, 2), day0)

    # ---------------------------------------------------------------- budget per band
    left, right = st.columns([1.35, 1])
    with left:
        st.markdown("#### 📡 " + i18n.tr("L'eco di Venere con la tua stazione"))
        rows = []
        for k in active.BAND_GHZ:
            s = _setup_for(D, k)
            if s:
                rows.append(_budget_row(k, s, v.dist_km, v.spread_hz_per_ghz, v.el, _best(cal, active.BAND_GHZ[k])))
        if not rows:
            st.info("Nessuna configurazione salvata: aggiungila in 🛰️ Configurazioni per vedere l'eco attesa.")
        else:
            st.markdown(_budget_table(rows, v), unsafe_allow_html=True)
    with right:
        st.markdown("#### 🔭 " + i18n.tr("Cosa servirebbe per sentirla"))
        cur = next((r for r in rows if r["key"] == key), rows[0] if rows else None)
        if cur:
            st.plotly_chart(_need_chart(cur, v), width="stretch", config={"displayModeBar": False})

    # ---------------------------------------------------------------- calendar + today
    a, b = st.columns([1.35, 1])
    with a:
        st.markdown("#### 🗓️ " + i18n.tr("Finestre migliori: vicino alla congiunzione inferiore"))
        st.plotly_chart(_cal_chart(cal, conj, f), width="stretch", config={"displayModeBar": False})
    with b:
        st.markdown("#### 🕒 " + i18n.tr("Oggi: Venere e Sole"))
        st.plotly_chart(_today_chart(_today(round(lat, 2), round(lon, 2), round(h), day0), now),
                        width="stretch", config={"displayModeBar": False})

    # ---------------------------------------------------------------- TX/RX cycle + Venus noise
    a, b = st.columns([1, 1.35])
    with a:
        st.markdown("#### 🔁 " + i18n.tr("Ciclo TX / RX"))
        st.markdown(_cycle_html(v, now), unsafe_allow_html=True)
    with b:
        st.markdown("#### 🌡️ " + i18n.tr("L'alternativa passiva: il rumore di Venere"))
        if rows:
            st.markdown(_noise_table(rows, v), unsafe_allow_html=True)

    with st.expander("📜 " + i18n.tr("Precedenti e fonti"), expanded=False):
        st.markdown(_precedents_html(), unsafe_allow_html=True)


# ---------------------------------------------------------------------------------------------------- pieces
def _budget_table(rows, v) -> str:
    th = "padding:3px 8px;text-align:right;border-bottom:1px solid #ccc"
    td = "padding:3px 8px;text-align:right"
    head = "".join(f"<th style='{th};color:{BAND_COLORS[r['key']]}'>{stations.band_label(r['key'])}</th>" for r in rows)

    def line(label, cells, note=""):
        return (f"<tr><td style='padding:3px 8px'>{html.escape(i18n.tr(label))}{note}</td>"
                + "".join(f"<td style='{td}'>{c}</td>" for c in cells) + "</tr>")
    out = [f"<table style='border-collapse:collapse;font-size:0.92em;width:100%'><tr><th style='{th};text-align:left'></th>{head}</tr>"]
    out.append(line("Parabola · potenza al feed", [f"{r['D']:.1f} m · {r['p']:.0f} W" for r in rows]))
    out.append(line("Tsys verso Venere", [f"{r['tsys']:.0f} K" for r in rows]))
    out.append(line("Attenuazione di percorso (via Venere)", [f"{r['b']['path_loss_db']:.1f} dB" for r in rows]))
    out.append(line("Assorbimento dell'atmosfera di Venere", [_o(f"{r['b']['abs_db']:.0f} dB") for r in rows], " " + _o("(" + i18n.tr("presunto") + ")")))
    out.append(line("Eco attesa", [f"{r['b']['echo_dbm']:.0f} dBm" for r in rows]))
    out.append(line("Rispetto all'eco della Luna", [f"{r['b']['vs_moon_db']:.0f} dB" for r in rows]))
    out.append(line("SNR in 1 Hz", [f"{r['b']['snr_1hz_db']:.0f} dB" for r in rows]))
    out.append(line("SNR nella banda utile", [f"{r['b']['snr_beff_db']:.0f} dB · {r['b']['b_eff_hz']:.0f} Hz" for r in rows]))
    out.append(line("Integrazione per vederla (5σ)", [_fmt_t(r["b"]["t_need_s"]) for r in rows],
                    " " + _o(f"({RX_HOURS_DAY:.0f} h " + i18n.tr("di ascolto al giorno") + ")")))

    def verdict(r):
        g = r["b"]["gap_db"]
        if r["b"]["abs_db"] > 30:
            return f"<b style='color:{BAD}'>" + i18n.tr("Venere opaca") + "</b>"
        if g <= 0:
            return f"<b style='color:{OK}'>" + i18n.tr("in un giorno") + "</b>"
        return f"<b style='color:{BAD if g > 15 else WARN}'>" + i18n.tr("mancano {g:.0f} dB").format(g=g) + "</b>"
    out.append(line("Verdetto oggi (un giorno di ascolto)", [verdict(r) for r in rows]))
    if rows[0].get("best"):
        out.append(line("Verdetto nel giorno migliore", [verdict({**r, "b": r["best"]}) for r in rows],
                        f" ({rows[0]['best_date']:%d/%m/%Y})"))
    out.append("</table>")
    out.append("<div style='font-size:0.8em;color:#666;margin-top:4px'>" + html.escape(i18n.tr(
        "Distanza di adesso; riflettività di Venere 0,12 e assorbimento della sua atmosfera (CO₂ a 90 bar, cresce col "
        "quadrato della frequenza) presunti; in arancio i valori presunti. Da 24GHz in su l'atmosfera di Venere "
        "assorbe tutto: l'eco non torna, a qualsiasi potenza.")) + "</div>")
    return "".join(out)


def _need_chart(r, v):
    """Dish diameter vs power for a 5σ echo in one day of listening, our station marked."""
    f = r["f"]
    p = np.logspace(0, 4.3, 60)
    eta = 0.6
    out = []
    for pw in p:
        lo, hi = 0.5, 400.0
        for _ in range(40):
            mid = math.sqrt(lo * hi)
            b = venus.budget(f, v.dist_km, pw, mid, eta, r["tsys"], v.spread_hz_per_ghz * f, rx_hours_per_day=RX_HOURS_DAY)
            lo, hi = (mid, hi) if b["gap_db"] > 0 else (lo, mid)
        out.append(hi)
    near = venus.budget(f, 0.29 * venus.AU_KM, 1, 1, eta, r["tsys"], 14 * f, rx_hours_per_day=RX_HOURS_DAY)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=p, y=out, mode="lines", line=dict(color=BAND_COLORS[r["key"]], width=3),
                             name=i18n.tr("adesso") + f" ({v.dist_au:.2f} AU)"))
    out2 = [d * 10 ** ((venus.path_loss_db(f, 0.29 * venus.AU_KM) - venus.path_loss_db(f, v.dist_km)) / 40) for d in out]
    fig.add_trace(go.Scatter(x=p, y=out2, mode="lines", line=dict(color=BAND_COLORS[r["key"]], width=2, dash="dash"),
                             name=i18n.tr("alla congiunzione (0,29 AU)")))
    fig.add_trace(go.Scatter(x=[max(r["p"], 1)], y=[r["D"]], mode="markers+text", marker=dict(size=13, color="#212529", symbol="star"),
                             text=[i18n.tr("tu")], textposition="top center", name=i18n.tr("la tua stazione")))
    fig.add_trace(go.Scatter(x=[5000], y=[20], mode="markers+text", marker=dict(size=11, color="#868e96", symbol="diamond"),
                             text=["DL0SHF 2009 (2.4GHz)"], textposition="bottom center", name="DL0SHF"))
    fig.update_layout(height=330, margin=dict(l=10, r=10, t=30, b=10), template="plotly_white",
                      title=dict(text=stations.band_label(r["key"]) + " · " + i18n.tr("eco a 5σ in un giorno di ascolto"),
                                 font=dict(size=13)),
                      xaxis=dict(type="log", title=i18n.tr("potenza al feed (W)"), dtick=1),
                      yaxis=dict(type="log", title=i18n.tr("diametro della parabola (m)"), range=[0, 2.5], dtick=1),
                      legend=dict(orientation="h", y=-0.28, font=dict(size=11)))
    return fig


def _cal_chart(cal, conj, f):
    t = [r[0] for r in cal]
    d = [r[1] for r in cal]
    sep = [r[2] for r in cal]
    min_sep = SUN_SEP_MIN_HPBW * sky.hpbw_deg(f, 2.4)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=t, y=d, name=i18n.tr("distanza (AU)"), line=dict(color="#e8a400", width=3)))
    fig.add_trace(go.Scatter(x=t, y=sep, name=i18n.tr("distanza dal Sole (°)"), yaxis="y2", line=dict(color="#868e96", width=2, dash="dot")))
    good = [(x, a, s) for x, a, s in zip(t, d, sep) if a < 0.45 and s >= min_sep]
    # shade the windows: close (< 0.45 AU) and far enough from the Sun
    run = []
    for i, (x, a, s) in enumerate(zip(t, d, sep)):
        ok = a < 0.45 and s >= min_sep
        if ok and not run:
            run = [x, x]
        elif ok:
            run[1] = x
        if (not ok or i == len(t) - 1) and run:
            fig.add_vrect(x0=run[0], x1=run[1], fillcolor="#40c057", opacity=0.18, line_width=0)
            run = []
    for c in conj:
        fig.add_vline(x=c, line=dict(color=BAD, dash="dash"))
        fig.add_annotation(x=c, y=1.02, yref="paper", text=i18n.tr("congiunzione") + f" {c:%d/%m/%Y}", showarrow=False,
                           font=dict(size=11, color=BAD))
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=40), template="plotly_white",
                      yaxis=dict(title="AU", range=[0, 2.0], tickmode="linear", tick0=0, dtick=0.4),
                      yaxis2=dict(title=i18n.tr("° dal Sole"), overlaying="y", side="right", range=[0, 50], showgrid=False,
                                  tickmode="linear", tick0=0, dtick=10),
                      legend=dict(orientation="h", y=-0.12, font=dict(size=11)))
    fig.add_annotation(x=0.0, y=-0.32, xref="paper", yref="paper", xanchor="left", showarrow=False, align="left",
                       text=i18n.tr("verde: sotto 0,45 AU e a più di {s:.0f}° dal Sole").format(s=min_sep) + " " +
                       f"<span style='color:{ASSUMED_COLOR}'>(" + i18n.tr("presunto") + ")</span>", font=dict(size=11))
    return fig


def _today_chart(tr, now):
    tz = _tz()
    x = [r["t"].astimezone(tz) for r in tr]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=[r["el"] for r in tr], name=i18n.tr("Venere"), line=dict(color="#e8a400", width=3)))
    fig.add_trace(go.Scatter(x=x, y=[r["sun_el"] for r in tr], name=i18n.tr("Sole"), line=dict(color="#fab005", width=2, dash="dot")))
    fig.add_hrect(y0=-90, y1=0, fillcolor="#adb5bd", opacity=0.25, line_width=0)
    fig.add_vline(x=now.astimezone(tz), line=dict(color=BAD, width=1))
    fig.update_layout(height=300, margin=dict(l=10, r=10, t=30, b=10), template="plotly_white",
                      yaxis=dict(title=i18n.tr("elevazione (°)"), range=[-60, 90]),
                      xaxis=dict(title=i18n.tr("ora locale"), tickformat="%H:%M"),
                      legend=dict(orientation="h", y=-0.25, font=dict(size=11)))
    return fig


def _cycle_html(v, now) -> str:
    """One dish: transmit for one round trip, then listen for one round trip; next cycles from the next minute."""
    rt = v.delay_s
    t0 = (now + timedelta(minutes=1)).replace(second=0)
    tz = _tz()
    rows = []
    for i in range(4):
        tx = t0 + timedelta(seconds=2 * rt * i)
        rx = tx + timedelta(seconds=rt)
        end = rx + timedelta(seconds=rt)
        rows.append(f"<tr><td style='padding:2px 8px'>{i + 1}</td><td style='padding:2px 8px;color:{BAD}'>TX {tx.astimezone(tz):%H:%M:%S}</td>"
                    f"<td style='padding:2px 8px;color:{OK}'>RX {rx.astimezone(tz):%H:%M:%S} → {end.astimezone(tz):%H:%M:%S}</td></tr>")
    m, s = divmod(int(round(rt)), 60)
    return ("<div style='font-size:0.9em'>" + html.escape(i18n.tr(
        "Con una sola parabola si trasmette per un intero ritardo e si ascolta per il successivo: l'eco del primo "
        "secondo di TX torna dopo {m}:{s:02d}. Doppler da correggere sull'intero ciclo (cambia di qualche Hz al minuto "
        "per la rotazione terrestre).").format(m=m, s=s)) + "</div>"
            "<table style='border-collapse:collapse;font-size:0.92em;margin-top:6px'>" + "".join(rows) + "</table>"
            "<div style='font-size:0.8em;color:#666'>" + html.escape(i18n.tr("ora locale; il ritardo cambia di qualche secondo al giorno")) + "</div>")


def _noise_table(rows, v) -> str:
    th = "padding:3px 8px;text-align:right;border-bottom:1px solid #ccc"
    td = "padding:3px 8px;text-align:right"
    head = "".join(f"<th style='{th};color:{BAND_COLORS[r['key']]}'>{stations.band_label(r['key'])}</th>" for r in rows)

    def line(label, cells):
        return (f"<tr><td style='padding:3px 8px'>{html.escape(i18n.tr(label))}</td>"
                + "".join(f"<td style='{td}'>{c}</td>" for c in cells) + "</tr>")
    out = ["<div style='font-size:0.9em'>" + html.escape(i18n.tr(
        "Senza trasmettere: Venere è un disco caldo (centinaia di K) e la parabola la vede come una sorgente "
        "puntiforme. Il segnale è minuscolo ma, a differenza dell'eco, arriva anche a 24 e 47GHz, dove il fascio "
        "stretto aiuta.")) + "</div>",
           f"<table style='border-collapse:collapse;font-size:0.92em;width:100%;margin-top:6px'><tr><th style='{th};text-align:left'></th>{head}</tr>"]
    out.append(line("Temperatura di brillanza di Venere", [_o(f"{r['nz']['tb']:.0f} K") for r in rows]))
    out.append(line("Fascio a −3 dB", [f"{r['hp']:.2f}°" for r in rows]))
    out.append(line("Aumento di temperatura d'antenna", [f"{r['nz']['dT_k']:.2f} K" for r in rows]))
    out.append(line("Aumento di rumore", [f"{r['nz']['y_db']:.3f} dB" for r in rows]))
    out.append(line("Integrazione on/off ideale (2 MHz, 5σ)", [_fmt_t(r["nz"]["tau_s"]) for r in rows]))
    out.append("</table><div style='font-size:0.8em;color:#666;margin-top:4px'>" + html.escape(i18n.tr(
        "Il limite vero è la stabilità del guadagno del ricevitore, non il tempo: servono molti passaggi on/off "
        "(Venere – cielo freddo accanto) o scansioni a croce, come per centrare la Luna col rumore.")) + "</div>")
    return "".join(out)


def _precedents_html() -> str:
    th = "padding:3px 8px;text-align:left;border-bottom:1px solid #ccc"
    rows = "".join(
        f"<tr><td style='padding:3px 8px'>{p['year']}</td><td style='padding:3px 8px'><a href='{p['url']}' target='_blank'>"
        f"{html.escape(p['who'])}</a></td><td style='padding:3px 8px'>{p['f']}</td><td style='padding:3px 8px'>{html.escape(p['dish'])}</td>"
        f"<td style='padding:3px 8px'>{html.escape(p['power'])}</td><td style='padding:3px 8px'>{html.escape(i18n.tr(p['result']))}</td></tr>"
        for p in venus.PRECEDENTS)
    return (f"<table style='border-collapse:collapse;font-size:0.9em'><tr><th style='{th}'>" + i18n.tr("anno") +
            f"</th><th style='{th}'>" + i18n.tr("chi") + f"</th><th style='{th}'>" + i18n.tr("banda") + f"</th><th style='{th}'>" +
            i18n.tr("parabola") + f"</th><th style='{th}'>" + i18n.tr("potenza") + f"</th><th style='{th}'>" + i18n.tr("risultato") +
            "</th></tr>" + rows + "</table>")
