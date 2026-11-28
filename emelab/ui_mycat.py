# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📚 My Device Catalogue: the components the user actually owns, in the lab or in the station setups (LNA, waveguide
switches, cables, power devices, TWT, transistors…), each with the values of its datasheet and the PDF kept on this
PC. A component is added by uploading its datasheet: EMELab fills in what it can read (in orange, «presunto»), the user
checks and saves. Below, EMELab's reference catalogue with the user's corrections."""
from __future__ import annotations

import streamlit as _st

from emelab import i18n, parts, parts_pdf as pp

st = i18n.wrap(_st)
TECHS = ["", "GaN", "GaAs", "InP", "SiGe", "LDMOS", "CMOS", "TWT"]
_LIB_TO_CAT = {v[0]: k for k, v in pp.CATEGORIES.items()}


def _cat_of(row: dict) -> str:
    return _LIB_TO_CAT.get(row.get("type") or "other", "other")


def _cat_label(c: str) -> str:
    return i18n.tr(pp.CATEGORIES.get(c, pp.CATEGORIES["other"])[2])


def _n(v) -> str:
    return "" if v is None or v != v else f"{v:g}"


def _where_options(D) -> list[str]:
    from emelab.stations import band_label
    out = ["🔧 " + i18n.tr("Laboratorio")]
    try:
        out += [f"🛰️ {s['name']} ({band_label(s['band_ghz'])})" for s in D.setups()]
    except Exception:
        pass
    return out


def tab(D):
    ss = _st.session_state
    st.subheader("📚 My Device Catalogue")
    st.caption("I componenti che hai davvero, in laboratorio o nei tuoi setup: LNA, switch in guida, cavi, power device, "
               "TWT, transistor… ognuno con i valori del suo datasheet e il PDF salvato su questo PC. È diverso dai "
               "«💡 Suggerimenti» della scheda LNA, che sono solo una rassegna di mercato da consultare: i componenti di "
               "questa scheda sono quelli che EMELab usa nei calcoli (preset di potenza, dissipatore, confronto LNA).")
    for kind_msg, msg in ss.pop("mc_flash", None) or []:
        getattr(st, kind_msg)(msg)
    rows = parts.all_parts(D)
    edit = next((r for r in rows if r["id"] == ss.get("mc_edit")), None)
    title = (f"✏️ {i18n.tr('Modifica')} {edit['part']}" if edit else
             "➕ " + i18n.tr("Aggiungi un componente: carica il datasheet (PDF) o inserisci i valori a mano"))
    with st.container(border=True):
        st.markdown(f"#### {title}")
        form(D, "mc", edit)
    st.divider()
    _library(D, rows)
    st.divider()
    from emelab import ui
    st.caption("Qui sotto il catalogo di riferimento di EMELab (dispositivi usati dalle stazioni EME, valori dei datasheet "
               "da confermare ⚠️) con le tue correzioni ✅: è da qui che le schede RF Power, TWT e LNA prendono i "
               "dispositivi. I tuoi componenti LNA, switch, power device e TWT ci compaiono anche loro.")
    ui._catalog_box(D, ("LNA", "SW", "PA", "TWT", "TRV"), "mcc")


def _library(D, rows):
    import pandas as pd
    ss = _st.session_state
    st.markdown("#### " + i18n.tr("I tuoi componenti"))
    if not rows:
        st.info("Ancora nessun componente: carica il datasheet del primo qui sopra.")
        return
    cats = sorted({_cat_of(r) for r in rows}, key=list(pp.CATEGORIES).index)
    c = st.columns([3, 2])
    sel_c = c[0].multiselect("Categorie", cats, cats, format_func=_cat_label, key="mc_cats")
    show = [r for r in rows if _cat_of(r) in sel_c]
    table = []
    for r in show:
        ex = parts.extra(r)
        conn = " ↔ ".join(x for x in (ex.get("conn_a"), ex.get("conn_b")) if x)
        loss = (f"{ex['loss_db_m']:g} dB/m" + (f" @ {ex['loss_f_ghz']:g} GHz" if ex.get("loss_f_ghz") else "")
                if ex.get("loss_db_m") is not None else (f"IL {ex['il_db']:g} dB" if ex.get("il_db") is not None else ""))
        table.append({"Categoria": _cat_label(_cat_of(r)), "Sigla": r["part"], "Produttore": r["maker"],
                      "Tecnologia": r.get("tech") or "", "Da GHz": _n(r.get("f_lo_ghz")), "A GHz": _n(r.get("f_hi_ghz")),
                      "Guadagno (dB)": _n(r.get("gain_db")), "NF (dB)": _n(r.get("nf_db")),
                      "Psat (dBm)": _n(r.get("psat_dbm")), "Perdita": loss,
                      "Connettori": i18n.tr(conn) if conn else (ex.get("waveguide") or ""),
                      "Dove": ", ".join(ex.get("where") or []) + (f" ×{ex['qty']:g}" if ex.get("qty") else ""),
                      "PDF": "📄" if r.get("pdf_path") else "", "Verificato": "✅" if r.get("verified") else ""})
    tab = pd.DataFrame(table)
    tab.columns = [i18n.tr(x) for x in tab.columns]
    st.dataframe(tab, hide_index=True, width="stretch")
    st.caption("📄 = datasheet salvato su questo PC. ✅ = valori controllati e salvati da te.")
    if not show:
        return
    c = st.columns([3, 1.2, 1.2, 1.2])
    i = c[0].selectbox("Componente", range(len(show)), key="mc_pick",
                       format_func=lambda i: f"{show[i]['part']} — {show[i]['maker']} ({_cat_label(_cat_of(show[i]))})")
    r = show[i]
    if c[1].button("📄 Apri il PDF", key="mc_open", disabled=not r.get("pdf_path"), width="stretch"):
        if not pp.open_file(r["pdf_path"]):
            st.warning(i18n.tr("Non riesco ad aprire il PDF") + f": {r['pdf_path']}")
    if c[2].button("✏️ Modifica", key="mc_edit_b", width="stretch"):
        ss["mc_edit"] = r["id"]
        ss["mc_gen"] = ss.get("mc_gen", 0) + 1
        _st.rerun()
    if c[3].button("🗑️ Elimina", key="mc_del", width="stretch"):
        parts.delete(D, r["id"])
        if r.get("pdf_path") and not any(x.get("pdf_path") == r["pdf_path"] for x in parts.all_parts(D)):
            pp.remove(r["pdf_path"])
        ss["mc_flash"] = [("info", i18n.tr("Eliminato dalla tua libreria") + f": {r['part']}")]
        _st.rerun()
    if r.get("pdf_path"):
        st.caption(i18n.tr("PDF su questo PC") + f": `{r['pdf_path']}`")


def form(D, key: str, init: dict | None = None, kind: str | None = None):
    """Add (or edit) a component: the datasheet PDF fills in what EMELab can read, in orange («presunto») until the
    user saves; saved values are ✅ verified and the PDF is kept on this PC."""
    from emelab import catalog
    from emelab import stations as stn
    ss = _st.session_state
    gen = ss.get(f"{key}_gen", 0)
    up = st.file_uploader("📄 Datasheet PDF: EMELab legge sigla, produttore, categoria e valori e li mette nei campi qui sotto",
                          type=["pdf"], key=f"{key}_up_{gen}")
    found, lines = {}, {}
    if up is not None:
        cache = ss.get(f"{key}_parsed")
        if not cache or cache[0] != up.file_id:
            try:
                cache = (up.file_id, pp.read(stn.pdf_text(up.getvalue()), up.name))
            except Exception as e:
                cache = (up.file_id, {"_error": str(e)})
            ss[f"{key}_parsed"] = cache
        found = dict(cache[1])
        if found.get("_error"):
            st.error(f"PDF: {found.pop('_error')}")
        lines = found.pop("_lines", {})
        if not any(k for k in found if k not in ("title",)):
            st.warning("Nel PDF non ho trovato testo leggibile (forse è una scansione): inserisci i valori a mano.")
    base = dict(init or {})
    bex = parts.extra(base) if init else {}
    stamp = f"{key}_{gen}_{up.file_id if up else 'none'}"

    def pre(k, v0=None):
        """value for a field: from the PDF (presunto) or from the component being edited"""
        if k in found:
            return found[k], True
        return v0, False

    cat0 = found.get("category") or (_cat_of(base) if init else pp.KIND_DEFAULT.get(kind or "", "lna"))
    c = st.columns([2.2, 2, 2, 1.3, 2.5])
    cat_from_pdf = "category" in found
    cats = list(pp.CATEGORIES)
    cat = c[0].selectbox(":orange[Categoria]" if cat_from_pdf else "Categoria", cats, index=cats.index(cat0),
                         format_func=_cat_label, key=f"{stamp}_cat")
    v, o = pre("part", base.get("part") or (up.name.rsplit(".", 1)[0] if up else ""))
    part = c[1].text_input(":orange[Sigla]" if o else "Sigla", v or "", key=f"{stamp}_part")
    v, o = pre("maker", base.get("maker") or "")
    maker = c[2].text_input(":orange[Produttore]" if o else "Produttore", v or "", key=f"{stamp}_maker")
    v, o = pre("tech", base.get("tech") or "")
    techs = TECHS if (v or "") in TECHS else TECHS + [v]
    tech = c[3].selectbox(":orange[Tecnologia]" if o else "Tecnologia", techs, index=techs.index(v or ""), key=f"{stamp}_tech",
                        format_func=lambda x: x or "—")
    src = c[4].text_input("Link al datasheet (facoltativo)", base.get("datasheet") or "", key=f"{stamp}_src")

    flds = pp.FIELDS[cat]
    vals, any_pdf = {}, cat_from_pdf or any(k in found for k in ("part", "maker", "tech"))
    per_row = 6
    for j in range(0, len(flds), per_row):
        cc = st.columns(per_row)
        for col, k in zip(cc, flds[j:j + per_row]):
            lab = pp.F_HI_LABEL.get(cat, pp.LABELS[k]) if k == "f_hi" else pp.LABELS[k]
            v0 = base.get(pp.LIB_COL[k]) if k in pp.LIB_COL else bex.get(k)
            v, o = pre(k, v0)
            any_pdf |= o
            vals[k] = col.number_input(f":orange[{i18n.tr(lab)}]" if o else lab, value=None if v is None else float(v),
                                       key=f"{stamp}_{cat}_{k}", format="%g",
                                       help=(i18n.tr("letto nel PDF") + f": «{lines[k]}»") if o and k in lines else None)
            if k == "psat_dbm" and vals[k] is not None:
                col.caption(f"= {10 ** (vals[k] / 10) / 1000:.3g} W")
    texts = {}
    tf = pp.TEXT_FIELDS.get(cat, [])
    if tf:
        cc = st.columns(per_row)
        for col, k in zip(cc, tf):
            v, o = pre(k, bex.get(k))
            any_pdf |= o
            lab = pp.TEXT_LABELS[k]
            if k.startswith("conn_"):
                opts = [""] + [i18n.tr(x) for x in pp.CONNECTORS]
                cur = i18n.tr(v) if v else ""
                opts = opts if cur in opts else opts + [cur]
                texts[k] = col.selectbox(f":orange[{i18n.tr(lab)}]" if o else lab, opts, index=opts.index(cur),
                                         key=f"{stamp}_{cat}_{k}", accept_new_options=True)
            else:
                texts[k] = col.text_input(f":orange[{i18n.tr(lab)}]" if o else lab, v or "", key=f"{stamp}_{cat}_{k}",
                                          placeholder="WR-42")
    c = st.columns([3, 1, 4])
    wopts = _where_options(D)
    w0 = [w for w in (bex.get("where") or []) if w in wopts] + [w for w in (bex.get("where") or []) if w not in wopts]
    where = c[0].multiselect("Dove lo usi", wopts + [w for w in w0 if w not in wopts], w0, key=f"{stamp}_where",
                             accept_new_options=True)
    qty = c[1].number_input("Quantità", 0, 999, int(bex.get("qty") or 1), 1, key=f"{stamp}_qty")
    notes0 = base.get("notes") or found.get("title") or ""
    notes = c[2].text_area("Note", notes0, key=f"{stamp}_notes", height=68)
    if any_pdf:
        st.markdown(":orange[■] " + i18n.tr("presunto: valore letto nel PDF, controllalo sul datasheet. Diventa ✅ "
                                            "verificato quando salvi."))
    if lines:
        with st.expander("🔍 Righe del PDF da cui ho preso i valori"):
            st.markdown("  \n".join(f"**{i18n.tr(pp.LABELS.get(k, k))}** ← «{v}»" for k, v in lines.items()))
    lib_t = pp.CATEGORIES[cat][0]
    in_cat = next((d for d in catalog.DEVICES if parts._key(d["part"], d["maker"]) == parts._key(part, maker)), None)
    if in_cat and not init:
        st.info(i18n.tr("È già nel catalogo EMELab: salvando, i tuoi valori sostituiscono quelli del catalogo (✅) e "
                        "puoi sempre ripristinarli.") + f" ({in_cat['part']})")
    b = st.columns([2, 1.2, 4])
    if b[0].button("💾 Salva nel My Device Catalogue", key=f"{stamp}_save", type="primary",
                   disabled=not part.strip(), width="stretch"):
        part_s, maker_s = part.strip(), maker.strip() or "—"
        if in_cat:
            part_s, maker_s = in_cat["part"], in_cat["maker"]
        pdf_path = base.get("pdf_path")
        if up is not None:
            pdf_path = pp.store(up.getvalue(), part_s, maker_s)
        if init and (parts._key(part_s, maker_s) != parts._key(init["part"], init["maker"])):
            parts.delete(D, init["id"])                         # renamed: replace the old row
        ex = {k: v for k, v in vals.items() if k not in pp.LIB_COL}
        ex.update({k: v.strip() for k, v in texts.items() if v and v.strip()})
        ex.update(where=where or None, qty=qty if qty != 1 else None)
        parts.save(D, part=part_s, maker=maker_s, type=lib_t, datasheet=src.strip() or (up.name if up else None),
                   notes=notes.strip() or None, tech=tech or None, verified=1, pdf_path=pdf_path, extra=ex,
                   **{pp.LIB_COL[k]: v for k, v in vals.items() if k in pp.LIB_COL})
        msg = i18n.tr("Salvato nel My Device Catalogue (✅ verificato da te, solo su questo PC)") + f": {part_s}"
        if pdf_path:
            msg += " · 📄 " + i18n.tr("PDF salvato")
        ss[f"{key}_flash"] = [("success", msg)]
        ss[f"{key}_gen"] = gen + 1
        ss.pop(f"{key}_edit", None)
        ss.pop(f"{key}_parsed", None)
        _st.rerun()
    if init and b[1].button("✖️ Annulla", key=f"{stamp}_cancel", width="stretch"):
        ss.pop(f"{key}_edit", None)
        ss[f"{key}_gen"] = gen + 1
        _st.rerun()
