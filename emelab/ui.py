# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The tabs of EMELab (emelab/app.py): station, setups (dish and feed from a FeedLab project file), new measurement with Sun/Moon positions and weather (UTC), log, expected vs measured,
pointing model, Moon planner and measurement guide. All data stay in a local SQLite file (settings folder);
the personal weather-station address is saved only in the local settings."""
from __future__ import annotations

import html
import math
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
import plotly.graph_objects as go
import streamlit as _st

from emelab import active, autofill, analysis, astro, atmos, bridge, connlog, db as edb, i18n, planner, weather
from emelab.stations import sig
from emelab import settings as openems_local   # same interface: load_settings / save_settings

st = i18n.wrap(_st)
def _bl(band) -> str:
    """Band as shown everywhere: «10GHz», «24GHz»… (internal keys "10G" and ADIF bands stay unchanged)."""
    from emelab.stations import band_label
    return band_label(band)


def _bsk(label):
    from emelab.stations import band_sort_key
    return band_sort_key(label)


def _bands_text(bands) -> str:
    """«10GHz, 24GHz» from band keys, in frequency order."""
    return ", ".join(sorted((_bl(b) for b in bands), key=_bsk))


BANDS = {"10GHz": 10.368, "24GHz": 24.048, "47GHz": 47.088, "76GHz": 76.032, "134GHz": 134.928}


def _db():
    """A fresh connection at every run (Streamlit reruns on other threads; opening SQLite costs ~1 ms)."""
    return edb.DB()


def _fmt(v, f="{:.2f}"):
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f.format(v)


# ------------------------------------------------------------------ station and setups
def _noaa_cb(lon):
    from emelab import solar
    try:
        b = solar.best_15g4(solar.rstn(), lon)
        if not b:
            _st.session_state["em_noaa_msg"] = ("warn", i18n.tr("Nessun valore a 15.4 GHz di buona qualità nelle ultime 36 ore."))
            return
        _st.session_state["em_flux"] = float(b["sfu"])
        x = solar.xray_status()
        msg = (f"{b['sfu']:.0f} SFU · {b['site']} {b['utc']:%Y-%m-%d %H:%M} UTC · GOES {x.get('now', '?')} "
               f"(max 12 h {x.get('max', '?')}) — " + i18n.tr(x.get("advice", "")))
        _st.session_state["em_noaa_msg"] = ("ok" if x.get("ok") else "warn", msg)
    except Exception as e:
        _st.session_state["em_noaa_msg"] = ("err", i18n.tr("NOAA non raggiungibile") + f": {e}")


def _loc_cb():
    """locator typed → latitude and longitude follow (centre of the square)"""
    try:
        _st.session_state["em_lat"], _st.session_state["em_lon"] = astro.locator_to_latlon(_st.session_state.get("em_loc", ""))
        _st.session_state["em_pos_msg"] = None
    except Exception:
        pass


def _latlon_cb():
    """latitude or longitude changed by hand → locator follows"""
    _st.session_state["em_loc"] = astro.latlon_to_locator(_st.session_state["em_lat"], _st.session_state["em_lon"], 6)


def _set_position(lat, lon, source):
    """position chosen on the map or pasted from Google Maps → latitude, longitude, locator and ground height"""
    ss = _st.session_state
    ss["em_lat"], ss["em_lon"] = round(lat, 6), round(lon, 6)
    ss["em_loc"] = astro.latlon_to_locator(lat, lon, 6)
    msg = i18n.tr(source) + f": {lat:.6f}, {lon:.6f} → {astro.latlon_to_locator(lat, lon, 10)}"
    try:
        h = weather.elevation(lat, lon)
        ss["em_h"] = float(round(h))
        ss["em_pos_msg"] = ("ok", msg + " · " + i18n.tr("quota del terreno") + f" {h:.0f} m (Open-Meteo)")
    except Exception:
        ss["em_pos_msg"] = ("warn", msg + " · " + i18n.tr("quota non trovata (serve internet): scrivila a mano"))


def _height_cb(lat, lon):
    try:
        h = weather.elevation(lat, lon)
        _st.session_state["em_h"] = float(round(h))
        _st.session_state["em_h_msg"] = ("ok", i18n.tr("quota del terreno") + f" {h:.0f} m (Open-Meteo)")
    except Exception as e:
        _st.session_state["em_h_msg"] = ("warn", i18n.tr("quota non trovata (serve internet): scrivila a mano") + " — " + i18n.tr(str(e)[:120]))


def _gmaps_cb():
    p = astro.parse_coords(_st.session_state.get("em_gmaps", ""))
    if p is None:
        _st.session_state["em_pos_msg"] = ("err", i18n.tr("Coordinate non riconosciute: in Google Maps fai clic destro sul "
                                                          "punto e poi clic sui numeri in alto per copiarli."))
        return
    _st.session_state["em_gmaps"] = ""
    _set_position(p[0], p[1], "Posizione presa da Google Maps")


def _osm_cb():
    v = _st.session_state.get("em_osm")
    if not isinstance(v, dict) or v.get("t") == _st.session_state.get("em_osm_t"):
        return
    _st.session_state["em_osm_t"] = v.get("t")
    try:
        _set_position(float(v["lat"]), float(v["lon"]), "Posizione presa dalla mappa")
    except (KeyError, TypeError, ValueError):
        pass


def _wx_test_cb():
    from emelab import weather
    url = (_st.session_state.get("em_wxurl") or "").strip()
    if not url:
        _st.session_state["em_wx_msg"] = ("warn", i18n.tr("Scrivi prima l'indirizzo della stazione meteo."))
        return
    try:
        d = weather.station_now(url)
        parts = [f"{d['t_c']:.1f} °C" if d.get("t_c") is not None else None,
                 f"{d['rh']:.0f} %" if d.get("rh") is not None else None,
                 f"{d['p_hpa']:.1f} hPa" if d.get("p_hpa") is not None else None]
        _st.session_state["em_wx_msg"] = ("ok", i18n.tr("Stazione meteo letta") + ": " + " · ".join(x for x in parts if x) +
                                          f" ({d.get('wx_utc', '')})" +
                                          (f" — file: {d['station_file']}"
                                           if d.get("station_file") and d["station_file"] != url else ""))
    except Exception as e:
        _st.session_state["em_wx_msg"] = ("err", i18n.tr("Stazione meteo non letta") + f": {str(e)[:300]}")


def _osm_map(D, lat, lon):
    """OpenStreetMap / terrain / satellite map (locator grid optional) with the station and the EME stations of the directory; a click sets the position"""
    from emelab import osm
    pts = []
    try:
        for x in D.stations():
            if x.get("locator") and x.get("eme"):
                try:
                    pts.append((*astro.locator_to_latlon(x["locator"]), x.get("call") or ""))
                except Exception:
                    pass
    except Exception:
        pass
    osm.station_map(lat, lon, bool(lat or lon), pts[-400:], height=480,
                    me_label=_st.session_state.get("em_call") or i18n.tr("la mia stazione"),
                    hint=i18n.tr("Clic sulla tua parabola per scegliere la posizione"),
                    layer_labels={"map": i18n.tr("Mappa"), "terrain": i18n.tr("Terreno"), "satellite": i18n.tr("Satellite"),
                                  "grid": i18n.tr("Griglia del locator")},
                    key="em_osm", on_change=_osm_cb)
    st.caption("Clic sul punto della parabola: latitudine, longitudine, locator e quota si aggiornano. In alto a destra "
               "scegli Mappa (OpenStreetMap), Terreno (OpenTopoMap) o Satellite (Esri World Imagery) e, se vuoi, la griglia "
               "del locator. Pulsanti + e − per lo zoom, trascina per spostare.")


def _station(D):
    stn = D.station()
    st.subheader("Stazione")
    ss = _st.session_state
    if "em_lat" not in ss:                       # first draw: from the database, or from the locator
        lat0, lon0 = stn.get("lat"), stn.get("lon")
        if (lat0 is None or (not lat0 and not lon0)) and stn.get("locator"):
            try:
                lat0, lon0 = astro.locator_to_latlon(stn["locator"])
            except Exception:
                pass
        ss["em_lat"], ss["em_lon"] = float(lat0 or 0.0), float(lon0 or 0.0)
    ss.setdefault("em_loc", stn.get("locator") or "")
    left, right = st.columns([1, 1])
    with left:
        c = st.columns(2)
        call = c[0].text_input("Nominativo", stn.get("callsign") or "", key="em_call")
        loc = c[1].text_input("Locator", key="em_loc", on_change=_loc_cb,
                              help="es. JN61fs: latitudine e longitudine vanno al centro del quadrato. Per la posizione esatta "
                                   "fai clic sulla mappa o usa Google Maps")
        c = st.columns(2)
        lat = c[0].number_input("Latitudine (°, nord +)", -90.0, 90.0, step=0.0001, format="%.6f", key="em_lat",
                                on_change=_latlon_cb)
        lon = c[1].number_input("Longitudine (°, est +)", -180.0, 180.0, step=0.0001, format="%.6f", key="em_lon",
                                on_change=_latlon_cb)
        st.markdown(i18n.tr("Locator preciso") + f": **{astro.latlon_to_locator(lat, lon, 10)}**" +
                    f" · {astro.latlon_to_locator(lat, lon, 6)}")
        with st.container(border=True):
            st.markdown("**" + i18n.tr("📍 Posizione da Google Maps") + "**")
            g = st.columns([1, 2])
            g[0].link_button("🗺️ Apri Google Maps", f"https://www.google.com/maps/@{lat:.5f},{lon:.5f},17z/data=!3m1!1e3"
                             if (lat or lon) else "https://www.google.com/maps")
            g[1].text_input("Incolla qui le coordinate o il link", key="em_gmaps", on_change=_gmaps_cb,
                            placeholder="41.64581, 12.62503", label_visibility="collapsed")
            st.caption("In Google Maps fai clic destro sulla tua parabola: le coordinate compaiono in alto nel menu, un clic "
                       "le copia. Incollale qui e premi Invio: latitudine, longitudine e locator si aggiornano. Va bene anche "
                       "il link della pagina.")
            if ss.get("em_pos_msg"):
                kind, msg = ss["em_pos_msg"]
                (st.success if kind == "ok" else st.warning if kind == "warn" else st.error)(msg)
    with right:
        _osm_map(D, lat, lon)
    c = st.columns(4, vertical_alignment="bottom")
    ss.setdefault("em_h", float(stn.get("height_m") or 0.0))
    if not ss["em_h"] and (lat or lon) and not ss.get("em_h_auto"):
        ss["em_h_auto"] = True                   # height still 0 with a known position: ask once per session
        try:
            ss["em_h"] = float(round(weather.elevation(lat, lon)))
        except Exception:
            pass
    h = c[0].number_input("Quota (m s.l.m.)", -100.0, 5000.0, step=1.0, key="em_h",
                          help="si riempie da sola dopo un clic sulla mappa o le coordinate di Google Maps (quota del terreno "
                               "da Open-Meteo, modello Copernicus a 90 m): correggila se serve")
    c[0].button("⛰️ Quota dal punto", key="em_h_get", on_click=_height_cb, args=(lat, lon), disabled=not (lat or lon),
                help="chiede a Open-Meteo la quota del terreno nel punto di latitudine e longitudine qui sopra")
    sets = openems_local.load_settings()
    url = c[1].text_input("Stazione meteo personale (facoltativa)", sets.get("emelab_wx_url", ""), key="em_wxurl",
                          help="indirizzo del tuo sito Meteotemplate / Cumulus / Weather Display, oppure del file dati. "
                               "Resta salvato solo su questo PC")
    c[1].button("🌡️ Prova la stazione meteo", key="em_wxtest", on_click=_wx_test_cb,
                help="legge adesso temperatura, umidità e pressione dall'indirizzo scritto sopra")
    flux = c[2].number_input("Flusso solare a 15.4 GHz (SFU)", 300.0, 3000.0, float(sets.get("emelab_flux", 550.0)), 10.0,
                             key="em_flux", help="valore del giorno dagli osservatori RSTN (San Vito, Learmonth, Sagamore "
                                                 "Hill, Palehua) pubblicato da NOAA SWPC; serve per il rumore solare atteso")
    c[2].button("📡 Prendi da NOAA", key="em_noaa", on_click=_noaa_cb, args=(lon,),
                help="valore di oggi a 15.4 GHz dall'osservatorio RSTN più vicino in longitudine (San Vito per l'Europa) "
                     "e stato dei brillamenti GOES")
    if ss.get("em_h_msg"):
        kind, msg = ss["em_h_msg"]
        (st.success if kind == "ok" else st.warning)(msg)
    if _st.session_state.get("em_noaa_msg"):
        kind, msg = _st.session_state["em_noaa_msg"]
        (st.success if kind == "ok" else st.warning if kind == "warn" else st.error)(msg)
    if _st.session_state.get("em_wx_msg"):
        kind, msg = _st.session_state["em_wx_msg"]
        (st.success if kind == "ok" else st.warning if kind == "warn" else st.error)(msg)
    if c[3].button("💾 Salva stazione", key="em_save_st"):
        D.save_station(callsign=call.strip().upper(), locator=loc.strip(), lat=lat, lon=lon, height_m=h)
        openems_local.save_settings(emelab_wx_url=url.strip(), emelab_flux=flux)
        st.success("Stazione salvata (solo su questo PC).")
    _horizon_editor("stn_hz")
    from emelab import ui_transverters
    ui_transverters.box()
    st.caption("Tutti i dati di EMELab (stazione, configurazioni, misure, indirizzo della stazione meteo) restano in un file sul "
               "tuo PC e non vengono mai inviati. Escono solo le richieste a internet: il meteo riceve coordinate e ora, la "
               "mappa scarica le immagini da OpenStreetMap, OpenTopoMap o Esri (che vedono la zona mostrata), la quota riceve solo il punto "
               "della stazione (Open-Meteo). Senza internet la mappa resta vuota: scrivi coordinate e quota a mano.")


def _setups(D):
    st.subheader("Configurazioni per banda")
    st.caption("Una configurazione per ogni banda: parabola, feed, perdite, preamplificatore/transverter e potenza. Il pulsante "
               "«Carica file di progetto FeedLab» prende parabola, feed e risultati (guadagno, efficienza, spillover, taper) "
               "dal file salvato da FeedLab, senza ricalcolarli.")
    active.selector(D, st, "as_setups")
    st.divider()
    c = st.columns(4)
    active.follow("em_setup_band", active.nearest(BANDS, D, BANDS.get), D)
    band_l = c[0].selectbox("Banda", list(BANDS), key="em_setup_band")
    band = BANDS[band_l]
    name = c[1].text_input("Nome della configurazione", f"{band_l} — 2.4 m", key="em_setup_name")
    nf = c[2].number_input("NF preamplificatore / transverter (dB)", 0.2, 10.0, 1.5 if band < 30 else 3.0, 0.1, key="em_nf")
    line = c[3].number_input("Perdite feed → LNA (dB)", 0.0, 5.0, 0.2, 0.05, key="em_line",
                             help="relè, guida, adattatori tra il feed e l'ingresso del preamplificatore")
    c = st.columns(4)
    txw = c[0].number_input("Potenza TX al feed (W)", 0.0, 2000.0, 20.0, 1.0, key="em_txw")
    rms = c[1].number_input("Superficie della parabola, errore RMS (mm)", 0.0, 3.0, 0.3, 0.05, key="em_rms",
                            help="perdita di Ruze: a 47 GHz 0.3 mm RMS costano circa 1.5 dB")
    hp = c[2].number_input("Larghezza del fascio misurata (°, 0 = calcolata)", 0.0, 5.0, 0.0, 0.01, key="em_hpbw",
                           help="dal transito del sole: durata a −3 dB × 0.25°/min × cos(dec)")
    extra = {"nf_db": nf, "line_loss_db": line, "tx_w": txw, "rms_mm": rms, "hpbw_deg": hp or None}
    b = st.columns(3, vertical_alignment="bottom")
    up = b[0].file_uploader("📂 Carica file di progetto FeedLab", type=["json"], key="em_proj_up",
                            help="il file .feedlab.json salvato da FeedLab (scheda 📦 Output di progetto): parabola, feed e "
                                 "risultati già calcolati per la sua banda")
    proj = None
    if up is not None:
        try:
            proj = bridge.load_project(up.getvalue())
        except Exception as e:
            st.error(i18n.tr("File non valido") + f": {e}")
    elif b[0].button("📥 Ultimo progetto aperto in FeedLab", key="em_last_fl",
                     help="il progetto che FeedLab tiene aggiornato su questo PC"):
        proj = bridge.latest_feedlab_project()
        if proj is None:
            st.warning("Nessun progetto da FeedLab: apri FeedLab e completa banda, parabola, feed e materiale.")
    if proj is not None:
        st.caption(i18n.tr("Progetto FeedLab") + ": " + bridge.describe(proj))
        if st.button("💾 Salva configurazione dal progetto", key="em_proj_save", type="primary"):
            band_p = float(proj["inputs"]["f_ghz"])
            D.save_setup(name if abs(band_p - band) < 0.5 else f"{band_p:.4f} GHz — {proj['inputs'].get('feed_name', '')}",
                         band_p, bridge.setup_from_project(proj, extra))
            st.success("Configurazione salvata dal progetto FeedLab.")
    with b[1].popover("✍️ Inserisci a mano"):
        Dm = st.number_input("Diametro della parabola (m)", 0.3, 20.0, 2.4, 0.05, key="em_m_D")
        eta = st.number_input("Efficienza d'apertura (%)", 20.0, 90.0, 60.0, 1.0, key="em_m_eta")
        et = st.number_input("Taper al bordo (dB)", 5.0, 25.0, 12.0, 0.5, key="em_m_et")
        if st.button("💾 Salva configurazione", key="em_m_save"):
            lam = 299.792458 / band
            g = 10 * math.log10(eta / 100 * (math.pi * Dm * 1000 / lam) ** 2)
            D.save_setup(name, band, {"band_ghz": band, "D_m": Dm, "eta_ap": eta / 100, "gain_dbi": g, "edge_taper_db": et,
                                      "spill": 0.9, "ground_frac": 0.25, "source": "manuale", **extra})
            st.success("Configurazione salvata.")
    rows = D.setups()
    if rows:
        st.dataframe([{"ID": r["id"], "Nome": r["name"], "Banda": _bl(r["band_ghz"]), "Parabola (m)": r.get("D_m"),
                       "Guadagno (dBi)": round(r.get("gain_dbi", 0), 2), "Efficienza (%)": round(100 * r.get("eta_ap", 0), 1),
                       "Taper (dB)": round(r.get("edge_taper_db", 0), 1), "NF (dB)": r.get("nf_db"),
                       "Perdite (dB)": r.get("line_loss_db"), "TX (W)": r.get("tx_w"), "Origine": r.get("source")}
                      for r in rows], hide_index=True, width="stretch")
        dl = st.selectbox("Elimina configurazione", [None] + [r["id"] for r in rows], key="em_del_setup",
                          format_func=lambda i: "—" if i is None else next(r["name"] for r in rows if r["id"] == i))
        if dl and st.button("🗑️ Elimina", key="em_del_setup_btn"):
            D.delete_setup(dl)
            st.rerun()
    _history_editor(D)


def _lang_key() -> str:
    """Suffix for the keys of editable tables, whose headers change with the language."""
    return "" if i18n.get_lang() == "it" else "_" + i18n.get_lang()


def _editor_rows(rows):
    """An editable table shown in the current language (headers and words); _editor_back reads it back in Italian."""
    import pandas as pd
    if i18n.get_lang() == "it":
        return pd.DataFrame(rows)
    return pd.DataFrame([{i18n.tr(k): (i18n.tr(v) if isinstance(v, str) else v) for k, v in r.items()} for r in rows])


def _blank_cols(df):
    """Number columns with empty cells become text columns: the editor shows a blank there, never "None".
    Returns the table and the column_config that keeps those columns editable; _num reads them back."""
    import pandas as pd
    cfg = {}
    for c in df.columns:
        v = df[c]
        if v.isna().any() and not v.dropna().map(lambda x: isinstance(x, str)).any():
            df[c] = v.map(lambda x: "" if x is None or pd.isna(x) else f"{x:g}").astype(object)
            cfg[c] = _st.column_config.TextColumn(c, alignment="right")
    return df, cfg


def _num(v):
    """A number typed in an editable table (float, text or empty) → float, or None when empty or not a number."""
    try:
        f = float(str(v).replace(",", ".")) if v is not None and str(v).strip() not in ("", "None", "nan") else None
    except ValueError:
        return None
    return None if f is None or f != f else f


def _editor_back(ed, cols):
    if i18n.get_lang() == "it":
        return ed.to_dict("records")
    names = {i18n.tr(c): c for c in cols}
    kinds = {i18n.tr(k): k for k in ("passivo", "attivo")}
    return [{names.get(k, k): (kinds.get(v, v) if names.get(k) == "Tipo" else v) for k, v in r.items()}
            for r in ed.to_dict("records")]


def _history_editor(D):
    import pandas as pd
    from emelab import dx
    st.divider()
    st.subheader("📜 Storico della stazione")
    st.caption("Quale parabola, potenza e ricevitore hai usato su ogni banda e da quando. EMELab usa il periodo giusto per "
               "ogni QSO quando confronta i rapporti con la teoria e impara la correzione della tua stazione periodo per "
               "periodo. Ogni riga vale dalla sua data fino alla riga successiva.")
    active.follow("hist_band", active.nearest(dx.BAND_GHZ, D, dx.BAND_GHZ.get), D)
    band = st.selectbox("Banda", list(dx.BAND_GHZ), key="hist_band", format_func=_bl)
    rows = D.history(band)
    df = pd.DataFrame([{"Dal (data)": (r["from_utc"] or "")[:10], "Parabola (m)": r.get("dish_m"),
                        "Tipo": "offset" if r.get("dish_kind") == "offset" else "fuoco primario",
                        "Efficienza (%)": round(100 * r["eta"], 1) if r.get("eta") else None, "Potenza al feed (W)": r.get("power_w"),
                        "NF ricevitore (dB)": r.get("nf_db"), "Perdite prima dell'LNA (dB)": r.get("line_loss_db"),
                        "Polarizzazione": r.get("pol") or "V", "Note": r.get("notes") or ""} for r in rows]
                      or [{"Dal (data)": "", "Parabola (m)": None, "Tipo": "offset", "Efficienza (%)": None,
                           "Potenza al feed (W)": None, "NF ricevitore (dB)": None, "Perdite prima dell'LNA (dB)": None,
                           "Polarizzazione": "V", "Note": ""}])
    nums = ["Parabola (m)", "Efficienza (%)", "Potenza al feed (W)", "NF ricevitore (dB)", "Perdite prima dell'LNA (dB)"]
    df[nums] = df[nums].astype(float)                        # an empty number is an empty cell, not «None»
    names = {c: i18n.tr(c) for c in df.columns}              # headers in the current language, read back in Italian
    prime = i18n.tr("fuoco primario")
    if i18n.get_lang() != "it":
        df = df.rename(columns=names).replace({names["Tipo"]: {"fuoco primario": prime}})
    ed = st.data_editor(df, num_rows="dynamic", hide_index=True, width="stretch", key=f"hist_ed_{band}" + _lang_key(),
                        column_config={names["Dal (data)"]: st.column_config.TextColumn(help=i18n.tr("AAAA-MM-GG (UTC)")),
                                       names["Tipo"]: st.column_config.SelectboxColumn(options=["offset", prime]),
                                       names["Polarizzazione"]: st.column_config.SelectboxColumn(options=["V", "H", "HV"])})
    if i18n.get_lang() != "it":
        ed = ed.rename(columns={v: k for k, v in names.items()})
    if st.button("💾 Salva lo storico della banda", key="hist_save"):
        out, bad = [], []
        for r in ed.to_dict("records"):
            d = str(r.get("Dal (data)") or "").strip()
            if not d:
                continue
            try:
                t = datetime.fromisoformat(d[:10]).replace(tzinfo=timezone.utc)
            except ValueError:
                bad.append(d)
                continue
            num = lambda k: None if r.get(k) is None or (isinstance(r.get(k), float) and r.get(k) != r.get(k)) else float(r[k])
            out.append({"from_utc": t, "dish_m": num("Parabola (m)"), "dish_kind": "offset" if r.get("Tipo") == "offset" else "prime",
                        "eta": (num("Efficienza (%)") or 0) / 100 or None, "power_w": num("Potenza al feed (W)"),
                        "nf_db": num("NF ricevitore (dB)"), "line_loss_db": num("Perdite prima dell'LNA (dB)"),
                        "pol": r.get("Polarizzazione") or None, "notes": r.get("Note") or None})
        if bad:
            st.error(i18n.tr("Date non valide (usa AAAA-MM-GG)") + ": " + ", ".join(bad))
        else:
            D.save_history(band, out)
            _st.session_state.pop("em_off_key", None)
            st.success("Storico salvato.")


# ------------------------------------------------------------------ new measurement
def _wx_fetch(src, stn, dt):
    url = openems_local.load_settings().get("emelab_wx_url", "")
    try:
        if src == "station":
            if not url:
                st.warning("Inserisci l'indirizzo della tua stazione meteo nella sezione Stazione.")
                return
            w = weather.station_now(url)
        else:
            w = weather.open_meteo(stn["lat"], stn["lon"], dt)
        for k in ("t_c", "rh", "p_hpa", "wind_ms", "rain_mmh", "cloud_pct"):
            if w.get(k) is not None:
                _st.session_state[f"em_wx_{k}"] = float(w[k])
        _st.session_state["em_wx_src"] = w.get("wx_source")
        _st.session_state["em_wx_utc"] = w.get("wx_utc")
    except Exception as e:
        st.error(i18n.tr("Meteo non disponibile") + f": {e}")


def _autofill_cb(D):
    """⚡ Read the dish, weather and WSJT-X now and put the values in the form (they stay editable)."""
    from emelab import autofill
    stn, sets = D.station(), D.setups()
    cfg = openems_local.load_settings()
    from emelab import dish
    mon = dish.get() if dish.linked() else None
    svc = _wsjtx_service()
    now = datetime.now(timezone.utc)
    r = autofill.collect(stn, cfg, now, dd_monitor=mon, wsjtx_status=dict(svc.status or {}), wsjtx_seen=svc.last_seen, now=now)
    ss = _st.session_state
    ss["em_n_date"], ss["em_n_time"] = now.date(), now.time().replace(second=0, microsecond=0)
    for k, v in r["fields"].items():
        if k.startswith("wx_") and k not in ("wx_source", "wx_utc"):
            ss["em_" + k] = v
    if r["fields"].get("wx_source"):
        ss["em_wx_src"], ss["em_wx_utc"] = r["fields"]["wx_source"], r["fields"].get("wx_utc")
    wj = r["extra"].get("wsjtx")
    if wj:
        sid = autofill.setup_for_band(sets, wj["freq_mhz"], ss.get("em_n_setup"))
        if sid is not None:
            ss["em_n_setup"] = sid
    dd = r["extra"].get("driverdish")
    if dd:
        sky = astro.sky(now, stn["lat"], stn["lon"], stn.get("height_m") or 0.0)
        k = autofill.target_kind(dd.get("target")) or ss.get("em_n_kind")
        src = {"sun": sky.sun, "moon": sky.moon}.get(k)
        d = autofill.from_dish(dd, {"az": src.az, "el": src.el, "el_radio": src.el_radio} if src else None)
        lim = {"az_read": (0.0, 360.0), "el_read": (-5.0, 95.0), "az_off": (-10.0, 10.0), "el_off": (-10.0, 10.0)}
        names = {"az_read": "em_n_azr", "el_read": "em_n_elr", "az_off": "em_n_azo", "el_off": "em_n_elo"}
        for f, (lo, hi) in lim.items():
            v = d["fields"].get(f)
            if v is not None and lo <= v <= hi:
                ss[names[f]] = float(v)
        if d["fields"].get("kind"):
            ss["em_n_kind"] = d["fields"]["kind"]
        r["extra"]["driverdish"] = dict(dd, **d["extra"])
    ss["em_af"] = r


def _autofill_box(D, dt, setup):
    """Controls and summary of the automatic reading."""
    from emelab import autofill
    cfg = openems_local.load_settings()
    c = st.columns([1.6, 2.4])
    c[0].button("⚡ Leggi tutto adesso", key="em_af_btn", on_click=_autofill_cb, args=(D,), type="primary",
                help="Ora UTC, posizione della parabola, meteo, frequenza di WSJT-X. "
                     "I valori restano modificabili prima di registrare.")
    auto = c[1].checkbox("Leggi in automatico quando apro la scheda", bool(cfg.get("em_autofill", True)), key="em_af_auto")
    if auto != bool(cfg.get("em_autofill", True)):
        openems_local.save_settings(em_autofill=bool(auto))
    r = _st.session_state.get("em_af")
    if not r:
        st.caption("Solo lettura: da qui la parabola non si muove.")
        return None
    ok = {"parabola": "🛰️", "meteo": "🌡️", "WSJT-X": "📻"}
    st.caption(" · ".join(f"{ok.get(s, '')} {i18n.tr(s)} {'✅' if good else '⚠️'} {i18n.tr(txt)}" for s, good, txt in r["report"])
               + f" — {r['utc'].replace('T', ' ').replace('Z', '')} UTC")
    x = r["extra"]
    dd, wj = x.get("driverdish"), x.get("wsjtx")
    cols = st.columns(4)
    if dd:
        cols[0].metric("Parabola AZ / EL", f"{_fmt(dd.get('dish_az'), '{:.2f}')}° / {_fmt(dd.get('dish_el'), '{:.2f}')}°",
                       help=i18n.tr("Bersaglio") + f": {dd.get('target') or '—'} · "
                            + ("TRACKING ON" if dd.get("tracking") else "TRACKING OFF" if dd.get("tracking") is False else ""))
        cols[1].metric("Errore di puntamento", _fmt(dd.get("err_deg"), "{:.3f}°"),
                       help=f"AZ {_fmt(dd.get('err_az'), '{:+z.3f}')}° · EL {_fmt(dd.get('err_el'), '{:+z.3f}')}°")
        if dd.get("dish_minus_calc_az") is not None:
            cols[2].metric("Parabola − posizione EMELab", f"{dd['dish_minus_calc_az']:+z.3f}° / {dd['dish_minus_calc_el']:+z.3f}°",
                           help="AZ / EL: differenza tra la posizione letta dal Controller e quella calcolata da EMELab "
                                "(con rifrazione radio) per la sorgente misurata")
    if wj:
        cols[3].metric("Frequenza WSJT-X", f"{wj['freq_mhz']:.3f} MHz", help=f"{wj.get('band_label') or ''} {wj.get('mode') or ''}")
        if wj.get("band") and stations_band(setup) != wj["band"]:
            st.warning(i18n.tr("WSJT-X è su un'altra banda rispetto alla configurazione scelta") +
                       f": {wj.get('band_label')} ≠ {_bl(setup['band_ghz'])}")
    a = autofill.age_s(r["utc"], dt)
    if a is not None and a > 300:
        st.warning(i18n.tr("I dati automatici sono stati letti a un'ora diversa da quella della misura") +
                   f" ({a / 60:.0f} min): " + i18n.tr("premi di nuovo ⚡ Leggi tutto adesso."))
    return dict(x, age_s=round(a, 1) if a is not None else None)


def _utc_txt(t) -> str:
    """2026-12-22T21:16:00Z → 2026-12-22 21:16 UTC; «—» when there is no time."""
    return f"{str(t)[:16].replace('T', ' ')} UTC" if t else "—"


def _extra_with_y(auto_x):
    x = dict(auto_x or {})
    cold, hot = _st.session_state.get("em_y_cold"), _st.session_state.get("em_y_hot")
    if cold or hot:
        from emelab import autofill
        x["y_capture"] = {"cold": cold, "hot": hot,
                          "y_db": autofill.y_delta((cold or {}).get("db"), (hot or {}).get("db"))}
        if (hot or {}).get("source") == "SDR Console" and _st.session_state.get("em_y_sdrc"):
            x["y_capture"]["sdr_console"] = _st.session_state["em_y_sdrc"]
    return x


def _y_click_cb(which, kind):
    """❄️ / ☀️🌙⛰️ click: keep the level in the box as cold sky or as the source, and compute Y = hot − cold."""
    from emelab import autofill
    ss = _st.session_state
    lvl = ss.get("em_y_level")
    if lvl is None:
        ss["em_y_msg"] = "Scrivi prima il livello letto (dB)."
        return
    cap = autofill.capture(lvl, datetime.now(timezone.utc), ss.get("em_n_azr"), ss.get("em_n_elr"),
                           ss.get("em_y_level_src") or "manuale")
    if which == "cold":
        ss["em_y_cold"] = cap
    else:
        ss["em_y_hot"] = dict(cap, kind=kind)
    ss.pop("em_y_msg", None)
    y = autofill.y_delta((ss.get("em_y_cold") or {}).get("db"), (ss.get("em_y_hot") or {}).get("db"))
    if y is not None and -5.0 <= y <= 40.0:
        ss["em_n_y"] = y


def _y_capture_box(kind):
    """Y by two clicks: the receiver level on cold sky, then on the Sun / Moon / ground; the delta goes in «Y misurato»."""
    from emelab import autofill
    if kind not in autofill.HOT_KINDS:
        return None
    ss = _st.session_state
    st.markdown("**" + i18n.tr("📶 Y in due clic: cielo freddo → sorgente") + "**")
    c = st.columns([1.3, 1.3, 1.6, 1.4], vertical_alignment="bottom")
    c[0].number_input("Livello letto (dB)", -200.0, 200.0, None, 0.01, key="em_y_level",
                      help="RMS del ricevitore (SpectraVue, SigDigger, radiometro…) nel momento del clic")
    c[1].button("❄️ Questo è cielo freddo", key="em_y_cold_btn", on_click=_y_click_cb, args=("cold", kind))
    hot = {"sun": "☀️ Questo è Sole (SN)", "moon": "🌙 Questo è Luna (MN)", "ground": "⛰️ Questo è Terra (GND)"}[kind]
    c[2].button(hot, key="em_y_hot_btn", on_click=_y_click_cb, args=("hot", kind))
    if c[3].button("↺ Azzera", key="em_y_reset"):
        for k in ("em_y_cold", "em_y_hot", "em_y_msg"):
            ss.pop(k, None)
        st.rerun()
    if ss.get("em_y_msg"):
        st.warning(ss["em_y_msg"])
    cold, hot_c = ss.get("em_y_cold"), ss.get("em_y_hot")
    cols = st.columns(3)
    cols[0].metric("Cielo freddo", _fmt((cold or {}).get("db"), "{:.2f} dB"),
                   help=(cold or {}).get("utc", "").replace("T", " ").replace("Z", " UTC") or None)
    cols[1].metric(autofill.HOT_SHORT[kind], _fmt((hot_c or {}).get("db"), "{:.2f} dB"),
                   help=(hot_c or {}).get("utc", "").replace("T", " ").replace("Z", " UTC") or None)
    y = autofill.y_delta((cold or {}).get("db"), (hot_c or {}).get("db"))
    cols[2].metric("Delta Y", _fmt(y, "{:+z.2f} dB"))
    if hot_c and hot_c.get("kind") != kind:
        st.caption("Il secondo clic era su un'altra sorgente: ripetilo.")
    _sdrc_box(kind)
    return {"cold": cold, "hot": hot_c, "y_db": y} if (cold or hot_c) else None


def _naive(t):
    return t.astimezone(timezone.utc).replace(tzinfo=None)


def _sdrc_load(r, name):
    from emelab import sdrconsole
    ss = _st.session_state
    if not r["samples"]:
        ss["em_sdrc_msg"] = i18n.tr("Nessun dato nel file") + f": {name}"
        return
    w = sdrconsole.auto_windows(r["samples"])
    ss["em_sdrc"] = dict(r, name=name)
    ss["em_sdrc_cold"] = tuple(_naive(t) for t in w["cold"])
    ss["em_sdrc_hot"] = tuple(_naive(t) for t in w["hot"])
    ss.pop("em_sdrc_msg", None)


def _sdrc_latest_cb():
    from emelab import sdrconsole
    folder = (_st.session_state.get("em_sdrc_dir") or "").strip()
    openems_local.save_settings(sdrc_dir=folder)
    f = sdrconsole.latest_csv(folder) if folder else None
    if f is None:
        _st.session_state["em_sdrc_msg"] = i18n.tr("Nessun CSV nella cartella") + f": {folder or '—'}"
        return
    try:
        _sdrc_load(sdrconsole.read(f), f.name)
    except OSError as e:
        _st.session_state["em_sdrc_msg"] = str(e)


def _sdrc_use_cb(kind, res):
    """✅ The two windows become the cold-sky and source readings, Y goes in the form and the time is the source's."""
    from emelab import autofill
    ss = _st.session_state
    r = ss.get("em_sdrc") or {}
    def cap(st_, extra):
        mid = st_["from"] + (st_["to"] - st_["from"]) / 2
        return dict(autofill.capture(st_["db"], mid, source="SDR Console"), sd=st_["sd"], n=st_["n"],
                    window=[edb.iso_utc(st_["from"]), edb.iso_utc(st_["to"])], **extra)
    ss["em_y_cold"] = cap(res["cold"], {})
    ss["em_y_hot"] = cap(res["hot"], {"kind": kind})
    ss["em_y_sdrc"] = {"file": r.get("name"), "program": r.get("meta", {}).get("program"), "unit": r.get("unit"),
                       "y_err_db": res.get("y_err"), "noise_sd_db": res.get("noise_sd")}
    if res["y_db"] is not None and -5.0 <= res["y_db"] <= 40.0:
        ss["em_n_y"] = res["y_db"]
    t = res["hot"]["from"] + (res["hot"]["to"] - res["hot"]["from"]) / 2
    ss["em_n_date"], ss["em_n_time"] = t.date(), t.time().replace(second=0, microsecond=0)


