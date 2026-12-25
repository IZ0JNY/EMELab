# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""☀️ Sun/Moon Noise tab: a noise radiometer on the 144 MHz IF of the transverters, from an SDRplay RSP1A in
SDRconnect (WebSocket API), with the measurement options of a Continuum receiver (bandwidth, offset, FFT size and
window, integral/median method, spur filter, notches, integration, smoothing).

Y = level on the source − level on cold sky (both averaged in linear power over a window of seconds), compared with
the Y expected for the setup in use; the readings go to ➕ Nuova misura like the other Y methods. A linearity check
with a step attenuator is included. EMELab never changes the SDR gain; the dish moves only from the 🎯 box
(emelab/ui_recenter.py), through the dish offsets and only when Ivan presses its buttons."""
from __future__ import annotations

import html
import json
import os
import time
import math
from datetime import datetime, timezone

import numpy as np
import streamlit as _st

from emelab import active, i18n, sdrconnect as sc
from emelab import settings as openems_local

st = i18n.wrap(_st)
S = _st.session_state
OK, WARN, BAD, OFF = "#2f9e44", "#f08c00", "#e03131", "#868e96"
ASSUMED_COLOR = "#e8590c"
SOURCES = {"sun": "☀️ Sole", "moon": "🌙 Luna", "ground": "⛰️ Terra"}
MODES = {"sun": "☀️ Sun Noise", "moon": "🌙 Moon Noise", "ground": "⛰️ GND Noise", "cold_sky": "❄️ Cold Sky"}
METHOD_TXT = {"continuum": "Continuum (integrale della potenza)", "median": "Mediana dei bin (robusta)",
              "min": "25 % dei bin più bassi (molto robusta)"}
WINDOW_TXT = {"blackmanharris": "Blackman-Harris", "hann": "Hann", "hamming": "Hamming", "flattop": "Flat-top",
              "rect": "Rettangolare"}
FFT_N = [1024, 2048, 4096, 8192, 16384, 32768]


def _frag(run_every):
    f = getattr(_st, "fragment", None)
    return f(run_every=run_every) if f else (lambda fn: fn)


def load_cfg() -> dict:
    d = dict(openems_local.load_settings().get("noise") or {})
    if os.environ.get("EMELAB_DEMO") == "1":      # simulated samples: tests and previews only
        d.setdefault("source", "demo")
    else:                                          # Ivan: no DEMO in EMELab
        d["source"] = "sdrconnect"
    d.setdefault("host", "127.0.0.1")
    d.setdefault("port", sc.DEFAULT_PORT)
    d.setdefault("win_s", 20)
    d["params"] = sc.Params.from_dict(d.get("params")).to_dict()
    return d


def save_cfg(cfg: dict):
    openems_local.save_settings(noise=cfg)


def _notches_txt(n) -> str:
    return "; ".join(f"{a / 1e3:g}:{b / 1e3:g}" for a, b in n)


def parse_notches(txt: str) -> list[tuple[float, float]]:
    """«150:10; -320:5» (kHz from the centre : width kHz) → [(150000, 10000), (-320000, 5000)]."""
    out = []
    for part in (txt or "").replace(",", ";").split(";"):
        if ":" not in part:
            continue
        a, b = part.split(":", 1)
        try:
            c, w = float(a.strip()) * 1e3, float(b.strip()) * 1e3
        except ValueError:
            continue
        if w > 0:
            out.append((c, w))
    return out


def tab(D):
    cfg = load_cfg()
    if not sc.START_BW_DONE:                         # every start: the measurement band begins 100 kHz wide (Ivan, 1/12)
        cfg["params"]["bw_hz"] = sc.START_BW_HZ
        save_cfg(cfg)
        sc.START_BW_DONE = True
    st.markdown("### ☀️🌙 " + i18n.tr("Rumore di Sole e Luna dall'IF a 144 MHz"))
    # first what is measured (state, spectrum/waterfall, readings), then the setup at the bottom (Ivan, 1/12)
    rad = sc.radiometer(cfg["host"], int(cfg["port"]), sc.Params.from_dict(cfg["params"]), cfg["source"] == "demo")
    _limit_to_if(D, rad)
    # what is measured now (Ivan, 18/12): Sun noise, Moon noise or ground noise; the tab shows what belongs to it
    S.setdefault("nz_kind", "sun")
    kind = st.radio("Cosa misuri", list(MODES), format_func=lambda k: i18n.tr(MODES[k]), key="nz_kind",
                    horizontal=True, label_visibility="collapsed")
    _live(D, cfg)
    if cfg["source"] == "sdrconnect":
        _others(cfg)
    _fast_chart(D, rad)
    _live_measure(D, cfg)
    from emelab import ui_noise_views as views
    if kind in ("sun", "moon"):
        from emelab import nav
        nav.button("dish", key="nz_go_dish")                 # centring on the noise is there now (Ivan, 22/12)
    if kind == "sun":
        views.sun_images()
    if kind == "moon":
        _thermal_box(D)
    if kind == "ground":
        views.ground(D)
    if kind == "cold_sky":
        views.cold_sky(D)
    if kind in ("sun", "ground"):
        qe_box(D)
    S["qe_shown"] = kind in ("sun", "ground")
    _log_box(D, kind)
    st.divider()
    st.caption("RSP1A in SDRconnect sull'uscita IF del transverter (con splitter e protezione TX). AGC spento e "
               "guadagno fisso si impostano in SDRconnect: EMELab legge solo i campioni IQ e non muove mai la parabola.")
    _install_box()
    _connection(cfg)
    _params(D, cfg)
    # the boxes are below the readings now: apply what was just changed in them without waiting for a rerun
    sc.radiometer(cfg["host"], int(cfg["port"]), sc.Params.from_dict(cfg["params"]), cfg["source"] == "demo")


def _limit_to_if(D, rad):
    """fit_to_if, with what is wrong or about to change said in the page."""
    fit_to_if(D, rad)
    if not rad.allowed():
        if rad.if_band and rad.props.get("device_center_frequency"):
            st.error(i18n.tr("SDRconnect non riceve l'IF del transverter: metti SDRconnect su") +
                     f" {(rad.if_band[0] + rad.if_band[1]) / 2e6:.3f} MHz")
        return
    try:
        fc = float(rad.props.get("device_center_frequency") or 0)
    except (TypeError, ValueError):
        fc = 0.0
    mid = (rad.if_band[0] + rad.if_band[1]) / 2 if rad.if_band else None
    if mid and fc and abs(fc - mid) > 50e3:
        st.caption("ℹ️ " + i18n.tr("Spettro limitato all'IF del transverter") +
                   f" ({rad.if_band[0] / 1e6:.0f}–{rad.if_band[1] / 1e6:.0f} MHz). " +
                   (i18n.tr("Centro SDRconnect su") + f" {mid / 1e6:.3f} MHz…" if not rad.demo else ""))


def fit_to_if(D, rad):
    """The measurement band may only lie in the received span AND in the transverter's IF (144–146 MHz): the
    reader gets the IF band of the setup in use, and a band left outside is moved inside (and saved)."""
    from emelab import transverters
    trv = None
    try:
        setup = active.setup(D)
        trvs = openems_local.load_settings().get("radio_trvs") or transverters.DEFAULT_TRANSVERTERS
        trv = transverter_for(float(setup["band_ghz"]) if setup else None, trvs)
    except Exception:
        pass
    rad.if_band = ((float(trv["if_mhz"]) * 1e6, (float(trv["if_mhz"]) + transverters.IF_SPAN_MHZ) * 1e6)
                   if trv and trv.get("if_mhz") else None)
    if rad.if_band and not rad.demo:
        rad.want_fc = (rad.if_band[0] + rad.if_band[1]) / 2       # SDRconnect is centred there by the reader
    a = rad.allowed()
    if not a:
        return
    p = rad.params
    off, bw = sc.fit_band(p.offset_hz, p.bw_hz, rad.fs, *a)
    if abs(off - p.offset_hz) > 1 or abs(bw - p.bw_hz) > 1:
        sc.apply_from_page({"off": off, "bw": bw})


def _fast_chart(D, rad):
    """Power, spectrum and waterfall drawn in the browser, ~10 updates per second (not by Streamlit reruns)."""
    import streamlit.components.v1 as components
    from emelab import noise_live
    r = _rf_now(D, rad) or {}
    lbl = " · ".join(x for x in (r.get("name"), r.get("model")) if x)
    components.html(noise_live.html(sc.live().port, r.get("lo_hz", 0), lbl), height=560)


# ---------------------------------------------------------------- connection and parameters
def _install_box():
    """Is SDRconnect installed on this PC, which version, and is there a newer one on sdrplay.com?"""
    if "nz_inst" not in S:
        S["nz_inst"] = sc.installed()
        S["nz_latest"] = sc.latest_version()
    inst, latest = S["nz_inst"], S["nz_latest"]
    st.button("🔄 " + i18n.tr("Ricontrolla SDRconnect"), key="nz_recheck", on_click=lambda: S.pop("nz_inst", None),
              help=i18n.tr("Dopo averlo installato o aggiornato."))
    if not inst:
        st.warning(i18n.tr("SDRconnect non risulta installato su questo PC.") + " " +
                   i18n.tr("Scaricalo da sdrplay.com (contiene anche i driver dell'RSP1A), installalo e riapri questa scheda.") +
                   (f" {i18n.tr('Versione attuale')}: {latest}." if latest else ""))
        st.link_button("⬇️ " + i18n.tr("Scarica SDRconnect"), sc.SDRCONNECT_DOWNLOAD)
        return
    ver = inst.get("version") or "?"
    if sc.newer_available(inst.get("version"), latest):
        c = st.columns([4, 1])
        c[0].info(f"🆕 SDRconnect {latest} " + i18n.tr("disponibile") + f" ({i18n.tr('installato')}: {ver}).")
        c[1].link_button("⬇️ " + i18n.tr("Scarica SDRconnect"), sc.SDRCONNECT_DOWNLOAD)
    else:
        if inst.get("exe") and os.name == "nt":
            st.button("▶ " + i18n.tr("Apri SDRconnect"), key="nz_open_sdrc", on_click=lambda: os.startfile(inst["exe"]))
        st.caption(f"✅ SDRconnect {ver} " + i18n.tr("installato") +
                   (f" · {i18n.tr('ultima versione')} {latest}" if latest else "") +
                   (f" · {inst['folder']}" if inst.get("folder") else "") +
                   f" · [⬇️ {i18n.tr('Scarica SDRconnect')}]({sc.SDRCONNECT_DOWNLOAD})")   # download link (Ivan, 1/12)


def _connection(cfg):
    rad = sc.current()
    with st.expander(i18n.tr("Collegamento"), icon=":material/usb:", expanded=not (rad and rad.connected)):
        c = st.columns([1.3, 1.5, 0.8, 1])
        if os.environ.get("EMELAB_DEMO") == "1":
            src = c[0].radio("Sorgente dei campioni", ["sdrconnect", "demo"], index=0 if cfg["source"] == "sdrconnect" else 1,
                             format_func=lambda k: {"sdrconnect": "SDRconnect (RSP1A)", "demo": "DEMO (simulata)"}[k],
                             key="nz_src")
        else:
            src = "sdrconnect"
            c[0].markdown("**" + i18n.tr("Sorgente dei campioni") + "**  \nSDRconnect (RSP1A)")
        host = c[1].text_input("Indirizzo di SDRconnect", cfg["host"], key="nz_host")
        port = c[2].number_input("Porta WebSocket", 1, 65535, int(cfg["port"]), key="nz_port",
                                 help="La porta del server WebSocket di SDRconnect: controllala nelle sue impostazioni.")
        win = c[3].number_input("Finestra di lettura (s)", 2, 120, int(cfg["win_s"]), key="nz_win",
                                help="Secondi integrati dopo che premi ❄️ cielo freddo o la sorgente.")
        new = dict(cfg, source=src, host=host.strip() or "127.0.0.1", port=int(port), win_s=int(win))
        if new != cfg:
            cfg.update(new)
            save_cfg(cfg)


def _close_others_cb(pids):
    n = sum(sc.close_process(p) for p in pids)
    S["nz_closed"] = n
    S.pop("nz_others_t", None)


@_frag(5)
def _others(cfg):
    """Other programs connected to SDRconnect: at start and every 15 s while no IQ arrives (a forgotten EMELab can
    keep the IQ stream for itself). EMELab's own Python can be closed with one click; anything else is only named."""
    rad = sc.current()
    now = time.monotonic()
    due = S.get("nz_others_t") is None or (rad is not None and rad.frames == 0 and now - S["nz_others_t"] > 15)
    if due:
        S["nz_others"] = sc.other_clients(int(cfg["port"]))
        S["nz_others_t"] = now
    if S.get("nz_closed"):
        st.success(i18n.tr("Chiusi") + f" {S.pop('nz_closed')} " + i18n.tr("EMELab rimasti aperti. Se l'IQ non riparte, chiudi e riapri SDRconnect."))
    others = S.get("nz_others") or []
    if not others:
        return
    mine = [o for o in others if sc.is_emelab_process(o["name"])]
    names = ", ".join(f"{o['name']} (PID {o['pid']})" for o in others)
    st.warning(i18n.tr("Altri programmi sono collegati a SDRconnect e possono tenersi lo stream IQ:") + " " + names)
    if mine:
        st.button(i18n.tr("Chiudi gli altri EMELab collegati") + f" ({len(mine)})", key="nz_close_others",
                  on_click=_close_others_cb, args=([o["pid"] for o in mine],),
                  help=i18n.tr("Chiude solo i programmi Python di EMELab collegati a SDRconnect; SDRconnect e gli altri programmi non vengono toccati."))


