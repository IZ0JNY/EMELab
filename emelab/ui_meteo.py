# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🌧️ Meteo e pioggia: the next hours of the path to the Moon at both ends of a link, hour by hour.

For your station and for the chosen DX, each with its own Moon elevation and its own Open-Meteo forecast: the
attenuation of oxygen, water vapour, clouds and rain on the slant path and the sky noise they add (see wxpath), the
total of the link, and the signal expected in reception (you hear the DX), in transmission (the DX hears you) and of
your own echo, with the same EME link budget as the Planner (dx.link_at), next to the same values with a clear sky.
The best hours of each common Moon window are highlighted."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import plotly.graph_objects as go
import streamlit as _st
from plotly.subplots import make_subplots

from emelab import active, autofill, astro, i18n, stations, wxpath

st = i18n.wrap(_st)
ASSUMED_COLOR = "#e8590c"
BEST_ROW_CSS = "background-color: rgba(46, 160, 67, 0.22)"
# causes of attenuation, always in this order and colour
CAUSES = [("a_o2_db", "Ossigeno", "#fcc419"), ("a_h2o_db", "Vapore acqueo", "#20c997"),
          ("a_cloud_db", "Nubi", "#adb5bd"), ("a_rain_db", "Pioggia", "#1c7ed6")]
RX_COLOR, TX_COLOR, ECHO_COLOR = "#2f9e44", "#e8590c", "#ae3ec9"
_NEW = "__new__"
HOURS = [24, 48, 72, 120, 168]


FORECAST_KEPT_S, FORECAST_RETRY_S = 1800, 60


def kept_forecast(key: tuple, fetch):
    """(forecast, error) kept in the session, the same rule in every tab: a good one is read again after 30 minutes, a
    failed one after a minute (not at every click: offline each try is a wait). When reading again fails the last good
    forecast stays, without an error. (None, error) when there never was one."""
    S = _st.session_state
    key = ("kept_fc", *key)
    now = datetime.now(timezone.utc).timestamp()
    rec = S.get(key)
    if rec is None or not 0 <= now - rec["at"] < (FORECAST_RETRY_S if rec["failed"] else FORECAST_KEPT_S):
        data, err = (rec["data"] if rec else None), None
        try:
            data = fetch()
        except Exception as e:
            err = e
        # counted from the end of the try: a slow one that fails must not start again at the next click
        rec = S[key] = {"data": data, "err": err if data is None else None, "failed": err is not None,
                        "at": datetime.now(timezone.utc).timestamp()}
    return rec["data"], rec["err"]


def _forecast(lat, lon, days):
    """Hourly path forecast at a place."""
    from emelab import weather
    data, err = kept_forecast(("path", round(lat, 2), round(lon, 2), int(days)),
                              lambda: weather.open_meteo_path(lat, lon, datetime.now(timezone.utc), days))
    if err:
        raise err
    return data


def _pick_dx(D, band, models):
    """The DX: a station with data on this band (EME Directory, corrections by hand) or another callsign/locator.
    Starts from the station chosen in the Planner."""
    loc_of = {m["call"]: m["locator"].upper() for m in sorted(models, key=lambda m: m["call"])}
    pcall = _st.session_state.get("em_p_pcall")
    if "mp_call" not in _st.session_state and pcall in loc_of:
        _st.session_state["mp_call"] = pcall
    opts = list(loc_of) + [_NEW]
    call = st.selectbox("Stazione DX", opts, key="mp_call",
                        format_func=lambda c: "➕ Altro nominativo o solo locator" if c == _NEW else f"{c} · {loc_of[c]}",
                        help="stazioni con antenna e potenza su questa banda (Stazioni EME); la stessa del Pianificatore "
                             "quando l'hai scelta lì")
    if call is None:
        return None
    if call != _NEW:
        return {"call": call, "locator": loc_of[call]}
    c = st.columns(2)
    call = c[0].text_input("Nominativo", "", key="mp_newcall", placeholder="es. OK1KIR").strip().upper()
    loc = c[1].text_input("Locator", "", key="mp_newloc", placeholder="es. JO70EB").strip().upper()
    if not stations.LOC_RX.match(loc or ""):
        return None
    return {"call": call, "locator": loc}