def _sdrc_box(kind):
    """Y from the Continuum CSV exported by SDR Console: windows on cold sky and on the source, chosen on the plot."""
    from emelab import sdrconsole
    ss = _st.session_state
    with st.expander(i18n.tr("📂 Y dal CSV di SDR Console (Continuum)"), expanded=bool(ss.get("em_sdrc"))):
        st.caption("In SDR Console: View → Spectrum → Signal History (o il modo Continuum), pulsante «…», esporta in CSV. "
                   "Registra cielo freddo e sorgente nella stessa esportazione. EMELab legge solo il file.")
        ss.setdefault("em_sdrc_dir", openems_local.load_settings().get("sdrc_dir", ""))
        c = st.columns([3, 1.4], vertical_alignment="bottom")
        c[0].text_input("Cartella dei CSV di SDR Console", key="em_sdrc_dir", help="es. C:\\Claude.ai\\SDR Console")
        c[1].button("📥 Carica l'ultimo CSV", key="em_sdrc_latest", on_click=_sdrc_latest_cb)
        up = st.file_uploader("oppure scegli il file", type=["csv"], key="em_sdrc_up")
        if up is not None and (ss.get("em_sdrc") or {}).get("name") != up.name:
            _sdrc_load(sdrconsole.parse(up.getvalue().decode("utf-8", "replace")), up.name)
        if ss.get("em_sdrc_msg"):
            st.warning(ss["em_sdrc_msg"])
        r = ss.get("em_sdrc")
        if not r:
            return
        smp = r["samples"]
        t0, t1 = _naive(smp[0][0]), _naive(smp[-1][0])
        st.caption(f"{r['name']} · {r['meta'].get('program', 'SDR Console')} · {len(smp)} " + i18n.tr("campioni") +
                   f" · {t0:%Y-%m-%d %H:%M:%S} → {t1:%H:%M:%S} UTC · {r.get('unit')}")
        if t1 <= t0:
            st.warning("Il file contiene un solo istante.")
            return
        c = st.columns(2)
        cold_w = c[0].slider("❄️ Finestra cielo freddo (UTC)", t0, t1, key="em_sdrc_cold", format="HH:mm:ss",
                             step=timedelta(seconds=1))
        hot_w = c[1].slider("Finestra sorgente (UTC)", t0, t1, key="em_sdrc_hot", format="HH:mm:ss",
                            step=timedelta(seconds=1))
        utc = lambda w: tuple(t.replace(tzinfo=timezone.utc) for t in w)
        res = sdrconsole.y_from(smp, utc(cold_w), utc(hot_w))
        sm = sdrconsole.smooth(smp, 1.0)
        fig = go.Figure(go.Scatter(x=[_naive(t) for t, _ in sm], y=[v for _, v in sm], mode="lines",
                                   name=i18n.tr("livello (media 1 s)"), line=dict(color="#4c78a8")))
        for w, col in ((cold_w, "rgba(76,120,168,0.18)"), (hot_w, "rgba(245,133,24,0.22)")):
            fig.add_vrect(x0=w[0], x1=w[1], fillcolor=col, line_width=0)
        fig.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10), xaxis_title="UTC",
                          yaxis_title=r.get("unit") or "dB", showlegend=False)
        st.plotly_chart(fig, width="stretch", key="em_sdrc_fig")
        cols = st.columns(3)
        cols[0].metric("Cielo freddo", _fmt((res["cold"] or {}).get("db"), "{:.2f}") + f" {r.get('unit') or 'dB'}",
                       help=f"σ {_fmt((res['cold'] or {}).get('sd'), '{:.2f}')} dB · n {(res['cold'] or {}).get('n', 0)}")
        cols[1].metric("Sorgente", _fmt((res["hot"] or {}).get("db"), "{:.2f}") + f" {r.get('unit') or 'dB'}",
                       help=f"σ {_fmt((res['hot'] or {}).get('sd'), '{:.2f}')} dB · n {(res['hot'] or {}).get('n', 0)}")
        cols[2].metric("Y dal CSV", _fmt(res["y_db"], "{:+z.2f} dB") +
                       (f" ± {res['y_err']:.2f}" if res.get("y_err") is not None else ""))
        if res["y_db"] is not None and abs(res["y_db"]) < 3 * res.get("noise_sd", 0):
            st.warning(i18n.tr("La differenza è dentro il rumore del ricevitore: nel file c'è davvero il passaggio dal cielo "
                               "freddo alla sorgente?"))
        st.button("✅ Usa questi valori per Y", key="em_sdrc_use", on_click=_sdrc_use_cb, args=(kind, res),
                  disabled=res["y_db"] is None, type="primary")



def stations_band(setup) -> str | None:
    from emelab import stations
    return stations.band_of(float(setup["band_ghz"]) * 1000.0)


def _noise_autofill():
    """A Y just measured in ☀️ Sun/Moon Noise (this app or the test app) fills the form once, with a note."""
    from emelab import ui_noise
    rec = ui_noise.load_last()
    ss = _st.session_state
    if rec and rec["t"] != ss.get("em_noise_applied"):
        ui_noise.fill_new(ss, rec)
        ss["em_noise_msg"] = rec
    m = ss.get("em_noise_msg")
    if m:
        st.info("☀️ Sun/Moon Noise: Y " + f"{m['y_db']:.2f} ± {m['y_err']:.2f} dB · " +
                i18n.tr("compilato da Sun/Moon Noise") + f" ({m['hot']['utc'][11:19]} UTC)")


def _new(D, tab_open: bool | None = None):
    stn = D.station()
    sets = D.setups()
    if not stn.get("lat") and not stn.get("lon"):
        st.info("Inserisci e salva prima la stazione (posizione) nella sezione Stazione e configurazioni.")
        return
    if not sets:
        st.info("Crea prima una configurazione per la banda (sezione Stazione e configurazioni).")
        return
    # automatic reading each time the tab is opened (once per session when Streamlit does not tell the active tab)
    was = _st.session_state.get("em_af_was_open")
    _st.session_state["em_af_was_open"] = tab_open
    opened = (tab_open is True and was is not True) or (tab_open is None and was is None and "em_af" not in _st.session_state)
    if opened:
        if openems_local.load_settings().get("em_autofill", True):
            with st.spinner("Lettura di parabola, meteo e WSJT-X…"):
                _autofill_cb(D)
    _noise_autofill()
    now = datetime.now(timezone.utc)
    c = st.columns(4)
    active.follow("em_n_setup", active.setup(D)["id"] if active.setup(D) else None, D)
    sid = c[0].selectbox("Configurazione", [s["id"] for s in sets], key="em_n_setup",
                         format_func=lambda i: next(s["name"] for s in sets if s["id"] == i))
    setup = next(s for s in sets if s["id"] == sid)
    _st.session_state.setdefault("em_n_date", now.date())          # set by ⚡ too: no default value on the widgets
    _st.session_state.setdefault("em_n_time", now.time().replace(second=0, microsecond=0))
    d0 = c[1].date_input("Data (UTC)", key="em_n_date", format="DD/MM/YYYY")
    t0 = c[2].time_input("Ora (UTC)", key="em_n_time", step=60)
    if "em_n_kind" not in _st.session_state:          # by night the Moon is the natural default
        _now = astro.sky(now, stn["lat"], stn["lon"], stn.get("height_m") or 0.0)
        _st.session_state["em_n_kind"] = "sun" if _now.sun.el > 3 else "moon" if _now.moon.el > 3 else "cold_sky"
    kind = c[3].selectbox("Tipo di misura", list(edb.KINDS), key="em_n_kind", format_func=lambda k: edb.KINDS[k])
    dt = datetime.combine(d0, t0).replace(tzinfo=timezone.utc)
    st.caption(f"⏱️ {dt:%Y-%m-%d %H:%M} UTC")
    auto_x = _autofill_box(D, dt, setup)
    _y_capture_box(kind)
    c = st.columns(4)
    y = c[0].number_input("Y misurato (dB)", -5.0, 40.0, None, 0.05, key="em_n_y",
                          help="sole/luna/terra: rapporto tra rumore sulla sorgente e cielo freddo")
    snr = c[1].number_input("SNR (dB)", -40.0, 60.0, None, 0.1, key="em_n_snr", help="eco o segnale: SNR letto dal programma")
    val = c[2].number_input("Altro valore", value=None, key="em_n_val", help="es. livello in dBm, spostamento del feed in mm")
    unit = c[3].text_input("Unità", "", key="em_n_unit")
    c = st.columns(5)
    azr = c[0].number_input("AZ letto (°)", 0.0, 360.0, None, 0.01, key="em_n_azr")
    elr = c[1].number_input("EL letto (°)", -5.0, 95.0, None, 0.01, key="em_n_elr")
    azo = c[2].number_input("Correzione AZ al picco (°)", -10.0, 10.0, None, 0.005, key="em_n_azo",
                            help="correzione che hai dovuto dare rispetto alla posizione calcolata per avere il massimo")
    elo = c[3].number_input("Correzione EL al picco (°)", -10.0, 10.0, None, 0.005, key="em_n_elo")
    partner = c[4].text_input("Stazione corrispondente", "", key="em_n_partner", help="nominativo e locator, per eco/QSO")
    st.markdown("**Meteo al momento della misura**")
    b = st.columns(3, vertical_alignment="center")
    if b[0].button("🌡️ Dalla mia stazione", key="em_wx_st"):
        _wx_fetch("station", stn, dt)
    if b[1].button("🌍 Da Open-Meteo", key="em_wx_om"):
        _wx_fetch("om", stn, dt)
    b[2].caption((i18n.tr("Fonte") + f": {i18n.tr(_st.session_state.get('em_wx_src') or 'manuale')} · "
                  f"{_utc_txt(_st.session_state.get('em_wx_utc'))}"))
    c = st.columns(6)
    t_c = c[0].number_input("Temperatura (°C)", -40.0, 50.0, None, 0.1, key="em_wx_t_c")
    rh = c[1].number_input("Umidità (%)", 0.0, 100.0, None, 1.0, key="em_wx_rh")
    p = c[2].number_input("Pressione (hPa)", 800.0, 1100.0, None, 0.1, key="em_wx_p_hpa")
    wind = c[3].number_input("Vento (m/s)", 0.0, 60.0, None, 0.1, key="em_wx_wind_ms")
    rain = c[4].number_input("Pioggia (mm/h)", 0.0, 200.0, None, 0.1, key="em_wx_rain_mmh")
    cloud = c[5].number_input("Nuvole (%)", 0.0, 100.0, None, 1.0, key="em_wx_cloud_pct")
    notes = st.text_area("Note", "", key="em_n_notes", height=70)
    wx = {"t_c": t_c, "rh": rh, "p_hpa": p}
    calc = analysis.snapshot(stn, setup, dt, wx, openems_local.load_settings().get("emelab_flux"))
    _show_snapshot(calc, kind)
    if t_c is None or rh is None:
        assumed_air()
    if st.button("💾 Registra misura", type="primary", key="em_n_save"):
        D.add(utc=dt, setup_id=sid, band_ghz=setup["band_ghz"], kind=kind, y_db=y, snr_db=snr, value=val, unit=unit or None,
              az_read=azr, el_read=elr, az_off=azo, el_off=elo, partner=partner or None, notes=notes or None,
              t_c=t_c, rh=rh, p_hpa=p, wind_ms=wind, rain_mmh=rain, cloud_pct=cloud,
              wx_utc=_st.session_state.get("em_wx_utc"), wx_source=_st.session_state.get("em_wx_src") or "manuale",
              calc=_clean(calc), extra=_clean(_extra_with_y(auto_x)) or None)
        st.success("Misura registrata.")


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, float) and math.isnan(o):
        return None
    return o


def assumed_air():
    """In orange under expected values computed without the weather of the moment."""
    st.markdown(f"<span style='color:{ASSUMED_COLOR};font-size:0.85em'>● " + html.escape(
        i18n.tr("presunto") + ": " + i18n.tr("atmosfera standard 15 °C, 60 %")) + "</span>", unsafe_allow_html=True)


def _show_snapshot(c, kind):
    s, m = c["sun"], c["moon"]
    cols = st.columns(4)
    for col, name, b in ((cols[0], "Sole AZ / EL", s), (cols[1], "Luna AZ / EL", m)):      # EL as in 🌙 Luna and 🎯 Tracking
        col.metric(name, f"{b['az']:.2f}° / {b['el_radio']:z.2f}°",
                   help=i18n.tr("con la rifrazione radio (ITU-R P.834); geometrica") + f" {b['el']:z.2f}°")
    cols[2].metric("Distanza Luna", f"{m['dist_km']:,.0f} km")
    cols[3].metric("Angolo Sole–Luna", f"{c['sun_moon_deg']:.1f}°")
    cols = st.columns(4)
    cols[0].metric("Attenuazione allo zenit", f"{c['a_zen_db']:.2f} dB", help=f"O₂ {c['a_zen_o2']:.2f} + H₂O {c['a_zen_h2o']:.2f} dB, "
                   f"vapore {c['rho']:.1f} g/m³")
    src = s if kind == "sun" else m
    if src["el_radio"] < 0:
        st.warning(("Il Sole" if kind == "sun" else "La Luna") + " " + i18n.tr("è sotto l'orizzonte in questo momento") +
                   f" (EL {src['el_radio']:z.1f}°).")
    cols[1].metric("Attenuazione sul percorso", _fmt(src["a_slant_db"], "{:.2f} dB"))
    cols[2].metric("Temperatura di cielo", _fmt(src["t_sky"], "{:.0f} K"))
    cols[3].metric("Tsys (cielo freddo)", _fmt(src["tsys"], "{:.0f} K"))
    cols = st.columns(4)
    cols[0].metric("Y sole atteso", _fmt(s["y_db"], "{:.2f} dB"))
    cols[1].metric("Y luna atteso", _fmt(m["y_db"], "{:.2f} dB"))
    cols[2].metric("Fascio a −3 dB", f"{c['hpbw_deg']:.3f}°")
    e = c.get("echo")
    cols[3].metric("Eco attesa (SNR in 1 Hz)", _fmt(e["snr_1hz_db"], "{:.1f} dB") if e else "—",
                   help=(i18n.tr("nella banda di allargamento") + f" {e['spread_hz']:.0f} Hz: {e['snr_spread_db']:.1f} dB · "
                         + i18n.tr("perdita di tratta") + f" {e['path_loss_db']:.2f} dB · " + i18n.tr("fascio più stretto della Luna")
                         + f" {e['beam_moon_db']:.1f} dB") if e else None)
    st.caption(i18n.tr("Doppler eco") + f" {c['doppler_hz']:+z.0f} Hz · " + i18n.tr("allargamento") + f" {c['spread_hz']:.0f} Hz · "
               + i18n.tr("fase lunare") + f" {c['moon_phase_deg']:+z.0f}° ({100 * c['moon_illum']:.0f} %)")
    if kind == "moon":
        _moon_tb_box(c)


def _moon_tb_box(c):
    """Moon brightness temperature at the moment of the measurement: model value, shown as assumed."""
    m = c["moon"]
    if m.get("tb") is None:
        return
    cols = st.columns(4)
    cols[0].metric("Temperatura della Luna (Tb)", f"{m['tb']:.0f} K",
                   help=i18n.tr("temperatura di brillanza media del disco nella banda, dal modello") +
                   f" Tb = T0 + T1·cos(Φ − ξ) ({_moon_tb_src(m)}). " +
                   i18n.tr("È l'emissione del suolo sotto la superficie, non la temperatura della superficie all'infrarosso "
                           "(da circa 100 K di notte a 390 K a mezzogiorno lunare)."))
    if m.get("tb_t0") is not None:
        cols[1].metric("Intervallo nel mese", f"{m['tb_min']:.0f}–{m['tb_max']:.0f} K",
                       help=f"T0 {m['tb_t0']:.0f} K · T1 {m['tb_t1']:.0f} K · ξ {m['tb_lag_deg']:.0f}°: " +
                       i18n.tr("il massimo arriva dopo la Luna piena perché il suolo si scalda in ritardo"))
    cols[2].metric("Fase lunare (Φ)", f"{c['moon_phase_deg']:+z.0f}°",
                   help="0° Luna piena, ±180° Luna nuova, negativo mentre cresce")
    cols[3].metric("Rumore lunare nel fascio", _fmt(m.get("t_src"), "{:.1f} K"),
                   help="temperatura d'antenna dovuta alla Luna all'ingresso dell'LNA (dopo atmosfera e perdite): "
                        "è quella che dà lo Y luna atteso")
    note = i18n.tr("modello di fase per la banda più vicina") + f" ({m['tb_model_band']} GHz)" \
        if m.get("tb_model_band") and abs(float(c["f_ghz"]) - m["tb_model_band"]) > 5 else ""
    st.markdown(f"<span style='color:{ASSUMED_COLOR};font-size:0.85em'>" + i18n.tr("presunto") + "</span>"
                f"<span style='font-size:0.85em'>: " + i18n.tr("temperatura della Luna dal modello") + f" {_moon_tb_src(m)}"
                + (f"; {note}" if note else "") + "</span>", unsafe_allow_html=True)


def _moon_tb_src(m):
    from emelab import sky
    return m.get("tb_source") or sky.MOON_TB_SOURCE


# ------------------------------------------------------------------ log
def _log(D):
    sets = {s["id"]: s for s in D.setups()}
    c = st.columns(2)
    fb = c[0].selectbox("Banda", [None] + list(BANDS), key="em_l_band", format_func=lambda b: i18n.tr("tutte") if b is None else b)
    fk = c[1].selectbox("Tipo", [None] + list(edb.KINDS), key="em_l_kind",
                        format_func=lambda k: i18n.tr("tutti") if k is None else edb.KINDS[k])
    rows = D.measurements(BANDS.get(fb) if fb else None, fk)
    if not rows:
        st.info("Nessuna misura registrata.")
    else:
        tab = []
        for r in rows:
            ev = analysis.evaluate_measurement(r, sets[r["setup_id"]]) if r.get("setup_id") in sets else {}
            c = r.get("calc") or {}
            src = c.get(_measure_source(r["kind"])) or {}
            x = r.get("extra") or {}
            tab.append({"ID": r["id"], "UTC": r["utc"].replace("T", " ").replace("Z", ""), "Banda": _bl(r["band_ghz"]), "Tipo": edb.KINDS.get(r["kind"], r["kind"]),
                        "Y (dB)": r["y_db"], "Y atteso": _r(ev.get("y_expected")), "ΔY": _r(ev.get("y_delta")),
                        "G/T misurato": _r(ev.get("gt_measured")), "ΔG/T": _r(ev.get("gt_delta")), "SNR": r["snr_db"],
                        "SNR atteso": _r(ev.get("snr_expected")),
                        "T Luna (K)": _r(_moon_tb_of(r), 0) if r["kind"] in ("moon", "echo", "qso") else None,
                        "EL": _r(src.get("el_radio", astro.shown_el(src.get("el")))), "AZ": _r(src.get("az")),
                        "AZ letto": r["az_read"], "EL letto": r["el_read"],
                        "Errore punt. (°)": _r((x.get("driverdish") or {}).get("err_deg"), 3),
                        "MHz": (x.get("wsjtx") or {}).get("freq_mhz"),
                        "°C": r["t_c"], "UR %": r["rh"], "hPa": r["p_hpa"], "Meteo": r["wx_source"], "Note": r["notes"] or ""})
        import pandas as pd
        tr = i18n.tr                                   # pandas tables are not translated by the streamlit proxy
        df = pd.DataFrame([{tr(k): (tr(v) if k in ("Tipo", "Meteo") and isinstance(v, str) else v) for k, v in row.items()}
                           for row in tab])
        col = tr("T Luna (K)")
        st.dataframe(df.style.apply(lambda cc: [f"color: {ASSUMED_COLOR}" if v == v and v is not None else "" for v in cc],
                                    subset=[col]).format({tr(k): _dec(n) for k, n in _MEAS_DEC.items()}),
                     hide_index=True, width="stretch")
        if df[col].notna().any():
            src = sorted({_moon_tb_src((r.get("calc") or {}).get("moon") or {}) for r in rows      # older rows keep the
                          if r["kind"] in ("moon", "echo", "qso") and _moon_tb_of(r) is not None})   # model they were saved with
            st.markdown(f"<span style='color:{ASSUMED_COLOR};font-size:0.85em'>" + i18n.tr("presunto") + "</span>"
                        "<span style='font-size:0.85em'>: " + i18n.tr("T Luna = temperatura di brillanza della Luna nella banda "
                        "al momento della misura, dal modello") + f" {' · '.join(src)}</span>", unsafe_allow_html=True)
        c = st.columns(3)
        dl = c[0].selectbox("Elimina misura (ID)", [None] + [r["id"] for r in rows], key="em_del_m",
                            format_func=lambda i: "—" if i is None else str(i))
        if dl and c[0].button("🗑️ Elimina", key="em_del_m_btn"):
            D.delete(dl)
            st.rerun()
        c[1].download_button("⬇️ Esporta CSV", D.export_csv(), mime="text/csv",
                             file_name="emelab_misure.csv" if i18n.get_lang() == "it" else "emelab_measurements.csv")
    up = st.file_uploader("Importa CSV", type=["csv"], key="em_imp")
    if up is not None and st.button("📥 Importa", key="em_imp_btn"):
        n = D.import_csv(up.getvalue().decode("utf-8"))
        st.success(i18n.tr("Misure importate") + f": {n}")


def _moon_tb_of(r):
    """Moon brightness temperature stored with a measurement; recomputed from the stored phase for older ones."""
    from emelab import sky
    c = r.get("calc") or {}
    tb = (c.get("moon") or {}).get("tb")
    if tb is None and c.get("moon_phase_deg") is not None and r.get("band_ghz"):
        tb = sky.moon_tb(float(r["band_ghz"]), c["moon_phase_deg"])
    return tb


def _r(v, n=2):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return round(v, n) if n else int(round(v))           # no decimals asked: 715, not 715.0


def _calc_el(r: dict, src: str) -> float:
    """Elevation of the source of a measurement as the log shows it (with radio refraction)."""
    b = r["calc"][src]
    return b.get("el_radio", astro.shown_el(b["el"]))


def _measure_source(kind) -> str | None:
    """The body a measurement is aimed at: its AZ/EL and distance go with it. None (cold sky, ground, focusing, other)
    when the kind does not say it: the table showed the direction of the Sun, even below the horizon."""
    return {"sun": "sun", "moon": "moon", "echo": "moon", "qso": "moon", "beacon": "moon"}.get(kind)


# decimals of the number columns of the measurements table
_MEAS_DEC = {"Y (dB)": 2, "Y atteso": 2, "ΔY": 2, "G/T misurato": 2, "ΔG/T": 2, "SNR": 1, "SNR atteso": 1, "T Luna (K)": 0,
             "EL": 2, "AZ": 2, "AZ letto": 2, "EL letto": 2, "Errore punt. (°)": 3, "MHz": 3, "°C": 1, "UR %": 0, "hPa": 1}


def _dec(n: int):
    return lambda v: f"{v:z.{n}f}" if isinstance(v, (int, float)) and v == v else ""


# ------------------------------------------------------------------ analysis
def _analysis(D):
    sets = D.setups()
    if not sets:
        st.info("Nessuna configurazione.")
        return
    active.follow("em_a_setup", active.setup(D)["id"] if active.setup(D) else None, D)
    sid = st.selectbox("Configurazione", [s["id"] for s in sets], key="em_a_setup",
                       format_func=lambda i: next(s["name"] for s in sets if s["id"] == i))
    setup = next(s for s in sets if s["id"] == sid)
    rows = [r for r in D.measurements() if r.get("setup_id") == sid]
    for t in analysis.advice(rows, setup):
        st.markdown("- " + i18n.tr(t))
    with st.expander("📊 Dove guadagnare dB con questa configurazione", expanded=not rows):
        st.caption("Quanto cambiano G/T (ricezione) e SNR delle eco con miglioramenti realistici, a 30° di elevazione e "
                   "UR 60 %, con lo stesso modello usato per i valori attesi.")
        st.dataframe([{"Miglioramento": i18n.tr(r["label"]), "ΔG/T (dB)": round(r["d_gt"], 2), "ΔEco (dB)": round(r["d_echo"], 2)}
                      for r in sorted(analysis.improvements(setup), key=lambda r: -abs(r["d_echo"]))],
                     hide_index=True, width="stretch")
    ev = [(r, analysis.evaluate_measurement(r, setup)) for r in rows]
    sun = [(r, e) for r, e in ev if "gt_delta" in e]
    if sun:
        c = st.columns(2)
        fig = go.Figure(go.Scatter(x=[_calc_el(r, "sun") for r, _ in sun], y=[e["gt_delta"] for _, e in sun],
                                   mode="markers", marker=dict(size=9, color=[r.get("rh") for r, _ in sun],
                                   colorscale="Viridis", showscale=True, colorbar=dict(title="UR %"))))
        fig.add_hline(y=0, line_dash="dot")
        fig.update_layout(title="G/T misurato − atteso vs elevazione del sole", xaxis_title="Elevazione (°)",
                          yaxis_title="ΔG/T (dB)", height=360, margin=dict(l=10, r=10, t=40, b=10))
        c[0].plotly_chart(fig, width="stretch")
        fig = go.Figure(go.Scatter(x=[r["utc"] for r, _ in sun], y=[e["gt_measured"] for _, e in sun], mode="markers",
                                   name="misurato"))
        fig.add_trace(go.Scatter(x=[r["utc"] for r, _ in sun], y=[e["gt_expected"] for _, e in sun], mode="lines",
                                 name="atteso", line=dict(dash="dot")))
        fig.update_layout(title="G/T dal sole nel tempo", yaxis_title="G/T (dB/K)", height=360,
                          margin=dict(l=10, r=10, t=40, b=10))
        c[1].plotly_chart(fig, width="stretch")
    ff = analysis.focus_fit(rows)
    if ff:
        fig = go.Figure(go.Scatter(x=ff["x"], y=ff["y"], mode="markers", name="misurato"))
        xs = np.linspace(min(ff["x"]), max(ff["x"]), 60)
        a, b, c0 = ff["coef"]
        fig.add_trace(go.Scatter(x=xs, y=a * xs ** 2 + b * xs + c0, mode="lines", name="curva interpolata"))
        fig.update_layout(title="Messa a fuoco: Y in funzione dello spostamento del feed", xaxis_title="Spostamento (mm)",
                          yaxis_title="Y (dB)", height=340, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, width="stretch")
        if ff["best_mm"] is not None:
            st.success(i18n.tr("Fuoco migliore a") + f" {ff['best_mm']:+z.1f} mm " + i18n.tr("dalla posizione di partenza") +
                       f" ({ff['gain_db']:+z.2f} dB " + i18n.tr("di Y in più") + ").")
    pm = [r for r in rows if r.get("az_off") is not None and r.get("el_off") is not None and r["kind"] in ("sun", "moon")]
    if pm:
        fig = go.Figure(go.Scatter(x=[r["az_off"] for r in pm], y=[r["el_off"] for r in pm], mode="markers",
                                   text=[r["utc"] for r in pm], marker=dict(size=9, color=[_calc_el(r, r["kind"]) for r in pm],
                                   colorscale="Plasma", showscale=True, colorbar=dict(title="EL"))))
        hp = analysis.hpbw_of(setup)
        fig.add_shape(type="circle", x0=-hp / 2, x1=hp / 2, y0=-hp / 2, y1=hp / 2, line=dict(dash="dot"))
        fig.update_layout(title="Correzioni di puntamento al picco (cerchio = fascio a −3 dB)", xaxis_title="Correzione AZ (°)",
                          yaxis_title="Correzione EL (°)", height=380, margin=dict(l=10, r=10, t=40, b=10))
        fig.update_yaxes(scaleanchor="x")
        st.plotly_chart(fig, width="stretch")


# ------------------------------------------------------------------ planner
def _planner_tab(D):
    """One Planner: configuration, Q65 mode, other station and weather chosen once at the top; below, the signal
    of the day (default), the Moon windows of the next days and who you can work."""
    from emelab import dx
    st.subheader("Pianificatore")
    st.caption("Equazione radar bistatica con la distanza reale della Luna da entrambe le stazioni, la parte di Luna "
               "illuminata da entrambi i fasci, l'atmosfera ai due capi e il rumore di chi riceve puntato sulla Luna. "
               "Soglie Q65 di G3WDG contro il mutual spread. Dati delle altre stazioni dalla EME Directory; dove mancano, "
               "valori tipici della banda (indicati come ipotesi). EMELab corregge il modello con i rapporti dei tuoi QSO.")
    stn = D.station()
    sets = D.setups()
    if not sets or not stn.get("lat"):
        st.info("Servono stazione e configurazione.")
        return
    c = st.columns([3, 2, 3, 2])
    active.follow("em_p_setup", active.setup(D)["id"] if active.setup(D) else None, D)
    sid = c[0].selectbox("Configurazione", [s["id"] for s in sets], key="em_p_setup",
                         format_func=lambda i: next(f"{s['name']} ({_bl(s['band_ghz'])})" for s in sets if s["id"] == i))
    setup = next(s for s in sets if s["id"] == sid)
    band = _band_of_setup(setup)
    sets_l = openems_local.load_settings()
    std = dx.Q65_STANDARD.get(band, "60E")
    cur = dx.band_mode(band, sets_l)
    q65 = c[1].selectbox(f"Modo Q65 su {_bl(band)}", list(dx.Q65_MODES), index=list(dx.Q65_MODES).index(cur),
                         key=f"sg_q65_{band}",
                         format_func=lambda k: f"Q65-{k}" + (" (" + i18n.tr("standard della banda") + ")" if k == std else ""),
                         help="Soglie e margini sono calcolati per questo sottomodo. Di solito 60D a 10 GHz e 60E da 24 GHz in "
                              "su. La scelta viene ricordata per la banda.")
    if q65 != cur:
        openems_local.save_settings(q65_modes={**(sets_l.get("q65_modes") or {}), band: q65})
    with c[2]:
        pcall, ploc = _planner_partner(D)
    use_fc = c[3].checkbox("Usa le previsioni meteo", True, key="em_p_fc",
                           help="previsioni Open-Meteo (16 giorni) da te e, dal suo locator, dalla stazione corrispondente: "
                                "umidità e pioggia cambiano l'attenuazione a 10/24 GHz, il vento il puntamento")
    dxs = None
    if ploc and stn_loc_ok(ploc):
        dxs = {"call": pcall, "locator": ploc.upper(), "loc": astro.locator_to_latlon(ploc)}
    sub = ["📶 Segnale", "🗓️ Finestre", "🏆 Chi posso collegare"]
    try:
        tabs = st.tabs(sub, key="pl_sub", on_change="rerun", default=i18n.tr(sub[0]))
    except TypeError:
        tabs = st.tabs(sub)
    with tabs[0]:
        _signal_view(D, stn, setup, band, q65, dxs, use_fc)
    with tabs[1]:
        _planner(D, stn, setup, pcall, ploc, use_fc)
    with tabs[2]:
        _rank_view(D, stn, setup, band, q65)


def stn_loc_ok(loc: str) -> bool:
    from emelab import stations as stns
    return bool(stns.LOC_RX.match((loc or "").strip()))


def _planner(D, stn, setup, pcall, ploc, use_fc):
    """The Moon windows of the next days, with the other station chosen at the top."""
    c = st.columns(3, vertical_alignment="bottom")
    days = c[0].number_input("Giorni", 1, 60, 14, key="em_p_days")
    min_el = c[1].number_input("Elevazione minima (°)", 0.0, 60.0, 10.0, 1.0, key="em_p_minel",
                               help="sotto i 10–15° a 24/47 GHz l'atmosfera e il rumore di terra pesano molto")
    run_now = c[2].button("🗓️ Calcola", type="primary", key="em_p_go")
    if _st.session_state.pop("em_p_auto", False):        # opened from «Chi posso collegare»: compute straight away
        run_now = True
    if run_now:
        partner = None
        if ploc.strip():
            try:
                partner = astro.locator_to_latlon(ploc)
            except Exception:
                st.warning("Locator non valido.")
        _st.session_state["em_plan_dx"] = ({"call": pcall, "locator": ploc.strip().upper(), "loc": partner}
                                           if partner else None)
        series, why = None, None
        if use_fc:
            try:
                series = weather.open_meteo_series(stn["lat"], stn["lon"], datetime.now(timezone.utc), min(int(days) + 2, 16))
            except Exception as e:
                why = i18n.tr(autofill._why(e))
                st.warning(i18n.tr("Previsioni non disponibili") + ": " + why)
        series_dx = None
        if use_fc and partner:
            try:
                series_dx = weather.open_meteo_series(partner[0], partner[1], datetime.now(timezone.utc), min(int(days) + 2, 16))
            except Exception as e:
                if i18n.tr(autofill._why(e)) != why:              # the same reason is not said twice
                    st.warning(i18n.tr("Previsioni non disponibili") + ": " + i18n.tr(autofill._why(e)))
        with st.spinner("Calcolo delle finestre…"):
            smp = planner.windows(stn, setup, datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0),
                                  int(days), 15, min_el, partner, series, horizon=_my_horizon())
        rows = planner.daily(smp, now=datetime.now(timezone.utc))
        if partner and rows:
            with st.spinner("Probabilità di QSO…"):
                _planner_qso(D, stn, setup, rows, _st.session_state["em_plan_dx"])
        if series or series_dx:
            from emelab import dx as _dx
            pol_me = _dx.default_pol(stn["lat"], stn["lon"])
            pol_dx = _dx.default_pol(*partner) if partner else None
            for r in rows:
                q = r.get("qso") or {}
                r["wx"] = planner.weather_quality(float(setup["band_ghz"]), r, series, series_dx, partner,
                                                  (stn["lat"], stn["lon"]), q.get("pol_me") or pol_me,
                                                  q.get("pol_dx") or pol_dx)
        _st.session_state["em_plan"] = (smp, rows)
    if _st.session_state.get("em_plan"):
        smp, rows = _st.session_state["em_plan"]
        if not rows:
            st.info("Nessuna finestra nel periodo con questi limiti.")
            return
        dx_shown = _st.session_state.get("em_plan_dx")
        if dx_shown:
            st.caption(i18n.tr("Finestre con la Luna visibile da te e da") + " **"
                       + " · ".join(x for x in (dx_shown["call"], dx_shown["locator"]) if x) + "**")
            _planner_now(D, stn, setup, dx_shown)
        best = planner_best_rows(rows, SUN_MOON_WARN_DEG)
        st.caption("👆 " + i18n.tr("Clicca una riga per vedere quel passaggio ogni 30 minuti."))
        pick = _planner_table([{"Migliore": "✅" if b else "", "Inizio (UTC)": r["start"].strftime("%Y-%m-%d %H:%M"), "Fine (UTC)": r["end"].strftime("%Y-%m-%d %H:%M"),
                       "Ore": round(r["hours"], 1), **_qso_cols(r, dx_shown), "Momento migliore (UTC)": r["best_utc"].strftime("%Y-%m-%d %H:%M"),
                       "EL max (°)": round(r["best_el"], 1), "Distanza (km)": round(r["dist_km"]),
                       "Eco SNR 1 Hz (dB)": _r(r["snr_1hz"], 1), "Eco SNR nell'allargamento (dB)": _r(r["snr_spread"], 1),
                       "Allargamento (Hz)": round(r["spread_hz"]), "Attenuazione (dB)": round(r["a_slant_db"], 2),
                       "Sole–Luna min (°)": f"{r['sun_moon_deg']:.1f}" + (" ⚠️" if r["sun_moon_deg"] < SUN_MOON_WARN_DEG else ""),
                       **({"Meteo": i18n.tr(r["wx"]["label"]), "Pioggia da te (%)": r["wx"].get("pp_me"),
                           "Pioggia DX (%)": r["wx"].get("pp_dx"), "Raffiche da te (m/s)": r["wx"].get("gust_me"),
                           "Pioggia e nubi da te (dB)": r["wx"].get("rain_me_db"),
                           "Pioggia e nubi DX (dB)": r["wx"].get("rain_dx_db"),
                           "Atmosfera totale (dB)": r["wx"].get("atm_total_db")} if r.get("wx") else {})}
                      for r, b in zip(rows, best)], [r["sun_moon_deg"] < SUN_MOON_WARN_DEG for r in rows], best)
        if pick is not None:
            _planner_detail(D, stn, setup, smp, rows[pick], dx_shown)
        if dx_shown and any("qso" in r for r in rows):
            st.caption("Probabilità di QSO in Q65, nei due sensi, nel momento migliore del passaggio (stesso modello di "
                       "«Chi posso collegare», con la correzione appresa dai tuoi QSO). «Momento migliore (UTC)» resta "
                       "quello delle tue eco.")
            _assumed_line([*(dx_shown.get("assumed") or []), STD_AIR])       # the QSO probability of a pass never uses the forecast
        else:
            no_fc = [x["utc"] for x in smp if x.get("rh") is None]
            if no_fc:                                 # all of it, or only the passes after the end of the forecast
                _assumed_line([i18n.tr(STD_AIR) + ("" if len(no_fc) == len(smp) else
                                                   " (" + i18n.tr("dal giorno") + f" {no_fc[0]:%d/%m}, " + i18n.tr("oltre le previsioni") + ")")])
        if any(r.get("wx") for r in rows):
            st.caption("Meteo: ✅ buone, ⚠️ discrete, ❌ sconsigliate — probabilità di pioggia, raffiche di vento (puntamento) "
                       "e attenuazione atmosferica ai due capi all'ora migliore, dalle previsioni Open-Meteo.")
        fig = go.Figure(go.Scatter(x=[s["utc"] for s in smp], y=[s["snr_1hz"] for s in smp], mode="markers",
                                   marker=dict(size=4, color=[s["el_radio"] for s in smp], colorscale="Viridis", showscale=True,
                                               colorbar=dict(title="EL"))))
        fig.update_layout(title="SNR atteso delle eco (1 Hz) nelle finestre", yaxis_title="dB", height=360,
                          margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, width="stretch")
    with st.expander("🌡️ Mesi più favorevoli (clima dell'ultimo anno nel tuo luogo)"):
        st.caption("Medie mensili di temperatura e umidità dall'archivio Open-Meteo: vapore acqueo, attenuazione, "
                   "temperatura di cielo a 30° e quanto perdi rispetto al mese migliore (G/T e eco).")
        if st.button("Calcola dal clima", key="em_p_clim"):
            try:
                _st.session_state["em_clim"] = planner.monthly_climate(stn["lat"], stn["lon"], setup)
            except Exception as e:
                st.warning(i18n.tr("Archivio meteo non disponibile") + ": " + i18n.tr(autofill._why(e)))
        cl = _st.session_state.get("em_clim")
        if cl:
            st.dataframe([{"Mese": i18n.tr(planner.MONTHS_IT[r["month"] - 1]), "°C": round(r["t_c"], 1), "UR %": round(r["rh"]),
                           "Vapore (g/m³)": round(r["rho"], 1), "Attenuazione zenit (dB)": round(r["a_zen_db"], 2),
                           "Cielo a 30° (K)": round(r["t_sky"]), "ΔG/T (dB)": round(r["d_gt_db"], 2),
                           "ΔEco (dB)": round(r["d_echo_db"], 2)} for r in cl], hide_index=True, width="stretch")
    with st.expander("📅 Perigei e apogei dei prossimi mesi"):
        if st.button("Calcola perigei", key="em_p_peri"):
            pts = planner.perigees(datetime.now(timezone.utc), 200)
            st.dataframe([{"UTC": t.strftime("%Y-%m-%d %H:%M"), "Tipo": k, "Distanza (km)": round(d),
                           "Eco rispetto al perigeo (dB)": round(-40 * math.log10(d / min(x[1] for x in pts)), 2) + 0.0}
                          for t, d, k in pts], hide_index=True, width="stretch")
        st.caption("Al perigeo le eco sono fino a 2.3 dB più forti che all'apogeo (la perdita di tratta va con R⁴).")


