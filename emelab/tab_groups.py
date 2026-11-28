# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The main menu on three rows, one per kind of work (Ivan, 28/11/2026: «una per fare EME, una per fare misure, una
per costruire e progettare»). Pure functions: app.py draws the rows, the tests check the grouping."""
from __future__ import annotations

# key, label, tabs of the row in the default order. A tab missing here (e.g. one added later) goes in the last row.
GROUPS = [
    ("eme", "📡 Fare EME", ["wizard", "live", "moon", "skydome", "horizon", "pointing", "camera", "radio", "wsjtx",
                           "gpsdo", "planner", "stations", "log"]),
    ("measure", "📏 Misure e analisi", ["new", "diary", "analysis", "charts", "stats", "q65lab", "nanoham", "prints",
                                       "database", "guide"]),
    ("build", "🔧 Costruire e progettare", ["station", "setups", "lna", "sspa", "power", "catalog", "market",
                                            "design"]),
]
LAST = GROUPS[-1][0]


def group_of(key: str) -> str:
    """Row of a tab."""
    for g, _, keys in GROUPS:
        if key in keys:
            return g
    return LAST


def rows(shown: list[str]) -> list[tuple[str, str, list[str]]]:
    """The menu rows for the tabs shown (in their order); a row with no tab shown is left out."""
    out = []
    for g, label, _ in GROUPS:
        keys = [k for k in shown if group_of(k) == g]
        if keys:
            out.append((g, label, keys))
    return out


def grouped(order: list[str]) -> list[str]:
    """The same tabs, row after row (inside a row the given order is kept): the order of the chooser list."""
    return [k for g, _, _ in GROUPS for k in order if group_of(k) == g]


def move(order: list[str], key: str, delta: int) -> list[str]:
    """Moves a tab one place (delta -1/+1) inside its own row: it swaps with the previous/next tab of the same row."""
    out = list(order)
    if key not in out:
        return out
    g = group_of(key)
    same = [k for k in out if group_of(k) == g]
    i = same.index(key)
    j = i + (1 if delta > 0 else -1)
    if not 0 <= j < len(same):
        return out
    a, b = out.index(key), out.index(same[j])
    out[a], out[b] = out[b], out[a]
    return out
