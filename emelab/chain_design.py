# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🔧 Progetto catena: the receive and transmit chains of a band built from the devices of the user's catalogue
(📚 Libreria Componenti, EMELab's reference catalogue with the user's corrections, the 🛒 market survey), each stage
with an alternative B, and how much the station gains by putting one device or the other: ΔNF, ΔTsys, ΔG/T, Δpower at
the feed, Δheat and their sum on the own echo. `suggest()` reads the chain together with the measurements (Sun/Moon
noise, pointing corrections at the peak) and the QSO reports and ranks what to improve first, with the expected gain.

A stage is {"id", "name", "role", "a", "b", "va", "vb"}: a/b = device key ("manual" = values typed by hand, b "same"
= no alternative), va/vb = values typed over the device ones ({"_dev": key, field: value}). Values a device does not
give come from DEFAULTS and are «presunto» (orange)."""
from __future__ import annotations

import math
import statistics
import uuid

from . import chain

RX_ROLES = {"switch": "Switch / relè in guida", "lna": "LNA", "cable": "Cavo / guida d'onda", "trv": "Transverter",
            "passive": "Perdita (a mano)"}
TX_ROLES = {"predriver": "Pre-driver", "driver": "Driver", "pa": "Finale (SSPA / PA)", "twt": "TWT",
            "cable": "Cavo / guida d'onda", "switch": "Switch / relè in guida", "passive": "Perdita (a mano)"}
PASSIVE = ("switch", "cable", "passive")
# values asked for each role (key, label)
FIELDS = {"rx": {"lna": ["gain_db", "nf_db"], "trv": ["gain_db", "nf_db"], "switch": ["loss_db"],
                 "cable": ["loss_db_m", "length_m"], "passive": ["loss_db"]},
          "tx": {r: ["gain_db", "psat_dbm", "p1db_dbm", "vdc", "idc_a"] for r in ("predriver", "driver", "pa", "twt")}
          | {"switch": ["loss_db"], "cable": ["loss_db_m", "length_m"], "passive": ["loss_db"]}}
LABELS = {"gain_db": "G (dB)", "nf_db": "NF (dB)", "loss_db": "Perdita (dB)", "loss_db_m": "dB/m", "length_m": "m",
          "psat_dbm": "Psat (dBm)", "p1db_dbm": "P1dB (dBm)", "vdc": "V", "idc_a": "A"}
DEFAULTS = {"lna": {"gain_db": 20.0, "nf_db": 1.0}, "trv": {"gain_db": 15.0, "nf_db": 3.0},
            "switch": {"loss_db": 0.1}, "cable": {"loss_db_m": 1.0, "length_m": 1.0}, "passive": {"loss_db": 0.3},
            "predriver": {"gain_db": 20.0, "psat_dbm": 23.0, "p1db_dbm": 21.0, "vdc": 5.0, "idc_a": 0.3},
            "driver": {"gain_db": 20.0, "psat_dbm": 33.0, "p1db_dbm": 31.0, "vdc": 6.0, "idc_a": 0.8},
            "pa": {"gain_db": 15.0, "psat_dbm": 43.0, "p1db_dbm": 41.0, "vdc": 24.0, "idc_a": 4.0},
            "twt": {"gain_db": 40.0, "psat_dbm": 42.0, "p1db_dbm": None, "vdc": 48.0, "idc_a": 4.0}}
# device kinds of catalog.py / parts.devices() for each role
KIND = {"lna": "LNA", "trv": "TRV", "switch": "SW", "predriver": "PA", "driver": "PA", "pa": "PA", "twt": "TWT"}
MANUAL, SAME = "manual", "same"
ORIGIN_ICON = {"mine": "📚", "edited": "✅", "catalog": "⚠️", "market": "🛒"}
Q65_LIMIT_DB = -24.0                 # reports at or below this are close to what Q65-60 decodes (presunto)


def new_stage(name: str, role: str, a: str = MANUAL, b: str = SAME, va: dict | None = None) -> dict:
    return {"id": uuid.uuid4().hex[:8], "name": name, "role": role, "a": a, "b": b, "va": dict(va or {}), "vb": {}}


def default_chain(setup: dict | None) -> dict:
    """A first chain from the configuration: feed → LNA loss and LNA NF as set there, power at the feed close to it."""
    s = setup or {}
    line = float(s.get("line_loss_db") or 0.2)
    nf = float(s.get("nf_db") or 1.0)
    rx = [new_stage("Relè in guida", "switch", va={"loss_db": line}), new_stage("LNA", "lna", va={"nf_db": nf}),
          new_stage("Cavo al transverter", "cable"), new_stage("Transverter", "trv")]
    tx = [new_stage("Driver", "driver"), new_stage("Finale", "pa"), new_stage("Guida al relè", "cable", va={"length_m": 0.5}),
          new_stage("Relè in guida", "switch", va={"loss_db": line})]
    return {"rx": rx, "tx": tx, "t_ant": None, "p_in": 10.0}


# ------------------------------------------------------------------ devices of a role
def _key(origin: str, part, maker) -> str:
    return f"{origin}:{part}|{maker}"


def _cable_values(ex: dict, row: dict) -> dict:
    return {"loss_db_m": ex.get("loss_db_m"), "loss_f_ghz": ex.get("loss_f_ghz"), "length_m": ex.get("length_m"),
            "loss_db": ex.get("il_db")}


def options(D, band: float, role: str, survey: dict | None = None) -> list[dict]:
    """Devices that can fill a stage on this band: {"key", "label", "origin", "part", "maker", "values", "source"}.
    The user's own devices first (📚, ✅ corrected), then the reference catalogue (⚠️ to confirm), then the market
    survey (🛒, values read on the maker's page, not measured by the user)."""
    from . import catalog, lna_market, parts
    out = []
    if role == "cable":
        for r in parts.all_parts(D, kind="cable"):
            if catalog.in_band({"f_lo": r.get("f_lo_ghz"), "f_hi": r.get("f_hi_ghz")}, band, margin=0.0):
                org = "catalog" if r.get("verified") == 0 else "mine"      # common EME parts added by EMELab: ⚠️ to check
                out.append({"key": _key("mine", r["part"], r["maker"]), "origin": org, "part": r["part"], "maker": r["maker"],
                            "values": _cable_values(parts.extra(r), r), "source": r.get("datasheet")})
    elif role in KIND:
        for d in parts.devices(D, band, KIND[role]):
            v = {k: d.get(k) for k in ("gain_db", "nf_db", "psat_dbm", "p1db_dbm", "vdc", "idc_a")}
            ex = d.get("extra") or {}
            if role == "switch":
                v = {"loss_db": ex.get("il_db")}
            org = d.get("origin", "catalog") if d.get("verified") is not False else "catalog"
            out.append({"key": _key(d.get("origin", "catalog"), d["part"], d["maker"]), "origin": org,
                        "part": d["part"], "maker": d["maker"], "values": v, "source": d.get("source"),
                        "cryo": bool(d.get("cryo_k"))})
        if survey and role in ("lna", "pa", "driver", "predriver"):
            have = {(o["part"] or "").casefold() for o in out}
            for p in survey.get("parts" if role == "lna" else "pa_parts", []):
                if lna_market.in_band(p, band) and (p.get("part") or "").casefold() not in have:
                    out.append({"key": _key("market", p["part"], p["maker"]), "origin": "market", "part": p["part"],
                                "maker": p["maker"], "source": p.get("source"),
                                "values": {k: p.get(k) for k in ("gain_db", "nf_db", "psat_dbm", "p1db_dbm")}})
    order = {"mine": 0, "edited": 1, "catalog": 2, "market": 3}
    out.sort(key=lambda o: (order.get(o["origin"], 9), str(o["part"]).casefold()))
    for o in out:
        o["label"] = f"{ORIGIN_ICON.get(o['origin'], '')} {o['part']} ({o['maker']})" + (" ❄️" if o.get("cryo") else "")
    return out


def values(stage: dict, side: str, opts: dict[str, dict], kind: str) -> tuple[dict, set]:
    """The values of one side ("a" or "b") of a stage, with the set of fields that are «presunto» (not from the device
    and not typed by the user). B "same" = A."""
    key = stage.get(side)
    if side == "b" and key == SAME:
        return values(stage, "a", opts, kind)
    role = stage["role"]
    dev = opts.get(key) or {}
    over = stage.get("v" + side) or {}
    if over.get("_dev", key) != key:            # typed for another device: forgotten
        over = {}
    out, assumed = {}, set()
    market = dev.get("origin") == "market"
    for f in FIELDS[kind][role]:
        if over.get(f) is not None:
            out[f] = over[f]
        elif (dev.get("values") or {}).get(f) is not None:
            out[f] = dev["values"][f]
            if market:
                assumed.add(f)
        else:
            out[f] = DEFAULTS[role].get(f)
            if out[f] is not None:
                assumed.add(f)
    if role == "cable":
        dv = dev.get("values") or {}
        out["loss_f_ghz"] = dv.get("loss_f_ghz")
        if dv.get("loss_db") is not None and dv.get("loss_db_m") is None and over.get("loss_db_m") is None:
            out["loss_db"] = dv["loss_db"]
    return out, assumed


def loss_db(role: str, v: dict, band: float) -> float:
    """Loss of a passive stage at the band; a cable's dB/m measured at another frequency scales as √f (presunto)."""
    if role == "cable":
        if v.get("loss_db") is not None and v.get("loss_db_m") is None:
            return float(v["loss_db"])
        k = float(v.get("loss_db_m") or 0.0)
        if v.get("loss_f_ghz"):
            k *= math.sqrt(band / float(v["loss_f_ghz"]))
        return k * float(v.get("length_m") or 0.0)
    return float(v.get("loss_db") or 0.0)


def to_chain(stage: dict, v: dict, band: float, kind: str) -> dict:
    role = stage["role"]
    if role in PASSIVE:
        return chain.passive(stage["name"], loss_db(role, v, band))
    s = {"name": stage["name"], "gain_db": float(v.get("gain_db") or 0.0), "nf_db": float(v.get("nf_db") or 0.0)}
    if kind == "tx":
        s.update(psat_dbm=v.get("psat_dbm"), p1db_dbm=v.get("p1db_dbm"), vdc=v.get("vdc"), idc_a=v.get("idc_a"),
                 rapp_s=6.0 if role == "twt" else 2.0)
    return s


# ------------------------------------------------------------------ evaluation and comparison
def evaluate(rx: list[dict], tx: list[dict], t_ant: float, p_in: float) -> dict:
    """rx/tx = chain stages (to_chain): RX and TX results, None when a chain is empty."""
    return {"rx": chain.rx_chain(rx, t_ant) if rx else None, "tx": chain.tx_chain(p_in, tx) if tx else None}


def delta(a: dict, b: dict) -> dict:
    """B − A: ΔNF, ΔTsys (K), ΔG/T (dB, same antenna), Δpower at the feed (dB and W), Δheat (W), own echo (dB)."""
    out = {}
    if a.get("rx") and b.get("rx"):
        out.update(d_nf_db=b["rx"]["nf_db"] - a["rx"]["nf_db"], d_tsys_K=b["rx"]["tsys_K"] - a["rx"]["tsys_K"],
                   d_gt_db=10 * math.log10(a["rx"]["tsys_K"] / b["rx"]["tsys_K"]))
    if a.get("tx") and b.get("tx"):
        out.update(d_p_db=b["tx"]["p_out_dbm"] - a["tx"]["p_out_dbm"], d_p_w=b["tx"]["p_out_w"] - a["tx"]["p_out_w"],
                   d_heat_w=b["tx"]["heat_w"] - a["tx"]["heat_w"], d_dc_w=b["tx"]["dc_w"] - a["tx"]["dc_w"])
    out["d_echo_db"] = chain.what_if_echo_db(out.get("d_p_db", 0.0), out.get("d_gt_db", 0.0))
    return out


def single_swaps(rx_a, rx_b, tx_a, tx_b, names_rx, names_tx, t_ant, p_in, changed_rx, changed_tx) -> list[dict]:
    """Each B on its own (all the other stages as A): what that one swap is worth."""
    base = evaluate(rx_a, tx_a, t_ant, p_in)
    out = []
    for i in changed_rx:
        rx = list(rx_a)
        rx[i] = rx_b[i]
        out.append(dict(delta(base, evaluate(rx, tx_a, t_ant, p_in)), chain="RX", stage=names_rx[i], index=i))
    for i in changed_tx:
        tx = list(tx_a)
        tx[i] = tx_b[i]
        out.append(dict(delta(base, evaluate(rx_a, tx, t_ant, p_in)), chain="TX", stage=names_tx[i], index=i))
    out.sort(key=lambda r: -r["d_echo_db"])
    return out


# ------------------------------------------------------------------ suggestions
def _med(xs):
    xs = [x for x in xs if x is not None and x == x]
    return statistics.median(xs) if xs else None


def _num(s):
    try:
        return float(str(s).strip().replace("+", ""))
    except Exception:
        return None


def suggest(D, band: float, setup: dict | None, cfg: dict, opts_rx: list[dict], opts_tx: list[dict],
            rx_vals: list[dict], tx_vals: list[dict], t_ant: float, p_in: float) -> list[dict]:
    """What to improve first, highest expected gain on the own echo first. Each item: {"gain_db" (None when it
    cannot be estimated), "area", "text", "why", "source": "catena" | "mercato" | "misure" | "QSO"}.
    rx_vals/tx_vals = the A values of each stage; opts_* = options() of each stage."""
    from . import analysis
    out = []

    def add(gain, area, text, why, source, **kw):
        """text and why are templates ({name} fields) translated by the tab before .format(**kw)"""
        out.append({"gain_db": gain, "area": area, "tmpl": text, "why_tmpl": why, "kw": kw, "source": source,
                    "text": text.format(**kw), "why": why.format(**kw)})

    rx_st, tx_st = cfg.get("rx", []), cfg.get("tx", [])
    rx_a = [to_chain(s, v, band, "rx") for s, v in zip(rx_st, rx_vals)]
    tx_a = [to_chain(s, v, band, "tx") for s, v in zip(tx_st, tx_vals)]
    base = evaluate(rx_a, tx_a, t_ant, p_in)

    # 1. the best device for every active stage, among the user's own, the catalogue and the market survey
    where = {"mine": "📚 ce l'hai già nel tuo catalogo", "edited": "✅ nel catalogo, valori verificati da te",
             "catalog": "⚠️ catalogo di EMELab, valori da confermare sul datasheet",
             "market": "🛒 nuovo sul mercato (rassegna), valori del produttore"}
    for kind, sts, vals, opts, chn in (("rx", rx_st, rx_vals, opts_rx, rx_a), ("tx", tx_st, tx_vals, opts_tx, tx_a)):
        for i, (s, v0, op) in enumerate(zip(sts, vals, opts)):
            if s["role"] == "passive" or not op:
                continue
            best = None
            need = ("nf_db",) if kind == "rx" and s["role"] in ("lna", "trv") else \
                   ("psat_dbm",) if kind == "tx" and s["role"] not in PASSIVE else ("loss_db", "loss_db_m")
            cur_cryo = any(o.get("cryo") for o in op if o["key"] == s.get("a"))
            for o in op:
                if o.get("cryo") and not cur_cryo:
                    continue                     # a cryogenic LNA (noise at 5 K) is not a swap for a warm one
                if o["key"] == s.get("a") or not any((o["values"] or {}).get(f) is not None for f in need):
                    continue                     # the device in use, or one without the value that matters
                v, _ = values(dict(s, a=o["key"], va={}), "a", {o["key"]: o}, kind)
                # the gain of the old device stays when the new one has none (comparison on the value that matters)
                for f in ("gain_db", "vdc", "idc_a"):
                    if (o["values"] or {}).get(f) is None and f in v0:
                        v[f] = v0[f]
                c = list(chn)
                c[i] = to_chain(s, v, band, kind)
                ev = evaluate(c, tx_a, t_ant, p_in) if kind == "rx" else evaluate(rx_a, c, t_ant, p_in)
                d = delta(base, ev)
                if best is None or d["d_echo_db"] > best[1]["d_echo_db"]:
                    best = (o, d)
            if best and best[1]["d_echo_db"] >= 0.05:
                o, d = best
                cur = next((x["label"] for x in op if x["key"] == s.get("a")), None)
                area = RX_ROLES.get(s["role"]) if kind == "rx" else TX_ROLES.get(s["role"])
                src = "mercato" if o["origin"] == "market" else "catena"
                kw = dict(name=s["name"], new=o["label"], cur=cur or "", tsys=f"{d.get('d_tsys_K', 0):+z.0f}",
                          gt=f"{d.get('d_gt_db', 0):+z.2f}", p=f"{d.get('d_p_db', 0):+z.2f}", w=f"{d.get('d_p_w', 0):+z.0f}",
                          heat=f"{d.get('d_heat_w', 0):+z.0f}")
                if kind == "rx":
                    t = ("«{name}»: {new} al posto di {cur}: Tsys {tsys} K, G/T {gt} dB." if cur else
                         "«{name}»: {new} al posto dei valori a mano: Tsys {tsys} K, G/T {gt} dB.")
                else:
                    t = ("«{name}»: {new} al posto di {cur}: potenza al feed {p} dB ({w} W), calore {heat} W." if cur else
                         "«{name}»: {new} al posto dei valori a mano: potenza al feed {p} dB ({w} W), calore {heat} W.")
                add(d["d_echo_db"], area, t, where[o["origin"]], src, **kw)

    rx = base.get("rx")
    if rx:
        # 2. loss before the first active stage
        first = next((i for i, s in enumerate(rx_st) if s["role"] not in PASSIVE), None)
        if first:
            pre = sum(-c["gain_db"] for c in rx_a[:first])
            if pre >= 0.1:
                ev = evaluate(rx_a[first:], tx_a, t_ant, p_in)
                add(delta(base, ev)["d_gt_db"], "Perdite prima dell'LNA",
                    "Prima dell'LNA ci sono {loss} dB di perdita ({k} K aggiunti): è il primo posto da guardare (LNA "
                    "direttamente sul feed, relè in guida migliore, flange pulite).",
                    "a parità del resto, ogni 0.1 dB prima dell'LNA costa circa 7 K", "catena",
                    loss=f"{pre:.2f}", k=f"{sum(s['added_K'] for s in rx['stages'][:first]):.0f}")
        # 3. stages after the LNA weigh too much: the LNA gain is low
        if first is not None:
            after = sum(s["added_K"] for s in rx["stages"][first + 1:])
            if rx["te_K"] > 0 and after / rx["te_K"] > 0.10:
                c = list(rx_a)
                c[first] = dict(c[first], gain_db=c[first]["gain_db"] + 10)
                add(delta(base, evaluate(c, tx_a, t_ant, p_in))["d_gt_db"], "Guadagno dell'LNA",
                    "Gli stadi dopo l'LNA aggiungono {k} K ({pct} % del rumore): un secondo stadio LNA o 10 dB di "
                    "guadagno in più li renderebbero trascurabili.",
                    "formula di Friis: il rumore di uno stadio pesa diviso il guadagno prima di lui", "catena",
                    k=f"{after:.0f}", pct=f"{100 * after / rx['te_K']:.0f}")
        # 4. the configuration uses other numbers than the chain
        if setup:
            ts_cfg = analysis.tsys_cold(dict(setup, line_t_phys=290.0), 0.0)
            te_cfg = (ts_cfg["line"] + ts_cfg["rx"]) / 10 ** (-float(setup.get("line_loss_db") or 0) / 10)
            if abs(te_cfg - rx["te_K"]) > 15:
                add(None, "Configurazione",
                    "La configurazione «{cfg}» calcola {kc} K di rumore del ricevitore, la catena {kk} K: aggiorna "
                    "perdita feed → LNA e NF nella scheda 🛰️ Configurazioni (o la catena qui).",
                    "le previsioni di Sole, Luna ed eco usano i valori della configurazione", "catena",
                    cfg=setup.get("name", ""), kc=f"{te_cfg:.0f}", kk=f"{rx['te_K']:.0f}")
    tx = base.get("tx")
    if tx:
        # 5. compression of the final stage / drive, loss after it
        act = [(i, r) for i, (s, r) in enumerate(zip(tx_st, tx["stages"])) if s["role"] not in PASSIVE]
        if act:
            i, r = act[-1]
            fin = tx_a[i]
            if r["p1db_margin_db"] is not None and r["p1db_margin_db"] < -2.5:
                add(None, "Pilotaggio del finale",
                    "«{name}» lavora {db} dB oltre il P1dB: in saturazione dura la potenza cresce poco e il calore "
                    "molto; con Q65 va bene la saturazione leggera.", "modello di Rapp", "catena",
                    name=tx_st[i]["name"], db=f"{-r['p1db_margin_db']:.1f}")
            if fin.get("psat_dbm") is not None and fin["psat_dbm"] - r["p_out_dbm"] > 2.0:
                add(fin["psat_dbm"] - r["p_out_dbm"] - 1.0, "Pilotaggio del finale",
                    "«{name}» esce a {p} dBm, {db} dB sotto la Psat: più pilotaggio (o un driver più forte) dà più "
                    "potenza al feed.", "guadagno stimato fino a 1 dB sotto la Psat", "catena",
                    name=tx_st[i]["name"], p=f"{r['p_out_dbm']:.1f}", db=f"{fin['psat_dbm'] - r['p_out_dbm']:.1f}")
        last = act[-1][0] if act else -1
        post = sum(-c["gain_db"] for c in tx_a[last + 1:])
        if post >= 0.5:
            add(post - 0.2, "Perdite dopo il finale",
                "Dal finale al feed si perdono {db} dB ({w} W): finale più vicino al feed, guida invece del cavo.",
                "stima: perdita ridotta a 0.2 dB", "catena",
                db=f"{post:.2f}", w=f"{tx['p_out_w'] * (10 ** (post / 10) - 1):.0f}")

    # 6. measurements: Sun G/T and Moon noise against the model, pointing corrections at the peak
    meas = [m for m in D.measurements(band) if not setup or m.get("setup_id") in (None, setup.get("id"))]
    if setup:
        ev = []
        for m in meas[-30:]:
            if m["kind"] in ("sun", "moon"):
                try:
                    ev.append((m, analysis.evaluate_measurement(m, setup)))
                except Exception:
                    pass
        gt = _med([e.get("gt_delta") for m, e in ev if m["kind"] == "sun"])
        nsun = sum(1 for m, e in ev if m["kind"] == "sun" and e.get("gt_delta") is not None)
        if gt is not None and gt < -0.5:
            tsys = rx["tsys_K"] if rx else None
            add(-gt, "G/T misurato",
                ("Il rumore solare dà un G/T {db} dB sotto l'atteso (circa {k} K in più della catena, se il guadagno è "
                 "giusto): controlla perdite tra feed e LNA, il relè, l'LNA (misura terra/cielo), il fuoco del feed e la "
                 "superficie della parabola.") if tsys else
                ("Il rumore solare dà un G/T {db} dB sotto l'atteso: controlla perdite tra feed e LNA, il relè, l'LNA "
                 "(misura terra/cielo), il fuoco del feed e la superficie della parabola."),
                "mediana di {n} misure di Sole", "misure",
                db=f"{-gt:.1f}", k=f"{tsys * (10 ** (-gt / 10) - 1):.0f}" if tsys else "", n=nsun)
        elif gt is not None and nsun >= 3:
            add(None, "G/T misurato",
                "Il G/T misurato col Sole è in linea con l'atteso ({db} dB): il ricevitore funziona come previsto, i "
                "miglioramenti sono quelli della catena.", "mediana di {n} misure di Sole", "misure",
                db=f"{gt:+z.1f}", n=nsun)
        ym = _med([e.get("y_delta") for m, e in ev if m["kind"] == "moon"])
        ys = _med([e.get("y_delta") for m, e in ev if m["kind"] == "sun"])
        if ym is not None and ys is not None and ym - ys < -1.0:
            add(ys - ym, "Tracking",
                "Sulla Luna perdi {db} dB in più che sul Sole rispetto al modello: è il segno di un inseguimento o di un "
                "puntamento sulla Luna meno preciso (modello di puntamento, correzioni, backlash del rotore).",
                "mediana delle differenze misurato − atteso, Luna contro Sole", "misure", db=f"{ys - ym:.1f}")
        pts = [(m["az_off"], m["el_off"], ((m.get("calc") or {}).get(m["kind"]) or {}).get("el"))
               for m in meas if m.get("az_off") is not None and m.get("el_off") is not None and m["kind"] in ("sun", "moon")]
        if len(pts) >= 3:
            hp = analysis.hpbw_of(setup)
            off = _med([math.hypot(a * math.cos(math.radians(e or 0)), b) for a, b, e in pts[-20:]])
            pb = chain.pointing_budget(hp, {"puntamento": off})
            if -pb["loss_echo_db"] >= 0.2:
                add(-pb["loss_echo_db"], "Tracking",
                    "Le correzioni al picco sono in mediana {off}° ({pct} % del fascio di {hp}°): sulla propria eco "
                    "valgono {db} dB. Aggiorna il modello di puntamento (🎯 Tracking).",
                    "perdita −12·(θ/HPBW)² due volte, {n} misure", "misure",
                    off=f"{off:.2f}", pct=f"{100 * off / hp:.0f}", hp=f"{hp:.2f}", db=f"{-pb['loss_echo_db']:.1f}", n=len(pts))

    # 7. QSO reports: which direction is weaker, how many QSOs are at the limit
    from .stations import band_label
    lab = band_label(band)
    qs = [q for q in D.qsos() if band_label(q.get("band") or "") == lab or
          (q.get("freq_mhz") and abs(q["freq_mhz"] / 1000 - band) < 1)]
    pairs = [(_num(q.get("rst_sent")), _num(q.get("rst_rcvd"))) for q in qs]
    pairs = [(s, r) for s, r in pairs if s is not None and r is not None]
    if len(pairs) >= 3:
        ms, mr = _med([p[0] for p in pairs]), _med([p[1] for p in pairs])
        near = sum(1 for s, r in pairs if min(s, r) <= Q65_LIMIT_DB)
        kw = dict(n=len(pairs), band=lab, ms=f"{ms:.0f}", mr=f"{mr:.0f}")
        if ms - mr <= -2:
            add(None, "Ricezione o trasmissione?",
                "Nei {n} QSO a {band} tu ricevi in mediana {ms} dB e gli altri ricevono te a {mr} dB: la tua ricezione è "
                "la parte più debole, dai la precedenza a LNA, perdite prima dell'LNA e G/T.",
                "presunto: dipende anche dalle stazioni corrispondenti", "QSO", **kw)
        elif ms - mr >= 2:
            add(None, "Ricezione o trasmissione?",
                "Nei {n} QSO a {band} gli altri ti ricevono a {mr} dB e tu li ricevi a {ms} dB: la tua trasmissione è "
                "la parte più debole, dai la precedenza a finale, pilotaggio e perdite dopo il finale.",
                "presunto: dipende anche dalle stazioni corrispondenti", "QSO", **kw)
        if near:
            add(None, "QSO al limite",
                "{near} QSO su {n} a {band} hanno un rapporto a {lim} dB o meno, vicino al limite di decodifica: ogni dB "
                "guadagnato qui sopra li sposta di un dB.", "limite indicativo Q65-60 (presunto)", "QSO",
                near=near, lim=f"{Q65_LIMIT_DB:.0f}", **kw)
    out.sort(key=lambda s: (s["gain_db"] is None, -(s["gain_db"] or 0)))
    return out