SUN_MOON_WARN_DEG = 10.0      # below this the Sun is in or near the beam: much more noise, echoes and QSOs suffer

PLANNER_HELP = {
    "Migliore": "✅ e riga verde = i passaggi più favorevoli: con una stazione scelta quelli con il margine di QSO più "
                "alto (entro 1 dB dal migliore), altrimenti quelli con le tue eco più forti nell'allargamento (entro 1 dB "
                "dal migliore). Mai con il Sole a meno di 10° dalla Luna o con il meteo sconsigliato.",
    "Inizio (UTC)": "quando la Luna sale sopra l'elevazione minima e il tuo orizzonte libero (e, se hai scelto una "
                    "stazione, sopra il suo orizzonte)",
    "Fine (UTC)": "quando la Luna scende sotto l'elevazione minima o dietro i tuoi ostacoli",
    "Probabilità QSO": "probabilità stimata di completare un QSO in Q65 con la stazione scelta, nel suo momento migliore "
                       "del passaggio: stesso modello di «Chi posso collegare», corretto con i rapporti dei tuoi QSO",
    "Momento migliore QSO (UTC)": "l'istante del passaggio con il margine più alto sulla soglia Q65, nei due sensi",
    "Ora locale DX": "che ore sono dalla stazione corrispondente nel momento migliore del QSO (fuso orario dal locator; "
                     "con * è l'ora solare, presunta)",
    "Luna da te AZ/EL (°)": "dove punti tu nel momento migliore del QSO: azimut / elevazione della Luna",
    "Luna dal DX AZ/EL (°)": "dove punta la stazione corrispondente nel momento migliore del QSO: azimut / elevazione",
    "Dpol (°)": "scarto di polarizzazione spaziale tra te e la stazione corrispondente in quel momento (come nella scheda "
                "🌐 Dpol), con la polarizzazione V/H usata dalle due stazioni",
    "Perdita polarizzazione (dB)": "quanto si perde per lo scarto di polarizzazione (Dpol e V/H diverse): è già "
                                   "compresa nella probabilità di QSO",
    "Pioggia e nubi da te (dB)": "attenuazione di pioggia e nubi verso la Luna da te nel momento migliore (previsioni "
                                 "Open-Meteo, stesso modello della scheda 🌧️ Meteo e pioggia)",
    "Pioggia e nubi DX (dB)": "attenuazione di pioggia e nubi verso la Luna dalla stazione corrispondente nel momento "
                              "migliore",
    "Momento migliore (UTC)": "l'istante del passaggio con le tue eco più forti (Sole lontano dalla Luna)",
    "EL max (°)": "elevazione più alta della Luna nel passaggio, vista da te",
    "Eco SNR 1 Hz (dB)": "rapporto segnale/rumore atteso delle tue eco in 1 Hz di banda, nel momento migliore",
    "Eco SNR nell'allargamento (dB)": "SNR delle eco su tutta la larghezza dell'allargamento Doppler (libration spread)",
    "Allargamento (Hz)": "quanto la Luna allarga in frequenza le tue eco (libration spread) nel momento migliore",
    "Attenuazione (dB)": "attenuazione dell'atmosfera (vapore e ossigeno) lungo il percorso verso la Luna nel momento "
                         "migliore, per un solo attraversamento",
    "Sole–Luna min (°)": "distanza angolare più piccola tra Sole e Luna durante il passaggio. Se il Sole è vicino alla Luna "
                         "entra nel fascio dell'antenna o nei lobi laterali e il rumore sale molto: sotto i 10° ⚠️ eco e "
                         "QSO peggiorano, sotto 2–3° (circa la Luna nuova) sono quasi impossibili",
}


def _planner_help() -> dict:
    """The (?) tooltips on the planner table's columns (keys as shown, i.e. translated)."""
    return {i18n.tr(k): _st.column_config.Column(help=i18n.tr(v)) for k, v in PLANNER_HELP.items()}


def planner_best_rows(rows: list[dict], sun_min: float, within_db: float = 1.0) -> list[bool]:
    """The most favourable passes: with another station the highest QSO margin, otherwise your strongest echoes in
    the spreading; every pass within within_db of the best one counts, but never with the Sun too close to the Moon
    or with the weather advised against."""
    def score(r):
        if "qso" in r:
            return (r["qso"] or {}).get("margin_db")
        return r["snr_spread"] if r.get("snr_spread") is not None else (-r["a_slant_db"] if r.get("a_slant_db") is not None else None)
    ok = [r["sun_moon_deg"] >= sun_min and "sconsigliate" not in ((r.get("wx") or {}).get("label") or "") and score(r) is not None
          for r in rows]
    top = max((score(r) for r, k in zip(rows, ok) if k), default=None)
    return [bool(k and top is not None and score(r) >= top - within_db) for r, k in zip(rows, ok)]


def _planner_detail(D, stn, setup, smp, row, dxs, step_min: int = 30):
    """One pass every step_min minutes: where the Moon is from both stations, the local times, echoes, spread,
    Sun–Moon distance and, with another station, the QSO probability and the signals both ways."""
    from emelab import dx, tz
    st.markdown("#### 🔎 " + i18n.tr("Passaggio") + f" {row['start']:%Y-%m-%d %H:%M} → {row['end']:%H:%M} UTC · "
                + i18n.tr("ogni 30 minuti"))
    pts = [s for s in smp if row["start"] <= s["utc"] <= row["end"]
           and ((s["utc"] - row["start"]).total_seconds() / 60) % step_min == 0]
    ctx = _planner_link_ctx(D, stn, setup) if dxs else None
    model = _planner_dx_model(D, ctx[0], dxs["call"], dxs["locator"])[0] if dxs else None
    out, close = [], []
    for s in pts:
        lt_me = tz.local_time(stn["lat"], stn["lon"], s["utc"])
        d = {"UTC": s["utc"].strftime("%H:%M"), "Ora locale (te)": lt_me[0].strftime("%H:%M") + ("*" if lt_me[2] else ""),
             "Luna da te AZ/EL (°)": f"{s['az']:.0f} / {s['el_radio']:z.0f}"}
        if dxs:
            band, me, my_loc, offset, mode = ctx
            mb = planner.moon_both(s["utc"], my_loc, dxs["loc"], stn.get("height_m") or 0.0)
            lt = tz.local_time(dxs["loc"][0], dxs["loc"][1], s["utc"])
            k = dx.link_at(s["utc"], me, my_loc, model, dxs["loc"], band, h_a=stn.get("height_m") or 0.0, mode=mode,
                           offset_db=offset)
            d.update({"Ora locale DX": lt[0].strftime("%H:%M") + ("*" if lt[2] else ""),
                      "Luna dal DX AZ/EL (°)": f"{mb['az_dx']:.0f} / {mb['el_dx_radio']:.0f}",
                      "Probabilità QSO": dx.percent(dx.probability(k['margin_db'])) if k else "–",
                      "Lo ricevi a (dB)": round(k["snr_a_hears_b"], 1) if k else None,
                      "Ti riceve a (dB)": round(k["snr_b_hears_a"], 1) if k else None,
                      "Margine (dB)": round(k["margin_db"], 1) if k else None, **_dpol_cols(k)})
        d.update({"Eco SNR 1 Hz (dB)": _r(s["snr_1hz"], 1), "Allargamento (Hz)": round(s["spread_hz"]),
                  "Attenuazione (dB)": round(s["a_slant_db"], 2), "Sole–Luna (°)": round(s["sun_moon_deg"], 1)})
        out.append(d)
        close.append(s["sun_moon_deg"] < SUN_MOON_WARN_DEG)
    if not out:
        st.info("Nessun punto in questo passaggio.")
        return
    import pandas as pd
    df = pd.DataFrame(out)
    df.columns = [i18n.tr(c) for c in df.columns]
    bg = pd.DataFrame("", index=df.index, columns=df.columns)
    key = "Margine (dB)" if dxs else "Eco SNR 1 Hz (dB)"
    vals = [o.get(key) for o in out]
    top = max((v for v, c in zip(vals, close) if v is not None and not c), default=None)
    for i, (v, c) in enumerate(zip(vals, close)):
        if top is not None and v is not None and not c and v >= top - 1.0:
            bg.iloc[i, :] = BEST_ROW_CSS
        if c:
            bg.iloc[i, df.columns.get_loc(i18n.tr("Sole–Luna (°)"))] = SUN_MOON_WARN_CSS
    _st.dataframe(df.style.apply(lambda _: bg, axis=None).format(lambda v: f"{v:g}" if isinstance(v, float) else v),
                  hide_index=True, width="stretch", column_config={
                      i18n.tr("Ora locale (te)"): _st.column_config.Column(help=i18n.tr("la tua ora locale (fuso orario dal locator)")),
                      **_planner_help()})
    st.caption("Righe verdi: i momenti migliori del passaggio (entro 1 dB dal margine di QSO più alto, o dalle eco più "
               "forti se non hai scelto una stazione). Solo i momenti con la Luna sopra il tuo orizzonte libero.")
    if dxs and ctx:
        _mode_hint_note(ctx[4], max(s["spread_hz"] for s in pts))


def _mode_hint_note(mode: str, spread_hz: float, container=None):
    """Note when the other 60 s submode would decode a weaker signal at this spread (DL3WDG); the band keeps its mode."""
    from emelab import dx
    h = dx.mode_hint(mode, spread_hz)
    if h:
        (container or st).caption("💡 " + i18n.tr("Con questo spread") + f" ({spread_hz:.0f} Hz) Q65-{h['mode']} "
                                  + i18n.tr("avrebbe una soglia più bassa di") + f" {h['gain_db']:.1f} dB "
                                  + i18n.tr("rispetto a") + f" Q65-{mode} (DL3WDG: "
                                  + i18n.tr("sopra circa 70 Hz di spread il 60E rende più del 60D") + ").")


def _planner_table(data: list[dict], sun_close: list[bool], best: list[bool]):
    """The planner table: (?) on every column header, and the Sun–Moon cell coloured where the Sun is too close
    to the Moon, with the warning shown when the mouse is over that cell."""
    import pandas as pd
    df = pd.DataFrame(data)
    col = "Sole–Luna min (°)"
    df.columns = [i18n.tr(c) for c in df.columns]
    tcol = i18n.tr(col)
    tip = i18n.tr("Sole troppo vicino alla Luna: il Sole entra nel fascio o nei lobi laterali e il rumore sale molto, "
                  "eco e QSO peggiorano. Meglio un altro passaggio.")
    bg = pd.DataFrame("", index=df.index, columns=df.columns)
    for i, b in enumerate(best):
        if b:
            bg.iloc[i, :] = BEST_ROW_CSS
    for i, close in enumerate(sun_close):
        if close:
            bg.iloc[i, df.columns.get_loc(tcol)] = SUN_MOON_WARN_CSS
    sty = df.style.apply(lambda _: bg, axis=None).format(lambda v: f"{v:g}" if isinstance(v, float) else v)
    ev = _st.dataframe(sty, hide_index=True, width="stretch", column_config=_planner_help(), key="em_p_table",
                       on_select="rerun", selection_mode=["single-row", "single-cell"])
    if any(sun_close):
        st.warning("⚠️ " + tip)
    sel = getattr(ev, "selection", None) or {}
    rows = list(sel.get("rows") or []) + [c[0] if isinstance(c, (list, tuple)) else c.get("row")
                                          for c in sel.get("cells") or []]
    rows = [i for i in rows if isinstance(i, int) and 0 <= i < len(data)]
    return rows[0] if rows else None


BEST_ROW_CSS = "background-color: rgba(46, 160, 67, 0.22)"
SUN_MOON_WARN_CSS = "background-color: rgba(229, 57, 53, 0.30); font-weight: 600"


def _my_horizon() -> list[dict] | None:
    """Your free horizon (saved in the Assistant or Station tab), or None when it was never set."""
    return openems_local.load_settings().get("horizon") or None


def _my_moon_ok(stn):
    """For dx.rank: is the Moon above your free horizon at each time (always True without a saved horizon)."""
    from emelab import wizard
    hz = _my_horizon()
    if not hz:
        return None
    return lambda times: [wizard.visible(hz, s.moon.az, s.moon.el) for s in
                          (astro.sky(t, stn["lat"], stn["lon"], stn.get("height_m") or 0.0) for t in times)]


PLANNER_TAB_LABEL = "🗓️ Pianificatore"


def _open_in_planner_kw(rk, setup, min_el) -> dict:
    """st.dataframe arguments that make a click on a row (or on one of its cells) of «Chi posso collegare» open the
    Planner with that station, the same configuration and minimum elevation, computed straight away."""
    n = _st.session_state.get("sg_rank_sel_n", 0)
    key = f"sg_rank_sel_{n}"
    return {"key": key, "on_select": lambda: _open_in_planner_cb(key, rk, setup, min_el),
            "selection_mode": ["single-row", "single-cell"]}


def _open_in_planner_cb(key, rk, setup, min_el):
    S = _st.session_state
    sel = (S.get(key) or {}).get("selection") or {}
    rows = list(sel.get("rows") or []) + [c[0] if isinstance(c, (list, tuple)) else c.get("row") for c in sel.get("cells") or []]
    rows = [i for i in rows if isinstance(i, int) and 0 <= i < len(rk)]
    if not rows:
        return
    r = rk[rows[0]]
    S["sg_rank_sel_n"] = S.get("sg_rank_sel_n", 0) + 1          # a fresh table next time: the click does not stick
    S["em_p_setup"] = setup["id"]
    S["em_p_minel"] = float(min_el)
    S["em_p_pcall"] = r["call"]
    S["em_p_auto"] = True
    if "planner" not in (S.get("tabs_on") or []):
        S["tabs_on"] = list(S.get("tabs_on") or []) + ["planner"]
    S["main_tab"] = i18n.tr(PLANNER_TAB_LABEL)
    S["pl_sub"] = i18n.tr("🗓️ Finestre")


def _planner_dx_model(D, band, call, loc):
    """The other station's model on this band: from the EME Directory (corrections by hand included) or, when it is
    not there, a typical 2.4 m dish with the band's typical power and receiver (assumed)."""
    from emelab import dx
    m = next((x for x in _dx_models(D, band) if x["call"] == call), None)
    if m:
        return m["model"], list(m["model"].get("assumed") or ())
    mod = dx.station(band, 2.4, None, "prime", assumed=("antenna 2.4 m",))
    return mod, list(mod["assumed"])


def _planner_link_ctx(D, stn, setup):
    from emelab import dx
    band = _band_of_setup(setup)
    me = _my_model(setup, band)
    my_loc = (stn["lat"], stn["lon"])
    off = _learned_offset(D, band, me, my_loc, _dx_models(D, band))
    return band, me, my_loc, (off["offset_db"] if off["n"] >= 5 else 0.0), dx.band_mode(band, openems_local.load_settings())


def _planner_qso(D, stn, setup, rows, dxs):
    band, me, my_loc, offset, mode = _planner_link_ctx(D, stn, setup)
    model, assumed = _planner_dx_model(D, band, dxs["call"], dxs["locator"])
    dxs["assumed"] = assumed
    planner.qso_chances(rows, me, my_loc, model, dxs["loc"], band, mode, offset, h_me=stn.get("height_m") or 0.0)


def _qso_cols(r, dxs) -> dict:
    """Planner table columns with the other station: QSO probability, its best moment, the time there and the Moon."""
    from emelab import dx, tz
    if not dxs or "qso" not in r:
        return {}
    q = r["qso"]
    if not q:
        return {"Probabilità QSO": "–", "Momento migliore QSO (UTC)": "", "Ora locale DX": "",
                "Luna da te AZ/EL (°)": "", "Luna dal DX AZ/EL (°)": ""}
    lt, zn, ass = tz.local_time(dxs["loc"][0], dxs["loc"][1], q["utc"])
    return {"Probabilità QSO": dx.percent(q['probability']), "Momento migliore QSO (UTC)": q["utc"].strftime("%Y-%m-%d %H:%M"),
            "Ora locale DX": lt.strftime("%H:%M") + ("*" if ass else ""),
            "Luna da te AZ/EL (°)": f"{q['az_me']:.0f} / {q['el_me_radio']:.0f}",
            "Luna dal DX AZ/EL (°)": f"{q['az_dx']:.0f} / {q['el_dx_radio']:.0f}",
            **_dpol_cols(q)}


def _dpol_cols(k: dict | None) -> dict:
    """🌐 Dpol in the Planner (0.1.30): spatial polarisation offset and its loss at that moment, V/H of both ends."""
    if not k or k.get("dpol_deg") is None:
        return {}
    pols = f" ({k.get('pol_me') or k.get('pol_a')}/{k.get('pol_dx') or k.get('pol_b')})"
    return {"Dpol (°)": f"{k['dpol_deg']:+z.0f}" + pols, "Perdita polarizzazione (dB)": round(k["pol_loss_db"], 1)}


def _planner_now(D, stn, setup, dxs):
    """Right now with the other station: time there, Moon from both, QSO probability if the Moon is up for both."""
    from emelab import dx, tz
    now = datetime.now(timezone.utc)
    band, me, my_loc, offset, mode = _planner_link_ctx(D, stn, setup)
    mb = planner.moon_both(now, my_loc, dxs["loc"], stn.get("height_m") or 0.0)
    lt, zn, ass = tz.local_time(dxs["loc"][0], dxs["loc"][1], now)
    model, _ = _planner_dx_model(D, band, dxs["call"], dxs["locator"])
    from emelab import wizard
    hz = _my_horizon()
    hidden = bool(hz) and not wizard.visible(hz, mb["az_me"], mb["el_me"])
    k = None if hidden else dx.link_at(now, me, my_loc, model, dxs["loc"], band, h_a=stn.get("height_m") or 0.0, mode=mode,
                                            offset_db=offset)
    m = st.columns(4)
    m[0].metric(i18n.tr("Ora locale da") + f" {dxs['call'] or dxs['locator']}", lt.strftime("%H:%M"),
                zn + (" · " + i18n.tr("presunto") if ass else ""), delta_color="off", delta_arrow="off")
    m[1].metric("Luna da te adesso (AZ/EL)", f"{mb['az_me']:.0f}° / {mb['el_me_radio']:.0f}°")
    m[2].metric("Luna dal DX adesso (AZ/EL)", f"{mb['az_dx']:.0f}° / {mb['el_dx_radio']:.0f}°")
    m[3].metric("Probabilità di QSO adesso", dx.percent(dx.probability(k['margin_db'])) if k else "–",
                None if k else i18n.tr("Luna dietro i tuoi ostacoli" if hidden else "Luna non visibile da entrambi"),
                delta_color="off", delta_arrow="off")


_DX_NONE, _DX_NEW = "", "\u2795"


PARTNER_LIST_MAX = 3000       # above this the planner list keeps only the stations with EME evidence; «➕ Altro» finds the rest


def _planner_partner(D) -> tuple[str, str]:
    """The other station of the planner, chosen by callsign from the EME stations database (corrections by hand
    included); its locator comes from there. A callsign that is not there yet, or has no locator, takes a locator
    typed by hand, which can be kept in the database. Returns (callsign, locator), both "" when none is chosen."""
    from emelab import stations as stn
    rows = D.stations()
    loc_of = {r["call"]: (r.get("locator") or "").upper() for r in rows}
    man = {r["call"] for r in rows if "locator" in ((r.get("data") or {}).get("manual") or {})}

    def label(c):
        if c == _DX_NONE:
            return "— nessuna —"
        if c == _DX_NEW:
            return "➕ Altro nominativo o solo locator"
        return f"{c} · {loc_of[c]}" if loc_of.get(c) else f"{c} · ?"

    if "em_p_pcall_next" in _st.session_state:      # a station just added: pick it (before the widget exists)
        _st.session_state["em_p_pcall"] = _st.session_state.pop("em_p_pcall_next")
    opts = list(loc_of)
    if len(opts) > PARTNER_LIST_MAX:                # 131,000 CALL3 callsigns froze the browser (0.1.30): in the list only
        log_calls = {r[0] for r in D.con.execute("SELECT DISTINCT call FROM qsos")}      # the stations seen doing EME
        opts = [r["call"] for r in rows if r["call"] in log_calls or r["call"] in man
                or (r.get("data") or {}).get("heard") or D.directory_of(r.get("data") or {})]
        cur = _st.session_state.get("em_p_pcall")
        if cur and cur in loc_of and cur not in opts:
            opts.append(cur)
    call = st.selectbox("Stazione corrispondente", [_DX_NONE] + opts + [_DX_NEW], key="em_p_pcall",
                        format_func=label,
                        help="scrivi il nominativo per cercarlo nelle Stazioni EME: il locator viene da lì. "
                             "Facoltativo: mostra solo le finestre in cui la Luna è visibile da entrambi")
    if call == _DX_NONE:
        return "", ""
    if call != _DX_NEW and loc_of.get(call):
        st.caption("📍 " + i18n.tr("Locator") + f": **{loc_of[call]}**" + (" ✏️" if call in man else ""))
        return call, loc_of[call]
    if call == _DX_NEW:
        call = st.text_input("Nominativo", "", key="em_p_newcall", placeholder="es. OK1KIR").strip().upper()
        if call in loc_of and loc_of[call]:
            st.caption("📍 " + i18n.tr("Locator") + f": **{loc_of[call]}**" + (" ✏️" if call in man else ""))
            return call, loc_of[call]
    loc = st.text_input("Locator", "", key=f"em_p_ploc_{call}", placeholder="es. JO70EB",
                        help="locator della stazione corrispondente (4 o 6 caratteri)").strip().upper()
    if call and loc and stn.LOC_RX.match(loc):
        if st.button("➕ Aggiungi alle Stazioni EME", key=f"em_p_addst_{call}",
                     help="salva nominativo e locator nel database come correzione a mano (✏️)"):
            D.set_station_manual(call, {"locator": loc})
            _st.session_state["em_p_pcall_next"] = call
            st.rerun()
    return call, loc


# ------------------------------------------------------------------ guide
def _guide():
    from pathlib import Path
    lang = i18n.get_lang()
    p = Path(__file__).resolve().parent / f"guida_misure_{'it' if lang == 'it' else 'en'}.md"
    if p.exists():
        _st.markdown(p.read_text(encoding="utf-8"))
    from emelab import credits
    st.divider()
    st.subheader("📚 Bibliografia")
    credits.render_bibliography(st)


# ------------------------------------------------------------------ world map (plotly, offline coastlines)
def world_fig(paths: list[tuple], points: list[tuple] = (), sublunar: tuple | None = None, height: int = 420):
    """paths: [(lat_a, lon_a, lat_b, lon_b, colour, label)], points: [(lat, lon, text, colour)]."""
    import json
    from pathlib import Path
    from emelab import report
    fig = go.Figure()
    p = Path(__file__).resolve().parent / "data" / "ne_110m_land.json"
    if p.exists():
        xs, ys = [], []
        for poly in json.loads(p.read_text())["polygons"]:
            xs += [c[0] for c in poly] + [None]
            ys += [c[1] for c in poly] + [None]
        fig.add_trace(go.Scatter(x=xs, y=ys, fill="toself", fillcolor="#e8e4d8", line=dict(color="#9a9484", width=0.6),
                                 hoverinfo="skip", showlegend=False))
    for la, lo, lb, lob, col, lab in paths:
        lat, lon = report.great_circle_points((la, lo), (lb, lob))
        fig.add_trace(go.Scatter(x=lon, y=lat, mode="lines", line=dict(color=col, width=2), name=lab, hoverinfo="name"))
    for la, lo, txt, col in points:
        fig.add_trace(go.Scatter(x=[lo], y=[la], mode="markers+text", text=[txt],      # inwards near an edge: the frame would cut it
                                 textposition=("bottom" if la > 78 else "top") + (" left" if lo > 160 else " right" if lo < -160 else " center"),
                                 marker=dict(size=8, color=col), showlegend=False))
    if sublunar:
        fig.add_trace(go.Scatter(x=[sublunar[1]], y=[sublunar[0]], mode="markers+text", text=["🌕"],
                                 marker=dict(size=14, color="#f4efd8", line=dict(color="#555", width=1)),
                                 name=i18n.tr("punto sub-lunare")))
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=10, b=0), plot_bgcolor="#dfeaf3",
                      xaxis=dict(range=[-180, 180], constrain="domain", tickvals=list(range(-180, 181, 30)), showgrid=True, gridcolor="#c9d6e2", zeroline=False, title=""),
                      yaxis=dict(range=[-90, 90], showgrid=True, gridcolor="#c9d6e2", zeroline=False, scaleanchor="x", title=""),
                      legend=dict(orientation="h"))
    return fig


# ------------------------------------------------------------------ EME stations
def _stations_tab(D):
    from emelab import stations as stn
    st.subheader("Stazioni EME")
    st.caption("Database delle stazioni costruito sul tuo PC da: CALL3.TXT e ALL.TXT di WSJT-X, EME Directory di PA0PLY e, "
               "se vuoi, QRZ.com. Le email non vengono salvate; i dati restano su questo PC.")
    c = st.columns(3)
    up3 = c[0].file_uploader("CALL3.TXT di WSJT-X", type=["txt"], key="st_call3")
    upa = c[1].file_uploader("ALL.TXT di WSJT-X", type=["txt"], key="st_all",
                             help="il registro di tutte le decodifiche: chi hai davvero ascoltato, su quale banda, con quale SNR")
    with c[2]:
        st.markdown("**EME Directory (PA0PLY)**")
        if st.button("🔄 Scarica e aggiorna", key="st_pa0ply",
                     help="scarica dal sito di Henk PA0PLY i PDF delle bande 10, 24, 47 e 76 GHz e li legge"):
            _pa0ply_update(D)
        upp = st.file_uploader("…oppure carica i PDF", type=["pdf"], accept_multiple_files=True, key="st_pa0ply_up")
    if up3 is not None and st.button("📥 Importa CALL3.TXT", key="st_call3_go"):
        allrows = stn.parse_call3(up3.getvalue().decode("utf-8", "replace"))
        rows = stn.eme_only(allrows, D.eme_10g_calls())
        st.info(i18n.tr("Righe in CALL3.TXT") + f": {len(allrows)} · " + i18n.tr("stazioni EME da 10 GHz in su tenute")
                + f": {len(rows)}")
        if not rows:
            st.warning("CALL3.TXT non dice chi fa EME: completa solo il locator delle stazioni EME già note. "
                       "Importa prima la EME Directory (o ALL.TXT, o il log QSO), poi CALL3.TXT.")
        _import_or_ask(D, "call3", (rows, up3.name), {r["call"] for r in rows})
    if upa is not None and st.button("📥 Importa ALL.TXT", key="st_all_go"):
        from emelab import alltxt
        lines = upa.getvalue().decode("utf-8", "replace").splitlines()
        rows = alltxt.parse_eme(lines)              # only 10 GHz and up, Rx and Tx
        st.info(i18n.tr("Righe in ALL.TXT") + f": {len(lines)} · " + i18n.tr("righe da 10 GHz in su tenute") + f": {len(rows)}")
        _import_or_ask(D, "heard", (rows, upa.name), {r["call"] for r in rows if r["rxtx"] == "Rx" and r["call"]})
    if upp and st.button("📥 Importa i PDF", key="st_pa0ply_go"):
        _pa0ply_import(D, [(f.name, f.getvalue()) for f in upp])
    _import_confirm(D)
    _stations_quick_clear(D)
    rows = D.stations()
    if rows:
        import pandas as pd
        tab = []
        shown = rows
        if len(rows) > TABLE_MAX:
            q = st.text_input("🔎 Cerca nominativo o locator", "", key="st_find").strip().upper()
            if q:
                shown = [r for r in rows if q in r["call"] or q in (r.get("locator") or "").upper()]
            if len(shown) > TABLE_MAX:
                st.caption(i18n.tr("Mostro le prime") + f" {TABLE_MAX} " + i18n.tr("stazioni su") + f" {len(shown)}" + ". " +
                           i18n.tr("Scrivi un nominativo per trovare le altre."))
                shown = shown[:TABLE_MAX]
        for r in shown:
            d = r.get("data", {})
            h = d.get("heard", {})
            dirb = D.directory_of(d)
            tab.append({"Nominativo": r["call"], "Locator": r.get("locator") or "", "Nome": r.get("name") or "",
                        "QTH": r.get("qth") or "", "Bande (directory)": _bands_text(dirb),
                        "Stazione": _station_text(dirb), "✏️": "✏️" if d.get("manual") else "",
                        "Sentito": _blank(h.get("n")), "Ultima volta": (h.get("last") or "")[:16],
                        "SNR migliore": _blank(h.get("snr_best")), "SNR medio": _blank(h.get("snr_mean")),
                        "Bande sentite": _bands_text(h.get("bands", []))})
        df = pd.DataFrame(tab)
        cols = list(df.columns)
        df.columns = [i18n.tr(c) for c in cols]
        st.caption("Puoi correggere a mano Locator, Nome e QTH direttamente nella tabella, poi premi «Salva le correzioni». "
                   "Le correzioni a mano (✏️) restano anche quando importi di nuovo i file.")
        editable = {i18n.tr(c) for c in ("Locator", "Nome", "QTH")}
        ed = st.data_editor(df, hide_index=True, width="stretch", key="st_table" + _lang_key(),
                            disabled=[c for c in df.columns if c not in editable])
        if st.button("💾 Salva le correzioni", key="st_table_save"):
            st.session_state["st_flash"] = _save_station_edits(D, df, ed, cols)
            st.session_state.pop("st_table" + _lang_key(), None)      # the edits are in the database now
            st.rerun()
        for kind, msg in st.session_state.pop("st_flash", None) or []:
            getattr(st, kind)(msg)
        _station_edit_box(D, rows)
        _hb9q_box(D, rows)
        _qrz_box(D, [r["call"] for r in rows], rows)
    if rows or D.station_imports():
        _stations_manage(D, [r["call"] for r in rows])


TABLE_MAX = 500                # rows shown at once in the EME stations table (it stays fast with any database)


def _station_text(dirb: dict) -> str:
    out = []
    for b, v in sorted(dirb.items()):
        pw = v.get("power_w")
        out.append(f"{_bl(b) if b else ''}: " + " ".join(x for x in ((v.get("antenna") or "").strip(), f"{pw:g} W" if pw else "") if x))
    return "; ".join(out)


def _save_station_edits(D, df, ed, cols):
    """Write back the Locator/Nome/QTH cells changed in the table as corrections by hand."""
    from emelab import stations as stn
    names = dict(zip(df.columns, cols))
    n, bad = 0, []
    for (_, a), (_, b) in zip(df.iterrows(), ed.iterrows()):
        ch = {}
        for c in df.columns:
            k = {"Locator": "locator", "Nome": "name", "QTH": "qth"}.get(names[c])
            if k and str(a[c] or "").strip() != str(b[c] if b[c] is not None else "").strip():
                ch[k] = str(b[c] if b[c] is not None else "").strip()
        if not ch:
            continue
        if ch.get("locator"):
            ch["locator"] = ch["locator"].upper()
            if not stn.LOC_RX.match(ch["locator"]):
                bad.append(f"{a.iloc[0]}: {ch['locator']}")
                continue
        D.set_station_manual(str(a.iloc[0]), ch)
        n += 1
    out = [("success", i18n.tr("Stazioni corrette a mano") + f": {n}")]
    if bad:
        out.append(("error", i18n.tr("Locator non valido") + ": " + ", ".join(bad)))
    return out


def _call_picker(label: str, calls, key: str, multi: bool = False, keep=()):
    """Search box + short list instead of a dropdown with every callsign (131,000 callsigns froze the browser).
    keep: callsigns already chosen, kept in the list while the search text changes."""
    from emelab import stations as stn
    q = st.text_input("🔎 " + i18n.tr(label), "", key=key + "_q",
                      placeholder=i18n.tr("scrivi almeno 2 lettere, es. IK0 o DL7")).strip().upper()
    hits, more = stn.filter_calls(calls, q)
    if q and len(q) < stn.CALL_PICK_MIN:
        st.caption(i18n.tr("Scrivi almeno 2 lettere del nominativo."))
    elif q and not hits:
        st.caption(i18n.tr("Nessun nominativo contiene") + f" «{q}».")
    elif more:
        st.caption(i18n.tr("altri") + f" {more}, " + i18n.tr("scrivi di più per trovarli."))
    if multi:
        chosen = [c for c in (st.session_state.get(key) or []) if c in set(calls)]
        opts = list(dict.fromkeys(chosen + list(keep) + hits))
        return st.multiselect(label, opts, key=key, placeholder=i18n.tr("scegli tra i nominativi trovati"))
    if not hits:
        return ""
    return st.selectbox(label, [""] + hits, key=key, format_func=lambda c: c or "—")


def _station_edit_box(D, rows):
    from emelab import dx, stations as stn
    with st.expander("✏️ Correggi a mano una stazione (anche antenna e potenza per banda)"):
        call = _call_picker("Nominativo", [r["call"] for r in rows], "st_ed_call")
        new = st.text_input("…oppure un nominativo nuovo", "", key="st_ed_new").strip().upper()
        call = new or call
        if not call:
            return
        r = D.station_of(call) or {"call": call, "data": {}}
        man = r["data"].get("manual") or {}
        dirb = D.directory_of(r["data"])
        c = st.columns(3)
        loc = c[0].text_input("Locator", r.get("locator") or "", key=f"st_ed_loc_{call}")
        name = c[1].text_input("Nome", r.get("name") or "", key=f"st_ed_name_{call}")
        qth = c[2].text_input("QTH", r.get("qth") or "", key=f"st_ed_qth_{call}")
        bands = {}
        for b in dx.BAND_GHZ:
            v = dirb.get(b) or {}
            c = st.columns([1, 3, 2])
            c[0].markdown(f"**{_bl(b)}**" + (" ✏️" if b in (man.get("bands") or {}) else ""))
            ant = c[1].text_input("Antenna", v.get("antenna") or "", key=f"st_ed_ant_{call}_{b}",
                                  placeholder="es. 3m dish", label_visibility="collapsed" if b != list(dx.BAND_GHZ)[0] else "visible")
            pw = c[2].number_input("Potenza (W)", 0.0, 100000.0, float(v.get("power_w") or 0), 1.0, key=f"st_ed_pw_{call}_{b}",
                                   label_visibility="collapsed" if b != list(dx.BAND_GHZ)[0] else "visible")
            if ant.strip() != (v.get("antenna") or "").strip() or pw != float(v.get("power_w") or 0):
                bands[b] = {"antenna": ant, "power_w": pw or None} if (ant.strip() or pw) else None
        c = st.columns(2)
        if c[0].button("💾 Salva la stazione", key=f"st_ed_save_{call}"):
            if loc and not stn.LOC_RX.match(loc.strip()):
                st.error(i18n.tr("Locator non valido") + f": {loc}")
            else:
                f = {k: v for k, v in (("locator", loc.strip().upper()), ("name", name), ("qth", qth))
                     if (v or "") != (r.get(k) or "")}
                D.set_station_manual(call, {k: v or "" for k, v in f.items()}, bands)
                st.success(i18n.tr("Salvato") + f": {call}")
                st.rerun()
        if man and c[1].button("↩️ Togli le correzioni a mano", key=f"st_ed_undo_{call}"):
            D.set_station_manual(call, {k: "" for k in D.MANUAL_FIELDS}, {b: None for b in man.get("bands") or {}})
            st.success(i18n.tr("Tornati i dati importati") + f": {call}")
            st.rerun()


def _hb9q_box(D, rows):
    """Dish and power per band from the HB9Q logger profiles (CSV file): compare, then write the ticked rows as
    corrections by hand (✏️), which «↩️ Togli le correzioni a mano» takes away again."""
    from emelab import hb9q
    with st.expander("📡 Parabole e potenze dal logger HB9Q"):
        st.caption("Carica il file CSV con i profili HB9Q (nominativo, banda, antenna, potenza). EMELab lo confronta con "
                   "la tabella e scrive come correzioni a mano (✏️) solo le righe che spunti. Solo 10, 24, 47 e 76 GHz.")
        up = st.file_uploader("File CSV di HB9Q", type=["csv"], key="st_hb9q_up")
        if up is None:
            return
        import pandas as pd
        cur = {r["call"]: D.directory_of(r.get("data", {})) for r in rows}
        cmp_ = [r for r in hb9q.compare(hb9q.parse_csv(up.getvalue().decode("utf-8", "replace")), cur) if r["known"]]
        n = {k: sum(r["state"] == k for r in cmp_) for k in ("nuovo", "manca", "diverso", "uguale")}
        st.info(i18n.tr("Stazioni trovate su HB9Q") + f": {len({r['call'] for r in cmp_})} · "
                + i18n.tr("bande nuove") + f": {n['nuovo']} · " + i18n.tr("dati mancanti") + f": {n['manca']} · "
                + i18n.tr("diversi") + f": {n['diverso']} · " + i18n.tr("uguali") + f": {n['uguale']}")
        todo = [r for r in cmp_ if r["state"] != "uguale"]
        if not todo:
            return
        state_txt = {"nuovo": i18n.tr("banda nuova"), "manca": i18n.tr("completa"), "diverso": i18n.tr("diverso")}
        df = pd.DataFrame([{"✔": r["state"] != "diverso", "Nominativo": r["call"], "Banda": _bl(r["band"]),
                            "Cosa": state_txt[r["state"]],
                            "Ora in EMELab": _station_text({"": {"antenna": r["cur_antenna"], "power_w": r["cur_power_w"]}})[2:],
                            "HB9Q": _station_text({"": hb9q.merged(r)})[2:], "Profilo HB9Q": r["hb9q"]} for r in todo])
        cols = list(df.columns)
        df.columns = [i18n.tr(c) for c in cols]
        st.caption("Spuntate già le bande nuove e i dati che mancano; quelle «diverso» spuntale tu se HB9Q è più aggiornato.")
        ed = st.data_editor(df, hide_index=True, width="stretch", key="st_hb9q_tab" + _lang_key(),
                            disabled=[c for c in df.columns if c != "✔"])
        if st.button("💾 Applica le righe spuntate", key="st_hb9q_go"):
            by_call = {}
            for r, tick in zip(todo, ed["✔"]):
                if tick:
                    by_call.setdefault(r["call"], {})[r["band"]] = hb9q.merged(r)
            for call, bands in by_call.items():
                D.set_station_manual(call, None, bands)
            st.success(i18n.tr("Stazioni corrette con HB9Q") + f": {len(by_call)}")


def _blank(v):
    """Empty cell instead of "None" in the tables."""
    return "" if v is None else str(v)


