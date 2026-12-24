# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""One press, one command. Parts of a page that refresh by themselves («fragments») ask the server to run again at a
fixed time; when that request leaves in the same instant as a press, the browser puts the press in both, and Streamlit
runs its command twice (a step of the dish would become two). A press always has its own request, so it is taken out of
the automatic one.

A choice nobody made: after a change of tab the browser may still send the values of the tab just left, or of the one
that is opening. The server no longer knows (or does not know yet) those fields, takes the values for new choices and
runs their commands: the amplifier of a band was saved by itself, the coordinates went to the centre of the locator, the
time of Dpol and EVE stopped following the clock. A field that a person changes is always one the server already knows.

A field back at its first option: with two quick changes of tab the page in between is cut short, the browser forgets the
fields of the first tab and the server does not know it. Drawn again they showed the first option of each list, sent it
as a choice and it was saved (the TWT of 24 GHz became an SSPA). Streamlit sends a value only when it has changed: here
it is sent every time the field was not in the page drawn just before (page_starts).

A section that closes by itself: the browser knows sections, inner tabs and pop-ups without a key by their place in the
page. A warning above that comes or goes moves them, and they were drawn again closed (tabs: at the first one), with the
result just asked for inside. place_key gives each one a key made of the line of code that draws it.

A field the page moves by itself (the time of EVE, Dpol, Sky dome at every minute): a request that left the browser just
before the new value arrived still carries the old one, and it looked like a time chosen by hand: the clock stopped. An
automatic request never carries a choice, so its fields are taken out like its presses (only_the_clock); in the request
of a press on something else, a field that still has the value it had before the page moved it is left out (_late_values).

A choice that vanishes: when a choice is still waiting to be run and an automatic request arrives, Streamlit joins the two
and takes the fields only from the last one, which by now has none. The waiting ones are put back (_waiting_choices_kept).

A page drawn and never shown: a part asks to run again just as the run of the page ends, with its boxes still on their way
out. Streamlit starts a new run and ignores all that the old one had still to deliver: the press was taken and run, the
window stayed as before until the next change of page. Now the part waits for the page to be delivered (_page_first). The
page may also end between that look and the request itself, then only its last boxes were missing (the table at the bottom
of EVE): Streamlit is about to start the new run, and there it is held back too (_no_run_over_a_page).

A page with its boxes in the wrong places: a part that refreshes by itself may start right after a page drawn whole, with
the last messages of that page still to be sent (a busy PC). Streamlit throws away the boxes of that part and still sends
«page finished»: the browser removes them as old ones, everything below moves up and the refreshed parts are written over
other boxes, until the next change of page. A page that has finished is now always sent whole (_finished_page_sent_whole).
"""
from __future__ import annotations

import os
import sys
import time

_LATE_S = 5.0                    # longer than any page takes to reach the browser

_CHECK_S = 0.002

_VALUES = {"string_value", "int_value", "double_value", "bool_value", "string_array_value", "int_array_value",
           "double_array_value"}
_TRIGGERS = {"trigger_value", "string_trigger_value", "chat_input_value", "json_trigger_value"}


def only_the_clock(states) -> bool:
    """Takes presses and fields out of the WidgetStates of an automatic request (a person's press or choice always has
    its own request); selections in tables and components stay. True if there were any."""
    keep = [w for w in states.widgets if w.WhichOneof("value") not in _TRIGGERS | _VALUES]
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


def _notes(state) -> tuple[dict, dict]:
    """Kept in the session, for each field: the value the page gave it, and those it had just before (value, until when)"""
    try:
        return state["fields_seen"]
    except KeyError:
        state["fields_seen"] = notes = ({}, {})
        return notes


def _late_values() -> bool:
    """In a request where something else was pressed or chosen, leaves out the fields that still have the value from
    before the page moved them. A field changed alone is a person's choice, whatever its value."""
    try:
        from streamlit.runtime.state.session_state import SessionState
        take = SessionState.set_widgets_from_proto
    except (ImportError, AttributeError):
        return False
    if getattr(take, "_emelab", False):
        return True

    def set_widgets_from_proto(self, widget_states):
        take(self, widget_states)
        (shown, before), late, chosen, now = _notes(self), [], False, time.monotonic()
        for w in widget_states.widgets:
            kind = w.WhichOneof("value")
            if kind in _TRIGGERS:
                chosen |= bool(w.trigger_value) if kind == "trigger_value" else True      # False: there, not pressed
            elif kind in _VALUES and w.id in self._old_state:
                value = self._new_widget_state.get(w.id)
                if value == self._old_state.get(w.id):
                    continue
                # what is shown, when the run that moved the field was cut short before drawing it, or was until now
                if (w.id in shown and value == shown[w.id]) or any(
                        value == v and now - t < _LATE_S for v, t in before.get(w.id, ())):
                    late.append((w.id, value))
                else:
                    chosen, shown[w.id] = True, value
        if not chosen:
            shown.update(late)
        for wid, _ in late if chosen else ():
            del self._new_widget_state[wid]                 # the page's own value stays
    set_widgets_from_proto._emelab = True
    SessionState.set_widgets_from_proto = set_widgets_from_proto
    return True


