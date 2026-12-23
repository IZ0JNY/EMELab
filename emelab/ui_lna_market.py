# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🛒 Mercato componenti tab: every device on the market from the makers (LNA, discrete transistors, SSPA finals, drivers,
pre-drivers: semiconductors only) for a band and a device type, from the weekly market research (data/lna_market.json, the newest
downloaded from GitHub in background). New products since the last look are marked 🆕 and listed with their
datasheet link (also in the sidebar). The ▷ LNA tab keeps only the design ideas."""
from __future__ import annotations

import streamlit as _st

from emelab import i18n, lna_market, parts
from emelab.stations import sig

st = i18n.wrap(_st)
BANDS = [10.368, 24.048, 47.088, 76.032, 122.25, 134.928]


def _bl(band) -> str:
    from emelab.stations import band_label
    return band_label(band)


def _n(v, fmt="{:g}"):
    return "" if v is None else fmt.format(v)


def _fmt(f: str | None) -> str:
    """format of a part: the Italian base word translated, the details in brackets as read on the page"""
    if not f:
        return ""
    base, _, rest = f.partition(" (")
    return i18n.tr(base) + (f" ({rest}" if rest else "")


def _w(p: dict) -> str:
    return "" if p.get("psat_dbm") is None else f"{sig(10 ** ((p['psat_dbm'] - 30) / 10))} W"


def _line(p: dict) -> str:
    """one new product as a Markdown line: the part is the link to its datasheet (opens in the browser)"""
    f = f"{_n(p.get('f_lo_ghz'))}–{_n(p.get('f_hi_ghz'))} GHz" if p.get("f_lo_ghz") is not None else ""
    spec = (f"Psat {_n(p.get('psat_dbm'))} dBm ({_w(p)})" if p["kind"] == "SSPA" and p.get("psat_dbm") is not None
            else f"NF {_n(p.get('nf_db'))} dB" if p.get("nf_db") is not None else "")
    kind = "LNA" if p["kind"] == "LNA" else i18n.tr(_ROLE_TYPE.get(_role_key(p), "SSPA finale"))
    bits = " · ".join(x for x in (kind, p["maker"], f, spec, _fmt(p.get("format"))) if x)
    return f"- 🆕 **[{p['part']}]({lna_market.link(p)})** · {bits}"


def _seen_cb(sv):
    lna_market.mark_seen(sv)


def new_list(sv: dict, kinds=("LNA", "SSPA"), band: float | None = None, key: str = "mk"):
    """the new products since the last look, each linked to its datasheet, and «✔ Li ho visti»"""
    new = [p for p in lna_market.new_parts(sv, lna_market.seen_date()) if p["kind"] in kinds and
           (band is None or lna_market.in_band(p, band))]
    if not new:
        return []
    st.markdown(f"**🆕 {len(new)} " + (i18n.tr("prodotto nuovo") if len(new) == 1 else i18n.tr("prodotti nuovi")) +
                "** " + i18n.tr("dall'ultima volta che hai guardato (clic sulla sigla: datasheet)"))
    _st.markdown("\n".join(_line(p) for p in new))
    st.button("✔ Li ho visti", key=f"{key}_seen", on_click=_seen_cb, args=(sv,),
              help="toglie il segno 🆕 fino alla prossima ricerca")
    return new


def sidebar_notice():
    """in the sidebar with any tab open: how many products are new in the market survey, the list in a pop-over"""
    try:
        lna_market.refresh_in_background()
        sv = lna_market.load()
        n = len(lna_market.new_parts(sv, lna_market.seen_date()))
    except Exception:
        return
    if not n:
        return
    with st.popover(f"🆕 {n} " + i18n.tr("prodotti nuovi in 🛒 Mercato componenti"), width="stretch"):
        new_list(sv, key="mk_side")
        st.caption(i18n.tr("Ricerca del") + f" {sv.get('date')}. " +
                   i18n.tr("Tutti i dispositivi: scheda 🛒 Mercato componenti."))


TYPES = ["Tutti", "LNA", "Transistor discreto", "SSPA finale", "Driver", "Pre-driver"]
_ROLE_TYPE = {"pa": "SSPA finale", "driver": "Driver", "predriver": "Pre-driver"}
_LIB_TYPE = {"LNA": "lna", "Transistor discreto": "lna", "SSPA finale": "pa", "Driver": "driver", "Pre-driver": "driver"}


def _role_key(p: dict, band: float | None = None) -> str:
    """pa / driver / predriver: «role» of the survey, else from Psat with thresholds that fall with the band
    (lna_market.pa_role); without a band the part's own top frequency is used."""
    f = band if band is not None else (p.get("f_hi_ghz") or p.get("f_lo_ghz") or 10.0)
    return lna_market.pa_role(p, float(f))


