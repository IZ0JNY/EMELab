# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📚 Literature: articles, papers and books on LNAs, power amplifiers and EME for the bands 10–134 GHz
(data/literature.json), from IEEE and university repositories and from radio amateurs (QEX, DUBUS, Microwave Update,
station pages).

Rule as in lna_market.py: every entry was read on its page (url kept); title, authors, identifiers (DOI, ISBN, ISSN,
arXiv…) and abstract are copied from that page. When a document has no abstract, ``summary`` holds a short description
of what it covers and the UI says so. Nothing is filled in from memory."""
from __future__ import annotations

import json
from pathlib import Path

PATH = Path(__file__).parent / "data" / "literature.json"
BANDS = (10, 24, 47, 76, 122, 134)          # nominal GHz, as in the entries' "bands"
TOPICS = ("lna", "pa", "eme", "book")
LNA_TOPICS = ("lna", "eme", "book")         # 🔊 LNA tab
PA_TOPICS = ("pa", "eme", "book")           # ⚡ RF Power tab


def load(path: Path | None = None) -> dict:
    try:
        return json.loads((path or PATH).read_text(encoding="utf-8"))
    except Exception:
        return {"date": None, "entries": []}


def nominal(band_ghz: float) -> int:
    """10.368 → 10, 24.048 → 24, 134.928 → 134"""
    return min(BANDS, key=lambda b: abs(b - float(band_ghz)))


def for_band(lit: dict, band_ghz: float, topics=TOPICS) -> list[dict]:
    """entries for the band and topics, newest first (books last)"""
    b = nominal(band_ghz)
    rows = [e for e in lit.get("entries", []) if b in e.get("bands", []) and set(e.get("topics", [])) & set(topics)]
    return sorted(rows, key=lambda e: ("book" in e.get("topics", []), -(e.get("year") or 0), e.get("title", "")))


def ids(e: dict) -> list[tuple[str, str, str | None]]:
    """(label, value, link) of the publication identifiers of an entry"""
    out = []
    if e.get("doi"):
        out.append(("DOI", e["doi"], "https://doi.org/" + e["doi"]))
    if e.get("isbn"):
        out.append(("ISBN", e["isbn"], None))
    if e.get("issn"):
        out.append(("ISSN", e["issn"], None))
    if e.get("arxiv"):
        out.append(("arXiv", e["arxiv"], "https://arxiv.org/abs/" + e["arxiv"]))
    if e.get("other_id"):
        out.append(("ID", e["other_id"], None))
    return out
