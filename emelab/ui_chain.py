# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🔧 Progetto catena tab: RX and TX chains of a band built from the device catalogue, an alternative B for every stage,
A vs B side by side (ΔNF, ΔTsys, ΔG/T, Δpower at the feed, Δheat, own echo) and the ranked suggestions of
chain_design.suggest() from the chain, the measurements and the QSO reports."""
from __future__ import annotations

import copy
import html
import json

import plotly.graph_objects as go
import streamlit as _st

from emelab import chain_design as cd, i18n
from emelab import settings as _settings

st = i18n.wrap(_st)
BANDS = {10: 10.368, 24: 24.048, 47: 47.088, 76: 76.032, 134: 134.928}
COLOR_A, COLOR_B = "#1c7ed6", "#2f9e44"


def _orange() -> str:
    from emelab import ui
    return ui.ASSUMED_COLOR


def _fmt(v, f) -> str:
    if v is None:
        return "—"
    return f"{v:.2f}" if f in ("nf_db", "loss_db", "loss_db_m") else f"{v:g}"


def _summary(vals: dict, assumed: set, kind: str, role: str) -> str:
    parts = []
    for f in cd.FIELDS[kind][role]:
        t = f"{i18n.tr(cd.LABELS[f])} {_fmt(vals.get(f), f)}"
        parts.append(f'<span style="color:{_orange()}">{html.escape(t)}</span>' if f in assumed else html.escape(t))
    return '<div style="font-size:0.82rem;line-height:1.25;position:relative;top:-8px">' + " · ".join(parts) + "</div>"


def _targets(D) -> list[dict]:
    """configurations first (with their band), then the bands without a configuration"""
    from emelab.stations import band_label
    out = []
    try:
        for s in D.setups():
            out.append({"id": s["id"], "label": f"🛰️ {s['name']} ({band_label(s['band_ghz'])})", "band": float(s["band_ghz"]),
                        "setup": s})
    except Exception:
        pass
    have = {int(t["band"]) for t in out}
    for b, f in BANDS.items():
        if b not in have:
            out.append({"id": f"band{b}", "label": f"{band_label(b)} ({i18n.tr('senza configurazione')})", "band": f, "setup": None})
    return out


def _load_cfg(key: str, setup) -> dict:
    ss = _st.session_state
    all_cfg = ss.setdefault("cd_cfg", _settings.load_settings().get("chain_design") or {})
    if key not in all_cfg:
        all_cfg[key] = cd.default_chain(setup)
    return all_cfg[key]


def _save():
    ss = _st.session_state
    js = json.dumps(ss.get("cd_cfg") or {}, sort_keys=True)
    if ss.get("cd_saved") != js:
        try:
            _settings.save_settings(chain_design=json.loads(js))
            ss["cd_saved"] = js
        except Exception:
            pass


def _stage_rows(kind: str, stages: list[dict], band: float, survey: dict):
    """Draw the stages of one chain; returns, per stage, (options, values A, assumed A, values B, assumed B)."""
    roles = cd.RX_ROLES if kind == "rx" else cd.TX_ROLES
    W = [1.75, 2.15, 2.25, 1.75, 0.75, 2.25, 1.75, 0.75, 0.6, 0.6]
    h = st.columns(W, gap="small")
    for c, t in zip(h, ["Stadio", "Tipo", "🅰️ Dispositivo A (in uso)", "Valori A", "", "🅱️ Alternativa B", "Valori B"]):
        if t:
            c.markdown(f"**{i18n.tr(t)}**")
    out, action = [], None
    for i, s in enumerate(stages):
        sid = s["id"]
        c = st.columns(W, vertical_alignment="center", gap="small")
        s["name"] = c[0].text_input("Stadio", s["name"], key=f"cd_{sid}_name", label_visibility="collapsed")
        rk = list(roles)
        s["role"] = c[1].selectbox("Tipo", rk, rk.index(s["role"]) if s["role"] in rk else 0, key=f"cd_{sid}_role",
                                   format_func=lambda r: roles[r], label_visibility="collapsed")
        opts = cd.options(_st.session_state["cd_D"], band, s["role"], survey) if s["role"] != "passive" else []
        by = {o["key"]: o for o in opts}
        lab = {cd.MANUAL: "✍️ " + i18n.tr("valori a mano"), cd.SAME: "— " + i18n.tr("nessuna alternativa") + " —"}
        lab.update({o["key"]: o["label"] for o in opts})
        res = []
        for side, col, vcol, pcol in (("a", 2, 3, 4), ("b", 5, 6, 7)):
            keys = ([cd.SAME] if side == "b" else []) + [cd.MANUAL] + list(by)
            cur = s.get(side) if s.get(side) in keys else keys[0]
            s[side] = c[col].selectbox("Dispositivo", keys, keys.index(cur), key=f"cd_{sid}_{side}_{s['role']}",
                                       format_func=lambda k: lab.get(k, k), label_visibility="collapsed")
            if side == "b" and s["b"] == cd.SAME:
                vals, ass = res[0], res[1]
                c[vcol].markdown('<div style="font-size:0.82rem;opacity:0.6;position:relative;top:-8px">= A</div>',
                                 unsafe_allow_html=True)
                res += [vals, ass]
                continue
            base, _ = cd.values(dict(s, **{"v" + side: {}}), side, by, kind)
            over = s.get("v" + side) or {}
            if over.get("_dev", s[side]) != s[side]:
                over = {}
            with c[pcol].popover(":material/edit:", help=i18n.tr("correggi o completa i valori di questo stadio")):
                new = {"_dev": s[side]}
                for f in cd.FIELDS[kind][s["role"]]:
                    v0 = over.get(f, base.get(f))
                    v = st.number_input(cd.LABELS[f], value=None if v0 is None else float(v0), step=0.1, format="%.2f",
                                        key=f"cd_{sid}_{side}_{f}_{s[side]}")
                    if v is not None and (base.get(f) is None or abs(v - float(base[f])) > 1e-9):
                        new[f] = v
                s["v" + side] = new if len(new) > 1 else {}
            vals, ass = cd.values(s, side, by, kind)
            c[vcol].markdown(_summary(vals, ass, kind, s["role"]), unsafe_allow_html=True)
            res += [vals, ass]
        if i and c[8].button(":material/arrow_upward:", key=f"cd_{sid}_up", help=i18n.tr("sposta in su")):
            action = ("up", i)
        if c[9].button(":material/close:", key=f"cd_{sid}_del", help=i18n.tr("togli lo stadio")):
            action = ("del", i)
        out.append((opts, *res))
    b = st.columns([2, 2, 6])
    if b[0].button("➕ Aggiungi stadio", key=f"cd_add_{kind}"):
        action = ("add", None)
    if action:
        if action[0] == "add":
            stages.append(cd.new_stage("LNA 2" if kind == "rx" else "Stadio", "lna" if kind == "rx" else "pa"))
        elif action[0] == "del":
            stages.pop(action[1])
        else:
            j = action[1]
            stages[j - 1], stages[j] = stages[j], stages[j - 1]
        _save()
        _st.rerun()
    return out


def _cell(label, a, b, fmt, unit, has_b, better_low, only_delta=False) -> str:
    """one box of the A → B summary: value A (→ B) and the difference, green when B is better"""
    lab = html.escape(i18n.tr(label))
    if only_delta:
        main = f"{fmt.format(b)} {unit}" if has_b else "—"
        dd = b
    else:
        main = f"{fmt.format(a)} {unit}" + (f" → {fmt.format(b)} {unit}" if has_b and abs(b - a) > 1e-9 else "")
        dd = b - a
    good = (dd < 0) if better_low else (dd > 0)
    col = "#2f9e44" if good else "#e03131"
    sub = ""
    if has_b and abs(dd) > 1e-9 and not only_delta:
        sub = f'<div style="color:{col};font-size:0.85rem">{dd:+z.2f} {unit}</div>'
    style = f"color:{col}" if only_delta and has_b and abs(dd) > 1e-9 else ""
    return (f'<div><div style="font-size:0.8rem;opacity:0.75">{lab}</div>'
            f'<div style="font-size:1.35rem;font-weight:600;{style}">{html.escape(main)}</div>{sub}</div>')


def tab(D):
    import pandas as pd
    from emelab import lna_market
    ss = _st.session_state
    ss["cd_D"] = D
    st.subheader("🔧 Progetto catena")
    st.caption("Catena di ricezione (Friis: NF, Tsys e kelvin di ogni stadio) e di trasmissione (potenza al feed con la "
               "compressione di Rapp, consumo e calore) con i dispositivi del tuo catalogo. Per ogni stadio scegli "
               "un'alternativa 🅱️ e vedi quanto migliori: ΔNF, ΔTsys, ΔG/T, potenza al feed, calore e il totale sulla "
               "tua eco. I 💡 suggerimenti uniscono la catena con le tue misure e i QSO.")
    tg = _targets(D)
    from emelab import active                       # starts from the «Configurazione in uso», follows it when it changes
    act = (active.setup(D) or {}).get("id")
    ids = [t["id"] for t in tg]
    c = st.columns([3, 1.4, 1.4, 1.9], vertical_alignment="bottom")
    active.follow("cd_target", act if act in ids else ids[0], D)
    if ss.get("cd_target") not in ids:
        ss["cd_target"] = ids[0]
    tid = c[0].selectbox("Configurazione / banda", ids, key="cd_target", format_func=lambda k: tg[ids.index(k)]["label"])
    t = tg[ids.index(tid)]
    band, setup = t["band"], t["setup"]
    cfg = _load_cfg(str(tid), setup)
    if cfg.get("t_ant") is None:
        from emelab import analysis
        cfg["t_ant"] = round(analysis.tsys_cold(setup, 15.0)["t_ant"], 1) if setup else 40.0
    cfg["t_ant"] = c[1].number_input("Temperatura d'antenna (K)", 3.0, 500.0, float(cfg["t_ant"]), 1.0, key=f"cd_tant_{tid}",
                                     help="cielo freddo + spillover al feed; dalla configurazione o da FeedLab")
    cfg["p_in"] = c[2].number_input("Potenza in ingresso TX (dBm)", -30.0, 40.0, float(cfg.get("p_in") or 10.0), 0.5,
                                    key=f"cd_pin_{tid}")
    st.markdown(
        f'<div style="font-size:0.8rem">📚 {i18n.tr("tuoi componenti")} · ✅ {i18n.tr("corretti da te")} · '
        f'⚠️ {i18n.tr("catalogo EMELab da confermare")} · 🛒 {i18n.tr("rassegna di mercato")} · '
        f'<span style="color:{_orange()}">{i18n.tr("presunto")}</span></div>', unsafe_allow_html=True)
    if c[3].button("↺ Ricomincia dalla configurazione", key=f"cd_reset_{tid}"):
        ss["cd_cfg"][str(tid)] = cd.default_chain(setup)
        _save()
        _st.rerun()
    survey = lna_market.load()
    summary = st.container(border=True)
    tabs = st.tabs(["📥 Ricezione", "📤 Trasmissione", "⚖️ A contro B, stadio per stadio", "💡 Suggerimenti"])
    with tabs[0]:
        rx_rows = _stage_rows("rx", cfg["rx"], band, survey)
    with tabs[1]:
        tx_rows = _stage_rows("tx", cfg["tx"], band, survey)
    rx_a = [cd.to_chain(s, r[1], band, "rx") for s, r in zip(cfg["rx"], rx_rows)]
    rx_b = [cd.to_chain(s, r[3], band, "rx") for s, r in zip(cfg["rx"], rx_rows)]
    tx_a = [cd.to_chain(s, r[1], band, "tx") for s, r in zip(cfg["tx"], tx_rows)]
    tx_b = [cd.to_chain(s, r[3], band, "tx") for s, r in zip(cfg["tx"], tx_rows)]
    A = cd.evaluate(rx_a, tx_a, cfg["t_ant"], cfg["p_in"])
    B = cd.evaluate(rx_b, tx_b, cfg["t_ant"], cfg["p_in"])
    has_b = any(s.get("b") != cd.SAME for s in cfg["rx"] + cfg["tx"])
    d = cd.delta(A, B)
    with summary:
        cells = []
        if A["rx"]:
            cells += [_cell("NF del sistema", A["rx"]["nf_db"], B["rx"]["nf_db"], "{:.2f}", "dB", has_b, True),
                      _cell("Tsys", A["rx"]["tsys_K"], B["rx"]["tsys_K"], "{:.0f}", "K", has_b, True),
                      _cell("G/T", 0.0, d.get("d_gt_db", 0.0), "{:+z.2f}", "dB", has_b, False, only_delta=True)]
        if A["tx"]:
            cells += [_cell("Potenza al feed", A["tx"]["p_out_w"], B["tx"]["p_out_w"], "{:.1f}", "W", has_b, False),
                      _cell("Consumo DC", A["tx"]["dc_w"], B["tx"]["dc_w"], "{:.0f}", "W", has_b, True),
                      _cell("Calore da dissipare", A["tx"]["heat_w"], B["tx"]["heat_w"], "{:.0f}", "W", has_b, True)]
        cells.append(_cell("Sulla tua eco", 0.0, d["d_echo_db"], "{:+z.2f}", "dB", has_b, False, only_delta=True))
        head = "🅰️ " + i18n.tr("in uso") + ("  →  🅱️ " + i18n.tr("con le alternative scelte") if has_b else "")
        st.markdown(f'<div style="font-weight:600;margin-bottom:0.3rem">{html.escape(head)}</div>'
                    f'<div style="display:grid;grid-template-columns:repeat({len(cells)},1fr);gap:0.6rem">{"".join(cells)}</div>',
                    unsafe_allow_html=True)
        if not has_b:
            st.caption("Scegli un'alternativa 🅱️ in uno o più stadi per vedere quanto migliori.")
    with tabs[0]:
        if A["rx"]:
            fig = go.Figure()
            fig.add_bar(name="🅰️ A", x=[s["name"] for s in A["rx"]["stages"]], y=[s["added_K"] for s in A["rx"]["stages"]],
                        marker_color=COLOR_A, text=[f"{s['added_K']:.1f} K" for s in A["rx"]["stages"]], textposition="outside")
            if has_b:
                fig.add_bar(name="🅱️ B", x=[s["name"] for s in B["rx"]["stages"]], y=[s["added_K"] for s in B["rx"]["stages"]],
                            marker_color=COLOR_B, text=[f"{s['added_K']:.1f} K" for s in B["rx"]["stages"]], textposition="outside")
            fig.update_layout(title=i18n.tr("Kelvin aggiunti da ogni stadio (riferiti al feed)"), height=290, barmode="group",
                              margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=1.12, x=1, xanchor="right"))
            st.plotly_chart(fig, width="stretch", key="cd_rx_chart")
    with tabs[1]:
        if A["tx"]:
            fig = go.Figure()
            for nm, R, col in (("🅰️ A", A, COLOR_A), ("🅱️ B", B, COLOR_B)):
                if nm.endswith("B") and not has_b:
                    continue
                xs = [i18n.tr("ingresso")] + [s["name"] for s in R["tx"]["stages"]]
                ys = [cfg["p_in"]] + [s["p_out_dbm"] for s in R["tx"]["stages"]]
                fig.add_scatter(name=nm, x=xs, y=ys, mode="lines+markers+text", line_color=col,
                                text=[f"{y:.1f}" for y in ys], textposition="top center",
                                cliponaxis=False)             # the highest value is on the edge: its number stays whole
            fig.update_layout(title=i18n.tr("Potenza lungo la catena (dBm)"), height=290,
                              margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=1.12, x=1, xanchor="right"))
            st.plotly_chart(fig, width="stretch", key="cd_tx_chart")
            st.dataframe(pd.DataFrame([{i18n.tr("Stadio"): s["name"], i18n.tr("Ingresso (dBm)"): round(s["p_in_dbm"], 2),
                                        i18n.tr("Uscita (dBm)"): round(s["p_out_dbm"], 2),
                                        i18n.tr("Margine dal P1dB (dB)"): None if s["p1db_margin_db"] is None else round(s["p1db_margin_db"], 1),
                                        i18n.tr("Consumo DC (W)"): round(s["dc_w"])} for s in A["tx"]["stages"]]),
                         hide_index=True, width="stretch")
    with tabs[2]:
        ch_rx = [i for i, s in enumerate(cfg["rx"]) if s.get("b") != cd.SAME]
        ch_tx = [i for i, s in enumerate(cfg["tx"]) if s.get("b") != cd.SAME]
        if not (ch_rx or ch_tx):
            st.info("Nessuna alternativa 🅱️ scelta: scegline una nelle schede Ricezione o Trasmissione.")
        else:
            st.caption("Quanto vale ogni alternativa da sola, con tutti gli altri stadi come in A (il più utile in alto).")
            rows = cd.single_swaps(rx_a, rx_b, tx_a, tx_b, [s["name"] for s in cfg["rx"]], [s["name"] for s in cfg["tx"]],
                                   cfg["t_ant"], cfg["p_in"], ch_rx, ch_tx)
            def lab(kind, i, side):
                stg = (cfg["rx"] if kind == "RX" else cfg["tx"])[i]
                opts = (rx_rows if kind == "RX" else tx_rows)[i][0]
                return next((o["label"] for o in opts if o["key"] == stg[side]), "✍️ " + i18n.tr("valori a mano"))
            tbl = []
            for r in rows:
                a_l, b_l = lab(r["chain"], r["index"], "a"), lab(r["chain"], r["index"], "b")
                tbl.append({i18n.tr("Catena"): r["chain"], i18n.tr("Stadio"): r["stage"], "🅰️ A": a_l, "🅱️ B": b_l,
                            "ΔNF (dB)": _d(r, "d_nf_db", "{:+z.2f}"), "ΔTsys (K)": _d(r, "d_tsys_K", "{:+z.1f}"),
                            "ΔG/T (dB)": _d(r, "d_gt_db", "{:+z.2f}"), i18n.tr("ΔPotenza al feed (dB)"): _d(r, "d_p_db", "{:+z.2f}"),
                            i18n.tr("ΔCalore (W)"): _d(r, "d_heat_w", "{:+z.0f}"), i18n.tr("Sulla tua eco (dB)"): f"{r['d_echo_db']:+z.2f}"})
            st.dataframe(pd.DataFrame(tbl), hide_index=True, width="stretch")
    with tabs[3]:
        sug = cd.suggest(D, band, setup, cfg, [r[0] for r in rx_rows], [r[0] for r in tx_rows], [r[1] for r in rx_rows],
                         [r[1] for r in tx_rows], cfg["t_ant"], cfg["p_in"])
        if not sug:
            st.success("Nessun suggerimento: con i dati che ci sono la catena è già la migliore tra i dispositivi del catalogo.")
        st.caption("Dal più utile: guadagno atteso sulla tua eco (potenza al feed + G/T). Fonti: la catena qui sopra, i tuoi "
                   "componenti e la rassegna di mercato, le misure di Sole/Luna e le correzioni di puntamento, i rapporti dei QSO.")
        icon = {"catena": "🔧", "mercato": "🛒", "misure": "📏", "QSO": "📡"}
        for s in sug:
            g = f"**+{s['gain_db']:.2f} dB**" if s["gain_db"] is not None and s["gain_db"] > 0 else "ℹ️"
            st.markdown(f"{icon.get(s['source'], '•')} {g} · **{i18n.tr(s['area'])}**: {_tx(s['tmpl'], s['kw'])}  \n"
                        f"<span style='font-size:0.8rem;opacity:0.7'>{html.escape(_tx(s['why_tmpl'], s['kw']))}</span>",
                        unsafe_allow_html=True)
    st.divider()
    st.caption("➕ I dispositivi si aggiungono (anche caricando il datasheet PDF) nella scheda «📚 Libreria Componenti»: "
               "compaiono subito qui, negli stadi del loro tipo.")
    from emelab import ui
    ui._mouser_box(D)
    _save()


def _tx(tmpl: str, kw: dict) -> str:
    """translate a suggestion template, then fill it (names of stages and devices as they are)"""
    try:
        return i18n.tr(tmpl).format(**kw)
    except Exception:
        return tmpl.format(**kw)


def _d(r, k, fmt):
    return "" if r.get(k) is None else fmt.format(r[k])
