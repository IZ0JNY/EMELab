# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""EMELab on several monitors (Ivan, 22/12/2026: 4 monitors, «un tab aperto da una parte e uno dall'altra»).

Every window is a page of the same EMELab server, so serial ports, SDR and dish Controller stay one. The first window is
the main one: closing it ends EMELab. The others have «?w=<n>&tab=<key>» in their address: closing one changes nothing
else, and pop-ups and alarm toasts are left to the main window.

The native windows belong to another process (emelab/desktop.py): the page asks for a new one with a small file in the
folder «windows» of the settings, and notes there which tab each window shows, so they come back at the next start."""
from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path

import streamlit as _st

from emelab import i18n
from emelab import settings as openems_local

FOLLOW_S = 1.0
_tabs: dict[str, str] = {}               # Streamlit session → tab it shows

CSS = """<style>
.st-key-win_bar{position:fixed;top:0;left:0;right:0;height:54px;z-index:999991;width:auto!important;display:flex;flex-direction:row!important;
 gap:10px;align-items:center;justify-content:flex-end;padding:0 64px;background:#fff;border-bottom:1px solid rgba(49,51,63,.12)}
.st-key-win_bar>div,.st-key-win_bar [data-testid=stElementContainer],.st-key-win_stop{width:auto!important}
.st-key-win_bar button{min-height:32px;height:32px;padding:0 12px;white-space:nowrap}
.st-key-win_stop .st-key-dish_estop_side button{min-width:190px;height:40px;font-size:1.1rem}
.st-key-win_bar [data-testid=stPopover]{align-self:center}
</style>"""


def folder() -> Path:
    p = openems_local.config_dir() / "windows"
    p.mkdir(exist_ok=True)
    return p


def write_json(path: Path, data) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        os.replace(tmp, path)
    except OSError:                                      # Windows: the other process is reading it just now
        tmp.unlink(missing_ok=True)
        raise


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ this window
def number() -> str:
    """"" for the main window, else the number of this extra window."""
    try:
        w = _st.query_params.get("w") or ""
    except Exception:
        return ""
    return w if re.fullmatch(r"\w{1,12}", w) else ""


def tab_asked() -> str | None:
    """Tab written in the address of an extra window (it survives a reload of the page)."""
    return (_st.query_params.get("tab") or None) if number() else None


def shows(tab: str, title: str) -> None:
    """Called at every run: notes the tab of this window, for the address, the window title and the next start."""
    _tabs[_session()] = tab
    w = number()
    if not w:
        return
    if _st.query_params.get("tab") != tab:
        _st.query_params["tab"] = tab
    note = {"tab": tab, "title": re.sub(r":material/\w+:\s*", "", title)}
    if native() and _st.session_state.get("_win_note") != note:
        try:
            write_json(folder() / f"tab-{w}.json", note)
            _st.session_state["_win_note"] = note
        except OSError:
            pass                                         # tried again at the next run


def _session() -> str:
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    c = get_script_run_ctx()
    return c.session_id if c else ""


def shown_elsewhere(tab: str) -> bool:
    """True when another open window shows this tab (what it uses must not be stopped)."""
    from streamlit import runtime
    if not runtime.exists():
        return False
    r, me = runtime.get_instance(), _session()
    for s in [s for s in _tabs if s != me and not r.is_active_session(s)]:
        _tabs.pop(s, None)
    return any(t == tab for s, t in list(_tabs.items()) if s != me)


# ------------------------------------------------------------------ opening another one
def native() -> bool:
    return os.environ.get("EMELAB_DESKTOP") == "window"


def ask(tab: str) -> None:
    write_json(folder() / f"open-{uuid.uuid4().hex}.json", {"tab": tab})


def _picked():
    k = _st.session_state.get("win_pick")
    _st.session_state["win_pick"] = None
    if k:
        ask(k)


def bar(keys: list[str], labels: dict[str, str]) -> None:
    """«🗗 Apri in un'altra finestra»: in the sidebar of the main window, where it covers nothing; in the extra ones,
    without a sidebar, in a strip of its own at the top together with the STOP of the dish."""
    st = i18n.wrap(_st)
    _st.html(CSS + ("<style>[data-testid=stMain] [data-testid=stMainBlockContainer]{padding-top:58px!important}"
                    ".st-key-main_menu{margin-top:0!important}</style>" if number() else ""))
    if not number():
        _chooser(st, keys, labels)
        return
    with _st.container(key="win_bar"):
        with _st.container(key="win_stop"):
            follow()
        _chooser(st, keys, labels)


def _chooser(st, keys: list[str], labels: dict[str, str]) -> None:
    with st.popover("🗗 Apri in un'altra finestra"):
        st.caption("Scegli la scheda: si apre in una finestra nuova, su un monitor libero se c'è. Trascinala dove "
                   "vuoi: al prossimo avvio EMELab la riapre lì.")
        if native():
            _st.pills(i18n.tr("Schede"), keys, key="win_pick", format_func=labels.get, on_change=_picked,
                      label_visibility="collapsed")
        else:
            for k in keys:                           # browser or LAN: an ordinary new page
                _st.link_button(labels[k], f"?w={uuid.uuid4().hex[:6]}&tab={k}", type="tertiary")


# ------------------------------------------------------------------ what the other windows change
def _common() -> tuple:
    s = openems_local.load_settings()
    return (s.get("language"), s.get("active_setup_id"), s.get("eme_session_utc"))


def _dish_state():
    from emelab import dish
    d = dish._one
    return (d is not None and d.open, d is not None and d.armed)


def begin() -> None:
    """First thing in a run: language and setup in use as the other windows left them."""
    S = _st.session_state
    if S.pop("_win_follow", False):
        lang = openems_local.load_settings().get("language")
        if lang in i18n.LANGS:
            S["lang"] = lang
    S["_win_common"], S["_win_dish"] = _common(), _dish_state()


def _watch():
    from emelab import ui_dish
    S = _st.session_state
    ui_dish.sidebar_stop()                               # drawn as soon as any window enables the motors
    now, dish_now = _common(), _dish_state()
    if now != S.get("_win_common", now):
        S["_win_follow"] = True
        _st.rerun()
    if dish_now != S.get("_win_dish", dish_now) and _tabs.get(_session()) == "pointing":
        _st.rerun()                                      # connected, enabled or stopped from another window


def follow() -> None:
    """Every second, without redrawing the page: the STOP, and a new run when another window changed something."""
    _st.fragment(run_every=FOLLOW_S)(_watch)()
