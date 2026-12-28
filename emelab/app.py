# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""EMELab — EME planning, measurements, analysis and log from 10 to 134 GHz (companion of FeedLab).
Run with  streamlit run emelab_main.py.  Same look as FeedLab: sidebar with title, author, language, Credits."""
from __future__ import annotations

import os

import streamlit as _st

import emelab
from emelab import clicks, coach, i18n, nav, tab_order, ui, ui_backup, ui_camera, ui_chain, ui_freqerr, ui_gpsdo, ui_dish, ui_dpol, ui_eve, ui_live, ui_lna_market, ui_horizon, ui_meteo, ui_moon, ui_mycat, ui_nanoham, ui_noise, ui_q65lab, ui_skydome, ui_wsjtx_panel, wsjtx_update
from emelab import settings as openems_local
from emelab import charts, connlog, dismiss, parent, session, stallwatch, windows, wsqueue

charts.install()                             # wheel zoom on every Plotly chart, kept across refreshes
wsqueue.lift()                               # Streamlit drops sessions whose send queue passes 500 messages

stallwatch.run_started()                     # writes the thread stacks to server.log if this run gets stuck
if not os.environ.get("PYTEST_CURRENT_TEST"):
    from emelab import backup as _backup
    _backup.weekly_once()                    # automatic backup once a week, in the background (0.1.30)

st = i18n.wrap(_st)
S = st.session_state
if "lang" not in S:
    S.lang = i18n.default_lang()
clicks.install()
clicks.page_starts(S)
windows.begin()
_extra = bool(windows.number())              # an extra window on another monitor: no pop-ups, sidebar closed
i18n.set_lang(S.lang)
st.set_page_config(page_title="EMELab — Laboratorio di misure e pianificazione EME", page_icon="🌕", layout="wide",
                   initial_sidebar_state="collapsed" if _extra else "auto")


def _set_lang():
    i18n.set_lang(S.lang)
    try:
        openems_local.save_settings(language=S.lang)
    except Exception:
        pass


@_st.dialog("ℹ️ Credits", width="large")
def _credits_dialog():
    from emelab import credits
    credits.render(st)


@_st.dialog("📚 Bibliografia", width="large")
def _biblio_dialog():
    from emelab import credits
    credits.render_bibliography(st)


parent.watch()
D = ui._db()
ui._wsjtx_autostart()                # keeps listening to WSJT-X in the background if it was switched on
if not os.environ.get("PYTEST_CURRENT_TEST"):
    connlog.start(ui._wsjtx_service())           # technical log of the links, written while EMELab is open
_own_notice = False                                # EMELab's own new-version pop-up is opening in this run
if _extra:
    pass                                           # said once, in the main window
elif "update_info" not in S:                       # new version on GitHub: checked once per launch (as in FeedLab)
    from emelab import updates as _updates
    S["update_info"] = _updates.check(emelab.__version__, i18n.get_lang())
    if S["update_info"]:
        _upd = S["update_info"]

        @_st.dialog(i18n.tr("🆕 Nuova versione disponibile"), width="large", on_dismiss="rerun")
        def _update_popup():
            st.markdown(i18n.tr("**EMELab {new}** è disponibile (stai usando la {cur}).").format(
                new=_upd["version"], cur=emelab.__version__))
            st.markdown(f"**{i18n.tr('Cosa c’è di nuovo')}**")
            _st.markdown(_upd["notes"] or i18n.tr("Vedi le note di rilascio su GitHub."))   # already in the right language
            st.link_button("⬇️ Scarica la nuova versione", _upd["url"])

        _update_popup()
        _own_notice = S["_update_dialog"] = True   # one dialog per run: the alarm pop-ups wait for the next run
elif "coach_seen" not in S:                        # invitations to measure, once per launch
    S["coach_seen"] = True
    try:
        _sug = coach.suggestions(D)
        if _sug:
            _st.toast(i18n.tr(_sug[0]["text"]), icon="🧪", duration=12)
    except Exception:
        pass



@_st.dialog(i18n.tr("🆕 Nuova versione di WSJT-X"))
def _wsjtx_update_popup(new):
    st.markdown(i18n.tr("**WSJT-X {new}** è disponibile (stai usando la {cur}).").format(
        new=new["version"], cur=new["installed"]))
    st.link_button("⬇️ Scarica l'installer di WSJT-X", new["url"])


def _wsjtx_update_wait():
    if wsjtx_update.notice(ui._wsjtx_service().version):
        _st.rerun()                                # GitHub has answered: the page runs again and shows the notice


if not _extra and "wsjtx_update_told" not in S:    # new WSJT-X on GitHub: said once per launch, asked in the background
    wsjtx_update.start()
    _wj_new = wsjtx_update.notice(ui._wsjtx_service().version)
    if _own_notice:
        pass                                       # one dialog per run: closing EMELab's own runs the page again
    elif _wj_new:
        S["wsjtx_update_told"] = S["_update_dialog"] = True
        _wsjtx_update_popup(_wj_new)
    elif wsjtx_update.pending():
        with _st.sidebar:
            _st.fragment(_wsjtx_update_wait, run_every=2)()

with st.sidebar:
    st.title("🌕 EMELab")
    st.subheader("Laboratorio di misure e pianificazione EME")
    st.caption("10–134 GHz · Software progettato da Ivan IZ0JNY")
    stn = D.station()
    if S.get("wz_fc") and S.get("wz_fc_at") != (stn.get("lat"), stn.get("lon")):
        S["wz_fc"] = []                               # the station moved: that forecast is of the old place
    if stn.get("callsign") or stn.get("locator"):
        st.markdown(f"**{i18n.tr('Stazione')}:** {stn.get('callsign') or ''} · {stn.get('locator') or ''}")
    from emelab import active as _active
    _active.selector(D, st, "as_sidebar")
    c = st.columns(2)
    _counters = (c[0].empty(), c[1].empty())      # filled again after the tabs: an import must show at once


def _show_counters():
    _counters[0].metric("Misure", len(D.measurements()))
    _counters[1].metric("QSO", len(D.qsos()))


_show_counters()
with st.sidebar:
    if not _extra:
        windows.follow()                                     # ⛔ at hand in every tab while the motors are enabled
    session.sidebar(st, ui._wsjtx_service())  # Ivan: pop-ups only during «▶ Inizia sessione EME»; else one quiet line
    ui_lna_market.sidebar_notice()                   # 🆕 new LNA/SSPA of the weekly market research (downloaded in background)
    _win_slot = _st.container()                      # «🗗 Apri in un'altra finestra» (filled below, when the tabs are known)
    st.divider()
    st.caption(f"Versione {emelab.__version__} · © Ivan De Cesaris IZ0JNY")
    st.selectbox("Lingua / Language", list(i18n.LANGS), key="lang", format_func=lambda k: i18n.LANGS[k],
                 on_change=_set_lang)       # chosen in the installer; here for the portable version
    if os.environ.get("EMELAB_DESKTOP") == "browser":
        if st.button("⏻ Chiudi EMELab", help="ferma il programma"):
            st.write("EMELab chiuso: puoi chiudere questa scheda del browser.")
            from emelab import dish
            dish.shutdown()
            os._exit(0)
    if st.button("ℹ️ Credits", key="credits_btn", help="Autore, versione e tutte le fonti"):
        _credits_dialog()
    if st.button("📚 Bibliografia", key="biblio_btn", help="i libri su cui si basano i calcoli"):
        _biblio_dialog()
    if st.button("🔄 Controlla aggiornamenti", key="upd_btn", help="chiede a GitHub se c'è una versione più nuova"):
        from emelab import updates as _updates
        _u = _updates.check(emelab.__version__, i18n.get_lang())
        if _u:
            st.markdown(i18n.tr("**EMELab {new}** è disponibile (stai usando la {cur}).").format(
                new=_u["version"], cur=emelab.__version__))
            st.link_button("⬇️ Scarica la nuova versione", _u["url"])
        elif _updates.LAST_ERROR:
            st.warning(i18n.tr("Impossibile contattare GitHub ({e}). Controlla la connessione o scarica da {url}").format(
                e=_updates.LAST_ERROR, url=_updates.RELEASES_URL))
        else:
            st.success("Hai già l'ultima versione.")
    st.link_button("🐞 Segnala un problema", "https://github.com/IZ0JNY/EMELab/issues")
    st.caption("Tutti i dati restano su questo PC. Orari in UTC.")

TABS = [  # key, label, function — "wizard" and "station" are always shown
    ("wizard", "🧭 Assistente", ui._wizard), ("station", "🏠 Stazione", None), ("live", "🔴 Live", ui_live.tab), ("moon", "🌙 Luna", ui_moon.tab), ("horizon", "🏔️ Orizzonte", ui_horizon.tab), ("skydome", "🌌 Volta celeste", ui_skydome.tab), ("dpol", "🌐 Dpol", ui_dpol.tab), ("eve", "🟡 EVE", ui_eve.tab), ("setups", "🛰️ Configurazioni", ui._setups),
    ("planner", "🗓️ Pianificatore", ui._planner_tab), ("meteo", "🌧️ Meteo e pioggia", ui_meteo.tab), ("log", "📡 Log QSO", ui._logbook_tab), ("wsjtx", "📻 WSJT-X", ui._wsjtx_tab), ("q65lab", "🧪 Q65 Lab", ui_q65lab.tab), ("gpsdo", "🛰️ GPSDO", ui_gpsdo.tab), ("freqerr", "📐 Errore di frequenza", ui_freqerr.tab), ("noise", "☀️ Sun/Moon Noise", ui_noise.tab), ("nanoham", ":material/developer_board: nanoHam", ui_nanoham.tab), ("stations", "👥 Stazioni EME", ui._stations_tab),
    ("new", "➕ Nuova misura", ui._new), ("diary", "📒 Diario misure", ui._log), ("analysis", "📊 Analisi", ui._analysis),
    ("charts", "📈 Grafici", ui._charts_tab), ("stats", "📉 Statistiche QSO", ui._qso_stats_tab),
    ("pointing", "🎯 Tracking", ui._pointing_tab), ("camera", "📷 Telecamera Astronomica", ui_camera.tab), ("lna", "▷ LNA", ui._lna_tab), ("power", "⚡ RF Power", ui._power_tab), ("market", "🛒 Mercato componenti", ui_lna_market.tab),
    ("mycat", "📚 Libreria Componenti", ui_mycat.tab),
     ("design", "🔧 Progetto catena", ui_chain.tab), ("prints", "🖨️ Stampa PDF", ui._prints_tab),
    ("database", "🗄️ Database", ui._database_tab), ("guide", "📖 Guida alle misure", None)]
# 0.1.10: a new EMELab shows only these tabs, in this order (after 🧭 Assistente); the others are switched on in
# «Schede da mostrare e ordine» (Assistant). 🏠 Stazione is always shown.
DEFAULT_ON = ["live", "station", "moon", "log", "planner"]
DEFAULT_ORDER = DEFAULT_ON + [k for k, _, _ in TABS[1:] if k not in DEFAULT_ON]
_saved = openems_local.load_settings().get("tabs")
if "tabs_on" not in S and _saved is not None and not openems_local.load_settings().get("tabs_defaults_0110"):
    _saved = [k for k in DEFAULT_ON if k != "station"]               # once: the new defaults also on PCs already set up
    openems_local.save_settings(tabs=_saved, tabs_order=DEFAULT_ORDER, tabs_defaults_0110=True,
                                tabs_gpsdo_offered=True, tabs_moon_offered=True, tabs_q65lab_offered=True,
                                tabs_nanoham_offered=True, tabs_horizon_offered=True,
                                tabs_skydome_offered=True, tabs_mycat_offered=True, tabs_market_offered=True,
                                tabs_dpol_offered=True, tabs_freqerr_offered=True, tabs_meteo_offered=True, tabs_noise_offered=True, tabs_eve_offered=True)
if "tabs_on" not in S:
    if _saved is not None and ({"sspa", "twt"} & set(_saved)):       # 0.1.1 had SSPA and TWT as two tabs
        _saved = [k for k in _saved if k not in ("sspa", "twt")] + ["power"]
    if _saved is not None and "signal" in _saved:                    # 0.1.8: «Segnale e stazioni» is inside the Planner
        _saved = [k for k in _saved if k != "signal"] + ([] if "planner" in _saved else ["planner"])
    if _saved is not None and "gpsdo" not in _saved and not openems_local.load_settings().get("tabs_gpsdo_offered"):
        _saved = list(_saved) + ["gpsdo"]                             # 0.1.6: new GPSDO tab shown once by default
        openems_local.save_settings(tabs=_saved, tabs_gpsdo_offered=True)
    if _saved is not None and "moon" not in _saved and not openems_local.load_settings().get("tabs_moon_offered"):
        _saved = list(_saved) + ["moon"]                              # new Moon tab shown once by default
        openems_local.save_settings(tabs=_saved, tabs_moon_offered=True)
    if _saved is not None and "q65lab" not in _saved and not openems_local.load_settings().get("tabs_q65lab_offered"):
        _saved = list(_saved) + ["q65lab"]                            # 0.1.17: new Q65 Lab tab shown once (Ivan asked for it)
        openems_local.save_settings(tabs=_saved, tabs_q65lab_offered=True)
    if _saved is not None and "nanoham" not in _saved and not openems_local.load_settings().get("tabs_nanoham_offered"):
        _saved = list(_saved) + ["nanoham"]                           # 0.1.20: new nanoHam tab shown once (Ivan asked for it)
        openems_local.save_settings(tabs=_saved, tabs_nanoham_offered=True)
    for _k in ("horizon", "skydome", "mycat", "market", "dpol", "freqerr", "meteo", "noise", "eve"):      # 0.1.23 / 0.1.29 / 0.1.31: new tabs shown once (Ivan asked for them)
        if _saved is not None and _k not in _saved and not openems_local.load_settings().get(f"tabs_{_k}_offered"):
            _saved = list(_saved) + [_k]
            openems_local.save_settings(tabs=_saved, **{f"tabs_{_k}_offered": True})
    if _saved is None and os.environ.get("EMELAB_TABS") == "all":     # tests: every tab on a fresh PC
        _saved = [k for k, _, _ in TABS[2:]]
    S["tabs_on"] = [k for k, _, _ in TABS[2:] if (_saved is None and k in DEFAULT_ON) or (_saved and k in _saved)]


if "tabs_order" not in S:
    S["tabs_order"] = tab_order.merge(DEFAULT_ORDER, openems_local.load_settings().get("tabs_order"))


def _save_tabs():
    try:
        openems_local.save_settings(tabs=S["tabs_on"], tabs_order=S["tabs_order"], tabs_defaults_0110=True,
                                    tabs_gpsdo_offered=True, tabs_moon_offered=True,
                                    tabs_q65lab_offered=True, tabs_nanoham_offered=True,
                                    tabs_horizon_offered=True,
                                    tabs_skydome_offered=True, tabs_mycat_offered=True, tabs_market_offered=True,
                                    tabs_dpol_offered=True, tabs_freqerr_offered=True, tabs_meteo_offered=True, tabs_noise_offered=True, tabs_eve_offered=True)  # a choice: no more offers
    except Exception:
        pass


def _toggle_tab(k):
    on = [x for x in S["tabs_on"] if x != k]
    S["tabs_on"] = on + [k] if S.get(f"tabvis_{k}") else on
    _save_tabs()


def _move_tab(k, delta):
    S["tabs_order"] = tab_order.move(S["tabs_order"], k, delta)
    _save_tabs()


def _reset_tab_order():
    S["tabs_order"] = list(DEFAULT_ORDER)
    _save_tabs()


# The main menu: the tabs in your order, the first row full, then the second, the third with the rest (Ivan, 28/11/2026:
# «menu in alto a 3 file e senza categorie»), with the look of the tab bar. Low rows, so 🔴 Live still fits 1920×1030 without scrolling.
_MENU_CSS = """<style>
/* the menu is at the same point in every tab: same space above, room for the scroll bar (10 px) always kept */
.stMainBlockContainer{padding-top:2.1rem!important;padding-right:calc(5rem - 10px)!important}
/* windows narrower than a full-HD screen: less margin, and names and numbers go on a second line instead of being cut */
@media (max-width:1700px){.stMainBlockContainer{padding-left:1.5rem!important;padding-right:calc(1.5rem - 10px)!important}
[data-testid=stMain] [data-testid=stMetricValue]{font-size:1.45rem}
[data-testid=stMain] [data-testid=stMetricValue],[data-testid=stMain] [data-testid=stMetricValue] *,[data-testid=stMain] [data-testid=stMetricLabel],[data-testid=stMain] [data-testid=stMetricLabel] *{white-space:normal!important;overflow:visible!important;text-overflow:clip!important}
[data-testid=stMain] .stButton button,[data-testid=stMain] .stDownloadButton button,[data-testid=stMain] .stPopover button{padding-left:.4rem;padding-right:.4rem}
[data-testid=stMain] .stButton button p,[data-testid=stMain] .stDownloadButton button p,[data-testid=stMain] .stPopover button p,[data-testid=stMain] .stLinkButton a p{white-space:normal;overflow:visible;text-overflow:clip;line-height:1.2}
[data-testid=stMain] .stLinkButton a{padding-left:.4rem;padding-right:.4rem}[data-testid=stMain] .stButton button:has([data-testid=stIconMaterial]){padding-left:0;padding-right:0}
[data-testid=stMain] [data-testid=stCheckbox] label *{white-space:normal!important;overflow:visible!important;text-overflow:clip!important;overflow-wrap:normal!important;word-break:normal!important}
[data-testid=stMain] [data-testid=stCheckbox] label>div:last-child,[data-testid=stMain] [data-testid=stCheckbox] [data-testid=stWidgetLabel]{min-width:min-content}
[data-testid=stMain] [data-testid=stHorizontalBlock]:has(>[data-testid=stColumn] .st-key-lv_cam_on):not(:has([data-testid=stHorizontalBlock] .st-key-lv_cam_on)){flex-wrap:nowrap}
[data-testid=stMain] [data-testid=stColumn]:has(.st-key-lv_cam_on):not(:has([data-testid=stColumn])){min-width:128px}
[data-testid=stMain] [data-testid=stMarkdownContainer] table th,[data-testid=stMain] [data-testid=stMarkdownContainer] table td{padding-left:5px!important;padding-right:5px!important}}
[data-testid=stMain]{scrollbar-gutter:stable}
[data-testid=stHeader]{background:transparent!important}[data-testid=stHeader],[data-testid=stHeader] *{pointer-events:none}[data-testid=stHeader] button,[data-testid=stHeader] button *{pointer-events:auto}
/* the chosen items of a list go on more rows instead of being cut at the right edge */
[data-testid=stMultiSelect] div:has(>[data-testid=stMultiSelectTagsContainer]){height:auto!important;max-height:none!important;min-height:40px}
[data-testid=stMultiSelectTagsContainer]{flex-wrap:wrap!important;height:auto!important;max-height:none!important;overflow:visible!important}
.st-key-main_menu{gap:0 !important;margin-top:-30px;border-bottom:1px solid rgba(49,51,63,.2)}
.st-key-main_menu [data-testid=stButtonGroup] div{gap:0 11px !important;flex-wrap:wrap}
.st-key-main_menu [data-testid=stButtonGroup] button{min-height:30px !important;height:30px;padding:0 2px !important;
  border:none !important;border-radius:0 !important;background:transparent !important;box-shadow:none !important;
  border-bottom:2px solid transparent !important}