def _params(D, cfg):
    if S.get("nz_pver") != sc.PARAMS_VER:           # band or notch changed on the spectrum: widgets follow
        for k in ("nz_bw", "nz_off", "nz_rfc", "nz_notch"):
            S.pop(k, None)
        S["nz_pver"] = sc.PARAMS_VER
        cfg["params"] = load_cfg()["params"]
    p = sc.Params.from_dict(cfg["params"])
    rad = sc.current()
    fs = rad.fs if rad else p.sample_rate
    rf = _rf_now(D, rad) if rad else None
    try:
        fc = float(rad.props.get("device_center_frequency") or 0) if rad else 0.0
    except (TypeError, ValueError):
        fc = 0.0
    with st.expander(i18n.tr("⚙️ Parametri di misura (come il modo Continuum)")):
        with st.popover("ℹ️ " + i18n.tr("Info: parametri, finestre e metodi")):
            from pathlib import Path
            st.markdown((Path(__file__).resolve().parent /
                         f"noise_info_{'it' if i18n.get_lang() == 'it' else 'en'}.md").read_text(encoding="utf-8"))
        c = st.columns(4)
        opts = sc.bw_steps_khz(fs * 0.9 / 1e3, p.bw_hz / 1e3)   # round 1-2-5 steps, plus the width set on the spectrum
        cur = sc.round_bw(p.bw_hz) / 1e3
        bw = c[0].selectbox("Larghezza di banda di misura (kHz)", opts, index=opts.index(cur) if cur in opts else 0,
                            format_func=lambda v: f"{v:g}", key="nz_bw",
                            help="Più larga = lettura più stabile. Tienila lontana da portanti e segnali.")
        if rf and fc:
            lo = rf["lo_hz"]
            al = (rad.allowed() if rad else None) or (-fs / 2, fs / 2)
            rmin, rmax = (fc + al[0] + lo) / 1e6, (fc + al[1] + lo) / 1e6
            rfc = c[1].number_input("Centro della banda (MHz RF)", rmin, rmax,
                                    min(max((fc + p.offset_hz + lo) / 1e6, rmin), rmax), 0.01, format="%.4f", key="nz_rfc",
                                    help="Scegli la zona senza disturbi del giorno; puoi anche trascinare sullo spettro.")
            off = (rfc * 1e6 - fc - lo) / 1e3
        else:
            off = c[1].number_input("Centro della banda rispetto al centro (kHz)", -fs / 2e3, fs / 2e3, p.offset_hz / 1e3,
                                    10.0, key="nz_off")
        integ = c[2].number_input("Tempo di integrazione (s)", 0.1, 60.0, p.integ_s, 0.1, key="nz_integ")
        smooth = c[3].number_input("Media mobile (letture)", 1, 120, p.smooth_n, key="nz_smooth",
                                   help="Solo per il grafico e il valore istantaneo: Y usa sempre le letture grezze.")
        c = st.columns(4)
        method = c[0].selectbox("Metodo", list(sc.METHODS), index=sc.METHODS.index(p.method),
                                format_func=lambda k: i18n.tr(METHOD_TXT[k]), key="nz_method")
        win = c[1].selectbox("Finestra FFT", list(sc.WINDOWS), index=sc.WINDOWS.index(p.window),
                             format_func=lambda k: i18n.tr(WINDOW_TXT[k]), key="nz_window",
                             help="Blackman-Harris: lobi laterali a −92 dB, le spurie restano strette e il filtro le toglie meglio.")
        nfft = c[2].selectbox("Punti FFT", FFT_N, index=FFT_N.index(p.fft_n) if p.fft_n in FFT_N else 2, key="nz_fft")
        dc = c[3].number_input("Esclusione attorno a 0 Hz (kHz)", 0.0, 200.0, p.dc_hz / 1e3, 1.0, key="nz_dc",
                               help="Il residuo di DC dell'SDR non è rumore del cielo.")
        c = st.columns([1, 1, 1.6, 1])
        spur = c[0].toggle("Filtro spurie", p.spur_filter, key="nz_spur",
                           help="Toglie i bin sopra la mediana della banda: birdie, portanti, il segnale EME stesso.")
        spur_db = c[1].number_input("Soglia spurie (dB sopra la mediana)", 1.0, 20.0, p.spur_db, 0.5, key="nz_spur_db",
                                    disabled=not spur)
        notch = c[2].text_input("Notch fissi (kHz dal centro : larghezza kHz; …)", _notches_txt(p.notches), key="nz_notch",
                                help="es. 150:10; -320:5. Clic destro su una spuria nello spettro per aggiungerne uno.")
        target = c[3].number_input("Precisione voluta su Y (dB)", 0.01, 2.0, p.target_db, 0.01, key="nz_target",
                                   help="Stabilità e incertezza delle letture sono giudicate rispetto a questo valore.")
        q = sc.Params.from_dict(dict(p.to_dict(), target_db=target, bw_hz=bw * 1e3, offset_hz=off * 1e3, integ_s=integ, smooth_n=smooth,
                                     method=method, window=win, fft_n=nfft, dc_hz=dc * 1e3, spur_filter=spur,
                                     spur_db=spur_db, notches=parse_notches(notch)))
        rbw = fs / q.fft_n
        st.caption(f"{i18n.tr('Campionamento')} {fs / 1e6:g} MHz · RBW {rbw:,.0f} Hz · "
                   f"{i18n.tr('rumore teorico di una lettura')} σ ≈ {sc.sigma_db(q.bw_hz, q.integ_s):.4f} dB "
                   f"(4.34/√(B·τ)) · " + i18n.tr("media sempre in potenza lineare, mai in dB"))
        if q.to_dict() != cfg["params"]:
            cfg["params"] = q.to_dict()
            save_cfg(cfg)