def _source_label(key: str) -> str:
    if key.startswith("directory:"):
        return i18n.tr("EME Directory (PA0PLY)") + " · " + key.split(":", 1)[1]
    return {"call3": i18n.tr("CALL3.TXT di WSJT-X"), "heard": i18n.tr("Ascolti (ALL.TXT e WSJT-X in diretta)"),
            "qrz": "QRZ.com", "manual": i18n.tr("Correzioni a mano")}.get(key, key)


def _stations_manage(D, calls):
    with st.expander("🗑️ Cancella i dati importati"):
        imp = D.station_imports()
        if imp:
            import pandas as pd
            st.markdown("**" + i18n.tr("File importati") + "**")
            df = pd.DataFrame([{"Data (UTC)": r["utc"][:16].replace("T", " "), "Fonte": _source_label(r["source"]),
                                "File": r.get("label") or "", "Stazioni": _blank(r.get("n"))} for r in imp])
            df.columns = [i18n.tr(c) for c in df.columns]
            st.dataframe(df, hide_index=True, width="stretch")
        counts = D.station_source_counts()
        if counts:
            st.markdown("**" + i18n.tr("Cancella per fonte") + "**")
            st.caption("Toglie dal database tutto quello che è arrivato da quella fonte. Le stazioni che non hanno "
                       "dati da altre fonti vengono eliminate.")
            for key, n in counts.items():
                c = st.columns([3, 1])
                c[0].markdown(f"{_source_label(key)} — {n} " + i18n.tr("stazioni"))
                if c[1].button("🗑️ Cancella", key=f"st_del_src_{key}"):
                    st.session_state["st_del_pending"] = key
            key = st.session_state.get("st_del_pending")
            if key in counts:
                st.warning(i18n.tr("Cancellare i dati di") + f" {_source_label(key)} ({counts[key]} " +
                           i18n.tr("stazioni") + ")?")
                c = st.columns(2)
                if c[0].button("✅ Sì, cancella", key="st_del_src_yes"):
                    ch, de = D.remove_station_source(key)
                    st.session_state.pop("st_del_pending", None)
                    st.success(i18n.tr("Stazioni aggiornate") + f": {ch} · " + i18n.tr("stazioni eliminate") + f": {de}")
                    st.rerun()
                if c[1].button("Annulla", key="st_del_src_no"):
                    st.session_state.pop("st_del_pending", None)
                    st.rerun()
        if calls:
            st.markdown("**" + i18n.tr("Cancella singole stazioni") + "**")
            pick = _call_picker("Stazioni da cancellare", calls, "st_del_calls", multi=True)
            if pick and st.button("🗑️ Cancella le stazioni scelte", key="st_del_calls_go"):
                n = D.delete_stations(pick)
                st.session_state.pop("st_del_calls", None)
                st.success(i18n.tr("stazioni eliminate") + f": {n}")
                st.rerun()
            st.markdown("**" + i18n.tr("Svuota tutto il database delle stazioni") + "**")
            sure = st.checkbox("Confermo: cancella tutte le stazioni e l'elenco dei file importati", key="st_clear_ok")
            if st.button("🗑️ Svuota il database delle stazioni", key="st_clear_go", disabled=not sure):
                n = D.clear_stations()
                st.session_state.pop("st_clear_ok", None)
                st.success(i18n.tr("stazioni eliminate") + f": {n}")
                st.rerun()


def _pa0ply_update(D):
    from emelab import stations as stn, weather
    try:
        page = weather._get(stn.PA0PLY_PAGE, 20).decode("utf-8", "replace")
        links = stn.pa0ply_pdf_links(page)
        files = [(u.rsplit("/", 1)[-1], weather._get(u, 60)) for u in links.values()]
        _pa0ply_import(D, files)
    except Exception as e:
        st.error(i18n.tr("EME Directory non raggiungibile") + f": {e}")


def _pa0ply_import(D, files):
    from emelab import stations as stn
    parsed = []
    for name, data in files:
        nl = name.lower()
        band = "10G" if nl.startswith(("10368", "10g")) else "24G" if nl.startswith(("24048", "24g")) else \
            "47G" if nl.startswith("47") else "76G" if nl.startswith("76") else None
        if band is not None:
            parsed.append((name, band, stn.parse_pa0ply(stn.pdf_text(data), band)))
    _import_or_ask(D, "directory", parsed, {r["call"] for _, _, rows in parsed for r in rows})


IMPORT_ASK_OVER = 300          # above this many stations in one import EMELab asks before going on


def _import_or_ask(D, kind, payload, calls: set):
    """Import at once, or — with more than IMPORT_ASK_OVER stations — keep it waiting for an OK."""
    if len(calls) > IMPORT_ASK_OVER:
        have = {r["call"] for r in D.stations()}
        st.session_state["st_import_pending"] = {"kind": kind, "payload": payload, "n": len(calls),
                                                 "new": len(calls - have)}
    else:
        st.session_state.pop("st_import_pending", None)
        _import_apply(D, kind, payload)


def _import_confirm(D):
    p = st.session_state.get("st_import_pending")
    if not p:
        return
    st.warning(i18n.tr("Questa importazione contiene") + f" {p['n']} " + i18n.tr("stazioni") + f" ({p['new']} " +
               i18n.tr("nuove") + "), " + i18n.tr("più di") + f" {IMPORT_ASK_OVER}. " + i18n.tr("Continuo?"))
    c = st.columns(2)
    if c[0].button("✅ OK, continua l'importazione", key="st_import_yes"):
        st.session_state.pop("st_import_pending", None)
        _import_apply(D, p["kind"], p["payload"])
    if c[1].button("✖️ Annulla l'importazione", key="st_import_no"):
        st.session_state.pop("st_import_pending", None)
        st.rerun()


def _import_apply(D, kind, payload):
    if kind == "call3":
        rows, name = payload
        for r in rows:
            old = (D.station_of(r["call"]) or {}).get("locator") or ""
            loc = r["locator"] if len(r["locator"]) > len(old) else None      # never a less precise locator
            D.upsert_station(r["call"], locator=loc, eme=1, data={"call3": True})
        D.commit()
        D.log_station_import("call3", name, len(rows))
        st.success(i18n.tr("Stazioni importate") + f": {len(rows)}")
    elif kind == "heard":
        from emelab import alltxt
        rows, name = payload
        res = alltxt.store(D, rows)                 # into the decodes; «heard» rebuilt from them (no double counts)
        D.log_station_import("heard", name, len(res["calls"]))
        st.success(i18n.tr("Decodifiche lette") + f": {res['rx']} ({res['new_rx']} " + i18n.tr("nuove") + ") · " +
                   i18n.tr("stazioni") + f": {len(res['calls'])}")
    elif kind == "directory":
        n = 0
        for name, band, rows in payload:
            for r in rows:
                old = (D.station_of(r["call"]) or {}).get("data", {}).get("directory", {})
                old[band] = {"antenna": r["antenna"], "power_w": r["power_w"], "web": r["web"], "name": r["name"] or None}
                D.upsert_station(r["call"], locator=r["locator"], name=r["name"] or None, eme=1, data={"directory": old})
            n += len(rows)
            D.commit()
            D.log_station_import(f"directory:{band}", name, len(rows))
        st.success(i18n.tr("Righe della EME Directory importate") + f": {n}")


def _stations_quick_clear(D):
    """Empty the station database and start again: right under the import buttons, so it is easy to find."""
    n = len(D.stations())
    if not n:                                    # just emptied: the message, then nothing else to show
        for kind, msg in st.session_state.pop("st_flash", None) or []:
            getattr(st, kind)(msg)
        if not D.station_imports():
            return
    c = st.columns([3, 2])
    c[0].markdown(f"**{n}** " + i18n.tr("stazioni nel database") + " · " +
                  i18n.tr("per cancellare solo una fonte o singole stazioni apri «🗑️ Cancella i dati importati» in fondo alla pagina"))
    if c[1].button("🗑️ Svuota tutto e re-importa", key="st_quick_clear"):
        st.session_state["st_quick_clear_ask"] = True
    if st.session_state.get("st_quick_clear_ask"):
        st.warning(i18n.tr("Cancellare tutte le") + f" {n} " + i18n.tr("stazioni e l'elenco dei file importati? "
                                                                       "Poi potrai importare di nuovo i file da capo."))
        c = st.columns(2)
        if c[0].button("✅ Sì, svuota", key="st_quick_clear_yes"):
            D.clear_stations()
            st.session_state.pop("st_quick_clear_ask", None)
            st.session_state.pop("st_table" + _lang_key(), None)
            st.session_state["st_flash"] = [("success", i18n.tr("Database delle stazioni svuotato: ora puoi re-importare i file."))]
            st.rerun()
        if c[1].button("Annulla", key="st_quick_clear_no"):
            st.session_state.pop("st_quick_clear_ask", None)
            st.rerun()


def _qrz_box(D, calls, rows=None):
    from emelab import qrz
    sets = openems_local.load_settings()
    with st.expander("🔎 QRZ.com: nome, indirizzo e QTH per le etichette QSL"):
        st.caption("Usa il tuo account QRZ.com (servizio XML; per l'indirizzo completo serve l'abbonamento XML Logbook Data). "
                   "Utente e password restano salvati solo su questo PC.")
        c = st.columns(3, vertical_alignment="bottom")
        user = c[0].text_input("Utente QRZ.com", sets.get("qrz_user", ""), key="qrz_user")
        pw = c[1].text_input("Password QRZ.com", sets.get("qrz_pw", ""), type="password", key="qrz_pw")
        if c[2].button("💾 Salva accesso", key="qrz_save"):
            openems_local.save_settings(qrz_user=user, qrz_pw=pw)
            st.success("Salvato su questo PC.")
        todo = qrz.missing(D, calls, rows)
        c = st.columns([1.4, 1])
        go_all = c[0].button(f"🔎 Cerca tutti i mancanti su QRZ.com ({len(todo)})", key="qrz_go_all", type="primary",
                             disabled=not (todo and user and pw),
                             help="un clic per tutti i nominativi non ancora cercati; ognuno viene salvato appena arriva, "
                                  "quelli non trovati non vengono richiesti di nuovo")
        pick = _call_picker("Oppure scegli i nominativi da cercare (anche già cercati)", calls, "qrz_pick", multi=True)
        if pick and st.button("🔎 Cerca su QRZ.com", key="qrz_go"):
            _qrz_run(D, user, pw, pick)
        elif go_all and len(todo) <= QRZ_ASK_ABOVE:
            _qrz_run(D, user, pw, todo)
        elif go_all:
            st.session_state["qrz_all_pending"] = True
        if st.session_state.get("qrz_all_pending") and len(todo) > QRZ_ASK_ABOVE:
            st.warning(i18n.tr("Sono") + f" {len(todo)} " + i18n.tr("nominativi: servono circa") +
                       f" {len(todo) * QRZ_S_EACH / 3600:.0f} " + i18n.tr("ore e QRZ.com ha un limite di ricerche al giorno.") +
                       " " + i18n.tr("Puoi cercare i primi") + f" {QRZ_BATCH}.")
            c = st.columns(3)
            if c[0].button(f"🔎 " + i18n.tr("Cerca i primi") + f" {QRZ_BATCH}", key="qrz_all_batch"):
                st.session_state.pop("qrz_all_pending", None)
                _qrz_run(D, user, pw, todo[:QRZ_BATCH])
            if c[1].button("🔎 " + i18n.tr("Cerca tutti") + f" ({len(todo)})", key="qrz_all_yes"):
                st.session_state.pop("qrz_all_pending", None)
                _qrz_run(D, user, pw, todo)
            if c[2].button("Annulla", key="qrz_all_no"):
                st.session_state.pop("qrz_all_pending", None)
                st.rerun()


QRZ_ASK_ABOVE = 500            # «look up all the missing ones» asks first above this many callsigns
QRZ_BATCH = 500                # …and offers to look up only this many
QRZ_S_EACH = 0.7               # rough seconds per QRZ.com lookup, for the time estimate


def _qrz_run(D, user, pw, pick, locator=True):
    """Look up the callsigns one by one with a progress bar: network first, then a short write and commit, so the
    WSJT-X listener and the watchdogs are never locked out (0.1.14: «database is locked» with many callsigns).
    A callsign not found is remembered and not asked again by «Cerca tutti i mancanti»."""
    from emelab import qrz
    q, ok, bad = qrz.QRZ(user, pw), 0, []
    bar = st.progress(0.0, text=i18n.tr("QRZ.com") + f": 0/{len(pick)}")
    for k, call in enumerate(pick):
        try:
            r = q.lookup(call)
            qrz.store(D, {**r, "call": call}, locator=locator)
            D.commit()
            ok += 1
        except Exception as e:
            if not q.key:                                    # login refused: no point trying the others
                st.error(f"QRZ.com: {e}")
                break
            qrz.mark_not_found(D, call)
            D.commit()
            bad.append(call)
        bar.progress((k + 1) / len(pick), text=f"QRZ.com: {k + 1}/{len(pick)} · {call}")
    if ok:
        D.log_station_import("qrz", ", ".join(pick)[:200], ok)
        st.success(i18n.tr("Aggiornati da QRZ.com") + f": {ok}")
    if bad:
        st.warning(i18n.tr("Non trovati su QRZ.com") + f" ({len(bad)}): " + ", ".join(bad[:50]) +
                   (f" … +{len(bad) - 50}" if len(bad) > 50 else ""))
    return ok, bad


# ------------------------------------------------------------------ logbook
def _logbook_tab(D):
    from emelab import logbook as lb
    stn = D.station()
    if not stn.get("lat") and not stn.get("lon"):
        st.info("Inserisci e salva prima la stazione (posizione) nella scheda Stazione.")
        return
    my_loc = stn.get("locator") or astro.latlon_to_locator(stn["lat"], stn["lon"])
    from emelab import ui_session_report
    with st.expander("📝 Rapporti delle sessioni EME", expanded="_session_report_new" in st.session_state):
        ui_session_report.panel(D)
    svc = _wsjtx_autostart()
    auto_on = svc.auto_log and (svc.running or svc.file_running)
    if auto_on:
        how = " + ".join(x for x in ("UDP" if svc.running else "", "wsjtx_log.adi" if svc.file_running else "") if x)
        last = next((q for q in svc.logged if q.get("id")), None)
        st.success(i18n.tr("I QSO confermati in WSJT-X entrano nel log da soli") + f" ({how})"
                   + (" · " + i18n.tr("ultimo") + f": {last['call']} {last['utc']:%Y-%m-%d %H:%M}" if last else ""))
    else:
        st.info("Per registrare i QSO da soli, collega WSJT-X nella scheda 📻 WSJT-X (file di log o UDP). "
                "Il modulo qui sotto resta per i QSO fatti con altri programmi o in CW/SSB.")
    with st.expander("➕ Nuovo QSO", expanded=not auto_on):
        now = datetime.now(timezone.utc)
        c = st.columns(4)
        d0 = c[0].date_input("Data (UTC)", now.date(), key="q_date", format="DD/MM/YYYY")
        t0 = c[1].time_input("Ora (UTC)", now.time().replace(second=0, microsecond=0), key="q_time", step=60)
        call = c[2].text_input("Nominativo", "", key="q_call").strip().upper()
        known = D.station_of(call) if call else None
        loc = c[3].text_input("Locator", (known or {}).get("locator") or "", key=f"q_loc_{call}")
        c = st.columns(5)
        active.follow("q_band", active.band(D) if active.band(D) in lb.BAND_F else "10G", D)
        band = c[0].selectbox("Banda", list(lb.BAND_F), key="q_band", format_func=_bl)
        freq = c[1].number_input("Frequenza (MHz)", 1000.0, 300000.0, lb.BAND_F[band] * 1000, 0.001, format="%.3f", key=f"q_f_{band}")
        mode = c[2].selectbox("Modo", ["Q65", "JT65", "JT4", "CW", "SSB", "FST4", "Altro"], key="q_mode")
        if mode == "Q65":
            from emelab import dx
            std = dx.band_mode(band)
            sub = c[3].selectbox("Sottomodo", list(lb.Q65_SUBMODES), index=lb.Q65_SUBMODES.index(std), key=f"q_sub_q65_{band}",
                                 format_func=lambda k: f"Q65-{k}", help="Periodo T/R (15–300 s) e spaziatura dei toni (A–E)")
        else:
            sub = c[3].text_input("Sottomodo", "", key=f"q_sub_{mode}")
        pwr = c[4].text_input("Potenza TX (W)", "", key="q_pwr")
        c = st.columns(4)
        rs = c[0].text_input("Rapporto inviato", "", key="q_rs")
        rr = c[1].text_input("Rapporto ricevuto", "", key="q_rr")
        sets = D.setups()
        _as = active.setup(D)
        active.follow("q_setup", _as["id"] if _as and abs(float(_as["band_ghz"]) - lb.BAND_F.get(band, 0)) < 1.5 else None, D)
        sid = c[2].selectbox("Configurazione", [None] + [s["id"] for s in sets], key="q_setup",
                             format_func=lambda i: "—" if i is None else next(s["name"] for s in sets if s["id"] == i))
        name = c[3].text_input("Nome", (known or {}).get("name") or "", key=f"q_name_{call}")
        comment = st.text_input("Note", "", key="q_comment")
        dt = datetime.combine(d0, t0).replace(tzinfo=timezone.utc)
        if call and loc:
            calc = lb.conditions(dt, (stn["lat"], stn["lon"]), lb.latlon(loc), freq / 1000, None, stn.get("height_m") or 0)
            cc = st.columns(5)
            cc[0].metric("Distanza a terra", f"{calc.get('ground_km', 0):.0f} km")
            cc[1].metric("Percorso EME", f"{calc.get('eme_path_km', 0):,.0f} km".replace(",", "."),
                         help=i18n.tr("stazione → Luna → stazione in quel momento") + f"; {calc.get('eme_delay_s', 0):.3f} s")
            cc[2].metric("Luna EL (tu / DX)", f"{astro.shown_el(calc['moon_el']):z.1f}° / {astro.shown_el(calc.get('dx_moon_el', float('nan'))):z.1f}°")
            cc[3].metric("Spread mutuo", f"{calc.get('mutual_spread_hz', 0):.0f} Hz")
            cc[4].metric("Doppler mutuo", f"{calc.get('mutual_doppler_hz', 0):+z.0f} Hz")
            st.plotly_chart(world_fig([(stn["lat"], stn["lon"], *lb.latlon(loc), "#d62728", f"{my_loc} – {call}")],
                                      [(stn["lat"], stn["lon"], my_loc, "#1f77b4"), (*lb.latlon(loc), call, "#d62728")],
                                      (calc["sublunar_lat"], calc["sublunar_lon"]), 360), width="stretch")
        if st.button("💾 Registra QSO", type="primary", key="q_save", disabled=not (call and loc)):
            q = {"utc": dt, "call": call, "band": band, "freq_mhz": freq, "mode": mode, "submode": sub or None,
                 "rst_sent": rs or None, "rst_rcvd": rr or None, "locator": loc.upper(), "my_locator": my_loc,
                 "name": name or None, "tx_pwr": pwr or None, "setup_id": sid, "comment": comment or None}
            q["calc"] = lb.enrich(q, my_loc, stn.get("height_m") or 0)
            D.add_qso(**q)
            if name or loc:
                D.upsert_station(call, locator=loc.upper(), name=name or None, eme=1)
                D.commit()
            st.success("QSO registrato.")
    with st.expander("📥 Importa ADIF (i tuoi QSO già fatti)"):
        ups = st.file_uploader("File ADIF (.adi, .adif)", type=["adi", "adif", "txt"], accept_multiple_files=True, key="q_adif")
        only_eme = st.checkbox("Solo i QSO EME e delle bande da 10 GHz in su", True, key="q_adif_eme")
        if ups and st.button("📥 Importa", key="q_adif_go"):
            id0 = D.max_qso_id()
            n = dup = skipped = 0
            bar = st.progress(0.0)
            recs = [r for f in ups for r in lb.parse_adif(f.getvalue().decode("utf-8", "replace"))]
            eme_calls = {x["call"] for x in D.stations() if x.get("eme")}
            for k, r in enumerate(recs):
                q = lb.from_adif_record(r)
                if q is None:
                    continue
                q = lb.wsjtx_mode(q)
                # PROP_MODE EME, or (no PROP_MODE) an EME station / an EME digital mode; tropo, rain scatter… are left out
                if only_eme and lb.eme_verdict(q, eme_calls):
                    skipped += 1
                    continue
                q.pop("prop_mode", None)
                if D.qso_near(q["call"], q.get("band"), q["utc"]):       # already logged (from WSJT-X or another file)
                    dup += 1
                    continue
                q["my_locator"] = q.get("my_locator") or my_loc
                q["calc"] = lb.enrich(q, my_loc, stn.get("height_m") or 0)
                if D.add_qso(**q):
                    n += 1
                else:
                    dup += 1
                bar.progress((k + 1) / max(len(recs), 1))
            st.success(i18n.tr("QSO importati") + f": {n}" + (f" · " + i18n.tr("già presenti") + f": {dup}" if dup else "")
                       + (f" · " + i18n.tr("non EME o sotto i 10 GHz, lasciati fuori") + f": {skipped}" if skipped else ""))
            D.log_qso_import(", ".join(f.name for f in ups), id0)
    lb.fill_locators(D, my_loc, stn.get("height_m") or 0)
    lb.fill_moon_az(D, my_loc, stn.get("height_m") or 0)
    qs = D.qsos()
    if not qs:
        st.info("Nessun QSO nel log.")
        return
    from emelab import qrz
    _qso_qrz_fill(D, [q["call"] for q in qs])
    ppl = qrz.qso_people(D, {q["call"] for q in qs})
    import pandas as pd
    df = pd.DataFrame([{"ID": q["id"], "Data UTC": q["utc"].strftime("%Y-%m-%d %H:%M"), "Nominativo": q["call"],
                        "Banda": _bl(q.get("band")), "Modo": lb.mode_label(q)[0],
                        "Inviato": q.get("rst_sent") or "", "Ricevuto": q.get("rst_rcvd") or "", "Locator": q.get("locator") or "",
                        "QTH": ppl[q["call"]]["qth"], "Nome": ppl[q["call"]]["fname"], "Cognome": ppl[q["call"]]["lname"],
                        "Distanza (km)": _blank(_r(q["calc"].get("ground_km"), 0)),
                        "Percorso EME (km)": _blank(_r(q["calc"].get("eme_path_km"), 0)),
                        "AZ Luna": _blank(_r(q["calc"].get("moon_az"), 1)), "EL Luna": _blank(_r(astro.shown_el(q["calc"].get("moon_el")), 1)),
                        "AZ DX": _blank(_r(q["calc"].get("dx_moon_az"), 1)), "EL DX": _blank(_r(astro.shown_el(q["calc"].get("dx_moon_el")), 1)),
                        "Spread (Hz)": _blank(_r(q["calc"].get("mutual_spread_hz"), 0)), "Note": q.get("comment") or ""}
                       for q in qs])
    raw_cols = list(df.columns)
    df.columns = [i18n.tr(c) for c in df.columns]
    assumed = [lb.mode_label(q)[1] for q in qs]
    mcol = i18n.tr("Modo")
    sty = df.style.format(precision=1, na_rep="").apply(
        lambda col: [f"color: {ASSUMED_COLOR}" if a else "" for a in assumed], subset=[mcol])
    st.dataframe(sty, hide_index=True, width="stretch", key="q_log_table",
                 column_config=_col_config("log_qso", list(df.columns), raw_cols))
    _col_widths_editor("log_qso", raw_cols)
    if any(assumed):
        st.markdown(f"<span style='color:{ASSUMED_COLOR}'>Q65-60D</span> = " + i18n.tr(
            "sottomodo presunto: non è scritto nel log (WSJT-X non lo mette nell'ADIF), è il modo standard della banda "
            "(60D a 10 GHz, 60E da 24 GHz in su) o quello scelto nel Pianificatore."), unsafe_allow_html=True)
    st.caption("ℹ️ Rapporti in dB su 2500 Hz. Con i sottomodi larghi (60E) e Rx/Tx a 700 Hz il SNR può sembrare migliore "
               "del vero, secondo il taglio basso dell'audio: due stazioni uguali possono leggere valori diversi per lo "
               "stesso segnale. La decodifica non cambia (DL3WDG).")
    cols = lb.BAND_COLORS
    paths = {}                                       # one line per station and band, however many QSOs
    for q in qs:
        if q.get("locator") and lb.latlon(q["locator"]):
            paths[q["call"], q.get("band"), q["locator"]] = (
                *lb.latlon(q["my_locator"] or my_loc), *lb.latlon(q["locator"]), cols.get(q.get("band"), "#555"),
                f"{q['call']} {_bl(q.get('band'))}")
    fig = world_fig(list(paths.values())[-300:], height=460)
    if len(paths) > 12:                              # many stations: the legend names the bands, not each line
        for b in sorted({k[1] for k in list(paths)[-300:]}, key=lambda b: _bsk(_bl(b))):
            fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", line=dict(color=cols.get(b, "#555"), width=2),
                                     name=_bl(b), legendgroup="bands"))
        fig.for_each_trace(lambda t: t.update(showlegend=t.legendgroup == "bands"))
    st.plotly_chart(fig, width="stretch")
    c = st.columns(3, vertical_alignment="bottom")
    c[0].download_button("⬇️ Esporta ADIF", lb.to_adif(qs, stn.get("callsign") or ""), file_name="emelab_log.adi",
                         mime="text/plain")
    dl = c[1].selectbox("Elimina QSO (ID)", [None] + [q["id"] for q in qs], key="q_del",
                        format_func=lambda i: "—" if i is None else str(i))
    if dl and c[1].button("🗑️ Elimina", key="q_del_go"):
        D.delete_qso(dl)
        st.rerun()
    _qsl_upload_box(D, qs, stn.get("callsign") or "")
    _qsos_manage(D, len(qs))


def _qsl_mark(D, service, ids):
    from emelab import qsl_upload as qu
    n = qu.mark(D, service, ids)
    st.session_state["_qsl_msg"] = (service, i18n.tr("QSO segnati come inviati") + f": {n}")


def _qsl_undo(D, service):
    from emelab import qsl_upload as qu
    n = qu.undo_last(D, service)
    st.session_state["_qsl_msg"] = (service, i18n.tr("Segno tolto da") + f" {n} QSO")


def _qsl_upload_box(D, qs, my_call):
    """📤 LoTW and Club Log: ADIF of the QSOs not sent yet, then a mark on them (0.1.30)."""
    from emelab import qsl_upload as qu
    todo = {k: qu.pending(D, k, qs) for k in qu.SERVICES}
    n_all = max((len(v) for v in todo.values()), default=0)     # the same QSO goes to both: counted once
    with st.expander("📤 Invia a LoTW e Club Log" + (f" ({n_all} " + i18n.tr("QSO da inviare") + ")" if n_all else "")):
        st.caption("EMELab prepara un file ADIF con i soli QSO EME non ancora inviati (Q65 scritto come MFSK/Q65 e "
                   "PROP_MODE=EME, come li vogliono LoTW e Club Log). Caricalo con TQSL per LoTW o nella pagina "
                   "«Upload» di Club Log, poi premi «Segna come inviati»: la volta dopo il file avrà solo i QSO nuovi.")
        msg = st.session_state.pop("_qsl_msg", None)
        cols = st.columns(len(qu.SERVICES), gap="large")
        for (key, name), c in zip(qu.SERVICES.items(), cols):
            with c:
                pend = todo[key]
                st.markdown(f"##### {name}")
                if msg and msg[0] == key:
                    st.success(msg[1])
                if not pend:
                    st.caption("✅ " + i18n.tr("Tutti i QSO del log sono già stati inviati."))
                else:
                    st.markdown(f"**{len(pend)}** " + i18n.tr("QSO da inviare") + ": "
                                + ", ".join(f"{q['call']} {_bl(q.get('band'))}" for q in pend[-8:])
                                + (" …" if len(pend) > 8 else ""))
                    st.download_button("⬇️ " + i18n.tr("File ADIF per") + f" {name} ({len(pend)} QSO)",
                                       qu.adif(pend, my_call, key), file_name=qu.file_name(key, len(pend)),
                                       mime="text/plain", key=f"qsl_dl_{key}")
                    st.button("✅ " + i18n.tr("Segna come inviati") + f" ({len(pend)})", key=f"qsl_mark_{key}",
                              on_click=_qsl_mark, args=(D, key, [q["id"] for q in pend]),
                              help="premilo dopo aver caricato il file: questi QSO non verranno messi nel prossimo file")
                lb_ = qu.last_batch(D, key)
                if lb_:
                    st.caption(i18n.tr("Ultimo segno") + f": {lb_[0][:16].replace('T', ' ')} UTC, {lb_[1]} QSO")
                    st.button("↩️ " + i18n.tr("Togli l'ultimo segno"), key=f"qsl_undo_{key}", on_click=_qsl_undo,
                              args=(D, key))


def _qso_qrz_fill(D, calls):
    """QTH, first and last name of the QSO partners from QRZ.com: only the callsigns not looked up yet, on request."""
    from emelab import qrz
    todo = qrz.missing(D, calls)
    sets = openems_local.load_settings()
    user, pw = sets.get("qrz_user", ""), sets.get("qrz_pw", "")
    with st.expander("🔎 QTH, nome e cognome da QRZ.com" + (f" ({len(todo)} " + i18n.tr("da cercare") + ")" if todo else "")):
        if not (user and pw):     # 0.1.13: the QRZ.com login can be saved here too (Ivan looked for it in the Log)
            st.caption("Usa il tuo account QRZ.com (servizio XML; per l'indirizzo completo serve l'abbonamento XML Logbook Data). "
                       "Utente e password restano salvati solo su questo PC.")
            c = st.columns(3, vertical_alignment="bottom")
            u = c[0].text_input("Utente QRZ.com", user, key="q_qrz_user")
            p = c[1].text_input("Password QRZ.com", pw, type="password", key="q_qrz_pw")
            if c[2].button("💾 Salva accesso", key="q_qrz_save", disabled=not (u and p)):
                openems_local.save_settings(qrz_user=u.strip(), qrz_pw=p)
                st.rerun()
            return
        st.caption("Cerca su QRZ.com solo i nominativi del log non ancora cercati; i dati restano nel database delle "
                   "stazioni EME. Nome, cognome e QTH arrivano anche senza abbonamento XML di QRZ.com.")
        c = st.columns(2)
        go = c[0].button("🔎 Cerca i mancanti su QRZ.com", key="q_qrz_go", disabled=not todo)
        again = c[1].button("🔄 Aggiorna tutti da QRZ.com", key="q_qrz_all")
        if not (go or again):
            return
        pick = todo if go else list(dict.fromkeys(calls))
        _qrz_run(D, user, pw, pick, locator=False)


def _qsos_manage(D, n_qsos):
    with st.expander("🗑️ Cancella i QSO importati o svuota il log"):
        imp = [r for r in D.qso_imports() if r["n"]]
        if imp:
            st.markdown("**" + i18n.tr("File ADIF importati") + "**")
            for r in imp:
                c = st.columns([3, 1])
                c[0].markdown(f"{r['utc'][:16].replace('T', ' ')} UTC · {r.get('label') or ''} — {r['n']} QSO")
                if c[1].button("🗑️ Cancella", key=f"q_imp_del_{r['id']}"):
                    st.session_state["q_imp_pending"] = r["id"]
            pend = next((r for r in imp if r["id"] == st.session_state.get("q_imp_pending")), None)
            if pend:
                st.warning(i18n.tr("Cancellare i QSO importati da") + f" {pend.get('label') or ''} ({pend['n']} QSO)?")
                c = st.columns(2)
                if c[0].button("✅ Sì, cancella", key="q_imp_yes"):
                    D.delete_qso_import(pend["id"])
                    st.session_state.pop("q_imp_pending", None)
                    st.rerun()
                if c[1].button("Annulla", key="q_imp_no"):
                    st.session_state.pop("q_imp_pending", None)
                    st.rerun()
        st.markdown("**" + i18n.tr("Svuota tutto il log") + "**")
        st.caption("Cancella tutti i QSO del log, così puoi importare di nuovo i file ADIF da capo. "
                   "Le Stazioni EME e le misure restano.")
        sure = st.checkbox(i18n.tr("Confermo: cancella tutti i QSO") + f" ({n_qsos})", key="q_clear_ok")
        if st.button("🗑️ Svuota il log QSO", key="q_clear_go", disabled=not sure):
            D.clear_qsos()
            st.session_state.pop("q_clear_ok", None)
            st.rerun()


def _saved_widths(table: str) -> dict:
    return ((openems_local.load_settings().get("col_widths") or {}).get(table) or {})


def _col_config(table: str, shown: list, raw: list) -> dict:
    """Column widths the user chose for this table (saved on this PC): {shown name: Column(width=px)}."""
    w = _saved_widths(table)
    return {s: _st.column_config.Column(width=int(w[r])) for s, r in zip(shown, raw) if w.get(r)}


def _col_widths_save(table: str, raw: list):
    allw = openems_local.load_settings().get("col_widths") or {}
    allw[table] = {r: int(_st.session_state.get(f"cw_{table}_{r}") or 0) for r in raw
                   if _st.session_state.get(f"cw_{table}_{r}")}
    openems_local.save_settings(col_widths=allw)


def _col_widths_reset(table: str, raw: list):
    allw = openems_local.load_settings().get("col_widths") or {}
    allw.pop(table, None)
    openems_local.save_settings(col_widths=allw)
    for r in raw:
        _st.session_state[f"cw_{table}_{r}"] = 0


def _col_widths_editor(table: str, raw: list):
    """Widths of the table columns in pixels, remembered on this PC: the table opens the same way every time."""
    w = _saved_widths(table)
    with st.popover("↔️ Larghezza delle colonne"):
        st.caption("Larghezza in pixel di ogni colonna, ricordata su questo PC. 0 = automatica.")
        c = st.columns(4)
        for i, r in enumerate(raw):
            k = f"cw_{table}_{r}"
            if k not in _st.session_state:
                _st.session_state[k] = int(w.get(r) or 0)
            c[i % 4].number_input(r, 0, 1000, step=10, key=k, on_change=_col_widths_save, args=(table, raw))
        st.button("↩️ Larghezze automatiche", key=f"cw_{table}_reset", on_click=_col_widths_reset, args=(table, raw))


def _qso_band_filter(qs, lb):
    """One switch per band found in the log (10 GHz, 24 GHz, 47 GHz…): the statistics follow the bands left on."""
    order = list(lb.BAND_F)
    count = {}
    for q in qs:
        count[q.get("band") or "?"] = count.get(q.get("band") or "?", 0) + 1
    bands = sorted(count, key=lambda b: (order.index(b) if b in order else len(order), b))
    if len(bands) < 2:
        return qs
    st.caption("Bande da includere")
    st.markdown("<style>" + "".join(
        f".st-key-qs_band_{b} label[data-selected='true'] > span + div {{background-color: {lb.BAND_COLORS[b]} !important;}}"
        for b in bands if b in lb.BAND_COLORS) + "</style>", unsafe_allow_html=True)
    c = st.columns(6)
    on = set()
    for i, b in enumerate(bands):
        name = _bl(b)
        if c[i % len(c)].toggle(f"{name} ({count[b]})", value=True, key=f"qs_band_{b}"):
            on.add(b)
    return [q for q in qs if (q.get("band") or "?") in on]


def _qso_stats_tab(D):
    from emelab import ui_alltxt
    _qso_stats_log(D)
    ui_alltxt.stats_section(D)          # every decode of ALL.TXT at 10 GHz and up


def _qso_stats_log(D):
    from emelab import logbook as lb
    qs = D.qsos()
    if not qs:
        st.info("Nessun QSO nel log.")
        return
    qs = _qso_band_filter(qs, lb)
    if not qs:
        st.info("Nessuna banda selezionata.")
        return
    s = lb.statistics(qs)
    c = st.columns(4)
    c[0].metric("QSO", s["n"])
    c[1].metric("Bande", ", ".join(f"{_bl(b)}: {n}" for b, n in sorted(s["by_band"].items(), key=lambda x: _bsk(_bl(x[0])))))
    if "moon_el" in s:
        c[2].metric("EL Luna mediana", f"{s['moon_el']['median']:.0f}°")
    if "mutual_spread_hz" in s:
        c[3].metric("Spread mutuo mediano", f"{s['mutual_spread_hz']['median']:.0f} Hz")
    _qso_stats_charts(qs, lb)


def _qso_stats_charts(qs, lb):
    """Hour, month, Moon elevation and spread: one coloured piece per band, stacked from 10 GHz upwards."""
    order = list(lb.BAND_F)
    bands = sorted({q.get("band") or "?" for q in qs}, key=lambda b: (order.index(b) if b in order else len(order), b))
    many = len(bands) > 1

    def layout(fig, title, top):
        fig.update_layout(title=title, height=300, margin=dict(l=10, r=10, t=40, b=10), barmode="stack",
                          showlegend=many, legend=dict(orientation="h", y=1.12, x=1, xanchor="right", traceorder="normal"))
        if top <= 5:
            fig.update_yaxes(dtick=1)                                    # QSOs are counted in whole numbers
        return fig

    def of(b):
        return [q for q in qs if (q.get("band") or "?") == b]

    def utc(q):
        t = q["utc"]
        return t if isinstance(t, datetime) else datetime.strptime(t.replace("Z", ""), "%Y-%m-%dT%H:%M:%S")

    months = [i18n.tr(m) for m in planner.MONTHS_IT]
    cc = st.columns(2, vertical_alignment="bottom")
    fig, fig2 = go.Figure(), go.Figure()
    h_tot, m_tot = [0] * 24, [0] * 12
    for b in bands:
        h, m = [0] * 24, [0] * 12
        for q in of(b):
            t = utc(q)
            h[t.hour] += 1
            m[t.month - 1] += 1
        h_tot, m_tot = [a + x for a, x in zip(h_tot, h)], [a + x for a, x in zip(m_tot, m)]
        color = lb.BAND_COLORS.get(b, "#777")
        fig.add_bar(x=list(range(24)), y=h, name=_bl(b), marker_color=color)
        fig2.add_bar(x=months, y=m, name=_bl(b), marker_color=color)
    cc[0].plotly_chart(layout(fig, "QSO per ora UTC", max(h_tot)), width="stretch")
    cc[1].plotly_chart(layout(fig2, "QSO per mese", max(m_tot)), width="stretch")
    cc = st.columns(2)
    for col, k, title in ((cc[0], "moon_el", "Elevazione della Luna ai QSO (°)"), (cc[1], "mutual_spread_hz", "Spread mutuo ai QSO (Hz)")):
        val = {b: [astro.shown_el(q["calc"][k]) if k == "moon_el" else q["calc"][k] for q in of(b) if q.get("calc") and q["calc"].get(k) is not None] for b in bands}
        allv = [x for v in val.values() for x in v]
        if not allv:
            continue
        lo, hi = min(allv), max(allv)
        size = (hi - lo) / 20 or 1                       # same 20 bins for every band, so the pieces stack
        fig, tot = go.Figure(), [0] * 20
        for b in bands:                                  # counted here: plotly left out the QSO with the highest value
            if val[b]:
                n = [0] * 20
                for x in val[b]:
                    n[min(19, int((x - lo) / size))] += 1
                tot = [a + x for a, x in zip(tot, n)]
                fig.add_bar(x=[lo + size * (i + 0.5) for i in range(20)], y=n, width=size, name=_bl(b),
                            marker_color=lb.BAND_COLORS.get(b, "#777"))
        col.plotly_chart(layout(fig, title, max(tot)), width="stretch")


