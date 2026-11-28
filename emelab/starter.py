# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The most common components of microwave EME setups at 10, 24, 47, 76 and 134 GHz, to pick into 📚 My Device
Catalogue: rectangular waveguides (standard sizes, recommended TE10 range, attenuation of ideal copper computed from
the dimensions), waveguide-to-coax transitions, coaxial connectors (rated top frequency of the standard), semi-rigid
and flexible cables, plus the SSPAs, LNAs, switches, TWTs and transverters of EMELab's catalogue (catalog.py).

Rule as in catalog.py: no invented numbers. Waveguide attenuation is the textbook formula for copper (a real guide
of brass or aluminium, or with worn flanges, loses more: check=True); cables have no loss here, they vary with the
model: upload the datasheet of yours."""
from __future__ import annotations

import math

from . import catalog

# name, a (inch), b (inch), recommended TE10 range (GHz), band (GHz) where EME stations use it
WAVEGUIDES = [("WR-90", 0.900, 0.400, 8.2, 12.4, 10.368), ("WR-75", 0.750, 0.375, 10.0, 15.0, 10.368),
              ("WR-42", 0.420, 0.170, 18.0, 26.5, 24.048), ("WR-28", 0.280, 0.140, 26.5, 40.0, None),
              ("WR-22", 0.224, 0.112, 33.0, 50.0, 47.088), ("WR-19", 0.188, 0.094, 40.0, 60.0, 47.088),
              ("WR-12", 0.122, 0.061, 60.0, 90.0, 76.032), ("WR-10", 0.100, 0.050, 75.0, 110.0, 76.032),
              ("WR-8", 0.080, 0.040, 90.0, 140.0, 122.25), ("WR-7", 0.075, 0.0375, 110.0, 170.0, 134.928),
              ("WR-6", 0.065, 0.0325, 110.0, 170.0, 134.928)]
SIGMA_CU = 5.8e7                     # S/m, annealed copper


def wg_loss_db_m(a_in: float, b_in: float, f_ghz: float, sigma: float = SIGMA_CU) -> float | None:
    """TE10 attenuation of a rectangular waveguide with smooth walls (dB/m); None below cut-off"""
    a, b, f = a_in * 0.0254, b_in * 0.0254, f_ghz * 1e9
    fc = 299792458.0 / (2 * a)
    if f <= fc:
        return None
    mu0, eta = 4e-7 * math.pi, 376.730313
    rs = math.sqrt(math.pi * f * mu0 / sigma)
    r = (fc / f) ** 2
    alpha = rs / (eta * b * math.sqrt(1 - r)) * (1 + 2 * b / a * r)
    return 8.685889638 * alpha


# connector, rated top frequency of the standard (GHz)
CONNECTORS = [("N", 18.0), ("SMA", 18.0), ("3.5 mm", 26.5), ("2.92 mm (K)", 40.0), ("2.4 mm", 50.0),
              ("1.85 mm (V)", 67.0), ("1.0 mm (W)", 110.0)]
# coax connector that reaches the band, for the transitions
_CONN_FOR = {10.368: "SMA", 24.048: "2.92 mm (K)", 47.088: "2.4 mm", 76.032: "1.0 mm (W)", 122.25: None, 134.928: None}
CABLES = [("Semirigido 0.141\" (UT-141)", "cavo semirigido diametro 3.58 mm: il più usato a 10 GHz"),
          ("Semirigido 0.086\" (UT-085)", "cavo semirigido diametro 2.20 mm: corto, tra moduli a 10 e 24 GHz"),
          ("Semirigido 0.047\" (UT-047)", "cavo semirigido diametro 1.19 mm: pochi centimetri, fino a 47 GHz"),
          ("Cavo flessibile a bassa perdita per microonde", "da misura o per il relè: scegli il modello e carica il datasheet")]
BANDS = [10.368, 24.048, 47.088, 76.032, 122.25, 134.928]


def items(band: float) -> list[dict]:
    """Common components for a band, as rows to copy into the parts library: category (parts_pdf.CATEGORIES key),
    part, maker, library columns (f_lo_ghz…), extra values, notes, source, check."""
    from .parts_pdf import KIND_DEFAULT
    out = []
    for name, a, b, lo, hi, use in WAVEGUIDES:
        if use != band and not lo <= band <= hi:
            continue
        loss = wg_loss_db_m(a, b, band)
        out.append(dict(category="waveguide", part=f"Guida {name}", maker="—", f_lo_ghz=lo, f_hi_ghz=hi,
                        extra={"waveguide": name, "loss_db_m": round(loss, 3) if loss else None, "loss_f_ghz": band},
                        notes=f"{a * 25.4:.3f} × {b * 25.4:.3f} mm; perdita del rame ideale a {band:g} GHz (ottone e "
                              "alluminio perdono di più)", source="dimensioni standard EIA, formula TE10", check=True))
    c = _CONN_FOR.get(band)
    for name, a, b, lo, hi, use in WAVEGUIDES:
        if c and use == band:
            out.append(dict(category="transition", part=f"Transizione {name} ↔ {c}", maker="—", f_lo_ghz=lo, f_hi_ghz=hi,
                            extra={"waveguide": name, "conn_a": c}, notes="perdita e VSWR dal datasheet del modello",
                            source="EMELab: componente comune", check=True))
    for name, fmax in CONNECTORS:
        if fmax >= band:
            out.append(dict(category="connector", part=f"Connettore {name}", maker="—", f_lo_ghz=0.0, f_hi_ghz=fmax,
                            extra={"conn_a": name, "conn_b": name}, notes="frequenza massima dello standard",
                            source="EMELab: componente comune", check=False))
    if band < 50:
        for name, note in CABLES:
            if "0.141" in name and band > 30:
                continue
            out.append(dict(category="cable", part=name, maker="—", f_lo_ghz=None, f_hi_ghz=None, extra={},
                            notes=note + "; perdita al metro dal datasheet del tuo cavo", source="EMELab: componente comune",
                            check=True))
    for d in catalog.DEVICES:
        if catalog.in_band(d, band) and d["type"] in KIND_DEFAULT:
            out.append(dict(category=KIND_DEFAULT[d["type"]], part=d["part"], maker=d["maker"], f_lo_ghz=d.get("f_lo"),
                            f_hi_ghz=d.get("f_hi"), gain_db=d.get("gain_db"), nf_db=d.get("nf_db"),
                            p1db_dbm=d.get("p1db_dbm"), psat_dbm=d.get("psat_dbm"), vdc=d.get("vdc"), idc_a=d.get("idc_a"),
                            tech=d.get("tech"), extra={}, notes=d.get("notes"), source=d.get("source"),
                            check=bool(d.get("check"))))
    return out