# ---------------------------------------------------------------- IF → RF with the transverter of the setup in use
def transverter_for(f_ghz: float | None, trvs: list[dict]) -> dict | None:
    """The transverter (list in the 🏠 Stazione tab) of the band of the setup in use: the one whose RF is nearest, within 10 %."""
    if not f_ghz:
        return None
    on = [t for t in trvs if t.get("on", True) and t.get("rf_mhz")]
    if not on:
        return None
    t = min(on, key=lambda t: abs(float(t["rf_mhz"]) - f_ghz * 1000))
    return t if abs(float(t["rf_mhz"]) - f_ghz * 1000) <= 0.1 * f_ghz * 1000 else None


def rf_info(if_center_hz, p: sc.Params, trv: dict | None) -> dict | None:
    """RF frequencies of the measurement band: IF centre + offset ± bw/2, plus the transverter LO (RF − IF)."""
    if not trv or not if_center_hz:
        return None
    from emelab import transverters
    lo = transverters.lo_hz(trv)
    if_c = float(if_center_hz) + p.offset_hz
    if_lo, if_hi = float(trv["if_mhz"]) * 1e6, (float(trv["if_mhz"]) + transverters.IF_SPAN_MHZ) * 1e6
    return {"name": trv.get("name"), "model": trv.get("model", ""), "lo_hz": lo, "if_hz": if_c, "rf_hz": if_c + lo,
            "rf_lo_hz": if_c + lo - p.bw_hz / 2, "rf_hi_hz": if_c + lo + p.bw_hz / 2,
            "in_if_band": if_lo - p.bw_hz / 2 <= if_c <= if_hi + p.bw_hz / 2}


