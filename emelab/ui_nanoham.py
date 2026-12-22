# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""NanoHam tab (printed circuit board icon): nanoHam Console inside EMELab, with EMELab's look. One NanoHam per
setup (10GHz, 24GHz, 47GHz), read over the optical fiber (COM port of the FTDI cable, found by itself, 115200
fixed), over the Wi-Fi («nanoham.local:4000») or both. The link, the outputs, the CSV log and the log analysis
are the «nanoham_pc» package of nanoHam Console (see emelab/nanoham.py), not a copy.

Sub-tabs: 🔴 Misure (LINK OPTICAL / LINK Wi-Fi / LINK OPTICAL + Wi-Fi, S/N and name, values, bars, alarms quiet
until data arrive, outputs Out1/Out2), 📈 Grafici (chart type per chart: lines, steps, points, area, bars; ⚙ opens
its settings), ⚙️ Configurazione (link, Wi-Fi with network search, name, channels, outputs), 📒 Log (CSV per board
and day), 🔎 Analisi (statistics of the CSV logs, computed on this PC, no external AI).
Settings in EMELab's settings.json under «nanoham»."""
from __future__ import annotations

import html
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import streamlit as _st

from emelab import comports, i18n, nanoham as nh
from emelab import settings as openems_local
from emelab.logbook import BAND_COLORS

st = i18n.wrap(_st)
S = _st.session_state
OK, WARN, BAD, OFF = "#2f9e44", "#f08c00", "#e03131", "#868e96"
ASSUMED_COLOR = "#e8590c"                 # as everywhere in EMELab: values that are not real measurements
PALETTE = ["#1971c2", "#e03131", "#2f9e44", "#f08c00", "#7048e8", "#0c8599", "#c2255c", "#5c940d"]
GRAPH_MIN = [1, 5, 15, 30, 60]
LINK_COLOR = {"LINK": OK, "NO DATA": WARN, "ERRORE": BAD, "NO PORTA": OFF, "SPENTA": OFF}
LINK_TEXT = {"LINK": "dati in arrivo dalla fibra",
             "NO DATA": "porta aperta ma nessun dato da più di 1 s: controlla fibra, moduli TEL0153 e scheda",
             "ERRORE": "porta COM non aperta",
             "NO PORTA": "scegli la porta COM in ⚙️ Configurazione",
             "SPENTA": "scheda spenta in ⚙️ Configurazione"}
LINK_TEXT_WIFI = {"LINK": "dati in arrivo dal Wi-Fi",
                  "NO DATA": "collegata ma nessun dato da più di 1 s",
                  "ERRORE": "NanoHam non raggiungibile in Wi-Fi",
                  "NO PORTA": "scrivi l'indirizzo della NanoHam in ⚙️ Configurazione",
                  "SPENTA": "scheda spenta in ⚙️ Configurazione"}
WIFI_STATE_TEXT = {"OFF": "spento", "NOSSID": "manca la rete", "CONNECTING": "si sta collegando", "OK": "collegata"}
MODE_TEXT = {"FIBER": "Fibra ottica", "WIFI": "Wi-Fi", "BOTH": "Fibra e Wi-Fi"}
MODE_HELP = {"FIBER": "La NanoHam trasmette solo in fibra, Wi-Fi spento. Il PC legge la porta COM del cavo della fibra.",
             "WIFI": "La NanoHam trasmette solo in Wi-Fi (la fibra accetta ancora i comandi). Il PC la legge in rete. "
                     "Per passare al Wi-Fi la prima volta la NanoHam deve essere collegata in fibra.",
             "BOTH": "La NanoHam trasmette in fibra e in Wi-Fi: il PC legge la fibra, in Wi-Fi la può leggere un altro PC."}
GRAPH_TYPE_TEXT = {"line": "Linee", "step": "Gradini", "points": "Punti", "area": "Area", "bars": "Barre"}
SIGNAL_WORD = ("molto debole", "debole", "discreto", "buono", "ottimo")


def _frag(run_every):
    f = getattr(_st, "fragment", None)
    return f(run_every=run_every) if f else (lambda fn: fn)


def default_log_dir() -> str:
    return str(openems_local.config_dir() / "nanoham")


def demo_allowed() -> bool:
    """The simulated NanoHam («DEMO») only for tests and previews (EMELAB_DEMO=1), never for the user."""
    return os.environ.get("EMELAB_DEMO") == "1"


def load_cfg(sets: dict | None = None) -> dict:
    sets = openems_local.load_settings() if sets is None else sets
    d = dict(sets.get("nanoham") or {})
    d["boards"] = nh.load_boards(d)
    if not demo_allowed():
        for b in d["boards"]:                   # Ivan: no DEMO board in EMELab (the simulator is for the tests only)
            if b.demo:
                b.port = ""
    for b in d["boards"]:                       # the dish controller's COM port is never a nanoHam's
        if comports.is_dish(b.port):
            b.port = ""
    graphs = d.get("graphs") if isinstance(d.get("graphs"), dict) else {}
    d["graphs"] = {k: g for k, v in graphs.items() if (g := nh.clean_graphs(v)) is not None}
    d.setdefault("log_on", False)
    d.setdefault("log_dir", default_log_dir())
    d.setdefault("log_every_s", 1.0)
    d.setdefault("graph_min", 5)
    d.setdefault("hide_off", True)
    return d


def save_cfg(cfg: dict):
    out = {**cfg, "boards": [nh.board_to_dict(b) for b in cfg["boards"]]}
    openems_local.save_settings(nanoham=out)
    apply(cfg)


def _active_band() -> str:
    try:
        from emelab import active
        return active.live_band(None, S.get("_D"))[0]
    except Exception:
        return ""


def apply(cfg: dict):
    """Hands the boards to the background service (readers, CSV log, fiber/Wi-Fi guard). The board of the setup in
    use gets the fiber cable's COM port by itself, as in nanoHam Console."""
    if nh.auto_port(cfg["boards"], _active_band()):
        openems_local.save_settings(nanoham={**cfg, "boards": [nh.board_to_dict(b) for b in cfg["boards"]]})
    nh.SERVICE.configure(cfg["boards"], cfg["log_dir"] if cfg.get("log_on") else None, cfg["log_every_s"])


def ensure_running(sets: dict | None = None):
    """Called by app.py at every run while the tab is on: the boards keep being read (and logged) with any tab open."""
    try:
        apply(load_cfg(sets))
    except Exception:
        pass


def _rd(b):
    """The reader of a board as it is read now (the guard may have moved a silent fiber to the Wi-Fi)."""
    e = nh.effective(b)
    return nh.reader(e.link, nh.BAUD) if e.enabled and e.configured else None


def _band_color(name: str) -> str:
    key = name.replace(" ", "").upper().replace("GHZ", "G")
    return BAND_COLORS.get(key, "#868e96")