def devices(sv: dict, band: float, kind: str = "Tutti") -> list[dict]:
    """Devices of the survey for a band and a type (TYPES), each with dev_type; LNA best NF first, power strongest
    first. Discrete transistors have no band: they are shown up to 30 GHz."""
    rows = []
    for p in sv.get("parts", []):
        disc = p.get("f_lo_ghz") is None and p.get("f_hi_ghz") is None
        t = "Transistor discreto" if disc else "LNA"
        if (disc and band < 30) or (not disc and lna_market.in_band(p, band)):
            rows.append(dict(p, dev_type=t))
    for p in sv.get("pa_parts", []):
        if lna_market.in_band(p, band):
            rows.append(dict(p, dev_type=_ROLE_TYPE[_role_key(p, band)]))
    if kind != "Tutti":
        rows = [r for r in rows if r["dev_type"] == kind]
    order = {t: i for i, t in enumerate(TYPES)}
    rows.sort(key=lambda r: (order[r["dev_type"]], r.get("nf_db") is None, r.get("nf_db") or 0,
                             -(r.get("psat_dbm") if r.get("psat_dbm") is not None else (r.get("p1db_dbm") or -99))))
    return rows


def _band0(D) -> float:
    try:
        from emelab import active                     # «Configurazione in uso» (when present)
        b = active.band_ghz(D)
    except Exception:
        ss = D.setups()
        b = float(ss[0]["band_ghz"]) if ss else 10.368
    return min(BANDS, key=lambda x: abs(x - b))


