# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Button controls for maps, charts and pictures (Ivan, 18-12-2026: «zoom, avanti dietro … non farlo con la rotella»,
like the −60/−10/Adesso/+10/+60 min row of 🌌 Volta celeste): a time row that steps the moment shown back and
forward, and a zoom row (🔍 − / 🔍 + / ↺) that narrows the view around its centre. Charts that use them get
CONFIG_NO_WHEEL, so the mouse wheel scrolls the page and never zooms."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import streamlit as _st

from emelab import i18n

st = i18n.wrap(_st)
CONFIG_NO_WHEEL = {"scrollZoom": False, "displayModeBar": False}
ZOOM_MAX = 4                     # 2⁴ = 16 ×


def _label(m: int) -> str:
    if abs(m) >= 60 * 24 and m % (60 * 24) == 0:
        return f"{m // (60 * 24):+d} " + i18n.tr("g")
    if abs(m) >= 60 and m % 60 == 0:
        return f"{m // 60:+d} h"
    return f"{m:+d} min"


def _follow(key):
    _st.session_state[key + "_follow"] = True


def _pin(key):
    _st.session_state[key + "_follow"] = False


def _shift(key, minutes):
    S = _st.session_state
    dt = datetime.combine(S[key + "_day"], S[key + "_time"]) + timedelta(minutes=minutes)
    S[key + "_day"], S[key + "_time"], S[key + "_follow"] = dt.date(), dt.time(), False


def time_bar(key: str, box=None, steps=(-60, -10, 10, 60), pick: bool = True) -> datetime:
    """Day and local time with ◀ steps, «Adesso», steps ▶ (minutes). Follows the clock until a button or the
    fields change it; «Adesso» goes back to the clock. Returns the moment in UTC (whole minutes)."""
    S = _st.session_state
    box = box or st
    if S.get(key + "_follow", True) or key + "_day" not in S:
        now_l = datetime.now().astimezone().replace(second=0, microsecond=0, tzinfo=None)
        S[key + "_day"], S[key + "_time"] = now_l.date(), now_l.time()
    if pick:
        cc = box.columns([1.3, 1])
        cc[0].date_input("Giorno", key=key + "_day", format="DD/MM/YYYY", on_change=_pin, args=(key,))
        cc[1].time_input("Ora (locale)", key=key + "_time", step=60, on_change=_pin, args=(key,))
    back = [m for m in steps if m < 0]
    fwd = [m for m in steps if m > 0]
    b = box.columns(len(back) + 1 + len(fwd))
    for col, m in zip(b, back):
        col.button("◀ " + _label(m), key=f"{key}_dt{m}", on_click=_shift, args=(key, m), width="stretch")
    b[len(back)].button("🕒 " + i18n.tr("Adesso"), key=key + "_now", on_click=_follow, args=(key,), width="stretch",
                        type="primary" if not S.get(key + "_follow", True) else "secondary")
    for col, m in zip(b[len(back) + 1:], fwd):
        col.button(_label(m) + " ▶", key=f"{key}_dt{m}", on_click=_shift, args=(key, m), width="stretch")
    loc = datetime.combine(S[key + "_day"], S[key + "_time"]).astimezone()
    return loc.astimezone(timezone.utc).replace(second=0, microsecond=0)


def _zoom(key, d):
    S = _st.session_state
    S[key + "_zoom"] = max(0, min(ZOOM_MAX, int(S.get(key + "_zoom", 0)) + d))


def _reset(key):
    _st.session_state[key + "_zoom"] = 0


def zoom_bar(key: str, box=None) -> int:
    """🔍 − / 🔍 + / ↺ buttons; returns the zoom level (0 = whole view, each step × 2)."""
    S = _st.session_state
    box = box or st
    z = int(S.get(key + "_zoom", 0))
    b = box.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small")
    b.markdown(f"<span style='color:#868e96'>×&nbsp;{2 ** z}</span>", unsafe_allow_html=True, width="content")
    b.button("🔍 −", key=key + "_zout", on_click=_zoom, args=(key, -1), disabled=z <= 0)
    b.button("🔍 +", key=key + "_zin", on_click=_zoom, args=(key, 1), disabled=z >= ZOOM_MAX)
    b.button("↺", key=key + "_zreset", on_click=_reset, args=(key,), disabled=z == 0, help=i18n.tr("vista intera"))
    return z


def zoom_range(lo: float, hi: float, level: int, centre: float | None = None) -> list[float]:
    """The axis range [lo, hi] narrowed 2^level times around centre (default the middle), kept inside [lo, hi]."""
    span = (hi - lo) / 2 ** max(0, level)
    c = (lo + hi) / 2 if centre is None else centre
    a = max(lo, min(hi - span, c - span / 2)) if hi > lo else c - span / 2
    return [a, a + span]


def crop(img, level: int):
    """Centre crop of a PIL image for the zoom level (the picture keeps its size on the page)."""
    if level <= 0:
        return img
    w, h = img.size
    k = 2 ** level
    cw, ch = max(8, w // k), max(8, h // k)
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    return img.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h))