def _rf_now(D, rad) -> dict | None:
    from emelab import transverters
    try:
        setup = active.setup(D)
        trvs = openems_local.load_settings().get("radio_trvs") or transverters.DEFAULT_TRANSVERTERS
        return rf_info(rad.props.get("device_center_frequency"), rad.params,
                       transverter_for(float(setup["band_ghz"]) if setup else None, trvs))
    except Exception:
        return None


def _rf_box(D, rad) -> str:
    r = _rf_now(D, rad)
    if not r:
        return ""
    from emelab import stations
    band = stations.band_label(stations.band_of(r["rf_hz"] / 1e6)) if stations.band_of(r["rf_hz"] / 1e6) else (r["name"] or "")
    warn = "" if r["in_if_band"] else (f" <b style='color:{BAD}'>" + html.escape(
        i18n.tr("IF fuori dalla banda del transverter")) + "</b>")
    return (f"<div style='font-size:1.6rem;font-weight:700;margin:2px 0 6px'>📡 {r['rf_hz'] / 1e6:,.3f} MHz "
            f"<span style='font-size:0.95rem;font-weight:500;opacity:.8'>{html.escape(band)} · "
            f"{r['rf_lo_hz'] / 1e6:,.3f} – {r['rf_hi_hz'] / 1e6:,.3f} MHz · IF {r['if_hz'] / 1e6:,.3f} MHz + LO "
            f"{r['lo_hz'] / 1e6:,.3f} MHz · {html.escape(r['model'])}</span>{warn}</div>").replace(",", ".")


# ---------------------------------------------------------------- live
def _status(rad) -> str:
    if rad is None:
        return ""
    pr = rad.props
    ov = str(pr.get("overload", "")).lower() == "true"
    if not rad.connected:
        color, txt = BAD, i18n.tr("non collegato") + (f": {i18n.tr(rad.error)}" if rad.error else "") + " · " + i18n.tr("riprovo ogni 2 s")
    elif ov:
        color, txt = BAD, i18n.tr("SOVRACCARICO: abbassa il guadagno in SDRconnect, la misura non è valida")
    elif rad.frames == 0 and rad.iq_asks < 2:
        color, txt = OK, i18n.tr("radiometro in avvio: aspetto i campioni da SDRconnect…")
    elif rad.frames == 0:
        color, txt = WARN, i18n.tr("collegato ma nessun campione IQ: in SDRconnect avvia la ricezione")
        if rad.iq_asks:
            bt = ", ".join(f"{k}×{v}" for k, v in sorted(rad.bin_types.items())) or "0"
            txt += (f" · {i18n.tr('stream IQ richiesto di nuovo')} ×{rad.iq_asks} · {i18n.tr('messaggi')} {rad.texts}"
                    f" · {i18n.tr('blocchi binari')} {bt} · {i18n.tr('SDRconnect non concede lo stream IQ: chiudi gli altri EMELab, chiudi e riapri SDRconnect')}")
    else:
        color, txt = OK, i18n.tr("campioni IQ in arrivo")
    info = []
    if pr.get("selected_device_name"):
        info.append(html.escape(str(pr["selected_device_name"])))
    if pr.get("device_center_frequency"):
        try:
            info.append(f"{float(pr['device_center_frequency']) / 1e6:.3f} MHz")
        except (TypeError, ValueError):
            pass
    if str(pr.get("lna_state") if pr.get("lna_state") is not None else "").strip():
        info.append(f"LNA state {html.escape(str(pr['lna_state']))}")
    if rad.gain_changes:
        info.append(f"<b style='color:{BAD}'>{i18n.tr('guadagno cambiato')} ×{rad.gain_changes}</b>")
    if rad.overloads:
        info.append(f"<b style='color:{BAD}'>{i18n.tr('sovraccarichi')} ×{rad.overloads}</b>")
    demo = (f"<div style='color:{ASSUMED_COLOR};font-weight:600'>⚠️ "
            + html.escape(i18n.tr("DEMO: dati simulati, non sono misure vere")) + "</div>") if rad.demo else ""
    return (f"<div style='border:2px solid {color};border-radius:10px;padding:6px 12px;margin-bottom:6px'>"
            f"<b style='color:{color}'>● {html.escape(txt)}</b>"
            f"<div style='font-size:0.85rem;opacity:.85'>{' · '.join(info)}</div>{demo}</div>")


@_frag(1)
def _live(D, cfg):
    rad = sc.current()
    if rad is None:
        return
    c = st.columns([3.2, 1], vertical_alignment="center")     # the band is chosen by hand (Ivan, 1/12: no proposal)
    c[0].markdown(_status(rad), unsafe_allow_html=True)
    c[1].button("🧹 " + i18n.tr("Togli i notch"), key="nz_clear_notch", width="stretch",
                on_click=lambda: sc.apply_from_page({"clear_notches": "1"}), disabled=not rad.params.notches)
    st.markdown(_rf_box(D, rad), unsafe_allow_html=True)
    if not rad.demo and rad.connected and rad.frames == 0 and rad.iq_asks >= 2:
        with st.expander(i18n.tr("Diagnostica SDRconnect (mandala a Claude)"), expanded=True):
            st.code("events " + json.dumps(rad.events) + "\nbinary " + json.dumps(rad.bin_types)
                    + "\nprops " + json.dumps({k: rad.props.get(k) for k in sc.WATCH}) + "\n"
                    + "\n".join(rad.last_texts), language=None)
    c = st.columns(2)
    w = rad.window(cfg["win_s"])
    c[0].metric(f"Media ultimi {cfg['win_s']} s", f"{w['db']:.3f} dBFS" if w else "—",
                help=f"σ {w['sd']:.4f} dB · n {w['n']}" if w else None)
    p = rad.params
    c[1].metric("σ misurato / teorico", f"{w['sd']:.4f} / {sc.sigma_db(p.bw_hz, p.integ_s):.4f} dB" if w else "—",
                help="Se il misurato è molto più grande del teorico, il guadagno deriva o c'è QRM nella banda.")


