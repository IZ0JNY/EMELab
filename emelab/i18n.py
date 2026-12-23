"""Interface languages of EMELab: Italiano (source) and English.

The app is written in Italian; `tr()` translates any interface text into the current language:
first by exact match of the whole string, otherwise by replacing every known Italian phrase inside it
(longest first, on word boundaries), so that texts built with numbers (f-strings) are translated too.
The catalogue is `emelab.i18n_catalog.ENTRIES` (it, en).

`wrap(streamlit)` returns a proxy of the streamlit module that translates labels, help texts, options
(only how they are displayed: the returned values stay the Italian ones the code compares with), table
headers and cells, metrics and plotly figure texts — so the app code stays plain Streamlit code.
"""
from __future__ import annotations

import functools
import locale
import os
import re

from emelab import clicks

LANGS = {"it": "Italiano", "en": "English"}
INNO_LANG = {"italian": "it", "english": "en"}


def _dst(e, lang):
    return e[1]

_lang = "it"
_tables: dict = {}
_URL = r"https?://[^\s)\]>\"'«»]+"
WHOLE_ONLY = {"discrete"}                 # also English words: translated only as a whole text, never inside a sentence


def _build(lang: str):
    from .i18n_catalog import ENTRIES, KEEP
    m = {}
    exact = {}
    for e in ENTRIES:
        src, dst = e[0], _dst(e, lang)
        if len(src) <= 3 or src in WHOLE_ONLY:      # short words: whole-text match only, never inside sentences
            exact[src] = dst
            continue
        m[src] = dst
        if src[:1].isupper() and len(src) > 1 and not src[:2].isupper():      # lowercase variant
            low = src[0].lower() + src[1:]
            if low not in m:
                m[low] = dst if (len(dst) > 1 and dst[:2].isupper()) or not dst[:1].isalpha() \
                    else dst[0].lower() + dst[1:]
    m.update((t, t) for t in KEEP if t not in m)        # English texts that a second translation would spoil
    return m, _regex(m), exact


def _regex(m):
    parts = [_URL]                        # links are never touched: a word changed in a link makes it open nothing
    for k in sorted(m, key=len, reverse=True):
        p = re.escape(k)
        if re.match(r"\w", k):
            p = r"(?<![\w-])" + p          # not inside words or hyphenated names (Open-Meteo, WSJT-X)
        if re.search(r"\w$", k):
            p = p + r"(?![\w-])"
        parts.append(p)
    return re.compile("|".join(parts))


def _sub(m, rx, s):
    return rx.sub(lambda mo: m.get(mo.group(0), mo.group(0)), s)          # a link is not in m: it stays as it is


def set_lang(lang: str) -> str:
    global _lang
    _lang = lang if lang in LANGS else "it"
    if _lang != "it" and _lang not in _tables:
        _tables[_lang] = _build(_lang)
    return _lang


def get_lang() -> str:
    return _lang


def tr(s, lang: str | None = None):
    lang = lang or _lang
    if lang == "it" or not isinstance(s, str) or not s.strip():
        return s
    if lang not in _tables:
        _tables[lang] = _build(lang)
    if len(s) > 2000:
        return _tr(s, lang)
    return _tr_cached(s, lang)


@functools.lru_cache(maxsize=20000)
def _tr_cached(s, lang):
    return _tr(s, lang)


def _tr(s, lang):
    m, rx, exact = _tables[lang]
    if s in m:
        return m[s]
    core = s.strip()
    if core in exact:
        return s.replace(core, exact[core])
    if core in m:
        return s.replace(core, m[core])
    if len(s) > 20000 or "base64," in s:          # embedded files: translate only the text around them
        parts = re.split(r"(data:[\w/+.-]+;base64,[A-Za-z0-9+/=]+)", s)
        return "".join(x if i % 2 else (_sub(m, rx, x) if len(x) < 20000 else x)
                       for i, x in enumerate(parts))
    return _sub(m, rx, s)