def _signal(rssi) -> tuple[int, str, str]:
    """dBm → (bars 0..4, colour, word), as in nanoHam Console."""
    try:
        bars = nh.signal_bars(int(rssi))
    except (TypeError, ValueError):
        return 0, OFF, ""
    return bars, (OK if bars >= 3 else (WARN if bars == 2 else BAD)), SIGNAL_WORD[bars]


def _bars_html(bars: int, color: str) -> str:
    return "".join(f"<span style='display:inline-block;width:4px;height:{5 + i * 4}px;margin-right:2px;"
                   f"vertical-align:bottom;background:{color if i < bars else '#dee2e6'}'></span>" for i in range(4))


# ---------------------------------------------------------------- 🔴 Misure
def _link_box(b, now: float) -> str:
    rd = _rd(b)
    saved, b = b, nh.effective(b)
    stt = nh.link_state(b, rd, now)
    color = LINK_COLOR.get(stt, BAD)
    info = i18n.tr((LINK_TEXT_WIFI if b.wifi else LINK_TEXT).get(stt, ""))
    if rd is not None and stt == "ERRORE" and rd.error:
        info += f": {rd.error} · " + i18n.tr("riprovo ogni 2 s")
    elif rd is not None and stt == "LINK":
        info = f"{rd.lines_per_s(now):.0f} " + i18n.tr("righe/s") + f" · {rd.lines_ok} ok · {rd.lines_bad} " + i18n.tr("scartate")
    w = rd.wifi() if rd is not None and stt == "LINK" else None
    shown = nh.link_label(b, w) if stt == "LINK" else i18n.tr(stt)
    where = (f"Wi-Fi · {html.escape(b.link_label or '—')}" if b.wifi
             else f"{i18n.tr('Fibra ottica')} · {html.escape(b.port or '—')}" + (f" · {nh.BAUD} baud" if b.port else ""))
    rows = [f"<div style='font-size:0.8rem;opacity:.75'>{where}</div>",
            f"<div style='font-size:0.8rem;opacity:.85'>{html.escape(info)}</div>"]
    if w and w["mode"] != "FIBER":
        bars, col, _ = _signal(w["rssi"])
        rows.append(f"<div style='font-size:0.8rem;opacity:.85'>Wi-Fi NanoHam: "
                    f"{html.escape(i18n.tr(WIFI_STATE_TEXT.get(w['state'], w['state'])))}"
                    + (f" · {html.escape(w['ip'])} · {html.escape(w['rssi'])} dBm {_bars_html(bars, col)}" if w["ip"] else "")
                    + "</div>")
    bid = rd.board_id() if rd is not None else None
    if bid:
        rows.append(f"<div style='font-size:0.8rem;opacity:.85'>S/N {html.escape(bid['chip'])}"
                    + (f" · «{html.escape(bid['label'])}»" if bid["label"] else "") + "</div>")
    if b.wifi and not saved.wifi:
        rows.append(f"<div style='color:{WARN};font-size:0.8rem;font-weight:600'>"
                    + html.escape(i18n.tr("La fibra tace: letta in Wi-Fi, riprovo la fibra da sola")) + "</div>")
    if b.demo and b.enabled:
        rows.append(f"<div style='color:{ASSUMED_COLOR};font-size:0.8rem;font-weight:600'>⚠️ "
                    + html.escape(i18n.tr("DEMO: dati simulati, non sono misure vere")) + "</div>")
    return (f"<div style='border:2px solid {color};border-left:8px solid {_band_color(b.name)};border-radius:10px;"
            f"padding:8px 12px;margin-bottom:8px'>"
            f"<div style='font-size:1.15rem;font-weight:700'>{html.escape(b.name)} "
            f"<span style='color:{color};font-size:1rem'>● {html.escape(shown)}</span></div>" + "".join(rows) + "</div>")


def _tile(c, v, alarm, demo: bool) -> str:
    color = OFF if v is None else (BAD if alarm else (ASSUMED_COLOR if demo else OK))
    tag = (f" <span style='font-size:0.7rem;border:1px solid #8886;border-radius:6px;padding:0 4px'>"
           f"{html.escape(c.tag)}</span>") if getattr(c, "tag", "") else ""
    head = (f"<div style='font-size:0.8rem;opacity:.8;white-space:nowrap;overflow:hidden'>CH{c.n} · "
            f"{html.escape(c.name)}{tag}</div>")
    box = (f"<div style='border:2px solid {color};border-radius:10px;padding:6px 10px;margin-bottom:6px"
           + (";background:#e0313114" if alarm else "") + "'>")
    if c.logic:
        lit = v is not None and v >= 0.5
        bg = color if lit else "transparent"
        note = ("🚨 " + alarm) if alarm else (
            i18n.tr("allarme se") + " " + (c.on_text if c.alarm_state == "ON" else c.off_text) if c.alarm_state
            else i18n.tr("nessun allarme"))
        return (box + head
                + f"<div style='display:inline-block;margin:4px 0;padding:2px 14px;border-radius:14px;font-size:1.4rem;"
                  f"font-weight:700;border:2px solid {color};background:{bg};color:{'#fff' if lit else color}'>"
                  f"{html.escape(c.fmt(v))}</div>"
                + f"<div style='font-size:0.75rem;color:{BAD if alarm else 'inherit'};opacity:.85'>{html.escape(note)}</div></div>")
    pct = 0 if v is None or not c.full_scale else max(0.0, min(100.0, 100 * v / c.full_scale))
    lim = " · ".join(x for x in ((f"min {c.fmt(c.alarm_min)}" if c.alarm_min is not None else ""),
                                 (f"max {c.fmt(c.alarm_max)}" if c.alarm_max is not None else "")) if x)
    note = ("🚨 " + alarm) if alarm else (lim or i18n.tr("nessuna soglia"))
    return (box + head
            + f"<div style='font-size:1.8rem;font-weight:700;color:{color};font-variant-numeric:tabular-nums'>"
              f"{c.fmt(v)} <span style='font-size:1rem'>{html.escape(c.unit if v is not None else '')}</span></div>"
            + f"<div style='background:#8883;border-radius:4px;height:6px'><div style='width:{pct:.1f}%;height:6px;"
              f"border-radius:4px;background:{color}'></div></div>"
            + f"<div style='font-size:0.75rem;margin-top:3px;color:{BAD if alarm else 'inherit'};opacity:.85'>"
              f"{html.escape(note)}</div></div>")


def _out_tile(o, s, demo: bool) -> str:
    if s is None:
        pill, lit, color = "?", False, OFF
        note = f"GPIO {3 + o.n} · " + i18n.tr("nessuna conferma") + f" (CH{o.state_ch})"
    else:
        lit = s >= 0.5
        pill, color = (o.on_text if lit else o.off_text), ((ASSUMED_COLOR if demo else OK) if lit else OFF)
        note = f"GPIO {3 + o.n} · " + i18n.tr("confermato dalla NanoHam")
    return (f"<div style='border:2px solid {color};border-radius:10px;padding:6px 10px;margin-bottom:4px'>"
            f"<div style='font-size:0.8rem;opacity:.8'>{html.escape(o.name)}</div>"
            f"<div style='display:inline-block;margin:4px 0;padding:2px 14px;border-radius:14px;font-size:1.4rem;"
            f"font-weight:700;border:2px solid {color};background:{color if lit else 'transparent'};"
            f"color:{'#fff' if lit else color}'>{html.escape(pill)}</div>"
            f"<div style='font-size:0.75rem;opacity:.85'>{html.escape(note)}</div></div>")


