# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📝 Rapporti delle sessioni EME (0.1.30): the reports saved at «■ Termina sessione», each compared with the session
before on the same band. Shown in 📡 Log QSO. The work is done by emelab.session_report."""
from __future__ import annotations

from datetime import datetime

import plotly.graph_objects as go
import streamlit as _st

from emelab import i18n, session_report as sr, stations
from emelab.logbook import BAND_COLORS

st = i18n.wrap(_st)


def _when(iso: str) -> str:
    try:
        return f"{datetime.fromisoformat(iso.replace('Z', '+00:00')):%d/%m/%Y %H:%M} UTC"
    except (TypeError, ValueError, AttributeError):
        return iso or "?"


def _bands(r: dict) -> str:
    return ", ".join(stations.band_label(b) for b in r.get("bands") or []) or "—"


def _num(v, unit=" dB", sign=False) -> str:
    if v is None:
        return "—"
    return (f"{v:+z.1f}" if sign else f"{v:g}") + unit


def _trend(reps: list[dict]):
    """Mean SNR of the decodes and mean own-echo SNR, session after session, one colour per band."""
    fig = go.Figure()
    for b in sorted({b for r in reps for b in r.get("bands") or []}):
        rs = sorted((r for r in reps if b in (r.get("bands") or [])), key=lambda r: r["start"])
        col = BAND_COLORS.get(b, "#888")
        x = [r["start"][:16].replace("T", " ") for r in rs]
        if any(r.get("snr_mean") is not None for r in rs):
            fig.add_trace(go.Scatter(x=x, y=[r.get("snr_mean") for r in rs], mode="lines+markers",
                                     name=f"{stations.band_label(b)} · " + i18n.tr("SNR medio delle decodifiche"),
                                     line=dict(color=col)))
        if any(r.get("echo_mean") is not None for r in rs):
            fig.add_trace(go.Scatter(x=x, y=[r.get("echo_mean") for r in rs], mode="lines+markers",
                                     name=f"{stations.band_label(b)} · " + i18n.tr("eco proprie"),
                                     line=dict(color=col, dash="dot")))
    fig.update_layout(height=260, margin=dict(l=40, r=10, t=30, b=30), title=i18n.tr("Andamento sessione dopo sessione"),
                      yaxis_title="SNR (dB)", legend=dict(orientation="h", y=-0.25))
    return fig


def panel(D):
    reps = sr.reports(D)
    new = _st.session_state.pop("_session_report_new", None)
    if not reps:
        st.info("Nessun rapporto ancora: il primo viene salvato quando premi «■ Termina sessione» alla fine della "
                "prossima sessione EME.")
        return
    ids = [r["id"] for r in reps]
    by = {r["id"]: r for r in reps}
    if new in ids:
        _st.session_state["sr_pick"] = new
        st.success("📝 " + i18n.tr("Rapporto della sessione appena finita salvato."))
    if _st.session_state.get("sr_pick") not in ids:
        _st.session_state.pop("sr_pick", None)
    rid = st.selectbox("Sessione", ids, key="sr_pick",
                       format_func=lambda i: f"{_when(by[i]['start'])} · {by[i].get('minutes', 0)} min · {_bands(by[i])}"
                       + f" · {by[i].get('decodes', 0)} " + i18n.tr("decodifiche"))
    r = by[rid]
    cmp_ = sr.compare(r, sr.previous(reps, r))
    c = st.columns(6)
    c[0].metric("Decodifiche", r.get("decodes", 0), delta=cmp_["d_decodes"] if cmp_["prev"] else None)
    c[1].metric("Nominativi", r.get("calls", 0))
    c[2].metric("SNR medio", _num(r.get("snr_mean")))
    c[3].metric("SNR migliore", _num(r.get("snr_best")))
    c[4].metric("QSO", len(r.get("qsos") or []))
    c[5].metric("Eco proprie", _num(r.get("echo_mean")), delta=_num(cmp_["d_echo"], sign=True) if cmp_["d_echo"] is not None else None)
    setup = (r.get("setup") or {}).get("name")
    st.caption(i18n.tr("Dalle") + f" {_when(r['start'])} " + i18n.tr("alle") + f" {_when(r['end'])[-9:]}"
               + (f" · {i18n.tr('configurazione')}: {setup}" if setup else "")
               + (" · QSO: " + ", ".join(q["call"] for q in r.get("qsos") or []) if r.get("qsos") else ""))
    p = cmp_["prev"]
    if p:
        msg = i18n.tr("Rispetto alla sessione del") + f" {_when(p['start'])}: "
        if cmp_["common"]:
            msg += (f"{len(cmp_['common'])} " + i18n.tr("stazioni sentite in tutte e due, SNR medio")
                    + f" **{_num(cmp_['d_snr_common'], sign=True)}**")
        else:
            msg += i18n.tr("nessuna stazione sentita in tutte e due")
        if cmp_["d_echo"] is not None:
            msg += " · " + i18n.tr("eco proprie") + f" **{_num(cmp_['d_echo'], sign=True)}**"
        st.info(msg)
        st.caption("Le stazioni sentite in tutte e due le sessioni rendono il confronto giusto: la differenza viene "
                   "soprattutto da te (catena, puntamento, meteo), non da chi era in aria.")
    else:
        st.caption("Nessuna sessione precedente sulla stessa banda da confrontare.")
    if r.get("stations"):
        import pandas as pd
        before = {x["call"]: x for x in cmp_["common"]}
        df = pd.DataFrame([{"Nominativo": s["call"], "Decodifiche": s["n"], "SNR migliore": s["best"],
                            "SNR medio": s["mean"],
                            "Sessione prima": before[s["call"]]["before"] if s["call"] in before else None,
                            "Differenza (dB)": before[s["call"]]["delta"] if s["call"] in before else None,
                            "Banda": ", ".join(stations.band_label(b) for b in s["bands"])} for s in r["stations"]])
        df.columns = [i18n.tr(x) for x in df.columns]
        st.dataframe(df, hide_index=True, width="stretch", height=min(400, 38 + 35 * len(df)))
    if len(reps) > 1:
        st.plotly_chart(_trend(reps), width="stretch", key="sr_trend")
    if st.button("🗑️ Cancella questo rapporto", key=f"sr_del_{rid}"):
        sr.delete(D, rid)
        _st.session_state.pop("sr_pick", None)
        st.rerun()