@_frag(1)
def _live_measure(D, cfg):
    rad = sc.current()
    if rad is None:
        return
    _measure(D, cfg, rad, rad.window(cfg["win_s"]))


# ---------------------------------------------------------------- Y
def _capture(which):
    """Starts a guided reading: the next N seconds are integrated (the dish is already on cold sky / the source)."""
    rad = sc.current()
    if rad is None:
        S["nz_msg"] = i18n.tr("Nessuna lettura ancora")
        return
    S["nz_run"] = {"which": which, "t0": datetime.now(timezone.utc), "dur": float(load_cfg()["win_s"]),
                   "kind": S.get("nz_kind", "sun"), "ov0": rad.overloads, "g0": rad.gain_changes}
    S.pop("nz_msg", None)


def _finish(stop_early: bool = False):
    run, rad = S.get("nz_run"), sc.current()
    if not run or rad is None:
        S.pop("nz_run", None)
        return
    w = rad.between(run["t0"])
    S.pop("nz_run", None)
    if not w:
        S["nz_msg"] = i18n.tr("Nessuna lettura ancora")
        return
    S[run["which"]] = dict(w, kind=run["kind"], overload=rad.overloads > run["ov0"],
                           gain_changes=rad.gain_changes - run["g0"], params=rad.params.to_dict())
    keep_y(run["kind"])


def keep_y(kind: str) -> None:
    """The last Y of each source (Earth, Sun, Moon) against the cold sky, for the 🧮 QE/SQE calculator."""
    res = y_of(S.get("nz_cold"), S.get("nz_hot"))
    if res and (S.get("nz_hot") or {}).get("kind") == kind:
        S["nz_y_" + kind] = dict(res, t=datetime.now(timezone.utc).isoformat())


def _run_box(rad):
    """Progress of the guided reading, with the running mean ± uncertainty."""
    run = S.get("nz_run")
    if not run:
        return
    el = (datetime.now(timezone.utc) - run["t0"]).total_seconds()
    if el >= run["dur"]:
        _finish()
        _st.rerun()                                  # the whole page: the 🧮 QE/SQE calculator takes the new Y
    w = rad.between(run["t0"])
    name = {"nz_cold": "❄️ Cielo freddo", "nz_hot": SOURCES.get(run["kind"], ""), "nz_lin_a": "① Senza attenuatore",
            "nz_lin_b": "② Con attenuatore"}.get(run["which"], "")
    txt = f"{i18n.tr(name)} · {el:.0f} / {run['dur']:.0f} s"
    if w:
        txt += f" · {w['db']:.3f} dBFS ± {w['sem']:.3f}"
    c = st.columns([5, 1])
    c[0].progress(min(1.0, el / run["dur"]), text=txt)
    c[1].button("⏹ " + i18n.tr("Ferma qui"), key="nz_stop", on_click=_finish, args=(True,))


def y_of(cold: dict | None, hot: dict | None) -> dict | None:
    if not cold or not hot:
        return None
    return {"y_db": round(hot["db"] - cold["db"], 3), "y_err": round(math.hypot(cold["sem"], hot["sem"]), 4)}


def _air_assumed() -> bool:
    from emelab.ui_moon import _weather_now
    return _weather_now() is None


def _expected(D, kind, with_el: bool = False):
    """Y expected now for the setup in use (None when it cannot be computed or the source is below the horizon)."""
    from emelab import analysis
    from emelab.ui_moon import _weather_now              # as in the Moon tab: the forecast of now, or the standard air
    stn, setup = D.station(), active.setup(D)
    y = el = None
    if kind in ("sun", "moon") and setup and stn.get("lat") and setup.get("D_m"):
        try:
            c = analysis.snapshot(stn, setup, datetime.now(timezone.utc), _weather_now(),
                                  openems_local.load_settings().get("emelab_flux"))
            el = c[kind]["el_radio"]
            y = c[kind]["y_db"] if c[kind]["y_db"] == c[kind]["y_db"] and el > 0 else None
        except Exception:
            pass
    return (y, el) if with_el else y


def unsteady(w: dict | None, p: sc.Params) -> str | None:
    """Why a reading is not good enough for the precision wanted on Y (None when it is): the level drifted between the
    first and the second half (dish still moving, source leaving the beam, gain change), or the uncertainty of the mean
    is too large (QRM, too short a reading). The fluctuations themselves are normal and are not judged."""
    if not w or w["n"] < 4:
        return "corta" if w else None
    if abs(w.get("drift", 0.0)) > p.target_db / 2:
        return "deriva"
    if 2 * w["sem"] > p.target_db / 2:
        return "incerta"
    return None


LAST_FILE = "noise_last.json"


def save_last(kind: str, res: dict, cold: dict, hot: dict, setup_id=None) -> dict:
    """The last Y measured, in EMELab's settings folder: ➕ Nuova misura takes it (also from the separate test app)."""
    import json
    rec = {"t": datetime.now(timezone.utc).isoformat(), "kind": kind, "y_db": res["y_db"], "y_err": res["y_err"],
           "setup_id": setup_id,
           "cold": {"db": cold["db"], "sd": cold["sd"], "n": cold["n"], "utc": cold["to"].isoformat()},
           "hot": {"db": hot["db"], "sd": hot["sd"], "n": hot["n"], "utc": hot["to"].isoformat()}}
    try:
        (openems_local.config_dir() / LAST_FILE).write_text(json.dumps(rec), encoding="utf-8")
    except OSError:
        pass
    return rec


def load_last(max_age_s: float = 3600) -> dict | None:
    import json
    try:
        rec = json.loads((openems_local.config_dir() / LAST_FILE).read_text(encoding="utf-8"))
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(rec["t"])).total_seconds()
        return rec if age <= max_age_s else None
    except (OSError, ValueError, KeyError):
        return None


def fill_new(ss, rec: dict) -> None:
    """Puts a Sun/Moon Noise result in the ➕ Nuova misura form (session state keys of ui._new)."""
    from emelab import autofill
    c, h = rec["cold"], rec["hot"]
    tc, th = datetime.fromisoformat(c["utc"]), datetime.fromisoformat(h["utc"])
    ss["em_y_cold"] = dict(autofill.capture(c["db"], tc, source="Sun/Moon Noise"), sd=c["sd"], n=c["n"])
    ss["em_y_hot"] = dict(autofill.capture(h["db"], th, source="Sun/Moon Noise"), sd=h["sd"], n=h["n"], kind=rec["kind"])
    ss["em_n_kind"] = rec["kind"]
    if -5.0 <= rec["y_db"] <= 40.0:
        ss["em_n_y"] = rec["y_db"]
    if rec.get("setup_id") is not None:
        ss["em_n_setup"] = rec["setup_id"]
    ss["em_n_date"], ss["em_n_time"] = th.date(), th.time().replace(second=0, microsecond=0)
    ss["em_noise_applied"] = rec["t"]


