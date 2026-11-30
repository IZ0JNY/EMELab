# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""☀️ Sun/Moon Noise tab: a noise radiometer on the 144 MHz IF of the transverters, from an SDRplay RSP1A in
SDRconnect (WebSocket API), with the measurement options of a Continuum receiver (bandwidth, offset, FFT size and
window, integral/median method, spur filter, notches, integration, smoothing).

Y = level on the source − level on cold sky (both averaged in linear power over a window of seconds), compared with
the Y expected for the setup in use; the readings go to ➕ Nuova misura like the other Y methods. A linearity check
with a step attenuator is included. EMELab never moves the dish and never changes the SDR gain."""
from __future__ import annotations

import html
import math
from datetime import datetime, timezone

import streamlit as _st

from emelab import active, i18n, sdrconnect as sc
from emelab import settings as openems_local

st = i18n.wrap(_st)
S = _st.session_state
OK, WARN, BAD, OFF = "#2f9e44", "#f08c00", "#e03131", "#868e96"
ASSUMED_COLOR = "#e8590c"
SOURCES = {"sun": "☀️ Sole", "moon": "🌙 Luna", "ground": "⛰️ Terra"}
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
    d.setdefault("source", "demo")
    d.setdefault("host", "127.0.0.1")
    d.setdefault("port", sc.DEFAULT_PORT)
    d.setdefault("win_s", 10)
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
    st.markdown("### ☀️🌙 " + i18n.tr("Rumore di Sole e Luna dall'IF a 144 MHz"))
    st.caption("RSP1A in SDRconnect sull'uscita IF del transverter (con splitter e protezione TX). AGC spento e "
               "guadagno fisso si impostano in SDRconnect: EMELab legge solo i campioni IQ e non muove mai la parabola.")
    _install_box()
    _connection(cfg)
    _params(cfg)
    rad = sc.radiometer(cfg["host"], int(cfg["port"]), sc.Params.from_dict(cfg["params"]), cfg["source"] == "demo")
    _live(D, cfg)
    _fast_chart(D, rad)
    _live_measure(D, cfg)


def _fast_chart(D, rad):
    """Power, spectrum and waterfall drawn in the browser, ~10 updates per second (not by Streamlit reruns)."""
    import streamlit.components.v1 as components
    from emelab import noise_live
    r = _rf_now(D, rad) or {}
    lbl = " · ".join(x for x in (r.get("name"), r.get("model")) if x)
    components.html(noise_live.html(sc.live().port, r.get("lo_hz", 0), lbl), height=510)


# ---------------------------------------------------------------- connection and parameters
def _install_box():
    """Is SDRconnect installed on this PC, which version, and is there a newer one on sdrplay.com?"""
    if "nz_inst" not in S:
        S["nz_inst"] = sc.installed()
        S["nz_latest"] = sc.latest_version()
    inst, latest = S["nz_inst"], S["nz_latest"]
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
        st.caption(f"✅ SDRconnect {ver} " + i18n.tr("installato") +
                   (f" · {i18n.tr('ultima versione')} {latest}" if latest else "") +
                   (f" · {inst['folder']}" if inst.get("folder") else ""))


def _connection(cfg):
    rad = sc.current()
    with st.expander(i18n.tr("🔌 Collegamento"), expanded=not (rad and rad.connected)):
        c = st.columns([1.3, 1.5, 0.8, 1])
        src = c[0].radio("Sorgente dei campioni", ["sdrconnect", "demo"], index=0 if cfg["source"] == "sdrconnect" else 1,
                         format_func=lambda k: {"sdrconnect": "SDRconnect (RSP1A)", "demo": "DEMO (simulata)"}[k],
                         key="nz_src")
        host = c[1].text_input("Indirizzo di SDRconnect", cfg["host"], key="nz_host")
        port = c[2].number_input("Porta WebSocket", 1, 65535, int(cfg["port"]), key="nz_port",
                                 help="La porta del server WebSocket di SDRconnect: controllala nelle sue impostazioni.")
        win = c[3].number_input("Finestra di lettura (s)", 2, 120, int(cfg["win_s"]), key="nz_win",
                                help="Secondi mediati quando premi ❄️ cielo freddo o la sorgente.")
        new = dict(cfg, source=src, host=host.strip() or "127.0.0.1", port=int(port), win_s=int(win))
        if new != cfg:
            cfg.update(new)
            save_cfg(cfg)


def _params(cfg):
    p = sc.Params.from_dict(cfg["params"])
    rad = sc.current()
    fs = rad.fs if rad else p.sample_rate
    with st.expander(i18n.tr("⚙️ Parametri di misura (come il modo Continuum)")):
        c = st.columns(4)
        bw = c[0].number_input("Larghezza di banda di misura (kHz)", 1.0, fs * 0.9 / 1e3, min(p.bw_hz / 1e3, fs * 0.9 / 1e3),
                               10.0, key="nz_bw", help="Più larga = lettura più stabile. Tienila lontana da portanti e segnali.")
        off = c[1].number_input("Centro della banda rispetto al centro (kHz)", -fs / 2e3, fs / 2e3, p.offset_hz / 1e3, 10.0,
                                key="nz_off")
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
        c = st.columns([1, 1, 2])
        spur = c[0].toggle("Filtro spurie", p.spur_filter, key="nz_spur",
                           help="Toglie i bin sopra la mediana della banda: birdie, portanti, il segnale EME stesso.")
        spur_db = c[1].number_input("Soglia spurie (dB sopra la mediana)", 1.0, 20.0, p.spur_db, 0.5, key="nz_spur_db",
                                    disabled=not spur)
        notch = c[2].text_input("Notch fissi (kHz dal centro : larghezza kHz; …)", _notches_txt(p.notches), key="nz_notch",
                                help="es. 150:10; -320:5")
        q = sc.Params.from_dict(dict(p.to_dict(), bw_hz=bw * 1e3, offset_hz=off * 1e3, integ_s=integ, smooth_n=smooth,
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
    """The transverter (Radio tab list) of the band of the setup in use: the one whose RF is nearest, within 10 %."""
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
    from emelab import icom
    lo = icom.lo_hz(trv)
    if_c = float(if_center_hz) + p.offset_hz
    if_lo, if_hi = float(trv["if_mhz"]) * 1e6, (float(trv["if_mhz"]) + icom.IF_SPAN_MHZ) * 1e6
    return {"name": trv.get("name"), "model": trv.get("model", ""), "lo_hz": lo, "if_hz": if_c, "rf_hz": if_c + lo,
            "rf_lo_hz": if_c + lo - p.bw_hz / 2, "rf_hi_hz": if_c + lo + p.bw_hz / 2,
            "in_if_band": if_lo - p.bw_hz / 2 <= if_c <= if_hi + p.bw_hz / 2}


def _rf_now(D, rad) -> dict | None:
    from emelab import icom
    try:
        setup = active.setup(D)
        trvs = openems_local.load_settings().get("radio_trvs") or icom.DEFAULT_TRANSVERTERS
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
        color, txt = BAD, i18n.tr("non collegato") + (f": {rad.error}" if rad.error else "") + " · " + i18n.tr("riprovo ogni 2 s")
    elif ov:
        color, txt = BAD, i18n.tr("SOVRACCARICO: abbassa il guadagno in SDRconnect, la misura non è valida")
    elif rad.frames == 0:
        color, txt = WARN, i18n.tr("collegato ma nessun campione IQ: in SDRconnect avvia la ricezione")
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
    if pr.get("lna_state") is not None:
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
    st.markdown(_status(rad) + _rf_box(D, rad), unsafe_allow_html=True)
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
    rad = sc.current()
    cfg = load_cfg()
    w = rad.window(cfg["win_s"]) if rad else None
    if not w:
        S["nz_msg"] = i18n.tr("Nessuna lettura ancora")
        return
    S[which] = dict(w, kind=S.get("nz_kind", "sun"), overload=bool(rad.overloads), gain_changes=rad.gain_changes,
                    params=rad.params.to_dict())
    S.pop("nz_msg", None)


def y_of(cold: dict | None, hot: dict | None) -> dict | None:
    if not cold or not hot:
        return None
    return {"y_db": round(hot["db"] - cold["db"], 3), "y_err": round(math.hypot(cold["sem"], hot["sem"]), 4)}


def _expected(D, kind, with_el: bool = False):
    """Y expected now for the setup in use (None when it cannot be computed or the source is below the horizon)."""
    from emelab import analysis
    stn, setup = D.station(), active.setup(D)
    y = el = None
    if kind in ("sun", "moon") and setup and stn.get("lat") and setup.get("D_m"):
        try:
            c = analysis.snapshot(stn, setup, datetime.now(timezone.utc), None,
                                  openems_local.load_settings().get("emelab_flux"))
            el = c[kind]["el"]
            y = c[kind]["y_db"] if c[kind]["y_db"] == c[kind]["y_db"] and el > 0 else None
        except Exception:
            pass
    return (y, el) if with_el else y


def unsteady(w: dict | None, p: sc.Params) -> bool:
    """The level moved inside the reading window (the dish was still moving, or QRM): much more spread than the
    radiometer equation allows."""
    return bool(w) and w["n"] > 2 and w["sd"] > max(0.02, 5 * sc.sigma_db(p.bw_hz, p.integ_s))


def _to_new_cb(kind, res):
    from emelab import autofill, nav
    cold, hot = S["nz_cold"], S["nz_hot"]
    S["em_y_cold"] = dict(autofill.capture(cold["db"], cold["to"], source="SDRconnect"), sd=cold["sd"], n=cold["n"])
    S["em_y_hot"] = dict(autofill.capture(hot["db"], hot["to"], source="SDRconnect"), sd=hot["sd"], n=hot["n"], kind=kind)
    S["em_n_kind"] = kind
    if -5.0 <= res["y_db"] <= 40.0:
        S["em_n_y"] = res["y_db"]
    t = hot["to"]
    S["em_n_date"], S["em_n_time"] = t.date(), t.time().replace(second=0, microsecond=0)
    nav.goto("new")


def _measure(D, cfg, rad, w):
    st.markdown("#### " + i18n.tr("Y: cielo freddo e sorgente"))
    st.caption("Sequenza consigliata: sorgente → cielo freddo → sorgente, alla stessa elevazione e ad almeno 5 fasci in AZ "
               "(sposti tu la parabola con DriverDish). Aspetta che il livello sia fermo, poi premi.")
    c = st.columns([1.2, 1, 1, 1.2])
    kind = c[0].radio("Sorgente", list(SOURCES), format_func=lambda k: i18n.tr(SOURCES[k]), key="nz_kind",
                      horizontal=True)
    c[1].button("❄️ Cielo freddo", key="nz_cold_btn", on_click=_capture, args=("nz_cold",), width="stretch")
    c[2].button(i18n.tr(SOURCES[kind]), key="nz_hot_btn", on_click=_capture, args=("nz_hot",), width="stretch")
    if rad.demo:
        c[3].toggle("DEMO: sulla sorgente", key="nz_demo_on",
                    help="Simula il passaggio sulla sorgente con il Y atteso (o 10 dB).")
        exp = _expected(D, kind)
        rad.demo_hot_db = (exp if exp is not None else 10.0) if S.get("nz_demo_on") else 0.0
    if S.get("nz_msg"):
        st.warning(S["nz_msg"])
    cold, hot = S.get("nz_cold"), S.get("nz_hot")
    res = y_of(cold, hot)
    exp, el = _expected(D, kind, with_el=True)
    m = st.columns(4)
    m[0].metric("Cielo freddo", f"{cold['db']:.3f} dBFS" if cold else "—",
                help=f"{cold['to']:%H:%M:%S} UTC · σ {cold['sd']:.4f} · n {cold['n']}" if cold else None)
    m[1].metric("Sorgente", f"{hot['db']:.3f} dBFS" if hot else "—",
                help=f"{hot['to']:%H:%M:%S} UTC · σ {hot['sd']:.4f} · n {hot['n']}" if hot else None)
    m[2].metric("Y misurato", f"{res['y_db']:+.3f} ± {res['y_err']:.3f} dB" if res else "—")
    m[3].metric("Y atteso", f"{exp:.2f} dB" if exp is not None else "—",
                delta=f"{res['y_db'] - exp:+.2f} dB" if (res and exp is not None) else None, delta_color="off",
                help="Dal modello di EMELab per la configurazione in uso, adesso (flusso solare della scheda Analisi).")
    if el is not None and el <= 0:
        st.caption(i18n.tr(SOURCES[kind]) + f" {i18n.tr('sotto l’orizzonte')} (EL {el:.1f}°)")
    for r, name in ((cold, "❄️ Cielo freddo"), (hot, SOURCES[kind])):
        if r and unsteady(r, sc.Params.from_dict(r.get("params"))):
            st.warning(i18n.tr(name) + ": " + i18n.tr("il livello non era fermo nella finestra di lettura "
                                                       "(parabola ancora in movimento o QRM): ripeti la lettura."))
    if (cold and (cold["overload"] or cold["gain_changes"])) or (hot and (hot["overload"] or hot["gain_changes"])):
        st.error("Durante la misura c'è stato un sovraccarico o il guadagno è cambiato: ripeti.")
    if res:
        st.button("➡️ Porta Y in ➕ Nuova misura", key="nz_to_new", on_click=_to_new_cb, args=(kind, res), type="primary")
    _linearity(cfg)


def _linearity(cfg):
    with st.expander(i18n.tr("📏 Verifica di linearità con l'attenuatore a scatti")):
        st.caption("Sul Sole (il livello più alto): leggi senza attenuatore, poi inserisci X dB nell'IF e leggi di nuovo. "
                   "La differenza deve essere X: se è minore, la catena comprime e Y sul Sole esce troppo basso. "
                   "Tieni almeno 10 dB di margine sopra il livello del Sole.")
        c = st.columns(4)
        att = c[0].number_input("Attenuazione inserita (dB)", 1.0, 30.0, 10.0, 1.0, key="nz_att")
        c[1].button("① Senza attenuatore", key="nz_lin_a_btn", on_click=_capture, args=("nz_lin_a",), width="stretch")
        c[2].button("② Con attenuatore", key="nz_lin_b_btn", on_click=_capture, args=("nz_lin_b",), width="stretch")
        a, b = S.get("nz_lin_a"), S.get("nz_lin_b")
        if a and b:
            d = a["db"] - b["db"]
            ok = abs(d - att) <= max(0.1, 0.02 * att)
            c[3].metric("Differenza letta", f"{d:.3f} dB", delta=f"{d - att:+.3f} dB", delta_color="normal" if ok else "inverse")
            (st.success if ok else st.warning)(
                i18n.tr("Lineare") if ok else i18n.tr("Non lineare: abbassa il guadagno in SDRconnect o nel transverter e ripeti."))