def _hm(t, lat, lon):
    from emelab import tz
    lt = tz.local_time(lat, lon, t)
    return lt[0].strftime("%H:%M") + ("*" if lt[2] else "")


def _wx_txt(w) -> str:
    if not w:
        return "—"
    p = [f"{w['t_c']:.0f}°C" if w.get("t_c") is not None else "", f"{w['rh']:.0f}%" if w.get("rh") is not None else ""]
    if w.get("cloud_pct") is not None:
        p.append(f"☁{w['cloud_pct']:.0f}%")
    if w.get("rain_prob") is not None:
        p.append(f"☔{w['rain_prob']:.0f}%")
    if w.get("rain_mmh"):
        p.append(f"{w['rain_mmh']:.1f} mm/h")
    return " ".join(x for x in p if x)


def _verdict(r) -> str:
    """✅ / ⚠️ / ❌ from the weather loss (dB lost on the weaker direction against a clear sky) and the rain."""
    loss = max(r["wx_loss_rx_db"], r["wx_loss_tx_db"])
    rain = max(r["me"]["rain_mmh"], r["dx"]["rain_mmh"])
    if loss >= 3 or rain >= 2:
        return "❌"
    if loss >= 1 or rain > 0:
        return "⚠️"
    return "✅"


def tab(D):
    from emelab import dx, ui
    st.subheader("🌧️ Meteo e pioggia")
    st.caption("Le prossime ore lungo il percorso verso la Luna, da te e dal DX, ognuno con la sua elevazione della Luna e "
               "le sue previsioni (Open-Meteo): attenuazione di ossigeno e vapore acqueo (ITU-R P.676), nubi (P.840), "
               "pioggia (P.838 con l'altezza della pioggia di P.839 e i fattori di percorso di P.618) e il rumore di cielo "
               "che aggiungono. Con il budget EME del Pianificatore: segnale atteso in ricezione (lo ricevi), in "
               "trasmissione (ti riceve) e della tua eco, accanto al cielo sereno.")
    stn = D.station()
    sets = D.setups()
    if not sets or not stn.get("lat"):
        st.info("Servono stazione e configurazione.")
        return
    c = st.columns([3, 3, 2, 2])
    active.follow("mp_setup", active.setup(D)["id"] if active.setup(D) else None, D)
    sid = c[0].selectbox("Configurazione", [s["id"] for s in sets], key="mp_setup",
                         format_func=lambda i: next(f"{s['name']} ({stations.band_label(s['band_ghz'])})"
                                                    for s in sets if s["id"] == i),
                         help="parte dalla «Configurazione in uso»")
    setup = next(s for s in sets if s["id"] == sid)
    band = ui._band_of_setup(setup)
    me, my_loc, models, off = ui._model_header(D, stn, setup, band)
    offset = off["offset_db"] if off["n"] >= 5 else 0.0
    with c[1]:
        pick = _pick_dx(D, band, models)
    hours = c[2].selectbox("Prossime ore", HOURS, index=1, key="mp_hours")
    min_el = c[3].number_input("Elevazione minima (°)", 0.0, 60.0, 5.0, 1.0, key="mp_minel",
                               help="sotto questa elevazione, da te o dal DX, l'ora non viene considerata")
    if not pick:
        st.info("Scegli la stazione DX (o scrivi il suo locator).")
        return
    dx_loc = astro.locator_to_latlon(pick["locator"])
    other, assumed = ui._planner_dx_model(D, band, pick["call"], pick["locator"])
    mode = dx.band_mode(band)
    days = math.ceil(hours / 24) + 1
    try:
        s_me = _forecast(my_loc[0], my_loc[1], days)
        s_dx = _forecast(dx_loc[0], dx_loc[1], days)
    except Exception as e:
        st.warning(i18n.tr("Previsioni non disponibili") + ": " + i18n.tr(autofill._why(e)))
        return
    hz = ui._my_horizon()
    from emelab import wizard
    vis = (lambda az, el: wizard.visible(hz, az, el)) if hz else None
    t0 = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    t0 = t0.replace(minute=0 if t0.minute < 30 else 30)
    h_me = stn.get("height_m") or 0.0
    key = ("mp_rows", band, sid, pick["locator"], hours, min_el, t0, mode, me.get("pol"), off["offset_db"])
    S = _st.session_state
    if S.get("mp_rows_key") != key:
        with st.spinner("Calcolo ora per ora…"):
            S["mp_rows"] = wxpath.timeline(t0, hours, 30, me, my_loc, other, dx_loc, band, s_me, s_dx, h_me, mode,
                                           min_el, vis, offset)
        S["mp_rows_key"] = key
    rows = S["mp_rows"]
    who = pick["call"] or pick["locator"]
    if not rows:
        st.info(i18n.tr("Nelle prossime ore la Luna non è visibile insieme da te e dal DX") + f" ({hours} h, {who}).")
        return
    best = wxpath.best_hours(rows)
    wins = wxpath.windows(rows)
    _summary(rows, wins, who, band, mode, my_loc, dx_loc)
    _charts(rows, best, who, mode, stn.get("locator") or "", pick["locator"])
    _table(rows, best, who, my_loc, dx_loc)
    amb = sorted({a for r in rows for a in r["me"]["assumed"] + r["dx"]["assumed"]} | set(assumed))
    if amb:
        st.markdown(f"<span style='color:{ASSUMED_COLOR}'>■ " + i18n.tr("presunto") + "</span>: "
                    + ", ".join(i18n.tr(a) for a in amb), unsafe_allow_html=True)
    st.caption("Righe verdi: entro 1 dB dal margine migliore della loro finestra comune. Δ meteo = dB persi rispetto al "
               "cielo sereno (stessi gas, senza nubi né pioggia) nella direzione più debole. ✅ fino a 1 dB e niente "
               "pioggia, ⚠️ fino a 3 dB o pioggia debole, ❌ oltre. La pioggia di Open-Meteo è la media oraria sulla "
               "cella del modello: un temporale locale può dare molto di più. Riferimento per le tabelle di pioggia e "
               "nubi: EME Link Budget & Analysis Tool di OE2IGL/DF3GJ.")
    if offset:
        st.caption(i18n.tr("«Lo ricevi» include la correzione appresa dai tuoi QSO") + f" ({offset:+z.1f} dB, n={off['n']}).")