def _live_choice(cfg: dict):
    """Ivan: choose here which values the 🔴 Live tab shows (one row of chips per board; saved at once)."""
    with st.expander("📌 Valori da mostrare nel 🔴 Live"):
        st.caption("Il 🔴 Live mostra la scheda della banda in uso (WSJT-X o configurazione in uso), in una striscia "
                   "compatta con gli stessi colori di allarme.")
        for i, b in enumerate(cfg["boards"]):
            chans = [c for c in b.channels if c.enabled]
            lab = {c.n: f"CH{c.n} · {c.name}" for c in chans}
            pick = st.pills(b.name, list(lab), selection_mode="multi", format_func=lab.get,
                            default=[c.n for c in chans if nh.is_live(c)], key=f"nh_live_{i}_{b.name}")
            if set(pick or []) != {c.n for c in chans if nh.is_live(c)}:
                for c in b.channels:
                    c.live = c.n in set(pick or [])
                save_cfg(cfg)


def live_items(boards: list, band: str, now: float | None = None, raw=None) -> tuple:
    """(board, link state, [(label, value, state)]) of the compact strip in the 🔴 Live tab: the channels ticked
    «Nel Live» of the board of the band in use. state: ok / bad (alarm) / demo (simulated) / none (no data).
    Alarms stay quiet until the board's data have been arriving for a few seconds, as in the tab.
    raw(board, n) → received value or None (default: the board's reader); pure with raw given, for the tests."""
    now = time.time() if now is None else now
    b = nh.board_for_band(boards, band)
    if b is None:
        return None, "", []
    rd = _rd(b) if raw is None else None
    stt = nh.link_state(b, rd, now) if raw is None else "LINK"
    arm = nh.armed(b, rd, now) if raw is None else True
    items = []
    for c in b.channels:
        if not (c.enabled and nh.is_live(c)):
            continue
        r = (rd.raw(c.n, now) if rd else None) if raw is None else raw(b, c.n)
        v = None if r is None else c.value(r)
        a = nh.alarm_of(c, v) if arm else None
        state = "none" if v is None else ("bad" if a else ("demo" if b.demo else "ok"))
        items.append((c.name, c.fmt(v) + (f" {c.unit}" if c.unit and not c.logic and v is not None else ""), state))
    return b, stt, items


def _set_output(b, n: int, on: bool):
    rd = _rd(b)
    if rd is None or not rd.set_output(n, on):
        st.warning("Comando non mandato: la NanoHam non è collegata.")


def _outputs(b, now: float):
    outs = [o for o in b.outputs if o.enabled]
    rd = _rd(b)
    if not outs or rd is None:
        return
    st.markdown(f"<div style='border-bottom:3px solid {_band_color(b.name)};font-weight:600;margin:4px 0 6px'>"
                f"{html.escape(b.name)} · {html.escape(i18n.tr('Uscite'))}</div>", unsafe_allow_html=True)
    cols = st.columns(max(4, len(outs) * 2))
    for k, o in enumerate(outs):
        col = cols[k]
        s = rd.raw(o.state_ch, now, stale_s=3.0)
        col.markdown(_out_tile(o, s, b.demo), unsafe_allow_html=True)
        c2 = col.columns(2)
        if c2[0].button(o.on_text, key=f"nh_out_on_{b.name}_{o.n}", width="stretch"):
            _set_output(b, o.n, True)
        if c2[1].button(o.off_text, key=f"nh_out_off_{b.name}_{o.n}", width="stretch"):
            _set_output(b, o.n, False)


def split_shown(boards: list, states: list[str], hide_off: bool) -> tuple[list, list]:
    """(boards shown, (name, state) of the hidden ones). With «hide_off» only the boards whose link is up (LINK)
    are shown: switched off, without port, without data or in error go to one short line (pure, tested)."""
    if not hide_off:
        return list(boards), []
    shown = [b for b, s in zip(boards, states) if s == "LINK"]
    hidden = [(b.name, s) for b, s in zip(boards, states) if s != "LINK"]
    return shown, hidden


def set_enabled(cfg: dict, name: str, on: bool) -> bool:
    """ON / OFF of one NanoHam (pure apart from saving): OFF = not read, not logged, not shown. True if changed."""
    b = next((x for x in cfg["boards"] if x.name == name), None)
    if b is None or b.enabled == on:
        return False
    b.enabled = on
    save_cfg(cfg)
    return True


def _on_off_row(cfg: dict):
    """Ivan: an ON / OFF switch on each NanoHam, right in 🔴 Misure."""
    boards = cfg["boards"]
    cols = st.columns(max(len(boards), 5))
    for col, b in zip(cols, boards):
        v = col.segmented_control(b.name, ["ON", "OFF"], default="ON" if b.enabled else "OFF",
                                  key=f"nh_onoff_{b.name}_{int(b.enabled)}")
        if v and set_enabled(cfg, b.name, v == "ON"):
            st.rerun()


def _states(boards: list, now: float) -> list[str]:
    return [nh.link_state(nh.effective(b), _rd(b), now) for b in boards]


def _hide_toggle(cfg: dict, key: str):
    on = st.toggle("Nascondi le NanoHam non collegate", bool(cfg.get("hide_off", True)), key=key,
                   help="mostra solo le schede con i dati in arrivo (LINK); le altre restano in una riga sola qui "
                        "sotto. Spegnere una scheda: ⚙️ Configurazione → «Accesa»")
    if on != bool(cfg.get("hide_off", True)):
        cfg["hide_off"] = on
        save_cfg(cfg)
        st.rerun()


def _hidden_line(hidden: list):
    if hidden:
        st.caption(i18n.tr("Nascoste") + ": " + " · ".join(f"{n} ({i18n.tr(s)})" for n, s in hidden))


