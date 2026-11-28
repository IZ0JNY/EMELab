# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""💡 LNA suggestions: a dated market survey of LNA chips (MMIC dies, packaged MMICs, discrete pHEMTs, modules) from
the well-known makers for the EME bands 10–134 GHz (data/lna_market.json, refreshed by a new research run) and
design ideas per band, each part compared with the LNA of the user's configuration for that band.

Rule as in catalog.py: a number is written in the survey only when it was read on the maker's or a distributor's
page (source URL kept); everything else stays empty."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import analysis

PATH = Path(__file__).parent / "data" / "lna_market.json"
OLD_DAYS = 21                       # after this the survey is shown as old (the research runs every week)
BASELINE = "2026-11-26"             # first survey: its parts are not «new»
RAW_URL = "https://raw.githubusercontent.com/IZ0JNY/EMELab/main/emelab/data/lna_market.json"
REFRESH_H = 12                      # the newest survey is downloaded from GitHub at most every 12 hours
IT_PATH = Path(__file__).parent / "data" / "lna_market_it.json"   # Italian of the English texts of the survey
RAW_IT_URL = RAW_URL.replace("lna_market.json", "lna_market_it.json")
TEXT_FIELDS = ("note", "format", "status_detail", "tech")          # texts of a part shown to the user

# design ideas per band (keys as stations.band_label of the band)
IDEAS = {
    10: ["LNA direttamente sul feed (o sul relè in guida WR-90): ogni 0.1 dB di perdita prima dell'LNA vale circa 7 K.",
         "Primo stadio con pHEMT discreto a bassissimo rumore (NF 0.3–0.5 dB) adattato per il minimo rumore, poi un MMIC "
         "per il guadagno: è lo schema dei migliori LNA amatoriali a 10 GHz.",
         "Ingresso in guida con transizione guida–microstriscia a sonda: evita il connettore SMA prima del primo stadio.",
         "Un filtro dopo il primo stadio (non prima) protegge dal TX e dai radar in banda X senza peggiorare la NF."],
    24: ["Ingresso in guida WR-42 con sonda direttamente sul primo stadio: a 24 GHz un SMA e 5 cm di cavo costano 0.3–0.5 dB.",
         "MMIC in die su supporto dorato con wire-bonding corti: il package QFN aggiunge perdita e induttanza a 24 GHz.",
         "Due stadi in cascata con guadagno ≥ 25 dB, così il transverter non pesa sulla NF.",
         "Una cella di Peltier sul primo stadio vale qualche centesimo di dB (vedi ❄️ qui sopra): utile solo dopo aver tolto le perdite."],
    47: ["MMIC in die (ad es. la famiglia 25–43 GHz usata fuori banda o i 37–50 GHz) su supporto dorato, ingresso in guida WR-22.",
         "Wire-bonding il più corto possibile e doppio bond sull'ingresso: a 47 GHz 0.3 mm di filo sono già un'induttanza.",
         "Il rumore del sistema conta più del G/T teorico: un LNA vicino al feed vale più di una parabola più grande."],
    76: ["Modulo in guida WR-12 con MMIC W-band in die: a 76 GHz ogni transizione costa decimi di dB.",
         "Il raffreddamento conta: RW3BP ha raffreddato ad azoto liquido un CGY2190UH arrivando a un LNA di circa 90 K "
         "(432 and Above EME News, novembre 2016).",
         "Controlla la stabilità fuori banda: i MMIC W-band hanno guadagno anche a 40–60 GHz."],
    122: ["Sopra i 100 GHz gli LNA sono MMIC InP o mHEMT in modulo WR-8/WR-6; spesso conviene un mixer a basso rumore "
          "direttamente al feed.",
          "Verifica la NF a 122 GHz, non nella banda nominale: molti moduli D-band peggiorano ai bordi."],
    134: ["A 134 GHz si lavora con moduli WR-6 (D-band) InP o con un mixer subarmonico al feed.",
          "Il vapore acqueo pesa più dell'LNA: Tsys d'inverno e con aria secca (vedi Pianificatore)."],
}


def _read(path: Path) -> dict | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("date") and isinstance(d.get("parts"), list) else None
    except Exception:
        return None


def cache_path() -> Path:
    from .settings import config_dir
    return config_dir() / "lna_market.json"


def load(path: Path | None = None, lang: str | None = None) -> dict:
    """The survey: the one shipped with EMELab or, if newer, the one downloaded from GitHub (see refresh), with its
    texts in the interface language (see localize)."""
    if path is not None:
        return localize(_read(path) or {"date": None, "makers": [], "parts": [], "pa_parts": []}, lang)
    best = _read(PATH)
    try:
        dl = _read(cache_path())
    except Exception:
        dl = None
    if dl and (not best or str(dl["date"]) > str(best["date"])):
        best = dl
    return localize(best or {"date": None, "makers": [], "parts": [], "pa_parts": []}, lang)


