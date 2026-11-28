# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📚 Letteratura in the 🔊 LNA and ⚡ RF Power tabs: one closed menu per band; opened, one row per article (title);
a click on the row shows authors, publication, DOI/ISBN/ISSN, abstract and the link."""
from __future__ import annotations

from html import escape

import streamlit as _st

from emelab import i18n, literature

st = i18n.wrap(_st)

KIND = {"ieee": "IEEE", "academic": "📄", "amateur": "📻", "book": "📘", "mine": "✍️"}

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
    if e.get("abstract"):
        body.append(f"<div class='ab'><b>Abstract.</b> {escape(e['abstract'])}</div>")
    if e.get("note"):
        body.append(f"<div class='ab'><b>{escape(i18n.tr('La tua nota'))}.</b> {escape(e['note'])}</div>")
    if e.get("url"):
        body.append(f"<div>🔗 <a href='{escape(e['url'])}' target='_blank'>{escape(i18n.tr('Apri il documento'))}</a></div>")
    return f"<details>{head}<div class='b'>{''.join(body)}</div></details>"


TOPIC_LABEL = {"lna": "LNA", "pa": "Amplificatori di potenza", "eme": "Stazione EME e propagazione", "book": "Libri e manuali"}


def _add_form(band_ghz: float, topics, key: str):
    """➕ add an article from its link: the page is read on this PC, the fields can be corrected, saved in the
    settings folder (literature_mine.json)"""
    ss = _st.session_state
    with st.popover("➕ Aggiungi un articolo dal link"):
        url = st.text_input("Link dell'articolo (pagina IEEE, DOI, arXiv, rivista, sito…)", key=f"{key}_url")
        if st.button("🔍 Leggi la pagina", key=f"{key}_read", disabled=not url.strip()):
            with st.spinner("Leggo la pagina…"):
                d = literature.from_link(url)
            for f in ("title", "authors", "venue", "doi", "isbn", "issn", "arxiv", "abstract"):
                ss[f"{key}_{f}"] = d.get(f) or ""
            ss[f"{key}_year"] = int(d["year"]) if d.get("year") else 0
            if d.get("errors") and not d.get("title"):
                st.warning(i18n.tr("Non sono riuscito a leggere la pagina: scrivi tu i dati.") + " (" + "; ".join(d["errors"])[:200] + ")")
        st.text_input("Titolo dell'articolo", key=f"{key}_title")
        st.text_input("Autori dell'articolo", key=f"{key}_authors")
        c = st.columns([1, 3])
        c[0].number_input("Anno di pubblicazione", 0, 2100, step=1, key=f"{key}_year")
        c[1].text_input("Rivista, convegno o editore", key=f"{key}_venue")
        c = st.columns(4)
        c[0].text_input("DOI", key=f"{key}_doi")
        c[1].text_input("ISBN", key=f"{key}_isbn")
        c[2].text_input("ISSN", key=f"{key}_issn")
        c[3].text_input("arXiv", key=f"{key}_arxiv")
        st.text_area("Abstract", key=f"{key}_abstract", height=120)
        st.text_input("La tua nota", key=f"{key}_note")
        b0 = literature.nominal(band_ghz)
        bands = st.multiselect("Bande", list(literature.BANDS), default=[b0], key=f"{key}_bands", format_func=_bl)
        tps = st.multiselect("Argomento dell'articolo", list(literature.TOPICS), default=[topics[0]], key=f"{key}_topics",
                             format_func=lambda t: i18n.tr(TOPIC_LABEL[t]))
        title = (ss.get(f"{key}_title") or "").strip()
        if st.button("💾 Salva nella mia letteratura", key=f"{key}_save", type="primary",
                     disabled=not (title and bands and tps)):
            g = lambda f: (ss.get(f"{key}_{f}") or "").strip() or None
            literature.save_mine({"title": title, "authors": g("authors"), "year": ss.get(f"{key}_year") or None,
                                  "venue": g("venue"), "doi": g("doi"), "isbn": g("isbn"), "issn": g("issn"),
                                  "arxiv": g("arxiv"), "abstract": g("abstract"), "note": g("note"),
                                  "url": (url or "").strip() or None, "bands": bands, "topics": tps})
            for f in ("url", "title", "authors", "venue", "doi", "isbn", "issn", "arxiv", "abstract", "note", "year"):
                ss.pop(f"{key}_{f}", None)
            st.success(i18n.tr("Salvato: lo trovi nell'elenco con ✍️."))
            st.rerun()
        st.caption("I dati restano su questo PC, nella cartella delle impostazioni di EMELab.")


def _remove_form(rows: list[dict], key: str):
    mine = [e for e in rows if e.get("mine")]
    if not mine:
        return
    with st.popover("🗑️ Togli un articolo aggiunto da te"):
        i = st.selectbox("Articolo da togliere", range(len(mine)), key=f"{key}_del_pick", format_func=lambda j: mine[j]["title"])
        if st.button("🗑️ Togli", key=f"{key}_del"):
            literature.delete_mine(mine[i]["id"])
            st.rerun()


def box(band_ghz: float, topics=literature.TOPICS, key: str = "lit"):
    lit = literature.with_mine(literature.load())
    rows = literature.for_band(lit, band_ghz, topics)
    with st.expander(i18n.tr("📚 Letteratura per") + f" {_bl(band_ghz)} ({len(rows)})"):
        if not rows:
            st.caption("Nessun articolo per questa banda nella raccolta.")
        else:
            st.caption(i18n.tr("Articoli e paper (IEEE, università, radioamatori) e libri: clicca un titolo per autori, "
                               "rivista, DOI/ISBN/ISSN e la sintesi dell'abstract; l'abstract originale è nel documento.") +
                       (f" {i18n.tr('Raccolta del')} {lit['date']}." if lit.get("date") else "") +
                       "  \nIEEE · 📄 " + i18n.tr("università / rivista") + " · 📻 " + i18n.tr("radioamatori") +
                       " · 📘 " + i18n.tr("libro") + " · ✍️ " + i18n.tr("aggiunto da te"))
            st.markdown(CSS + "<div class='lit'>" + "".join(_row(e) for e in rows) + "</div>", unsafe_allow_html=True)
        c = st.columns([1, 1, 3])
        with c[0]:
            _add_form(band_ghz, topics, key)
        with c[1]:
            _remove_form(rows, key)
