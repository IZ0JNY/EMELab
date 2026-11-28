# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📚 Letteratura in the 🔊 LNA and ⚡ RF Power tabs: one closed menu per band; opened, one row per article (title);
a click on the row shows authors, publication, DOI/ISBN/ISSN, abstract and the link."""
from __future__ import annotations

from html import escape

import streamlit as _st

from emelab import i18n, literature

st = i18n.wrap(_st)

KIND = {"ieee": "IEEE", "academic": "📄", "amateur": "📻", "book": "📘"}

CSS = """<style>
.lit details{border-bottom:1px solid rgba(128,128,128,.25);padding:.25rem 0}
.lit summary{cursor:pointer;line-height:1.35}
.lit summary .y{opacity:.6;font-size:.85em;margin-left:.4em}
.lit .b{padding:.35rem 0 .5rem 1.3rem;font-size:.92em}
.lit .ab{margin:.35rem 0;text-align:justify}
.lit .m{opacity:.75}
</style>"""


def _bl(band) -> str:
    from emelab.stations import band_label
    return band_label(band)


def _row(e: dict) -> str:
    kind = KIND.get(e.get("kind"), "")
    head = (f"<summary>{escape(kind)} <b>{escape(e['title'])}</b>"
            f"<span class='y'>{escape(str(e.get('year') or ''))}</span></summary>")
    body = []
    if e.get("authors"):
        body.append(f"<div class='m'>{escape(e['authors'])}</div>")
    if e.get("venue"):
        body.append(f"<div class='m'><i>{escape(e['venue'])}</i></div>")
    idl = []
    for lab, val, link in literature.ids(e):
        v = escape(val)
        idl.append(f"{lab} <a href='{escape(link)}' target='_blank'>{v}</a>" if link else f"{lab} {v}")
    if idl:
        body.append("<div class='m'>" + " · ".join(idl) + "</div>")
    if e.get("freq"):
        body.append(f"<div class='m'>{escape(i18n.tr('Frequenze'))}: {escape(i18n.tr(e['freq']))}</div>")
    txt = e.get("en") if i18n.get_lang() != "it" else e.get("it")
    if txt:
        lab = i18n.tr("Sintesi dell'abstract") if e.get("from_abstract") else i18n.tr("Di cosa parla")
        body.append(f"<div class='ab'><b>{escape(lab)}.</b> {escape(txt)}</div>")
    if e.get("url"):
        body.append(f"<div>🔗 <a href='{escape(e['url'])}' target='_blank'>{escape(i18n.tr('Apri il documento'))}</a></div>")
    return f"<details>{head}<div class='b'>{''.join(body)}</div></details>"


def box(band_ghz: float, topics=literature.TOPICS, key: str = "lit"):
    lit = literature.load()
    rows = literature.for_band(lit, band_ghz, topics)
    with st.expander(i18n.tr("📚 Letteratura per") + f" {_bl(band_ghz)} ({len(rows)})"):
        if not rows:
            st.caption("Nessun articolo per questa banda nella raccolta.")
            return
        st.caption(i18n.tr("Articoli e paper (IEEE, università, radioamatori) e libri: clicca un titolo per autori, "
                           "rivista, DOI/ISBN/ISSN e la sintesi dell'abstract; l'abstract originale è nel documento.") +
                   (f" {i18n.tr('Raccolta del')} {lit['date']}." if lit.get("date") else "") +
                   "  \nIEEE · 📄 " + i18n.tr("università / rivista") + " · 📻 " + i18n.tr("radioamatori") +
                   " · 📘 " + i18n.tr("libro"))
        st.markdown(CSS + "<div class='lit'>" + "".join(_row(e) for e in rows) + "</div>", unsafe_allow_html=True)
