"""No mixed languages: in English no Italian word, in Italian no English sentence.

Two sweeps, so that a text like «Correct a mano» (Ivan, 28/11/2026) is caught before it ships:

* static: every interface text written in the code (string literals and the fixed parts of f-strings of
  emelab/*.py) translated to English must not keep Italian words;
* rendered: the whole app (every tab, fresh settings folder with a small invented station) is drawn in English and
  in Italian, and every text Streamlit sends to the browser — labels, help texts, options, expanders, captions,
  tables (headers and cells), chart titles, axes, legends, colorbars and hover texts — is checked.

The Italian words are learnt from the catalogue itself (words of the Italian texts that never appear in the English
ones, plus the common short words), so the check grows with the catalogue. A new text that fails here needs an entry
in emelab/i18n_catalog.py (or, for the market survey, in emelab/data/lna_market_it.json)."""
import ast
import glob
import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORD = re.compile(r"(?<![\w-])[A-Za-zÀ-ÿ]+(?:'[A-Za-zÀ-ÿ]+)?(?![\w-])")      # whole words, not parts of «non-zero»

# Italian words that also are English, units, names or WSJT-X/CSS words: never a sign of an untranslated text
NOT_ITALIAN = {"per", "da", "lo", "led", "media", "al", "io", "um", "si", "email", "la", "e", "con", "pro", "ne",
               "sole", "via", "area", "auto", "de", "ok", "no", "fe", "eme", "es", "tra", "ed", "po", "eco", "fine",
               "on", "off", "set", "dish", "mare", "terra", "meteo", "open", "vario", "navi", "novità", "italiano",
               "ciao", "costantino", "bit", "mono", "te", "se", "ci", "ma", "mi", "ti", "a", "o", "i", "il",
               "tue", "integra"}        # «Integra» = Integra Technologies (maker); «Tue» = Tuesday in the English clock of 🔴 Live, not the Italian «tue»
# common short Italian words that the catalogue-learnt list misses because they also appear in English texts
ALWAYS_ITALIAN = {"è", "di", "del", "della", "delle", "dei", "degli", "dal", "dalla", "nel", "nella", "sul", "sulla",
                  "alla", "allo", "una", "uno", "che", "non", "sono", "anche", "ogni", "senza", "più", "perché",
                  "questo", "questa", "quando", "oppure", "gli", "sotto", "sopra", "circa", "mano"}
# texts that are the same in both languages on purpose (proper names, Latin names, the Italian-only e-mail of the
# sked, which has its own English version in wizard.sked_text)
STATIC_OK = {"wizard.py", "moon_map.py", "credits.py", "updates.py", "i18n.py", "i18n_catalog.py",
             "splash.py", "connlog.py"}                      # splash.KEYS holds its own Italian and English keywords; the log file is always Italian


def _words(s):
    return {w.lower() for w in WORD.findall(s)}


@pytest.fixture(scope="module")
def italian_words():
    from emelab.i18n_catalog import ENTRIES
    it, en = set(), set()
    for a, b in ENTRIES:
        it |= _words(a)
        en |= _words(b)
    return ({w for w in it - en if len(w) > 2} | ALWAYS_ITALIAN) - NOT_ITALIAN


@pytest.fixture(scope="module")
def english_words():
    from emelab.i18n_catalog import ENTRIES
    it, en = set(), set()
    for a, b in ENTRIES:
        it |= _words(a)
        en |= _words(b)
    return {w for w in en - it if len(w) > 3}