def place_key(kind: str, depth: int = 2) -> str | None:
    """The key of a section, tab row or pop-up that has none: where in the code it is drawn and, for a line that draws
    several, which one. A part of the page that refreshes alone finds the keys of the whole page again."""
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    ctx = get_script_run_ctx()
    if ctx is None:
        return None
    if getattr(ctx, "_emelab_places", (None,))[0] is not ctx.cursors:      # a new run (Streamlit makes new cursors)
        ctx._emelab_places = (ctx.cursors, {}, {})
        if not ctx.fragment_ids_this_run or "places_drawn" not in ctx.session_state:
            ctx.session_state["places_drawn"] = {}
    _, count, inside = ctx._emelab_places
    frame = sys._getframe(depth)
    line = f"{kind}_{os.path.basename(frame.f_code.co_filename)[:-3]}_{frame.f_lineno}"
    part = _part_of_page()
    k = inside[line, part] = inside.get((line, part), -1) + 1
    places = ctx.session_state["places_drawn"]
    if ctx.fragment_ids_this_run and (line, part, k) in places:
        return f"{line}_{places[line, part, k]}"
    n = count[line] = count.get(line, -1) + 1
    if ctx.fragment_ids_this_run:
        n = 1 + max([v for (l, _, _), v in places.items() if l == line], default=-1)      # new in this part
    places[line, part, k] = n
    return f"{line}_{n}"


def _part_of_page() -> str | None:
    try:
        from streamlit.runtime.scriptrunner_utils.script_run_context import ThreadState
        return ThreadState.get().fragment_id
    except (ImportError, AttributeError, LookupError, RuntimeError):
        return None


def page_starts(state) -> None:
    """At the start of every run of the whole page (app.py). The run keeps its own list, because the one it replaces can
    still be going for a moment."""
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    ctx = get_script_run_ctx()
    if ctx is None or ctx.fragment_ids_this_run:
        return
    ctx._emelab_before = state.get("fields_drawn") or set()
    ctx._emelab_drawn = state["fields_drawn"] = set()


def _values_always_sent() -> bool:
    """A field that was not in the page drawn before gets its value from the server, whatever the browser remembers"""
    try:
        from dataclasses import replace

        from streamlit.runtime.scriptrunner import get_script_run_ctx
        from streamlit.runtime.state.session_state import SessionState
        register = SessionState.register_widget
    except (ImportError, AttributeError):
        return False
    if getattr(register, "_emelab", False):
        return True

    def register_widget(self, metadata, user_key):
        result = register(self, metadata, user_key)
        if user_key is not None and metadata.value_type in _VALUES:
            shown, before = _notes(self)
            if result.value_changed and metadata.id in shown and shown[metadata.id] != result.value:
                now = time.monotonic()
                before[metadata.id] = [x for x in before.get(metadata.id, ()) if now - x[1] < _LATE_S] + [
                    (shown[metadata.id], now)]
            shown[metadata.id] = result.value
        ctx = get_script_run_ctx()
        drawn = getattr(ctx, "_emelab_drawn", None)
        if drawn is None or ctx.fragment_ids_this_run or user_key is None or metadata.value_type not in _VALUES:
            return result
        drawn.add(metadata.id)
        if metadata.id in ctx._emelab_before or result.value_changed or isinstance(result.value, dict):
            return result                                   # dict: the selection in a table or chart, not a field
        return replace(result, value_changed=True)
    register_widget._emelab = True
    SessionState.register_widget = register_widget
    return True


def _finished_page_sent_whole() -> bool:
    """What is waiting up to the end of a page drawn whole stays in the queue when a part of the page starts again"""
    try:
        from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
        from streamlit.runtime.forward_msg_queue import ForwardMsgQueue
        old = ForwardMsgQueue.clear
        ForwardMsgQueue()._queue, ForwardMsg.FINISHED_SUCCESSFULLY      # AttributeError if they are not there
    except (ImportError, AttributeError):
        return False
    if getattr(old, "_emelab", False):
        return True

    def clear(self, retain_lifecycle_msgs=False, fragment_ids_this_run=None):
        page = []
        if retain_lifecycle_msgs and fragment_ids_this_run:
            ends = [i for i, m in enumerate(self._queue) if m.WhichOneof("type") == "script_finished"
                    and m.script_finished == ForwardMsg.FINISHED_SUCCESSFULLY]
            if ends:
                page, self._queue = self._queue[:ends[-1] + 1], self._queue[ends[-1] + 1:]
        old(self, retain_lifecycle_msgs, fragment_ids_this_run)
        if page:
            self._queue = page + self._queue
    clear._emelab = True
    ForwardMsgQueue.clear = clear
    return True


