# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""⌨️ CW tab: CW on EME with DeepCW (the decoder of CWKey, github.com/IZ0JNY/HF-Sun-SDR).

Phase 2 (3/12/2026): keyer of the IC-9700 with the sked macros F1–F8 (+ Shift), T/R periods, Doppler written to the
radio (cw_keyer). Everything that writes to the radio is behind «Comandi CW verso la radio» (off at every start) and
happens only from a key, a button or the «Correzione Doppler ON» switch.

Phase 1 (2/12/2026): receive. The IC-9700's receive audio (USB Audio CODEC, shared with WSJT-X in shared
mode) goes to DeepCW in a background thread; waterfall and text arrive in the page live (cw_live). The
correspondent box computes the Doppler corrections of the mode he asks for (WSJT-X formulas, cw_doppler) and only
shows them: nothing is sent to the radio. Keyer, macros and Doppler written to the radio come in phase 2, each one
only from a button (Ivan's rule)."""
from __future__ import annotations

import html
from datetime import datetime, timezone

import streamlit as _st

from emelab import active, cw_doppler, cw_keyer, cw_live, deepcw, i18n, icom, stations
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
    return s.moon.el_radio, d0, d, spread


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
    st.caption("Decodifica CW con DeepCW (da CWKey) dall'audio di ricezione dell'IC-9700, condiviso con WSJT-X; "
               "keyer con le macro da sked e Doppler verso la radio solo con «Comandi CW verso la radio» acceso.")
    me = _station(D)
    kmac, kshift = _macros(sets)
    linked = icom.linked(sets)
    per = int(sets.get("cw_period", 60))
    first = bool(sets.get("cw_first", True))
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
        chips.append(_chip(f"🌙 El {moon[0]:z.1f}° · spread {spread:.0f} Hz"))
    else:
        chips.append(_chip("🌙 " + html.escape(i18n.tr("posizione della stazione mancante (scheda Stazione)"))))
    st.html("".join(chips)) if hasattr(_st, "html") else _st.markdown("".join(chips), unsafe_allow_html=True)

    left, right = st.columns([5, 3], gap="medium")
    with left:
        c = st.columns([3, 2, 3])
        listen = c[0].toggle("🎧 Ascolto CW", value=bool(sets.get("cw_listen", True)), key="cw_listen_t",
                             help="legge l'audio dell'IC-9700 e lo decodifica con DeepCW anche quando cambi scheda; "
                                  "spento libera la scheda audio")
        cmd_on = c[0].toggle("📟 Comandi CW verso la radio", value=False, key="cw_cmd", disabled=not linked,
                             help="acceso: le macro F1–F8, il testo libero, «Prepara la radio» e la correzione Doppler "
                                  "scrivono sull'IC-9700. Si spegne a ogni avvio di EMELab.") and linked
        if not linked:
            c[0].caption("Per trasmettere scegli come collegare la radio in «🔌 Collegamento con la radio».")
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
            key = {"on": cmd_on, "macros": [i18n.tr(m[0]) for m in kmac], "shift": [i18n.tr(m[0]) for m in kshift],
                   "period": per, "first": first, "call": dx_call.upper(), "mycall": (me.get("callsign") or "").upper()}
            page = cw_live.html(cw_live.server().port, eng.track, calls, wf_h=200, text_h=170, key=key)
            if hasattr(_st, "iframe"):                       # Streamlit ≥ 1.52
                _st.iframe(page, height=590)
            else:
                import streamlit.components.v1 as components
                components.html(page, height=590)
        elif listen:
            st.warning("Scheda audio dell'IC-9700 non trovata (USB Audio CODEC): collega la radio alla USB.")
        else:
            cw_live.stop()
            st.info("Ascolto spento.")
    with right:
        call, loc, mode, fmhz = _partner(D, sets, band, f_ghz, moon, dx_call, dx, dx_loc, me, cmd_on)
        _keyer(sets, me, call, loc, kmac, kshift, cmd_on)
        _link(sets)


def _partner(D, sets, band, f_ghz, moon, dx_call, dx, dx_loc, me=None, on=False):
    with st.container(border=True):
        st.markdown("**👤 " + i18n.tr("Corrispondente") + "**")
        c = st.columns(2)
        call = c[0].text_input("Nominativo", value=dx_call, key="cw_dx_call").strip().upper()
        loc = c[1].text_input("Locator", value=(dx or {}).get("locator") or "", key="cw_dx_loc",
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
        c = st.columns(2)
        mode = c[0].selectbox("Il mio modo", cw_doppler.MODES, index=cw_doppler.MODES.index(sug),
                              format_func=lambda k: i18n.tr(cw_doppler.LABELS[k]), key=f"cw_mymode_{sug}")
        fmhz = c[1].number_input("Frequenza di lavoro (MHz)", 1000.0, 300000.0,
                                 float(sets.get(f"cw_f_{band}", NOMINAL_MHZ.get(band, f_ghz * 1000))), 0.001,
                                 format="%.3f", key=f"cw_f_{band}_i")
        st.caption("💡 " + i18n.tr("Lui usa {his} → tu {mine}").format(
            his=i18n.tr(cw_doppler.PARTNER_LABELS[his]), mine=i18n.tr(cw_doppler.LABELS[sug])) + " · "
            + i18n.tr(cw_doppler.WHEN[mode]))
        _doppler_switch(sets, me or {}, loc, mode, fmhz, on)
        if abs(fmhz - float(sets.get(f"cw_f_{band}", NOMINAL_MHZ.get(band, 0)))) > 1e-6:
            openems_local.save_settings(**{f"cw_f_{band}": fmhz})
        if not moon:
            st.info("Inserisci la posizione della stazione (scheda Stazione) per calcolare il Doppler.")
            return call, loc, mode, fmhz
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
        cells = [cell(i18n.tr("Doppler proprio eco"), f"{d0 / 1000:+z.2f} kHz"),
                 cell(i18n.tr("Doppler verso il corrispondente"),
                      f"{d / 1000:+z.2f} kHz" if d is not None else "n.d.",
                      "" if d is not None else html.escape(i18n.tr("serve il locator del corrispondente"))),
                 cell("RX · IF", hz(icom.rf_to_if(int(f + rx), trvs)), f"{rx:+z.0f} Hz · RF {hz(f + rx)}"),
                 cell("TX · IF", hz(icom.rf_to_if(int(f + tx), trvs)), f"{tx:+z.0f} Hz · RF {hz(f + tx)}")]
        h = '<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px 14px">' + "".join(cells) + "</div>"
        st.html(h) if hasattr(_st, "html") else _st.markdown(h, unsafe_allow_html=True)
        echo = cw_doppler.own_echo_offset(mode, d0, d)
        st.caption(i18n.tr("Il mio eco arriva a {x:+z.0f} Hz dal pitch.").format(x=echo))
    return call, loc, mode, fmhz


def _macros(sets) -> tuple[list, list]:
    def bank(key, default):
        v = sets.get(key)
        if isinstance(v, list) and len(v) == 8 and all(isinstance(x, (list, tuple)) and len(x) == 2 for x in v):
            return [tuple(x) for x in v]
        return list(default)
    return bank("cw_macros", cw_keyer.DEFAULT_MACROS), bank("cw_shift", cw_keyer.DEFAULT_SHIFT)


def _doppler_switch(sets, me, loc, mode, fmhz, on):
    """«Correzione Doppler ON»: RX and TX written to the radio every 2 s (only with the commands on)."""
    wd = _wsjtx_doppler()
    blocked = (i18n.tr("WSJT-X ha già il suo Doppler tracking acceso ({m})").format(m=wd)
               if wd and wd != "None" else None)
    dop_on = st.toggle("Correzione Doppler ON", value=False, key="cw_dop_on", disabled=not on or bool(blocked),
                       help="scrive ogni 2 s RX (VFO A) e TX (VFO B, split) con il modo scelto sopra; il TX non si "
                            "muove mentre il keyer trasmette")
    dop = cw_keyer.doppler()
    dop.blocked = blocked if on else i18n.tr("comandi spenti")
    if dop_on and not dop.on:
        dop.last = (None, None)
    dop.on = bool(dop_on and on and not blocked)
    dop.compute = (lambda s=dict(sets), m=dict(me), l=loc, md=mode, f=fmhz * 1e6:
                   cw_keyer.doppler_if(s, m, l, md, f))
    if blocked:
        st.caption("⛔ " + blocked + " · " + i18n.tr("spegnilo in WSJT-X per correggere da qui."))
    elif dop.on and dop.error:
        st.error(dop.error)
    elif dop.on and dop.last[0]:
        st.caption(i18n.tr("Doppler alla radio: RX {rx} · TX {tx} MHz").format(
            rx=f"{dop.last[0] / 1e6:.6f}", tx=f"{(dop.last[1] or 0) / 1e6:.6f}"))


def _keyer(sets, me, call, loc, kmac, kshift, on):
    """Keyer settings; the keyer sends only with «Comandi CW verso la radio» on (session only, off at every start)."""
    k = cw_keyer.keyer()
    with st.container(border=True):
        st.markdown("**📟 " + i18n.tr("Keyer e radio") + "**")
        c = st.columns([2, 3, 3])
        wpm = c[0].number_input("WPM", 6, 48, int(sets.get("cw_wpm", 12)), 1, key="cw_wpm_i")
        per = c[1].selectbox("Periodo T/R", cw_keyer.PERIODS, index=cw_keyer.PERIODS.index(int(sets.get("cw_period", 60)))
                             if int(sets.get("cw_period", 60)) in cw_keyer.PERIODS else 0,
                             format_func=cw_keyer.period_label, key="cw_period_s")
        first = c[2].radio("Trasmetto", [True, False], index=0 if sets.get("cw_first", True) else 1, horizontal=True,
                           format_func=lambda v: i18n.tr("1° periodo") if v else i18n.tr("2° periodo"), key="cw_first_r")
        rep = st.toggle("Ripeti la macro fino alla fine del mio periodo", value=bool(sets.get("cw_repeat", True)),
                        key="cw_repeat_t", help="come si fa sempre in EME: la stessa frase per tutto il periodo, "
                                                "poi la radio si ferma 3 s prima del cambio")
        new = {"cw_wpm": int(wpm), "cw_period": int(per), "cw_first": bool(first), "cw_repeat": bool(rep)}
        if any(sets.get(x) != v for x, v in new.items()):
            openems_local.save_settings(**new)
            if (int(per), bool(first)) != (int(sets.get("cw_period", 60)), bool(sets.get("cw_first", True))):
                st.rerun()                                   # the page's period clock follows at once
        k.wpm, k.period, k.repeat = float(wpm), cw_keyer.Period(int(per), bool(first)), bool(rep)
        k.macros, k.shift = list(kmac), list(kshift)
        k.vars = {"call": call, "mycall": (me.get("callsign") or "").upper(),
                  "myloc": (me.get("locator") or "").upper(), "callloc": (loc or "").upper()}
        if k.enabled and not on and k.state != "idle":
            k.stop("off")
        k.enabled = on
        if st.button("⚙️ Prepara la radio per il CW", disabled=not on, use_container_width=True,
                     help="modo CW, split acceso (TX sul VFO B), velocità del keyer e semi break-in"):
            res = [cw_keyer.radio_send(x, v) for x, v in (("mode", "CW"), ("split", True), ("key_wpm", float(wpm)),
                                                         ("break_in", "SEMI"))]
            bad = [m for ok, m in res if not ok]
            (st.error if bad else st.success)("; ".join(bad) if bad else i18n.tr("Radio pronta: CW, split, keyer."))
        st.caption("⌨️ " + i18n.tr("F1–F8 macro · Shift+F1–F8 seconda fila · Esc ferma subito · le macro premute nel "
                                   "suo periodo partono all'inizio del mio."))
    with st.expander("✏️ " + i18n.tr("Modifica le macro")):
        st.caption("{CALL} = corrispondente · {MYCALL} = il mio nominativo · {MYLOC} = il mio locator · "
                   "{CALLLOC} = il suo locator · |SK| = segno unito")
        out = {}
        for key, bank, pre in (("cw_macros", kmac, "F"), ("cw_shift", kshift, "⇧F")):
            rows = []
            for i, (lab, txt) in enumerate(bank):
                c = st.columns([2, 5])
                lab2 = c[0].text_input(f"{pre}{i + 1}", lab, key=f"{key}_l{i}")
                txt2 = c[1].text_input(i18n.tr("Testo"), txt, key=f"{key}_t{i}")
                rows.append([lab2, txt2])
            out[key] = rows
        c = st.columns(2)
        if c[0].button("💾 Salva le macro", key="cw_mac_save"):
            openems_local.save_settings(**out)
            st.rerun()
        if c[1].button("↩️ Macro predefinite", key="cw_mac_reset"):
            openems_local.save_settings(cw_macros=None, cw_shift=None)
            for key in ("cw_macros", "cw_shift"):
                for i in range(8):
                    S.pop(f"{key}_l{i}", None)
                    S.pop(f"{key}_t{i}", None)
            st.rerun()


LINKS = {"": "Nessuno: solo ricezione", "rigctld": "rigctld condiviso con WSJT-X (Hamlib NET rigctl)",
         "serial": "CI-V diretto su porta COM (WSJT-X chiuso o presa REMOTE)"}
BAUDS = [115200, 57600, 38400, 19200, 9600]


def _pick_link():
    openems_local.save_settings(radio_source=S["cw_link"])


def _link(sets):
    """How the CW tab reaches the radio to transmit. Nothing is opened here: icom.write connects at each command."""
    with st.expander("🔌 " + i18n.tr("Collegamento con la radio")):
        S["cw_link"] = sets.get("radio_source") if icom.linked(sets) else ""      # also when changed in another window
        src = st.radio("Collegamento", list(LINKS), format_func=lambda k: i18n.tr(LINKS[k]), key="cw_link",
                       on_change=_pick_link)
        if not src:
            return
        from emelab import gpsdo
        try:
            ports = [p for p, _ in gpsdo.serial_ports()]
        except Exception:
            ports = []
        ports = list(dict.fromkeys(ports + [sets.get("radio_port") or "COM3"]))
        c = st.columns(2)
        port = c[0].selectbox("Porta COM della radio", ports, index=ports.index(sets.get("radio_port") or "COM3"),
                              key="cw_link_com")
        baud = c[1].selectbox("Velocità", BAUDS, index=BAUDS.index(int(sets.get("radio_baud", 115200))), key="cw_link_baud")
        new = dict(radio_port=port, radio_baud=int(baud))
        if src == "serial":
            addr = c[0].text_input("Indirizzo CI-V", f"{int(sets.get('radio_addr', icom.DEFAULT_ADDR)):02X}h",
                                   key="cw_link_addr")
            try:
                new["radio_addr"] = int(addr.strip().rstrip("hH") or "A2", 16)
            except ValueError:
                st.error("Indirizzo CI-V non valido: due cifre esadecimali, es. A2h.")
            st.caption("Con WSJT-X aperto la porta USB è occupata: usa la presa REMOTE con un cavo CI-V "
                       "(menu SET › Connectors › CI-V › CI-V USB Port = Link to [REMOTE]) oppure rigctld.")
        else:
            host = c[0].text_input("Host", sets.get("radio_host", "127.0.0.1"), key="cw_link_host").strip()
            tcp = int(c[1].number_input("Porta TCP", 1, 65535, int(sets.get("radio_rport", 4532)), key="cw_link_tcp"))
            new.update(radio_host=host, radio_rport=tcp)
            exe = icom.find_rigctld([sets.get("wsjtx_bin_dir") or ""])
            alive = icom.rigctld_alive(host, tcp)
            if st.button("▶️ Avvia rigctld", key="cw_link_start", disabled=alive or not exe,
                         help="avvia rigctld-wsjtx.exe della cartella di WSJT-X per l'IC-9700"):
                ok, msg = icom.start_rigctld(exe, port, int(baud), tcp)
                alive = icom.rigctld_alive(host, tcp)
                if not ok:
                    st.error(i18n.tr(msg))
            if alive:
                st.success(i18n.tr("rigctld in ascolto su") + f" {host}:{tcp}")
            elif not exe:
                st.warning("rigctld-wsjtx.exe non trovato: è nella cartella bin di WSJT-X.")
            else:
                st.info("rigctld non è avviato")
            st.caption("Porta COM e velocità servono solo ad «Avvia rigctld», da premere con WSJT-X chiuso. Poi in "
                       "WSJT-X › Settings › Radio scegli «Hamlib NET rigctl» con lo stesso indirizzo: EMELab non "
                       "cambia le impostazioni di WSJT-X.")
        if any(sets.get(k) != v for k, v in new.items()):
            openems_local.save_settings(**new)