def _measures(cfg: dict):
    _on_off_row(cfg)
    _live_choice(cfg)
    _hide_toggle(cfg, "nh_hide_off")

    @_frag(0.5)
    def _live():
        now = time.time()
        all_boards = cfg["boards"]
        boards, hidden = split_shown(all_boards, _states(all_boards, now), bool(cfg.get("hide_off", True)))
        st.markdown("#### " + i18n.tr("🔗 Stato dei link"))
        if boards:
            cols = st.columns(max(1, len(boards), 3 if hidden else 1))
            for col, b in zip(cols, boards):
                col.markdown(_link_box(b, now), unsafe_allow_html=True)
        _hidden_line(hidden)
        active = S.setdefault("nh_alarms_on", {})
        for b in boards:
            rd = _rd(b)
            if rd is None:
                continue
            arm = nh.armed(b, rd, now)
            chans = [c for c in b.channels if c.enabled]
            st.markdown(f"<div style='border-bottom:3px solid {_band_color(b.name)};font-weight:700;margin:6px 0'>"
                        f"{html.escape(b.name)}</div>", unsafe_allow_html=True)
            per_row = 8
            for i in range(0, len(chans), per_row):
                row = chans[i:i + per_row]
                for col, c in zip(st.columns(per_row), row):
                    r = rd.raw(c.n, now)
                    v = None if r is None else c.value(r)
                    a = nh.alarm_of(c, v) if arm else None
                    key = f"{b.name}|{c.n}"
                    if a and not active.get(key) and not b.demo:
                        _st.toast(f"🚨 NanoHam {b.name} · {c.name}: {a}", icon="🚨")
                    active[key] = bool(a)
                    col.markdown(_tile(c, v, a, b.demo), unsafe_allow_html=True)
            if not arm:
                st.caption("Allarmi spenti finché non arrivano i dati (qualche secondo dopo l'avvio o il collegamento).")
            _outputs(b, now)
        if not any(b.enabled and b.configured for b in all_boards):
            st.info("Nessuna NanoHam collegata: collega il cavo della fibra (la porta COM si trova da sola) oppure "
                    "scegli fibra o Wi-Fi di ogni setup in ⚙️ Configurazione.")

    _live()


# ---------------------------------------------------------------- 📈 Grafici
def _graphs_of(cfg: dict, b) -> list[dict]:
    g = cfg["graphs"].get(b.name)
    return g if g is not None else nh.default_graphs(b)


def _save_graphs(cfg: dict, b, graphs: list[dict]):
    cfg["graphs"][b.name] = graphs
    save_cfg(cfg)


def _color(c, k: int) -> str:
    col = getattr(c, "color", "") or ""
    return col if col.startswith("#") and len(col) == 7 else PALETTE[k % len(PALETTE)]


def figure(b, g: dict, minutes: int, now: float, rd=None):
    """One chart of a board: the channels of the graph, drawn as the graph's type (lines, steps, points, area,
    bars of the mean over 40 slices of the window)."""
    import plotly.graph_objects as go
    rd = _rd(b) if rd is None else rd
    kind = g.get("type", "line")
    fig = go.Figure()
    t0, t1 = now - minutes * 60, now
    logic_only = True
    for k, n in enumerate(g["series"]):
        c = next((x for x in b.channels if x.n == n), None)
        if c is None:
            continue
        logic_only &= c.logic
        pts = [(t, c.value(v)) for t, v in (rd.series(c.n, minutes * 60, now) if rd else [])]
        name = c.name + ("" if c.logic or not c.unit else f" ({c.unit})")
        col = _color(c, k)
        if kind == "bars":
            vals = nh.bins_of(pts, t0, t1)
            step = (t1 - t0) / len(vals)
            fig.add_trace(go.Bar(x=[datetime.fromtimestamp(t0 + (i + 0.5) * step, timezone.utc) for i in range(len(vals))],
                                 y=vals, name=name, marker_color=col))
            continue
        x = [datetime.fromtimestamp(t, timezone.utc) for t, _ in pts]
        y = [v for _, v in pts]
        if kind == "points":
            fig.add_trace(go.Scatter(x=x, y=y, mode="markers", marker=dict(size=4, color=col), name=name))
        else:
            fig.add_trace(go.Scatter(x=x, y=y, mode="lines", name=name, line=dict(color=col, width=2),
                                     line_shape="hv" if kind == "step" or c.logic else "linear",
                                     fill="tozeroy" if kind == "area" else None))
    title = g.get("title") or ""
    fig.update_layout(height=int(g.get("height") or 260), margin=dict(l=10, r=10, t=36, b=10),
                      title=f"{b.name} · {i18n.tr('stati (0/1)') if title == 'stati' else title}",
                      uirevision=f"{b.name}|{title}", legend=dict(orientation="h", y=-0.25), barmode="group",
                      xaxis=dict(range=[datetime.fromtimestamp(t0, timezone.utc), datetime.fromtimestamp(t1, timezone.utc)]),
                      yaxis=dict(range=[-0.1, 1.1], tickvals=[0, 1]) if logic_only and g["series"] else {})
    return fig


def _graph_settings(cfg: dict, b, graphs: list[dict], gi: int):
    """The ⚙ of a chart: its title, channels, height; delete it."""
    g = graphs[gi]
    key = f"nh_gcfg_{b.name}_{gi}"
    chans = {c.n: f"CH{c.n} · {c.name}" for c in b.channels}
    with st.popover("⚙", help="impostazioni di questo grafico"):
        title = st.text_input("Titolo", value=g["title"], key=key + "_t")
        ser = st.multiselect("Canali", list(chans), default=[n for n in g["series"] if n in chans],
                             format_func=chans.get, key=key + "_s")
        h = st.slider("Altezza (px)", 150, 800, int(g["height"]), 10, key=key + "_h")
        c = st.columns(2)
        if c[0].button("💾 Salva", key=key + "_ok", type="primary"):
            graphs[gi] = {**g, "title": title.strip(), "series": list(ser), "height": int(h)}
            _save_graphs(cfg, b, graphs)
            st.rerun()
        if c[1].button("🗑️ Elimina grafico", key=key + "_del"):
            graphs.pop(gi)
            _save_graphs(cfg, b, graphs)
            st.rerun()


def _graphs(cfg: dict):
    c = st.columns([2, 5])
    m = c[0].select_slider("Ultimi minuti", GRAPH_MIN,
                           value=cfg["graph_min"] if cfg["graph_min"] in GRAPH_MIN else 5, key="nh_graph_min")
    if m != cfg["graph_min"]:
        cfg["graph_min"] = m
        save_cfg(cfg)
    with c[1]:
        _hide_toggle(cfg, "nh_hide_off_g")
    boards, hidden = split_shown(cfg["boards"], _states(cfg["boards"], time.time()), bool(cfg.get("hide_off", True)))
    _hidden_line(hidden)
    shown = False
    for b in boards:
        if _rd(b) is None:
            continue
        shown = True
        graphs = [dict(g) for g in _graphs_of(cfg, b)]
        st.markdown(f"<div style='border-bottom:3px solid {_band_color(b.name)};font-weight:700;margin:6px 0'>"
                    f"{html.escape(b.name)}</div>", unsafe_allow_html=True)
        cols = st.columns(2)
        for gi, g in enumerate(graphs):
            with cols[gi % 2]:
                h = st.columns([6, 1])
                kind = h[0].segmented_control("Tipo di grafico", list(GRAPH_TYPE_TEXT), default=g.get("type", "line"),
                                              format_func=GRAPH_TYPE_TEXT.get, key=f"nh_gt_{b.name}_{gi}",
                                              label_visibility="collapsed")
                if kind and kind != g.get("type", "line"):
                    graphs[gi]["type"] = kind
                    _save_graphs(cfg, b, graphs)
                with h[1]:
                    _graph_settings(cfg, b, graphs, gi)
                _plot(b, dict(graphs[gi]), m, f"nh_g_{b.name}_{gi}")
        c = st.columns([1, 1, 4])
        if c[0].button("➕ Aggiungi grafico", key=f"nh_gadd_{b.name}"):
            graphs.append({"title": i18n.tr("Nuovo grafico"), "series": [], "height": 260, "type": "line"})
            _save_graphs(cfg, b, graphs)
            st.rerun()
        if c[1].button("↩️ Grafici predefiniti", key=f"nh_greset_{b.name}", help="un grafico per unità di misura"):
            cfg["graphs"].pop(b.name, None)
            save_cfg(cfg)
            st.rerun()
    if not shown:
        st.info("Nessun grafico: nessuna NanoHam collegata.")