def default_lang() -> str:
    """Saved choice → EMELAB_LANG → language chosen in the Windows installer → system language → Italian."""
    try:
        from .settings import load_settings
        s = load_settings().get("language")
        if s in LANGS:
            return s
    except Exception:
        pass
    env = os.environ.get("EMELAB_LANG", "")[:2].lower()
    if env in LANGS:
        return env
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\EMELab") as k:
                v = winreg.QueryValueEx(k, "Language")[0]
                if INNO_LANG.get(v, v) in LANGS:
                    return INNO_LANG.get(v, v)
        except Exception:
            pass
    try:
        loc = (locale.getlocale()[0] or "")[:2].lower()
        if loc:
            return "it" if loc == "it" else "en"     # any other system language: English
    except Exception:
        pass
    return "it"


def translate_figure_mpl(fig) -> None:
    """Translate every text of a matplotlib figure (PDF drawings, report plots)."""
    if _lang == "it":
        return
    from matplotlib.text import Text
    for t in fig.findobj(Text):
        s = t.get_text()
        if s:
            t.set_text(tr(s))


def _tr_title(o):
    """Translate the title text of an axis, colorbar or legend (plotly objects)."""
    t = getattr(o, "title", None) if o is not None else None
    if t is not None and getattr(t, "text", None):
        t.text = tr(t.text)


def _tr_ticks(a):
    tt = getattr(a, "ticktext", None) if a is not None else None
    if tt:
        a.ticktext = [tr(x) if isinstance(x, str) else x for x in tt]


def translate_plotly(fig):
    """Every text of a plotly figure a person reads: titles, axis titles and tick labels (also polar, 3D and
    subplots), colorbars, legend, annotations, trace names, texts and hover templates."""
    if _lang == "it" or fig is None:
        return fig
    try:
        lay = fig.layout
        if lay.title and lay.title.text:
            lay.title.text = tr(lay.title.text)
        for name in list(lay.to_plotly_json()):
            if re.match(r"^[xy]axis\d*$", name):
                a = getattr(lay, name, None)
                _tr_title(a)
                _tr_ticks(a)
            elif re.match(r"^polar\d*$", name):
                for ax in ("radialaxis", "angularaxis"):
                    a = getattr(getattr(lay, name), ax, None)
                    _tr_title(a)
                    _tr_ticks(a)
            elif re.match(r"^coloraxis\d*$", name):
                _tr_title(getattr(getattr(lay, name), "colorbar", None))
        if lay.scene:
            for ax in ("xaxis", "yaxis", "zaxis"):
                _tr_title(getattr(lay.scene, ax))
        for an in lay.annotations or []:
            if an.text:
                an.text = tr(an.text)
        if lay.legend:
            _tr_title(lay.legend)
        for d in fig.data:
            if getattr(d, "name", None):
                d.name = tr(d.name)
            _tr_title(getattr(getattr(d, "marker", None), "colorbar", None))
            _tr_title(getattr(d, "colorbar", None) if "colorbar" in d else None)
            if "legendgrouptitle" in d and d.legendgrouptitle and d.legendgrouptitle.text:
                d.legendgrouptitle.text = tr(d.legendgrouptitle.text)
            if "hovertemplate" in d and isinstance(d.hovertemplate, str):
                d.hovertemplate = tr(d.hovertemplate)
            for k in ("text", "hovertext"):
                v = d[k] if k in d else None
                if isinstance(v, str):
                    d[k] = tr(v)
                elif isinstance(v, (list, tuple)) and len(v) < 5000:
                    d[k] = [tr(x) if isinstance(x, str) else x for x in v]
    except Exception:
        pass
    return fig


# ------------------------------------------------------------------ streamlit proxy
_ARG0 = {"title", "header", "subheader", "markdown", "caption", "text", "info", "warning", "success", "error",
         "button", "checkbox", "toggle", "number_input", "slider", "select_slider", "text_input", "text_area",
         "selectbox", "radio", "multiselect", "expander", "popover", "download_button", "file_uploader", "spinner",
         "toast", "color_picker", "date_input", "time_input", "pills", "segmented_control", "link_button"}
