# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🔁 Transverters (IF → RF offset), in the 🏠 Stazione tab: used by the Dpol and Sun/Moon Noise tabs."""
from __future__ import annotations

import html

import streamlit as _st

from emelab import i18n, transverters
from emelab import settings as openems_local

st = i18n.wrap(_st)
ASSUMED = "#e8590c"


def box():
    """The user's transverters: RF, IF on the radio and offset (e.g. 10368 − 144 MHz)."""
    sets = openems_local.load_settings()
    trvs = sets.get("radio_trvs") or transverters.DEFAULT_TRANSVERTERS
    with st.expander("🔁 Transverter (offset IF → RF)"):
        st.caption("Per ogni transverter la frequenza RF e la IF sulla radio. L'offset (RF − IF) serve alle schede "
                   "🌐 Dpol e ☀️ Sun/Moon Noise per passare dalla IF alla frequenza vera.")
        import pandas as pd
        models = [""] + [transverters.catalog_label(c) for c in transverters.TRANSVERTER_CATALOG]
        df = pd.DataFrame([{"on": bool(x.get("on", True)), "name": x["name"], "model": x.get("model") or "",
                            "rf_mhz": float(x["rf_mhz"]), "if_mhz": float(x["if_mhz"])} for x in trvs])
        df["lo_mhz"] = df["rf_mhz"] - df["if_mhz"]
        ed = st.data_editor(df, key="rad_trv_ed", num_rows="dynamic", hide_index=True, column_config={
            "on": _st.column_config.CheckboxColumn(i18n.tr("Attivo"), width="small"),
            "name": _st.column_config.TextColumn(i18n.tr("Nome")),
            "model": _st.column_config.SelectboxColumn(i18n.tr("Modello"), options=models),
            "rf_mhz": _st.column_config.NumberColumn("RF MHz", format="%.3f"),
            "if_mhz": _st.column_config.NumberColumn("IF MHz", format="%.3f"),
            "lo_mhz": _st.column_config.NumberColumn(i18n.tr("Offset MHz"), format="%.3f", disabled=True)})
        new = [{"on": bool(r["on"]), "name": str(r["name"]).strip(), "model": str(r.get("model") or ""),
                "rf_mhz": float(r["rf_mhz"]),
                "if_mhz": float(r["if_mhz"])} for r in ed.to_dict("records")
               if str(r.get("name") or "").strip() and r.get("rf_mhz") == r.get("rf_mhz") and r.get("if_mhz") == r.get("if_mhz")]
        _catalog_table()
        if new != trvs:
            openems_local.save_settings(radio_trvs=new)


def _catalog_table():
    """Transverters on the market: the Kuhne values come from the maker's pages, the others are assumed (orange)."""
    st.markdown("**" + i18n.tr("Transverter in commercio") + "**")
    head = ["Modello", "Banda", "RF", "IF", "LO", "Pout", "NF", "Pilotaggio IF", "Uscita RF"]
    h = ('<table style="width:100%;border-collapse:collapse;font-size:13px"><tr>'
         + "".join(f'<th style="text-align:left;padding:2px 6px;border-bottom:1px solid #ccc">{html.escape(i18n.tr(x))}</th>'
                   for x in head) + "</tr>")
    for c in transverters.TRANSVERTER_CATALOG:
        col = "" if c.get("verified") else f"color:{ASSUMED};"
        name = html.escape(transverters.catalog_label(c))
        if c.get("url"):
            name = f'<a href="{html.escape(c["url"])}" target="_blank">{name}</a>'
        name += " ✅" if c.get("verified") else ""
        cells = [name, c["band"], c["rf_range"], c["if_range"], i18n.tr(c.get("lo") or "—"),
                 "—" if c.get("pout_w") is None else f"{c['pout_w'] * 1000:.0f} mW" if c["pout_w"] < 1 else f"{c['pout_w']:g} W",
                 "—" if c.get("nf_db") is None else f"{c['nf_db']:g} dB", c.get("drive") or "—",
                 i18n.tr(c.get("rf_conn") or "—")]
        h += "<tr>" + "".join(f'<td style="padding:1px 6px;{col}">{x if i == 0 else html.escape(str(x))}</td>'
                              for i, x in enumerate(cells)) + "</tr>"
    h += "</table>"
    st.html(h) if hasattr(_st, "html") else _st.markdown(h, unsafe_allow_html=True)
    st.caption("✅ dati dalla pagina del costruttore; in arancione i modelli con i soli valori presunti (banda e IF usuali).")
