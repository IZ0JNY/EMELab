# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📐 Errore di frequenza tab: the frequency error of the own station per band, estimated from the WSJT-X decodes
(ALL.TXT, Doppler of both legs removed), its trend, the own echoes, a carrier of known frequency in a WAV, the
correction to enter in WSJT-X and a guide to measure and improve the reference chain. Read-only: EMELab never
writes to WSJT-X, the radio or the transverters."""
from __future__ import annotations

import html
from pathlib import Path

import plotly.graph_objects as go
import streamlit as _st

from emelab import active, freqerr as fe, i18n, logbook as lb, stations, wsjtx_check
from emelab import settings as openems_local

st = i18n.wrap(_st)
ASSUMED_COLOR = "#e8590c"
BANDS = ["10G", "24G", "47G", "76G", "134G"]


def _bl(b):
    return stations.band_label(b)


def _presunto(text: str):
    st.markdown(f"<span style='color:{ASSUMED_COLOR};font-size:0.85em'>" + html.escape(i18n.tr("presunto")) +
                "</span><span style='font-size:0.85em'>: " + html.escape(i18n.tr(text)) + "</span>",
                unsafe_allow_html=True)


def _orange_table(rows: list[dict], cols: list[str]):
    """A table whose columns `cols` are estimates (orange, as everywhere in EMELab)."""
    import pandas as pd
    tr = i18n.tr
    df = pd.DataFrame([{tr(k): v for k, v in r.items()} for r in rows])
    sub = [tr(c) for c in cols if tr(c) in df.columns]
    st.dataframe(df.style.apply(lambda cc: [f"color: {ASSUMED_COLOR}" if v not in ("", None) else "" for v in cc],
                                subset=sub) if sub else df, hide_index=True, width="stretch")


def _unc(x) -> str:
    return f"{x:.1f}" if x < 10 else f"{x:.0f}"


def _v(x, fmt="{:+z.0f}"):
    return "" if x is None else fmt.format(x)


# ------------------------------------------------------------------ assumptions
def _assumptions(sets, bands):
    cfg = dict(sets.get("freqerr") or {})
    with st.expander("⚙️ Ipotesi del calcolo", expanded=False):
        st.caption("Ogni decodifica dice a che frequenza audio (DF) è arrivato il segnale. Si toglie la frequenza "
                   "audio nominale del corrispondente e il Doppler che nessuno ha corretto; quello che resta è "
                   "l'errore del corrispondente più il tuo. Su molte stazioni diverse i loro errori si compensano e "
                   "resta il tuo.")
        c = st.columns(4)
        dx = c[0].selectbox("Doppler dei corrispondenti", list(fe.DOPPLER_MODES),
                            index=list(fe.DOPPLER_MODES).index(cfg.get("dx_doppler", "CFOM")), key="fe_dx",
                            format_func=lambda k: {"CFOM": "CFOM (correggono la loro tratta)",
                                                   "None": "nessuna correzione"}[k],
                            help="a 10 GHz e oltre quasi tutti usano CFOM in WSJT-X")
        win = c[1].number_input("Scarta oltre ± (Hz)", 50, 5000, int(cfg.get("window_hz", fe.WINDOW_HZ)), 50, key="fe_win",
                                help="un corrispondente così lontano trasmetteva su un'altra frequenza audio, "
                                     "non è un errore di frequenza")
        only = c[2].checkbox("Solo chi chiamava me o era in QSO con me", bool(cfg.get("only_to_me", False)), key="fe_only",
                             help="loro trasmettono sicuramente sulla frequenza concordata")
        refs = c[3].multiselect("Stazioni di riferimento (agganciate al GPS)", sorted(set(cfg.get("refs") or []) | bands["calls"]),
                                default=sorted(set(cfg.get("refs") or [])), key="fe_refs",
                                help="beacon o stazioni che sai essere in frequenza: danno una stima a parte, più sicura")
        st.markdown("**" + i18n.tr("Frequenza audio nominale e il tuo Doppler, dai preset WSJT-X") + "**")
        nominal, mine = {}, {}
        cc = st.columns(len(bands["list"]) or 1)
        for i, b in enumerate(bands["list"]):
            p = wsjtx_check.preset(b, sets)
            nominal[b] = float((cfg.get("nominal") or {}).get(b, p["rx_df"]))
            mine[b] = (cfg.get("my_doppler") or {}).get(b, "CFOM" if p.get("doppler") == "CFOM" else "None")
            nominal[b] = cc[i].number_input(f"{_bl(b)}: Rx (Hz)", 100, 4000, int(nominal[b]), 50, key=f"fe_nom_{b}")
            mine[b] = cc[i].selectbox(f"{_bl(b)}: " + i18n.tr("il tuo Doppler"), list(fe.DOPPLER_MODES),
                                      index=list(fe.DOPPLER_MODES).index(mine[b]), key=f"fe_my_{b}",
                                      format_func=lambda k: {"CFOM": "CFOM", "None": "nessuno"}[k])
    new = {"dx_doppler": dx, "window_hz": float(win), "only_to_me": only, "refs": list(refs),
           "nominal": nominal, "my_doppler": mine}
    if new != cfg:
        try:
            openems_local.save_settings(freqerr=new)
        except Exception:
            pass
    return new


# ------------------------------------------------------------------ computation (cached in the session)
def _compute(D, me, cfg):
    rx = D.eme_decodes()
    if not rx:
        return [], rx
    key = (len(rx), str(rx[-1].get("utc")), me.get("lat"), me.get("lon"), repr(sorted(cfg.items(), key=str)))
    S = _st.session_state
    if S.get("_fe_key") == key:
        return S["_fe_res"], rx
    worked = {(q["call"].upper(), q.get("band")) for q in D.qsos() if q.get("call")}

    def loc(call):
        return (D.station_of(call) or {}).get("locator")
    res = fe.residuals(rx, me, loc, lambda b: cfg["nominal"].get(b, 1000.0), cfg["my_doppler"], cfg["dx_doppler"],
                       cfg["window_hz"], me.get("callsign"), worked)
    S["_fe_key"], S["_fe_res"] = key, res
    return res, rx


# ------------------------------------------------------------------ sections
def _summary(est, split):
    st.markdown("#### " + i18n.tr("📏 Errore stimato per banda"))
    if not est:
        return
    c = st.columns(len(est))
    for i, (b, v) in enumerate(est.items()):
        unc = f" ± {_unc(v['uncertainty_hz'])}" if v["uncertainty_hz"] else ""
        c[i].markdown(f"<div style='font-size:0.9em'>{html.escape(_bl(b))}</div>"
                      f"<div style='font-size:1.9em;color:{ASSUMED_COLOR};font-weight:600'>{v['error_hz']:+z.0f}{unc} Hz</div>"
                      f"<div style='font-size:0.85em'>{v['ppb']:+z.1f} ppb · {v['stations']} " + html.escape(i18n.tr("stazioni")) +
                      f" · {v['n']} " + html.escape(i18n.tr("decodifiche")) + "</div>", unsafe_allow_html=True)
    _orange_table([{"Banda": _bl(b), "Decodifiche usate": v["n"], "Stazioni": v["stations"],
                    "Errore stimato (Hz)": _v(v["error_hz"]), "Incertezza (Hz)": "" if v["uncertainty_hz"] is None else "±" + _unc(v["uncertainty_hz"]),
                    "Errore (ppb)": _v(v["ppb"], "{:+z.1f}"),
                    "Solo riferimenti (Hz)": _v(v["error_ref_hz"]), "Dispersione fra stazioni (Hz)": _v(v["spread_hz"], "{:.0f}"),
                    "Dal": f"{v['first']:%Y-%m-%d}", "Al": f"{v['last']:%Y-%m-%d}",
                    "Nota": i18n.tr("poche stazioni") if v["few"] else ""} for b, v in est.items()],
                  ["Errore stimato (Hz)", "Incertezza (Hz)", "Errore (ppb)", "Solo riferimenti (Hz)"])
    _presunto("errore stimato dalle decodifiche supponendo che i corrispondenti trasmettano sulla frequenza audio "
              "nominale e correggano il proprio Doppler. Positivo = il tuo ricevitore è sintonizzato più in alto di quanto "
              "dice il dial (i segnali arrivano più in basso); con lo stesso riferimento anche il tuo Tx è più alto.")
    if split:
        st.markdown(i18n.tr("Scomposizione fra le bande") + f": **{split['if_hz']:+z.0f} Hz** " +
                    i18n.tr("costanti (radio a 144 MHz") + f", {split['if_ppm']:+z.2f} ppm) + **{split['lo_ppb']:+z.1f} ppb** " +
                    i18n.tr("dell'oscillatore locale dei transverter."))
        _presunto("la parte costante in Hz viene dalla radio della media frequenza, quella che cresce con la "
                  "frequenza dall'oscillatore locale dei transverter (agganciati allo stesso riferimento).")


def _charts(res, est, sess, band):
    rb = [r for r in res if r["band"] == band]
    if not rb:
        return
    color = lb.BAND_COLORS.get(band, "#777")
    c = st.columns(2)
    fig = go.Figure()
    fig.add_scatter(x=[r["utc"] for r in rb], y=[-r["residual"] for r in rb], mode="markers", name="decodifiche",
                    marker=dict(color=color, size=6, opacity=0.55), text=[r["call"] for r in rb],
                    hovertemplate="%{text}<br>%{x|%Y-%m-%d %H:%M}<br>%{y:+.0f} Hz<extra></extra>")
    sb = [s for s in sess if s["band"] == band]
    if sb:
        fig.add_scatter(x=[s["start"] + (s["end"] - s["start"]) / 2 for s in sb], y=[s["error_hz"] for s in sb],
                        mode="lines+markers", name="mediana della sessione", line=dict(color="#222", width=2),
                        marker=dict(size=9, symbol="diamond"))
    if band in est:
        fig.add_hline(y=est[band]["error_hz"], line=dict(color=ASSUMED_COLOR, dash="dash"))
    fig.update_layout(title="Errore nel tempo", xaxis_title="UTC", yaxis_title="errore stimato (Hz)",
                      height=330, margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=-0.2))
    c[0].plotly_chart(fig, width="stretch", key="fe_time")
    fig = go.Figure()
    fig.add_scatter(x=[r["dop_me"] for r in rb], y=[-r["residual"] for r in rb], mode="markers", name="decodifiche",
                    marker=dict(color=color, size=6, opacity=0.55), text=[r["call"] for r in rb],
                    hovertemplate="%{text}<br>Doppler %{x:+.0f} Hz<br>%{y:+.0f} Hz<extra></extra>")
    fig.update_layout(title="Errore contro il Doppler della tua tratta", xaxis_title="Doppler della tua tratta (Hz)",
                      yaxis_title="errore stimato (Hz)", height=330, margin=dict(l=10, r=10, t=40, b=10), showlegend=False)
    c[1].plotly_chart(fig, width="stretch", key="fe_dop")
    c = st.columns(2)
    if band in est:
        per = [p for p in est[band]["per_station"]][:25]
        fig = go.Figure()
        fig.add_bar(x=[p["call"] for p in per], y=[p["partner_hz"] for p in per], marker_color=color,
                    text=[str(p["n"]) for p in per], textposition="outside",
                    hovertemplate="%{x}<br>%{y:+.0f} Hz<br>%{text} decodifiche<extra></extra>")
        fig.update_layout(title="Scarto di ogni corrispondente (il tuo errore tolto)", yaxis_title="Hz",
                          height=330, margin=dict(l=10, r=10, t=40, b=10))
        c[0].plotly_chart(fig, width="stretch", key="fe_partners")
    pts = []
    for s in sb:
        for r in rb:
            if s["start"] <= r["utc"] <= s["end"]:
                pts.append(((r["utc"] - s["start"]).total_seconds() / 60, -r["residual"]))
    if pts:
        fig = go.Figure()
        fig.add_scatter(x=[p[0] for p in pts], y=[p[1] for p in pts], mode="markers", marker=dict(color=color, size=6, opacity=0.55))
        fig.update_layout(title="Riscaldamento: errore dall'inizio della sessione", xaxis_title="minuti dall'inizio della sessione",
                          yaxis_title="errore stimato (Hz)", height=330, margin=dict(l=10, r=10, t=40, b=10), showlegend=False)
        c[1].plotly_chart(fig, width="stretch", key="fe_warm")


def _doppler_warning(res, band, cfg):
    chk = fe.doppler_check(res, band)
    if not chk:
        return
    for k, name in (("dop_me", "della tua tratta"), ("dop_dx", "della tratta dei corrispondenti")):
        s = chk.get(k)
        if s is not None and abs(s) > 0.3:
            st.warning(i18n.tr("L'errore stimato segue il Doppler") + f" {i18n.tr(name)} (" + i18n.tr("pendenza") +
                       f" {s:+z.2f}): " + i18n.tr("la correzione Doppler non è quella supposta nelle ipotesi (CFOM o "
                                                 "nessuna). Controlla la finestra Astro di WSJT-X e le ipotesi qui sopra."))


def _sessions_table(sess, band):
    sb = [s for s in sess if s["band"] == band]
    if not sb:
        return
    st.markdown("**" + i18n.tr("Per sessione") + "**")
    _orange_table([{"Inizio (UTC)": f"{s['start']:%Y-%m-%d %H:%M}", "Fine (UTC)": f"{s['end']:%H:%M}", "Decodifiche": s["n"],
                    "Stazioni": s["stations"], "Errore stimato (Hz)": _v(s["error_hz"]),
                    "Deriva (Hz/ora)": _v(s["drift_hz_h"], "{:+z.1f}")} for s in reversed(sb[-50:])],
                  ["Errore stimato (Hz)", "Deriva (Hz/ora)"])


def _echoes(me, band):
    st.markdown("#### " + i18n.tr("🔁 I tuoi echi (modo Echo di WSJT-X)"))
    st.caption("Nell'eco trasmettitore e ricevitore usano lo stesso riferimento: il suo errore si cancella. Un DF "
               "dell'eco diverso da zero vuol dire una differenza fra Tx e Rx (split, RIT/XIT, un offset di Tx diverso) "
               "o una correzione Doppler sbagliata, non l'errore del riferimento.")
    try:
        from emelab import echo
        p = echo.find()
        rows = echo.read(p) if p else []
    except Exception:
        rows = []
    if not rows:
        st.info("Nessun all_echo.txt trovato accanto a WSJT-X.ini: fai qualche eco in modo Echo di WSJT-X "
                "(Doppler tracking «Own Echo» o CFOM) e torna qui.")
        return
    summ = fe.echo_summary(rows, me, None)
    if not summ:
        st.info("Nessun eco con segnale in all_echo.txt.")
        return
    st.dataframe([{"Banda": _bl(b), "Cicli con eco": v["n"], "DF mediano (Hz)": _v(v["df_median"]),
                   "Dispersione (Hz)": _v(v["df_spread"], "{:.0f}"), "Dal": f"{v['first']:%Y-%m-%d}",
                   "Al": f"{v['last']:%Y-%m-%d}"} for b, v in summ.items()], hide_index=True, width="stretch")
    st.caption("La banda di ogni eco è ricavata dal suo Doppler (all_echo.txt non scrive la frequenza).")
    if band in summ:
        v = summ[band]["rows"]
        fig = go.Figure()
        fig.add_scatter(x=[r["utc"] for r in v], y=[r["df_hz"] for r in v], mode="markers",
                        marker=dict(color=lb.BAND_COLORS.get(band, "#777"), size=6))
        fig.update_layout(title="DF dei tuoi echi", xaxis_title="UTC", yaxis_title="DF (Hz)", height=300,
                          margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, width="stretch", key="fe_echo")


def _wav(band):
    st.markdown("#### " + i18n.tr("🎙️ Misura diretta: una portante di frequenza nota in un WAV"))
    st.caption("Il modo più sicuro: una portante di cui conosci la frequenza esatta (un'armonica del GPSDO, un beacon "
               "agganciato al GPS). Registrala con WSJT-X («Save all») o dall'SDR, scrivi qui la sua frequenza e il dial: "
               "EMELab trova la portante al decimo di hertz e ti dice di quanto è fuori la tua catena.")
    opts = fe.marker_options(band)
    if opts:
        st.markdown(i18n.tr("Armoniche del GPSDO che cadono esattamente su") + f" {fe.BAND_MHZ[band]:.3f} MHz: " +
                    ", ".join(f"**{o['out_mhz']:.3f} MHz × {o['n']}**" for o in opts))
        _presunto("uscita del Leo Bodnar mini da 400 Hz a 810 MHz e frequenza generata esatta: controlla sul manuale e "
                  "nel programma di configurazione del GPSDO.")
    c = st.columns([2, 2, 3])
    rf = c[0].number_input("Frequenza vera della portante (MHz)", 1.0, 200000.0, float(fe.BAND_MHZ[band]), 0.000001,
                           format="%.6f", key=f"fe_wav_rf_{band}")
    dial = c[1].number_input("Dial in USB (MHz)", 1.0, 200000.0, float(fe.BAND_MHZ[band]) - 0.001, 0.000001,
                             format="%.6f", key=f"fe_wav_dial_{band}")
    up = c[2].file_uploader("WAV (PCM 16 bit, mono)", type=["wav"], key="fe_wav")
    if up is None:
        return
    try:
        r = fe.wav_carrier(up.getvalue())
    except Exception as e:
        st.error(f"WAV: {i18n.tr(str(e))}")
        return
    expected = (rf - dial) * 1e6
    err = expected - r["f_hz"]
    st.markdown(i18n.tr("Portante a") + f" **{r['f_hz']:.1f} Hz** (" + i18n.tr("attesa") + f" {expected:.1f} Hz) · "
                f"S/N {r['snr_db']:.0f} dB · {r['seconds']:.0f} s")
    st.metric(i18n.tr("Errore misurato della tua catena in ricezione"), f"{err:+z.1f} Hz",
              help=i18n.tr("positivo = il ricevitore è sintonizzato più in alto del dial"))
    if r["drift_hz_min"] is not None:
        st.caption(i18n.tr("Deriva durante la registrazione") + f": {r['drift_hz_min']:+z.2f} Hz/min · " +
                   i18n.tr("escursione") + f" {r['spread_hz']:.1f} Hz")
    if r["snr_db"] < 15:
        st.warning("Portante debole: la misura può essere sbagliata. Avvicina il marker o allunga la registrazione.")


def _correction(est):
    st.markdown("#### " + i18n.tr("🛠️ Correzione da inserire a mano in WSJT-X"))
    st.caption("In WSJT-X: File → Settings → Frequencies → Station Information, colonna Offset della banda. Con "
               "l'offset corretto il dial diventa la frequenza vera, in trasmissione e in ricezione. EMELab non scrive "
               "nulla in WSJT-X: lo inserisci tu, dopo aver controllato la stima con una misura diretta.")
    if not est:
        return
    _orange_table([{"Banda": _bl(b), "Offset nominale (MHz)": f"{fe.lo_mhz(b):.6f}",
                    "Errore stimato (Hz)": _v(v["error_hz"]),
                    "Offset corretto (MHz)": f"{fe.wsjtx_offset_mhz(b, v['error_hz']):.6f}"} for b, v in est.items()],
                  ["Errore stimato (Hz)", "Offset corretto (MHz)"])
    _presunto("offset nominale = frequenza della banda meno 144 MHz; se in WSJT-X ne hai già uno diverso, aggiungi a quello "
              "l'errore stimato.")


def _guide():
    lang = i18n.get_lang()
    p = Path(__file__).resolve().parent / f"guida_freqerr_{'it' if lang == 'it' else 'en'}.md"
    with st.expander("📖 Guida: da dove viene l'errore, come misurarlo, come migliorarlo", expanded=False):
        try:
            _st.markdown(p.read_text(encoding="utf-8"))
        except OSError:
            st.info("Guida non trovata.")


# ------------------------------------------------------------------ the tab
def tab(D=None):
    st.subheader("📐 Errore di frequenza della tua stazione")
    st.caption("Stima di quanto la tua stazione è fuori frequenza su ogni banda, dalle decodifiche di WSJT-X "
               "(ALL.TXT) con il Doppler Luna tolto per te e per il corrispondente; poi l'andamento nel tempo, i tuoi "
               "echi, una misura diretta da un WAV e la correzione da inserire. Solo lettura.")
    if D is None:
        from emelab import ui
        D = ui._db()
    me = D.station() or {}
    sets = openems_local.load_settings()
    if me.get("lat") is None:
        st.info("Inserisci il locator della tua stazione nella scheda 🏠 Stazione: serve per il Doppler.")
        _guide()
        return
    rx_all = D.eme_decodes()
    present = sorted({r["band"] for r in rx_all if r.get("band") in fe.BAND_MHZ}, key=lambda b: fe.BAND_MHZ[b])
    cfg = _assumptions(sets, {"list": present or [active.nearest(BANDS, D)],
                              "calls": {r["call"] for r in rx_all if r.get("call")}})
    res, _ = _compute(D, me, cfg)
    est = fe.estimate(res, cfg["refs"], cfg["only_to_me"])
    if not rx_all:
        st.info("Nessuna decodifica da 10 GHz in su: nella scheda 📻 WSJT-X premi «▶️ Segui ALL.TXT in tempo reale» "
                "e EMELab legge tutto lo storico del file.")
    elif not est:
        st.info("Nessuna decodifica utilizzabile: servono corrispondenti con il locator (nel messaggio o in 👥 Stazioni "
                "EME, anche da CALL3.TXT) e un DF entro la finestra delle ipotesi.")
    _summary(est, fe.split_if_lo(est))
    opts = list(est) or [active.nearest(BANDS, D)]
    active.follow("fe_band", active.nearest(opts, D), D)
    if _st.session_state.get("fe_band") not in opts:
        _st.session_state["fe_band"] = opts[0]
    band = st.selectbox("Banda dei grafici", opts, key="fe_band", format_func=_bl)
    if est:
        sess = fe.by_session([r for r in res if not cfg["only_to_me"] or r["to_me"] or r["qso"]])
        _doppler_warning(res, band, cfg)
        _charts(res, est, sess, band)
        _sessions_table(sess, band)
    _echoes(me, band)
    _wav(band)
    _correction(est)
    _guide()