def _plot(b, g: dict, minutes: int, key: str):
    @_frag(2.0)
    def _one():
        st.plotly_chart(figure(b, g, minutes, time.time()), key=key, width="stretch")
    _one()


# ---------------------------------------------------------------- ⚙️ Configurazione
CH_COLS = {"n": "CH", "name": "Nome", "kind": "Tipo", "unit": "Unità", "scale": "Rapporto (partitore)", "offset": "Offset",
           "decimals": "Decimali", "full_scale": "Fondo scala", "alarm_min": "Allarme sotto", "alarm_max": "Allarme sopra",
           "alarm_nodata": "Allarme NO DATA", "on_text": "Testo ON", "off_text": "Testo OFF",
           "alarm_state": "Allarme se (logico)", "tag": "Etichetta", "color": "Colore", "enabled": "Attivo",
           "live": "Nel Live"}
OUT_COLS = {"n": "Out", "name": "Nome", "on_text": "Testo ON", "off_text": "Testo OFF", "enabled": "Attiva"}


def channels_from_rows(rows) -> list:
    """Rows of the channel table → channels (duplicates and rows without CH dropped, empty cells = default)."""
    chans, seen = [], set()
    for r in rows:
        try:
            n = int(r.get("n"))
        except (TypeError, ValueError):
            continue
        if n in seen or not 1 <= n <= 99:
            continue
        seen.add(n)
        d = nh.Channel(n)
        d.live = False
        for k in CH_COLS:
            x = r.get(k)
            if k == "n" or x is None or x != x or x == "" and k not in ("on_text", "off_text", "alarm_state", "unit",
                                                                         "tag", "color"):
                continue
            if k == "live":
                d.live = bool(x)
                continue
            cur = getattr(d, k)
            if k in ("alarm_min", "alarm_max"):
                try:
                    setattr(d, k, float(str(x).replace(",", ".")))
                except ValueError:
                    pass                                             # not a number: threshold off
            elif k == "alarm_state":
                d.alarm_state = x if x in ("ON", "OFF") else ""
            elif k == "color":
                d.color = str(x).strip() if str(x).strip().startswith("#") and len(str(x).strip()) == 7 else ""
            elif isinstance(cur, bool):
                setattr(d, k, bool(x))
            else:
                setattr(d, k, type(cur)(x))
        d.name = d.name or f"CH{d.n}"
        chans.append(d)
    return sorted(chans, key=lambda c: c.n)


def outputs_from_rows(rows) -> list:
    outs = []
    for r in rows:
        try:
            n = int(r.get("n"))
        except (TypeError, ValueError):
            continue
        if n in (1, 2) and n not in {o.n for o in outs}:
            outs.append(nh.Output(n, str(r.get("name") or f"Out {n}"), str(r.get("on_text") or "ON"),
                                  str(r.get("off_text") or "OFF"), bool(r.get("enabled", True))))
    return sorted(outs, key=lambda o: o.n) or nh.nanoham_outputs()


def _port_options(b) -> tuple[list[str], dict]:
    ports = [p for p in nh.serial_ports() if not comports.is_dish(p[0])]
    fiber = nh.guess_fiber_port()
    names = [""] + [p for p, _ in ports] + ([nh.DEMO_PORT] if demo_allowed() else [])
    if b.port not in names:
        names.append(b.port)
    desc = dict(ports)

    def fmt(p):
        if not p:
            return i18n.tr("— nessuna —")
        if p == nh.DEMO_PORT:
            return i18n.tr("DEMO · scheda simulata")
        return f"{p} · {desc[p]}" + (f" · {i18n.tr('cavo della fibra')}" if p == fiber else "") if desc.get(p) else p
    return names, {"fmt": fmt}


def _wifi_state(b, rd):
    """The board's Wi-Fi as it answers («#WIFI» every 5 s): network, signal, IP."""
    w = rd.wifi() if rd is not None else None
    if not w:
        st.caption("Stato del Wi-Fi: nessuna risposta (NanoHam non letta, o firmware senza Wi-Fi).")
        return None
    if w["state"] == "OK" and w["ip"]:
        bars, col, word = _signal(w["rssi"])
        st.markdown(f"<div style='border:1px solid #8885;border-radius:8px;padding:6px 10px'>"
                    f"{_bars_html(bars, col)} <b>{html.escape(i18n.tr('Collegata a'))} «{html.escape(w['ssid'])}»</b> · "
                    f"<span style='color:{col}'>{html.escape(w['rssi'])} dBm · {html.escape(i18n.tr('segnale'))} "
                    f"{html.escape(i18n.tr(word))}</span><br><span style='font-size:0.8rem;opacity:.75'>"
                    f"IP {html.escape(w['ip'])} · {html.escape(w['name'])}.local · "
                    f"{html.escape(i18n.tr(MODE_TEXT.get(w['mode'], w['mode'])))}</span></div>", unsafe_allow_html=True)
    else:
        st.caption(i18n.tr("NanoHam") + ": " + i18n.tr(MODE_TEXT.get(w["mode"], w["mode"])) + " · Wi-Fi "
                   + i18n.tr(WIFI_STATE_TEXT.get(w["state"], w["state"]))
                   + (f" · {i18n.tr('rete')} «{w['ssid']}»" if w["ssid"] else ""))
    return w