def refresh(timeout: float = 8.0, force: bool = False) -> bool:
    """Downloads the newest survey from the main branch on GitHub (the weekly research lands there), so the new
    products show without waiting for a new EMELab version. At most every REFRESH_H hours; silent on any error;
    off with EMELAB_NO_UPDATE_CHECK=1. True when a newer survey was saved."""
    import os
    import time
    from . import settings
    if os.environ.get("EMELAB_NO_UPDATE_CHECK"):
        return False
    st = settings.load_settings()
    if not force and time.time() - float(st.get("market_checked_ts") or 0) < REFRESH_H * 3600:
        return False
    settings.save_settings(market_checked_ts=time.time())
    data = _get_json(RAW_URL, timeout)
    if not (isinstance(data, dict) and data.get("date") and isinstance(data.get("parts"), list)):
        return False
    if str(data["date"]) <= str(load().get("date") or ""):
        return False
    it = _get_json(RAW_IT_URL, timeout)                # Italian of the new English texts
    if isinstance(it, dict):
        _cache_it().write_text(json.dumps(it, ensure_ascii=False, indent=1), encoding="utf-8")
    cache_path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    global _IT
    _IT = None
    return True


def _get_json(url: str, timeout: float):
    import urllib.request
    from . import updates
    req = urllib.request.Request(url, headers={"User-Agent": "EMELab-market-survey"})
    for _, ctx in updates._contexts():
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            continue
    try:
        return updates._powershell_json(url, timeout)
    except Exception:
        return None


def refresh_in_background():
    """refresh() in a thread, once per EMELab start: the app never waits for GitHub."""
    import threading
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=lambda: _safe(refresh), daemon=True, name="emelab-market-refresh").start()


_started = False


def _safe(fn):
    try:
        fn()
    except Exception:
        pass


def link(p: dict) -> str:
    """The datasheet of a part (its product page when the research found no direct datasheet)."""
    return p.get("datasheet") or p.get("source") or ""


def price(p: dict) -> str:
    """price as found by the research: «€ 85 (1 pz, Mouser, 2026-11-28)»; empty when not read on a page"""
    v = p.get("price")
    if v is None:
        return ""
    cur = {"EUR": "€", "USD": "$", "GBP": "£", "CNY": "¥"}.get(str(p.get("price_currency") or "").upper(),
                                                              p.get("price_currency") or "")
    det = ", ".join(str(x) for x in (f"{p.get('price_qty') or 1} pz", p.get("price_seller"), p.get("price_date")) if x)
    num = f"{v:,.0f}" if float(v) == int(v) else f"{v:,.2f}"
    return f"{cur} {num.replace(',', ' ')} ({det})"


def is_new(p: dict, seen: str | None) -> bool:
    """A part is new when the research first found it after the user last looked (or after the first survey)."""
    fs = p.get("first_seen")
    return bool(fs) and str(fs) > str(seen or BASELINE)


def seen_date() -> str:
    from . import settings
    return settings.load_settings().get("market_seen") or BASELINE


def mark_seen(survey: dict | None = None):
    from . import settings
    sv = survey or load()
    days = [str(p.get("first_seen")) for p in sv.get("parts", []) + sv.get("pa_parts", []) if p.get("first_seen")]
    settings.save_settings(market_seen=max(days + [str(sv.get("date") or BASELINE)]))


def new_parts(survey: dict, seen: str | None = None) -> list[dict]:
    """New parts since `seen`, newest first, each with kind 'LNA' or 'SSPA'."""
    seen = seen or BASELINE
    out = [dict(p, kind="LNA") for p in survey.get("parts", []) if is_new(p, seen)] + \
          [dict(p, kind="SSPA") for p in survey.get("pa_parts", []) if is_new(p, seen)]
    out.sort(key=lambda p: (str(p.get("first_seen")), p["kind"], p["part"]), reverse=True)
    return out


_IT: dict | None = None