_CHOICE = {"selectbox", "radio", "multiselect", "select_slider", "pills", "segmented_control"}
_CONTAINERS = {"columns", "tabs", "expander", "popover", "container", "empty", "form"}
_KW = ("help", "label", "text", "placeholder", "caption")
_HANDLED = _ARG0 | _CHOICE | _CONTAINERS | {"metric", "write", "tabs", "dataframe", "data_editor", "table", "plotly_chart",
                                            "progress", "set_page_config"}


def _tr_data(data):
    """Column names and text cells of a table (list of dicts, dict of lists or pandas DataFrame)."""
    if _lang == "it":
        return data
    if isinstance(data, list) and data and all(isinstance(r, dict) for r in data):
        return [{tr(k): (tr(v) if isinstance(v, str) else v) for k, v in r.items()} for r in data]
    if isinstance(data, dict):
        return {tr(k): ([tr(x) if isinstance(x, str) else x for x in v] if isinstance(v, list) else
                        (tr(v) if isinstance(v, str) else v)) for k, v in data.items()}
    try:
        import pandas as pd
    except Exception:                       # pragma: no cover
        return data
    if isinstance(data, pd.DataFrame):
        df = data.copy()
        for c in df.columns:
            if df[c].dtype == object or pd.api.types.is_string_dtype(df[c].dtype):
                df[c] = df[c].map(lambda v: tr(v) if isinstance(v, str) else v)
        if not isinstance(df.columns, pd.MultiIndex):
            df.columns = [tr(c) if isinstance(c, str) else c for c in df.columns]
        if df.index.dtype == object or pd.api.types.is_string_dtype(df.index.dtype):
            df.index = [tr(i) if isinstance(i, str) else i for i in df.index]
        return df
    return data


LINK_COLS = {"Fonte", "Datasheet", "Link", "URL", "Sito", "Pagina"}      # Italian names; English via tr()


def _cols_values(data):
    """{column: [values]} of the data given to st.dataframe (list of dicts, dict of lists or a pandas DataFrame)."""
    try:
        if isinstance(data, list) and data and all(isinstance(r, dict) for r in data):
            return {k: [r.get(k) for r in data] for k in data[0]}
        if isinstance(data, dict):
            return {k: (v if isinstance(v, list) else [v]) for k, v in data.items()}
        if hasattr(data, "columns"):
            return {k: list(data[k]) for k in data.columns}
    except Exception:
        pass
    return {}


def _link_columns(data, kw):
    """Every table: a «Fonte»/«Datasheet»/«Link» column whose cells are web addresses becomes a clickable link
    (🔗) that opens the page; in the desktop window (WebView2) it opens in the system browser. Column names in the
    column_config follow the language of the table."""
    cfg = dict(kw.get("column_config") or {})
    if _lang != "it" and cfg:
        cfg = {tr(k) if isinstance(k, str) else k: v for k, v in cfg.items()}
    names = LINK_COLS | {tr(x) for x in LINK_COLS}
    for col, vals in _cols_values(data).items():
        if col in cfg or col not in names:
            continue
        v = [x for x in vals if isinstance(x, str) and x.strip()]
        if v and all(x.strip().startswith(("http://", "https://")) for x in v):
            try:
                import streamlit as _st
                cfg[col] = _st.column_config.LinkColumn(col, display_text="🔗")
            except Exception:
                pass
    if cfg:
        kw["column_config"] = cfg
    return kw


_PLACEHOLDER = {("selectbox", False): "Scegli un'opzione", ("selectbox", True): "Scegli o aggiungi un'opzione",
                ("multiselect", False): "Scegli le opzioni", ("multiselect", True): "Scegli o aggiungi opzioni"}


