# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""One place for how every Plotly chart in EMELab behaves.

install() wraps Streamlit's plotly_chart once, so every chart (st.plotly_chart, col.plotly_chart, ...)
gets a row of buttons above it (◀ 🔍 − 🔍 + ↺ ▶: zoom and move the view) and NO mouse-wheel zoom: the wheel scrolls the
page (Ivan, 18-12-2026: «zoom, avanti dietro … non farlo con la rotella … un po' ovunque»). Drag still moves the view,
double click resets it, and the view is kept when the page refreshes.
A chart can still pass its own config= or uirevision: those win over the defaults here. A chart that passes
config=viewctl.CONFIG_NO_WHEEL already has its own buttons and gets no extra row."""
from __future__ import annotations

import functools
import math
import types

CONFIG = {"scrollZoom": False, "doubleClick": "reset+autosize", "displaylogo": False}


def defaults(fig, config=None, key=None):
    """Return the config to use and set a stable uirevision on fig (when it has none)."""
    cfg = dict(CONFIG)
    cfg.update(config or {})
    lay = getattr(fig, "layout", None)
    if lay is not None:
        try:
            if lay.dragmode is None:        # wheel = zoom, drag = move; the box zoom stays in the mode bar
                lay.dragmode = "pan"
            if lay.uirevision is None:      # same chart, same title -> keep zoom; new title (e.g. other band) -> reset
                lay.uirevision = f"{key or ''}|{lay.title.text or ''}"
        except Exception:
            pass
    return cfg


def install():
    from streamlit.delta_generator import DeltaGenerator
    orig = DeltaGenerator.plotly_chart
    if getattr(orig, "_emelab_zoom", False):
        return

    @functools.wraps(orig)
    def plotly_chart(self, figure_or_data, *args, config=None, **kw):
        if config is None or config.get("scrollZoom", True) is not False:   # no buttons of its own: add the row
            try:
                buttons(self, figure_or_data, kw.get("key"))
            except Exception:                                                # noqa: BLE001  (never lose the chart)
                pass
        return orig(self, figure_or_data, *args, config=defaults(figure_or_data, config, kw.get("key")), **kw)

    plotly_chart._emelab_zoom = True
    DeltaGenerator.plotly_chart = plotly_chart
    import streamlit                        # st.plotly_chart was bound to the main area at import time
    main = getattr(streamlit, "_main", None)
    if main is not None:
        streamlit.plotly_chart = types.MethodType(plotly_chart, main)


# ------------------------------------------------------------------------------------------------- button row
def _num(v):
    """Numbers for an axis: floats, or datetimes as ms since the epoch (is_date True). None for categories."""
    import numpy as np
    import pandas as pd
    if getattr(getattr(v, "dtype", None), "kind", "") == "M":      # numpy dates in ns would turn into plain numbers
        v = [t.to_pydatetime() for t in pd.Series(np.asarray(v).ravel())]
    a = np.asarray(v, dtype=object).ravel()
    a = a[[x is not None for x in a]]
    if not len(a):
        return None, False
    try:
        return np.asarray(a, dtype=float), False
    except (TypeError, ValueError):
        pass
    try:      # Plotly draws the wall time written in the data (the zone is dropped): do the same here
        d = pd.to_datetime(pd.Series(a), format="mixed")
        if d.dt.tz is not None:
            d = d.dt.tz_localize(None)
    except Exception:                                                        # noqa: BLE001
        return None, False
    return ((d - pd.Timestamp(0)) / pd.Timedelta(milliseconds=1)).to_numpy(dtype=float), True


def _extent(fig, ax: str):
    """(lo, hi, is_date, reversed) of axis 'x' or 'y' of the main subplot, None if it cannot be zoomed."""
    import numpy as np
    rng = getattr(fig.layout, ax + "axis").range
    if rng is not None and len(rng) == 2 and None not in rng:
        v, is_date = _num(list(rng))
        if v is None:
            return None
        return min(v), max(v), is_date, v[0] > v[1]
    lo, hi, is_date = math.inf, -math.inf, None
    for tr in fig.data:
        if tr.type not in ("scatter", "scattergl", "bar", "heatmap", "histogram", "box", "contour"):
            continue
        if (getattr(tr, ax + "axis", None) or ax) != ax:
            continue
        v = getattr(tr, ax, None)
        if v is None:
            z = getattr(tr, "z", None)
            if tr.type in ("heatmap", "contour") and z is not None and len(z):
                n = len(z[0]) if ax == "x" else len(z)
                v, d = np.array([-0.5, n - 0.5]), False
            else:
                continue
        else:
            v, d = _num(v)
        if v is None:
            return None                                                      # category axis: nothing to zoom
        if not len(v) or not np.isfinite(v).any():
            continue
        if is_date is not None and d != is_date:
            return None
        is_date = d
        lo, hi = min(lo, float(np.nanmin(v))), max(hi, float(np.nanmax(v)))
    if is_date is None or not hi > lo:
        return None
    rev = getattr(fig.layout, ax + "axis").autorange == "reversed"
    return lo, hi, is_date, rev


def _key(key, fig) -> str:
    """A stable key for the buttons: the chart's own key, or where it is drawn from plus its title."""
    if key:
        return "zc_" + str(key)
    import hashlib
    import inspect
    here = __file__
    site = ""
    for fr in inspect.stack()[2:12]:
        if fr.filename != here and "streamlit" not in fr.filename:
            site = f"{fr.filename.rsplit('/', 1)[-1]}:{fr.lineno}"
            break
    try:
        title = fig.layout.title.text or ""
    except Exception:                                                        # noqa: BLE001
        title = ""
    names = "|".join(str(getattr(t, "name", "") or "") for t in fig.data[:6])
    return "zc_" + hashlib.md5(f"{site}|{title}|{names}".encode()).hexdigest()[:10]


def _zoom(k, d):
    import streamlit as st
    S = st.session_state
    z = max(0, min(ZOOM_MAX, int(S.get(k + "_z", 0)) + d))
    S[k + "_z"] = z
    if z == 0:
        S[k + "_c"] = None


def _pan(k, d):
    import streamlit as st
    S = st.session_state
    z = int(S.get(k + "_z", 0))
    c = S.get(k + "_c")
    c = 0.5 if c is None else c
    half = 0.5 / 2 ** z
    S[k + "_c"] = max(half, min(1 - half, c + d * half))                    # half a view per press


def _reset(k):
    import streamlit as st
    st.session_state[k + "_z"], st.session_state[k + "_c"] = 0, None


ZOOM_MAX = 5                         # 2⁵ = 32 ×


def _range(lo, hi, z, c):
    span = (hi - lo) / 2 ** z
    mid = lo + (hi - lo) * (0.5 if c is None else c)
    a = max(lo, min(hi - span, mid - span / 2))
    return a, a + span


def _out(v, is_date):
    if not is_date:
        return v
    from datetime import datetime, timedelta
    return (datetime(1970, 1, 1) + timedelta(milliseconds=v)).strftime("%Y-%m-%d %H:%M:%S.%f")


def buttons(box, fig, key=None) -> None:
    """Draw ◀ 🔍− 🔍+ ↺ ▶ above the chart and apply the chosen view to fig (x axis; both axes on map-like
    charts, whose x and y ranges are fixed)."""
    import plotly.graph_objects as go
    import streamlit as st
    if not isinstance(fig, go.Figure) or not fig.data:
        return
    if any(t.type in ("scatterpolar", "barpolar", "pie", "sunburst", "indicator", "table", "scattergeo",
                      "choropleth", "scattermap", "scattermapbox", "scatter3d", "surface", "sankey") for t in fig.data):
        return
    ex = _extent(fig, "x")
    if ex is None:
        return
    lay = fig.layout
    both = (lay.xaxis.range is not None and lay.yaxis.range is not None) or lay.yaxis.scaleanchor == "x"
    ey = _extent(fig, "y") if both else None
    k = _key(key, fig)
    S = st.session_state
    z = int(S.get(k + "_z", 0))
    from emelab import i18n
    row = box.container(horizontal=True, horizontal_alignment="right", gap="small")
    row.button("◀", key=k + "_l", on_click=_pan, args=(k, -1), disabled=z == 0, help=i18n.tr("indietro"))
    row.button("🔍 −", key=k + "_o", on_click=_zoom, args=(k, -1), disabled=z == 0)
    row.button("🔍 +", key=k + "_i", on_click=_zoom, args=(k, 1), disabled=z >= ZOOM_MAX)
    row.button("↺", key=k + "_r", on_click=_reset, args=(k,), disabled=z == 0, help=i18n.tr("vista intera"))
    row.button("▶", key=k + "_rr", on_click=_pan, args=(k, 1), disabled=z == 0, help=i18n.tr("avanti"))
    if z == 0:
        return
    c = S.get(k + "_c")
    lo, hi, is_date, rev = ex
    a, b = _range(lo, hi, z, c)
    r = [_out(a, is_date), _out(b, is_date)]
    fig.update_xaxes(range=r[::-1] if rev else r, autorange=False)
    if ey is not None:
        lo, hi, is_date, rev = ey
        a, b = _range(lo, hi, z, None)
        r = [_out(a, is_date), _out(b, is_date)]
        fig.update_yaxes(range=r[::-1] if rev else r, autorange=False)
    fig.update_layout(uirevision=f"{k}|{z}|{c}")
