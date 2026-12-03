# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""⌨️ CW tab: CW on EME with DeepCW (the decoder of CWKey, github.com/IZ0JNY/HF-Sun-SDR).

Phase 1 (2/12/2026): receive only. The IC-9700's receive audio (USB Audio CODEC, shared with WSJT-X as the Radio
scope does) goes to DeepCW in a background thread; waterfall and text arrive in the page live (cw_live). The
correspondent box computes the Doppler corrections of the mode he asks for (WSJT-X formulas, cw_doppler) and only
shows them: nothing is sent to the radio. Keyer, macros and Doppler written to the radio come in phase 2, each one
only from a button (Ivan's rule)."""
from __future__ import annotations

import html
from datetime import datetime, timezone

import streamlit as _st

from emelab import active, cw_doppler, cw_live, deepcw, i18n, icom, stations
from emelab import settings as openems_local

st = i18n.wrap(_st)
S = _st.session_state
NOMINAL_MHZ = {"10G": 10368.100, "24G": 24048.100, "47G": 47088.100, "76G": 76032.100, "122G": 122250.100,
               "134G": 134928.100}


def _chip(txt: str) -> str:
    return (f'<span style="border:1px solid #e3e5ea;border-radius:8px;padding:3px 10px;font-size:13.5px;'
            f'background:#fafbfc;white-space:nowrap;display:inline-block;margin:0 6px 6px 0">{txt}</span>')


def _station(D):
    try:
        return D.station() or {}
    except Exception:
        return {}


def _find_call(D, call: str) -> dict | None:
    call = (call or "").strip().upper()
    if not call:
        return None
    try:
        return D.station_of(call)
    except Exception:
        return None


def _moon(me: dict, f_ghz: float, dx_loc: str | None):
    """(Moon elevation, own-echo Doppler D0, Doppler to the correspondent D, spread) in Hz at f_ghz; None if unknown."""
    from emelab import astro
    if not me.get("lat"):
        return None
    now = datetime.now(timezone.utc)
    s = astro.sky(now, me["lat"], me["lon"], me.get("height_m") or 0.0)
    d0 = s.doppler_hz_per_ghz * f_ghz
    d, spread = None, s.spread_hz_per_ghz * f_ghz
    if dx_loc:
        try:
            b = astro.locator_to_latlon(dx_loc)
            m = astro.mutual(now, (me["lat"], me["lon"]), b, me.get("height_m") or 0.0, 0.0)
            d = m["doppler_hz_per_ghz"] * f_ghz
            spread = m["spread_hz_per_ghz"] * f_ghz
        except Exception:
            pass
    return s.moon.el, d0, d, spread


def _wsjtx_doppler() -> str | None:
    try:
        from emelab import wsjtx_ini
        return wsjtx_ini.read().get("doppler")
    except Exception:
        return None


def tab(D=None):
    sets = openems_local.load_settings()
    band = active.band(D)
    f_ghz = active.band_ghz(D)
    st.markdown("### ⌨️ " + i18n.tr("CW · EME"))
    st.caption("Decodifica CW con DeepCW (da CWKey) dall'audio di ricezione dell'IC-9700, condiviso con WSJT-X. "
               "Fase 1: solo ricezione, alla radio non viene mandato niente.")
    me = _station(D)
    dx_call = S.get("cw_dx_call", sets.get("cw_dx_call", ""))
    dx = _find_call(D, dx_call)
    dx_loc = (S.get("cw_dx_loc") or (dx or {}).get("locator") or "").upper() or None
    moon = _moon(me, f_ghz, dx_loc)
    spread = moon[3] if moon else 0.0

    # status chips
    from emelab import q65lab
    ini = q65lab.ini_audio()
    dev = q65lab.pick_device(q65lab.input_devices(), ini.get("device"))
    chips = [_chip("🎧 " + (html.escape(f"{dev['name']} · {dev['api']}") if dev else
                           "<b style='color:#d33f49'>" + html.escape(i18n.tr("scheda audio dell'IC-9700 non trovata")) + "</b>")),
             _chip("📡 <b>" + stations.band_label(band) + "</b>")]
    wd = _wsjtx_doppler()
    if wd and wd != "None":
        chips.append(_chip("📻 " + html.escape(i18n.tr("WSJT-X Doppler tracking")) + f" <b>{html.escape(wd)}</b>"))
    if moon:
        chips.append(_chip(f"🌙 El {moon[0]:.1f}° · spread {spread:.0f} Hz"))
    else:
        chips.append(_chip("🌙 " + html.escape(i18n.tr("posizione della stazione mancante (scheda Stazione)"))))
    st.html("".join(chips)) if hasattr(_st, "html") else _st.markdown("".join(chips), unsafe_allow_html=True)

    left, right = st.columns([5, 3], gap="medium")
    with left:
        c = st.columns([2, 2, 3])
        listen = c[0].toggle("🎧 Ascolto CW", value=bool(sets.get("cw_listen", True)), key="cw_listen_t",
                             help="legge l'audio dell'IC-9700 e lo decodifica con DeepCW anche quando cambi scheda; "
                                  "spento libera la scheda audio")
        pitch = c[1].number_input("Pitch (Hz)", 200, 1500, int(sets.get("cw_pitch", 700)), 10, key="cw_pitch_i",
                                  help="la nota del CW nell'audio della radio: la cascata è centrata qui e DeepCW "
                                       "si aggancia al segnale più vicino")
        modes = ["auto", "on", "off"]
        labels = {"auto": i18n.tr("auto (spread ≥ 5 Hz)"), "on": i18n.tr("sempre"), "off": i18n.tr("mai")}
        eme = c[2].selectbox("Filtro EME (tono ricostruito)", modes, index=modes.index(sets.get("cw_eme", "auto")),
                             format_func=lambda k: labels[k], key="cw_eme_s",
                             help="la libration della Luna allarga il tono e lo fa evanescere molte volte al secondo: "
                                  "DeepCW legge segni spezzati. Il filtro prende la banda attorno al segnale (spread + "
                                  "margine), ne liscia la potenza e ricostruisce un tono pulito per DeepCW. Cambia "
                                  "solo l'ingresso del decoder, la cascata mostra sempre l'audio vero.")
        new = {"cw_listen": listen, "cw_pitch": int(pitch), "cw_eme": eme}
        if any(sets.get(k) != v for k, v in new.items()):
            openems_local.save_settings(**new)
        if not deepcw.load_model():
            st.error("DeepCW non disponibile: manca onnxruntime o il modello. Reinstalla EMELab.")
        elif listen and dev:
            eng = cw_live.ensure(dev["index"], ini.get("channel") or "Mono", pitch=float(pitch),
                                 span=cw_live.span_for_band(band), track=bool(sets.get("cw_track", True)), eme=eme,
                                 spread_hz=spread)
            calls = [x for x in (me.get("callsign"), dx_call) if x]
            page = cw_live.html(cw_live.server().port, eng.track, calls, wf_h=210, text_h=200)
            if hasattr(_st, "iframe"):                       # Streamlit ≥ 1.52
                _st.iframe(page, height=520)
            else:
                import streamlit.components.v1 as components
                components.html(page, height=520)
        elif listen:
            st.warning("Scheda audio dell'IC-9700 non trovata (USB Audio CODEC): collega la radio alla USB.")
        else:
            cw_live.stop()
            st.info("Ascolto spento.")
    with right:
        _partner(D, sets, band, f_ghz, moon, dx_call, dx, dx_loc)


def _partner(D, sets, band, f_ghz, moon, dx_call, dx, dx_loc):
    with st.container(border=True):
        st.markdown("**👤 " + i18n.tr("Corrispondente") + "**")
        c = st.columns(2)
        call = c[0].text_input("Nominativo", value=dx_call, key="cw_dx_call").strip().upper()
        loc = c[1].text_input("Locatore", value=(dx or {}).get("locator") or "", key="cw_dx_loc",
                              help="dalla scheda 👥 Stazioni EME se il nominativo c'è; altrimenti scrivilo").strip().upper()
        if call != sets.get("cw_dx_call", ""):
            openems_local.save_settings(cw_dx_call=call)
        if call and not dx:
            st.caption("Nominativo non presente in 👥 Stazioni EME.")
        keys = list(cw_doppler.PARTNER)
        his = st.segmented_control("Che correzione usa lui?", keys, default=sets.get("cw_dx_mode", "CFOM"),
                                   format_func=lambda k: i18n.tr(cw_doppler.PARTNER_LABELS[k]), key="cw_dx_mode_s") \
            if hasattr(_st, "segmented_control") else st.radio("Che correzione usa lui?", keys, horizontal=True,
                                                               format_func=lambda k: i18n.tr(cw_doppler.PARTNER_LABELS[k]))
        his = his or "CFOM"
        if his != sets.get("cw_dx_mode"):
            openems_local.save_settings(cw_dx_mode=his)
    with st.container(border=True):
        st.markdown("**🌀 " + i18n.tr("Correzione Doppler (come WSJT-X)") + "**")
        sug = cw_doppler.PARTNER[his]
        mode = st.selectbox("Il mio modo", cw_doppler.MODES, index=cw_doppler.MODES.index(sug),
                            format_func=lambda k: i18n.tr(cw_doppler.LABELS[k]), key=f"cw_mymode_{sug}")
        st.caption("💡 " + i18n.tr("Lui usa {his} → tu {mine}").format(
            his=i18n.tr(cw_doppler.PARTNER_LABELS[his]), mine=i18n.tr(cw_doppler.LABELS[sug])) + " · "
            + i18n.tr(cw_doppler.WHEN[mode]))
        fmhz = st.number_input("Frequenza di lavoro (MHz)", 1000.0, 300000.0,
                               float(sets.get(f"cw_f_{band}", NOMINAL_MHZ.get(band, f_ghz * 1000))), 0.001,
                               format="%.3f", key=f"cw_f_{band}_i")
        if abs(fmhz - float(sets.get(f"cw_f_{band}", NOMINAL_MHZ.get(band, 0)))) > 1e-6:
            openems_local.save_settings(**{f"cw_f_{band}": fmhz})
        if not moon:
            st.info("Inserisci la posizione della stazione (scheda Stazione) per calcolare il Doppler.")
            return
        _, d0s, ds, _ = moon
        k = fmhz / 1000.0 / f_ghz
        d0, d = d0s * k, (ds * k if ds is not None else None)
        rx, tx = cw_doppler.corrections(mode, d0, d)
        trvs = sets.get("radio_trvs") or icom.DEFAULT_TRANSVERTERS
        f = fmhz * 1e6

        def hz(v):
            return f"{v:,.0f}".replace(",", ".")

        def cell(k, v, sub=""):
            return (f'<div><div style="font-size:12.5px;color:#6b6f7b">{html.escape(k)}</div>'
                    f'<div style="font-family:Source Code Pro,Consolas,monospace;font-size:19px;font-weight:600">{v}</div>'
                    f'<div style="font-size:12px;color:#6b6f7b">{sub}</div></div>')
        cells = [cell(i18n.tr("Doppler proprio eco"), f"{d0:+,.0f} Hz".replace(",", ".")),
                 cell(i18n.tr("Doppler verso il corrispondente"),
                      f"{d:+,.0f} Hz".replace(",", ".") if d is not None else "n.d.",
                      "" if d is not None else html.escape(i18n.tr("serve il locatore del corrispondente"))),
                 cell("RX · IF", hz(icom.rf_to_if(int(f + rx), trvs)), f"{rx:+.0f} Hz · RF {hz(f + rx)}"),
                 cell("TX · IF", hz(icom.rf_to_if(int(f + tx), trvs)), f"{tx:+.0f} Hz · RF {hz(f + tx)}")]
        h = '<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px 14px">' + "".join(cells) + "</div>"
        st.html(h) if hasattr(_st, "html") else _st.markdown(h, unsafe_allow_html=True)
        echo = cw_doppler.own_echo_offset(mode, d0, d)
        st.caption(i18n.tr("Il mio eco arriva a {x:+.0f} Hz dal pitch.").format(x=echo) + " "
                   + i18n.tr("Fase 1: solo calcolo, la radio non viene toccata. Keyer, macro e Doppler verso la radio "
                             "arrivano nella fase 2, sempre e solo con un tasto."))
