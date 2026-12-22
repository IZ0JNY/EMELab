# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""☀️ Sun/Moon Noise as a small app of its own (only that tab), to try the RSP1A before it goes into EMELab.
Same code as the tab (emelab/ui_noise.py), same station, setups and settings folder as EMELab.
Run with  streamlit run emelab_noise.py  or  python -m emelab.desktop --app noise."""
from __future__ import annotations

import os

import streamlit as _st

import emelab
from emelab import active, i18n, ui, ui_noise
from emelab import settings as openems_local

st = i18n.wrap(_st)
S = st.session_state
if "lang" not in S:
    S.lang = i18n.default_lang()
i18n.set_lang(S.lang)
st.set_page_config(page_title="EMELab — Sun/Moon Noise", page_icon="☀️", layout="wide")


def _set_lang():
    i18n.set_lang(S.lang)
    try:
        openems_local.save_settings(language=S.lang)
    except Exception:
        pass


D = ui._db()
with st.sidebar:
    st.markdown("## ☀️ Sun/Moon Noise")
    st.caption(i18n.tr("Versione di prova: solo questa scheda, con i dati di EMELab.") + f" EMELab {emelab.__version__}")
    stn = D.station()
    if stn.get("callsign"):
        st.markdown(f"**{i18n.tr('Stazione')}:** {stn.get('callsign')} · {stn.get('locator') or ''}")
    active.selector(D, st, "as_sidebar_noise")
    st.selectbox("Lingua / Language", list(i18n.LANGS), key="lang", format_func=lambda k: i18n.LANGS[k],
                 on_change=_set_lang)
    if os.environ.get("EMELAB_DESKTOP") == "browser":
        if st.button("⏻ " + i18n.tr("Chiudi"), help="ferma il programma"):
            from emelab import dish
            dish.shutdown()
            from emelab import sdrconnect
            sdrconnect.stop(3.0)
            os._exit(0)
ui_noise.tab(D)