def _to_new_cb(D, kind, res):
    from emelab import nav
    setup = active.setup(D)
    rec = save_last(kind, res, S["nz_cold"], S["nz_hot"], setup.get("id") if setup else None)
    fill_new(S, rec)
    S["em_noise_msg"] = rec
    if nav.label("new"):
        nav.goto("new")
    else:                                          # the test app has no ➕ Nuova misura: EMELab takes it from the file
        S["nz_sent"] = rec["t"]


def _thermal_box(D):
    """🌡️ heat map of the Moon (moon_thermal) under 🌙 Moon Noise."""
    from emelab import ui_moon, ui_moon_thermal
    stn = D.station()
    if not stn.get("lat"):
        return
    with st.container(border=True):
        ui_moon_thermal.box(D, float(stn["lat"]), float(stn["lon"]), float(stn.get("height_m") or 0.0),
                            ui_moon._setups_by_band(D), active.band(D))


def _log_box(D, kind: str):
    """The last measurements of this kind saved with «📝 Compila ➕ Nuova misura» (EMELab's measurement log)."""
    from emelab import stations
    rows = D.measurements(kind=kind)[-8:][::-1]
    with st.expander("📒 " + i18n.tr("Registro") + f" · {i18n.tr(MODES[kind])} ({len(D.measurements(kind=kind))})",
                     expanded=bool(rows)):
        if not rows:
            st.caption(i18n.tr("Nessuna misura salvata ancora: dopo una lettura premi «📝 Compila ➕ Nuova misura» e "
                               "salvala, finisce qui e nel 📒 Diario misure."))
            return
        import pandas as pd
        df = pd.DataFrame([{"UTC": (r.get("utc") or "")[:16].replace("T", " "),
                            i18n.tr("Banda"): stations.band_label(r.get("band_ghz")) if r.get("band_ghz") else "—",
                            **({i18n.tr("Livello"): f"{r['value']:.3f} {r.get('unit') or ''}" if r.get("value") is not None
                                else "—"} if kind == "cold_sky" else {"Y (dB)": r.get("y_db")}),
                            "EL": r.get("el_read"), i18n.tr("Note"): r.get("notes") or ""}
                           for r in rows])
        st.dataframe(df, hide_index=True, width="stretch")


def _to_new_cold_cb(D, cold):
    """❄️ Cold Sky: the reference level goes to ➕ Nuova misura (kind cold_sky, value in dBFS)."""
    from emelab import autofill, nav
    setup = active.setup(D)
    tc = cold["to"]
    S["em_y_cold"] = dict(autofill.capture(cold["db"], tc, source="Sun/Moon Noise"), sd=cold["sd"], n=cold["n"])
    S["em_n_kind"] = "cold_sky"
    S["em_n_val"], S["em_n_unit"] = round(float(cold["db"]), 3), "dBFS"
    if setup and setup.get("id") is not None:
        S["em_n_setup"] = setup["id"]
    S["em_n_date"], S["em_n_time"] = tc.date(), tc.time().replace(second=0, microsecond=0)
    if nav.label("new"):
        nav.goto("new")
    else:
        S["nz_sent"] = tc.isoformat()


def _measure_cold(D, rad):
    """❄️ Cold Sky: the reference level alone (dish on cold sky, away from Sun, Moon and ground)."""
    st.markdown("#### " + i18n.tr("❄️ Cielo freddo (riferimento)"))
    st.caption("Parabola su cielo freddo, lontano da Sole, Luna, Via Lattea e orizzonte. Quando è ferma premi: la scheda "
               "integra i secondi successivi. È il livello di riferimento di tutte le misure Y.")
    c = st.columns([1, 3])
    busy = bool(S.get("nz_run"))
    c[0].button("❄️ Cielo freddo", key="nz_cold_btn", on_click=_capture, args=("nz_cold",), width="stretch", disabled=busy)
    _run_box(rad)
    if S.get("nz_msg"):
        st.warning(S["nz_msg"])
    cold = S.get("nz_cold")
    m = st.columns(3)
    m[0].metric("Cielo freddo", f"{cold['db']:.3f} dBFS" if cold else "—",
                help=f"{cold['to']:%H:%M:%S} UTC · σ {cold['sd']:.4f} · n {cold['n']}" if cold else None)
    m[1].metric("Incertezza", f"± {cold['sem']:.3f} dB" if cold else "—")
    if cold and (cold["overload"] or cold["gain_changes"]):
        st.error("Durante la misura c'è stato un sovraccarico o il guadagno è cambiato: ripeti.")
    if cold:
        st.button("📝 " + i18n.tr("Compila ➕ Nuova misura"), key="nz_cold_new", on_click=_to_new_cold_cb,
                  args=(D, cold), type="primary")
        if S.get("nz_sent"):
            st.success(i18n.tr("Pronto: apri ➕ Nuova misura in EMELab, Y è già compilato."))
    _linearity(load_cfg())