def _metric(col, label, value, note):
    """A metric with a grey note under it (no arrow where Streamlit allows it)."""
    try:
        col.metric(label, value, note, delta_color="off", delta_arrow="off")
    except TypeError:
        col.metric(label, value, note, delta_color="off")


def _span(a, b) -> str:
    return f"{a:%d/%m %H:%M}–{b:%H:%M}" if a.date() == b.date() else f"{a:%d/%m %H:%M}–{b:%d/%m %H:%M}"


def _summary(rows, wins, who, band, mode, my_loc, dx_loc):
    from emelab import dx
    b = max(rows, key=lambda r: r["margin_db"])
    worst = max(rows, key=lambda r: max(r["wx_loss_rx_db"], r["wx_loss_tx_db"]))
    m = st.columns(6)
    _metric(m[0], "Ora migliore (UTC)", b["utc"].strftime("%d/%m %H:%M"),
                i18n.tr("da te") + f" {_hm(b['utc'], *my_loc)} · {who} {_hm(b['utc'], *dx_loc)}")
    _metric(m[1], i18n.tr("Margine") + f" Q65-{mode}", f"{b['margin_db']:+z.1f} dB",
                dx.percent(dx.probability(b['margin_db'])) + " " + i18n.tr("probabilità"))
    _metric(m[2], "Lo ricevi (RX)", f"{b['rx_db']:+z.1f} dB", i18n.tr("sereno") + f" {b['rx_clear_db']:+z.1f} dB")
    _metric(m[3], "Ti riceve (TX)", f"{b['tx_db']:+z.1f} dB", i18n.tr("sereno") + f" {b['tx_clear_db']:+z.1f} dB")
    _metric(m[4], "Tua eco", f"{b['echo_db']:+z.1f} dB", i18n.tr("sereno") + f" {b['echo_clear_db']:+z.1f} dB")
    _metric(m[5], "Atmosfera del collegamento", f"{b['a_link_db']:.2f} dB",
                i18n.tr("da te") + f" {b['me']['a_db']:.2f} · {who} {b['dx']['a_db']:.2f}")
    lines = []
    for w in wins:
        bb = w["best"]
        lines.append(f"- {_verdict(bb)} **{_span(w['start'], w['end'])} UTC** · " + i18n.tr("migliore") +
                     f" **{bb['utc']:%H:%M}** ({bb['margin_db']:+z.1f} dB, EL {bb['me']['el']:z.0f}° / {bb['dx']['el']:z.0f}°) · "
                     + i18n.tr("Δ meteo fino a") + f" {w['wx_loss_max_db']:.1f} dB")
    st.markdown("**" + i18n.tr("Finestre comuni con") + f" {who}** ({stations.band_label(band)})\n" + "\n".join(lines))
    wl = max(worst["wx_loss_rx_db"], worst["wx_loss_tx_db"])
    if wl >= 1.0:
        side = "da te" if worst["me"]["a_db"] - worst["me"]["a_clear_db"] >= worst["dx"]["a_db"] - worst["dx"]["a_clear_db"] else who
        st.warning(i18n.tr("Il meteo toglie fino a") + f" {wl:.1f} dB ({worst['utc']:%d/%m %H:%M} UTC, " + i18n.tr(side) + ").")