def _scan(b, i: int):
    """The NanoHam looks for the networks around it: the list shows what it receives, strongest first."""
    rd = _rd(b)
    if c := st.button("📶 Cerca reti", key=f"nh_scan_{i}",
                      help="le reti le cerca la NanoHam, col suo segnale: deve essere collegata (stato LINK)"):
        if rd is None or rd.status() != "LINK":
            st.warning("Per cercare le reti la NanoHam deve essere collegata (stato LINK): le reti le cerca lei, "
                       "col suo segnale.")
        else:
            with st.spinner("La NanoHam sta cercando le reti (qualche secondo)…"):
                S[f"nh_nets_{i}"] = rd.scan_wifi()
    nets = S.get(f"nh_nets_{i}", "none")
    if nets == "none":
        return
    if nets is None:
        st.warning("Nessuna risposta: la NanoHam non ha mandato la lista (firmware senza ricerca reti?).")
        return
    if not nets:
        st.caption("Nessuna rete trovata.")
        return
    for k, n in enumerate(nets):
        bars, col, word = _signal(n["rssi"])
        c = st.columns([5, 1])
        c[0].markdown(f"{_bars_html(bars, col)} <b>{html.escape(n['ssid'])}</b> "
                      f"<span style='color:{col}'>{n['rssi']} dBm · {html.escape(i18n.tr(word))}</span>"
                      + ("" if n["secure"] else " · " + html.escape(i18n.tr("aperta"))), unsafe_allow_html=True)
        if c[1].button("Scegli", key=f"nh_net_{i}_{k}"):
            S[f"nh_ssid_{i}"] = n["ssid"]
            st.rerun()


def _link_editor(cfg: dict, i: int, b):
    """Link and identity of a board: fiber / Wi-Fi / both, COM port, network, password, network name, address,
    the name saved in the NanoHam and its serial number. «Salva e manda alla NanoHam» as in nanoHam Console."""
    rd = _rd(b)
    st.markdown("**" + i18n.tr("Collegamento") + "**")
    mode = st.radio("Collegamento", list(MODE_TEXT), index=list(MODE_TEXT).index(b.mode if b.mode in MODE_TEXT else "FIBER"),
                    format_func=MODE_TEXT.get, horizontal=True, key=f"nh_mode_{i}", label_visibility="collapsed")
    st.caption(MODE_HELP[mode])
    port = b.port
    if mode in ("FIBER", "BOTH"):
        names, o = _port_options(b)
        c = st.columns([3, 2])
        port = c[0].selectbox("Porta COM", names, index=names.index(b.port), key=f"nh_port_{i}", format_func=o["fmt"],
                              help="la porta del cavo USB-TTL (FTDI) del modulo in fibra: si trova da sola, "
                                   "quella del cavo della fibra è indicata")
        c[1].markdown(f"<div style='padding-top:2.1rem;opacity:.75'>{nh.BAUD} baud · "
                      f"{html.escape(i18n.tr('fisso'))}</div>", unsafe_allow_html=True)
    ssid, pw, wname, host = b.wifi_ssid, "", b.wifi_name, b.host
    w = None
    if mode in ("WIFI", "BOTH"):
        w = _wifi_state(b, rd)
        key = f"nh_ssid_{i}"
        if key not in S:
            S[key] = b.wifi_ssid or (w or {}).get("ssid", "")
        c = st.columns([3, 3, 2])
        ssid = c[0].text_input("Rete (SSID)", key=key)
        pw = c[1].text_input("Password (già salvata: lascia vuoto)" if (w or {}).get("ssid") or b.wifi_ssid else "Password",
                             value="", type="password", key=f"nh_pass_{i}")
        wname = c[2].text_input("Nome in rete", value=b.wifi_name or (w or {}).get("name") or "nanoham",
                                key=f"nh_wname_{i}", help="la NanoHam si trova in rete come <nome>.local")
        _scan(b, i)
        c = st.columns([3, 1])
        dflt = "" if b.host.strip() in (nh.WIFI_HOST, f"{b.wifi_name}.local") else b.host
        host = c[0].text_input("IP della NanoHam (facoltativo)", value=dflt, key=f"nh_host_{i}",
                               help="vuoto = <nome in rete>.local; scrivi l'IP se il nome non si trova in rete")
        c[1].markdown(f"<div style='padding-top:2.1rem;opacity:.75'>TCP {b.tcp_port}</div>", unsafe_allow_html=True)
        if mode == "WIFI" and not b.wifi:
            st.caption("⚠️ La NanoHam smetterà di trasmettere in fibra e il PC passerà al Wi-Fi.")
        elif mode == "BOTH":
            st.caption("Se la fibra tace per 6 s il PC legge la NanoHam in Wi-Fi e le chiede di tornare a "
                       "trasmettere in fibra, poi riprova la fibra da solo.")
    st.markdown("**" + i18n.tr("NanoHam") + "**")
    bid = rd.board_id() if rd is not None else None
    c = st.columns([3, 3, 1])
    label = c[0].text_input("Nome scelto da te (salvato nella NanoHam)", value=(bid or {}).get("label", ""),
                            key=f"nh_label_{i}", max_chars=24, help="al massimo 24 caratteri, senza virgole")
    c[1].text_input("Codice di fabbrica (S/N)", value=(bid or {}).get("chip", "") or "—", disabled=True,
                    key=f"nh_sn_{i}_{(bid or {}).get('chip', '')}")
    en = c[2].checkbox("Accesa", b.enabled, key=f"nh_en_{i}")
    if (port, en) != (b.port, b.enabled) and mode == (b.mode if b.mode in MODE_TEXT else "FIBER"):
        # Ivan: a new COM port (or DEMO → none) and «Accesa» take effect at once, without «Salva e manda»
        if mode != "WIFI" and port and port != nh.DEMO_PORT and any(
                x.port == port and x.enabled and j != i and x.mode != "WIFI" for j, x in enumerate(cfg["boards"])):
            st.error("Questa porta è già usata da un'altra scheda.")
        else:
            b.port, b.enabled, b.baud = port, en, nh.BAUD
            save_cfg(cfg)
            S["nh_msg"] = "Salvato."
            st.rerun()
    if st.button("💾 Salva e manda alla NanoHam", key=f"nh_link_save_{i}", type="primary"):
        ssid, wname, label = ssid.strip(), (wname or "").strip() or "nanoham", label.strip()
        err = None
        if label and not nh.label_ok(label):
            err = "Nome: al massimo 24 caratteri, senza virgole."
        elif mode != "FIBER" and not ssid:
            err = "Scrivi il nome della rete Wi-Fi (SSID)."
        elif mode != "FIBER" and not nh.wifi_value_ok("NAME", wname):
            err = "Nome in rete: solo lettere, cifre e «-», al massimo 24."
        elif mode != "WIFI" and port and port != nh.DEMO_PORT and any(
                x.port == port and x.enabled and j != i and x.mode != "WIFI" for j, x in enumerate(cfg["boards"])):
            err = "Questa porta è già usata da un'altra scheda."
        if err:
            st.error(err)
            return
        live = rd is not None and rd.status() == "LINK"
        cur = rd.wifi() if live else None
        send_wifi = live and cur is not None and bool(pw or cur["mode"] != mode or (
            mode != "FIBER" and (cur["ssid"] != ssid or cur["name"] != wname)))
        send_name = live and bid is not None and bool(label) and bid["label"] != label
        ok, what = True, ""
        if send_wifi or send_name:
            with st.spinner("Invio…"):
                try:
                    if send_name and not rd.set_label(label):
                        ok, what = False, "NAME"
                    if ok and send_wifi:
                        ok, what = rd.configure_wifi(mode, ssid, pw or None, wname)
                except Exception as e:
                    ok, what = False, str(e)
        if not ok:
            field = {"SSID": "Rete (SSID)", "PASS": "Password", "NAME": "Nome", "MODE": "Collegamento",
                     "PORT": "porta COM non aperta"}.get(what, what)
            st.error(i18n.tr("La NanoHam non ha confermato") + f": {i18n.tr(field)}. " + i18n.tr("Riprova."))
            return
        b.enabled, b.mode, b.port, b.wifi_ssid, b.wifi_name = en, mode, port, ssid, wname
        b.host = (host or "").strip() or f"{wname}.local"
        b.source = "wifi" if mode == "WIFI" else "fiber"
        b.baud = nh.BAUD
        save_cfg(cfg)
        S.pop(f"nh_nets_{i}", None)
        S["nh_msg"] = ("Salvato e mandato alla NanoHam." if (send_wifi or send_name) else
                       "Salvato." if live else
                       "Salvato sul PC. La NanoHam non è collegata: premi di nuovo quando arrivano i dati.")
        st.rerun()