# ------------------------------------------------------------------ prints and database
def _prints_tab(D):
    from emelab import report
    stn = D.station()
    who = f"{stn.get('callsign') or ''} {stn.get('locator') or ''}".strip()
    st.subheader("Stampa in PDF")
    c = st.columns(3)
    if c[0].button("📒 Diario delle misure", key="pr_diary"):
        sets = {s["id"]: s for s in D.setups()}
        rows = D.measurements()
        for r in rows:
            ev = analysis.evaluate_measurement(r, sets[r["setup_id"]]) if r.get("setup_id") in sets else {}
            r["_y_exp"], r["_y_delta"] = ev.get("y_expected"), ev.get("y_delta")
            src = (r.get("calc") or {}).get(_measure_source(r["kind"])) or {}
            r["_el"] = src.get("el_radio", astro.shown_el(src.get("el")))
            r["_tb"] = _moon_tb_of(r) if r["kind"] in ("moon", "echo", "qso") else None
        adv = []
        for s in sets.values():
            adv += [f"{s['name']}: {a}" for a in analysis.advice([r for r in rows if r.get("setup_id") == s["id"]], s)]
        _st.session_state["pr_pdf"] = ("diario_misure.pdf", report.diary_pdf(rows, who, adv))
    if c[1].button("📡 Log dei QSO con mappa", key="pr_log"):
        _st.session_state["pr_pdf"] = ("log_qso.pdf", report.log_pdf(D.qsos(), who))
    with c[2]:
        qs = D.qsos()
        pick = st.multiselect("QSO per le etichette QSL", [q["id"] for q in qs], key="pr_qsl_pick",
                              format_func=lambda i: next(f"{q['call']} {q['utc']:%Y-%m-%d} {_bl(q.get('band'))}" for q in qs if q["id"] == i))
        if st.button("🏷️ Etichette QSL", key="pr_qsl", disabled=not pick):
            sel = []
            for q in qs:
                if q["id"] in pick:
                    s = D.station_of(q["call"]) or {}
                    sel.append({**q, "name": q.get("name") or s.get("name"), "address": s.get("address")})
            _st.session_state["pr_pdf"] = ("etichette_qsl.pdf", report.qsl_labels_pdf(sel, stn.get("callsign") or "",
                                                                                     stn.get("locator") or ""))
    if _st.session_state.get("pr_pdf"):
        name, data = _st.session_state["pr_pdf"]
        if i18n.get_lang() != "it":
            name = {"diario_misure.pdf": "measurement_log.pdf", "log_qso.pdf": "qso_log.pdf",
                    "etichette_qsl.pdf": "qsl_labels.pdf"}.get(name, name)
        st.download_button(f"⬇️ {name}", data, file_name=name, mime="application/pdf", type="primary")


def _database_tab(D):
    from emelab import ui_backup
    st.subheader("💾 Backup e ripristino")
    ui_backup.panel(D, "bk")
    st.divider()
    st.subheader("Database")
    st.caption(i18n.tr("Tutti i dati di EMELab sono in un unico file SQLite su questo PC") + f": `{D.path}`. " +
               i18n.tr("Puoi aprirlo anche con un programma come «DB Browser for SQLite»."))
    import pandas as pd
    tabs = {"measurements": "Misure", "qsos": "QSO", "stations": "Stazioni EME", "setups": "Configurazioni", "station": "Stazione"}
    t = st.selectbox("Tabella", list(tabs), format_func=lambda k: tabs[k], key="db_table")
    df = pd.read_sql_query(f"SELECT * FROM {t}", D.con)
    st.caption(i18n.tr("Righe") + f": {len(df)}")
    if df.empty:
        st.info("Tabella ancora vuota.")        # an empty table says «empty», in English only
    else:
        num = [c for c in df.columns if df[c].dtype.kind == "f"]          # wide enough for their numbers: -14.2226 was cut
        cells = [{c: f"{v:,.4f}".rstrip("0").rstrip(".") for c, v in zip(num, row) if v == v} for row in df[num].to_numpy()]
        st.dataframe(df, hide_index=True, width="stretch", column_config=whole_cells(cells, dict.fromkeys(num, 220))[0])
    st.download_button("⬇️ Esporta CSV", df.to_csv(index=False), file_name=f"emelab_{t}.csv", mime="text/csv")


def _credits_tab():
    from emelab import credits
    credits.render(st)


# ------------------------------------------------------------------ Mouser search (🔧 Progetto catena tab)
def _mouser_box(D):
    import pandas as pd
    from emelab import parts
    with st.expander("🔎 Cerca nel catalogo Mouser (chiave API personale)"):
        sets = openems_local.load_settings()
        c = st.columns(3)
        c[2].markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)      # the button level with the fields
        key = c[0].text_input("Chiave API Mouser (Search API)", sets.get("mouser_key", ""), type="password", key="ms_key",
                              help="gratuita su mouser.com (API Hub); resta salvata solo su questo PC")
        if c[0].button("💾 Salva chiave", key="ms_save"):
            openems_local.save_settings(mouser_key=key)
        kw = c[1].text_input("Cerca (es. «LNA 24 GHz», «GaN amplifier 10 GHz»)", key="ms_kw")
        if c[2].button("🔎 Cerca", key="ms_go", disabled=not (key and kw)):
            try:
                _st.session_state["ms_res"] = parts.mouser_search(key, kw)
            except Exception as e:
                st.error(f"Mouser: {e}")
        if _st.session_state.get("ms_res"):
            st.dataframe(pd.DataFrame(_st.session_state["ms_res"]), hide_index=True, width="stretch",
                         column_config={"datasheet": st.column_config.LinkColumn("Datasheet"),
                                        "mouser": st.column_config.LinkColumn("Mouser")})
            st.caption("Apri il datasheet, leggi i valori alla tua frequenza e aggiungi il componente nella 📚 Libreria Componenti.")


# ------------------------------------------------------------------ charts and fits
def _charts_tab(D):
    import pandas as pd
    from emelab import plots
    st.subheader("Grafici e interpolazioni")
    st.caption("Qualsiasi parametro dei QSO o delle misure contro qualsiasi altro, con interpolazione: retta, polinomio, "
               "LOESS (tendenza locale) o mediane per classi. Le condizioni di ogni QSO (Luna, spread, Doppler, atmosfera, "
               "meteo) sono quelle calcolate da EMELab.")
    src = st.radio("Dati", ["QSO", "Misure"], horizontal=True, key="pl_src")
    rows = plots.rows_from_qsos(D.qsos()) if src == "QSO" else plots.rows_from_measurements(D.measurements())
    if not rows:
        st.info("Ancora nessun dato: registra o importa QSO e misure.")
        return
    cats = sorted({r.get("band") for r in rows if r.get("band")}, key=_bsk)
    c = st.columns(4)
    sel_b = c[0].multiselect("Bande", cats, cats, key="pl_bands")
    rows = [r for r in rows if not cats or r.get("band") in sel_b]
    if src == "QSO":
        calls = sorted({r["call"] for r in rows if r.get("call")})
        sel_c = c[1].multiselect("Nominativi (vuoto = tutti)", calls, [], key="pl_calls")
        if sel_c:
            rows = [r for r in rows if r.get("call") in sel_c]
    dates = [r["utc"] for r in rows if r.get("utc")]
    if dates:
        d0, d1 = min(dates).date(), max(dates).date()
        rng = c[2].date_input("Periodo", (d0, d1), min_value=d0, max_value=d1, key="pl_dates", format="DD/MM/YYYY")
        if isinstance(rng, (list, tuple)) and len(rng) == 2:
            rows = [r for r in rows if r.get("utc") and rng[0] <= r["utc"].date() <= rng[1]]
    kind = c[3].selectbox("Tipo di grafico", ["Dispersione", "Serie nel tempo", "Istogramma", "Correlazioni"], key="pl_kind")
    cols = plots.numeric_columns(rows)
    if not cols:
        st.info("Nessun parametro numerico nel periodo scelto.")
        return
    fmt = lambda k: i18n.tr(plots.label(k))
    yd = "rst_sent_db" if "rst_sent_db" in cols else ("y_db" if "y_db" in cols else cols[0])
    xd = "moon_el" if "moon_el" in cols else cols[0]
    group = "band" if src == "QSO" else "kind"
    from emelab.logbook import BAND_COLORS
    band_col = {_bl(b): col for b, col in BAND_COLORS.items()} if group == "band" else {}
    gname = lambda g: g if group == "band" else i18n.tr(edb.KINDS.get(g, g))
    if kind == "Correlazioni":
        tgt = st.selectbox("Parametro da spiegare", cols, index=cols.index(yd), format_func=fmt, key="pl_tgt")
        cr = plots.correlations(rows, tgt)
        if not cr:
            st.info("Servono almeno 8 valori per parametro.")
            return
        st.caption("Correlazione di rango di Spearman: +1 crescono insieme, −1 uno cresce e l'altro cala, 0 nessun legame. "
                   "Indica dove guardare, non la causa.")
        top = cr[:20]
        fig = go.Figure(go.Bar(x=[v for _, v, _ in top][::-1], y=[fmt(k) for k, _, _ in top][::-1], orientation="h",
                               marker_color=["#2e7d32" if v > 0 else "#c62828" for _, v, _ in top][::-1],
                               text=[f"{v:+z.2f} (n={n})" for _, v, n in top][::-1], textposition="auto"))
        fig.update_layout(title=i18n.tr("Cosa va insieme a") + f" «{fmt(tgt)}»", height=120 + 26 * len(top),
                          margin=dict(l=10, r=10, t=40, b=10), xaxis_range=[-1, 1])
        st.plotly_chart(fig, width="stretch")
        return
    c = st.columns(4)
    ycol = c[0].selectbox("Asse Y", cols, index=cols.index(yd), format_func=fmt, key="pl_y")
    if kind == "Dispersione":
        xcol = c[1].selectbox("Asse X", cols, index=cols.index(xd), format_func=fmt, key="pl_x")
    else:
        xcol = "date"
    fk = c[2].selectbox("Interpolazione", list(plots.FITS), format_func=lambda k: plots.FITS[k], index=1 if kind != "Istogramma" else 0,
                        key="pl_fit", disabled=kind == "Istogramma")
    span = c[3].slider("Ampiezza LOESS", 0.2, 1.0, 0.5, 0.05, key="pl_span", disabled=fk != "loess",
                       help="frazione dei punti usata per ogni stima locale: più alta = curva più liscia")
    pts = [r for r in rows if isinstance(r.get(ycol), (int, float)) and (kind == "Istogramma" or isinstance(r.get(xcol), (int, float)))]
    if not pts:
        st.info("Nessun valore per questi parametri.")
        return
    fig = go.Figure()
    if kind == "Istogramma":
        for g in sorted({str(r.get(group)) for r in pts}):
            fig.add_trace(go.Histogram(x=[r[ycol] for r in pts if str(r.get(group)) == g], name=gname(g), opacity=0.75,
                                       marker_color=band_col.get(g)))
        fig.update_layout(barmode="overlay", xaxis_title=fmt(ycol), yaxis_title=i18n.tr("Numero"))
        vals = np.array([r[ycol] for r in pts])
        st.caption(i18n.tr("Mediana") + f" {np.median(vals):.2f} · " + i18n.tr("media") + f" {vals.mean():.2f} · σ {vals.std():.2f} · n {len(vals)}")
    else:
        xv = lambda r: (r["utc"] if xcol == "date" else r[xcol])
        for g in sorted({str(r.get(group)) for r in pts}):
            sub = [r for r in pts if str(r.get(group)) == g]
            fig.add_trace(go.Scatter(x=[xv(r) for r in sub], y=[r[ycol] for r in sub], mode="markers", name=gname(g),
                                     text=[f"{r.get('call') or r.get('kind') or ''} {r['utc']:%Y-%m-%d %H:%M}" if r.get("utc") else ""
                                           for r in sub], hovertemplate="%{text}<br>x=%{x}<br>y=%{y}<extra></extra>",
                                     marker=dict(size=8, opacity=0.8, color=band_col.get(g))))
        if fk != "none":
            x = np.array([r[xcol] for r in pts], float)
            y = np.array([r[ycol] for r in pts], float)
            f = plots.fit(x, y, fk, span)
            if "xs" in f:
                xs = f["xs"]
                xs_plot = pd.to_datetime(xs * 86400, unit="s") if xcol == "date" else xs
                if fk == "bins":
                    fig.add_trace(go.Scatter(x=xs_plot, y=f["ys"], mode="lines+markers", name=i18n.tr("Mediana per classe"),
                                             line=dict(color="black", width=3),
                                             error_y=dict(type="data", symmetric=False, array=f["hi"] - f["ys"], arrayminus=f["ys"] - f["lo"])))
                else:
                    fig.add_trace(go.Scatter(x=xs_plot, y=f["ys"], mode="lines", name=i18n.tr(plots.FITS[fk]),
                                             line=dict(color="black", width=3)))
                m = st.columns(4)
                m[0].metric("Punti", f["n"])
                m[1].metric("R²", f"{f['r2']:.3f}" if math.isfinite(f.get("r2", float("nan"))) else "–")
                m[2].metric("Scarto quadratico medio", f"{f['rmse']:.2f}")
                if f.get("equation"):
                    per = " (" + i18n.tr("x in giorni") + ")" if xcol == "date" else ""
                    m[3].metric("Pendenza", sig(f["coef"][-2], sign=True) + (f" ± {sig(f['slope_err'], 2)}" if f.get("slope_err") else ""),
                                help=i18n.tr("variazione di Y per unità di X") + per)
                    st.caption(f["equation"] + per)
                with st.expander("Residui (misura − interpolazione)"):
                    rf = go.Figure(go.Scatter(x=pd.to_datetime(f["x"] * 86400, unit="s") if xcol == "date" else f["x"],
                                              y=f["residuals"], mode="markers"))
                    rf.add_hline(y=0, line_color="gray")
                    rf.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10), xaxis_title=fmt(xcol), yaxis_title="Δ")
                    st.plotly_chart(rf, width="stretch")
        fig.update_layout(xaxis_title=fmt(xcol) if xcol != "date" else "UTC", yaxis_title=fmt(ycol))
    fig.update_layout(height=460, margin=dict(l=10, r=10, t=30, b=10), legend_title_text="")
    st.plotly_chart(fig, width="stretch")
    df = pd.DataFrame([{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in r.items()} for r in pts])
    st.download_button("⬇️ Dati del grafico (CSV)", df.to_csv(index=False).encode(), key="pl_csv",
                       file_name="emelab_grafico.csv" if i18n.get_lang() == "it" else "emelab_chart.csv")


# ------------------------------------------------------------------ chain sections
def _setup_pick(D, key):
    sets = D.setups()
    if not sets:
        return None
    active.follow(key, active.setup(D)["id"], D)
    sid = st.selectbox("Configurazione", [s["id"] for s in sets], key=key,
                       format_func=lambda i: next(f"{s['name']} ({_bl(s['band_ghz'])})" for s in sets if s["id"] == i))
    return next(s for s in sets if s["id"] == sid)


def _pointing_tab(D):
    from emelab import ui_dish
    ui_dish.tab(D, _pointing_errors)


def _pointing_errors(D):
    from emelab import chain, sunscan
    st.subheader("Errori e analisi")
    st.caption("Bilancio degli errori di puntamento: ogni causa indipendente si somma in quadratura (RSS). La perdita su un "
               "fascio gaussiano è −12·(θ/HPBW)² dB in una direzione; le eco proprie e il rumore solare la vedono due volte.")
    s = _setup_pick(D, "pt_setup")
    c = st.columns(3)
    f = c[0].number_input("Frequenza (GHz)", 10.0, 140.0, float(s["band_ghz"]) if s else 24.048, key="pt_f")
    Dm = c[1].number_input("Diametro parabola (m)", 0.3, 10.0, float(s["D_m"]) if s else 1.2, 0.1, key="pt_D")
    taper = c[2].number_input("Taper al bordo (dB)", 0.0, 25.0, float((s or {}).get("edge_taper_db") or 12.0), key="pt_tp")
    hp = sunscan.hpbw_deg(f, Dm, sunscan.k_from_taper(taper))
    st.markdown(f"**HPBW {hp:.3f}°** · " + i18n.tr("diametro apparente della Luna") + " ≈ 0.49–0.56° · " +
                i18n.tr("obiettivo: errore totale sotto") + f" **{hp / 10:.3f}°** (HPBW/10 → −0.12 dB)")
    c = st.columns(5)
    bits = c[0].number_input("Bit dell'encoder", 8, 24, 18, key="pt_bits")
    back = c[1].number_input("Gioco meccanico (°)", 0.0, 1.0, 0.02, 0.005, format="%.3f", key="pt_back")
    model = c[2].number_input("Residuo del modello di puntamento (°)", 0.0, 1.0, 0.03, 0.005, format="%.3f", key="pt_mod",
                              help="dalla scheda Analisi: RMS dopo la correzione con le misure di sole")
    wind = c[3].number_input("Flessione con il vento (°)", 0.0, 1.0, 0.02, 0.005, format="%.3f", key="pt_wind")
    track = c[4].number_input("Passo di inseguimento (°)", 0.0, 1.0, 0.02, 0.005, format="%.3f", key="pt_trk",
                              help="di quanto si sposta la Luna prima che il rotore corregga (metà del passo come errore medio)")
    b = chain.pointing_budget(hp, {"Encoder (½ passo)": chain.encoder_step_deg(int(bits)) / 2, "Gioco": back,
                                   "Modello": model, "Vento": wind, "Inseguimento (½ passo)": track / 2})
    m = st.columns(4)
    m[0].metric("Errore totale (RSS)", f"{b['rss_deg']:.3f}°", f"{b['fraction_hpbw']:.2f} HPBW", delta_color="off")
    m[1].metric("Perdita in una direzione", f"{b['loss_one_way_db']:.2f} dB")
    m[2].metric("Perdita sulle eco proprie", f"{b['loss_echo_db']:.2f} dB")
    m[3].metric("Moto della Luna", "≈ 0.25°/min", help=i18n.tr("in cielo la Luna si sposta di circa 15° all'ora"))
    st.dataframe([{"Causa": k, "Errore (°)": round(v, 4), "Perdita da sola (dB)": round(l, 3)} for k, (v, l) in b["terms"].items()],
                 hide_index=True, width="stretch")
    import numpy as _np
    th = _np.linspace(0, hp, 60)
    fig = go.Figure(go.Scatter(x=th, y=-12 * (th / hp) ** 2, name="una direzione"))
    fig.add_trace(go.Scatter(x=th, y=-24 * (th / hp) ** 2, name="eco proprie"))
    fig.add_vline(x=b["rss_deg"], line_dash="dot")
    fig.update_layout(title="Perdita contro errore di puntamento", xaxis_title="Errore (°)", yaxis_title="dB", height=320,
                      margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(fig, width="stretch")
    _sunscan_box(D, s, f, Dm, hp)
    _pointing_model_box(D, hp)
    from emelab import ui_tracking
    ui_tracking.tracking_box(D, hp)
    with st.expander("💡 Strategie per puntare meglio"):
        st.markdown("\n".join("- " + i18n.tr(x) for x in [
            "Misura il sole in molti punti di azimut ed elevazione: il modello di puntamento (zero AZ/EL, inclinazione dell'asse, flessione) si stima solo con dati ben distribuiti.",
            "Fai scansioni a croce o a 5 punti sul sole: l'offset del massimo è l'errore di puntamento in quel punto.",
            "A 24 e 47 GHz controlla il fuoco prima del puntamento: un feed fuori fuoco sposta e allarga il fascio.",
            "Usa la rifrazione radio, non quella ottica: sotto i 10° di elevazione alza la Luna di un decimo di grado e oltre.",
            "Insegui con passi piccoli (meno di HPBW/10) e con il gioco sempre recuperato nello stesso verso.",
            "Con vento forte la flessione cresce con il quadrato della velocità: pianifica le prove nelle ore calme (vedi Pianificatore).",
            "Verifica sulla Luna: il massimo del rumore lunare deve coincidere con la posizione calcolata."]))


def _lna_tab(D):
    from emelab import chain
    st.subheader("LNA e ricezione")
    st.caption("Ogni decimo di dB perso prima dell'LNA aggiunge circa 7 K: le perdite tra feed e LNA contano quanto la NF. "
               "Qui vedi quanto pesa ogni elemento e quanto G/T guadagni migliorandolo.")
    s = _setup_pick(D, "ln_setup")
    c = st.columns(4)
    gain = c[0].number_input("Guadagno antenna (dBi)", 20.0, 80.0, float((s or {}).get("gain_dbi") or 46.0), 0.1, key="ln_g")
    t_ant = c[1].number_input("Temperatura d'antenna (K)", 3.0, 400.0, 40.0, 1.0, key="ln_ta",
                              help="cielo + spillover verso terra, verso il cielo freddo")
    tphys = c[2].number_input("Temperatura fisica delle perdite (K)", 200.0, 340.0, 290.0, 1.0, key="ln_tp")
    c = st.columns(4)
    l_pre = c[0].number_input("Perdita prima dell'LNA (dB)", 0.0, 3.0, float((s or {}).get("line_loss_db") or 0.2), 0.05, key="ln_lp",
                              help="relè, guida, transizioni, finestra")
    nf1 = c[1].number_input("NF LNA (dB)", 0.1, 10.0, float((s or {}).get("nf_db") or 1.3), 0.05, key="ln_nf")
    g1 = c[2].number_input("Guadagno LNA (dB)", 5.0, 50.0, 25.0, 0.5, key="ln_g1")
    nf2 = c[3].number_input("NF dello stadio dopo (transverter, cavo…) (dB)", 0.5, 20.0, 8.0, 0.5, key="ln_nf2")
    stages = [chain.passive("Perdite prima dell'LNA", l_pre, tphys), {"name": "LNA", "gain_db": g1, "nf_db": nf1},
              {"name": "Stadio successivo", "gain_db": 10.0, "nf_db": nf2}]
    r = chain.rx_chain(stages, t_ant)
    gt = gain - 10 * math.log10(r["tsys_K"])
    m = st.columns(4)
    m[0].metric("NF del sistema", f"{r['nf_db']:.2f} dB")
    m[1].metric("Tsys", f"{r['tsys_K']:.0f} K")
    m[2].metric("G/T", f"{gt:.2f} dB/K")
    m[3].metric("Contributo dell'LNA", f"{r['stages'][1]['share_pct']:.0f} %")

    def gt_with(**kw):
        p = dict(l_pre=l_pre, nf1=nf1, g1=g1, nf2=nf2)
        p.update(kw)
        rr = chain.rx_chain([chain.passive("a", p["l_pre"], tphys), {"name": "b", "gain_db": p["g1"], "nf_db": p["nf1"]},
                             {"name": "c", "gain_db": 10.0, "nf_db": p["nf2"]}], t_ant)
        return gain - 10 * math.log10(rr["tsys_K"])
    st.dataframe([{"Miglioramento": i18n.tr(n), "ΔG/T (dB)": round(gt_with(**kw) - gt, 2)} for n, kw in [
        ("Perdita prima dell'LNA −0.1 dB", {"l_pre": max(l_pre - 0.1, 0)}),
        ("LNA direttamente sul feed (perdita 0.05 dB)", {"l_pre": 0.05}),
        ("NF LNA −0.3 dB", {"nf1": max(nf1 - 0.3, 0.1)}),
        ("Guadagno LNA +10 dB", {"g1": g1 + 10}),
        ("Secondo LNA (stadio dopo con NF 2 dB)", {"nf2": 2.0})]], hide_index=True, width="stretch")
    st.caption("Confronta la NF del datasheet con quella che risulta dal rumore solare (scheda Analisi): la differenza "
               "racconta le perdite nascoste e il fuoco.")
    from emelab import ui_lna_cool
    ui_lna_cool.box(D, nf1, g1, nf2, l_pre, t_ant, tphys, gain, float(s["band_ghz"]) if s else None)
    from emelab import ui_lna_market
    ui_lna_market.ideas_box(s)                    # the market survey is in the 🛒 Mercato componenti tab
    st.divider()
    st.info("📚 Il catalogo dei dispositivi (i tuoi LNA, switch, cavi… con i datasheet PDF) ora ha una scheda tutta sua: "
            "«📚 Libreria Componenti».")


POWER_BANDS = [10.368, 24.048, 47.088, 76.032, 122.25, 134.928]


def _power_devices() -> dict:
    """per band: {"kind": "PA"/"TWT"/"", "part": name, "maker": maker} — saved only on this PC"""
    return dict(openems_local.load_settings().get("power_devices") or {})


def _power_rows(D, band, kind):
    """catalogue devices with the user's corrections, then the user's own devices (same list as the catalogue box)"""
    from emelab import parts
    return parts.devices(D, band, kind)


def _power_apply(dev, kind):
    """the chosen device fills the numbers of its tab (they stay editable)"""
    ss = _st.session_state
    if not dev:
        return
    if kind == "PA":
        from emelab import cooling
        if dev.get("psat_dbm"):
            ss["sp_psat"] = ss["sp_drv_psat"] = float(dev["psat_dbm"])
        if dev.get("gain_db"):
            ss["sp_g"] = ss["sp_drv_g"] = float(dev["gain_db"])
        if dev.get("vdc") and dev.get("idc_a"):
            ss["sp_vd"], ss["sp_id"], ss["sp_dcm"] = float(dev["vdc"]), float(dev["idc_a"]), "vi"
        pae = cooling.device_thermal(dev).get("pae_pct")
        if pae:
            ss["sp_eff"] = float(pae)
        lu = dev.get("lineup") or {}
        if lu:
            ss["sp_n"], ss["sp_drv"] = int(lu.get("n", 1)), bool(lu.get("driver"))
    elif kind == "TWT" and dev.get("psat_dbm"):
        ss["tw_ps"] = round(10 ** ((float(dev["psat_dbm"]) - 30) / 10), 1)


def _power_save_cb(D, band):
    ss = _st.session_state
    kind = ss.get("pw_kind")
    kind = {"SSPA": "PA", "TWT": "TWT"}.get(kind, "")
    rows = _power_rows(D, band, kind) if kind else []
    i = ss.get(f"pw_dev_{kind}")
    if not isinstance(i, int) or not 0 <= i < len(rows):      # the selector was not on screen: saved device, else the first one
        old = _power_devices().get(f"{band:g}", {})
        i = next((j for j, r in enumerate(rows) if r["part"] == old.get("part")), 0)
    dev = rows[i] if rows else None
    allp = _power_devices()
    allp[f"{band:g}"] = {"kind": kind, "part": dev["part"] if dev else "", "maker": dev["maker"] if dev else ""}
    openems_local.save_settings(power_devices=allp)
    _power_apply(dev, kind)


def _power_tab(D):
    """Power amplifier of each band: the user says whether it is an SSPA or a TWT and which device; only that model shows."""
    st.subheader("⚡ Amplificatore di potenza per banda")
    st.caption("Per ogni banda scegli se usi un SSPA (stato solido) o un TWT e quale dispositivo: i suoi dati dal catalogo "
               "riempiono il calcolo qui sotto. La scelta resta salvata su questo PC.")
    allp = _power_devices()
    ss = _st.session_state
    c = st.columns([1, 1, 2])
    active.follow("pw_band", active.nearest(POWER_BANDS, D), D)
    band = c[0].selectbox("Banda", POWER_BANDS, key="pw_band", format_func=_bl)
    cur = allp.get(f"{band:g}", {})
    if ss.get("pw_band_prev") != band or "pw_kind" not in ss:        # new band, or tab reopened: show what was saved for it
        ss["pw_band_prev"] = band
        ss["pw_kind"] = {"PA": "SSPA", "TWT": "TWT"}.get(cur.get("kind"), "SSPA" if band < 20 else "TWT" if band < 30 else "SSPA")
        for k in ("PA", "TWT"):
            rows = _power_rows(D, band, k)
            idx = next((i for i, r in enumerate(rows) if r["part"] == cur.get("part")), 0)
            ss[f"pw_dev_{k}"] = idx
            if rows and (cur.get("kind") == k or (not cur.get("kind") and
                                                  k == {"SSPA": "PA", "TWT": "TWT"}.get(ss["pw_kind"]))):
                _power_apply(rows[idx], k)
    pick = ss.pop("pw_pick", None)                       # a chip of the market survey just added: use it on this band
    if pick:
        prow = _power_rows(D, band, "PA")
        j = next((j for j, r in enumerate(prow) if (r["part"], r["maker"]) == pick), None)
        if j is not None:
            ss["pw_kind"], ss["pw_dev_PA"] = "SSPA", j
            _power_save_cb(D, band)
            cur = _power_devices().get(f"{band:g}", {})
    for kind_msg, msg in ss.pop("pw_flash", None) or []:
        getattr(st, kind_msg)(msg)
    kind_l = c[1].radio("Tipo di amplificatore", ["SSPA", "TWT"], key="pw_kind", horizontal=True,
                        on_change=_power_save_cb, args=(D, band))
    kind = "PA" if kind_l == "SSPA" else "TWT"
    rows = _power_rows(D, band, kind)
    if rows:
        cur_i = ss.get(f"pw_dev_{kind}", 0)
        if not isinstance(cur_i, int) or not 0 <= cur_i < len(rows):
            # Streamlit can hand back the shown label (a string) instead of the index after a rerun in which the
            # options changed: go back to the saved device, else the first one
            ss[f"pw_dev_{kind}"] = next((j for j, r in enumerate(rows) if r["part"] == cur.get("part")), 0)
        i = c[2].selectbox("Il tuo dispositivo", range(len(rows)), key=f"pw_dev_{kind}",
                           format_func=lambda i: f"{rows[i]['part']} — {i18n.tr(rows[i]['maker'])}" +
                                                 (" ⚠️" if rows[i].get("check") else " ✅" if rows[i].get("verified") else "")
                                                 if isinstance(i, int) and 0 <= i < len(rows) else str(i),
                           on_change=_power_save_cb, args=(D, band))
        dev = rows[i if isinstance(i, int) and 0 <= i < len(rows) else 0]
        ss["pw_dev_obj"] = dev if kind == "PA" else None
        if ("sp_psat" if kind == "PA" else "tw_ps") not in ss:     # numbers not on screen yet: from the device
            _power_apply(dev, kind)
        info = [f"Psat {dev['psat_dbm']:.1f} dBm ({10 ** ((dev['psat_dbm'] - 30) / 10):.1f} W)" if dev.get("psat_dbm") else None,
                f"{i18n.tr('guadagno')} {dev['gain_db']:.0f} dB" if dev.get("gain_db") else None,
                i18n.tr(dev.get("notes")) if dev.get("notes") else None,
                i18n.tr("fonte") + ": " + i18n.tr(dev.get("source")) if dev.get("source") else None]
        st.info(" · ".join(x for x in info if x) + ("  \n⚠️ " + i18n.tr("valori tipici da confermare sul datasheet") if dev.get("check") else
                                                    "  \n✅ " + i18n.tr("valori verificati da te") if dev.get("verified") else "") +
                "  \n" + i18n.tr("Per correggerli: «✏️ Correggi a mano» nel Catalogo dispositivi in fondo alla pagina."))
        if not cur or cur.get("part") != dev["part"] or cur.get("kind") != kind:
            if st.button("💾 Usa questo dispositivo su questa banda", key="pw_save", type="primary"):
                _power_save_cb(D, band)
                st.rerun()
    else:
        c[2].info("Nessun dispositivo in catalogo per questa banda: aggiungilo a mano o dal datasheet nel catalogo qui sotto.")
    done = {k: v for k, v in _power_devices().items() if v.get("kind")}
    if done:
        st.markdown(i18n.tr("La tua stazione") + ": " + " · ".join(
            f"**{_bl(float(b))}** {'SSPA' if v['kind'] == 'PA' else 'TWT'} {v.get('part') or ''}" for b, v in
            sorted(done.items(), key=lambda x: float(x[0]))))
    st.caption("SSPA, driver e pre-driver in commercio per questa banda: scheda 🛒 Mercato componenti.")
    from emelab import ui_lna_market
    ui_lna_market.pa_literature(band)
    st.divider()
    if kind == "PA":
        _sspa_tab(D)
    else:
        _twt_tab(D)


def _sspa_tab(D):
    import numpy as _np
    from emelab import chain
    st.subheader("SSPA")
    st.caption("Amplificatori a stato solido: compressione con il modello di Rapp, combinazione di più moduli, perdite fino "
               "al feed, consumo e dissipatore. In Q65 si trasmette un periodo sì e uno no (50 %).")
    c = st.columns(4)
    _st.session_state.setdefault("sp_psat", 43.0)          # set by the device chosen in ⚡ RF Power
    psat = c[0].number_input("Psat di un modulo (dBm)", 10.0, 60.0, step=0.5, key="sp_psat")
    _st.session_state.setdefault("sp_g", 30.0)          # set by the device chosen in ⚡ RF Power
    g = c[1].number_input("Guadagno (dB)", 5.0, 60.0, step=0.5, key="sp_g")
    s_r = c[2].number_input("Morbidezza di Rapp s", 0.5, 10.0, 2.0, 0.5, key="sp_s", help="2 tipico GaAs/GaN; alto = limitatore netto")
    pin = c[3].number_input("Potenza di pilotaggio (dBm)", -20.0, 40.0, 10.0, 0.5, key="sp_pin")
    ss = _st.session_state
    c = st.columns(4)
    ss.setdefault("sp_n", 1)
    n = c[0].number_input("Moduli in parallelo", 1, 16, step=1, key="sp_n")
    lc = c[1].number_input("Perdita del combinatore (dB)", 0.0, 3.0, 0.3, 0.05, key="sp_lc", disabled=n == 1,
                           help="la stessa perdita la ha il divisore all'ingresso")
    lout = c[2].number_input("Perdita fino al feed (dB)", 0.0, 6.0, 0.5, 0.05, key="sp_lo", help="guida, relè, isolatore")
    ss.setdefault("sp_eff", 25.0)
    eff = c[3].number_input("Efficienza (PAE, %)", 5.0, 70.0, step=1.0, key="sp_eff")
    c = st.columns(4)
    ss.setdefault("sp_drv", False)
    drv = c[0].checkbox("Stadio pilota (driver)", key="sp_drv",
                        help="un modulo uguale (o un altro) davanti al divisore che pilota i moduli in parallelo")
    ss.setdefault("sp_dcm", "pae")
    dcm = c[1].radio("Consumo DC", ["pae", "vi"], key="sp_dcm", horizontal=True,
                     format_func=lambda x: {"pae": "dalla PAE", "vi": "da Vd × Id"}[x],
                     help="GaN in classe AB: a saturazione la corrente resta vicina a quella del datasheet; con Vd × Id il "
                          "consumo non cala se piloti meno")
    ss.setdefault("sp_vd", 28.0)
    ss.setdefault("sp_id", 1.0)
    vd = c[2].number_input("Vd (V)", 1.0, 60.0, step=0.5, key="sp_vd", disabled=dcm != "vi")
    idd = c[3].number_input("Id per modulo (A)", 0.01, 20.0, step=0.05, key="sp_id", disabled=dcm != "vi")
    if drv:
        c = st.columns(4)
        ss.setdefault("sp_drv_psat", float(psat))
        ss.setdefault("sp_drv_g", float(g))
        dpsat = c[0].number_input("Psat del pilota (dBm)", 10.0, 60.0, step=0.5, key="sp_drv_psat")
        dg = c[1].number_input("Guadagno del pilota (dB)", 5.0, 60.0, step=0.5, key="sp_drv_g")
        dsame = c[2].checkbox("Pilota sullo stesso raffreddamento", True, key="sp_dsame")
    d_out = chain.rapp_dbm(pin + dg, dpsat, s_r) if drv else pin
    pa_in = d_out - (10 * math.log10(int(n)) + (lc if n > 1 else 0.0) if drv else 0.0)
    if not drv and n > 1:
        pa_in = pin - 10 * math.log10(int(n)) - lc
    one = chain.rapp_dbm(pa_in + g, psat, s_r)
    tot = chain.combine(one, int(n), lc) - lout
    pw = 10 ** ((tot - 30) / 10)
    w = lambda dbm: 10 ** ((dbm - 30) / 10)
    dc_one = vd * idd if dcm == "vi" else w(one) / (eff / 100)
    dc_drv = (vd * idd if dcm == "vi" else w(d_out) / (eff / 100)) if drv else 0.0
    heat_one = max(dc_one + w(pa_in) - w(one), 0.0)
    heat_drv = max(dc_drv + w(pin) - w(d_out), 0.0) if drv else 0.0
    pdc = int(n) * dc_one + dc_drv
    heat = int(n) * heat_one + heat_drv
    m = st.columns(5 if drv else 4)
    m[0].metric("Potenza al feed", f"{pw:.1f} W", f"{tot:.1f} dBm", delta_color="off")
    m[1].metric("Compressione", f"{(pa_in + g) - one:.1f} dB", f"Pin {pa_in:.1f} dBm " + i18n.tr("per modulo"), delta_color="off")
    m[2].metric("Consumo DC", f"{pdc:.0f} W", f"{pdc / max(vd, 1e-3):.1f} A @ {vd:.0f} V" if dcm == "vi" else None,
                delta_color="off")
    m[3].metric("Calore da smaltire", f"{heat:.0f} W", f"{heat_one:.1f} W " + i18n.tr("per modulo"), delta_color="off")
    if drv:
        m[4].metric("Uscita del pilota", f"{d_out:.1f} dBm", f"{(pin + dg) - d_out:.1f} dB " + i18n.tr("di compressione"),
                    delta_color="off")
        st.caption(i18n.tr("Catena") + f": {pin:.1f} dBm → " + i18n.tr("pilota") + f" {d_out:.1f} dBm → " +
                   i18n.tr("divisore") + f" {int(n)}× {pa_in:.1f} dBm → " + i18n.tr("moduli") + f" {int(n)}× {one:.1f} dBm → " +
                   i18n.tr("combinatore") + f" {chain.combine(one, int(n), lc):.1f} dBm → feed {tot:.1f} dBm ({pw:.1f} W)")
    x = _np.linspace(pa_in - 25, pa_in + 10, 80)
    y = [chain.rapp_dbm(v + g, psat, s_r) for v in x]
    fig = go.Figure(go.Scatter(x=x, y=y, name="Rapp"))
    fig.add_trace(go.Scatter(x=x, y=x + g, name="lineare", line=dict(dash="dot")))
    fig.add_vline(x=pa_in, line_dash="dot")
    fig.update_layout(title="Uscita di un modulo contro pilotaggio", xaxis_title="Pin (dBm)", yaxis_title="Pout (dBm)",
                      height=320, margin=dict(l=10, r=10, t=40, b=10), yaxis_range=[min(y) - 3, psat + 3])
    st.plotly_chart(fig, width="stretch")
    st.caption("Lavora 1–2 dB sotto la saturazione: Q65 è a inviluppo costante, ma un margine protegge i transistor e "
               "riduce il calore.")
    st.divider()
    from emelab import ui_mycat
    ui_mycat.market_pick(D, float(ss.get("pw_band") or 10.368))
    dev = _catalog_box(D, ("PA",), "sp")
    dev = ss.get("pw_dev_obj") or dev                     # the device of the band chosen in ⚡ RF Power
    _heatsink_box(dev, w(one), eff, "sp", int(n), p_dc_w=dc_one,
                  extra_w=heat_drv if drv and ss.get("sp_dsame", True) else 0.0)


def _twt_tab(D):
    import numpy as _np
    from emelab import chain
    st.subheader("TWT")
    st.caption("Tubo a onda progressiva: caratteristica AM/AM e AM/PM con il modello di Saleh, alimentazioni, efficienza e "
               "perdite fino al feed. Il tubo va pilotato vicino alla saturazione, non oltre: oltre il picco la potenza cala.")
    c = st.columns(4)
    _st.session_state.setdefault("tw_ps", 20.0)          # set by the device chosen in ⚡ RF Power
    psat = c[0].number_input("Potenza di saturazione (W)", 1.0, 500.0, step=1.0, key="tw_ps")
    g0 = c[1].number_input("Guadagno di piccolo segnale (dB)", 20.0, 60.0, 35.0, 0.5, key="tw_g")
    pin = c[2].number_input("Pilotaggio (dBm)", -20.0, 30.0, 10.0, 0.5, key="tw_pin")
    lout = c[3].number_input("Perdita fino al feed (dB)", 0.0, 6.0, 0.4, 0.05, key="tw_lo")
    c = st.columns(4)
    vh = c[0].number_input("Tensione d'elica (V)", 0.0, 20000.0, 4000.0, 50.0, key="tw_vh")
    ih = c[1].number_input("Corrente di catodo (mA)", 0.0, 2000.0, 60.0, 1.0, key="tw_ih")
    pf = c[2].number_input("Filamento (W)", 0.0, 50.0, 6.0, 0.5, key="tw_pf")
    pa = c[3].number_input("Ausiliari (ventole, controllo) (W)", 0.0, 500.0, 20.0, 1.0, key="tw_pa")
    ps_dbm = 10 * math.log10(psat * 1000)
    out, ph = chain.saleh(pin, ps_dbm, g0)
    at_feed = out - lout
    pdc = vh * ih / 1000 * 0.6 + pf + pa            # collector depression returns ~40 % (typical single-stage)
    m = st.columns(4)
    m[0].metric("Potenza al feed", f"{10 ** ((at_feed - 30) / 10):.1f} W", f"{at_feed:.1f} dBm", delta_color="off")
    m[1].metric("Pilotaggio per la saturazione", f"{chain.saleh_drive_for_sat(ps_dbm, g0):.1f} dBm")
    m[2].metric("Spostamento di fase AM/PM", f"{ph:.1f}°")
    m[3].metric("Consumo stimato", f"{pdc:.0f} W", help=i18n.tr("con collettore depresso che recupera circa il 40 % della potenza del fascio"))
    x = _np.linspace(pin - 25, chain.saleh_drive_for_sat(ps_dbm, g0) + 8, 90)
    y = [chain.saleh(v, ps_dbm, g0) for v in x]
    fig = go.Figure(go.Scatter(x=x, y=[a for a, _ in y], name="AM/AM"))
    fig.add_trace(go.Scatter(x=x, y=[p for _, p in y], name="AM/PM (°)", yaxis="y2"))
    fig.add_vline(x=pin, line_dash="dot")
    fig.update_layout(title="Caratteristica del tubo (Saleh)", xaxis_title="Pin (dBm)", yaxis_title="Pout (dBm)",
                      yaxis2=dict(overlaying="y", side="right", title="AM/PM (°)", tickmode="auto", nticks=7, showgrid=False),
                      height=340, margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=1.12, x=1, xanchor="right"))
    st.plotly_chart(fig, width="stretch")
    _catalog_box(D, ("TWT",), "tw")
    with st.expander("🔧 Buone pratiche con i TWT"):
        st.markdown("\n".join("- " + i18n.tr(x) for x in [
            "Scalda il filamento per il tempo indicato dal costruttore prima di dare l'alta tensione.",
            "Il relè o lo switch d'antenna deve commutare prima della trasmissione: sequencer con ritardi adeguati.",
            "Non superare la saturazione: oltre il picco la potenza cala e la corrente d'elica cresce.",
            "Controlla la corrente d'elica: se aumenta, il fascio non è ben focalizzato o il carico è disadattato.",
            "Annota le ore di catodo nel diario: l'emissione cala con l'uso e la potenza di saturazione con lei."]))


