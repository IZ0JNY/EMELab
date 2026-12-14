# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Catalogue of devices used by microwave EME stations at 10, 24 and 47 GHz (power amplifiers, LNAs, waveguide
switches, transverters, tubes) and the tools to complete it from the manufacturers' datasheets.

Rule: a number is written here only when it comes from a datasheet or from the station page that uses the
device; everything else is left empty (None) and EMELab asks the user to read it from the datasheet. Entries
marked check=True carry typical values to be confirmed on the current datasheet at the actual frequency.
The user's own devices are added to the local parts library (parts.py) and stay on this PC."""
from __future__ import annotations

import re
import urllib.parse

TYPES = {"PA": "Amplificatore di potenza (SSPA / MMIC)", "TWT": "Tubo a onda progressiva", "LNA": "LNA",
         "SW": "Commutatore in guida / relè coassiale", "TRV": "Transverter"}
TJ_MAX = {"GaN": 225.0, "GaAs": 150.0, "SiGe": 150.0, "LDMOS": 200.0}    # typical absolute maximum (°C)

DEVICES = [
    # LNA ------------------------------------------------------------------------------------------------------
    dict(part="CGY2260UH/C1", maker="MACOM", type="LNA", f_lo=25.0, f_hi=43.0, gain_db=25.0, nf_db=1.8, tech="GaAs",
         notes="MMIC a 3 stadi, 1.68 × 3.0 mm; NF < 1.8 dB in banda. Usato a 47 GHz (fuori banda nominale) nel DFH47.",
         source="datasheet MACOM / pagina 47 GHz IZ0JNY", check=False),
    dict(part="DFH47GHz", maker="EA5DOM · EB3FRN · EA3HMJ", type="LNA", f_lo=47.0, f_hi=47.2, gain_db=None, nf_db=None,
         tech="GaAs", notes="LNA su CGY2260UH/C1, supporto in alluminio dorato, wire-bonding. Misura NF e guadagno a 47 GHz.",
         source="pagina 47 GHz IZ0JNY", check=False),
    dict(part="LNA 24 GHz WR-42", maker="DU3T", type="LNA", f_lo=24.0, f_hi=24.25, nf_db=1.3, tech="GaAs",
         notes="ingresso in guida WR-42, montaggio al fuoco", source="pagina 24 GHz IZ0JNY", check=False),
    dict(part="XLNA-mk2 10 GHz", maker="DU3T", type="LNA", f_lo=10.0, f_hi=10.5, tech="GaAs",
         notes="alimentazione 9 V da regolatore lineare", source="pagina 10 GHz IZ0JNY", check=False),
    dict(part="HMC751", maker="Analog Devices", type="LNA", f_lo=17.0, f_hi=27.0, gain_db=25.0, nf_db=2.2, tech="GaAs",
         notes="MMIC LNA 17–27 GHz", source="datasheet", check=True),
    dict(part="HMC1040", maker="Analog Devices", type="LNA", f_lo=24.0, f_hi=43.5, gain_db=23.0, nf_db=2.2, tech="GaAs",
         notes="MMIC LNA 24–43.5 GHz", source="datasheet", check=True),
    dict(part="HMC565", maker="Analog Devices", type="LNA", f_lo=6.0, f_hi=20.0, gain_db=21.0, nf_db=2.5, tech="GaAs",
         notes="MMIC LNA 6–20 GHz (secondo stadio a 10 GHz)", source="datasheet", check=True),
    # cryogenic LNA (noise temperature with the amplifier at about 5 K; cryo_k = physical temperature) ------------
    dict(part="LNF-LNC6_20SC", maker="Low Noise Factory", type="LNA", f_lo=6.0, f_hi=20.0, gain_db=32.0, nf_db=0.06,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 6–20 GHz: 3.8 K di rumore raffreddato (dati misurati a 296 K e a 5 K)",
         source="datasheet LNF 2023-03-03", check=True),
    dict(part="LNF-LNC23_42B", maker="Low Noise Factory", type="LNA", f_lo=23.0, f_hi=42.0, gain_db=27.0, nf_db=0.12,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 23–42 GHz: 8.2 K di rumore raffreddato (dati misurati a 296 K e a 5 K)",
         source="datasheet LNF 2023-03-01", check=True),
    dict(part="CLNA-30-0800-1200-5P-ND", maker="Narda-MITEQ", type="LNA", f_lo=8.0, f_hi=12.0, gain_db=30.0, nf_db=0.12,
         tech="InP", cryo_k=4.0, notes="LNA criogenico 8–12 GHz, 8 K tipici (mHEMT/InP fino a 4 K)",
         source="nardamiteq.com, LNA criogenici", check=True),
    # Low Noise Factory cryogenic LNAs listed by Quantum Microwave (12/2026), values from the product pages
    dict(part="LNF-LNC0.3_14B", maker="Low Noise Factory", type="LNA", f_lo=0.3, f_hi=14.0, gain_db=37.0, nf_db=0.05,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 0.3–14 GHz: 3.6 K di rumore tipico raffreddato, RF SMA femmina; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc0-3_14b-1.pdf", check=True),
    dict(part="LNF-LNC0.3_14SA", maker="Low Noise Factory", type="LNA", f_lo=0.3, f_hi=14.0, gain_db=37.0, nf_db=0.05,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 0.3–14 GHz: 3.6 K di rumore tipico raffreddato, RF G3PO maschio, impilabile; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc0-3_14sa-g3po-2.pdf", check=True),
    dict(part="LNF-LNC4_16C", maker="Low Noise Factory", type="LNA", f_lo=4.0, f_hi=16.0, gain_db=36.0, nf_db=0.05,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 4–16 GHz: 3.1 K di rumore tipico raffreddato, RF SMA femmina; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc4_16c-1.pdf", check=True),
    dict(part="LNF-LNC4_16SB", maker="Low Noise Factory", type="LNA", f_lo=4.0, f_hi=16.0, gain_db=36.0, nf_db=0.05,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 4–16 GHz: 3.1 K di rumore tipico raffreddato, RF G3PO maschio, impilabile; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc4_16sb-g3po-1-2.pdf", check=True),
    dict(part="LNF-LNC4_16MG", maker="Low Noise Factory", type="LNA", f_lo=4.0, f_hi=16.0, gain_db=36.0, nf_db=0.05,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 4–16 GHz: 3.1 K di rumore tipico raffreddato, RF GPPO maschio; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2026/10/lnf-lnc4_16mg.pdf", check=True),
    dict(part="LNF-LNC6_20D", maker="Low Noise Factory", type="LNA", f_lo=6.0, f_hi=20.0, gain_db=32.0, nf_db=0.06,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 6–20 GHz: 3.8 K di rumore tipico raffreddato, RF SMA femmina; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc6_20d.pdf", check=True),
    dict(part="LNF-LNC15_29B", maker="Low Noise Factory", type="LNA", f_lo=15.0, f_hi=29.0, gain_db=28.0, nf_db=0.10,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 15–29 GHz: 7 K di rumore tipico raffreddato, RF K (2.92 mm) femmina; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc15_29b-1.pdf", check=True),
    dict(part="LNF-LNC16_28WB", maker="Low Noise Factory", type="LNA", f_lo=16.0, f_hi=28.0, gain_db=28.0, nf_db=0.12,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 16–28 GHz: 8 K di rumore tipico raffreddato, ingresso in guida WR-42, uscita K (2.92 mm); temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc16_28wb-1.pdf", check=True),
    dict(part="LNF-LNC19_34WA", maker="Low Noise Factory", type="LNA", f_lo=19.0, f_hi=34.0, gain_db=28.0, nf_db=0.15,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 19–34 GHz: 10.5 K di rumore tipico raffreddato, RF in guida WR-34; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2022/02/lnf-lnc19_34wa.pdf", check=True),
    dict(part="LNF-LNC23_42WB", maker="Low Noise Factory", type="LNA", f_lo=23.0, f_hi=42.0, gain_db=28.0, nf_db=0.11,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 23–42 GHz: 7.5 K di rumore tipico raffreddato, RF in guida WR-28; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc23_42wb.pdf", check=True),
    dict(part="LNF-LNC28_52WB", maker="Low Noise Factory", type="LNA", f_lo=28.0, f_hi=52.0, gain_db=36.0, nf_db=0.15,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 28–52 GHz: 10.5 K di rumore tipico raffreddato, RF in guida WR-22; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc28_52wb-2.pdf", check=True),
    dict(part="LNF-LNC45_77WA", maker="Low Noise Factory", type="LNA", f_lo=45.0, f_hi=77.0, gain_db=33.0, nf_db=0.19,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 45–77 GHz: 13 K di rumore tipico raffreddato, RF in guida WR-15; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2022/11/lnf-lnc45_77wa.pdf", check=True),
    dict(part="LNF-LNC65_115WB", maker="Low Noise Factory", type="LNA", f_lo=65.0, f_hi=115.0, gain_db=23.0, nf_db=0.35,
         tech="InP", cryo_k=5.0, notes="LNA criogenico 65–115 GHz: 24 K di rumore tipico raffreddato, RF in guida WR-10; temperatura fisica 5 K presunta",
         source="https://quantummicrowave.com/wp-content/uploads/2016/10/lnf-lnc65_115wb-1.pdf", check=True),
    # other cryogenic LNAs (Narda-MITEQ, Cosmic Microwave Technology, Celestia TTI), values from the makers' pages (12/2026)
    dict(part="CLNA-30-0400-1200-5P-ND", maker="Narda-MITEQ", type="LNA", f_lo=4.0, f_hi=12.0, gain_db=30.0, nf_db=0.089,
         cryo_k=4.0, notes="LNA criogenico 4–12 GHz: 6 K di rumore raffreddato, guadagno minimo 30 dB; temperatura fisica 4 K presunta",
         source="https://www.nardamiteq.com/docs/CLNA-30-0400-1200-5P-ND.PDF", check=True),
    dict(part="CITCRYO1-12D", maker="Cosmic Microwave Technology", type="LNA", f_lo=1.0, f_hi=12.0, gain_db=32.0, nf_db=0.118,
         cryo_k=20.0, notes="LNA criogenico 1–12 GHz: 8 K di rumore raffreddato, utilizzabile fino a 14 GHz, RF SMA femmina; rumore specificato a 20 K fisici",
         source="https://www.cosmicmicrowavetechnology.com/_files/ugd/aaf7b4_977e41f586ac4897b91c04b4f1b58637.pdf", check=True),
    dict(part="CITCRYO1-18", maker="Cosmic Microwave Technology", type="LNA", f_lo=1.0, f_hi=18.0, gain_db=35.0, nf_db=0.118,
         cryo_k=20.0, notes="LNA criogenico 1–18 GHz: 8 K di rumore raffreddato, utilizzabile fino a 22 GHz, RF SMA femmina; rumore specificato a 20 K fisici",
         source="https://www.cosmicmicrowavetechnology.com/_files/ugd/aaf7b4_d510c8e7718340499151cfa385e2af7b.pdf", check=True),
    dict(part="CITCRYO4-12B", maker="Cosmic Microwave Technology", type="LNA", f_lo=4.0, f_hi=12.0, gain_db=35.0, nf_db=0.052,
         cryo_k=12.0, notes="LNA criogenico 4–12 GHz: 3.5 K di rumore raffreddato, utilizzabile fino a 14 GHz, RF SMA femmina; rumore specificato a 12 K fisici",
         source="https://www.cosmicmicrowavetechnology.com/_files/ugd/aaf7b4_2c99541ee1ec4c8f8a25afbd8bcd8894.pdf", check=True),
    dict(part="CITCRYO4-16", maker="Cosmic Microwave Technology", type="LNA", f_lo=4.0, f_hi=16.0, gain_db=38.0, nf_db=0.104,
         cryo_k=20.0, notes="LNA criogenico 4–16 GHz: 7 K di rumore raffreddato, RF SMA femmina; rumore specificato a 20 K fisici",
         source="https://www.cosmicmicrowavetechnology.com/_files/ugd/aaf7b4_22ce4594a23b43b8b8fe5e3d315b7871.pdf", check=True),
    dict(part="CLNA-0412", maker="Celestia TTI", type="LNA", f_lo=4.0, f_hi=12.0, nf_db=0.074,
         cryo_k=15.0, notes="LNA criogenico 4–12 GHz: 5 K di rumore raffreddato, rumore medio in banda; temperatura fisica 15 K presunta",
         source="https://celestia-tti.com/wp-content/uploads/2026/10/CELESTIA-TTI-CLNA-0412.pdf", check=True),
    dict(part="Cryo LNA C-X 4–12 GHz", maker="Celestia TTI", type="LNA", f_lo=4.0, f_hi=12.0, nf_db=0.076,
         cryo_k=15.0, notes="LNA criogenico 4–12 GHz: 5.1 K di rumore raffreddato, rumore medio in banda, datasheet su richiesta; temperatura fisica 15 K presunta",
         source="https://celestia-tti.com/cryogenic-amplifier-lna/cryogenic-amplifier-lna-portfolio/", check=True),
    dict(part="Cryo LNA C-X 2–18 GHz", maker="Celestia TTI", type="LNA", f_lo=2.0, f_hi=18.0, nf_db=0.071,
         cryo_k=15.0, notes="LNA criogenico 2–18 GHz: 4.8 K di rumore raffreddato, rumore medio in banda, datasheet su richiesta; temperatura fisica 15 K presunta",
         source="https://celestia-tti.com/cryogenic-amplifier-lna/cryogenic-amplifier-lna-portfolio/", check=True),
    dict(part="Cryo LNA C-Ka 4–20 GHz", maker="Celestia TTI", type="LNA", f_lo=4.0, f_hi=20.0, nf_db=0.07,
         cryo_k=15.0, notes="LNA criogenico 4–20 GHz: 4.7 K di rumore raffreddato, rumore medio in banda, datasheet in arrivo; temperatura fisica 15 K presunta",
         source="https://celestia-tti.com/cryogenic-amplifier-lna/cryogenic-amplifier-lna-portfolio/", check=True),
    dict(part="Cryo LNA K-Ka 18–32.4 GHz", maker="Celestia TTI", type="LNA", f_lo=18.0, f_hi=32.4, nf_db=0.118,
         cryo_k=15.0, notes="LNA criogenico 18–32.4 GHz: 8 K di rumore raffreddato, rumore medio in banda, datasheet su richiesta; temperatura fisica 15 K presunta",
         source="https://celestia-tti.com/cryogenic-amplifier-lna/cryogenic-amplifier-lna-portfolio/", check=True),
    dict(part="Cryo LNA Q 31–50 GHz", maker="Celestia TTI", type="LNA", f_lo=31.0, f_hi=50.0, nf_db=0.205,
         cryo_k=15.0, notes="LNA criogenico 31–50 GHz: 14 K di rumore raffreddato, rumore medio in banda, datasheet su richiesta; temperatura fisica 15 K presunta",
         source="https://celestia-tti.com/cryogenic-amplifier-lna/cryogenic-amplifier-lna-portfolio/", check=True),
    dict(part="Cryo LNA W 72–116 GHz", maker="Celestia TTI", type="LNA", f_lo=72.0, f_hi=116.0, nf_db=0.441,
         cryo_k=15.0, notes="LNA criogenico 72–116 GHz: 31 K di rumore raffreddato, rumore medio in banda, datasheet su richiesta; temperatura fisica 15 K presunta",
         source="https://celestia-tti.com/cryogenic-amplifier-lna/cryogenic-amplifier-lna-portfolio/", check=True),
    # power ----------------------------------------------------------------------------------------------------
    dict(part="QPA1010", maker="Qorvo", type="PA", f_lo=7.9, f_hi=11.0, psat_dbm=41.8, tech="GaN",
         notes="MMIC GaN su SiC, circa 15 W in banda X; usato a 10 GHz da IZ0JNY", source="datasheet Qorvo", check=True),
    dict(part="QPA1022", maker="Qorvo", type="PA", f_lo=8.5, f_hi=11.0, psat_dbm=36.0, tech="GaN",
         notes="MMIC GaN su SiC, circa 4 W in banda X", source="datasheet", check=True),
    dict(part="SSPA 10 GHz 7 W", maker="IK3GHY (autocostruito)", type="PA", f_lo=10.3, f_hi=10.5, psat_dbm=38.5,
         notes="6 W al feed nel setup 10 GHz di IZ0JNY", source="pagina 10 GHz IZ0JNY", check=False),
    dict(part="RW1136", maker="Siemens", type="TWT", f_lo=24.0, f_hi=24.25, psat_dbm=42.6, vdc=48.0, tech="TWT",
         notes="TWT modificato per 24 GHz; 18.2 W misurati al feed con twist WR-42 diretto (14 W con guida flessibile)",
         source="pagina nuovo setup 24 GHz IZ0JNY", check=False),
    dict(part="YPA47-4653C1", maker="Sichuan YiFeng (YFEN)", type="PA", f_lo=46.0, f_hi=53.0, psat_dbm=41.3, gain_db=18.2,
         vdc=18.0, idc_a=1.4, tech="GaN", lineup={"n": 2, "driver": True},
         notes="die GaN 46–53 GHz, Vd 18 V Id 1.4 A Vg −1.9 V; pae_pct=24, die_mm=2.56x4.80. SSPA 47 GHz di IZ0JNY: "
               "un die pilota due die in parallelo (combinatore a 2 vie), raffreddati ad acqua",
         source="datasheet YFEN (documento «YPA 47GHz 25/50W SSPA» v0.1)", check=False),
    dict(part="SSPA 47 GHz 50 W", maker="OK1DFC (autocostruito)", type="PA", f_lo=47.0, f_hi=47.2, psat_dbm=47.0, tech="GaN",
         notes="raffreddato a liquido, efficienza circa 33 %; 45 W misurati in aprile 2026", source="432 and Above EME News 04/2026",
         check=False),
    # switches -------------------------------------------------------------------------------------------------
    dict(part="45512H-1002", maker="Hughes", type="SW", f_lo=None, f_hi=None,
         notes="commutatore in guida per onde millimetriche (scheda di controllo IZ0JNY)", source="pagina IZ0JNY", check=True),
    dict(part="Commutatore WR-42", maker="DU3T", type="SW", f_lo=18.0, f_hi=26.5, notes="usato a 24 GHz con il TWT",
         source="pagina 24 GHz IZ0JNY", check=False),
    dict(part="Commutatore WR-75", maker="—", type="SW", f_lo=10.0, f_hi=15.0, notes="nel setup 10 GHz su piastra unica",
         source="pagina 10 GHz IZ0JNY", check=False),
    # transverters ---------------------------------------------------------------------------------------------
    dict(part="10G5", maker="Kuhne electronic", type="TRV", f_lo=10.368, f_hi=10.45, source="pagina 10 GHz IZ0JNY", check=True),
    dict(part="47G2", maker="Kuhne electronic", type="TRV", f_lo=47.0, f_hi=47.2, source="pagina 47 GHz IZ0JNY", check=True),
]


def in_band(d: dict, f_ghz: float, margin: float = 0.5) -> bool:
    """a device with no frequency range is shown on every band"""
    lo, hi = d.get("f_lo"), d.get("f_hi")
    if lo is None and hi is None:
        return True
    lo = hi if lo is None else lo
    hi = lo if hi is None else hi
    return lo - margin <= f_ghz <= hi + margin


def for_band(f_ghz: float, kind: str | None = None) -> list[dict]:
    return [d for d in DEVICES if (not kind or d["type"] == kind) and in_band(d, f_ghz)]


def search_links(part: str, maker: str = "") -> dict[str, str]:
    q = urllib.parse.quote_plus
    p = part.strip()
    return {"Datasheet (web)": f"https://duckduckgo.com/?q={q(f'{maker} {p} datasheet pdf'.strip())}",
            "Octopart": f"https://octopart.com/search?q={q(p)}",
            "Mouser": f"https://www.mouser.com/c/?q={q(p)}",
            "Digi-Key": f"https://www.digikey.com/en/products/result?keywords={q(p)}"}


# ------------------------------------------------------------------ reading a datasheet PDF
_NUM = r"(-?\d+(?:[.,]\d+)?)"
PATTERNS = {
    "gain_db": rf"(?:small[- ]signal\s+)?gain[^\n\d-]{{0,40}}{_NUM}\s*dB(?!m)",
    "nf_db": rf"noise\s+figure[^\n\d]{{0,40}}{_NUM}\s*dB",
    "p1db_dbm": rf"(?:P1dB|output\s+power\s+(?:for|at)\s+1\s*dB\s+compression)[^\n\d-]{{0,40}}{_NUM}\s*dBm",
    "psat_dbm": rf"(?:Psat|saturated\s+output\s+power)[^\n\d-]{{0,40}}{_NUM}\s*dBm",
    "vdc": rf"(?:Vdd|Vd|drain\s+(?:supply\s+)?voltage)[^\n\d-]{{0,30}}{_NUM}\s*V\b",
    "idc_a": rf"(?:Idd|Idq|drain\s+current)[^\n\d-]{{0,30}}{_NUM}\s*(mA|A)\b",
    "rth_jc": rf"(?:thermal\s+resistance|R\s*th|θ\s*JC|R\s*θ\s*JC)[^\n\d]{{0,50}}{_NUM}\s*°?\s*C\s*/\s*W",
    "tj_max": rf"(?:junction|channel)\s+temperature[^\n\d]{{0,40}}{_NUM}\s*°?\s*C",
    "pae_pct": rf"(?:PAE|power[- ]added\s+efficiency)[^\n\d]{{0,40}}{_NUM}\s*%",
    "f_range": r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*GHz",
}


_NUMS = rf"((?:-?\d+(?:[.,]\d+)?\s+){{0,2}}-?\d+(?:[.,]\d+)?)"     # 1 to 3 numbers: a value or min / typ / max columns


_MAX_COLUMN = ("nf_db", "idc_a", "rth_jc")     # with two columns these are "typ max", the others "min typ"


def _typ(nums: str, k: str) -> float:
    v = [float(x.replace(",", ".")) for x in nums.split()]
    if len(v) == 3:
        return v[1]
    return v[0] if len(v) == 1 or k in _MAX_COLUMN else v[1]


def read_datasheet(text: str) -> dict:
    """Candidate values found in a datasheet's text, for the user to confirm.

    A value written alone ("Gain 21 dB") is taken as it is; in a table row with min / typ / max columns
    ("Noise Figure 1.8 2.2 2.6 dB") the middle (typical) one is taken when there are three numbers; with two, the
    first for noise figure, current and thermal resistance ("typ max"), the second for the others ("min typ"). The PDF line each value comes from is returned in out["_lines"], so the user can check it."""
    t = re.sub(r"[ \t]+", " ", text)
    out, lines = {}, {}
    for k, rx in PATTERNS.items():
        if k != "f_range":
            rx = rx.replace(_NUM, _NUMS, 1)
        m = re.search(rx, t, re.I)
        if not m:
            continue
        a, b = t.rfind("\n", 0, m.start()) + 1, t.find("\n", m.end())
        lines[k] = t[a:b if b >= 0 else len(t)].strip()[:160]
        if k == "f_range":
            out["f_lo"], out["f_hi"] = float(m.group(1)), float(m.group(2))
        elif k == "idc_a":
            v = _typ(m.group(1), k)
            out[k] = v / 1000 if m.group(2) == "mA" else v
        else:
            out[k] = _typ(m.group(1), k)
    if lines:
        out["_lines"] = lines
    return out


# ------------------------------------------------------------------ heat sink
H_CONV = {"naturale": 7.0, "ventola": 35.0, "ventola forte": 70.0}       # W/(m²·K), effective, finned aluminium


def heatsink(p_out_w: float, pae_pct: float, rth_jc: float, rth_cs: float = 0.2, t_amb_c: float = 35.0,
             tj_target_c: float = 150.0, duty: float = 0.5, p_dc_w: float | None = None) -> dict:
    """Heat-sink sizing for one power device.

    P_diss = P_DC − P_out (P_DC from the PAE if not given). The junction follows the transmit period within
    milliseconds, the heat sink averages over minutes: T_sink = T_amb + duty·P_diss·R_sa and
    T_j = T_sink + P_diss·(R_jc + R_cs). The largest R_sa that keeps T_j ≤ target is the heat sink to buy; the
    finned area is estimated for natural convection and with a fan (effective h, fin efficiency included)."""
    p_dc = p_dc_w if p_dc_w else p_out_w / max(pae_pct / 100, 1e-3)
    pd = max(p_dc - p_out_w, 0.0)
    margin = tj_target_c - t_amb_c - pd * (rth_jc + rth_cs)
    rsa = margin / (duty * pd) if pd > 0 else float("inf")
    area = {k: (1 / (h * rsa) if rsa > 0 and rsa != float("inf") else float("nan")) for k, h in H_CONV.items()}
    return {"p_dc_w": p_dc, "p_diss_w": pd, "rsa_max": rsa, "ok": rsa > 0, "area_m2": area,
            "tj_continuous_c": t_amb_c + pd * (rth_jc + rth_cs + (rsa if rsa > 0 else 0)),
            "t_sink_c": t_amb_c + duty * pd * (rsa if rsa > 0 else 0)}
