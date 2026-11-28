# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""A new component for the library from its datasheet PDF: what EMELab can read in the text (part number, maker,
category, technology, frequency range, gain, NF, P1dB, Psat, supply, insertion loss and isolation of a switch,
helix voltage of a TWT…) and the copy of the PDF kept on this PC, next to the database.

Everything read here is a candidate («presunto»): the user checks it against the datasheet and saves it. Nothing
is sent anywhere; a scanned PDF without text gives nothing and the values are typed by hand."""
from __future__ import annotations

import hashlib
import math
import os
import re
import subprocess
import sys
from pathlib import Path

from . import catalog

# category of the form -> (library type, catalogue type of the tabs that show it, label)
CATEGORIES = {
    "lna": ("lna", "LNA", "LNA"),
    "passive": ("passive", "SW", "Switch in guida / relè coassiale"),
    "cable": ("cable", None, "Cavo coassiale"),
    "waveguide": ("waveguide", None, "Guida d'onda (rigida o flessibile)"),
    "pa": ("pa", "PA", "Power device: finale (PA)"),
    "driver": ("driver", "PA", "Power device: driver"),
    "predriver": ("predriver", "PA", "Power device: pre-driver"),
    "twt": ("twt", "TWT", "TWT (tubo a onda progressiva)"),
    "gan_fet": ("gan_fet", None, "Transistor GaN FET"),
    "gaas_fet": ("gaas_fet", None, "Transistor GaAs FET / HEMT"),
    "mosfet": ("mosfet", None, "MOSFET / LDMOS"),
    "mixer": ("mixer", "TRV", "Transverter / mixer"),
    "connector": ("connector", None, "Connettore / adattatore"),
    "transition": ("transition", None, "Transizione guida–coassiale"),
    "attenuator": ("attenuator", None, "Attenuatore / accoppiatore"),
    "heatsink": ("heatsink", None, "Dissipatore / piastra di raffreddamento"),
    "psu": ("psu", None, "Alimentatore"),
    "isolator": ("isolator", None, "Circolatore / isolatore"),
    "filter": ("filter", None, "Filtro"),
    "other": ("other", None, "Altro"),
}
KIND_DEFAULT = {"LNA": "lna", "SW": "passive", "PA": "pa", "TWT": "twt", "TRV": "mixer"}

# fields of each category: (key, label); keys of the catalogue (f_lo, gain_db…) or of the "extra" JSON
_F = {"f_lo": "Da GHz", "f_hi": "A GHz", "gain_db": "Guadagno (dB)", "nf_db": "NF (dB)", "p1db_dbm": "P1dB (dBm)",
      "psat_dbm": "Psat (dBm)", "vdc": "Tensione (V)", "idc_a": "Corrente (A)", "pae_pct": "PAE (%)",
      "rth_jc": "R giunzione–case (°C/W)", "tj_max": "Tj max (°C)", "il_db": "Perdita d'inserzione (dB)",
      "iso_db": "Isolamento (dB)", "vswr": "VSWR", "coil_v": "Tensione bobina (V)", "p_max_w": "Potenza max (W)",
      "helix_kv": "Tensione d'elica (kV)", "if_mhz": "Media frequenza (MHz)", "loss_db_m": "Perdita (dB/m)",
      "loss_f_ghz": "Perdita misurata a (GHz)", "length_m": "Lunghezza (m)",
      "rth_sa": "R dissipatore–aria (°C/W)", "att_db": "Attenuazione / accoppiamento (dB)", "p_diss_w": "Potenza dissipabile (W)"}
FIELDS = {
    "lna": ["f_lo", "f_hi", "gain_db", "nf_db", "p1db_dbm", "vdc", "idc_a"],
    "passive": ["f_lo", "f_hi", "il_db", "iso_db", "vswr", "p_max_w", "coil_v"],
    "pa": ["f_lo", "f_hi", "gain_db", "p1db_dbm", "psat_dbm", "pae_pct", "vdc", "idc_a", "rth_jc", "tj_max"],
    "twt": ["f_lo", "f_hi", "gain_db", "psat_dbm", "helix_kv", "vdc", "idc_a"],
    "cable": ["f_lo", "f_hi", "loss_db_m", "loss_f_ghz", "length_m", "il_db", "vswr", "p_max_w"],
    "waveguide": ["f_lo", "f_hi", "loss_db_m", "loss_f_ghz", "length_m", "vswr", "p_max_w"],
    "gan_fet": ["f_lo", "f_hi", "gain_db", "nf_db", "p1db_dbm", "psat_dbm", "pae_pct", "vdc", "idc_a", "rth_jc", "tj_max"],
    "mixer": ["f_lo", "f_hi", "gain_db", "nf_db", "psat_dbm", "if_mhz", "vdc", "idc_a"],
    "isolator": ["f_lo", "f_hi", "il_db", "iso_db", "vswr", "p_max_w"],
    "filter": ["f_lo", "f_hi", "il_db", "vswr"],
    "other": ["f_lo", "f_hi", "gain_db", "nf_db", "psat_dbm", "vdc", "idc_a"],
}
FIELDS.update({
    "connector": ["f_hi", "vswr", "il_db", "p_max_w"],
    "transition": ["f_lo", "f_hi", "il_db", "vswr", "p_max_w"],
    "attenuator": ["f_lo", "f_hi", "att_db", "vswr", "p_max_w"],
    "heatsink": ["rth_sa", "p_diss_w"],
    "psu": ["vdc", "idc_a", "p_max_w"],
})
FIELDS["driver"] = FIELDS["predriver"] = FIELDS["pa"]
FIELDS["gaas_fet"] = FIELDS["mosfet"] = FIELDS["gan_fet"]
# text fields of each category (extra JSON): connectors on the two ends, waveguide size
TEXT_LABELS = {"conn_a": "Connettore lato A", "conn_b": "Connettore lato B", "waveguide": "Guida d'onda",
               "size": "Dimensioni (mm)", "cooling": "Raffreddamento"}
TEXT_FIELDS = {"cable": ["conn_a", "conn_b"], "waveguide": ["waveguide", "conn_a", "conn_b"], "passive": ["waveguide", "conn_a", "conn_b"],
               "isolator": ["waveguide", "conn_a", "conn_b"], "filter": ["waveguide", "conn_a", "conn_b"],
               "lna": ["conn_a", "conn_b", "waveguide"], "mixer": ["conn_a", "conn_b"],
               "connector": ["conn_a", "conn_b"], "transition": ["waveguide", "conn_a"],
               "attenuator": ["conn_a", "conn_b", "waveguide"], "heatsink": ["cooling", "size"]}
# for a cable "A GHz" is the highest frequency it can be used at
F_HI_LABEL = {"cable": "Frequenza max (GHz)", "connector": "Frequenza max (GHz)"}
COOLING = ["Passivo", "Ventilato", "Ad acqua", "Peltier"]
CONNECTORS = ["SMA", "3.5 mm", "2.92 mm (K)", "2.4 mm", "1.85 mm (V)", "1.0 mm (W)", "N", "TNC", "BNC", "SMP", "SMPM",
              "Flangia in guida"]
_CONN_RX = [("1.85 mm (V)", r"1[.,]85\s*mm|\bV[- ]connector|\bV\s*\(?male|\bV\s*\(?female"),
            ("1.0 mm (W)", r"1[.,]0\s*mm\s*(?:connector|male|female|\(W)|\bW[- ]connector"),
            ("2.92 mm (K)", r"2[.,]92\s*mm|\bK[- ]connector|\bK\s*\(?(?:male|female)"),
            ("2.4 mm", r"2[.,]4\s*mm"), ("3.5 mm", r"3[.,]5\s*mm"), ("SMPM", r"\bSMPM\b"), ("SMP", r"\bSMP\b"),
            ("SMA", r"\bSMA\b"), ("TNC", r"\bTNC\b"), ("BNC", r"\bBNC\b"),
            ("N", r"\bN[- ](?:type|connector|male|female)|\btype[- ]N\b"),
            ("Flangia in guida", r"\bUG-?\d{3,4}|\bflange\b|\bUBR\s*\d|\bPBR\s*\d|\bCPR-?\d")]
LABELS = _F
# library columns (parts.COLS) of the catalogue keys; everything else goes in "extra"
LIB_COL = {"f_lo": "f_lo_ghz", "f_hi": "f_hi_ghz", "gain_db": "gain_db", "nf_db": "nf_db", "p1db_dbm": "p1db_dbm",
           "psat_dbm": "psat_dbm", "vdc": "vdc", "idc_a": "idc_a"}

MAKERS = {   # name shown -> words that identify it in a datasheet
    "Analog Devices": ["analog devices", "analog.com", "hittite"], "Qorvo": ["qorvo", "triquint", "rfmd"],
    "MACOM": ["macom", "m/a-com"], "Mini-Circuits": ["mini-circuits", "minicircuits"],
    "Low Noise Factory": ["low noise factory", "lownoisefactory"], "Narda-MITEQ": ["narda-miteq", "miteq", "narda"],
    "Wolfspeed": ["wolfspeed", "cree"], "Mitsubishi Electric": ["mitsubishi"], "Sumitomo": ["sumitomo"],
    "Toshiba": ["toshiba"], "NXP": ["nxp"], "Infineon": ["infineon"], "UMS": ["united monolithic", "ums-rf", "ums-gaas"],
    "Marki Microwave": ["marki"], "Custom MMIC": ["custom mmic", "custommmic"], "Northrop Grumman": ["northrop"],
    "OMMIC": ["ommic"], "Microchip": ["microchip", "microsemi"], "Broadcom": ["broadcom", "avago"],
    "Renesas": ["renesas"], "CEL / NEC": ["california eastern", "cel.com"], "Gotmic": ["gotmic"],
    "Filtronic": ["filtronic"], "Keysight": ["keysight", "agilent"], "Teledyne": ["teledyne"],
    "Kuhne electronic": ["kuhne"], "Huber+Suhner": ["huber+suhner", "huber suhner", "sucoflex"],
    "Gore": ["w. l. gore", "gore-flight", "gore microwave"], "Times Microwave": ["times microwave"],
    "Rosenberger": ["rosenberger"], "Amphenol": ["amphenol"], "Junkosha": ["junkosha"], "DB6NT": ["db6nt"], "Thales": ["thales"], "CPI": ["communications & power", "cpii.com"],
    "L3Harris": ["l3harris", "l3 electron"], "Siemens": ["siemens"], "AEG": ["aeg telefunken", "telefunken"],
    "Ducommun": ["ducommun"], "Radiall": ["radiall"], "Dow-Key": ["dow-key", "dowkey"], "Sector Microwave": ["sector microwave"],
    "Transco": ["transco"], "Eravant": ["eravant", "sage millimeter"], "Quinstar": ["quinstar"],
    "Virginia Diodes": ["virginia diodes", "vadiodes"], "Sichuan YiFeng (YFEN)": ["yifeng", "yfen"],
    "HiGaAs": ["higaas"], "AmpliTech": ["amplitech"], "Fairview Microwave": ["fairview"], "Pasternack": ["pasternack"],
    "RFHIC": ["rfhic"], "Ainfo": ["ainfo"], "Herley": ["herley"], "Logus": ["logus"], "Quest Microwave": ["quest microwave"],
    "HXI / Renaissance": ["hxi", "renaissance electronics"], "Diramics": ["diramics"], "Wireless Telecom Group": ["wtg"],
}
_CAT_WORDS = [   # category, regular expression; the first found in the title area wins, then the most frequent
    ("twt", r"travell?ing[- ]wave|\bTWTA?\b|helix"),
    ("waveguide", r"flexible\s+waveguide|rigid\s+waveguide|waveguide\s+(?:section|straight|bend|twist)|twistable"),
    ("cable", r"coaxial\s+cable|semi-?rigid|cable\s+assembl|\bcable\b"),
    ("heatsink", r"heat\s*sink|cold\s*plate|liquid\s+cooling\s+plate"),
    ("psu", r"power\s+supply|\bDC-DC\b|\bAC-DC\b|\bSMPS\b"),
    ("transition", r"waveguide[- ]to[- ]coax|coax(?:ial)?[- ]to[- ]waveguide|waveguide\s+(?:to\s+)?(?:coax\s+)?adapter|\btransition\b"),
    ("attenuator", r"attenuator|directional\s+coupler|\bcoupler\b"),
    ("connector", r"\bconnector\b|\badapter\b|\badaptor\b"),
    ("gan_fet", r"GaN\s+(?:on\s+SiC\s+)?(?:HEMT\s+)?(?:FET|transistor)|GaN\s+HEMT\b(?!\s+MMIC)"),
    ("mosfet", r"\bMOSFET\b|\bLDMOS\b"),
    ("gaas_fet", r"GaAs\s+(?:p?HEMT\s+|MES)?FET\b|\bHJ-?FET\b|(?:p?HEMT|GaAs)[^\n]{0,30}\btransistor"),
    ("passive", r"waveguide\s+switch|coaxial\s+(?:switch|relay)|\brelay\b|transfer\s+switch|\bSPDT\b|\bDPDT\b|\bswitch\b"),
    ("isolator", r"isolator|circulator"),
    ("filter", r"\bfilter\b|diplexer|duplexer"),
    ("mixer", r"transverter|\bmixer\b|up-?converter|down-?converter"),
    ("lna", r"low[- ]noise\s+amplifier|\bLNA\b"),
    ("predriver", r"pre-?driver"),
    ("driver", r"driver\s+amplifier|\bdriver\b"),
    ("pa", r"power\s+amplifier|\bHPA\b|\bSSPA\b|\bPA\b"),
]
_TECH = [("GaN", r"\bGaN\b"), ("InP", r"\bInP\b"), ("SiGe", r"\bSiGe\b"), ("GaAs", r"\bGaAs\b|pHEMT|\bHEMT\b"),
         ("LDMOS", r"\bLDMOS\b"), ("TWT", r"travell?ing[- ]wave")]
_NOT_PART = re.compile(r"^(?:WR|WG|QFN|DFN|SMA|SMT|IP\d|ISO|ROHS|AEC|MIL|JESD|ECCN|EAR|REV|PCB|ESD|RF\d|DC\d|VD|VG|ID|IDD|"
                       r"VDD|VGG|CAGE|HTTP|WWW|PDF|UTC|ITU|ETSI|IEC|EN\d|GHZ|MHZ|DBM|DB\d|TJ|TC|RTH|AN\d|UG\d|EVAL|"
                       r"J\d|P\d|C\d|R\d|L\d|U\d|Q\d|T\d|S\d+$)", re.I)
_PART_RX = re.compile(r"\b[A-Z0-9][A-Z0-9]*(?:[-_/.][A-Z0-9]+)*\b")
_UNIT_END = re.compile(r"\d(?:GHZ|MHZ|KHZ|DBM|DBC|DB|MM|KV|V|W|MW|MA|A|K|C|NS|PS|DEG)$")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _pick(pattern: str, text: str, key: str, nums: bool = True):
    """(value, PDF line) of the first match; with a table row (min typ max) the typical value"""
    rx = pattern.replace("{N}", catalog._NUMS if nums else catalog._NUM)
    m = re.search(rx, text, re.I)
    if not m:
        return None, None
    a, b = text.rfind("\n", 0, m.start()) + 1, text.find("\n", m.end())
    line = text[a:b if b >= 0 else len(text)].strip()[:160]
    try:
        return catalog._typ(m.group(1), key), line
    except Exception:
        return None, None


_EXTRA_PATTERNS = {   # key -> (pattern, unit handling)
    "il_db": r"insertion\s+loss[^\n\d]{0,40}{N}\s*dB",
    "iso_db": r"isolation[^\n\d]{0,40}{N}\s*dB",
    "vswr": r"(?:VSWR|SWR)[^\n\d]{0,30}{N}(?:\s*:\s*1)?",
    "coil_v": r"(?:coil|actuator|operating|switching)\s+voltage[^\n\d-]{0,30}{N}\s*V(?:DC|dc)?\b",
    "p_max_w": r"(?:power\s+handling|max(?:imum|\.)?\s+(?:input\s+|cw\s+)?power|average\s+power|cw\s+power)[^\n\d]{0,40}{N}\s*W\b",
    "helix_kv": r"helix\s+voltage[^\n\d-]{0,30}{N}\s*(kV|V)\b",
    "if_mhz": r"\bIF\b[^\n\d]{0,30}(\d+(?:[.,]\d+)?)\s*MHz",
    "loss_db_m": r"(?:attenuation|insertion\s+loss|cable\s+loss|\bloss)[^\n]{0,40}?{N}\s*dB\s*/\s*(100\s*m|m|100\s*ft|ft|meter|metre)",
    "psat_w": r"(?:saturated\s+(?:output\s+)?power|Psat|output\s+power|power\s+output|rated\s+power|rf\s+output)[^\n\d-]{0,40}{N}\s*W\b",
}
_MAX_FIRST = ("il_db", "vswr")       # with two columns these are "typ max"


def _extras(t: str) -> tuple[dict, dict]:
    out, lines = {}, {}
    for k, rx in _EXTRA_PATTERNS.items():
        r = rx.replace("{N}", catalog._NUMS)
        m = re.search(r, t, re.I)
        if not m:
            continue
        v = [_num(x) for x in m.group(1).split()]
        val = v[1] if len(v) == 3 else v[0] if len(v) == 1 or k in _MAX_FIRST else v[1]
        if k == "helix_kv" and m.lastindex and m.lastindex >= 2 and m.group(2) == "V":
            val = val / 1000
        if k == "loss_db_m":                                   # per metre, at the frequency written on the same line
            unit = re.sub(r"\s+", "", m.group(2).lower())
            val = round(val / {"100m": 100, "ft": 0.3048, "100ft": 30.48}.get(unit, 1), 4)
            fq = re.search(r"(\d+(?:[.,]\d+)?)\s*GHz", t[t.rfind("\n", 0, m.start()) + 1:t.find("\n", m.end())])
            if fq:
                out["loss_f_ghz"] = _num(fq.group(1))
        a, b = t.rfind("\n", 0, m.start()) + 1, t.find("\n", m.end())
        lines[k] = t[a:b if b >= 0 else len(t)].strip()[:160]
        out[k] = val
    return out, lines


def guess_maker(text: str) -> str | None:
    low = text.lower()
    best, n = None, 0
    for name, words in MAKERS.items():
        c = sum(len(re.findall(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low)) for w in words)
        if c > n:
            best, n = name, c
    return best


def guess_part(text: str, filename: str = "") -> str | None:
    """the part number: a code with letters and digits, the one written most often, first if it is also in the
    file name or on the first lines"""
    stem = re.sub(r"\.pdf$", "", Path(filename or "").name, flags=re.I).upper()
    if len(stem) >= 4:                     # the file name written in the text («SUCOFLEX_126E.pdf» → «SUCOFLEX 126E»)
        m = re.search(r"[\s_-]*".join(re.escape(x) for x in re.split(r"[\s_-]+", stem) if x), text, re.I)
        if m and re.search(r"\d", m.group(0)) and len(m.group(0)) <= 30:
            return m.group(0)
    head = text[:600].upper()
    score: dict[str, float] = {}
    for m in _PART_RX.finditer(text.upper()):
        w = m.group(0).strip("-_/.")
        if not (4 <= len(w) <= 30) or _NOT_PART.match(w):
            continue
        letters, digits = sum(ch.isalpha() for ch in w), sum(ch.isdigit() for ch in w)
        if letters < 1 or digits < 2 or _UNIT_END.search(w) or (w[0].isdigit() and letters > digits):
            continue
        score[w] = score.get(w, 0) + 1
    if not score:
        tok = re.findall(r"[A-Z0-9][A-Z0-9_-]{3,}", stem)
        return tok[0] if tok else None
    for w in score:
        if stem and (w in stem or (len(stem) >= 4 and stem in w)):
            score[w] += 50
        if w in head:
            score[w] += 5
    w = max(score, key=lambda k: (score[k], len(k)))
    # the original spelling (lower-case letters of e.g. "XLNA-mk2")
    m = re.search(re.escape(w), text, re.I)
    return m.group(0) if m else w


def guess_category(text: str) -> str | None:
    head = text[:1500]
    first = []
    for cat, rx in _CAT_WORDS:
        m = re.search(rx, head, re.I)
        if m:
            first.append((m.start(), cat))
    if first:
        return min(first)[1]
    counts = {cat: len(re.findall(rx, text, re.I)) for cat, rx in _CAT_WORDS}
    cat = max(counts, key=counts.get)
    return cat if counts[cat] else None


def guess_tech(text: str) -> str | None:
    counts = {k: len(re.findall(rx, text, re.I)) for k, rx in _TECH}
    k = max(counts, key=counts.get)
    return k if counts[k] else None


def title_line(text: str) -> str | None:
    """the line that says what the device is (e.g. «GaAs pHEMT MMIC LOW NOISE AMPLIFIER, 17 - 27 GHz»)"""
    for ln in text[:2500].splitlines():
        s = re.sub(r"\s+", " ", ln).strip()
        if 12 <= len(s) <= 140 and re.search(r"amplifier|switch|relay|isolator|circulator|filter|transverter|mixer|"
                                             r"travell?ing|tube|converter|LNA|cable|assembly|transistor|HEMT|FET\b", s, re.I):
            return s
    return None


def read(text: str, filename: str = "") -> dict:
    """Candidate values of a datasheet: part, maker, category, tech, title and the numbers of every category
    (catalogue keys f_lo, f_hi, gain_db… and the extra keys il_db, iso_db, vswr, helix_kv…). out["_lines"] has
    the PDF line of each number, for the user to check."""
    t = re.sub(r"[ \t]+", " ", text or "")
    out = catalog.read_datasheet(t)
    lines = out.pop("_lines", {})
    if "f_range" in lines:
        lines["f_lo"] = lines["f_hi"] = lines.pop("f_range")
    if "f_lo" not in out:                                        # «DC to 26.5 GHz», «DC - 15 GHz»
        m = re.search(r"\bDC\s*(?:-|–|to)\s*(\d+(?:[.,]\d+)?)\s*GHz", t, re.I)
        if m:
            out["f_lo"], out["f_hi"] = 0.0, _num(m.group(1))
            a, b = t.rfind("\n", 0, m.start()) + 1, t.find("\n", m.end())
            lines["f_lo"] = lines["f_hi"] = t[a:b if b >= 0 else len(t)].strip()[:160]
    ex, exl = _extras(t)
    pw = ex.pop("psat_w", None)
    if pw and pw > 0 and "psat_dbm" not in out:
        out["psat_dbm"] = round(10 * math.log10(pw * 1000), 2)
        lines["psat_dbm"] = exl.pop("psat_w")
    exl.pop("psat_w", None)
    out.update(ex)
    lines.update(exl)
    cat = guess_category(t)
    if cat == "heatsink" and "rth_jc" in out:      # a heat sink's thermal resistance is to the air
        out["rth_sa"] = out.pop("rth_jc")
        lines["rth_sa"] = lines.pop("rth_jc", "")
    if cat == "attenuator":
        m = re.search(r"(?:attenuation|coupling)[^\n\d]{0,30}(\d+(?:[.,]\d+)?)\s*dB", t, re.I)
        if m:
            out["att_db"] = _num(m.group(1))
    wg = re.search(r"\bWR[- ]?(\d{2,3})\b", t)
    if wg:
        out["waveguide"] = f"WR-{wg.group(1)}"
    found = sorted((m.start(), name) for name, rx in _CONN_RX for m in [re.search(rx, t, re.I)] if m)
    names = list(dict.fromkeys(n for _, n in found))
    if names:                                   # the first connector named on both ends unless a second one is written
        out["conn_a"] = names[0]
        out["conn_b"] = names[1] if len(names) > 1 else names[0]
    for k, f in (("part", lambda: guess_part(t, filename)), ("maker", lambda: guess_maker(t)),
                 ("category", lambda: cat), ("tech", lambda: guess_tech(t)), ("title", lambda: title_line(t))):
        v = f()
        if v:
            out[k] = v
    out["_lines"] = lines
    return out


# ------------------------------------------------------------------ the PDF kept on this PC
def folder() -> Path:
    from .settings import config_dir
    p = config_dir() / "datasheets"
    p.mkdir(parents=True, exist_ok=True)
    return p


def store(data: bytes, part: str, maker: str = "") -> str:
    """copy of the datasheet in EMELab's folder (…/EMELab/datasheets): the same file is stored once"""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{maker}_{part}".strip("_ ")).strip("_")[:80] or "datasheet"
    h = hashlib.sha1(data).hexdigest()[:8]
    p = folder() / f"{slug}_{h}.pdf"
    if not p.exists():
        p.write_bytes(data)
    return str(p)


def remove(path: str | None):
    """delete a stored datasheet (only inside EMELab's datasheets folder)"""
    try:
        p = Path(path or "")
        if p.is_file() and p.resolve().parent == folder().resolve():
            p.unlink()
    except Exception:
        pass


def open_file(path: str) -> bool:
    """open the PDF with the PC's PDF reader"""
    if not path or not os.path.isfile(path):
        return False
    try:
        if os.name == "nt":
            os.startfile(path)                                    # noqa: S606 (local file chosen by the user)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        return True
    except Exception:
        return False