# ------------------------------------------------------------------ signal of a station, who can I work
def _my_model(setup: dict, band: str) -> dict:
    from emelab import dx
    tsys = analysis.tsys_cold(setup, 0.0)["sys"]
    m = dx.station(band, float(setup["D_m"]), float(setup.get("tx_w") or 0) or None, "offset",
                   tsys_K=tsys, eta=float(setup.get("eta_ap") or 0.6), line_loss_db=0.0)
    m["pol"] = setup.get("pol") or openems_local.load_settings().get("my_pol")
    return m


def _band_of_setup(setup):
    from emelab import dx
    return min(dx.BAND_GHZ, key=lambda b: abs(dx.BAND_GHZ[b] - float(setup["band_ghz"])))


def _dx_models(D, band):
    from emelab import dx
    out = []
    for r in D.stations():
        e = D.directory_of(r.get("data", {})).get(band)
        if not e or not r.get("locator"):
            continue
        m = dx.from_directory(e, band)
        try:
            loc = astro.locator_to_latlon(r["locator"])
        except Exception:
            continue
        if m:
            m["pol"] = (r.get("data", {}).get("pol") or {}).get(band)
            out.append({"call": r["call"], "locator": r["locator"], "loc": loc, "model": m, "antenna": e.get("antenna"),
                        "power_w": e.get("power_w"), "heard": (r.get("data", {}).get("heard") or {}).get("n")})
    return out


def _model_at(D, band, t, me_now):
    """Your station as it was at time t on this band (station history), or the current configuration."""
    from emelab import dx
    h = D.setup_at(band, t)
    if not h or not h.get("dish_m"):
        return me_now, None
    m = dx.station(band, float(h["dish_m"]), h.get("power_w") or me_now.get("power_w"), h.get("dish_kind") or "offset",
                   tsys_K=None, eta=h.get("eta") or None)
    if h.get("nf_db") is not None:
        tsys_setup = {"nf_db": h["nf_db"], "line_loss_db": h.get("line_loss_db") or 0.0, "spill": 0.9}
        m["tsys_K"] = analysis.tsys_cold(tsys_setup, 0.0)["sys"]
    else:
        m["tsys_K"] = me_now["tsys_K"]
    m["pol"] = h.get("pol") or me_now.get("pol")
    return m, h["from_utc"][:10]


def _learned_offset(D, band, me, my_loc, models):
    """Median of (reported − predicted) on the QSOs of this band, each QSO with the station of its period (station
    history): what EMELab has learned about your station, overall and period by period."""
    from emelab import dx
    key = ("em_offset", band, len(D.qsos(band=band)), len(D.history(band)))
    if _st.session_state.get("em_off_key") == key:
        return _st.session_state["em_off"]
    by = {m["call"]: m for m in models}
    pairs, per = [], {}
    for q in D.qsos(band=band)[-200:]:
        m = by.get(q["call"])
        v = _num_rst(q.get("rst_sent"))
        if not m or v is None:
            continue
        t = edb.parse_utc(q["utc"]) if isinstance(q["utc"], str) else q["utc"]
        mine, epoch = _model_at(D, band, t, me)
        r = dx.link_at(t, mine, my_loc, m["model"], m["loc"], band)
        if r:
            pairs.append((v, r["snr_a_hears_b"]))
            per.setdefault(epoch or "configurazione attuale", []).append((v, r["snr_a_hears_b"]))
    res = dx.learn_offset(pairs)
    res["epochs"] = {k: dx.learn_offset(v) for k, v in sorted(per.items())}
    _st.session_state["em_off_key"], _st.session_state["em_off"] = key, res
    return res


ASSUMED_COLOR = "#e8590c"        # assumed values (e.g. a Q65 submode the log does not say): orange
STD_AIR = "atmosfera standard 15 °C, 60 %"        # what the link budget uses where there is no forecast


def _assumed_line(items):
    """«presunto: …» in orange under a result, with what the calculation assumed (nothing when there is nothing)."""
    if items:
        st.markdown(f"<span style='color:{ASSUMED_COLOR}'>" + i18n.tr("presunto") + "</span>: "
                    + ", ".join(i18n.tr(a) for a in items), unsafe_allow_html=True)


def _num_rst(v):
    try:
        return float(str(v).replace("+", ""))
    except (TypeError, ValueError):
        return None


def _model_header(D, stn, setup, band):
    """Your station in the model and what EMELab learned from your QSOs (shared by the sub-tabs)."""
    me = _my_model(setup, band)
    my_loc = (stn["lat"], stn["lon"])
    models = _dx_models(D, band)
    off = _learned_offset(D, band, me, my_loc, models)
    return me, my_loc, models, off


def _rank_view(D, stn, s, band, q65):
    from emelab import dx
    me, my_loc, models, off = _model_header(D, stn, s, band)
    if not models:
        st.info("Importa la EME Directory (scheda Stazioni EME) per avere antenna e potenza delle altre stazioni.")
        return
    m = st.columns(4)
    m[0].metric("La tua stazione", f"{me['D_m']:.2f} m · {me['power_w']:.0f} W")
    m[1].metric("Tsys senza Luna", f"{me['tsys_K']:.0f} K")
    m[2].metric("Correzione appresa dai QSO", f"{off['offset_db']:+z.1f} dB" if off["n"] else "–",
                f"n={off['n']}" + (f", ±{off['mad_db']:.1f} dB" if off.get("mad_db") else ""), delta_color="off")
    m[3].metric("Stazioni con dati", len(models))
    if len(off.get("epochs", {})) > 1 or (off.get("epochs") and "configurazione attuale" not in off["epochs"]):
        with st.expander("📜 Correzione per periodo (storico della stazione)"):
            st.dataframe([{"Dal": i18n.tr(k), "QSO": v["n"], "Misura − teoria (dB)": round(v["offset_db"], 1),
                           "Dispersione (dB)": round(v["mad_db"], 1) if v.get("mad_db") is not None else None}
                          for k, v in off["epochs"].items()], hide_index=True, width="stretch")
            st.caption("Quanto i rapporti che hai dato (come ricevevi l'altra stazione) si scostano dal modello in ogni "
                       "periodo: un valore molto negativo indica perdite, puntamento o Tsys peggiori del previsto.")
    c = st.columns(3)
    hours = c[0].number_input("Prossime ore", 6, 336, 48, 6, key="sg_h")
    min_el = c[1].number_input("Elevazione minima (°)", 0.0, 60.0, 10.0, 1.0, key="sg_el")
    if c[2].button("🏆 Calcola la classifica", type="primary", key="sg_go"):
        with st.spinner("Calcolo delle finestre comuni…"):
            _st.session_state["sg_rank"] = dx.rank(me, my_loc, models, band, datetime.now(timezone.utc), float(hours),
                                                   15.0, float(min_el), off["offset_db"] if off["n"] >= 5 else 0.0,
                                                   mode=q65, my_ok=_my_moon_ok(stn), h_me=stn.get("height_m") or 0.0)
            _st.session_state["sg_rank_key"] = (band, q65)
    rk = _st.session_state.get("sg_rank") if _st.session_state.get("sg_rank_key") == (band, q65) else None
    if rk:
        st.dataframe([{"Nominativo": r["call"], "Locator": r["locator"], "Antenna": r.get("antenna"), "Potenza (W)": r.get("power_w"),
                       "Probabilità": dx.percent(r['probability']),
                       "Momento migliore (UTC)": r["best"]["utc"].strftime("%Y-%m-%d %H:%M") if r["best"] else "–",
                       "Ore in comune": round(r["hours_common"], 1),
                       "Lo ricevi a (dB)": round(r["best"]["snr_a_hears_b"], 1) if r["best"] else None,
                       "Ti riceve a (dB)": round(r["best"]["snr_b_hears_a"], 1) if r["best"] else None,
                       "Modo": "Q65-" + r["best"]["mode"] if r["best"] else "", "Spread (Hz)": round(r["best"]["spread_hz"]) if r["best"] else None,
                       "Dpol (°)": round(r["best"]["dpol_deg"]) if r["best"] else None,
                       "Margine (dB)": round(r["best"]["margin_db"], 1) if r["best"] else None,
                       "Sentito (ALL.TXT)": str(r["heard"]) if r.get("heard") else "",
                       "Nota": ("⚠️ " + i18n.tr("spread oltre la tolleranza")) if r["best"] and not r["best"]["spread_ok"] else ""}
                      for r in rk], hide_index=True, width="stretch",
                     **_open_in_planner_kw(rk, s, float(min_el)))
        st.caption("👆 " + i18n.tr("Clicca una riga o un nominativo: diventa la stazione in alto e si aprono le sue finestre."))
        if any(r["best"] and not r["best"]["spread_ok"] for r in rk):
            st.warning(f"Per alcune stazioni il mutual spread supera quello che Q65-{q65} tollera "
                       f"({dx.Q65_SPREAD_MAX[q65]:.0f} Hz): la soglia è estrapolata e il margine penalizzato.")
        st.caption("Probabilità stimata dal margine sulla soglia Q65 (±2 dB di incertezza tra modello e QSB). "
                   "«Sentito» = quante decodifiche hai di quella stazione nel tuo ALL.TXT.")
        _assumed_line([STD_AIR])


def _wx_day(lat, lon, d0):
    """Open-Meteo hourly forecast for one UTC day at a place (and the next, for the last hour), {hour datetime: values}."""
    from emelab.ui_meteo import kept_forecast

    def fetch():
        t0 = datetime.combine(d0, time(0, 0), tzinfo=timezone.utc)
        last = (d0 - datetime.now(timezone.utc).date()).days >= 15          # the forecast ends that day
        return {w["utc"]: w for w in weather.open_meteo_series(lat, lon, t0, 1 if last else 2)}
    data, err = kept_forecast(("day", round(lat, 2), round(lon, 2), str(d0)), fetch)
    if err:
        raise err
    return data


def _wx_cell(w) -> str:
    if not w:
        return ""
    parts = [f"{w['t_c']:.0f}°C" if w.get("t_c") is not None else "", f"{w['rh']:.0f}%" if w.get("rh") is not None else ""]
    if w.get("rain_prob") is not None:
        parts.append(f"☔{w['rain_prob']:.0f}%")
    if w.get("rain_mmh"):
        parts.append(f"{w['rain_mmh']:.1f} mm/h")
    if w.get("gust_ms") is not None:
        parts.append(f"💨{w['gust_ms']:.0f} m/s")
    return " ".join(p for p in parts if p)


