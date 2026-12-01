# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Long-term analysis of the CSV logs written by nanoHam Console, all done here on the PC (no network, no key).

load_csv() reads one or more daily files (also of different days, in any order) into time series; analyze() works
out statistics, trend, spikes, gaps, the PTT (TX/RX) behaviour and the alarms; summary() writes it all as plain text.
"""
from __future__ import annotations

import calendar
import csv
import math
import re
from array import array
from dataclasses import dataclass, field
from pathlib import Path

ON_WORDS = {"ON", "TX", "1", "HIGH", "ACCESO", "ACCESA", "SI", "SÌ", "YES", "TRUE", "APERTO", "ALARM", "ALLARME"}
OFF_WORDS = {"OFF", "RX", "0", "LOW", "SPENTO", "SPENTA", "NO", "FALSE", "CHIUSO", "OK"}
HEAD_RE = re.compile(r"^(.*?)\s*\(([^()]*)\)\s*$")


@dataclass
class Series:
    name: str
    unit: str
    t: array = field(default_factory=lambda: array("d"))
    v: array = field(default_factory=lambda: array("d"))
    texts: dict = field(default_factory=dict)        # logic columns: text → count (e.g. TX / RX)
    raw: list = field(default_factory=list)          # the text cells, in order (NaN in v marks them)
    missing: int = 0                                 # empty cells (no data from the NanoHam)
    logic: bool = False
    on_text: str = ""
    off_text: str = ""


@dataclass
class LogData:
    series: dict[str, Series] = field(default_factory=dict)
    times: array = field(default_factory=lambda: array("d"))   # every row's time (sorted after load)
    alarms: list[tuple[float, str]] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _num(s: str) -> float | None:
    s = s.strip()
    if not s or s == "-----":
        return None
    try:
        return float(s)
    except ValueError:
        try:
            return float(s.replace(",", "."))       # opened and saved again with an Italian Excel
        except ValueError:
            return None


_day_cache: dict[str, float] = {}


def _time(s: str) -> float | None:
    """«2026-12-01 12:34:56» (UTC) → epoch seconds, fast (the day is computed once)."""
    if len(s) < 19 or s[4] != "-" or s[10] not in " T":
        return None
    d = s[:10]
    base = _day_cache.get(d)
    try:
        if base is None:
            base = _day_cache[d] = calendar.timegm((int(d[:4]), int(d[5:7]), int(d[8:10]), 0, 0, 0))
        return base + int(s[11:13]) * 3600 + int(s[14:16]) * 60 + float(s[17:19])
    except ValueError:
        return None


def load_csv(paths, progress=None) -> LogData:
    """Reads the files (each with its own header: channels may differ from day to day). Rows are sorted by time,
    a row present in two files counts once."""
    data = LogData()
    rows: list[tuple[float, list[str], list[str]]] = []
    paths = sorted({str(p) for p in paths})
    for k, p in enumerate(paths):
        try:
            with open(p, newline="", encoding="utf-8-sig") as f:
                rd = csv.reader(f, delimiter=";")
                head = next(rd, None)
                if not head or head[0].strip().upper() != "UTC":
                    data.errors.append(f"{Path(p).name}: non è un log di nanoHam Console")
                    continue
                for r in rd:
                    t = _time(r[0]) if r else None
                    if t is not None:
                        rows.append((t, head, r))
            data.files.append(Path(p).name)
        except (OSError, UnicodeDecodeError, csv.Error) as e:
            data.errors.append(f"{Path(p).name}: {e}")
        if progress:
            progress(k + 1, len(paths))
    rows.sort(key=lambda x: x[0])
    last = None
    for t, head, r in rows:
        if t == last:
            continue
        last = t
        data.times.append(t)
        for j, h in enumerate(head[1:], start=1):
            if h.strip() == "Allarmi":
                if j < len(r) and r[j].strip():
                    data.alarms.append((t, r[j].strip()))
                continue
            m = HEAD_RE.match(h)
            name, unit = (m.group(1), m.group(2)) if m else (h.strip(), "")
            s = data.series.get(h)
            if s is None:
                s = data.series[h] = Series(name, unit)
            cell = r[j].strip() if j < len(r) else ""
            x = _num(cell)
            if x is not None:
                s.t.append(t)
                s.v.append(x)
            elif cell and cell != "-----":
                s.texts[cell] = s.texts.get(cell, 0) + 1
                s.raw.append(cell)
                s.t.append(t)
                s.v.append(math.nan)                 # text: decided below (logic ON / OFF)
            else:
                s.missing += 1
    for s in data.series.values():
        _decide_logic(s)
    return data


def _decide_logic(s: Series):
    """A column of texts (e.g. TX / RX) is a logic state: ON = TX, ON, 1… or else the rarer of the two.
    Its values become 1 (ON) and 0; numbers in a text column (0 / 1) are kept as they are."""
    if not s.texts:
        return
    words = sorted(s.texts, key=lambda w: s.texts[w])
    on = next((w for w in words if w.upper() in ON_WORDS), None)
    if on is None:                                   # never ON in the period (e.g. only «OFF» or «RX»)
        on = "" if len(words) == 1 and words[0].upper() in OFF_WORDS else words[0]
    off = next((w for w in words if w != on), "")
    s.logic, s.on_text, s.off_text = True, on, off
    it = iter(s.raw)
    for i, x in enumerate(s.v):
        if math.isnan(x):
            s.v[i] = 1.0 if next(it) == on else 0.0
        else:
            s.v[i] = 1.0 if x >= 0.5 else 0.0
    s.raw = []


# ---------------------------------------------------------------- statistics
def _mean_std(v) -> tuple[float, float]:
    n = len(v)
    if not n:
        return math.nan, math.nan
    m = sum(v) / n
    return m, math.sqrt(sum((x - m) ** 2 for x in v) / n) if n > 1 else 0.0


def _percentile(sorted_v, q: float) -> float:
    if not sorted_v:
        return math.nan
    i = (len(sorted_v) - 1) * q
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return sorted_v[lo] + (sorted_v[hi] - sorted_v[lo]) * (i - lo)


def _trend(t, v) -> tuple[float, float]:
    """Least squares line: (slope per day, r²)."""
    n = len(v)
    if n < 3:
        return 0.0, 0.0
    mt, mv = sum(t) / n, sum(v) / n
    stt = sum((x - mt) ** 2 for x in t)
    svv = sum((y - mv) ** 2 for y in v)
    if stt <= 0 or svv <= 0:
        return 0.0, 0.0
    stv = sum((x - mt) * (y - mv) for x, y in zip(t, v))
    slope = stv / stt
    return slope * 86400.0, (stv * stv) / (stt * svv)


def _spikes(t, v, limit: int = 5) -> tuple[int, list[tuple[float, float]]]:
    """Isolated jumps: a value far from the mean of its two neighbours (8 × the typical difference)."""
    n = len(v)
    if n < 20:
        return 0, []
    d = [abs(v[i] - (v[i - 1] + v[i + 1]) / 2) for i in range(1, n - 1)]
    sample = sorted(d[:: max(1, len(d) // 20000)])
    mad = sample[len(sample) // 2]
    q90 = sample[int(len(sample) * 0.9)]
    thr = max(8 * 1.4826 * mad, 4 * q90)
    if thr <= 0:
        return 0, []
    m = len(d)                                       # d[k] belongs to v[k + 1]; one hit per jump (local max)
    hits = [(d[k], k + 1) for k in range(m) if d[k] > thr and (k == 0 or d[k] >= d[k - 1])
            and (k == m - 1 or d[k] > d[k + 1])]
    hits.sort(reverse=True)
    return len(hits), [(t[i], v[i]) for _, i in hits[:limit]]


def _gaps(times, min_gap_s: float) -> list[tuple[float, float]]:
    return [(times[i - 1], times[i]) for i in range(1, len(times)) if times[i] - times[i - 1] > min_gap_s]


def _periods(t, on) -> list[tuple[float, float]]:
    """ON periods of a logic series: [(start, end)]."""
    out, start = [], None
    for x, o in zip(t, on):
        if o and start is None:
            start = x
        elif not o and start is not None:
            out.append((start, x))
            start = None
    if start is not None and t:
        out.append((start, t[-1]))
    return out


def analyze(data: LogData) -> dict:
    times = data.times
    res: dict = {"files": list(data.files), "errors": list(data.errors), "rows": len(times), "channels": [],
                 "logic": [], "ptt": None, "alarms": {}, "gaps": [], "start": None, "end": None}
    if not times:
        return res
    res["start"], res["end"] = times[0], times[-1]
    steps = sorted(times[i] - times[i - 1] for i in range(1, len(times), max(1, len(times) // 50000)))
    step = steps[len(steps) // 2] if steps else 1.0
    res["step"] = step
    res["gaps"] = _gaps(times, max(10 * step, 60.0))
    span_days = max(1e-9, (times[-1] - times[0]) / 86400.0)
    for key, s in data.series.items():
        total = len(s.v) + s.missing
        if s.logic:
            on = [1.0 if o else 0.0 for o in s.v]
            per = _periods(s.t, s.v)
            durs = [b - a for a, b in per]
            res["logic"].append({"key": key, "name": s.name, "on_text": s.on_text, "off_text": s.off_text,
                                 "duty": (sum(on) / len(on) * 100) if on else math.nan, "count": len(per),
                                 "mean_on": sum(durs) / len(durs) if durs else 0.0,
                                 "max_on": max(durs) if durs else 0.0,
                                 "missing_pct": s.missing / total * 100 if total else 0.0, "periods": per})
            continue
        v = s.v
        if not len(v):
            res["channels"].append({"key": key, "name": s.name, "unit": s.unit, "n": 0, "missing_pct": 100.0})
            continue
        sv = sorted(v)
        mean, std = _mean_std(v)
        slope, r2 = _trend(s.t, v)
        i_min = min(range(len(v)), key=v.__getitem__)
        i_max = max(range(len(v)), key=v.__getitem__)
        nspk, spk = _spikes(s.t, v)
        daily: dict[str, list[float]] = {}
        for x, y in zip(s.t, v):
            daily.setdefault(_day(x), []).append(y)
        change = slope * span_days
        res["channels"].append({
            "key": key, "name": s.name, "unit": s.unit, "n": len(v), "missing_pct": s.missing / total * 100,
            "min": sv[0], "min_t": s.t[i_min], "max": sv[-1], "max_t": s.t[i_max], "mean": mean, "std": std,
            "p05": _percentile(sv, 0.05), "p95": _percentile(sv, 0.95), "slope_day": slope, "r2": r2,
            "drift": abs(change) > max(0.005 * abs(mean), 1e-9) and r2 > 0.3 and span_days > 0.04,
            "change": change, "constant": sv[0] == sv[-1], "spikes": nspk, "spike_list": spk,
            "daily": {d: sum(x) / len(x) for d, x in sorted(daily.items())}})
    # PTT: the logic column called PTT, or with TX as ON text, or the only one
    ptt = next((l for l in res["logic"] if "PTT" in l["name"].upper()), None) or \
        next((l for l in res["logic"] if l["on_text"].upper() == "TX"), None) or \
        (res["logic"][0] if len(res["logic"]) == 1 else None)
    if ptt and ptt["count"]:
        res["ptt"] = _tx_rx(data, ptt)
    # alarms
    al: dict[str, dict] = {}
    for t, txt in data.alarms:
        for a in txt.split(" | "):
            a = a.strip()
            if a:
                x = al.setdefault(a, {"rows": 0, "first": t, "last": t})
                x["rows"] += 1
                x["last"] = t
    res["alarms"] = dict(sorted(al.items(), key=lambda kv: -kv[1]["rows"]))
    res["alarm_rows"] = len(data.alarms)
    return res


def _tx_rx(data: LogData, ptt: dict) -> dict:
    """Each analog channel during TX and during RX; for temperatures, how much they rise in a transmission."""
    per = ptt["periods"]
    starts = [a for a, _ in per]
    import bisect

    def in_tx(t):
        i = bisect.bisect_right(starts, t) - 1
        return i >= 0 and t < per[i][1]             # the period ends at the first OFF sample
    out = {"name": ptt["name"], "duty": ptt["duty"], "count": ptt["count"], "mean_on": ptt["mean_on"],
           "max_on": ptt["max_on"], "channels": []}
    for key, s in data.series.items():
        if s.logic or not len(s.v):
            continue
        tx = [y for x, y in zip(s.t, s.v) if in_tx(x)]
        rx = [y for x, y in zip(s.t, s.v) if not in_tx(x)]
        row = {"name": s.name, "unit": s.unit, "tx_mean": _mean_std(tx)[0], "rx_mean": _mean_std(rx)[0],
               "tx_max": max(tx) if tx else math.nan, "rx_std": _mean_std(rx)[1]}
        if s.unit.replace("°", "").upper() in ("C", "DEGC"):
            rises = []
            for a, b in per:
                i0 = bisect.bisect_left(s.t, a)
                i1 = bisect.bisect_right(s.t, b) - 1
                if 0 <= i0 < i1 < len(s.v):
                    rises.append(s.v[i1] - s.v[i0])
            row["rise"] = sum(rises) / len(rises) if rises else math.nan
            row["rise_max"] = max(rises) if rises else math.nan
        out["channels"].append(row)
    return out


def _day(t: float) -> str:
    import time as _t
    return _t.strftime("%Y-%m-%d", _t.gmtime(t))


# ---------------------------------------------------------------- text
def _when(t: float) -> str:
    import time as _t
    return _t.strftime("%d/%m/%Y %H:%M", _t.gmtime(t))


def _dur(s: float, en: bool = False) -> str:
    s = int(round(s))
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return f"{d} {'d' if en else 'g'} {h} h"
    if h:
        return f"{h} h {m} min"
    if m:
        return f"{m} min {s % 60} s"
    return f"{s} s"


def _f(x: float, unit: str = "") -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    a = abs(x)
    txt = f"{x:.3f}" if a < 10 else (f"{x:.2f}" if a < 100 else f"{x:.1f}")
    return f"{txt} {unit}".strip()


def summary(res: dict, lang: str = "it") -> str:
    """The analysis as plain text (also good for a .txt or for an e-mail)."""
    en = lang == "en"

    def L(it, e):
        return e if en else it
    out = []
    if not res["rows"]:
        out.append(L("Nessun dato: scegli uno o più file CSV di nanoHam Console.",
                     "No data: choose one or more nanoHam Console CSV files."))
        out += [f"⚠ {e}" for e in res["errors"]]
        return "\n".join(out)
    span = res["end"] - res["start"]
    out.append(L("ANALISI DEI LOG NANOHAM", "NANOHAM LOG ANALYSIS"))
    out.append(L(f"Periodo: dal {_when(res['start'])} al {_when(res['end'])} UTC ({_dur(span)}), "
                 f"{res['rows']} righe da {len(res['files'])} file, una ogni {res['step']:g} s.",
                 f"Period: {_when(res['start'])} to {_when(res['end'])} UTC ({_dur(span, True)}), "
                 f"{res['rows']} rows from {len(res['files'])} files, one every {res['step']:g} s."))
    if res["gaps"]:
        tot = sum(b - a for a, b in res["gaps"])
        big = max(res["gaps"], key=lambda g: g[1] - g[0])
        out.append(L(f"Buchi nei dati: {len(res['gaps'])} (in tutto {_dur(tot)}); il più lungo dal {_when(big[0])} "
                     f"al {_when(big[1])}. Programma chiuso, PC spento o registrazione ferma.",
                     f"Gaps in the data: {len(res['gaps'])} ({_dur(tot, True)} in all); the longest from "
                     f"{_when(big[0])} to {_when(big[1])}. Program closed, PC off or logging stopped."))
    else:
        out.append(L("Nessun buco nei dati.", "No gaps in the data."))
    out += [f"⚠ {e}" for e in res["errors"]]

    notes = []
    out.append("")
    out.append(L("MISURE", "MEASUREMENTS"))
    for c in res["channels"]:
        if not c["n"]:
            out.append(L(f"• {c['name']}: nessun dato in tutto il periodo.", f"• {c['name']}: no data in the period."))
            notes.append(L(f"{c['name']} non ha mai dato valori: sensore scollegato o canale non usato.",
                           f"{c['name']} never gave values: sensor disconnected or channel not used."))
            continue
        u = c["unit"]
        line = L(f"• {c['name']}: media {_f(c['mean'], u)}, da {_f(c['min'], u)} ({_when(c['min_t'])}) "
                 f"a {_f(c['max'], u)} ({_when(c['max_t'])}); il 90% dei valori tra {_f(c['p05'], u)} e "
                 f"{_f(c['p95'], u)}.",
                 f"• {c['name']}: mean {_f(c['mean'], u)}, from {_f(c['min'], u)} ({_when(c['min_t'])}) "
                 f"to {_f(c['max'], u)} ({_when(c['max_t'])}); 90% of values between {_f(c['p05'], u)} and "
                 f"{_f(c['p95'], u)}.")
        if c["missing_pct"] >= 1:
            line += L(f" Senza dati il {c['missing_pct']:.0f}% del tempo.", f" No data {c['missing_pct']:.0f}% of the time.")
        out.append(line)
        if c["constant"] and c["n"] > 60:
            notes.append(L(f"{c['name']} è rimasto fermo a {_f(c['min'], u)} per tutto il periodo: ingresso "
                           f"scollegato o sensore guasto?",
                           f"{c['name']} stayed at {_f(c['min'], u)} for the whole period: input disconnected or "
                           f"faulty sensor?"))
        if c["drift"]:
            verso = L("sale", "rises") if c["change"] > 0 else L("scende", "falls")
            notes.append(L(f"{c['name']} {verso} lentamente: {_f(c['slope_day'], u)} al giorno "
                           f"({_f(c['change'], u)} in tutto il periodo).",
                           f"{c['name']} slowly {verso}: {_f(c['slope_day'], u)} per day "
                           f"({_f(c['change'], u)} over the period)."))
        if c["spikes"]:
            t, v = c["spike_list"][0]
            notes.append(L(f"{c['name']}: {c['spikes']} salti improvvisi (il più grande {_f(v, u)} il {_when(t)}). "
                           f"Disturbo RF, contatto incerto o un evento vero.",
                           f"{c['name']}: {c['spikes']} sudden jumps (the largest {_f(v, u)} on {_when(t)}). "
                           f"RF pickup, a loose contact or a real event."))
        if len(c["daily"]) > 1:
            d = list(c["daily"].items())
            out.append("    " + L("media per giorno: ", "daily mean: ") +
                       ", ".join(f"{k[8:10]}/{k[5:7]} {_f(x, u)}" for k, x in d[-14:]))
    if res["logic"]:
        out.append("")
        out.append(L("STATI", "STATES"))
        for l in res["logic"]:
            if not l["count"]:
                out.append(L(f"• {l['name']}: sempre {l['off_text'] or '—'}.", f"• {l['name']}: always {l['off_text'] or '—'}."))
                continue
            out.append(L(f"• {l['name']}: {l['on_text']} per il {l['duty']:.1f}% del tempo, {l['count']} volte; "
                         f"durata media {_dur(l['mean_on'])}, la più lunga {_dur(l['max_on'])}.",
                         f"• {l['name']}: {l['on_text']} {l['duty']:.1f}% of the time, {l['count']} times; "
                         f"mean length {_dur(l['mean_on'], True)}, longest {_dur(l['max_on'], True)}."))
    p = res["ptt"]
    if p:
        out.append("")
        out.append(L(f"TRASMISSIONE ({p['name']})", f"TRANSMISSION ({p['name']})"))
        out.append(L(f"{p['count']} trasmissioni, in TX il {p['duty']:.1f}% del tempo, una TX dura in media "
                     f"{_dur(p['mean_on'])} (la più lunga {_dur(p['max_on'])}).",
                     f"{p['count']} transmissions, TX {p['duty']:.1f}% of the time, a TX lasts "
                     f"{_dur(p['mean_on'], True)} on average (longest {_dur(p['max_on'], True)})."))
        for c in p["channels"]:
            u = c["unit"]
            if math.isnan(c["tx_mean"]) or math.isnan(c["rx_mean"]):
                continue
            line = L(f"• {c['name']}: in TX {_f(c['tx_mean'], u)} (max {_f(c['tx_max'], u)}), in RX "
                     f"{_f(c['rx_mean'], u)}.",
                     f"• {c['name']}: TX {_f(c['tx_mean'], u)} (max {_f(c['tx_max'], u)}), RX {_f(c['rx_mean'], u)}.")
            if "rise" in c and not math.isnan(c["rise"]):
                line += L(f" In ogni TX sale in media di {_f(c['rise'], u)} (al massimo {_f(c['rise_max'], u)}).",
                          f" Each TX it rises {_f(c['rise'], u)} on average (at most {_f(c['rise_max'], u)}).")
            out.append(line)
            diff = c["tx_mean"] - c["rx_mean"]
            if c.get("rx_std") and abs(diff) > 3 * c["rx_std"] and abs(diff) > 1e-6:
                notes.append(L(f"{c['name']} cambia con la trasmissione: {_f(diff, u)} in TX rispetto a RX.",
                               f"{c['name']} follows the transmission: {_f(diff, u)} in TX compared to RX."))
    out.append("")
    out.append(L("ALLARMI", "ALARMS"))
    if res["alarms"]:
        step = res.get("step", 1.0)
        for a, x in list(res["alarms"].items())[:10]:
            out.append(L(f"• {a}: circa {_dur(x['rows'] * step)} in tutto, dal {_when(x['first'])} al {_when(x['last'])}.",
                         f"• {a}: about {_dur(x['rows'] * step, True)} in all, from {_when(x['first'])} to "
                         f"{_when(x['last'])}."))
    else:
        out.append(L("Nessun allarme registrato.", "No alarm logged."))
    out.append("")
    out.append(L("DA GUARDARE", "WORTH A LOOK"))
    out += [f"• {n}" for n in notes] or [L("Niente di strano: valori stabili, nessun salto né deriva.",
                                            "Nothing unusual: steady values, no jumps or drift.")]
    return "\n".join(out)