def _charts(rows, best, who, mode, my_loc_txt="", dx_loc_txt=""):
    """Signal on top; below, one panel per end with the attenuation stacked by cause (same dB scale on both, so the
    two ends compare at a glance)."""
    xs, gap = [], []
    for i, r in enumerate(rows):                       # a break in the lines between the windows
        if i and (r["utc"] - rows[i - 1]["utc"]).total_seconds() > 45 * 60:
            xs.append(r["utc"] - timedelta(minutes=1))
            gap.append(True)
        xs.append(r["utc"])
        gap.append(False)
    it = iter(rows)
    pts = [None if g else next(it) for g in gap]
    yv = lambda fn: [None if p is None else fn(p) for p in pts]
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07, row_heights=[0.44, 0.28, 0.28],
                        subplot_titles=(i18n.tr("Segnale atteso (SNR in 2500 Hz)"),
                                        i18n.tr("Attenuazione verso la Luna da te") + (f" ({my_loc_txt})" if my_loc_txt else ""),
                                        i18n.tr("Attenuazione verso la Luna da") + f" {who}" + (f" ({dx_loc_txt})" if dx_loc_txt else "")))
    for r, ok in zip(rows, best):                      # best hours shaded
        if ok:
            fig.add_vrect(x0=r["utc"] - timedelta(minutes=15), x1=r["utc"] + timedelta(minutes=15),
                          fillcolor="rgba(46,160,67,0.15)", line_width=0, row=1, col=1)
    for key, name, col in (("rx_db", "lo ricevi (RX)", RX_COLOR), ("tx_db", "ti riceve (TX)", TX_COLOR),
                           ("echo_db", "tua eco", ECHO_COLOR)):
        fig.add_trace(go.Scatter(x=xs, y=yv(lambda p: p[key]), name=i18n.tr(name), line=dict(color=col, width=2),
                                 legendgroup=key, legend="legend"), row=1, col=1)
    for key, name, col in (("rx_clear_db", "RX sereno", RX_COLOR), ("tx_clear_db", "TX sereno", TX_COLOR)):
        fig.add_trace(go.Scatter(x=xs, y=yv(lambda p: p[key]), name=i18n.tr(name), legend="legend",
                                 line=dict(color=col, width=1, dash="dot")), row=1, col=1)
    fig.add_trace(go.Scatter(x=xs, y=yv(lambda p: p["threshold_db"]), name=i18n.tr("soglia") + f" Q65-{mode}",
                             legend="legend", line=dict(color="#868e96", dash="dash")), row=1, col=1)
    w = 25 * 60 * 1000                                 # one bar per half hour
    top = max(max(r["me"]["a_db"], r["dx"]["a_db"]) for r in rows)
    for row, s, where in ((2, "me", i18n.tr("da te")), (3, "dx", who)):
        for key, name, col in CAUSES:
            fig.add_trace(go.Bar(x=[r["utc"] for r in rows], y=[r[s][key] for r in rows], width=w, name=i18n.tr(name),
                                 marker_color=col, marker_line_width=0, legendgroup=name, showlegend=row == 2,
                                 legend="legend2",
                                 customdata=[[r[s]["a_db"], r[s]["t_sky"]] for r in rows],
                                 hovertemplate=where + " · " + i18n.tr(name) + ": %{y:.2f} dB · "
                                 + i18n.tr("totale") + " %{customdata[0]:.2f} dB · " + i18n.tr("cielo") + " %{customdata[1]:.0f} K"
                                 + "<extra></extra>"), row=row, col=1)
        fig.update_yaxes(range=[0, max(1.0, top * 1.08)], ticksuffix=" dB", row=row, col=1)
    fig.update_layout(barmode="stack", bargap=0, height=720, margin=dict(l=10, r=10, t=40, b=10), hovermode="x unified",
                      legend=dict(orientation="h", x=0, y=1.07, yanchor="bottom"),
                      legend2=dict(orientation="h", x=0, y=0.53, yanchor="bottom", bgcolor="rgba(0,0,0,0)",
                                   title=dict(text=i18n.tr("Causa") + ": ")))
    fig.update_yaxes(title_text="dB", row=1, col=1)
    st.plotly_chart(fig, width="stretch")