def _signal_view(D, stn, setup, band, q65, dxs, use_fc):
    """The signal of one day with the station chosen at the top: SNR both ways, threshold, where the Moon is from
    both stations, local times and the weather at both ends (Open-Meteo, from the locators)."""
    from emelab import dx, tz, wizard, wxpath
    if not dxs:
        st.info("Scegli la stazione corrispondente in alto (nominativo o locator) per vedere il segnale.")
        return
    me, my_loc, models, off = _model_header(D, stn, setup, band)
    offset = off["offset_db"] if off["n"] >= 5 else 0.0
    call = dxs["call"]
    model, assumed = _planner_dx_model(D, band, call, dxs["locator"])
    k = call or dxs["locator"]
    c = st.columns(3)
    d0 = c[0].date_input("Giorno (UTC)", datetime.now(timezone.utc).date(), key="sg_day", format="DD/MM/YYYY")
    pw = c[1].number_input("Sua potenza (W)", 0.1, 2000.0, float(model["power_w"]), key=f"sg_pw_{k}_{band}")
    dd = c[2].number_input("Sua parabola (m)", 0.3, 20.0, float(model["D_m"]), 0.1, key=f"sg_dd_{k}_{band}")
    POLS = {"V": "Verticale", "H": "Orizzontale", "HV": "Commutabile H/V"}
    c = st.columns(2)
    my_def = me.get("pol") or dx.default_pol(*my_loc)
    my_pol = c[0].selectbox("La tua polarizzazione", list(POLS), index=list(POLS).index(my_def), key="sg_mypol",
                            format_func=lambda k: POLS[k], help="lineare: in Europa e nel resto del mondo di solito "
                            "verticale, in Nord America orizzontale")
    dx_def = model.get("pol") or dx.default_pol(*dxs["loc"])
    dx_pol = c[1].selectbox("Sua polarizzazione", list(POLS), index=list(POLS).index(dx_def), key=f"sg_dxpol_{k}",
                            format_func=lambda k: POLS[k])
    if (my_pol != my_def or dx_pol != dx_def) and call:
        if c[0].button("💾 Ricorda le polarizzazioni", key="sg_polsave"):
            openems_local.save_settings(my_pol=my_pol)
            data = (D.station_of(call) or {}).get("data", {})
            D.upsert_station(call, data={"pol": {**(data.get("pol") or {}), band: dx_pol}})
            D.commit()
    me = dict(me, pol=my_pol)
    other = dx.station(band, dd, pw if pw != float(model["power_w"]) or "potenza" not in assumed else None,
                       model.get("kind", "prime"), assumed=tuple(a for a in assumed if a not in ("potenza", "Tsys", "efficienza")))
    other["pol"] = dx_pol
    wx_me = wx_dx = {}
    if use_fc and 0 <= (d0 - datetime.now(timezone.utc).date()).days < 16:
        try:
            wx_me = _wx_day(my_loc[0], my_loc[1], d0)
            wx_dx = _wx_day(dxs["loc"][0], dxs["loc"][1], d0)
        except Exception as e:
            st.warning(i18n.tr("Previsioni non disponibili") + ": " + i18n.tr(autofill._why(e)))
    elif use_fc:
        st.caption("Previsioni meteo solo per i prossimi 16 giorni: per questo giorno valori tipici.")
    hz = _my_horizon()
    h_me = stn.get("height_m") or 0.0
    rows, table, no_wx = [], [], False
    t0 = datetime.combine(d0, time(0, 0), tzinfo=timezone.utc)
    for i in range(0, 24 * 4):
        t = t0 + timedelta(minutes=15 * i)
        w_me, w_dx = wxpath.wx_at(wx_me, t), wxpath.wx_at(wx_dx, t)
        mb = planner.moon_both(t, my_loc, dxs["loc"], h_me)
        if hz and not wizard.visible(hz, mb["az_me"], mb["el_me"]):
            continue                                   # Moon behind your obstacles
        r = dx.link_at(t, me, my_loc, other, dxs["loc"], band, wx_a=w_me, wx_b=w_dx, h_a=h_me, mode=q65,
                       offset_db=offset)
        if not r:
            continue
        rows.append(r)
        no_wx = no_wx or not w_me or not w_dx
        if t.minute % 30 == 0:
            lt_me, lt_dx = tz.local_time(*my_loc, t), tz.local_time(*dxs["loc"], t)
            row = {"UTC": t.strftime("%H:%M"), "Ora locale (te)": lt_me[0].strftime("%H:%M") + ("*" if lt_me[2] else ""),
                   "Ora locale DX": lt_dx[0].strftime("%H:%M") + ("*" if lt_dx[2] else ""),
                   "Luna da te AZ/EL (°)": f"{mb['az_me']:.0f} / {mb['el_me_radio']:.0f}",
                   "Luna dal DX AZ/EL (°)": f"{mb['az_dx']:.0f} / {mb['el_dx_radio']:.0f}",
                   "Probabilità QSO": dx.percent(dx.probability(r['margin_db'])),
                   "Lo ricevi a (dB)": round(r["snr_a_hears_b"], 1), "Ti riceve a (dB)": round(r["snr_b_hears_a"], 1),
                   "Margine (dB)": round(r["margin_db"], 1), "Spread (Hz)": round(r["spread_hz"]),
                   "Dpol (°)": round(r["dpol_deg"])}
            if wx_me or wx_dx:
                row.update({"Meteo da te": _wx_cell(w_me), "Meteo DX": _wx_cell(w_dx)})
            table.append(row)
    if not rows:
        st.info("La Luna non è visibile da entrambi in quel giorno.")
        return
    xs, gap = [], []                     # a break in the lines where the Moon is not visible from both
    for i, r in enumerate(rows):
        if i and (r["utc"] - rows[i - 1]["utc"]).total_seconds() > 16 * 60:
            xs.append(r["utc"] - timedelta(minutes=1))
            gap.append(True)
        xs.append(r["utc"])
        gap.append(False)
    it = iter(rows)
    pts = [None if g else next(it) for g in gap]
    yv = lambda f: [None if p is None else f(p) for p in pts]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=xs, y=yv(lambda r: r["snr_a_hears_b"]), name="lo ricevi"))
    fig.add_trace(go.Scatter(x=xs, y=yv(lambda r: r["snr_b_hears_a"]), name="ti riceve"))
    fig.add_trace(go.Scatter(x=xs, y=yv(lambda r: r["threshold_db"]), name=f"soglia Q65-{q65}" if i18n.get_lang() == "it" else f"Q65-{q65} threshold", line=dict(dash="dot")))
    fig.update_layout(title=f"{k} — " + i18n.tr("SNR atteso in 2500 Hz"), yaxis_title="dB", height=360,
                      margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(fig, width="stretch")
    b = max(rows, key=lambda r: r["margin_db"])
    hb = b["detail"][0]
    st.markdown(f"{i18n.tr('Momento migliore')}: **{b['utc']:%H:%M} UTC** · EL {astro.shown_el(b['el_a']):.0f}° / {astro.shown_el(b['el_b']):.0f}° · "
                f"spread {b['spread_hz']:.0f} Hz · **Q65-{b['mode']}** · Dpol {b['dpol_deg']:+z.0f}° ({b['pol_a']}/{b['pol_b']}: " +
                i18n.tr("perdita di polarizzazione") + f" {b['pol_loss_db']:.1f} dB) · " + i18n.tr("perdita di tratta") +
                f" {hb['path_loss_db']:.1f} dB · " + i18n.tr("fasci sulla Luna") + f" {hb['bwf_db']:.1f} dB · Tsys {hb['tsys_K']:.0f} K")
    if not b["spread_ok"]:
        st.warning(f"Il mutual spread ({b['spread_hz']:.0f} Hz) supera quello che Q65-{q65} tollera "
                   f"({dx.Q65_SPREAD_MAX[q65]:.0f} Hz): la soglia è estrapolata e il margine penalizzato.")
    _assumed_line([*other["assumed"], *([i18n.tr(STD_AIR) + (" (DX)" if wx_me and not wx_dx else "")] if no_wx else [])])
    if table:
        import pandas as pd
        st.markdown("#### 🔎 " + i18n.tr("La giornata ogni 30 minuti"))
        df = pd.DataFrame(table)
        df.columns = [i18n.tr(c) for c in df.columns]
        bg = pd.DataFrame("", index=df.index, columns=df.columns)
        top = max(t["Margine (dB)"] for t in table)
        for i, t in enumerate(table):
            if t["Margine (dB)"] >= top - 1.0:
                bg.iloc[i, :] = BEST_ROW_CSS
        _st.dataframe(df.style.apply(lambda _: bg, axis=None).format(lambda v: f"{v:g}" if isinstance(v, float) else v),
                      hide_index=True, width="stretch", column_config={
                          i18n.tr("Ora locale (te)"): _st.column_config.Column(help=i18n.tr("la tua ora locale (fuso orario dal locator)")),
                          i18n.tr("Meteo da te"): _st.column_config.Column(help=i18n.tr(WX_HELP)),
                          i18n.tr("Meteo DX"): _st.column_config.Column(help=i18n.tr(WX_HELP)),
                          **_planner_help()})
        st.caption(i18n.tr("Solo i momenti con la Luna sopra il tuo orizzonte libero e visibile dalla stazione corrispondente. "
                           "Righe verdi: entro 1 dB dal margine migliore della giornata.")
                   + (" " + i18n.tr("Il meteo (Open-Meteo, dal locator) entra nel calcolo: umidità e pressione cambiano "
                                    "l'attenuazione e il rumore di cielo ai due capi.") if wx_me and wx_dx else ""))


WX_HELP = ("previsione Open-Meteo per quell'ora: temperatura, umidità relativa, probabilità di pioggia (☔), pioggia "
           "in mm/h, raffiche di vento (💨). Per la stazione corrispondente dalle coordinate del suo locator")


# ------------------------------------------------------------------ device catalogue and heat sink
def _num_cell(v) -> str:
    """number for a table cell: empty instead of None / NaN"""
    return "" if v is None or v != v else f"{v:g}"


CAT_BANDS = [10.368, 24.048, 47.088, 76.032, 122.25, 134.928]
_ROLE = {"driver": "Driver", "predriver": "Pre-driver"}           # power devices of the user's library that are not a PA
_EDIT_FIELDS = [("f_lo", "Da GHz"), ("f_hi", "A GHz"), ("gain_db", "Guadagno (dB)"), ("nf_db", "NF (dB)"),
                ("p1db_dbm", "P1dB (dBm)"), ("psat_dbm", "Psat (dBm)"), ("vdc", "Tensione (V)"), ("idc_a", "Corrente (A)")]
_PDF_LABEL = {"f_range": "Da/A GHz", "gain_db": "Guadagno", "nf_db": "NF", "p1db_dbm": "P1dB", "psat_dbm": "Psat",
              "vdc": "Tensione", "idc_a": "Corrente", "rth_jc": "R giunzione–case", "tj_max": "Tj max", "pae_pct": "PAE"}


def _datasheet_url(r: dict) -> str:
    """The web page of a device: the address in its source (or datasheet) if there is one, else a datasheet search."""
    import re
    from emelab import catalog
    for t in (r.get("datasheet"), r.get("source")):
        m = re.search(r"https?://\S+", str(t or ""))
        if m:
            return m.group(0).rstrip(").,;")
    return catalog.search_links(r.get("part") or "", r.get("maker") or "")["Datasheet (web)"]


def whole_cells(rows, widest):
    """column_config and row height that show every text whole. Streamlit cuts a cell wider than its column and wraps
    it only in rows over 64 px: each column in `widest` is as wide as its text up to that width, then the rows grow."""
    def size(x):   # px, the 14 px font of the tables: near enough to the real widths, never under
        return 20 + 14.3 * sum(0.27 if c in " iljI.,:;'|!·°" else 0.36 if c in "tfr()-/[]«»" else 0.85 if c in "mwMW%—@" else
                               0.63 if c.isupper() else 0.53 if ord(c) < 0x2000 else 0.9 for c in str(x))
    cfg, lines = {}, 1
    for c, top in widest.items():
        w = max([size(c), *(size(r[c]) for r in rows if r.get(c))])
        cfg[c] = _st.column_config.Column(width=int(min(w, top)))
        if w > top:
            lines = max(lines, -int(-(w - 20) // (top - 60)))
    return cfg, None if lines == 1 else max(66, 12 + 19 * lines)


def _catalog_box(D, kinds, key):
    """Devices for the band from EMELab's catalogue (with the user's corrections) and the user's library; every
    device can be corrected by hand or from its datasheet PDF, and the correction can be undone."""
    import pandas as pd
    from emelab import catalog, parts
    ss = _st.session_state
    st.subheader("📚 Catalogo dispositivi")
    if key != "mcc":
        st.caption("I tuoi componenti, con i datasheet PDF, si aggiungono nella scheda «📚 Libreria Componenti».")
    for kind_msg, msg in ss.pop(f"{key}_flash", None) or []:
        getattr(st, kind_msg)(msg)
    c = st.columns(3)
    active.follow(f"{key}_cb", active.nearest(CAT_BANDS, D), D)
    band = c[0].selectbox("Banda", CAT_BANDS, key=f"{key}_cb", format_func=_bl)
    kind_lbl = {k: catalog.TYPES[k] for k in kinds}
    kind = c[1].selectbox("Tipo", list(kinds), format_func=lambda k: kind_lbl[k], key=f"{key}_ck")
    rows = parts.devices(D, band, kind)
    if rows:
        def source(r):
            if r["origin"] == "catalog":
                return i18n.tr(r.get("source"))
            who = i18n.tr("corretto da te") if r["origin"] == "edited" else i18n.tr("📚 Libreria Componenti")
            return f"{who}: {r.get('source') or ''}".rstrip(": ")
        tab = pd.DataFrame([{"Sigla": r["part"], "Produttore": i18n.tr(r["maker"]), "Da GHz": _num_cell(r.get("f_lo")),
                             "A GHz": _num_cell(r.get("f_hi")), "Guadagno (dB)": _num_cell(r.get("gain_db")),
                             "NF (dB)": _num_cell(r.get("nf_db")), "Psat (dBm)": _num_cell(r.get("psat_dbm")),
                             "Note": " · ".join(x for x in (i18n.tr(_ROLE.get(r.get("role"), "")),
                                                             i18n.tr(r.get("notes")) if r.get("notes") else "") if x),
                             "Fonte": source(r), "Datasheet": _datasheet_url(r),
                             "Verificato": "✅" if r.get("verified") else "⚠️" if r.get("check") else ""} for r in rows])
        tab.columns = [i18n.tr(x) for x in tab.columns]
        cfg, high = whole_cells(tab.to_dict("records"), {i18n.tr("Sigla"): 180, i18n.tr("Produttore"): 170, i18n.tr("Note"): 450, i18n.tr("Fonte"): 180})
        st.dataframe(tab, hide_index=True, width="stretch", column_config=cfg, row_height=high)
        st.caption("⚠️ = valori tipici da confermare sul datasheet attuale alla tua frequenza. ✅ = valori inseriti o "
                   "corretti da te (restano su questo PC). Le celle vuote vanno lette dal datasheet: EMELab non inventa i numeri.")
    else:
        st.info("Nessun dispositivo per questa banda: aggiungilo a mano o dal datasheet qui sotto.")
    NEW = len(rows)
    pick = ss.pop(f"{key}_pick", None)                    # device just saved: select it
    if pick:
        ss[f"{key}_cs"] = next((i for i, r in enumerate(rows) if (r["part"], r["maker"]) == pick), NEW)
    if not isinstance(ss.get(f"{key}_cs"), int) or ss[f"{key}_cs"] > NEW:
        ss[f"{key}_cs"] = 0
    i = c[2].selectbox("Il tuo dispositivo", range(NEW + 1), key=f"{key}_cs",
                       format_func=lambda i: "➕ " + i18n.tr("Nuovo dispositivo") if i == NEW else
                       f"{rows[i]['part']} — {rows[i]['maker']}" + (" ✅" if rows[i].get("verified") else ""))
    sel = rows[i] if i < NEW else None
    if sel:
        links = catalog.search_links(sel["part"], sel["maker"] if sel["maker"] != "—" else "")
        lc = st.columns(len(links))
        for col, (k, u) in zip(lc, links.items()):
            col.link_button("🔎 " + k, u)
    title = (("✏️ " + i18n.tr("Correggi a mano i valori di") + f" {sel['part']} " + i18n.tr("o caricane il datasheet (PDF)"))
             if sel else "➕ " + i18n.tr("Nuovo dispositivo: inserisci i valori a mano o caricane il datasheet (PDF)"))
    with st.expander(title, expanded=sel is None):
        _device_editor(D, key, kind, sel)
    return sel


def _device_editor(D, key, kind, sel):
    """Form to correct a device (or add a new one): values typed by hand or read from its datasheet PDF, saved in the
    user's library as verified; a corrected catalogue device can go back to the catalogue values."""
    from emelab import catalog, parts
    ss = _st.session_state
    up = st.file_uploader("📄 Datasheet PDF (facoltativo): EMELab legge i valori e li mette nei campi qui sotto",
                          type=["pdf"], key=f"{key}_ds_{sel['part'] if sel else 'new'}")
    found = {}
    if up is not None:
        from emelab import stations as stn
        try:
            found = catalog.read_datasheet(stn.pdf_text(up.getvalue()))
        except Exception as e:
            st.error(f"PDF: {e}")
        lines = found.pop("_lines", {})
        if lines:
            st.caption(i18n.tr("Valori trovati nel PDF (controllali: prendo il valore tipico della riga)") + ":  \n" +
                       "  \n".join(f"**{i18n.tr(_PDF_LABEL.get(k, k))}** ← «{v}»" for k, v in lines.items()))
        elif not found:
            st.warning("Nel PDF non ho trovato valori leggibili (forse è una scansione): inseriscili a mano qui sotto.")
    if sel and sel.get("pdf_path"):
        from emelab import parts_pdf
        if st.button("📄 Apri il PDF", key=f"{key}_open_{sel['part']}"):
            if not parts_pdf.open_file(sel["pdf_path"]):
                st.warning(i18n.tr("Non riesco ad aprire il PDF") + f": {sel['pdf_path']}")
    base = sel or {}
    stamp = f"{key}_{abs(hash((base.get('part'), base.get('maker'), base.get('origin'), base.get('updated'), up.file_id if up else '')))}"
    c = st.columns([2, 2, 3])
    fixed = bool(sel) and sel["origin"] != "mine"        # a catalogue device keeps its name: that is how it is matched
    part = c[0].text_input("Sigla", base.get("part") or (up.name.rsplit(".", 1)[0] if up else ""), key=f"{stamp}_p",
                           disabled=fixed)
    maker = c[1].text_input("Produttore", base.get("maker") or "", key=f"{stamp}_m", disabled=fixed)
    src = c[2].text_input("Fonte o link al datasheet", base.get("source") if sel and sel["origin"] != "catalog" else
                          (up.name if up else ""), key=f"{stamp}_s")
    vals = {}
    cc = st.columns(len(_EDIT_FIELDS))
    for col, (k, lab) in zip(cc, _EDIT_FIELDS):
        v = found.get(k, base.get(k))
        vals[k] = col.number_input(lab, value=None if v is None else float(v), key=f"{stamp}_{k}", format="%g")
    extra = {k: found[k] for k in ("rth_jc", "tj_max", "pae_pct") if k in found}
    notes0 = base.get("notes") or ""
    if extra:
        notes0 = "; ".join(x for x in [notes0, ", ".join(f"{k}={v:g}" for k, v in extra.items())] if x)
    notes = st.text_area("Note", notes0, key=f"{stamp}_n", height=68)
    if sel and sel["origin"] == "catalog" and sel.get("check"):
        st.caption("⚠️ Valori tipici del catalogo: salvandoli dopo averli controllati sul datasheet diventano ✅ verificati da te.")
    if sel and sel["origin"] == "edited":
        cat = sel.get("catalog") or {}
        st.caption(i18n.tr("Valori del catalogo EMELab") + ": " + " · ".join(
            f"{i18n.tr(lab)} {_num_cell(cat.get(k)) or '—'}" for k, lab in _EDIT_FIELDS))
    b = st.columns(3)
    if b[0].button("💾 Salva i valori (verificati da te)", key=f"{stamp}_save", type="primary",
                   disabled=not (part or "").strip()):
        part_s, maker_s = (sel["part"], sel["maker"]) if fixed else (part.strip(), maker.strip() or "—")
        if sel and sel["origin"] == "mine" and (part_s, maker_s) != (sel["part"], sel["maker"]):
            parts.delete(D, sel["id"])                    # renamed own device: replace the old row
        ltype = (parts.find(D, sel["part"], sel["maker"]) or {}).get("type") if sel and sel["origin"] == "mine" else None
        parts.save(D, part=part_s, maker=maker_s, type=ltype or parts.KIND_TO_TYPE[kind], datasheet=src.strip() or None,
                   notes=notes.strip() or None, tech=base.get("tech"), verified=1,
                   **{lk: vals[ck] for lk, ck in parts.NUM_FIELDS})
        ss[f"{key}_pick"] = (part_s, maker_s)
        ss[f"{key}_flash"] = [("success", i18n.tr("Valori salvati e segnati come verificati da te (solo su questo PC)") +
                               f": {part_s}")]
        st.rerun()
    if sel and sel["origin"] == "edited" and b[1].button("↩️ Ripristina i valori del catalogo", key=f"{stamp}_rev"):
        parts.revert(D, sel["part"], sel["maker"])
        ss[f"{key}_pick"] = (sel["part"], sel["maker"])
        ss[f"{key}_flash"] = [("info", i18n.tr("Ripristinati i valori del catalogo EMELab") + f": {sel['part']}")]
        st.rerun()
    if sel and sel["origin"] == "mine" and b[1].button("🗑️ Elimina dalla 📚 Libreria Componenti", key=f"{stamp}_del"):
        parts.delete(D, sel["id"])
        ss[f"{key}_flash"] = [("info", i18n.tr("Eliminato dalla 📚 Libreria Componenti") + f": {sel['part']}")]
        st.rerun()


_COOL_COLORS = {"passivo": "#868e96", "ventilato": "#1c7ed6", "acqua": "#0ca678"}
_COOL_NAMES = {"passivo": "🪨 Dissipatore passivo", "ventilato": "🌀 Dissipatore ventilato", "acqua": "💧 Piastra ad acqua"}


def _a(label):
    """Label of an input whose default is an assumed value: orange, like every «presunto» in EMELab."""
    return f":orange[{label}]"


def _heatsink_box(dev, p_out_w, pae_default, key, n_dev=1, p_dc_w=None, extra_w=0.0):
    import pandas as pd
    from emelab import cooling, cooling_parts as cp
    st.subheader("🌡️ Raffreddamento del dispositivo di potenza")
    st.caption("Tre modi di raffreddare lo stesso dispositivo: dissipatore passivo, lo stesso dissipatore con una ventola, "
               "piastra ad acqua. La giunzione segue la trasmissione in millisecondi, il dissipatore con la sua costante di "
               "tempo: un grosso dissipatore passivo fa la media su molti minuti, una piastra ad acqua segue ogni periodo. "
               "Resistenza termica giunzione–case dal datasheet del dispositivo.")
    th = cooling.device_thermal(dev)
    if dev and dev.get("part"):
        from emelab import ui_mycat
        miss = [m for m in ui_mycat.missing_for_sim(dev) if not m.startswith("Psat")]
        if miss:
            st.warning(i18n.tr("Dati mancanti per") + f" {dev['part']}: " + ", ".join(i18n.tr(m) for m in miss) +
                       ". " + i18n.tr("uso i valori tipici della tecnologia (in arancione). Per simulare con i dati veri "
                                      "carica il suo datasheet PDF in «✏️ Correggi a mano» qui sopra o nella 📚 Libreria Componenti."))
    dk = f"{key}_{(dev or {}).get('part') or 'x'}".replace(" ", "_")          # new device → its own defaults
    c = st.columns(4)
    techs = list(cooling.LIFE)
    tech = c[0].selectbox("Tecnologia" if th["tech"] else _a("Tecnologia"), techs,
                          index=techs.index(th["tech"]) if th["tech"] else 0, key=f"{dk}_tech",
                          help="dal dispositivo scelto qui sopra; cambia Tj max, R giunzione–case tipica ed energia di attivazione")
    pw = c[1].number_input("Potenza d'uscita del dispositivo (W)", 0.1, 500.0, float(round(p_out_w, 1)), 0.5,
                         key=f"{key}_hp_{round(p_out_w, 1)}", help=i18n.tr("dal calcolo qui sopra; si aggiorna quando cambi l'amplificatore"))
    pae0 = th["pae_pct"] or float(pae_default)
    pae = c[2].number_input("Efficienza (PAE, %)", 5.0, 80.0, pae0, 1.0, key=f"{dk}_he")
    rjc0 = th["rth_jc"] or cooling.RJC_TYP[tech]
    rjc = c[3].number_input("R giunzione–case (K/W)" if th["rth_jc"] else _a("R giunzione–case (K/W)"), 0.05, 50.0, rjc0, 0.05,
                            key=f"{dk}_hj_{tech if not th['rth_jc'] else ''}",
                            help="«thermal resistance, channel to case» nel datasheet")
    c = st.columns(6)
    ndev = c[5].number_input("Dispositivi sullo stesso dissipatore", 1, 16, int(n_dev), key=f"{key}_hn")
    tamb = c[0].number_input(_a("Temperatura dell'aria (°C)"), -20.0, 60.0, 35.0, 1.0, key=f"{key}_ha",
                             help="al fuoco d'estate, al sole, la scatola si scalda: meglio abbondare")
    tjmax = th["tj_max"] or cooling.TJ_MAX[tech]
    tjt = c[1].number_input(_a("Tj massima che accetti (°C)"), 60.0, 250.0, min(125.0, tjmax - 25), 5.0,
                            key=f"{dk}_tjmax_{tech}",
                            help=i18n.tr("massimo assoluto tipico") + f" {tech}: {tjmax:.0f} °C; " +
                                 i18n.tr("ogni grado in meno allunga la vita: vedi MTBF qui sotto") + ". " +
                                 i18n.tr("Margine, Pout massima e frazione TX massima sono calcolati rispetto a questa temperatura."))
    tr_s = c[2].selectbox("Periodo T/R (s)", [15, 30, 60, 120, 300], index=2, key=f"{key}_htr",
                          help="Q65-60: 60 s; Q65-120: 120 s")
    duty = c[3].number_input("Frazione in trasmissione", 0.05, 1.0, 0.5, 0.05, key=f"{key}_hd",
                             help="Q65: 0.5; prove e beacon continui: 1")
    period = tr_s / max(duty, 1e-3)
    p_dc = p_dc_w if p_dc_w and abs(pw - p_out_w) <= 0.01 * p_out_w + 0.06 else pw / max(pae / 100, 1e-3)
    p_d = max(p_dc - pw, 0.0)
    c[4].metric("Potenza dissipata", f"{p_d:.1f} W", f"DC {p_dc:.0f} W" + (f" · {i18n.tr('pilota')} +{extra_w:.0f} W" if extra_w > 0 else ""),
                delta_color="off", help=i18n.tr("per dispositivo; il pilota sullo stesso raffreddamento aggiunge il suo calore al dissipatore"))
    if dev and dev.get("part"):
        st.caption(i18n.tr("Dispositivo") + f": **{dev['part']}** ({dev.get('maker') or '—'}) · {tech} · Tj max {tjmax:.0f} °C" +
                   ("" if th["tj_max"] else " (" + i18n.tr("tipica della tecnologia") + ")") + " · R giunzione–case " +
                   (i18n.tr("dal dispositivo") if th["rth_jc"] else i18n.tr("tipica della tecnologia, presunta")))

    lib = openems_local.load_settings().get("cool_lib") or []
    diag = st.container()                                  # thermal chain diagram, filled once the numbers are known
    st.markdown('<div id="raff-dispositivo"></div>', unsafe_allow_html=True)
    show = diag.radio("Schema delle resistenze termiche per", list(_COOL_NAMES), key=f"{key}_dg", horizontal=True,
                      index=2, format_func=lambda m: i18n.tr(_COOL_NAMES[m]))

    def pick(cat, label, sk, default=None, none_label=None):
        """Selector of a catalogue/library part; returns the part dict (or None for «none_label»)."""
        opts = cp.parts(cat, lib)
        names = ([none_label] if none_label else []) + [o["part"] + (f" — {o['maker']}" if o["maker"] != "—" else "") +
                                                         (" ✅" if o.get("verified") else " ⚠️") for o in opts]
        idx = 0
        if default:
            idx = next((i for i, o in enumerate(opts) if (o["part"], o["maker"]) == default), -1) + (1 if none_label else 0)
            idx = max(idx, 0)
        j = st.selectbox(label, range(len(names)), index=idx, key=sk, format_func=lambda i: i18n.tr(names[i]))
        j = j if isinstance(j, int) and 0 <= j < len(names) else 0
        if none_label:
            return None if j == 0 else opts[j - 1]
        return opts[j]

    def facts(p, cat):
        if p:
            vals = " · ".join(f"{i18n.tr(lab)} {p[k]:g}" for k, lab in cp.NUM_FIELDS[cat] if p.get(k) is not None)
            st.caption(("✅ " + i18n.tr("verificato da te") if p.get("verified") else "⚠️ " + i18n.tr("valori tipici da verificare sul datasheet"))
                       + (f" · {vals}" if vals else "") + (f" · {i18n.tr(p['notes'])}" if p.get("notes") else ""))

    # ---------------------------------------------------------------- thermal paste / pad
    st.markdown('<div id="raff-tim"></div>', unsafe_allow_html=True)
    st.markdown("#### 🧴 " + i18n.tr("Pasta o pad termico (R case–dissipatore)"), unsafe_allow_html=True)
    k = st.columns([3, 1, 1, 2])
    with k[0]:
        tim = pick("tim", "Materiale tra case e dissipatore", f"{dk}_tim",
                   ("DM6030Hk-F954 (colla all'argento)", "Diemat (NAMICS)") if th.get("die_mm") else ("MX-4", "Arctic"),
                   "✏️ R a mano")
    die = th.get("die_mm") or (10.0, 10.0)
    ax = k[1].number_input("Base del contatto (mm)" if th.get("die_mm") else _a("Base del contatto (mm)"), 0.5, 100.0,
                           float(die[0]), 0.1, key=f"{dk}_tax",
                           help="lato della flangia o della parte metallica del package appoggiata al dissipatore")
    ay = k[2].number_input("Altezza del contatto (mm)" if th.get("die_mm") else _a("Altezza del contatto (mm)"), 0.5, 100.0,
                           float(die[1]), 0.1, key=f"{dk}_tay")
    if tim:
        rcs = cp.r_tim(tim["k_wmk"], tim["t_um"], ax * ay, tim.get("rc_m2kw", 5e-6))
        k[3].metric("R case–dissipatore", f"{rcs:.3f} K/W")
        facts(tim, "tim")
        if not tim.get("insulating", True):
            st.warning(i18n.tr("Conduce corrente") + f": {tim['part']}. " + i18n.tr(tim.get("notes") or ""))
    else:
        rcs = k[3].number_input(_a("R case–dissipatore (K/W)"), 0.0, 5.0, 0.2, 0.01, key=f"{key}_hc",
                                help="pasta termica o indio: 0.05–0.3 K/W; con isolante di più")
    with st.expander("📋 " + i18n.tr("Paste e pad comuni con questa superficie di contatto")):
        st.dataframe(pd.DataFrame([{i18n.tr("Materiale"): f"{t['part']} — {t['maker']}",
                                    i18n.tr("Conducibilità (W/m·K)"): t["k_wmk"], i18n.tr("Spessore (µm)"): t["t_um"],
                                    "R (K/W)": round(cp.r_tim(t["k_wmk"], t["t_um"], ax * ay, t.get("rc_m2kw", 5e-6)), 3),
                                    i18n.tr("Isolante"): "✔" if t.get("insulating", True) else "✖",
                                    i18n.tr("Note"): i18n.tr(t.get("notes") or "")} for t in cp.parts("tim", lib)]),
                     hide_index=True, width="stretch")
        st.caption("Una pasta sottile su superfici piane batte qualsiasi pad: i pad servono a colmare dislivelli o a isolare. "
                   "Conducibilità dichiarate dai produttori, spessore tipico dello strato: verifica sul datasheet.")

    # ---------------------------------------------------------------- heat sink
    st.markdown('<div id="raff-dissipatore"></div>', unsafe_allow_html=True)
    st.markdown("#### 🧱 " + i18n.tr("Dissipatore (passivo e con ventola)"))
    hs = pick("dissipatore", "Il tuo dissipatore", f"{key}_hs", None, "📐 Da misure (geometria delle alette)")
    sink = {}
    if hs:
        sink = dict(hs)
        facts(hs, "dissipatore")
    else:
        st.caption("Piastra di alluminio con alette parallele, alette in verticale per il passivo; la ventola soffia lungo "
                   "le alette. Misura il tuo dissipatore: i valori proposti sono un esempio.")
        cc = st.columns(6)
        for col, (kk, lab, lo, hi, stp) in zip(cc, [("w_cm", "Larghezza (cm)", 3.0, 60.0, 0.5), ("l_cm", "Lunghezza alette (cm)", 3.0, 60.0, 0.5),
                                                    ("base_mm", "Spessore base (mm)", 2.0, 30.0, 0.5), ("fin_h_mm", "Altezza alette (mm)", 5.0, 150.0, 1.0),
                                                    ("n_fins", "Numero di alette", 2, 80, 1), ("fin_t_mm", "Spessore alette (mm)", 0.5, 10.0, 0.1)]):
            d = cooling.SINK[kk]
            sink[kk] = col.number_input(_a(lab), lo if kk != "n_fins" else int(lo), hi if kk != "n_fins" else int(hi),
                                        d if kk != "n_fins" else int(d), stp, key=f"{key}_s_{kk}")
        sink["emiss"] = 0.85

    # ---------------------------------------------------------------- fan
    st.markdown('<div id="raff-ventola"></div>', unsafe_allow_html=True)
    st.markdown("#### 🌀 " + i18n.tr("Ventola"))
    tunnel = bool(hs and hs.get("r_fan_kw") and not hs.get("r_nat_kw"))
    k2 = st.columns([3, 2, 2])
    with k2[0]:
        fan = pick("ventola", "La tua ventola", f"{key}_fan", ("NF-A12x25 PWM", "Noctua"), "✏️ Portata a mano")
    flow = k2[1].number_input("Portata della ventola (m³/h)" if fan else _a("Portata della ventola (m³/h)"), 5.0, 1000.0,
                              float(fan["flow_m3h"]) if fan else 100.0, 5.0, key=f"{key}_ff_{fan['part'] if fan else ''}",
                              help="a bocca libera, dal datasheet: 120 mm ≈ 100 m³/h (60 CFM); 1 CFM = 1.7 m³/h",
                              disabled=tunnel)
    thr = k2[2].number_input(_a("Frazione che passa tra le alette"), 0.1, 1.0, 0.5, 0.05, key=f"{key}_ft",
                             help="la contropressione delle alette e le fughe ai lati riducono la portata: 0.4–0.6 "
                                  "con la ventola appoggiata, 0.7–0.9 con un convogliatore", disabled=tunnel)
    if tunnel:
        st.caption("Dissipatore a tunnel: la ventola è compresa e la sua R è quella del datasheet.")
    else:
        facts(fan, "ventola")

    # ---------------------------------------------------------------- water loop
    st.markdown('<div id="raff-acqua"></div>', unsafe_allow_html=True)
    st.markdown("#### 💧 " + i18n.tr("Circuito ad acqua"))
    k3 = st.columns([3, 2, 2])
    with k3[0]:
        plate = pick("piastra", "La tua piastra ad acqua", f"{key}_pl", ("Waterblock CPU in rame (generico)", "—"))
    facts(plate, "piastra")
    src = k3[1].radio("Raffreddamento del liquido", ["chiller", "radiatore", "mano"], key=f"{key}_src",
                      format_func=lambda x: {"chiller": "Chiller", "radiatore": "Pompa + radiatore",
                                             "mano": "Temperatura e portata a mano"}[x])
    cool = k3[2].selectbox("Liquido", list(cooling.COOLANTS), key=f"{key}_wc")
    p_avg = (p_d * int(ndev) + extra_w) * duty
    loop = None
    if src == "mano":
        k4 = st.columns(2)
        flw = k4[0].number_input(_a("Portata del liquido (L/min)"), 0.1, 20.0, 2.0, 0.1, key=f"{key}_wf")
        tw = k4[1].number_input(_a("Liquido in ingresso (°C)"), 0.0, 70.0, float(tamb) + 3, 1.0, key=f"{key}_wt")
        t_note = ""
    else:
        k4 = st.columns(3)
        tube = k4[2].selectbox(_a("Tubi"), list(cp.TUBE_DP), index=1, key=f"{key}_tube")
        if src == "chiller":
            with k4[0]:
                ch = pick("chiller", "Il tuo chiller", f"{key}_ch", ("CW-3000", "VEVOR"))
            tset = None
            if ch.get("kind") == "compressore":
                tset = k4[1].number_input("Set point del chiller (°C)", float(ch.get("t_set_min_c") or 5.0), 40.0, 25.0, 1.0,
                                          key=f"{key}_tset")
            facts(ch, "chiller")
            pump, rad = ch, None
            ci = cp.coolant_inlet(ch, p_avg, tamb, tset)
        else:
            with k4[0]:
                pump = pick("pompa", "La tua pompa", f"{key}_pump", ("D5 (Vario, velocità 5)", "Xylem / Laing"))
            with k4[1]:
                rad = pick("radiatore", "Il tuo radiatore", f"{key}_rad", ("Radiatore 240 mm rame (2 ventole)", "—"))
            facts(pump, "pompa")
            facts(rad, "radiatore")
            ci = cp.coolant_inlet(rad, p_avg, tamb)
        loop_parts = [(plate.get("dp_kpa") or 5.0, plate.get("flow_lmin") or 2.0), cp.TUBE_DP[tube]] + \
                     ([(rad.get("dp_kpa") or 2.0, rad.get("flow_lmin") or 2.0)] if rad else [])
        loop = cp.loop_point(pump, loop_parts)
        flw, tw = loop["flow_lmin"], ci["t_in_c"]
        dpl, dpt = loop["dp_parts_kpa"][0], loop["dp_parts_kpa"][1]
        dpr = loop["dp_parts_kpa"][2] if rad else 0.0
        t_out = tw + p_avg / (cooling.COOLANTS[cool]["rho"] * cooling.COOLANTS[cool]["cp"] * flw / 60000)
        mm = st.columns(6)
        mm[0].metric("Portata (punto di lavoro)", f"{flw:.1f} L/min",
                     help=i18n.tr("dove la curva della pompa incontra le perdite di carico del circuito"))
        mm[1].metric("Pressione in ingresso alla piastra", f"{(dpl + dpt + dpr) / 100:.2f} bar", f"{dpl + dpt + dpr:.0f} kPa",
                     delta_color="off", help=i18n.tr("relativa, rispetto al serbatoio aperto"))
        mm[2].metric("Pressione in uscita dalla piastra", f"{(dpt + dpr) / 100:.2f} bar", f"{dpt + dpr:.0f} kPa", delta_color="off")
        mm[3].metric("Perdita di carico della piastra", f"{dpl:.1f} kPa")
        mm[4].metric("Liquido in ingresso", f"{tw:.1f} °C", f"+{tw - tamb:.1f} °C " + i18n.tr("sull'aria"), delta_color="off")
        mm[5].metric("Liquido in uscita (media)", f"{t_out:.1f} °C", f"+{t_out - tw:.2f} °C", delta_color="off")
        if ci["load"] is not None and ci["over_w"] > 0:
            st.error(i18n.tr("Il chiller non tiene il set point") + f": {p_avg:.0f} W > {ch.get('cap_w'):.0f} W.")
        if dpl + dpt + dpr > 0.9 * loop["p_max_kpa"]:
            st.warning("La pompa lavora quasi a portata zero: circuito troppo resistente, usa tubi più grossi o una pompa più forte.")
        t_note = " · " + i18n.tr("liquido calcolato dal circuito")
    if src == "chiller" and ch.get("kind") != "compressore":
        st.caption("Un chiller senza compressore (come il CW-3000) è un radiatore con ventola e serbatoio: il liquido non "
                   "scende mai sotto la temperatura dell'aria. Per andare sotto serve un chiller a compressore.")
    rref = plate.get("r_kw") or 0.05
    fref = plate.get("flow_lmin") or 2.0
    mcp = plate.get("mass_kg") or 0.25
    common = {"n_dev": int(ndev), "rth_jc": rjc, "rth_cs": rcs, "extra_w": float(extra_w)}
    meth = {"passivo": dict(t_ref_c=tamb, sink=sink),
            "ventilato": dict(t_ref_c=tamb, sink=sink, flow_m3h=flow, through=thr),
            "acqua": dict(t_ref_c=tw, flow_lmin=flw, r_ref_kw=rref, flow_ref_lmin=fref, coolant=cool, mass_kg=mcp)}
    lf = dict(cooling.LIFE.get(tech, cooling.LIFE["GaN"]))
    with st.expander("⏳ " + i18n.tr("Vita del dispositivo (MTBF, modello di Arrhenius)")):
        st.caption("I datasheet GaN e GaAs danno la vita mediana (MTTF) contro la temperatura di canale: una retta in scala "
                   "logaritmica, il modello di Arrhenius. Copia dal grafico l'energia di attivazione e un punto della retta.")
        k4 = st.columns(3)
        ea = k4[0].number_input(_a("Energia di attivazione (eV)"), 0.3, 3.0, lf["ea_ev"], 0.05, key=f"{key}_le_{tech}",
                                help="GaN su SiC 1.6–2.1 eV, GaAs pHEMT 1.3–1.6 eV, LDMOS e MOSFET 0.7–1.1 eV")
        mref = k4[1].number_input(_a("MTTF di riferimento (ore)"), 1e3, 1e10, lf["mttf_h"], key=f"{key}_lm_{tech}", format="%.2e")
        tref = k4[2].number_input(_a("alla temperatura di canale (°C)"), 50.0, 300.0, lf["t_ref_c"], 5.0, key=f"{key}_lt_{tech}")

    res, rows = {}, []
    for m, kw in meth.items():
        args = {**common, **kw}
        r = cooling.solve(m, p_d, duty=duty, period_s=period, **args)
        r1 = cooling.solve(m, p_d, duty=1.0, period_s=period, **args)
        pmx = cooling.max_p_diss(m, tjt, duty, period_s=period, **args)
        pmc = cooling.max_p_diss(m, tjt, 1.0, period_s=period, **args)
        dmx = cooling.max_duty(m, p_d, tjt, period_s=period, **args)
        res[m] = (r, args)
        life = cooling.mttf_h(r["tj_c"], ea, mref, tref)
        rows.append({"Raffreddamento": i18n.tr(_COOL_NAMES[m]),
                     "R verso aria o liquido (K/W)": round(r["r_kw"], 3),
                     "Costante di tempo": f"{r['tau_s'] / 60:.1f} min" if r["tau_s"] >= 120 else f"{r['tau_s']:.0f} s",
                     "Dissipatore a fine TX (°C)": round(r["t_sink_c"]),
                     "Flangia a fine TX (°C)": round(r["t_case_c"]),
                     "Giunzione a fine TX (°C)": round(r["tj_c"]),
                     **({"Giunzione del pilota (°C)": round(r["t_sink_c"] + extra_w * (rjc + rcs))} if extra_w > 0 else {}),
                     "Margine (°C)": round(tjt - max(r["tj_c"], r["t_sink_c"] + extra_w * (rjc + rcs) if extra_w > 0 else 0)),
                     "Escursione per ciclo (°C)": round(r["tj_swing_k"]),
                     "Giunzione in continuo (°C)": round(r1["tj_c"]),
                     "Pout max in EME (W)": round(cooling.p_out_from_diss(pmx, pae), 1),
                     "Pout max in continuo (W)": round(cooling.p_out_from_diss(pmc, pae), 1),
                     "TX massima a questa potenza": "—" if dmx is None else f"{dmx * 100:.0f} %",
                     "MTTF (ore in TX)": f"{life:,.0f}".replace(",", " "),
                     "_life": life})
    base = rows[0]["_life"]
    for r in rows:
        r["Vita rispetto al passivo"] = f"× {r.pop('_life') / base:.1f}"
    df = pd.DataFrame(rows)
    df.columns = [i18n.tr(x) for x in df.columns]
    mcol = i18n.tr("Margine (°C)")
    fmt = {i18n.tr("R verso aria o liquido (K/W)"): "{:.3f}", i18n.tr("Pout max in EME (W)"): "{:.1f}",
           i18n.tr("Pout max in continuo (W)"): "{:.1f}"}
    _st.dataframe(df.style.map(lambda v: "color:#c92a2a;font-weight:600" if isinstance(v, (int, float)) and v < 0 else "",
                               subset=[mcol]).format(fmt), hide_index=True, width="stretch")
    rp, rv, rw = (res[m][0] for m in ("passivo", "ventilato", "acqua"))
    rs = res[show][0]
    sink_name = {"passivo": (hs["part"] if hs else i18n.tr("dissipatore da misure")),
                 "ventilato": (hs["part"] if hs else i18n.tr("dissipatore da misure")) + (f" + {fan['part']}" if fan and not tunnel else ""),
                 "acqua": plate["part"]}[show]
    ref_name = {"passivo": i18n.tr("aria"), "ventilato": i18n.tr("aria"),
                "acqua": i18n.tr("liquido") + (f" ({ch['part']})" if src == "chiller" else "")}[show]
    diag.markdown(_thermal_svg(
        [("raff-dispositivo", (dev or {}).get("part") or i18n.tr("dispositivo"), "Tj", rs["tj_c"]),
         ("raff-dispositivo", "R giunzione–case", rjc, None),
         ("raff-dispositivo", i18n.tr("flangia"), "Tc", rs["t_case_c"]),
         ("raff-tim", (tim["part"] if tim else "R case–dissipatore"), rcs, None),
         ({"acqua": "raff-acqua"}.get(show, "raff-dissipatore"), i18n.tr("dissipatore") if show != "acqua" else i18n.tr("piastra"), "Ts", rs["t_sink_c"]),
         ({"passivo": "raff-dissipatore", "ventilato": "raff-ventola", "acqua": "raff-acqua"}[show], sink_name, rs["r_kw"], None),
         ({"passivo": "raff-dispositivo", "ventilato": "raff-dispositivo", "acqua": "raff-acqua"}[show], ref_name, "T",
          meth[show]["t_ref_c"])], p_d, int(ndev), _COOL_COLORS[show]), unsafe_allow_html=True)
    diag.caption("Clicca su un elemento dello schema per andare ai suoi valori. Temperature a fine trasmissione; la R del "
                 "dissipatore porta il calore di tutti i dispositivi montati sopra.")
    m4 = st.columns(4)
    m4[0].metric("R dissipatore–aria massima", f"{(tjt - tamb - p_d * (rjc + rcs)) / max(duty * p_d * ndev, 1e-9):.2f} K/W",
                 help=i18n.tr("il dissipatore più piccolo che basta, con la media del ciclo T/R"))
    m4[1].metric("Ventola: aria tra le alette", f"{rv['u_ms']:.1f} m/s",
                 f"+{rv['air_rise_k_per_w'] * p_d * ndev:.1f} °C " + i18n.tr("all'uscita"), delta_color="off")
    m4[2].metric("Acqua: riscaldamento del liquido", f"+{rw['rise_k_per_w'] * p_d * ndev:.1f} °C", delta_color="off")
    m4[3].metric("Massa del dissipatore", f"{rp['mass_kg']:.2f} kg")
    if p_d * (rjc + rcs) + min(tamb, tw) > tjt:
        st.error("Anche con un dissipatore ideale la giunzione supera l'obiettivo: riduci la potenza, migliora il contatto "
                 "termico (R case–dissipatore) o usa un dispositivo con resistenza termica più bassa.")

    st.markdown("#### 📈 " + i18n.tr("Riscaldamento nel tempo"))
    k5 = st.columns(5)
    kind = k5[0].radio("Simulazione", ["ciclo", "qso"], key=f"{key}_sk", horizontal=True,
                       format_func=lambda x: {"ciclo": "Ciclo Q65 continuo", "qso": "QSO completo"}[x])
    if kind == "ciclo":
        mins = k5[1].number_input("Durata (min)", 2.0, 240.0, 30.0, 2.0, key=f"{key}_sm")
        seq = cooling.schedule("ciclo", tr_s, minutes=mins)
    else:
        ncq = k5[1].number_input("Chiamate CQ prima del QSO", 0, 100, 10, key=f"{key}_sc")
        nq = k5[2].number_input("Trasmissioni del QSO", 1, 40, 6, key=f"{key}_sq",
                                help="nominativi e locator, rapporto, R+rapporto, RRR, 73…")
        cl = k5[3].number_input("Ascolto finale (min)", 0.0, 60.0, 10.0, 1.0, key=f"{key}_sl")
        seq = cooling.schedule("qso", tr_s, ncq, nq, cool_min=cl)
    show_sink = k5[4].checkbox("Mostra il dissipatore", True, key=f"{key}_ss")
    fig = go.Figure()
    for m, (r, args) in res.items():
        sim = cooling.simulate(m, p_d, seq=seq, dt_s=1.0 if tr_s >= 30 else 0.5, **args)
        tmin = [t / 60 for t in sim["t_s"]]
        fig.add_trace(go.Scatter(x=tmin, y=sim["tj_c"], name=i18n.tr(_COOL_NAMES[m]) + " · " + i18n.tr("giunzione"),
                                 line=dict(color=_COOL_COLORS[m], width=1.6)))
        if show_sink:
            fig.add_trace(go.Scatter(x=tmin, y=sim["t_sink_c"], name=i18n.tr(_COOL_NAMES[m]) + " · " + i18n.tr("dissipatore"),
                                     line=dict(color=_COOL_COLORS[m], width=1, dash="dot")))
    fig.add_hline(y=tjt, line_dash="dash", line_color="#c92a2a",
                  annotation_text=i18n.tr("Tj massima accettata") + f" {tjt:.0f} °C", annotation_position="top left")
    fig.update_layout(title=i18n.tr("Temperatura dalla partenza a freddo") + f" · T/R {tr_s} s",
                      xaxis_title="min", yaxis_title="°C", height=380, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig, width="stretch", key=f"{key}_simfig")
    st.caption("Durante ogni trasmissione la giunzione sta sopra il dissipatore di P·(R giunzione–case + R case–dissipatore); "
               "in ricezione torna alla temperatura del dissipatore. Il passivo si scalda lentamente ma continua a salire per "
               "tutto il QSO, l'acqua arriva a regime in pochi periodi.")

    import numpy as _np
    tj_axis = _np.linspace(max(60.0, min(r["tj_c"] for r, _ in res.values()) - 30), max(tjmax, max(r["tj_c"] for r, _ in res.values()) + 10), 60)
    fig2 = go.Figure(go.Scatter(x=tj_axis, y=[cooling.mttf_h(t, ea, mref, tref) for t in tj_axis], name="MTTF",
                                line=dict(color="#495057")))
    side, last = {}, None                                    # close temperatures: the hotter one is written above the curve, the other below
    for m in sorted(res, key=lambda k: -res[k][0]["tj_c"]):
        close = last is not None and res[last][0]["tj_c"] - res[m][0]["tj_c"] < 0.04 * (tj_axis[-1] - tj_axis[0])
        side[m] = "bottom left" if close and side[last] == "top right" else "top right"
        last = m
    for m, (r, _) in res.items():
        fig2.add_trace(go.Scatter(x=[r["tj_c"]], y=[cooling.mttf_h(r["tj_c"], ea, mref, tref)], mode="markers+text",
                                  marker=dict(size=11, color=_COOL_COLORS[m]), name=i18n.tr(_COOL_NAMES[m]),
                                  text=[f"{r['tj_c']:.0f} °C"], textposition=side[m]))
    fig2.add_vline(x=tjmax, line_dash="dot", line_color="#c92a2a")
    fig2.update_layout(title=i18n.tr("Vita mediana contro temperatura di giunzione") + f" · {tech}, Ea {ea:.2f} eV",
                       xaxis_title=i18n.tr("Temperatura di giunzione (°C)"), yaxis_title=i18n.tr("ore"), yaxis_type="log",
                       yaxis_exponentformat="power",
                       height=340, margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=-0.25))
    st.plotly_chart(fig2, width="stretch", key=f"{key}_lifefig")
    d10 = cooling.life_factor(tjt, tjt - 10, ea)
    st.markdown(i18n.tr("Con questa energia di attivazione, 10 °C in meno di giunzione allungano la vita di") +
                f" **× {d10:.1f}**; " + i18n.tr("dal passivo all'acqua") +
                f" ({rp['tj_c']:.0f} → {rw['tj_c']:.0f} °C): **× {cooling.life_factor(rp['tj_c'], rw['tj_c'], ea):.1f}**.")
    st.caption("Arrhenius conta solo la temperatura. Anche i cicli termici consumano le saldature e il die attach: "
               "l'escursione per ciclo in tabella è più grande con l'acqua, perché la piastra si raffredda a ogni ricezione. "
               "La vita è in ore di trasmissione alla temperatura di fine TX (stima prudente).")
    st.markdown(f"<span style='color:{ASSUMED_COLOR}'>" + i18n.tr("presunto") + "</span>: " +
                i18n.tr("i valori in arancione sono esempi tipici: sostituiscili con quelli del tuo hardware e dei datasheet."),
                unsafe_allow_html=True)
    _cooling_catalog(key, lib)


def _cooling_catalog(key, lib):
    """Catalogue of heat sinks, fans, cold plates, pumps, radiators, chillers, pastes: table, hand correction or
    datasheet PDF, saved in the local library as verified (this PC only), revertible to the catalogue."""
    import pandas as pd
    from emelab import catalog, cooling_parts as cp
    ss = _st.session_state
    st.markdown('<div id="raff-catalogo"></div>', unsafe_allow_html=True)
    st.markdown("#### 📚 " + i18n.tr("Catalogo del raffreddamento e datasheet"))
    for kind_msg, msg in ss.pop(f"{key}_cflash", None) or []:
        getattr(st, kind_msg)(msg)
    c = st.columns([2, 3])
    cat = c[0].selectbox("Categoria", list(cp.CATS), key=f"{key}_ccat", format_func=lambda k: i18n.tr(cp.CATS[k]))
    rows = cp.parts(cat, lib)
    fields = cp.NUM_FIELDS[cat]
    st.dataframe(pd.DataFrame([{i18n.tr("Modello"): r["part"], i18n.tr("Produttore"): i18n.tr(r["maker"]),
                                **{i18n.tr(lab): ("" if r.get(k) is None else f"{r[k]:g}") for k, lab in fields},
                                i18n.tr("Note"): i18n.tr(r.get("notes") or ""),
                                i18n.tr("Verificato"): "✅" if r.get("verified") else "⚠️"} for r in rows]),
                 hide_index=True, width="stretch")
    st.caption("⚠️ = valori tipici da confermare sul datasheet della versione che compri (lunghezza, tensione della ventola…). "
               "✅ = valori inseriti o corretti da te: restano su questo PC e prendono il posto di quelli del catalogo.")
    NEW = len(rows)
    if not isinstance(ss.get(f"{key}_csel_{cat}"), int) or ss[f"{key}_csel_{cat}"] > NEW:
        ss[f"{key}_csel_{cat}"] = 0
    i = c[1].selectbox("Modello da correggere o aggiungere", range(NEW + 1), key=f"{key}_csel_{cat}",
                       format_func=lambda i: "➕ " + i18n.tr("Nuovo modello") if i == NEW else f"{rows[i]['part']} — {rows[i]['maker']}")
    sel = rows[i] if isinstance(i, int) and i < NEW else None
    with st.expander((("✏️ " + i18n.tr("Correggi") + f" {sel['part']} " + i18n.tr("o caricane il datasheet (PDF)")) if sel
                      else "➕ " + i18n.tr("Nuovo modello: valori a mano o dal datasheet (PDF)")), expanded=sel is None):
        up = st.file_uploader("📄 Datasheet PDF (facoltativo): EMELab legge i valori e li mette nei campi qui sotto",
                              type=["pdf"], key=f"{key}_cds_{cat}_{sel['part'] if sel else 'new'}")
        found = {}
        if up is not None:
            from emelab import stations as stn
            try:
                found = cp.read_datasheet(stn.pdf_text(up.getvalue()), cat)
            except Exception as e:
                st.error(f"PDF: {e}")
            lines = found.pop("_lines", {})
            if lines:
                labels = dict(fields)
                st.caption(i18n.tr("Valori trovati nel PDF (controllali)") + ":  \n" +
                           "  \n".join(f"**{i18n.tr(labels.get(k, k))}** ← «{v}»" for k, v in lines.items()))
            elif not found:
                st.warning("Nel PDF non ho trovato valori leggibili (forse è una scansione): inseriscili a mano qui sotto.")
        base = sel or {}
        stamp = f"{key}_c_{cat}_{abs(hash((base.get('part'), base.get('maker'), base.get('origin'), up.file_id if up else '')))}"
        fixed = bool(sel) and sel["origin"] != "mine"
        cc = st.columns(3)
        part = cc[0].text_input("Modello", base.get("part") or (up.name.rsplit(".", 1)[0] if up else ""), key=f"{stamp}_p", disabled=fixed)
        maker = cc[1].text_input("Produttore", base.get("maker") or "", key=f"{stamp}_m", disabled=fixed)
        srcl = cc[2].text_input("Fonte o link al datasheet", base.get("source") or (up.name if up else ""), key=f"{stamp}_s")
        vals = {}
        cc = st.columns(len(fields))
        for col, (k, lab) in zip(cc, fields):
            v = found.get(k, base.get(k))
            vals[k] = col.number_input(lab, value=None if v is None else float(v), key=f"{stamp}_{k}", format="%g")
        notes = st.text_input("Note", base.get("notes") or "", key=f"{stamp}_n")
        b = st.columns(3)
        if b[0].button("💾 Salva i valori (verificati da te)", key=f"{stamp}_save", type="primary", disabled=not (part or "").strip()):
            e = {**{k: v for k, v in base.items() if k not in ("origin", "catalog", "check", "verified")},
                 "cat": cat, "part": (sel["part"] if fixed else part.strip()), "maker": (sel["maker"] if fixed else (maker.strip() or "—")),
                 "source": srcl.strip() or None, "notes": notes.strip() or None,
                 **{k: v for k, v in vals.items() if v is not None}}
            new_lib = cp.save([x for x in lib if not (sel and sel["origin"] == "mine" and cp._key(x) == cp._key(sel))], e)
            openems_local.save_settings(cool_lib=new_lib)
            ss[f"{key}_cflash"] = [("success", i18n.tr("Valori salvati e segnati come verificati da te (solo su questo PC)") + f": {e['part']}")]
            st.rerun()
        if sel and sel["origin"] == "edited" and b[1].button("↩️ Ripristina i valori del catalogo", key=f"{stamp}_rev"):
            openems_local.save_settings(cool_lib=cp.revert(lib, sel))
            ss[f"{key}_cflash"] = [("info", i18n.tr("Ripristinati i valori del catalogo EMELab") + f": {sel['part']}")]
            st.rerun()
        if sel and sel["origin"] == "mine" and b[1].button("🗑️ Elimina dalla 📚 Libreria Componenti", key=f"{stamp}_del"):
            openems_local.save_settings(cool_lib=cp.revert(lib, sel))
            ss[f"{key}_cflash"] = [("info", i18n.tr("Eliminato dalla 📚 Libreria Componenti") + f": {sel['part']}")]
            st.rerun()
        if sel:
            links = catalog.search_links(sel["part"], sel["maker"] if sel["maker"] != "—" else "")
            lc = st.columns(len(links))
            for col, (k, u) in zip(lc, links.items()):
                col.link_button("🔎 " + k, u)


def _thermal_svg(items, p_w, n_dev, color):
    """Series thermal chain drawn in HTML: nodes (temperature) and resistors (K/W), each a link to its section."""
    import html as _h
    box = ("display:flex;flex-direction:column;align-items:center;text-decoration:none;color:inherit;"
           "min-width:92px;max-width:150px;text-align:center;cursor:pointer")
    wire = "<div style='flex:1;min-width:14px;height:2px;background:#adb5bd;margin-bottom:22px'></div>"
    parts = []
    for anchor, name, sym, val in items:
        name = _h.escape(str(i18n.tr(name)))[:34]
        if val is None:
            body = (f"<div style='border:2px solid {color};border-radius:5px;padding:3px 10px;background:var(--background-color,#fff);"
                    f"font-weight:600'>{sig(sym)} K/W</div>")
        else:
            hot = "#c92a2a" if sym == "Tj" else color
            body = (f"<div style='color:{hot};font-weight:700;font-size:1.05em'>{sym} {val:.0f} °C</div>"
                    f"<div style='width:16px;height:16px;border-radius:50%;background:{hot};margin:2px 0'></div>")
        parts.append(f"<a href='#{anchor}' target='_self' style='{box}' title='{name}'>{body}"
                     f"<div style='font-size:0.8em;opacity:0.8;margin-top:4px'>{name}</div></a>")
    head = f"<div style='font-size:0.85em;opacity:0.8'>→ {p_w:.0f} W" + (f" × {n_dev}" if n_dev > 1 else "") + "</div>"
    return head + "<div style='display:flex;align-items:center;gap:0;margin:6px 0 4px 0'>" + wire.join(parts) + "</div>"


# ------------------------------------------------------------------ guided start
def _horizon_editor(key="wz_hz"):
    import pandas as pd
    from emelab import wizard
    hz = openems_local.load_settings().get("horizon") or wizard.default_horizon(10.0)
    with st.expander("🏔️ Il tuo orizzonte libero (dove vedi la Luna senza ostacoli)"):
        st.caption("Settori di azimut con l'elevazione minima libera da case, alberi, colline. Fuori dai settori la Luna "
                   "si considera nascosta. Lo usano anche il Pianificatore e «Chi posso collegare». Resta salvato solo su questo PC.")
        ed = st.data_editor(pd.DataFrame(hz), num_rows="dynamic", hide_index=True, key=key, width="stretch",
                            column_config={"az_da": st.column_config.NumberColumn(i18n.tr("Azimut da (°)"), min_value=0, max_value=360),
                                           "az_a": st.column_config.NumberColumn(i18n.tr("Azimut a (°)"), min_value=0, max_value=360),
                                           "el_min": st.column_config.NumberColumn(i18n.tr("Elevazione minima (°)"), min_value=0, max_value=90)})
        rows = [r for r in ed.to_dict("records") if None not in (r.get("az_da"), r.get("az_a"), r.get("el_min"))
                and not any(isinstance(v, float) and v != v for v in r.values())]
        if st.button("💾 Salva orizzonte", key=key + "_save"):
            openems_local.save_settings(horizon=rows)
            st.success("Orizzonte salvato.")
        import numpy as _np
        az = _np.arange(0, 361, 2)
        fig = go.Figure(go.Barpolar(r=[wizard.el_min(rows, a) for a in az], theta=az, marker_color="#8d6e63", opacity=0.7))
        fig.update_layout(polar=dict(angularaxis=dict(direction="clockwise", rotation=90), radialaxis=dict(range=[0, 40])),
                          height=300, margin=dict(l=10, r=10, t=10, b=10), showlegend=False)
        st.plotly_chart(fig, width="stretch", key=key + "_plot")
    return rows or hz


def _active_banner(D):
    """🧭 Assistente: the «Configurazione in uso» selector, large, at the top: every tab follows its band."""
    from emelab import logbook
    s = active.setup(D)
    col = logbook.BAND_COLORS.get(active.band(D), "#888")
    with st.container(border=True):
        c = st.columns([2, 2.2, 1.3])
        with c[0]:
            active.selector(D, st, "as_wizard", big=True)
        with c[2]:                       # Ivan: start the EME session (pop-ups and alarms) from here too
            from emelab import session
            t = session.started(openems_local.load_settings())
            st.markdown("### " + (i18n.tr("🟢 Sessione EME in corso") if t is not None else i18n.tr("🔕 Avvisi in pausa")))
            if t is not None:
                st.caption(i18n.tr("dalle") + f" {t:%H:%M} UTC ({session.elapsed(t)}) · " +
                           i18n.tr("pop-up e allarmi attivi"))
            else:
                st.caption("pop-up e allarmi partono solo con la sessione EME")
            session.button(st, "ses_wz", full_width=True)
        with c[1]:
            if s:
                st.markdown(f"<div style='font-size:2.6em;font-weight:700;line-height:1.1;color:{col}'>"
                            f"{_bl(active.band(D))}</div>", unsafe_allow_html=True)
                bits = [f"{i18n.tr('parabola')} {s['D_m']:g} m" if s.get("D_m") else None,
                        f"NF {s['nf_db']:g} dB" if s.get("nf_db") is not None else None,
                        f"TX {s['tx_w']:g} W" if s.get("tx_w") else None]
                st.caption(" · ".join(b for b in bits if b) + " — " +
                           i18n.tr("tutte le schede partono da questa banda; nel Live comanda WSJT-X quando è acceso su una banda EME."))


def _wizard(D):
    from emelab import coach, dx, weather, wizard, wxpath
    S = _st.session_state
    stn = D.station()
    if not stn.get("lat"):
        st.info("Benvenuto in EMELab! Per cominciare inserisci nominativo e locator nella scheda Stazione.")
        return
    _active_banner(D)
    hz = _horizon_editor()
    now = wizard.sky_now_text(stn["lat"], stn["lon"], stn.get("height_m") or 0.0, hz)
    st.markdown(f"### 🧭 {i18n.tr('Oggi è')} {i18n.tr(wizard.date_it(now['now']))}, " + i18n.tr("sono le") +
                f" {now['now']:%H:%M} UTC")
    from emelab import ui_meteo
    got, err = ui_meteo.kept_forecast(("here", round(stn["lat"], 2), round(stn["lon"], 2)),
                                      lambda: weather.open_meteo_series(stn["lat"], stn["lon"], now["now"], 16))
    fc = S["wz_fc"] = got or []                    # Moon, Sky dome and Sun/Moon Noise read it
    S["wz_fc_at"] = (stn["lat"], stn["lon"])
    S["wz_fc_err"] = autofill._why(err) if err else None
    nowh = now["now"].replace(minute=0, second=0, microsecond=0)
    cur = wxpath.wx_of(fc, now["now"])
    nxt = [x for x in fc if nowh <= x["utc"] <= nowh + timedelta(hours=24)]
    c = st.columns(2)
    with c[0]:
        if cur:
            st.markdown(f"**{i18n.tr('Meteo da te adesso')}:** {cur['t_c']:.0f} °C, " + i18n.tr("umidità") + f" {cur['rh']:.0f} %, " +
                        i18n.tr("nuvole") + f" {cur['cloud_pct']:.0f} %, " + i18n.tr("vento") + f" {cur.get('wind_ms') or 0:.0f} m/s")
            if nxt:
                st.markdown(f"**{i18n.tr('Prossime 24 ore')}:** " + i18n.tr("pioggia fino al") +
                            f" {max((x.get('rain_prob') or 0) for x in nxt):.0f} %, " + i18n.tr("raffiche fino a") +
                            f" {max((x.get('gust_ms') or 0) for x in nxt):.0f} m/s, " + i18n.tr("umidità") +
                            f" {min(x['rh'] for x in nxt):.0f}–{max(x['rh'] for x in nxt):.0f} %")
        else:
            st.caption(i18n.tr("Previsioni meteo non disponibili") + (": " + i18n.tr(S["wz_fc_err"]) if S.get("wz_fc_err") else ""))
    with c[1]:
        vis = i18n.tr("visibile dal tuo orizzonte") if now["visible"] else i18n.tr("non visibile adesso")
        st.markdown(f"**{i18n.tr('Luna')}:** AZ {now['moon_az']:.0f}° EL {now['moon_el_radio']:z.0f}° — {vis}; " +
                    f"{now['dist_km']:,.0f} km ({round(now['perigee_db'], 1) + 0.0:+z.1f} dB " + i18n.tr("rispetto al perigeo") + "), " +
                    i18n.tr("illuminata al") + f" {100 * now['illum']:.0f} %")
        st.markdown(f"**{i18n.tr('Spread delle eco proprie')}:** " +
                    " · ".join(f"{_bl(f)} {v:.0f} Hz" for f, v in now["spread"].items()) +
                    f" · **{i18n.tr('Sole–Luna')}** {now['sun_moon']:.0f}°")
    st.divider()
    goals = {"plan": "📡 Pianificare un QSO", "chain": "🔧 Migliorare la catena (LNA, SSPA, TWT)",
             "analyse": "📊 Capire i miei risultati"}
    goal = st.radio("Cosa vuoi fare oggi?", list(goals), format_func=lambda k: goals[k], horizontal=True, key="wz_goal",
                    index=None)
    if goal == "plan":
        _wz_plan(D, stn, hz, fc)
    elif goal == "chain":
        st.markdown("\n".join("- " + i18n.tr(s["text"]) for s in coach.suggestions(D) if s.get("area") in (None, "chain"))[:3000]
                    or i18n.tr("Nessun suggerimento al momento."))
        st.info("Apri le schede ▷ LNA e ⚡ RF Power: per ogni stadio vedi quanto pesa e quanto guadagni migliorandolo. "
                "Nel 🗓️ Pianificatore («Chi posso collegare») la «correzione appresa dai QSO» ti dice quanto la tua stazione rende "
                "rispetto alla teoria: se ricevi peggio di come ti ricevono, il margine è in ricezione (LNA, perdite, Tsys).")
        st.info("Nella scheda 🎯 Tracking trovi il bilancio degli errori e le strategie; in ➕ Nuova misura registri sole, "
                "Luna, terra e fuoco; in 📊 Analisi EMELab stima G/T, efficienza, NF e il modello di puntamento.")
    elif goal == "analyse":
        st.info("Nella scheda 📈 Grafici puoi mettere in relazione i rapporti dei QSO con elevazione, spread, distanza, "
                "umidità…; «Correlazioni» ti mostra cosa va insieme ai tuoi risultati. In 📉 Statistiche QSO trovi le "
                "distribuzioni, in 📡 Log QSO la mappa.")


def _wz_plan(D, stn, hz, fc):
    from emelab import dx, wizard
    S = _st.session_state
    sets = D.setups()
    if not sets:
        st.info("Crea prima una configurazione (scheda Configurazioni) per la banda che vuoi usare.")
        return
    c = st.columns(3)
    active.follow("wz_setup", active.setup(D)["id"], D)
    sid = c[0].selectbox("Con quale configurazione?", [s["id"] for s in sets], key="wz_setup",
                         format_func=lambda i: next(f"{s['name']} ({_bl(s['band_ghz'])})" for s in sets if s["id"] == i))
    setup = next(s for s in sets if s["id"] == sid)
    days = c[1].slider("Quanti giorni guardare avanti?", 1, 16, 7, key="wz_days",
                       help="le previsioni meteo arrivano a 16 giorni")
    band = _band_of_setup(setup)
    f = float(setup["band_ghz"])
    if c[2].button("🌙 Cerca le finestre di Luna", type="primary", key="wz_go"):
        with st.spinner("Calcolo delle finestre…"):
            ws = wizard.moon_windows(stn["lat"], stn["lon"], stn.get("height_m") or 0.0, hz, datetime.now(timezone.utc), int(days))
            for w in ws:
                w["wx"] = wizard.window_weather(fc, w, f)
                w["score"], w["quality"] = wizard.window_score(w, f, w["wx"])
        S["wz_windows"], S["wz_windows_of"] = ws, sid
        S.pop("wz_rank", None)
    ws = S.get("wz_windows") if S.get("wz_windows_of") == sid else None          # another band: other scores
    if not ws:
        return
    st.markdown("#### " + i18n.tr("Le tue finestre di Luna"))
    st.dataframe([{"Dal (UTC)": wizard.short_it(w["start"]), "Al (UTC)": w["end"].strftime("%d/%m %H:%M"),
                   "Ore": round(w["hours"], 1), "Culmine": f"{w['best_utc']:%H:%M} EL {w['best_el']:z.0f}°",
                   "Distanza (km)": f"{w['dist_km']:,.0f}", "Rispetto al perigeo (dB)": round(w["perigee_db"], 2) + 0.0,
                   "Spread (Hz)": "{:.0f}–{:.0f}".format(*w["spread"].get(f, w["spread"][min(w["spread"], key=lambda k: abs(k - f))])),
                   "Sole–Luna min (°)": round(w["sun_moon_min"]),
                   "Meteo": i18n.tr(w["wx"]["label"]) if w.get("wx") else "—",
                   "Pioggia (%)": w["wx"]["rain_prob"] if w.get("wx") else "—",
                   "Raffiche (m/s)": round(w["wx"]["gust_ms"]) if w.get("wx") else "—",
                   "Umidità (%)": round(w["wx"]["rh"]) if w.get("wx") else "—",
                   "Condizioni": f"{w['score']} · {i18n.tr(w['quality'])}"} for w in ws], hide_index=True, width="stretch")
    best = max(range(len(ws)), key=lambda i: ws[i]["score"])
    st.caption(i18n.tr("La finestra migliore è") + f" {ws[best]['start']:%d/%m} " + i18n.tr("dalle") + f" {ws[best]['start']:%H:%M} " +
               i18n.tr("alle") + f" {ws[best]['end']:%H:%M} UTC. " +
               i18n.tr("Il punteggio tiene conto di altezza della Luna, distanza, spread, distanza dal Sole e meteo "
                       "(pioggia e raffiche: il massimo di tutta la finestra)."))
    wi = st.selectbox("Quale finestra vuoi usare?", range(len(ws)), index=best, key="wz_wi",
                      format_func=lambda i: f"{wizard.short_it(ws[i]['start'])} → {ws[i]['end']:%H:%M} UTC · {ws[i]['score']}")
    w = ws[wi]
    models = _dx_models(D, band)
    if not models:
        st.info("Importa la EME Directory (scheda Stazioni EME) per sapere chi è attivo e con quale stazione.")
        return
    me = _my_model(setup, band)
    off = _learned_offset(D, band, me, (stn["lat"], stn["lon"]), models)
    ok = lambda times: [wizard.visible(hz, *(lambda s: (s.moon.az, s.moon.el))(astro.sky(t, stn["lat"], stn["lon"], stn.get("height_m") or 0)))
                        for t in times]
    learned = off["offset_db"] if off["n"] >= 5 else 0.0
    if st.button("👥 Con chi posso fare QSO in questa finestra?", key="wz_rank_go"):
        begin = S["wz_rank_from"] = max(w["start"], datetime.now(timezone.utc))      # a pass under way: only what is left
        hours = max((w["end"] - begin).total_seconds(), 0.0) / 3600
        S["wz_rank_of"] = (sid, w["start"])
        with st.spinner("Calcolo per ogni stazione…"):
            S["wz_rank"] = dx.rank(me, (stn["lat"], stn["lon"]), models, band, begin, hours, 15.0, 5.0,
                                   learned, my_ok=ok, h_me=stn.get("height_m") or 0.0)
    rk = [r for r in (S.get("wz_rank") or []) if r.get("best") and S.get("wz_rank_of") == (sid, w["start"])]
    if not rk:
        return
    worked = {q["call"] for q in D.qsos(band=band)}
    st.markdown("#### " + i18n.tr("Chi puoi collegare"))
    st.dataframe([{"Nominativo": r["call"], "Già collegato": "✓" if r["call"] in worked else "",
                   "Probabilità tecnica": dx.percent(r['probability']),
                   "Momento migliore (UTC)": f"{r['best']['utc']:%d/%m %H:%M}", "Ore in comune": round(r["hours_common"], 1),
                   "Lo ricevi a (dB)": round(r["best"]["snr_a_hears_b"], 1),
                   "Ti riceve a (dB)": round(r["best"]["snr_b_hears_a"], 1), "Modo": "Q65-" + r["best"]["mode"] + ("" if r["best"]["spread_ok"] else " ⚠️"),
                   "Mutual spread (Hz)": round(r["best"]["spread_hz"]),
                   "Polarizzazioni": f"{r['best']['pol_a']}/{r['best']['pol_b']}", "Dpol (°)": round(r["best"]["dpol_deg"]),
                   "Perdita di polarizzazione (dB)": round(r["best"]["pol_loss_db"], 1),
                   "Margine (dB)": round(r["best"]["margin_db"], 1),
                   "Stazione": f"{r.get('antenna') or ''} {r.get('power_w') or ''} W"} for r in rk[:40]], hide_index=True, width="stretch")
    st.caption("Probabilità tecnica: margine del segnale atteso sulla soglia Q65 (con la correzione appresa dai tuoi QSO e "
               "±2 dB di incertezza). Non sa se l'altra stazione è attiva: per questo conviene uno sked. Qui conta la Luna "
               "da 5° in su da entrambe le parti; nel 🗓️ Pianificatore l'elevazione minima la scegli tu.")
    _assumed_line([STD_AIR])
    new = [r for r in rk if r["call"] not in worked and r["probability"] >= 0.5]
    if new:
        st.success(i18n.tr("Stazioni nuove per te con buone probabilità") + ": " + ", ".join(r["call"] for r in new[:12]))
    st.markdown("#### " + i18n.tr("Proponi uno sked"))
    pick = st.selectbox("Stazione", [r["call"] for r in rk], key="wz_pick")
    r = next(x for x in rk if x["call"] == pick)
    info = D.station_of(pick) or {}
    web = ((info.get("data", {}).get("directory") or {}).get(band) or {}).get("web")
    c = st.columns(3)
    c[0].link_button("🔎 QRZ.com", f"https://www.qrz.com/db/{pick}")
    if web:
        c[1].link_button("🌐 " + i18n.tr("Sito della stazione"), web if web.startswith("http") else "https://" + web)
    lang = c[2].radio("Lingua del messaggio", ["en", "it"], index=1 if pick.startswith("I") else 0, horizontal=True,
                      format_func=lambda k: {"en": "English", "it": "Italiano"}[k], key="wz_lang")
    t0, t1 = dx.sked_span(r["best"]["utc"], (stn["lat"], stn["lon"]), r["loc"], S.get("wz_rank_from") or r["best"]["utc"],
                          5.0, ok)
    st.code(wizard.sked_text(lang, stn.get("callsign") or "", stn.get("locator") or "", pick, info.get("name"), band, t0, t1,
                             r["best"]["mode"], (stn.get("callsign") or "") < pick, r["best"]["snr_a_hears_b"],
                             r["best"]["snr_b_hears_a"]),
            language=None)
    st.caption("Copia il testo e mandalo come preferisci (email, chat EME, HB9Q logger). EMELab non conserva le email: "
               "l'indirizzo lo trovi su QRZ.com o sul sito della stazione.")


# ------------------------------------------------------------------ WSJT-X live
@_st.cache_resource
def _wsjtx_service():
    from emelab import wsjtx_service

    def wx(t):
        stn = edb.DB().station()
        if not stn.get("lat"):
            return None
        return weather.open_meteo(stn["lat"], stn["lon"], t)
    return wsjtx_service.Service(edb.DB, lambda: edb.DB().station().get("locator"), wx)


def _wsjtx_autostart():
    sets = openems_local.load_settings()
    svc = _wsjtx_service()
    svc.auto_log = bool(sets.get("wsjtx_autolog", True))
    svc.eme_only = bool(sets.get("wsjtx_eme_only", True))
    svc.strict_eme = bool(sets.get("wsjtx_strict_eme", False))
    svc.auto_fix = False                         # WSJT-X is changed only by «⚙️ Applica il preset»
    if sets.get("wsjtx_on") and not svc.running:
        try:
            svc.start(sets.get("wsjtx_host", "127.0.0.1"), int(sets.get("wsjtx_port", 2237)), sets.get("wsjtx_mcast") or None)
        except OSError as e:
            svc.errors.append(f"avvio: {e}")
            connlog.state("WSJT-X (UDP)", False, f"porta UDP {sets.get('wsjtx_port', 2237)} non disponibile: {e}")
    if sets.get("wsjtx_file_on") and not svc.file_running and sets.get("wsjtx_file"):
        pos = sets.get("wsjtx_file_pos") or {}
        svc.on_tail_pos = _wsjtx_save_pos
        svc.start_file(sets["wsjtx_file"], pos.get("offset") if pos.get("path") == sets["wsjtx_file"] else None)
    from emelab import ui_alltxt
    ui_alltxt.autostart(svc, sets)
    return svc


def _wsjtx_live_problems(svc):
    """What is wrong in WSJT-X now (only while it is talking to EMELab)."""
    if not (svc.running and svc.last_seen and svc.problems):
        return []
    return svc.problems if (datetime.now(timezone.utc) - svc.last_seen).total_seconds() < 90 else []


def _wsjtx_banner():
    """Warning on every page when the WSJT-X settings do not fit the band."""
    probs = [p for p in _wsjtx_live_problems(_wsjtx_service()) if not p.get("soft")]
    if probs:
        st.warning(i18n.tr("⚠️ Impostazioni di WSJT-X da controllare") + ": " +
                   " · ".join(i18n.tr(p["msg"]) + (f" ({p['detail']})" if p.get("detail") else "") for p in probs)
                   + " — " + i18n.tr("dettagli nella scheda 📻 WSJT-X"))
        from emelab import nav
        nav.button("wsjtx", key="wj_banner_go")


def _wsjtx_save_pos(path, offset):
    openems_local.save_settings(wsjtx_file_pos={"path": path, "offset": int(offset)})


def _wsjtx_file_box(svc, sets):
    from emelab import wsjtx_logfile
    st.markdown("#### " + i18n.tr("📄 File di log di WSJT-X (wsjtx_log.adi)"))
    st.caption("Il modo più semplice: ogni volta che premi OK in «Log QSO», WSJT-X aggiunge il QSO a wsjtx_log.adi ed "
               "EMELab lo legge entro pochi secondi. Non serve nessuna porta UDP, quindi non disturba JTAlert, GridTracker "
               "o altri logger. Il file è nella cartella che WSJT-X apre con File → Open log directory.")
    found = wsjtx_logfile.find_default()
    if not (_st.session_state.get("wj_file") or "").strip():          # empty box: fill it with the file found on this PC
        _st.session_state["wj_file"] = sets.get("wsjtx_file") or (str(found) if found else "")
    c = st.columns([4, 2], vertical_alignment="bottom")
    path = c[0].text_input("Percorso di wsjtx_log.adi", key="wj_file",
                           help="incolla il percorso del file o della cartella che WSJT-X apre con File → Open log directory")
    from pathlib import Path
    clean = wsjtx_logfile.clean_path(path)
    ok = bool(clean) and Path(clean).is_file()
    if not svc.file_running:
        st.caption("Con il pulsante «Importa automaticamente i nuovi QSO da WSJT-X» EMELab resta in ascolto del file: "
                   "ogni QSO che registri in WSJT-X entra da solo nel Log QSO di EMELab, senza importare l'ADIF a mano. "
                   "La scelta viene ricordata e riparte all'avvio di EMELab.")
        past = st.checkbox("Importa anche i QSO già presenti nel file (i doppioni vengono saltati)", False, key="wj_file_past")
        if c[1].button("▶️ Importa automaticamente i nuovi QSO da WSJT-X", type="primary", key="wj_file_on", disabled=not ok):
            p = clean
            openems_local.save_settings(wsjtx_file_on=True, wsjtx_file=p, wsjtx_file_pos={})
            svc.on_tail_pos = _wsjtx_save_pos
            svc.start_file(p, 0 if past else None)
            st.rerun()
        if path.strip() and not ok:
            st.warning("File non trovato: controlla il percorso (in WSJT-X: File → Open log directory).")
        elif not path.strip():
            st.warning(i18n.tr("Non ho trovato wsjtx_log.adi nelle cartelle di WSJT-X di questo PC. In WSJT-X apri "
                               "File → Open log directory, copia il percorso della cartella e incollalo qui sopra.")
                       + "  \n" + i18n.tr("Cercato in") + ": " + ", ".join(f"`{p.parent}`" for p in wsjtx_logfile.default_paths()[:3]))
    else:
        if c[1].button("⏹️ Smetti di importare da WSJT-X", key="wj_file_off"):
            svc.stop_file()
            openems_local.save_settings(wsjtx_file_on=False)
            st.rerun()
        st.markdown(i18n.tr("Importo automaticamente i nuovi QSO da") + f" `{svc.tail.path}`" + (" · " + i18n.tr("ultimo QSO letto") +
                    f" {svc.file_seen:%H:%M:%S} UTC" if svc.file_seen else ""))


def _wsjtx_logged_table(svc):
    if not svc.logged:
        return
    from emelab import logbook as lb
    st.markdown("#### " + i18n.tr("QSO registrati da WSJT-X"))

    def state(q):
        if q.get("skipped"):
            why = q["skipped"]
            why = i18n.tr("propagazione") + why[12:] if why.startswith("propagazione ") else i18n.tr(why)
            return i18n.tr("lasciato fuori") + ": " + why
        return i18n.tr("già nel log") if q["duplicate"] else i18n.tr("registrato")
    st.dataframe([{"UTC": q["utc"].strftime("%Y-%m-%d %H:%M"), "Nominativo": q["call"], "Banda": _bl(q.get("band")),
                   "Modo": lb.mode_label(q)[0],
                   "Inviato": q.get("rst_sent") or "", "Ricevuto": q.get("rst_rcvd") or "", "Locator": q.get("locator") or "",
                   "Luna EL (°)": round(astro.shown_el((q.get("calc") or {}).get("moon_el", float("nan"))), 1),
                   "Fonte": q.get("source"), "Stato": state(q)} for q in svc.logged],
                 hide_index=True, width="stretch")


def _wsjtx_tab(D):
    from emelab import dx
    st.subheader("Collegamento con WSJT-X")
    st.caption("In WSJT-X: Settings → Reporting → «UDP Server» = 127.0.0.1, porta 2237, e spunta «Accept UDP requests». "
               "EMELab riceve le decodifiche, registra nel Log QSO ogni QSO che confermi in WSJT-X (con tutte le condizioni "
               "di quel momento) e può colorare i nominativi e impostare il sottomodo Q65. Se usi anche JTAlert o "
               "GridTracker, metti in WSJT-X un indirizzo multicast (per esempio 224.0.0.1) e lo stesso qui.")
    sets = openems_local.load_settings()
    svc = _wsjtx_autostart()
    c = st.columns(3)
    auto = c[0].checkbox("Registra i QSO nel log", bool(sets.get("wsjtx_autolog", True)), key="wj_auto")
    eme_only = c[1].checkbox("Solo i QSO EME e delle bande da 10 GHz in su", bool(sets.get("wsjtx_eme_only", True)), key="wj_eme")
    strict = c[2].checkbox("Solo con Prop Mode = EME", bool(sets.get("wsjtx_strict_eme", False)), key="wj_strict",
                           disabled=not eme_only,
                           help=i18n.tr("Senza questa spunta, un QSO senza Prop Mode entra se è in Q65, JT65, JT4 o QRA64 "
                                        "oppure con una stazione EME nota. Un Prop Mode diverso da EME (tropo, rain scatter…) "
                                        "resta sempre fuori. In WSJT-X il Prop Mode si sceglie nella finestra «Log QSO» e "
                                        "viene ricordato."))
    if (auto, eme_only, strict) != (svc.auto_log, svc.eme_only, svc.strict_eme):
        svc.auto_log, svc.eme_only, svc.strict_eme = auto, eme_only, strict
        openems_local.save_settings(wsjtx_autolog=auto, wsjtx_eme_only=eme_only, wsjtx_strict_eme=strict)
    _wsjtx_file_box(svc, sets)
    from emelab import ui_alltxt
    ui_alltxt.file_box(D, svc, sets)
    _wsjtx_logged_table(svc)
    st.markdown("#### " + i18n.tr("📡 UDP (decodifiche, colori, sottomodo Q65)"))
    c = st.columns(4, vertical_alignment="bottom")
    host = c[0].text_input("Indirizzo", sets.get("wsjtx_host", "127.0.0.1"), key="wj_host")
    port = c[1].number_input("Porta UDP", 1024, 65535, int(sets.get("wsjtx_port", 2237)), key="wj_port")
    mcast = c[2].text_input("Gruppo multicast (facoltativo)", sets.get("wsjtx_mcast", ""), key="wj_mcast")
    if not svc.running:
        if c[3].button("▶️ Collega", type="primary", key="wj_start"):
            try:
                svc.start(host.strip(), int(port), mcast.strip() or None)
                openems_local.save_settings(wsjtx_on=True, wsjtx_host=host.strip(), wsjtx_port=int(port),
                                            wsjtx_mcast=mcast.strip(), wsjtx_autolog=auto)
                st.rerun()
            except OSError as e:
                connlog.state("WSJT-X (UDP)", False, f"porta UDP {int(port)} non disponibile: {e}")
                st.error(i18n.tr("Porta non disponibile (forse un altro programma la usa)") + f": {e}")
    elif c[3].button("⏹️ Scollega", key="wj_stop"):
        svc.stop()
        openems_local.save_settings(wsjtx_on=False)
        st.rerun()
    if not svc.running:
        st.info("Non collegato.")
        if svc.errors:
            with st.expander("⚠️ Messaggi"):
                for e in list(svc.errors)[-10:]:
                    st.text(e)
        from emelab import ui_echo, ui_wsjtx_panel
        ui_wsjtx_panel._preset_editors(None)        # presets can be written also with WSJT-X closed
        ui_echo.render(D)                           # all_echo.txt is a file: readable with WSJT-X closed too
        return
    s = svc.status
    if not svc.last_seen:
        st.warning("In ascolto: nessun messaggio da WSJT-X finora. Controlla le impostazioni di Reporting in WSJT-X.")
    else:
        age = (datetime.now(timezone.utc) - svc.last_seen).total_seconds()
        st.markdown(f"**{svc.client or 'WSJT-X'}** · " + i18n.tr("ultimo messaggio") + f" {age:.0f} s · "
                    + (f"**{s['dial_hz'] / 1e6:,.3f} MHz** · " if s.get("dial_hz") else "")
                    + f"**{s.get('mode', '')} {s.get('submode', '')}** · DX **{s.get('dx_call') or '—'}** {s.get('dx_grid') or ''} · "
                    + ("🔴 TX" if s.get("transmitting") else "🟢 RX"))
    st.button("🔄 Aggiorna", key="wj_refresh")
    from emelab import ui_wsjtx_panel
    ui_wsjtx_panel.render(svc, sets)
    stn = D.station()
    band = None
    if s.get("dial_hz"):
        from emelab import stations as _stns
        band = _stns.band_of(s["dial_hz"] / 1e6)
    # recommended Q65 submode for the DX in WSJT-X
    if band and s.get("dx_call") and stn.get("lat"):
        dxs = D.station_of(s["dx_call"])
        grid = s.get("dx_grid") or (dxs or {}).get("locator")
        if grid:
            try:
                L = astro.locator_to_latlon(grid)
                mut = astro.mutual(datetime.now(timezone.utc), (stn["lat"], stn["lon"]), L)
                spread = mut["spread_hz_per_ghz"] * dx.BAND_GHZ.get(band, 10.368)
                mode = dx.band_mode(band)
                thr = dx.q65_threshold_db(mode, spread)
                c = st.columns([3, 1])
                c[0].info(i18n.tr("Con") + f" {s['dx_call']}: mutual spread {spread:.0f} Hz · " + i18n.tr("modo della banda") +
                          f" **Q65-{mode}** (" + i18n.tr("soglia") + f" {thr:.1f} dB)" +
                          ("" if dx.spread_ok(mode, spread) else " ⚠️ " + i18n.tr("spread oltre la tolleranza")))
                _mode_hint_note(mode, spread, c[0])
                if c[1].button(f"⚙️ Imposta Q65-{mode} in WSJT-X", key="wj_setmode"):
                    st.success("Inviato a WSJT-X.") if svc.set_q65(mode) else st.error("WSJT-X non raggiungibile.")
            except Exception:
                pass
    rec = list(svc.recent)[:60]
    if rec:
        st.markdown("#### " + i18n.tr("Ultime decodifiche"))
        worked = {q["call"] for q in D.qsos(band=band)} if band else set()
        st.dataframe([{"UTC": r["utc"].strftime("%H:%M"), "Nominativo": r["call"], "Locator": r["grid"], "SNR (dB)": r["snr"],
                       "DT (s)": round(r["dt"], 1), "DF (Hz)": r["df"], "Messaggio": r["message"],
                       "Già collegato": "✓" if r["call"] in worked else ""} for r in rec], hide_index=True, width="stretch")
        if st.button("🎨 Colora in WSJT-X: verde chi ti manca, grigio chi hai già collegato", key="wj_hl"):
            n = 0
            for call in {r["call"] for r in rec if r["call"]}:
                n += svc.highlight(call, "#c8e6c9" if call not in worked else "#e0e0e0")
            st.success(i18n.tr("Nominativi colorati") + f": {n}")
    from emelab import ui_echo
    ui_echo.render(D)
    if svc.errors:
        with st.expander("⚠️ Messaggi"):
            for e in list(svc.errors)[-10:]:
                st.text(e)



def _sunscan_box(D, setup, f, Dm, hp_expected):
    import io
    import numpy as _np
    import pandas as pd
    from emelab import sunscan
    st.divider()
    st.subheader("☀️ Scansione del Sole")
    st.caption("Incolla o carica le letture di una scansione: a croce (in AZ e in EL attraverso il Sole) oppure a deriva "
               "(antenna ferma, il Sole passa). EMELab adatta il modello disco solare ⊗ fascio gaussiano (IZ0JNY) e ti dà "
               "la larghezza del fascio vera, l'errore di puntamento in quel punto e il fattore Y. L'errore si salva nel "
               "diario e alimenta il modello di puntamento.")
    c = st.columns(4)
    kind = c[0].radio("Scansione", ["AZ (in croce)", "EL (in croce)", "Deriva (antenna ferma)"], key="ss_kind")
    unit = c[1].radio("Livelli in", ["dB", "lineare"], key="ss_unit", horizontal=True)
    t_meas = c[2].text_input("Ora della misura (UTC, AAAA-MM-GG HH:MM)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), key="ss_t")
    up = c[3].file_uploader("CSV (due colonne)", type=["csv", "txt"], key="ss_csv",
                            help="prima colonna: angolo rispetto al Sole calcolato (°) — oppure secondi per la deriva; "
                                 "seconda colonna: livello")
    txt = st.text_area("…oppure incolla qui le coppie «angolo  livello» (una per riga)", key="ss_txt", height=120,
                       placeholder="-1.0  0.2\n-0.5  3.1\n0.0  6.0\n0.5  3.4\n1.0  0.3")
    raw = up.getvalue().decode("utf-8", "replace") if up is not None else txt
    pts = []
    for line in (raw or "").splitlines():
        v = [x for x in line.replace(";", " ").replace(",", " ").replace("\t", " ").split() if x]
        try:
            if len(v) >= 2:
                pts.append((float(v[0]), float(v[1])))
        except ValueError:
            continue
    if len(pts) < 7:
        st.info("Servono almeno 7 punti, da una parte all'altra del Sole.")
        return
    try:
        t = datetime.strptime(t_meas.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        st.error("Ora non valida.")
        return
    stn = D.station()
    x = _np.array([p[0] for p in pts])
    y = _np.array([p[1] for p in pts])
    if kind.startswith("Deriva"):
        sun = astro.sky(t, stn.get("lat") or 0.0, stn.get("lon") or 0.0, stn.get("height_m") or 0.0).sun
        x = sunscan.drift_angle(x - x[_np.argmax(y)], sun.dec)
    p_lin = 10 ** (y / 10) if unit == "dB" else y
    fit = sunscan.fit_scan(x, p_lin)
    m = st.columns(4)
    m[0].metric("HPBW misurata", f"{fit['hpbw_deg']:.3f}°", f"{fit['hpbw_deg'] - hp_expected:+z.3f}° " + i18n.tr("rispetto al calcolo"),
                delta_color="off")
    m[1].metric("Errore di puntamento", f"{fit['offset_deg']:+z.3f}°", f"{abs(fit['offset_deg']) / fit['hpbw_deg']:.2f} HPBW",
                delta_color="off")
    m[2].metric("Fattore Y del Sole", f"{fit['y_db']:.2f} dB")
    m[3].metric("k = HPBW·D/λ", f"{fit['hpbw_deg'] * Dm / (0.299792458 / f):.1f}°",
                help=i18n.tr("circa 58° con illuminazione uniforme, 66° con 10 dB di taper, 70° con 15 dB"))
    xs = _np.linspace(x.min(), x.max(), 300)
    mod = sunscan.scan_disc(xs - fit["offset_deg"], fit["hpbw_deg"])
    fig = go.Figure(go.Scatter(x=x, y=p_lin, mode="markers", name="misura"))
    fig.add_trace(go.Scatter(x=xs, y=fit["baseline"] + fit["amplitude"] * mod / mod.max(), name="modello disco ⊗ fascio"))
    fig.add_vline(x=fit["offset_deg"], line_dash="dot")
    fig.update_layout(title="Scansione del Sole e modello", xaxis_title="Distanza dal centro (°)", yaxis_title=i18n.tr("livello (lineare)"), height=320,
                      margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(fig, width="stretch")
    if fit["rms"] > 0.1 * fit["amplitude"]:
        st.warning("Il modello si adatta male (vento, QRM o scansione non centrata): ripeti la misura.")
    if setup and not kind.startswith("Deriva") and st.button("💾 Salva l'errore nel diario (per il modello di puntamento)", key="ss_save"):
        calc = analysis.snapshot(stn, setup, t, None, openems_local.load_settings().get("emelab_flux"))
        az = fit["offset_deg"] if kind.startswith("AZ") else None
        el = fit["offset_deg"] if kind.startswith("EL") else None
        D.add(utc=t, setup_id=setup["id"], band_ghz=float(setup["band_ghz"]), kind="sun", y_db=fit["y_db"],
              az_off=az, el_off=el, notes=i18n.tr("scansione del Sole") + f" ({i18n.tr(kind)}), HPBW {fit['hpbw_deg']:.3f}°",
              calc=_clean(calc))
        st.success("Salvato nel diario misure.")


def _pointing_model_box(D, hp):
    import numpy as _np
    st.divider()
    st.subheader("📐 Modello di puntamento")
    pm = analysis.pointing_model(D.measurements())
    if not pm:
        st.info("Servono almeno 3 misure di Sole o Luna con l'errore in AZ e in EL (dalle scansioni qui sopra o dalla scheda "
                "Nuova misura), meglio se a elevazioni diverse.")
        return
    m = st.columns(4)
    m[0].metric("Zero AZ (encoder)", f"{pm['az_zero']:+z.3f}°")
    m[1].metric("Inclinazione dell'asse", f"{pm['az_tilt']:+z.3f}°", help=i18n.tr("termine in tan(EL): il supporto non è in bolla"))
    m[2].metric("Zero EL", f"{pm['el_zero']:+z.3f}°")
    m[3].metric("Flessione (cos EL)", f"{pm['el_sag']:+z.3f}°", help=i18n.tr("il peso del feed fa scendere il fascio più in basso"))
    rms = math.hypot(pm["rms_az"], pm["rms_el"])
    ok = rms <= hp / 10
    (st.success if ok else st.warning)(
        i18n.tr("Residuo dopo la correzione") + f" {rms:.3f}° ({rms / hp:.2f} HPBW) — " +
        (i18n.tr("ottimo: sotto HPBW/10") if ok else i18n.tr("sopra HPBW/10: aggiungi misure a elevazioni diverse e controlla gioco e vento")))
    st.caption(f"{pm['n']} " + i18n.tr("misure. Correzioni da impostare nel controllo del rotore: AZ −(zero AZ)/cos(EL) − inclinazione·tan(EL), "
                                       "EL −(zero EL) − flessione·cos(EL)."))
    el = _np.linspace(5, 85, 50)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=el, y=pm["az_zero"] + pm["az_tilt"] * _np.tan(_np.radians(el)), name="errore AZ·cos(EL)"))
    fig.add_trace(go.Scatter(x=el, y=pm["el_zero"] + pm["el_sag"] * _np.cos(_np.radians(el)), name="errore EL"))
    fig.update_layout(title="Errore previsto contro elevazione", xaxis_title="EL (°)", yaxis_title="Errore (°)", height=300,
                      margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(fig, width="stretch")