def _board_editor(cfg: dict, i: int, b):
    with st.expander(f":material/developer_board: {b.name} · " + (
            f"Wi-Fi {b.link_label}" if b.wifi else (b.port or i18n.tr("porta da scegliere")))):
        _link_editor(cfg, i, b)
        st.divider()
        st.markdown("**" + i18n.tr("Canali") + "**")
        name = st.text_input("Nome (banda del setup)", value=b.name, key=f"nh_name_{i}")
        st.caption("Valore mostrato = valore ricevuto × rapporto + offset (rapporto = partitore, es. 10 per 1:10). "
                   "Lascia vuote le soglie che non usi. Tipo «logic»: ricevuto ≥ 0.5 = ON, con i tuoi testi "
                   "(es. PTT / RX) e l'allarme nello stato che scegli. Colore «#rrggbb» per i grafici (vuoto = "
                   "automatico). Aggiungi una riga per un canale in più.")
        import pandas as pd
        rows = pd.DataFrame([{k: (nh.is_live(ch) if k == "live" else getattr(ch, k)) for k in CH_COLS}
                             for ch in b.channels], columns=list(CH_COLS))
        for k in ("alarm_min", "alarm_max"):                         # unused threshold: blank cell, not «None»
            rows[k] = [("" if x is None or x != x else f"{x:g}") for x in rows[k]]
        rows["alarm_state"] = [x or "—" for x in rows["alarm_state"]]
        ed = st.data_editor(rows, key=f"nh_ch_{i}", num_rows="dynamic", hide_index=True, width="stretch",
                            column_config={k: _st.column_config.Column(i18n.tr(v)) for k, v in CH_COLS.items()} | {
                                "n": _st.column_config.NumberColumn("CH", min_value=1, max_value=99, step=1, required=True),
                                "decimals": _st.column_config.NumberColumn(i18n.tr("Decimali"), min_value=0, max_value=6, step=1),
                                "scale": _st.column_config.NumberColumn(i18n.tr("Rapporto (partitore)"), format="%.4f"),
                                "alarm_nodata": _st.column_config.CheckboxColumn(i18n.tr("Allarme NO DATA")),
                                "alarm_min": _st.column_config.TextColumn(i18n.tr("Allarme sotto")),
                                "alarm_max": _st.column_config.TextColumn(i18n.tr("Allarme sopra")),
                                "kind": _st.column_config.SelectboxColumn(i18n.tr("Tipo"), options=["analog", "logic"],
                                                                          required=True),
                                "alarm_state": _st.column_config.SelectboxColumn(i18n.tr("Allarme se (logico)"),
                                                                                 options=["—", "ON", "OFF"]),
                                "tag": _st.column_config.TextColumn(i18n.tr("Etichetta"),
                                                                    help=i18n.tr("breve scritta sul riquadro, es. «15 bit»")),
                                "color": _st.column_config.TextColumn(i18n.tr("Colore")),
                                "enabled": _st.column_config.CheckboxColumn(i18n.tr("Attivo")),
                                "live": _st.column_config.CheckboxColumn(i18n.tr("Nel Live"),
                                                                         help=i18n.tr("mostra questo valore nel 🔴 Live"))})
        st.markdown("**" + i18n.tr("Uscite") + "**")
        st.caption("Out1 = GPIO 4, Out2 = GPIO 5: il comando «OUT<n>,<0|1>» va alla NanoHam, che conferma lo stato "
                   "in CH21 / CH22.")
        orows = pd.DataFrame([{k: getattr(o, k) for k in OUT_COLS} for o in b.outputs], columns=list(OUT_COLS))
        oed = st.data_editor(orows, key=f"nh_out_{i}", hide_index=True, width="stretch", disabled=["n"],
                             column_config={k: _st.column_config.Column(i18n.tr(v)) for k, v in OUT_COLS.items()} | {
                                 "enabled": _st.column_config.CheckboxColumn(i18n.tr("Attiva"))})
        c = st.columns([1, 1, 1, 3])
        if c[0].button("💾 Salva", key=f"nh_save_{i}", type="primary"):
            name = name.strip() or b.name
            if any(x.name == name and j != i for j, x in enumerate(cfg["boards"])):
                st.error("C'è già una scheda con questo nome.")
                return
            recs = ed.to_dict("records") if hasattr(ed, "to_dict") else ed
            orecs = oed.to_dict("records") if hasattr(oed, "to_dict") else oed
            if name != b.name and b.name in cfg["graphs"]:
                cfg["graphs"][name] = cfg["graphs"].pop(b.name)
            b.name = name
            b.channels = channels_from_rows(recs) or nh.nanoham_channels()
            b.outputs = outputs_from_rows(orecs)
            save_cfg(cfg)
            st.rerun()
        if c[1].button("↩️ Canali NanoHam", key=f"nh_reset_{i}", help="rimette i canali predefiniti della NanoHam"):
            b.channels = nh.nanoham_channels()
            save_cfg(cfg)
            st.rerun()
        if c[2].button("🗑️ Elimina", key=f"nh_del_{i}", disabled=len(cfg["boards"]) == 1):
            cfg["boards"].pop(i)
            save_cfg(cfg)
            st.rerun()


def _config(cfg: dict):
    st.caption("Una NanoHam per setup (10GHz, 24GHz, 47GHz, 76GHz, 134GHz). In fibra: NanoHam → TEL0153 → fibra → TEL0153 → cavo "
               "USB-TTL 3,3 V (FTDI) → PC, 115200 baud; la porta COM del cavo si trova da sola per il setup in uso. "
               "In Wi-Fi: <nome in rete>.local, porta 4000. Chiudi nanoHam Console se legge la stessa NanoHam.")
    if S.get("nh_msg"):
        st.success(S.pop("nh_msg"))
    for i, b in enumerate(list(cfg["boards"])):
        _board_editor(cfg, i, b)
    if st.button("➕ Aggiungi una scheda", key="nh_add"):
        used = {b.name for b in cfg["boards"]}
        name = next(n for n in list(nh.BANDS) + [f"NanoHam {k}" for k in range(2, 99)]
                    if n not in used)
        cfg["boards"].append(nh.new_board(name))
        save_cfg(cfg)
        st.rerun()