def _waiting_choices_kept() -> bool:
    """An automatic request joined to one still waiting leaves it the fields that a person has just changed"""
    try:
        from dataclasses import replace

        from streamlit.runtime.scriptrunner_utils.script_requests import ScriptRequests, ScriptRequestType
        ask = ScriptRequests._request_rerun_locked
        ScriptRequests()._rerun_data.widget_states, ScriptRequests()._state      # AttributeError if they are not there
    except (ImportError, AttributeError):
        return False
    if getattr(ask, "_emelab", False):
        return True

    def _request_rerun_locked(self, new_data):
        waiting = self._rerun_data.widget_states if self._state == ScriptRequestType.RERUN else None
        if new_data.is_auto_rerun and waiting is not None and new_data.widget_states is not None:
            here = {w.id for w in new_data.widget_states.widgets}
            states = type(new_data.widget_states)()
            states.CopyFrom(new_data.widget_states)
            states.widgets.extend(w for w in waiting.widgets if w.id not in here and w.WhichOneof("value") in _VALUES)
            new_data = replace(new_data, widget_states=states)
        return ask(self, new_data)
    _request_rerun_locked._emelab = True
    ScriptRequests._request_rerun_locked = _request_rerun_locked
    return True


def _page_first(session, again) -> bool:
    """True if the last run has ended but not all of it has been delivered: again() is called when it has"""
    try:
        from streamlit.runtime.scriptrunner_utils.script_requests import ScriptRequestType
        runner, loop = session._scriptrunner, session._event_loop
        if runner is None or runner._requests._state != ScriptRequestType.STOP or not loop.is_running():
            return False
    except (ImportError, AttributeError):
        return False
    loop.call_later(_CHECK_S, again)
    return True


def _no_run_over_a_page() -> bool:
    """While _emelab_hold is set, a run that would take the place of one not all delivered yet does not start, and
    _emelab_held says so"""
    try:
        from streamlit.runtime.app_session import AppSession
        create = AppSession._create_scriptrunner
    except (ImportError, AttributeError):
        return False
    if getattr(create, "_emelab", False):
        return True

    def _create_scriptrunner(self, *a, **kw):
        if self.__dict__.get("_emelab_hold") and self._scriptrunner is not None:
            self._emelab_held = True
            return None
        return create(self, *a, **kw)
    _create_scriptrunner._emelab = True
    AppSession._create_scriptrunner = _create_scriptrunner
    return True


def install() -> bool:
    """Once per server; False if this Streamlit is made in another way (then nothing is touched)."""
    _finished_page_sent_whole()
    _no_run_over_a_page()
    _waiting_choices_kept()
    _known_fields_only()
    _late_values()
    _values_always_sent()
    try:
        from streamlit.runtime.app_session import AppSession
        ask = AppSession.request_rerun
    except (ImportError, AttributeError):
        return False
    if getattr(ask, "_emelab", False):
        return True

    def request_rerun(self, client_state, *a, **kw):
        if client_state is not None and getattr(client_state, "is_auto_rerun", False):
            only_the_clock(client_state.widget_states)
        if not getattr(client_state, "fragment_id", ""):              # the whole page: it draws everything again anyway
            waiting = self.__dict__.pop("_emelab_waiting", None)
            for old in waiting or ():
                ask(self, old)
            return ask(self, client_state, *a, **kw)
        until = time.monotonic() + _LATE_S

        def held(state, *a, **kw):
            self._emelab_hold, self._emelab_held = time.monotonic() < until, False
            try:
                ask(self, state, *a, **kw)
            finally:
                self._emelab_hold = False
            return self._emelab_held

        def again():
            waiting = self.__dict__.get("_emelab_waiting")
            if not waiting or (time.monotonic() < until and _page_first(self, again)):
                return
            try:
                while waiting:
                    state = waiting.pop(0)
                    if held(state):
                        waiting.insert(0, state)
                        break
            finally:
                if waiting:
                    self._event_loop.call_later(_CHECK_S, again)
        if self.__dict__.get("_emelab_waiting"):                      # in the order they came
            self._emelab_waiting.append(client_state)
        elif _page_first(self, again):
            self._emelab_waiting = [client_state]
        elif held(client_state, *a, **kw):
            self._emelab_waiting = [client_state]
            self._event_loop.call_later(_CHECK_S, again)
    request_rerun._emelab = True
    AppSession.request_rerun = request_rerun
    return True
