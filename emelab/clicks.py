# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""One press, one command. Parts of a page that refresh by themselves («fragments») ask the server to run again at a
fixed time; when that request leaves in the same instant as a press, the browser puts the press in both, and Streamlit
runs its command twice (a step of the dish would become two). A press always has its own request, so it is taken out of
the automatic one."""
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


def install() -> bool:
    """Once per server; False if this Streamlit is made in another way (then nothing is touched)."""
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