def _measure(D, cfg, rad, w):
    if S.get("nz_kind") == "cold_sky":
        _measure_cold(D, rad)
        return
    st.markdown("#### " + i18n.tr("Y: cielo freddo e sorgente"))
    st.caption("Sequenza consigliata: sorgente → cielo freddo → sorgente, alla stessa elevazione e ad almeno 5 fasci in AZ "
               "(sposti tu la parabola dalla scheda 🎯 Tracking). Quando la parabola è ferma premi: la scheda integra i secondi "
               "successivi (finestra di lettura in «Collegamento»).")
    c = st.columns([1.2, 1, 1, 1.2])
    kind = S.get("nz_kind", "sun")
    c[0].markdown(f"**{i18n.tr('Sorgente')}**<br>{i18n.tr(SOURCES[kind])}", unsafe_allow_html=True)
    busy = bool(S.get("nz_run"))
    c[1].button("❄️ Cielo freddo", key="nz_cold_btn", on_click=_capture, args=("nz_cold",), width="stretch", disabled=busy)
    c[2].button(i18n.tr(SOURCES[kind]), key="nz_hot_btn", on_click=_capture, args=("nz_hot",), width="stretch",
                disabled=busy)
    if rad.demo:
        c[3].toggle("DEMO: sulla sorgente", key="nz_demo_on",
                    help="Simula il passaggio sulla sorgente con il Y atteso (o 10 dB).")
        exp = _expected(D, kind)
        rad.demo_hot_db = (exp if exp is not None else 10.0) if S.get("nz_demo_on") else 0.0
    _run_box(rad)
    if S.get("nz_msg"):
        st.warning(S["nz_msg"])
    cold, hot = S.get("nz_cold"), S.get("nz_hot")
    tgt = rad.params.target_db
    res = y_of(cold, hot)
    exp, el = _expected(D, kind, with_el=True)
    m = st.columns(4)
    m[0].metric("Cielo freddo", f"{cold['db']:.3f} dBFS" if cold else "—",
                help=f"{cold['to']:%H:%M:%S} UTC · σ {cold['sd']:.4f} · n {cold['n']}" if cold else None)
    m[1].metric("Sorgente", f"{hot['db']:.3f} dBFS" if hot else "—",
                help=f"{hot['to']:%H:%M:%S} UTC · σ {hot['sd']:.4f} · n {hot['n']}" if hot else None)
    ok = bool(res) and 2 * res["y_err"] <= tgt
    m[2].metric("Y misurato", (f"{res['y_db']:.2f} ± {res['y_err']:.2f} dB " + ("✅" if ok else "⚠️")) if res else "—",
                help=(f"{res['y_db']:+z.3f} ± {res['y_err']:.3f} dB · " if res else "") +
                i18n.tr("✅ = incertezza (2σ) entro la precisione voluta") + f" ({tgt:g} dB)")
    m[3].metric("Y atteso", f"{exp:.2f} dB" if exp is not None else "—",
                delta=f"{res['y_db'] - exp:+z.2f} dB" if (res and exp is not None) else None, delta_color="off",
                help="Dal modello di EMELab per la configurazione in uso, adesso (flusso solare della scheda Analisi).")
    if exp is not None and _air_assumed():
        from emelab import ui
        ui.assumed_air()
    if el is not None and el <= 0:
        st.caption(i18n.tr(SOURCES[kind]) + f" {i18n.tr('sotto l’orizzonte')} (EL {el:z.1f}°)")
    why_txt = {"deriva": "il livello è cambiato durante la lettura (parabola ancora in movimento, sorgente che esce "
                         "dal fascio o guadagno che deriva): ripeti con la parabola ferma.",
               "incerta": "incertezza troppo alta per la precisione voluta: allunga la finestra di lettura o allarga la "
                          "banda di misura.",
               "corta": "lettura troppo corta: allunga la finestra di lettura."}
    for r, name in ((cold, "❄️ Cielo freddo"), (hot, SOURCES[kind])):
        why = unsteady(r, sc.Params.from_dict(dict(r.get("params") or {}, target_db=tgt))) if r else None
        if why:
            st.warning(i18n.tr(name) + ": " + i18n.tr(why_txt[why]) +
                       f" (Δ {r.get('drift', 0):+z.3f} dB · ± {r['sem']:.3f} dB)")
    if (cold and (cold["overload"] or cold["gain_changes"])) or (hot and (hot["overload"] or hot["gain_changes"])):
        st.error("Durante la misura c'è stato un sovraccarico o il guadagno è cambiato: ripeti.")
    if res:
        st.button("📝 " + i18n.tr("Compila ➕ Nuova misura"), key="nz_to_new", on_click=_to_new_cb, args=(D, kind, res),
                  type="primary", help=i18n.tr("Y, letture, sorgente, configurazione e ora vanno nel modulo ➕ Nuova misura di EMELab."))
        if S.get("nz_sent"):
            st.success(i18n.tr("Pronto: apri ➕ Nuova misura in EMELab, Y è già compilato."))
    _linearity(cfg)


def _linearity(cfg):
    with st.expander(i18n.tr("📏 Verifica di linearità con l'attenuatore a scatti")):
        st.caption("Sul Sole (il livello più alto): leggi senza attenuatore, poi inserisci X dB nell'IF e leggi di nuovo. "
                   "La differenza deve essere X: se è minore, la catena comprime e Y sul Sole esce troppo basso. "
                   "Tieni almeno 10 dB di margine sopra il livello del Sole.")
        c = st.columns(4, vertical_alignment="bottom")
        att = c[0].number_input("Attenuazione inserita (dB)", 1.0, 30.0, 10.0, 1.0, key="nz_att")
        c[1].button("① Senza attenuatore", key="nz_lin_a_btn", on_click=_capture, args=("nz_lin_a",), width="stretch")
        c[2].button("② Con attenuatore", key="nz_lin_b_btn", on_click=_capture, args=("nz_lin_b",), width="stretch")
        a, b = S.get("nz_lin_a"), S.get("nz_lin_b")
        if a and b:
            d = a["db"] - b["db"]
            ok = abs(d - att) <= max(0.1, 0.02 * att)
            c[3].metric("Differenza letta", f"{d:.3f} dB", delta=f"{d - att:+z.3f} dB", delta_color="normal" if ok else "inverse")
            (st.success if ok else st.warning)(
                i18n.tr("Lineare") if ok else i18n.tr("Non lineare: abbassa il guadagno in SDRconnect o nel transverter e ripeti."))


# ---------------------------------------------------------------- 🧮 W7PUA QE / SQE calculator
def _qe_take(force: bool = False):
    """Puts the last Earth / Sun readings of this tab in the calculator (once per new reading, or when asked)."""
    for kind, key in (("ground", "qe_yeq"), ("sun", "qe_ysq")):
        r = S.get("nz_y_" + kind)
        if r and (force or S.get(key + "_from") != r["t"]):
            S[key] = round(float(r["y_db"]), 2)
            S[key + "_from"] = r["t"]


def _qe_defaults_cb(tq, te, sfu):
    S["qe_tq"], S["qe_te"], S["qe_sfu"] = round(tq, 1), te, round(sfu, 1)
    S["qe_start"] = {"qe_tq": S["qe_tq"], "qe_te": te, "qe_sfu": S["qe_sfu"]}