def _literals(path):
    """(line, text) of the string literals of a module; f-strings with their fields written as 0; no docstrings."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    skip, out = set(), []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body \
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            skip.add(id(n.body[0].value))
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            out.append((n.lineno, "".join(v.value if isinstance(v, ast.Constant) else "0" for v in n.values)))
            skip |= {id(v) for v in n.values}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip:
            out.append((n.lineno, n.value))
    return out


def _ui_like(s):
    """False for code: SQL, regular expressions, CSS/JS, colours, keys and paths."""
    t = s.strip()
    if not t or len(t) > 5000:
        return False
    if re.search(r"\\[sdwb]|\(\?:|^\s*(SELECT|INSERT|UPDATE|CREATE|DELETE|ALTER|PRAGMA)\b|^\s*<(style|script)|"
                 r"^#[0-9a-fA-F]{3,8}$|^<div id=", t):
        return False
    return not (" " not in t and re.match(r"^[\w./:%-]+$", t) and not t[:1].isupper())


# surnames that contain an Italian word: only the whole name is skipped, so «di» alone still counts
SURNAMES = re.compile(r"\bDi Carlofelice\b")


def _visible(s):
    return SURNAMES.sub(" ", re.sub(r"https?://\S+", " ", re.sub(r"<[^>]+>", " ", s)))


def test_static_texts_translate_to_english(italian_words):
    from emelab import i18n
    bad = []
    for f in sorted(glob.glob(os.path.join(ROOT, "emelab", "*.py"))):
        if os.path.basename(f) in STATIC_OK:
            continue
        for line, s in _literals(f):
            if not _ui_like(s):
                continue
            left = [w for w in WORD.findall(_visible(i18n.tr(s, "en"))) if w.lower() in italian_words]
            if left:
                bad.append(f"{os.path.basename(f)}:{line} {left[:4]} «{i18n.tr(s, 'en')[:100]}»")
    assert not bad, "Italian words left in English:\n" + "\n".join(bad)


def test_market_survey_has_italian_for_every_english_text(english_words):
    """The research writes the survey in English: each English text needs its Italian in lna_market_it.json."""
    from emelab import lna_market
    raw = json.loads(lna_market.PATH.read_text(encoding="utf-8"))
    it = lna_market.it_texts()
    missing = sorted(t for t in lna_market.survey_texts(raw) if t not in it and _words(t) & english_words)
    assert not missing, missing
    shown = lna_market.load(lang="it")
    assert all(t in it.values() or not (_words(t) & english_words) for t in lna_market.survey_texts(shown))


# ------------------------------------------------------------------ the rendered app
def _texts(at):
    """Every text of the rendered page: the string fields of each element, table headers and cells (Arrow),
    the visible texts of plotly figures."""
    from google.protobuf.message import Message
    out: list = []

    def plotly(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("text", "name", "hovertext", "hovertemplate", "ticktext") or path.endswith("title"):
                    if isinstance(v, str):
                        out.append(("plotly." + path + "." + k, v))
                    elif isinstance(v, list):
                        out.extend(("plotly." + k, x) for x in v if isinstance(x, str))
                if isinstance(v, (dict, list)) and k not in ("x", "y", "z", "customdata", "lat", "lon", "r", "theta",
                                                             "template", "colorscale"):
                    plotly(v, k)
        elif isinstance(o, list):
            for v in o:
                plotly(v, path)

    def arrow(b):
        try:
            import pyarrow as pa
            tb = pa.ipc.open_stream(b).read_all()
        except Exception:
            return
        out.extend(("table.header", c) for c in tb.column_names if "_" not in c)
        for col in tb.columns:
            out.extend(("table.cell", v) for v in col.to_pylist() if isinstance(v, str))

    def walk_proto(m, kind):
        for fd, v in m.ListFields():
            vals = list(v) if hasattr(v, "__len__") and not isinstance(v, (str, bytes, Message)) else [v]
            for x in vals:
                if isinstance(x, Message):
                    walk_proto(x, kind)
                elif isinstance(x, bytes) and fd.name == "data":
                    arrow(x)
                elif isinstance(x, str) and x.strip():
                    if fd.name == "spec":
                        try:
                            plotly(json.loads(x), "")
                        except ValueError:
                            pass
                    elif fd.name == "columns" and kind == "Dataframe":
                        try:
                            out.extend(("table.label", c.get("label") or "") for c in json.loads(x).values()
                                       if isinstance(c, dict))
                        except ValueError:
                            pass
                    elif fd.name in ("id", "url", "form_id", "key", "format", "config", "json_args",
                                     "component_name", "default"):
                        continue
                    else:
                        out.append((kind + "." + fd.name, x))

    def walk(node):
        p = getattr(node, "proto", None)
        if p is not None and hasattr(p, "ListFields"):
            walk_proto(p, type(node).__name__)
        for c in (getattr(node, "children", None) or {}).values():
            walk(c)

    walk(at._tree)
    clean = []
    for kind, t in out:
        if "$$ID" in t or "<style" in t or "<script" in t:
            t = re.sub(r"(?s)<style.*?</style>|<script.*?</script>", " ", t)
        t = _visible(t)
        if t.strip():
            clean.append((kind, t))
    return clean


@pytest.fixture
def restore_lang():
    from emelab import i18n
    yield
    i18n.set_lang("it")


def _render(tmp_path, monkeypatch, lang):
    import test_language_consistency as base
    return base._run(tmp_path, monkeypatch, lang)


def test_rendered_english_has_no_italian(tmp_path, monkeypatch, restore_lang, italian_words):
    at = _render(tmp_path, monkeypatch, "en")
    texts = _texts(at)
    assert any("Station" in t for _, t in texts)
    assert any(k.startswith("table.") for k, _ in texts) and any(k.startswith("plotly.") for k, _ in texts)
    bad = sorted({f"[{k}] {[w for w in WORD.findall(t) if w.lower() in italian_words][:4]} «{t[:110]}»"
                  for k, t in texts if any(w.lower() in italian_words for w in WORD.findall(t))})
    assert not bad, "Italian words in the English app:\n" + "\n".join(bad)


# English names kept in the Italian interface on purpose: WSJT-X/SDR Console/DriverDish menu and option names,
# book and article titles, company names, Icom front-panel keys
ENGLISH_OK = re.compile(r"«[^»]*»|\*\*\*[^*]*\*\*\*|Analog Devices|Down East Microwave|Ettus Research|Indium Corporation|"
                        r"Thermal Grizzly|432 and Above|Wide Graph|Single decode|Constant Frequency On Moon|"
                        r"Full Doppler to DX Grid|Split Operation|GPS signal|PLL lock|Out[12]|DUAL|Meter|"
                        r"Fujitsu / Eudyna \(now Sumitomo Electric Device Innovations\)|EME mm-wave|Save all|"
                        r"Tools → Measure reference spectrum|Data Out|Signal History")


def test_rendered_italian_has_no_english_sentences(tmp_path, monkeypatch, restore_lang, english_words):
    """In Italian a text may hold English names (menus of WSJT-X, titles, makers): flagged only from two English
    words of the catalogue on, outside the names kept on purpose."""
    at = _render(tmp_path, monkeypatch, "it")
    texts = _texts(at)
    assert any("Stazione" in t for _, t in texts)
    bad = set()
    for k, t in texts:
        if k.startswith("Html") or k.startswith("Markdown"):     # Icom panel, guide and bibliography: titles
            continue
        left = [w for w in WORD.findall(ENGLISH_OK.sub(" ", t)) if w.lower() in english_words]
        if len(left) >= 2:
            bad.add(f"[{k}] {left[:4]} «{t[:110]}»")
    assert not bad, "English words in the Italian app:\n" + "\n".join(sorted(bad))