.st-key-main_menu [data-testid=stButtonGroup] button:hover p{color:#ff4b4b}
.st-key-main_menu [data-testid=stButtonGroup] button[aria-checked=true]{border-bottom-color:#ff4b4b !important}
.st-key-main_menu [data-testid=stButtonGroup] button[aria-checked=true] p{color:#ff4b4b}
.st-key-main_menu [data-testid=stButtonGroup] button p{font-size:0.88rem}
</style>"""
# Streamlit's own words, English only: «Upload» in the file boxes and «view more» in the pop-ups
_IT_CSS = """<style>
[data-testid=stFileUploaderDropzone]>span button p{font-size:0!important}
[data-testid=stFileUploaderDropzone]>span button p::after{content:"Carica";font-size:14px}
[data-testid=stToastViewButton]{font-size:0!important}
[data-testid=stToastText]:not([style*="max-height: none"])~[data-testid=stToastViewButton]::after{content:"tutto / meno";font-size:14px}
</style>"""


def _tabs_settings():
    """In the Assistant: which tabs to show and in which order (🧭 Assistente stays first, 🏠 Stazione always shown).
    Ivan: ticking or moving a tab must not reload the page, so the list is a fragment (only it reruns) and the tab bar
    changes with «Aggiorna la barra delle schede» (or at the next click anywhere else)."""
    with st.expander("⚙️ Schede da mostrare e ordine", expanded=S.pop("_tabs_keep_open", False)):
        _frag_tabs_list()


def _tabs_list():
    st.caption("Spunta le schede che usi e spostale con ⬆️ ⬇️, anche più di una: la pagina resta ferma e la scelta "
               "resta salvata su questo PC. 🧭 Assistente resta sempre la prima.")
    labels = {k: l for k, l, _ in TABS}
    order = S["tabs_order"]
    for i, k in enumerate(order):
        S[f"tabvis_{k}"] = k == "station" or k in S["tabs_on"]
        c = st.columns([8, 1, 1], vertical_alignment="center")
        c[0].checkbox(labels[k], key=f"tabvis_{k}", on_change=_toggle_tab, args=(k,), disabled=k == "station",
                      help="sempre visibile" if k == "station" else None)
        c[1].button("⬆️", key=f"tabup_{k}", on_click=_move_tab, args=(k, -1), disabled=i == 0, help="sposta prima")
        c[2].button("⬇️", key=f"tabdn_{k}", on_click=_move_tab, args=(k, 1), disabled=i == len(order) - 1,
                    help="sposta dopo")
    c = st.columns(2)
    c[0].button("↩️ Ordine originale", key="tab_order_reset", on_click=_reset_tab_order,
                help="rimette le schede nell'ordine di EMELab (la scelta di quelle visibili resta)")
    pending = (list(S["tabs_on"]), list(S["tabs_order"])) != S.get("_tabs_shown")
    if c[1].button("✅ Aggiorna la barra delle schede", key="tab_bar_apply", type="primary" if pending else "secondary",
                   disabled=not pending, help="mostra in alto le schede scelte"):
        S["_tabs_keep_open"] = True           # the list stays open after the reload
        st.rerun()


def _technical_log():
    """In the Assistant: one press makes the file for Ivan and shows it, in its folder (to be attached to an email) and here."""
    c = st.columns([1, 3], vertical_alignment="center")
    if c[0].button("🩺 Log tecnico", key="techlog_go", width="stretch"):
        stn = D.station()
        try:
            with st.spinner("Preparo il file…"):
                p, text = connlog.export(stn.get("callsign"), stn.get("locator"))
            S["_techlog"] = (str(p), text, connlog.show(p))
        except OSError as e:
            S.pop("_techlog", None)
            st.error(i18n.tr("Il file non si può scrivere") + f": {e}")
    c[1].caption("Un file con le versioni di firmware e programmi e i problemi di collegamento con parabola, WSJT-X, nanoHam, "
                 "SDRconnect, GPSDO e gli altri: allegalo a un'email per farti aiutare. EMELab non lo spedisce da solo.")
    if S.get("_techlog"):
        path, text, opened = S["_techlog"]
        name = os.path.basename(path)
        with st.container(border=True):
            c = st.columns([5, 1], vertical_alignment="center")
            c[0].markdown(f"**{name}**  \n" + i18n.tr("La cartella si è aperta col file già scelto: trascinalo nell'email."
                                                     if opened else "Il file è in questa cartella:")
                          + f" `{os.path.dirname(path)}`")
            if c[1].button("Chiudi", key="techlog_close", width="stretch"):
                del S["_techlog"]
                st.rerun()
            _st.code(text, language=None, height=360)


_frag_tabs_list = getattr(_st, "fragment", lambda f: f)(_tabs_list)

if not openems_local.load_settings().get("cam_enabled"):
    from emelab import moontrack as _mt
    _mt.stop()                                # camera switched off: released for ASICap and the others
if "nanoham" in S["tabs_on"]:
    ui_nanoham.ensure_running()               # the nanoHam boards are read (and logged) with any tab open
_on_air = session.active()                  # Ivan: pop-ups and alarms only during «▶ Inizia sessione EME»
if not _extra:
    with st.sidebar:
        ui_live.watchdog_sidebar(D)           # watchdogs and camera alarm with any tab open
nav.register({k: l for k, l, _ in TABS})          # a click on an alert opens Live (or the alert's tab)
if _on_air and not _extra:
    ui._wsjtx_banner()               # WSJT-X settings that do not fit the band
with _st.sidebar:
    dismiss.hook()                               # «Chiudi» in the pop-ups closes them at once (see dismiss.py)
if _extra:
    pass                                         # the pop-ups open in the main window only
elif not _on_air:
    S["wj_alert_keys"] = []
elif not S.pop("_update_dialog", False):
    ui_wsjtx_panel.popup(ui._wsjtx_service())   # pop-up when a QSO parameter is off (closed twice: never again)
_by_key = {t[0]: t for t in TABS}
shown = [TABS[0]] + [_by_key[k] for k in S["tabs_order"] if k == "station" or k in S["tabs_on"]]
S["_tabs_shown"] = (list(S["tabs_on"]), list(S["tabs_order"]))   # what the menu shows (the chooser compares)
_lab = {k: i18n.tr(l) for k, l, _ in TABS}
_of_label = {v: k for k, v in _lab.items()}
_shown_keys = [k for k, _, _ in shown]
# the open tab is kept as its (translated) label in S["main_tab"]: nav.goto() and «Chi posso collegare» set it
_active = _of_label.get(S.get("main_tab")) or windows.tab_asked()
if _active not in _shown_keys:
    _active = _shown_keys[0]
S["main_tab"] = _lab[_active]


def _menu_label(k):
    if k == "eve":                                   # no emoji for Venus: her golden disc as a picture
        from emelab import venus
        return _lab[k].replace("🟡", f"![Venus]({venus.icon_uri()})\u2002").replace("\u2002 ", "\u2002")
    return _lab[k]


def _menu_pick():
    v = S.get("menu_tabs")
    if v:
        S["main_tab"] = _lab[v]
    # a click on the tab already open deselects it: at the rerun it is selected again (it stays open)


with _st.sidebar:                                    # in the sidebar: no empty gap above the menu
    _st.markdown(_MENU_CSS + (_IT_CSS if i18n.get_lang() == "it" else ""), unsafe_allow_html=True)
with _st.container(key="main_menu"):          # one row after the other, each as full as the screen allows
    S["menu_tabs"] = _active
    _st.pills(i18n.tr("Schede"), _shown_keys, selection_mode="single", key="menu_tabs", format_func=_menu_label,
              label_visibility="collapsed", on_change=_menu_pick)
windows.shows(_active, _lab[_active])
with _st.container() if _extra else _win_slot:
    windows.bar(_shown_keys, _lab)
# Only the open tab is drawn (before, with the tab bar, EMELab drew every tab at each click): pages open faster.
if _active != "new" and S.get("em_af_was_open"):
    S["em_af_was_open"] = False                     # ➕ Nuova misura reads the instruments again when it is reopened
_all = os.environ.get("EMELAB_RENDER") == "all"     # tests: every tab drawn one under the other, as the old tab bar did
# Two places for the page, used in turn at each change of tab. The one left is emptied outright: at times the browser
# skips Streamlit's own clean-up (a part that refreshes by itself has already started) and a button of the tab just
# left stayed inside the new one.
if S.get("page_tab") != _active:
    S["page_tab"], S["page_place"] = _active, 1 - S.get("page_place", 1)
_places = [_st.container(key=f"page_place{i}") if i == S["page_place"] else _st.empty() for i in (0, 1)]


def _draw(k, fn):
    if k == "station":
        ui._station(D)
        st.divider()
        st.subheader("🧪 Cosa misurare o provare adesso")
        for sgg in coach.suggestions(D)[:8]:
            st.markdown("- " + i18n.tr(sgg["text"]))
    elif k == "wizard":
        _tabs_settings()
        with st.expander("💾 Backup e ripristino dei dati · " + ui_backup.status_text()):
            ui_backup.panel(D, "wzbk")             # not «wz»: its «wz_go» is the search of the Moon windows
        _technical_log()
        fn(D)
    elif k == "guide":
        ui._guide()
    elif k == "new":
        fn(D, k == _active)
    else:
        fn(D)


with _places[S["page_place"]]:
    for k, _, fn in shown:
        if k == _active or _all:
            _draw(k, fn)

nav.toast_hook()
_show_counters()                            # QSO/measurements added or deleted in this run (ADIF import, WSJT-X…)
stallwatch.run_finished()