def it_texts() -> dict:
    """English text of the survey → Italian (data/lna_market_it.json). A new research run adds its new texts here."""
    global _IT
    if _IT is None:
        _IT = {}
        for f in (IT_PATH, _cache_it()):          # the downloaded survey brings the Italian of its new texts
            try:
                _IT.update(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                pass
    return _IT


def _cache_it() -> Path:
    try:
        return cache_path().with_name("lna_market_it.json")
    except Exception:
        return Path("/nonexistent")


def survey_texts(sv: dict) -> set[str]:
    """Every text of the survey that the user reads: general notes, maker notes and the texts of each part."""
    out = {sv.get("notes")} | {m.get("note") for m in sv.get("makers", [])}
    for k in ("parts", "pa_parts"):
        out |= {p.get(f) for p in sv.get(k, []) for f in TEXT_FIELDS}
    return {t for t in out if isinstance(t, str) and t.strip()}


def localize(sv: dict, lang: str | None = None) -> dict:
    """The research writes its notes in English: in Italian they are shown in Italian (it_texts); in English only
    the format, written with Italian words («modulo in guida (WR22)»), goes through the interface translation."""
    from . import i18n
    lang = lang or i18n.get_lang()
    if lang == "it":
        m = it_texts()
        f = lambda t: m.get(t, t) if isinstance(t, str) else t
        fields = TEXT_FIELDS
    else:
        f = lambda t: i18n.tr(t, lang) if isinstance(t, str) else t
        fields = ("format",)
    out = dict(sv)
    if lang == "it":
        if "notes" in sv:
            out["notes"] = f(sv["notes"])
        out["makers"] = [{**m_, "note": f(m_.get("note"))} for m_ in sv.get("makers", [])]
    for k in ("parts", "pa_parts"):
        if k in sv:
            out[k] = [{**p, **{x: f(p[x]) for x in fields if x in p}} for p in sv[k]]
    return out


def age_days(survey: dict, today: date | None = None) -> int | None:
    try:
        return ((today or date.today()) - date.fromisoformat(survey["date"])).days
    except Exception:
        return None


def in_band(p: dict, f_ghz: float, margin: float = 0.5) -> bool:
    lo, hi = p.get("f_lo_ghz"), p.get("f_hi_ghz")
    if lo is None and hi is None:
        return False
    lo = hi if lo is None else lo
    hi = lo if hi is None else hi
    return lo - margin <= f_ghz <= hi + margin


def ideas(f_ghz: float) -> list[str]:
    return IDEAS[min(IDEAS, key=lambda b: abs(b - f_ghz))]


def compare(survey: dict, f_ghz: float, setup: dict | None, t_sky: float = 15.0) -> list[dict]:
    """Parts of the survey for a band, best NF first, with the G/T change if the part replaced the LNA of the
    configuration (its NF taken as the LNA's; feed → LNA loss and antenna unchanged)."""
    rows = [dict(p) for p in survey.get("parts", []) if in_band(p, f_ghz)]
    ts0 = analysis.tsys_cold(setup, t_sky)["sys"] if setup else None
    for p in rows:
        p["d_gt_db"] = None
        if setup and p.get("nf_db") is not None:
            ts = analysis.tsys_cold(dict(setup, nf_db=float(p["nf_db"])), t_sky)["sys"]
            import math
            p["d_gt_db"] = 10 * math.log10(ts0 / ts)
    rows.sort(key=lambda p: (p.get("nf_db") is None, p.get("nf_db") or 0))
    return rows


# ⚡ RF Power: category of a power chip at the band, from its Psat (P1dB + 2 dB when only P1dB is given). The
# thresholds follow the band, because the watts available fall with frequency: what is a final stage at 134 GHz
# (0.3–1 W) is a driver at 10 GHz. «role» in the survey, when present, wins.
ROLE_LIMITS = ((30, 40.0, 30.0), (60, 37.0, 27.0), (100, 27.0, 20.0), (1e9, 24.0, 18.0))   # (f max GHz, PA ≥, driver ≥) dBm
ROLES = {"pa": "Amplificatore di potenza (stadio finale)", "driver": "Driver", "predriver": "Pre-driver"}


def pa_role(p: dict, f_ghz: float) -> str:
    if p.get("role") in ROLES:
        return p["role"]
    ps = p.get("psat_dbm")
    if ps is None and p.get("p1db_dbm") is not None:
        ps = float(p["p1db_dbm"]) + 2.0
    if ps is None:
        return "predriver"
    pa, drv = next((a, b) for fm, a, b in ROLE_LIMITS if f_ghz <= fm)
    return "pa" if ps >= pa else "driver" if ps >= drv else "predriver"


def lna_kind(p: dict) -> str:
    """What an LNA of the survey is: «LNA MMIC (chip nudo)», «LNA MMIC in package», «Modulo LNA», «Transistor»."""
    f = (p.get("format") or "").lower()
    if p.get("f_lo_ghz") is None and p.get("f_hi_ghz") is None:
        return "Transistor a basso rumore (primo stadio)"
    if any(k in f for k in ("modul", "waveguide", "guida", "connector", "wr-", "sma", "2.92", "1.85", "1.0 mm")):
        return "Modulo LNA"
    if "package" in f or "qfn" in f or "smd" in f:
        return "LNA MMIC in package"
    return "LNA MMIC (chip nudo)"