def tab(D):
    st.subheader("🛒 Mercato componenti: semiconduttori LNA e SSPA in commercio")
    sv = lna_market.load()
    seen = lna_market.seen_date()
    age = lna_market.age_days(sv)
    st.caption(i18n.tr("Ricerca di mercato settimanale dei produttori (MMIC in die e in package, transistor discreti, "
                       "moduli). I numeri sono quelli letti sulle pagine del produttore o del distributore: le celle "
                       "vuote vanno lette sul datasheet.") +
               (f" {i18n.tr('Ricerca del')} {sv['date']}." if sv.get("date") else ""))
    if age is not None and age > lna_market.OLD_DAYS:
        st.info(i18n.tr("La ricerca ha") + f" {age} " + i18n.tr("giorni: la prossima ricerca settimanale la aggiornerà."))
    c = st.columns([1, 1, 2])
    b0 = _band0(D)
    try:
        from emelab import active
        active.follow("lm_band", b0, D)
        band = c[0].selectbox("Banda", BANDS, key="lm_band", format_func=_bl)
    except ImportError:
        band = c[0].selectbox("Banda", BANDS, index=BANDS.index(b0), key="lm_band", format_func=_bl)
    kind = c[1].selectbox("Tipo di dispositivo", TYPES, key="lm_type", format_func=i18n.tr)
    mine = next((s for s in D.setups() if abs(float(s["band_ghz"]) - band) < 1), None)
    if mine and mine.get("nf_db") is not None and kind in ("Tutti", "LNA", "Transistor discreto"):
        c[2].markdown(i18n.tr("Il tuo LNA a") + f" {_bl(band)}: **NF {float(mine['nf_db']):.2f} dB** "
                      f"({i18n.tr('configurazione')} «{mine['name']}»)")
    with st.container(border=True):
        if not new_list(sv, band=band, key="mk_tab"):
            st.caption("Nessun prodotto nuovo per questa banda dall'ultima volta che hai guardato.")
    rows = devices(sv, band, kind)
    gt = {r["part"]: r.get("d_gt_db") for r in lna_market.compare(sv, band, mine)}
    if not rows:
        st.info("La ricerca non ha trovato dispositivi di questo tipo per questa banda.")
    else:
        lna = any(r["dev_type"] in ("LNA", "Transistor discreto") for r in rows)
        pa = any(r["dev_type"] in ("SSPA finale", "Driver", "Pre-driver") for r in rows)
        out = []
        for p in rows:
            r = {"🆕": "🆕" if lna_market.is_new(p, seen) else "", "Tipo": i18n.tr(lna_market.lna_kind(p) if p["dev_type"] in ("LNA", "Transistor discreto")
                                                  else lna_market.ROLES[_role_key(p, band)]),
                 "Sigla": p["part"], "Produttore": p["maker"], "Da GHz": _n(p.get("f_lo_ghz")),
                 "A GHz": _n(p.get("f_hi_ghz"))}
            if lna:
                r["NF (dB)"] = _n(p.get("nf_db"))
            if pa:
                r["Psat (dBm)"] = _n(p.get("psat_dbm"))
                r["P1dB (dBm)"] = _n(p.get("p1db_dbm"))
                r["Psat (W)"] = _n(None if p.get("psat_dbm") is None else round(10 ** ((p["psat_dbm"] - 30) / 10), 2))
                r["PAE (%)"] = _n(p.get("pae_pct"))
            r.update({"Guadagno (dB)": _n(p.get("gain_db")), "Formato": _fmt(p.get("format")),
                      "Tecnologia": p.get("tech") or "", "Stato": i18n.tr(p.get("status") or ""),
                      "Prezzo": i18n.tr(lna_market.price(p)), "Negozio": p.get("price_source") or ""})
            if lna and mine:
                r["ΔG/T se sostituisce il tuo (dB)"] = _n(gt.get(p["part"]), "{:+z.2f}")
            r.update({"Nota": p.get("note") or "", "Datasheet": lna_market.link(p)})
            out.append(r)
        from emelab import ui
        st.dataframe(out, hide_index=True, width="stretch",
                     column_config=ui.whole_cells(out, {"Sigla": 1500, "Produttore": 1500, "Formato": 1500, "Tecnologia": 1500, "Prezzo": 1500, "Nota": 1500})[0]
                     | {"Datasheet": _st.column_config.LinkColumn("Datasheet", display_text="📄"),
                                    "Negozio": _st.column_config.LinkColumn(i18n.tr("Negozio"), display_text="🛒")})
        st.caption(i18n.tr("Clic su 📄 per aprire il datasheet nel browser, su 🛒 per la pagina del prezzo. Prezzi per 1 pezzo "
                           "come letti dal distributore nel giorno indicato, IVA e spedizione escluse; vuoto = prezzo non "
                           "pubblicato (su richiesta).") + " " + (i18n.tr(
            "ΔG/T con cielo freddo e le stesse perdite prima dell'LNA; positivo = meglio del tuo. La NF di un chip "
            "nudo non comprende le perdite del montaggio (connettori, transizioni, bond): conta quella misurata.")
            if lna and mine else ""))
        if pa:
            lim_pa, lim_drv = next((a, b) for fm, a, b in lna_market.ROLE_LIMITS if band <= fm)
            st.caption(i18n.tr("Categorie a") + f" {_bl(band)}: " + i18n.tr("stadio finale") + f" Psat ≥ {lim_pa:g} dBm · "
                       + i18n.tr("driver") + f" {lim_drv:g}–{lim_pa:g} dBm · " + i18n.tr("pre-driver") +
                       f" < {lim_drv:g} dBm " + i18n.tr("(le soglie scendono con la frequenza: a 134GHz un finale da "
                                                        "0,3–1 W è già il massimo)."))
        c = st.columns([3, 1], vertical_alignment="bottom")
        i = c[0].selectbox("Copia nella 📚 Libreria Componenti", range(len(rows)), key=f"lm_pick_{band:g}_{kind}",
                           format_func=lambda j: f"{rows[j]['part']} · {rows[j]['maker']} · {i18n.tr(rows[j]['dev_type'])}")
        if c[1].button("➕ Aggiungi alla Libreria Componenti", key="lm_add", width="stretch"):
            p = rows[i]
            parts.save(D, part=p["part"], maker=p["maker"], type=_LIB_TYPE[p["dev_type"]], f_lo_ghz=p.get("f_lo_ghz"),
                       f_hi_ghz=p.get("f_hi_ghz"), gain_db=p.get("gain_db"), nf_db=p.get("nf_db"),
                       psat_dbm=p.get("psat_dbm"), tech=p.get("tech"), datasheet=lna_market.link(p),
                       notes=i18n.tr("dalla ricerca di mercato del") + f" {sv.get('date')}")
            st.success(i18n.tr("Aggiunto alla 📚 Libreria Componenti: lo trovi anche nel Catalogo dispositivi delle schede ▷ LNA e ⚡ RF Power."))
    if sv.get("makers"):
        with st.expander("🏭 Produttori"):
            st.markdown("\n".join(f"- **{m['maker']}**: {i18n.tr(m.get('note') or '')}" +
                                  (f" — {m['url']}" if m.get("url") else "") for m in sv["makers"]))


def ideas_box(setup: dict | None):
    """▷ LNA tab: design ideas for the band of the configuration (the market survey is in 🛒 Mercato componenti)."""
    band = float(setup["band_ghz"]) if setup else 10.368
    st.divider()
    with st.expander(i18n.tr("🛠️ Idee di progetto per") + f" {_bl(band)}", expanded=False):
        st.markdown("\n".join("- " + i18n.tr(x) for x in lna_market.ideas(band)))
    st.caption("Chip LNA, SSPA, driver e pre-driver in commercio: scheda 🛒 Mercato componenti.")
    from emelab import literature, ui_literature
    ui_literature.box(band, literature.LNA_TOPICS, key="lit_lna")


def pa_literature(band: float):
    """📚 Letteratura on power amplifiers for the band, under the market chips in ⚡ RF Power."""
    from emelab import literature, ui_literature
    ui_literature.box(band, literature.PA_TOPICS, key="lit_pa")