def _table(rows, best, who, my_loc, dx_loc):
    import pandas as pd
    out = []
    for r in rows:
        a, b = r["me"], r["dx"]
        out.append({"UTC": r["utc"].strftime("%d/%m %H:%M"),
                    "Ora locale te/DX": _hm(r["utc"], *my_loc) + " / " + _hm(r["utc"], *dx_loc),
                    "EL te/DX (°)": f"{a['el']:z.0f} / {b['el']:z.0f}", "Meteo": _verdict(r),
                    "Margine (dB)": round(r["margin_db"], 1), "Lo ricevi (dB)": round(r["rx_db"], 1),
                    "Ti riceve (dB)": round(r["tx_db"], 1), "Tua eco (dB)": round(r["echo_db"], 1),
                    "Δ meteo (dB)": round(max(r["wx_loss_rx_db"], r["wx_loss_tx_db"]), 1),
                    "Totale (dB)": round(r["a_link_db"], 2),
                    "Gas da te (dB)": round(a["a_gas_db"], 2), "Nubi da te (dB)": round(a["a_cloud_db"], 2),
                    "Pioggia da te (dB)": round(a["a_rain_db"], 2), "Cielo da te (K)": round(a["t_sky"]),
                    "Gas DX (dB)": round(b["a_gas_db"], 2), "Nubi DX (dB)": round(b["a_cloud_db"], 2),
                    "Pioggia DX (dB)": round(b["a_rain_db"], 2), "Cielo DX (K)": round(b["t_sky"]),
                    "Meteo da te": _wx_txt(r["wx_me"]), "Meteo DX": _wx_txt(r["wx_dx"])})
    st.markdown("#### 🕐 " + i18n.tr("Ora per ora") + f" · {who}")
    df = pd.DataFrame(out)
    df.columns = [i18n.tr(c) for c in df.columns]
    bg = pd.DataFrame("", index=df.index, columns=df.columns)
    for i, ok in enumerate(best):
        if ok:
            bg.iloc[i, :] = BEST_ROW_CSS
    for c in ("Nubi da te (dB)", "Nubi DX (dB)"):     # estimated liquid water: assumed
        j = list(df.columns).index(i18n.tr(c))
        for i, r in enumerate(rows):
            if r["me" if " te " in c else "dx"]["lwc_kg_m2"] > 0:
                bg.iloc[i, j] = (bg.iloc[i, j] + "; " if bg.iloc[i, j] else "") + f"color: {ASSUMED_COLOR}"
    _st.dataframe(df.style.apply(lambda _: bg, axis=None).format(lambda v: f"{v:g}" if isinstance(v, float) else v),
                  hide_index=True, width="stretch", height=min(38 + 35 * len(out), 520))
