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
import re
from html import unescape
from pathlib import Path

from emelab import net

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
    return sorted(rows, key=lambda e: (not e.get("mine"), "book" in e.get("topics", []), -(e.get("year") or 0), e.get("title", "")))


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


# ---------------------------------------------------------------- the user's own entries (added from a link)
def mine_path() -> Path:
    from .settings import config_dir
    return config_dir() / "literature_mine.json"


def load_mine() -> list[dict]:
    try:
        return json.loads(mine_path().read_text(encoding="utf-8")).get("entries", [])
    except Exception:
        return []


def _write_mine(rows: list[dict]):
    p = mine_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"entries": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


def save_mine(e: dict) -> dict:
    """add or replace (same id) an entry of the user's own list; returns it as saved"""
    import time
    e = dict(e, mine=True)
    e["id"] = e.get("id") or f"mine-{int(time.time() * 1000)}"
    e["kind"] = e.get("kind") or "mine"
    rows = [r for r in load_mine() if r.get("id") != e["id"]] + [e]
    _write_mine(rows)
    return e


def delete_mine(eid: str):
    _write_mine([r for r in load_mine() if r.get("id") != eid])


def with_mine(lit: dict) -> dict:
    return dict(lit, entries=list(lit.get("entries", [])) + load_mine())


DOI_RX = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>&?#]+)", re.I)


def _clean(s):
    if s is None:
        return None
    s = re.sub(r"<[^>]+>", " ", unescape(str(s)))
    return re.sub(r"\s+", " ", s).strip() or None


def parse_page(html: str, url: str = "") -> dict:
    """title, authors, year, venue, DOI, ISBN, ISSN, arXiv and abstract from the meta tags of an article page
    (Highwire citation_*, Dublin Core, Open Graph), as publishers and repositories write them"""
    meta: dict[str, list[str]] = {}
    for m in re.finditer(r"<meta\b[^>]*>", html, re.I):
        tag = m.group(0)
        k = re.search(r"\b(?:name|property)\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
        v = re.search(r"\bcontent\s*=\s*(\"[^\"]*\"|'[^']*')", tag, re.I)
        if k and v:
            meta.setdefault(k.group(1).strip().lower(), []).append(_clean(v.group(1)[1:-1]) or "")

    def one(*keys):
        for k in keys:
            for v in meta.get(k, []):
                if v:
                    return v
        return None

    t = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    authors = meta.get("citation_author") or meta.get("dc.creator") or meta.get("author") or []
    date = one("citation_publication_date", "citation_date", "citation_online_date", "dc.date", "article:published_time")
    y = re.search(r"(19|20)\d\d", date or "")
    doi = one("citation_doi", "dc.identifier", "prism.doi") or ""
    d = DOI_RX.search(doi) or DOI_RX.search(url or "")
    vol, iss = one("citation_volume"), one("citation_issue")
    fp, lp = one("citation_firstpage"), one("citation_lastpage")
    venue = one("citation_journal_title", "citation_conference_title", "citation_inbook_title", "prism.publicationname",
                "citation_publisher", "dc.publisher", "og:site_name")
    if venue and (vol or iss or fp):
        venue += "".join([f", vol. {vol}" if vol else "", f", no. {iss}" if iss else "",
                          f", pp. {fp}" + (f"–{lp}" if lp else "") if fp else ""])
    arx = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", url or "", re.I)
    return {"title": one("citation_title", "dc.title", "og:title") or _clean(t.group(1) if t else None),
            "authors": ", ".join(a for a in authors if a) or None, "year": int(y.group(0)) if y else None,
            "venue": venue, "doi": d.group(1).rstrip(".") if d else None, "isbn": one("citation_isbn"),
            "issn": one("citation_issn", "prism.issn"), "arxiv": one("citation_arxiv_id") or (arx.group(1) if arx else None),
            "abstract": one("citation_abstract", "dc.description", "description", "og:description"), "url": url or None}


def parse_crossref(js: dict) -> dict:
    """the same fields from a Crossref /works record"""
    m = js.get("message", js)
    parts = ((m.get("issued") or m.get("published") or {}).get("date-parts") or [[None]])[0]
    venue = (m.get("container-title") or [None])[0]
    if venue and (m.get("volume") or m.get("page")):
        venue += (f", vol. {m['volume']}" if m.get("volume") else "") + (f", no. {m['issue']}" if m.get("issue") else "") + \
                 (f", pp. {m['page']}" if m.get("page") else "")
    return {"title": _clean((m.get("title") or [None])[0]),
            "authors": ", ".join(" ".join(x for x in (a.get("given"), a.get("family")) if x) for a in m.get("author", [])) or None,
            "year": parts[0] if parts and parts[0] else None, "venue": venue or m.get("publisher"), "doi": m.get("DOI"),
            "isbn": (m.get("ISBN") or [None])[0], "issn": (m.get("ISSN") or [None])[0], "abstract": _clean(m.get("abstract"))}


def _get(url: str, timeout: float = 20.0, accept: str = "text/html,application/xhtml+xml,*/*") -> bytes:
    import urllib.request
    from .net import _contexts
    err = None
    for _, ctx in _contexts():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (EMELab)", "Accept": accept})
            with net.urlopen(req, timeout=timeout, context=ctx) as r:
                return r.read(3_000_000)
        except Exception as e:
            err = e
    raise err


def from_link(url: str) -> dict:
    """read an article's data from its link (on this PC): page meta tags, then Crossref for a DOI. Fields that cannot be
    read stay empty; a PDF link gives only the link."""
    url = url.strip()
    out: dict = {"url": url}
    errors = []
    try:
        raw = _get(url)
        if not raw.lstrip().startswith(b"%PDF"):
            out.update({k: v for k, v in parse_page(raw.decode("utf-8", "replace"), url).items() if v})
    except Exception as e:
        errors.append(str(e))
    d = out.get("doi") or (DOI_RX.search(url).group(1) if DOI_RX.search(url) else None)
    if d:
        try:
            cr = parse_crossref(json.loads(_get("https://api.crossref.org/works/" + d, accept="application/json")))
            out.update({k: v for k, v in cr.items() if v and (k in ("authors", "venue") or not out.get(k))})
        except Exception as e:
            errors.append(str(e))
    out["errors"] = errors
    return out
