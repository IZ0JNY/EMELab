# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""One press, one command. Parts of a page that refresh by themselves («fragments») ask the server to run again at a
fixed time; when that request leaves in the same instant as a press, the browser puts the press in both, and Streamlit
runs its command twice (a step of the dish would become two). A press always has its own request, so it is taken out of
the automatic one.

A choice nobody made: after a change of tab the browser may still send the values of the tab just left, or of the one
that is opening. The server no longer knows (or does not know yet) those fields, takes the values for new choices and
runs their commands: the amplifier of a band was saved by itself, the coordinates went to the centre of the locator, the
time of Dpol and EVE stopped following the clock. A field that a person changes is always one the server already knows."""
from __future__ import annotations

_TRIGGERS = {"trigger_value", "string_trigger_value", "chat_input_value", "json_trigger_value"}


def without_presses(states) -> bool:
    """Takes the presses out of a WidgetStates; True if there were any."""
    keep = [w for w in states.widgets if w.WhichOneof("value") not in _TRIGGERS]
    if len(keep) == len(states.widgets):
        return False
    keep = [type(w).FromString(w.SerializeToString()) for w in keep]
    del states.widgets[:]
    states.widgets.extend(keep)
    return True


def _known_fields_only() -> bool:
    """on_change of a field runs only if the field was in the page before; buttons are left as they are"""
    try:
        from streamlit.runtime.state.session_state import SessionState
        changed = SessionState._widget_changed
    except (ImportError, AttributeError):
        return False
    if getattr(changed, "_emelab", False):
        return True

    def _widget_changed(self, widget_id):
        if not changed(self, widget_id):
            return False
        try:
            meta = self._new_widget_state.widget_metadata.get(widget_id)
            return meta is None or meta.value_type in _TRIGGERS or widget_id in self._old_state
        except (AttributeError, TypeError):
            return True
    _widget_changed._emelab = True
    SessionState._widget_changed = _widget_changed
    return True


def install() -> bool:
    """Once per server; False if this Streamlit is made in another way (then nothing is touched)."""
    _known_fields_only()
    try:
        from streamlit.runtime.app_session import AppSession
        ask = AppSession.request_rerun
    except (ImportError, AttributeError):
        return False
    if getattr(ask, "_emelab", False):
        return True

    def request_rerun(self, client_state, *a, **kw):
        if client_state is not None and getattr(client_state, "is_auto_rerun", False):
            without_presses(client_state.widget_states)
        return ask(self, client_state, *a, **kw)
    request_rerun._emelab = True
    AppSession.request_rerun = request_rerun
    return True