def qe_box(D):
    """W7PUA's QE (receiver from Earth − quiet sky) and SQE (+ gain from Sun − quiet sky) on the readings of this tab."""
    from emelab import analysis, qe_calc, stations
    setup = active.setup(D)
    f = float(setup["band_ghz"]) if setup and setup.get("band_ghz") else 10.368
    hp = None
    try:
        hp = analysis.hpbw_of(setup) if setup and setup.get("D_m") else None
    except Exception:
        pass
    el = None
    for k in ("sun", "moon"):
        y, e = _expected(D, k, with_el=True)
        if e is not None and e >= 10:            # lower, or below the horizon: TQ at 30°
            el = e
            break
    tq0 = qe_calc.tq_suggested(f, el)
    flux = float(openems_local.load_settings().get("emelab_flux") or 550.0)
    sfu0 = qe_calc.sfu_at(flux, f)
    # Streamlit forgets the fields while Moon or cold sky is shown: the values are kept apart and put back
    keep = S.setdefault("qe_keep", {})
    # what EMELab put in at the start: TQ follows the elevation, so later on its suggestion is another one
    start = S.setdefault("qe_start", {"qe_tq": round(tq0, 1), "qe_te": qe_calc.TE_DEFAULT, "qe_sfu": round(sfu0, 1)})
    for k, v in (*start.items(), ("qe_yeq", 0.0), ("qe_ysq", 0.0)):
        S[k] = S[k] if k in S and S.get("qe_shown") else keep.get(k, v)
    _qe_take()

    st.markdown("#### 🧮 " + i18n.tr("Calcolatore QE / SQE di W7PUA") + f" · {stations.band_label(f)}")
    st.caption("Dal rumore Terra − cielo freddo ricava la temperatura e la cifra di rumore del ricevitore; aggiungendo "
               "Sole − cielo freddo e il flusso solare ricava anche G/T e il guadagno dell'antenna (W7PUA, "
               "Microwave Update 2003). Le letture ⛰️ Terra e ☀️ Sole fatte qui sopra entrano da sole.")
    c = st.columns([1, 1, 1, 1, 1, 1.15], vertical_alignment="bottom")
    tq = c[0].number_input("TQ cielo freddo (K)", 3.0, 400.0, step=1.0, key="qe_tq",
                           help=i18n.tr("W7PUA: 30 K per partire; sopra 15 GHz aggiungi il vapore acqueo "
                                        "(a 24 GHz +60 K a 30° di elevazione, +30 K a 90°)."))
    te = c[1].number_input("TE Terra (K)", 50.0, 330.0, step=1.0, key="qe_te",
                           help=i18n.tr("Temperatura di rumore della Terra (alberi, prato) vista da tutta l'antenna: "
                                        "250 K per partire."))
    yeq = c[2].number_input("Terra − cielo (dB)", 0.0, 30.0, step=0.01, format="%.2f", key="qe_yeq")
    ysq = c[3].number_input("Sole − cielo (dB)", 0.0, 40.0, step=0.01, format="%.2f", key="qe_ysq")
    sfu = c[4].number_input(f"Flusso a {f:g} GHz (SFU)", 1.0, 20000.0, step=1.0, format="%.1f", key="qe_sfu",
                            help=i18n.tr("Flusso solare alla frequenza di misura. Proposto da quello a 15.4 GHz della "
                                         "scheda Analisi") + f" ({flux:g} SFU).")
    c[5].button("↺ " + i18n.tr("Valori di partenza"), key="qe_defaults", width="stretch", on_click=_qe_defaults_cb,
                args=(tq0, qe_calc.TE_DEFAULT, sfu0))
    if S.get("nz_y_ground") or S.get("nz_y_sun"):
        c[5].button("⬇️ " + i18n.tr("Ultime letture"), key="qe_take", width="stretch", on_click=_qe_take, args=(True,))
    keep.update(qe_tq=tq, qe_te=te, qe_yeq=yeq, qe_ysq=ysq, qe_sfu=sfu)
    assumed = [n for n, v, v0, k in (("TQ", tq, tq0, "qe_tq"), ("TE", te, qe_calc.TE_DEFAULT, "qe_te"),
                                     ("SFU", sfu, sfu0, "qe_sfu")) if min(abs(v - v0), abs(v - start[k])) < 0.06]
    if assumed:
        st.markdown(f"<span style='color:{ASSUMED_COLOR};font-size:0.85rem'>● {', '.join(assumed)} "
                    + html.escape(i18n.tr("presunto")) + " · " + html.escape(i18n.tr(
                        "valori di partenza di W7PUA / EMELab, mettili tu se li conosci meglio")) + "</span>",
                    unsafe_allow_html=True)
    r = qe_calc.receiver(yeq, tq, te) if yeq > 0 else None
    q = qe_calc.sqe(yeq, ysq, tq, te, sfu, f, hp) if (yeq > 0 and ysq > 0) else None
    m = st.columns(5)
    rng = qe_calc.tr_range(yeq, tq, te) if r else None
    m[0].metric("T ricevitore", f"{r['tr']:.0f} K" if r else "—",
                help=(f"{rng[0]:.0f}–{rng[1]:.0f} K " + i18n.tr("con ±0.1 dB su Terra − cielo")) if rng else None)
    nf_exp = float(setup["nf_db"]) if setup and setup.get("nf_db") else None
    m[1].metric("NF ricevitore", f"{r['nf_db']:.2f} dB" if r else "—",
                delta=f"{r['nf_db'] - nf_exp:+z.2f} dB" if (r and nf_exp is not None) else None, delta_color="inverse",
                help=(i18n.tr("Differenza dalla NF della configurazione in uso") + f" ({nf_exp:g} dB)") if nf_exp else None)
    m[2].metric("T sistema (cielo freddo)", f"{r['t_sys']:.0f} K" if r else "—", help="TR + TQ")
    m[3].metric("G/T", f"{q['gt_db']:.1f} dB/K" if q else "—",
                help=f"i = {q['i']:.4f} K · ySQ = {q['ysq']:.3f}" if q else None)
    g_exp = float(setup["gain_dbi"]) if setup and setup.get("gain_dbi") else None
    gtxt = "—"
    if q:
        gtxt = f"{q.get('g_dbi_corr', q['g_dbi']):.1f} dBi"
    ghelp = None
    if q:
        ghelp = i18n.tr("W7PUA senza correzione") + f" {q['g_dbi']:.1f} dBi"
        if q.get("k"):
            ghelp += f" · {i18n.tr('Sole/fascio')} K = {q['k']:.2f} (HPBW {hp:.2f}°)"
        if g_exp:
            ghelp += f" · {i18n.tr('configurazione')} {g_exp:g} dBi"
    m[4].metric("Guadagno antenna", gtxt,
                delta=f"{(q.get('g_dbi_corr', q['g_dbi']) - g_exp) + 0.0:+z.1f} dB".replace("-0.0", "0.0").replace("+0.0", "0.0")
                if (q and g_exp) else None,
                delta_color="normal", help=ghelp)
    if yeq > 0 and not r:
        st.warning("Con questi numeri non c'è soluzione: Terra − cielo deve essere maggiore di 0 dB e TE maggiore di "
                   "TQ·10^(dB/10). Controlla TE e TQ.")
    if q and hp and q.get("k", 1) < 0.9:
        st.caption("☀️ " + i18n.tr("Il Sole") + f" (~0.56°) " + i18n.tr("è grande rispetto al fascio") +
                   f" ({hp:.2f}°): " + i18n.tr("il guadagno mostrato è corretto per le dimensioni del Sole") +
                   f" (+{-10 * math.log10(q['k']):.1f} dB " + i18n.tr("rispetto al calcolo W7PUA") + ").")