# ---------------------------------------------------------------- 📒 Log
def _log_page(cfg: dict):
    st.caption("Un file CSV per scheda e per giorno (UTC), separatore «;», valori già scalati, con gli allarmi attivi. "
               "Si apre con Excel o LibreOffice. Continua a registrare con qualsiasi scheda di EMELab aperta.")
    c = st.columns([1, 4, 1])
    on = c[0].toggle("Registra", bool(cfg["log_on"]), key="nh_log_on")
    folder = c[1].text_input("Cartella", value=cfg["log_dir"], key="nh_log_dir")
    every = c[2].number_input("Ogni (s)", 0.1, 3600.0, float(cfg["log_every_s"]), 0.5, key="nh_log_every")
    if (on, folder, every) != (cfg["log_on"], cfg["log_dir"], cfg["log_every_s"]):
        cfg.update(log_on=on, log_dir=folder, log_every_s=every)
        save_cfg(cfg)
    lg = nh.current_logger()
    if lg and lg.error:
        st.error(i18n.tr("Errore di scrittura") + f": {lg.error}")
    elif on and lg and lg.last_path:
        st.success(i18n.tr("Sto scrivendo in") + f" {lg.last_path}")
    log = nh.CsvLog(folder)
    for b in cfg["boards"]:
        p = log.path(b)
        if Path(p).exists():
            st.download_button(f"⬇️ {p.name}", p.read_bytes(), p.name, "text/csv", key=f"nh_dl_{b.name}")


# ---------------------------------------------------------------- 🔎 Analisi
def _an_files(folder: str) -> list[Path]:
    try:
        return sorted(Path(folder).glob("*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []


def channel_rows(res: dict) -> list[dict]:
    """The table of the analysis: one row per measurement (pure, tested)."""
    out = []
    for c in res.get("channels", []):
        if not c.get("n"):
            out.append({"Misura": c["name"], "Unità": c["unit"], "Media": None, "Minimo": None, "Massimo": None,
                        "5%": None, "95%": None, "Deriva al giorno": None, "Salti": 0, "Senza dati %": 100.0})
            continue
        out.append({"Misura": c["name"], "Unità": c["unit"], "Media": round(c["mean"], 4), "Minimo": round(c["min"], 4),
                    "Massimo": round(c["max"], 4), "5%": round(c["p05"], 4), "95%": round(c["p95"], 4),
                    "Deriva al giorno": round(c["slope_day"], 5) if c["drift"] else None, "Salti": c["spikes"],
                    "Senza dati %": round(c["missing_pct"], 1)})
    return out


def _analysis(cfg: dict):
    st.caption("Analisi dei log CSV (anche di più giorni insieme): statistiche, deriva, salti, buchi nei dati, "
               "trasmissioni (PTT) e allarmi. Tutto calcolato su questo PC: nessuna AI esterna, nessuna rete.")
    files = _an_files(cfg["log_dir"])
    c = st.columns([3, 2])
    pick = c[0].multiselect("File della cartella dei log", files, default=files[:1], format_func=lambda p: p.name,
                            key="nh_an_files")
    up = c[1].file_uploader("Altri file CSV", type=["csv"], accept_multiple_files=True, key="nh_an_up")
    if st.button("🔎 Analizza", key="nh_an_go", type="primary"):
        paths = [str(p) for p in pick or []]
        tmp = Path(tempfile.mkdtemp(prefix="nanoham_an_"))
        for f in up or []:
            p = tmp / Path(f.name).name
            p.write_bytes(f.getvalue())
            paths.append(str(p))
        if not paths:
            st.warning("Scegli uno o più file CSV.")
            return
        with st.spinner("Analisi…"):
            data = nh.analysis.load_csv(paths)
            res = nh.analysis.analyze(data)
        S["nh_an"] = (data, res)
    if "nh_an" not in S:
        return
    data, res = S["nh_an"]
    lang = "en" if i18n.get_lang() == "en" else "it"
    txt = nh.analysis.summary(res, lang)
    rows = channel_rows(res)
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    keys = [k for k, s in data.series.items() if len(s.v)]
    if keys:
        import plotly.graph_objects as go
        k = st.selectbox("Grafico di tutto il periodo", keys, format_func=lambda x: data.series[x].name +
                         (f" ({data.series[x].unit})" if data.series[x].unit else ""), key="nh_an_ch")
        s = data.series[k]
        step = max(1, len(s.v) // 20000)                      # a few days at 1 s: thinned for the browser
        fig = go.Figure(go.Scatter(x=[datetime.fromtimestamp(t, timezone.utc) for t in s.t[::step]], y=list(s.v[::step]),
                                   mode="lines", line=dict(color=PALETTE[0]), line_shape="hv" if s.logic else "linear",
                                   name=s.name))
        ptt = res.get("ptt")
        if ptt and not s.logic:
            per = next((x["periods"] for x in res["logic"] if x["name"] == ptt["name"]), [])
            for a, b in per[:300]:
                fig.add_vrect(x0=datetime.fromtimestamp(a, timezone.utc), x1=datetime.fromtimestamp(b, timezone.utc),
                              fillcolor="#e03131", opacity=0.12, line_width=0)
        fig.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=10),
                          title=s.name + (" · " + i18n.tr("in rosso le trasmissioni") if ptt and not s.logic else ""))
        st.plotly_chart(fig, key="nh_an_fig", width="stretch")
    st.text(txt)
    st.download_button("⬇️ Analisi (.txt)", txt.encode("utf-8"), "analisi-nanoham.txt", "text/plain", key="nh_an_dl")


def tab(D=None):
    if D is not None:
        S["_D"] = D
    cfg = load_cfg()
    apply(cfg)
    st.caption("Le misure dei setup dalle NanoHam, in fibra ottica o in Wi-Fi: tensioni, correnti, temperature, PTT e "
               "altri stati logici, con le due uscite Out1 / Out2. Stesso collegamento di nanoHam Console"
               + (f" {nh.CONSOLE_VERSION}" if nh.CONSOLE_VERSION else "") + ".")
    sub = st.tabs(["🔴 Misure", "📈 Grafici", "⚙️ Configurazione", "📒 Log", "🔎 Analisi"])
    with sub[0]:
        _measures(cfg)
    with sub[1]:
        _graphs(cfg)
    with sub[2]:
        _config(cfg)
    with sub[3]:
        _log_page(cfg)
    with sub[4]:
        _analysis(cfg)
