# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📝 End-of-session report (0.1.30): when «■ Termina sessione» is pressed EMELab sums up the EME session — decodes
and SNR per station, QSOs, own echoes, setup in use — and keeps it in the database, so that one session can be compared
with the previous one on the same band: did the change to the chain really gain dB?

Only data EMELab already has: the decodes (WSJT-X listener and ALL.TXT), the QSO log, the echo measurements."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from statistics import mean

SCHEMA = """CREATE TABLE IF NOT EXISTS session_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, start_utc TEXT NOT NULL,
    end_utc TEXT NOT NULL, band TEXT, data TEXT);"""
MIN_MINUTES = 2                     # a session started and ended by mistake is not a report


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure(D):
    D.con.executescript(SCHEMA)


def build(D, start: datetime, end: datetime) -> dict:
    """The report of the session between start and end (UTC datetimes). Pure reading: nothing is written."""
    a, b = _iso(start), _iso(end)
    dec = [dict(r) for r in D.con.execute(
        "SELECT call, snr, band FROM decodes WHERE utc >= ? AND utc <= ? AND band IS NOT NULL AND band != ''", (a, b))]
    per: dict[str, dict] = {}
    for d in dec:
        if not d.get("call") or d.get("snr") is None:
            continue
        p = per.setdefault(d["call"], {"call": d["call"], "snr": [], "bands": set()})
        p["snr"].append(int(d["snr"]))
        p["bands"].add(d["band"])
    stations = sorted(({"call": c, "n": len(p["snr"]), "best": max(p["snr"]), "mean": round(mean(p["snr"]), 1),
                        "bands": sorted(p["bands"])} for c, p in per.items()),
                      key=lambda s: (-s["n"], s["call"]))
    qsos = [dict(r) for r in D.con.execute(
        "SELECT utc, call, band, rst_sent, rst_rcvd FROM qsos WHERE utc >= ? AND utc <= ? ORDER BY utc", (a, b))]
    echo = [r["snr_db"] for r in D.con.execute(
        "SELECT snr_db FROM measurements WHERE kind = 'echo' AND utc >= ? AND utc <= ? AND snr_db IS NOT NULL", (a, b))]
    from emelab.logbook import ADIF_BANDS
    for q in qsos:                                   # the log keeps the ADIF band («3cm»): same keys as the decodes
        q["band"] = ADIF_BANDS.get(q.get("band"), q.get("band"))
    bands = sorted({d["band"] for d in dec if d.get("band")} | {q["band"] for q in qsos if q.get("band")})
    setup = None
    try:
        from emelab import active
        s = active.setup(D)
        if s:
            setup = {"id": s.get("id"), "name": s.get("name"), "band_ghz": s.get("band_ghz")}
    except Exception:
        pass
    snrs = [int(d["snr"]) for d in dec if d.get("snr") is not None]
    return {"start": a, "end": b, "minutes": round((end - start).total_seconds() / 60),
            "bands": bands, "setup": setup, "decodes": len(dec), "calls": len(stations),
            "snr_mean": round(mean(snrs), 1) if snrs else None, "snr_best": max(snrs) if snrs else None,
            "stations": stations, "qsos": [{"utc": q["utc"], "call": q["call"], "band": q["band"]} for q in qsos],
            "echo_n": len(echo), "echo_mean": round(mean(echo), 1) if echo else None,
            "echo_best": round(max(echo), 1) if echo else None}


def save(D, rep: dict) -> int:
    _ensure(D)
    band = rep["bands"][0] if len(rep.get("bands") or []) == 1 else ",".join(rep.get("bands") or [])
    cur = D.con.execute("INSERT INTO session_reports (start_utc, end_utc, band, data) VALUES (?,?,?,?)",
                        (rep["start"], rep["end"], band, json.dumps(rep, default=str)))
    D.con.commit()
    return cur.lastrowid


def reports(D, limit: int = 50) -> list[dict]:
    """The saved reports, newest first, with their id."""
    _ensure(D)
    out = []
    for r in D.con.execute("SELECT id, data FROM session_reports ORDER BY start_utc DESC LIMIT ?", (limit,)):
        d = json.loads(r["data"] or "{}")
        d["id"] = r["id"]
        out.append(d)
    return out


def delete(D, rid: int):
    _ensure(D)
    D.con.execute("DELETE FROM session_reports WHERE id = ?", (rid,))
    D.con.commit()


def previous(reps: list[dict], rep: dict) -> dict | None:
    """The session before this one on the same band(s) with some decodes or echoes (reps newest first)."""
    older = [r for r in reps if r["start"] < rep["start"] and set(r.get("bands") or []) & set(rep.get("bands") or [])
             and (r.get("decodes") or r.get("echo_n"))]
    return older[0] if older else None


def compare(rep: dict, prev: dict | None) -> dict:
    """What changed from the previous session: mean SNR of the stations heard in both, echoes, decodes.
    The common stations make the comparison fair: the same DX heard both times, so the difference is mostly ours
    (chain, pointing, weather), not who happened to be on the air."""
    out = {"prev": prev, "common": [], "d_snr_common": None, "d_echo": None, "d_decodes": None}
    if not prev:
        return out
    old = {s["call"]: s for s in prev.get("stations") or []}
    common = [{"call": s["call"], "now": s["mean"], "before": old[s["call"]]["mean"],
               "delta": round(s["mean"] - old[s["call"]]["mean"], 1)} for s in rep.get("stations") or [] if s["call"] in old]
    out["common"] = sorted(common, key=lambda c: c["call"])
    if common:
        out["d_snr_common"] = round(mean(c["delta"] for c in common), 1)
    if rep.get("echo_mean") is not None and prev.get("echo_mean") is not None:
        out["d_echo"] = round(rep["echo_mean"] - prev["echo_mean"], 1)
    out["d_decodes"] = (rep.get("decodes") or 0) - (prev.get("decodes") or 0)
    return out


def at_stop(start: datetime | None, end: datetime | None = None, D=None) -> int | None:
    """Called by «■ Termina sessione»: build and save the report. Returns its id, None for a session too short."""
    if start is None:
        return None
    end = end or datetime.now(timezone.utc)
    if (end - start).total_seconds() < MIN_MINUTES * 60:
        return None
    if D is None:
        from emelab import db
        D = db.DB()
    return save(D, build(D, start, end))
