# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The setup in use («Configurazione in uso»): chosen once in 🧭 Assistente, 🛰️ Configurazioni or the sidebar,
saved in settings.json («active_setup_id»). Every tab with a band choice starts from its band; inside a tab another
band can be looked at for a moment, and when the setup in use changes every tab follows it again.
The 🔴 Live tab is the exception: there the band comes from WSJT-X when it is on an EME band (see live_band)."""
from __future__ import annotations

from emelab import settings as openems_local
from emelab import stations

# every band EMELab follows, internal key → centre frequency (GHz) of the EME segment
BAND_GHZ = {"10G": 10.368, "24G": 24.048, "47G": 47.088, "76G": 76.032, "134G": 134.928}
DEFAULT_BAND = "10G"


def _setups(D) -> list[dict]:
    try:
        if D is None:
            from emelab import db
            D = db.DB()
        return D.setups()
    except Exception:
        return []


def band_key_of(f_ghz) -> str | None:
    """«10G»… for a frequency in GHz (any setup band within the band edges, else the nearest of BAND_GHZ)."""
    if f_ghz is None:
        return None
    f = float(f_ghz)
    b = stations.band_of(f * 1000.0)
    if b:
        return b
    k = min(BAND_GHZ, key=lambda x: abs(BAND_GHZ[x] - f))
    return k if abs(BAND_GHZ[k] - f) < 0.15 * BAND_GHZ[k] else None


def setup(D) -> dict | None:
    """The setup in use: the one saved as active, else the first setup (lowest band), else None."""
    rows = _setups(D)
    if not rows:
        return None
    sid = openems_local.load_settings().get("active_setup_id")
    return next((s for s in rows if s.get("id") == sid), rows[0])


def band(D) -> str:
    """Band key («24G») of the setup in use; 10GHz when no setup exists yet."""
    s = setup(D)
    return (band_key_of(s.get("band_ghz")) if s else None) or DEFAULT_BAND


def band_ghz(D) -> float:
    s = setup(D)
    return float(s["band_ghz"]) if s and s.get("band_ghz") else BAND_GHZ[band(D)]


def set_setup(setup_id) -> None:
    openems_local.save_settings(active_setup_id=setup_id)


def token(D) -> str:
    """Changes whenever the setup in use changes: appended to the keys of the band selectors of the tabs, so that a
    band looked at for a moment in a tab goes back to the setup's band when the setup in use changes."""
    s = setup(D)
    return f"as{s['id']}" if s else "as0"


def index_for(options, D, to_ghz=None) -> int:
    """Index of the option nearest to the band of the setup in use (options: keys «10G», labels «10GHz» or GHz)."""
    target = band_ghz(D)

    def ghz(o):
        if to_ghz:
            return float(to_ghz(o))
        if isinstance(o, (int, float)):
            return float(o)
        k = str(o).replace("GHz", "G").strip()
        return BAND_GHZ.get(k, stations_ghz(k))
    best, err = 0, float("inf")
    for i, o in enumerate(options):
        try:
            e = abs(ghz(o) - target)
        except Exception:
            continue
        if e < err:
            best, err = i, e
    return best


def stations_ghz(k: str) -> float:
    lo_hi = stations.BANDS_MHZ.get(k)
    return (lo_hi[0] + lo_hi[1]) / 2000.0 if lo_hi else float("inf")


def setup_index(ids, D) -> int:
    """Index of the setup in use in a list of setup ids (0 if it is not there)."""
    s = setup(D)
    ids = list(ids)
    return ids.index(s["id"]) if s and s["id"] in ids else 0


def live_band(dial_hz, D) -> tuple[str, str]:
    """Band of the 🔴 Live tab: from WSJT-X when its dial is on an EME band (10 GHz and up), else the setup in use.
    WSJT-X on the 144 MHz IF (transverter without its offset in WSJT-X) or off → setup in use.
    Returns (band key, source) with source «wsjtx» or «setup»."""
    if dial_hz:
        b = stations.band_of(float(dial_hz) / 1e6)
        if b:
            return b, "wsjtx"
    return band(D), "setup"


def label(s: dict | None) -> str:
    if not s:
        return "—"
    bl = stations.band_label(band_key_of(s.get("band_ghz")) or s.get("band_ghz"))
    name = (s.get("name") or "").strip()
    return name if name.replace(" ", "").startswith(bl) else f"{bl} · {name}".strip(" ·")


def selector(D, st, key: str, big: bool = False, container=None):
    """The «Configurazione in uso» selector (st = the translated streamlit wrapper). Saves at once."""
    rows = _setups(D)
    box = container or st
    if not rows:
        box.caption("Nessuna configurazione: creala nella scheda 🛰️ Configurazioni. Intanto le schede usano i 10GHz.")
        return None
    ids = [r["id"] for r in rows]
    cur = setup(D)
    by_id = {r["id"]: r for r in rows}

    if big:
        box.markdown("### 🛰️ " + _tr("Configurazione in uso"))
    # the key carries the setup in use: when another selector (sidebar, Assistant, Setups) changes it, this one is
    # created again on the new setup instead of keeping its old choice
    sid = box.selectbox("Configurazione in uso", ids, index=ids.index(cur["id"]), key=f"{key}_{cur['id']}",
                        format_func=lambda i: label(by_id[i]), label_visibility="collapsed" if big else "visible",
                        help="la banda di questa configurazione è quella di partenza in tutte le schede (nel Live "
                             "comanda WSJT-X quando è acceso su una banda EME)")
    if sid != cur["id"]:
        set_setup(sid)
        st.rerun()
    return by_id[sid]


def _tr(s):
    from emelab import i18n
    return i18n.tr(s)


def follow(key: str, value, D) -> None:
    """Put `value` (from the setup in use) into the widget `key` the first time and whenever the setup in use changes;
    in between the user can pick something else in the tab. Call it just before creating the widget, without index."""
    import streamlit as _st
    S = _st.session_state
    tok = token(D)
    if S.get(f"_as_{key}") != tok or key not in S:
        S[key] = value
        S[f"_as_{key}"] = tok


def nearest(options, D, to_ghz=None):
    """The option nearest to the band of the setup in use."""
    options = list(options)
    return options[index_for(options, D, to_ghz)] if options else None
