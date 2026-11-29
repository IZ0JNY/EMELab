# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""📤 LoTW and Club Log (0.1.30): an ADIF file with only the EME QSOs not sent yet, ready for TQSL (LoTW) or the Club
Log upload page, and a mark on the QSOs once sent, so that the next file holds only the new ones.

EMELab does not upload by itself: TQSL signs with the user's certificate and Club Log wants its own login. The file
follows the ADIF rules those services read: Q65 is MODE=MFSK SUBMODE=Q65 (as WSJT-X writes it), PROP_MODE=EME for the
EME awards. In the interface the mode stays «Q65-60D»."""
from __future__ import annotations

from datetime import datetime, timezone

from emelab import logbook

SERVICES = {"lotw": "LoTW (ARRL)", "clublog": "Club Log"}
SCHEMA = """CREATE TABLE IF NOT EXISTS qso_uploads (qso_id INTEGER NOT NULL, service TEXT NOT NULL, utc TEXT NOT NULL,
    PRIMARY KEY (qso_id, service));"""
# ADIF 3: these digital modes are submodes of MFSK
MFSK_SUB = ("Q65", "QRA64", "FT4", "FST4", "JS8")


def adif_mode(mode: str | None, submode: str | None) -> tuple[str | None, str | None]:
    """(MODE, SUBMODE) as LoTW and Club Log want them. «Q65» / «Q65-60D» / MFSK+«60D» → MFSK + Q65."""
    m = (mode or "").strip().upper()
    s = (submode or "").strip().upper()
    for x in MFSK_SUB:
        if m == x or m.startswith(x + "-") or (m == "MFSK" and (s == x or s.startswith(x))):
            return "MFSK", x
    if m == "MFSK" and s[:2] in ("30", "60", "12") and s[-1:] in "ABCDE":
        return "MFSK", "Q65"                        # «60D» alone: only Q65 has these submodes
    return (mode or None), (submode or None)


def _ensure(D):
    D.con.executescript(SCHEMA)


def sent(D, service: str) -> dict[int, str]:
    """QSO id → UTC when it was marked as sent to the service."""
    _ensure(D)
    return {r[0]: r[1] for r in D.con.execute("SELECT qso_id, utc FROM qso_uploads WHERE service = ?", (service,))}


def pending(D, service: str, qsos: list[dict] | None = None) -> list[dict]:
    """The EME QSOs of the log not sent yet to the service, oldest first."""
    qs = D.qsos() if qsos is None else qsos
    done = sent(D, service)
    return [q for q in qs if q.get("id") not in done]


def mark(D, service: str, ids, now: datetime | None = None) -> int:
    _ensure(D)
    t = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    n = 0
    for i in ids:
        n += D.con.execute("INSERT OR IGNORE INTO qso_uploads (qso_id, service, utc) VALUES (?,?,?)",
                           (int(i), service, t)).rowcount
    D.con.commit()
    return n


def last_batch(D, service: str) -> tuple[str, int] | None:
    """(UTC, how many) of the last QSOs marked as sent, to undo a mark made by mistake."""
    _ensure(D)
    r = D.con.execute("SELECT utc, COUNT(*) FROM qso_uploads WHERE service = ? GROUP BY utc ORDER BY utc DESC LIMIT 1",
                      (service,)).fetchone()
    return (r[0], r[1]) if r else None


def undo_last(D, service: str) -> int:
    b = last_batch(D, service)
    if not b:
        return 0
    n = D.con.execute("DELETE FROM qso_uploads WHERE service = ? AND utc = ?", (service, b[0])).rowcount
    D.con.commit()
    return n


def adif(qsos: list[dict], my_call: str, service: str) -> str:
    """ADIF of these QSOs for the service: modes as ADIF wants them, PROP_MODE=EME, no EMELab comments or QSL fields
    (Club Log and LoTW keep their own confirmations)."""
    rows = []
    for q in qsos:
        m, s = adif_mode(q.get("mode"), q.get("submode"))
        rows.append({**q, "mode": m, "submode": s, "comment": None, "qsl_sent": None, "qsl_rcvd": None})
    return logbook.to_adif(rows, my_call, program="EMELab").replace("EMELab ADIF export",
                                                                       f"EMELab ADIF export for {SERVICES[service]}", 1)


def file_name(service: str, n: int, now: datetime | None = None) -> str:
    return f"EMELab-{service}-{(now or datetime.now(timezone.utc)):%Y%m%d-%H%M}-{n}qso.adi"