def _date_ticks(fig) -> None:
    """Dates of the time axes as numbers (23/12): plotly writes the month names in English («Dec 23»)."""
    day = 86_400_000
    stops = [dict(dtickrange=[None, 59_999], value="%H:%M:%S\n%d/%m"), dict(dtickrange=[60_000, day - 1], value="%H:%M\n%d/%m"),
             dict(dtickrange=[day, "M1"], value="%d/%m\n%Y"),
             dict(dtickrange=["M1", "M12"], value="%m/%Y"), dict(dtickrange=["M12", None], value="%Y")]
    try:
        import plotly.graph_objects as go
        from emelab import charts
        if not isinstance(fig, go.Figure):
            return
        x = charts._extent(fig, "x")
        if x is None or not x[2]:                           # not a time axis
            return
        for ax in fig.select_xaxes():
            if not ax.tickformat and not ax.tickformatstops and ax.tickvals is None:
                ax.tickformatstops = stops
    except Exception:                                       # noqa: BLE001 - only how the dates are written
        pass


def _call(fn, name, *args, **kw):
    if name in ("expander", "tabs", "popover") and kw.get("key") is None:
        kw["key"] = clicks.place_key(name)                  # stays open, or on its tab, when a line above goes away
    if name in ("dataframe", "data_editor"):
        kw.setdefault("placeholder", "")                    # an empty cell is empty, never "None"
    if name == "plotly_chart" and args and _lang == "it":
        _date_ticks(args[0])
    if name in ("dataframe", "table") and (args or "data" in kw):
        data0 = args[0] if args else kw["data"]
        if name == "dataframe":
            kw = _link_columns(_tr_data(data0), kw)
    if name in ("selectbox", "multiselect") and kw.get("placeholder") is None:
        # Streamlit's own placeholder is English («Choose options»): in the Italian app it showed as is
        kw["placeholder"] = _PLACEHOLDER[(name, bool(kw.get("accept_new_options")))]
    if _lang != "it":
        args = list(args)
        if name in _ARG0 and args and isinstance(args[0], str):
            args[0] = tr(args[0])
        for k in _KW:
            if isinstance(kw.get(k), str):
                kw[k] = tr(kw[k])
        if name in _CHOICE:
            ff = kw.get("format_func", str)
            kw["format_func"] = lambda v, _f=ff: tr(str(_f(v)))
        elif name == "metric":
            for i in range(min(len(args), 3)):
                if isinstance(args[i], str):
                    args[i] = tr(args[i])
            if isinstance(kw.get("delta"), str):
                kw["delta"] = tr(kw["delta"])
        elif name == "write":
            args = [tr(a) if isinstance(a, str) else _tr_data(a) if isinstance(a, dict) else a for a in args]
        elif name == "tabs" and args:
            args[0] = [tr(x) for x in args[0]]
        elif name in ("dataframe", "table"):
            if args:
                args[0] = _tr_data(args[0])
            elif "data" in kw:
                kw["data"] = _tr_data(kw["data"])
        elif name == "plotly_chart" and args:
            translate_plotly(args[0])
        elif name == "progress" and len(args) > 1 and isinstance(args[1], str):
            args[1] = tr(args[1])
        elif name == "set_page_config" and isinstance(kw.get("page_title"), str):
            kw["page_title"] = tr(kw["page_title"])
        elif name in ("text_input", "text_area") and len(args) > 1 and isinstance(args[1], str):
            args[1] = tr(args[1])
    res = fn(*args, **kw)
    if name in _CONTAINERS:
        if isinstance(res, (list, tuple)):
            return [Proxy(r) for r in res]
        return Proxy(res)
    return res


class Proxy:
    """Translating stand-in for the streamlit module or a DeltaGenerator."""

    def __init__(self, obj):
        object.__setattr__(self, "_o", obj)

    def __getattr__(self, name):
        a = getattr(self._o, name)
        if name == "sidebar":
            return Proxy(a)
        if name in _HANDLED and callable(a):
            return functools.partial(_call, a, name)
        return a

    def __setattr__(self, name, value):
        setattr(self._o, name, value)

    def __enter__(self):
        self._o.__enter__()
        return self

    def __exit__(self, *exc):
        return self._o.__exit__(*exc)


def wrap(st_module):
    return Proxy(st_module)


# user manual PDF per language (docs/manual); a missing file falls back to English
MANUALS = {"it": "FeedLab_Manuale_IT.pdf", "en": "FeedLab_User_Manual_EN.pdf"}
