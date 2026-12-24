"""A press that leaves together with the automatic refresh of a part of the page must be run once."""
from emelab import clicks


def _state(auto):
    from streamlit.proto.ClientState_pb2 import ClientState
    c = ClientState(is_auto_rerun=auto, fragment_id="f")
    a = c.widget_states.widgets.add()
    a.id, a.trigger_value = "button", True
    b = c.widget_states.widgets.add()
    b.id, b.double_value = "number", 3.5
    t = c.widget_states.widgets.add()
    t.id, t.json_value = "table", "{}"
    return c


def test_press_only_in_its_own_request(monkeypatch):
    from streamlit.runtime.app_session import AppSession
    got = []

    def ask(self, cs):
        got.append([w.id for w in cs.widget_states.widgets] if cs else None)
    monkeypatch.setattr(AppSession, "request_rerun", ask)
    assert clicks.install() and clicks.install()                  # the second time changes nothing
    s = object.__new__(AppSession)
    s.request_rerun(_state(True))
    s.request_rerun(_state(False))
    s.request_rerun(None)
    monkeypatch.undo()
    assert got == [["table"], ["button", "number", "table"], None]


def test_a_choice_still_waiting_is_not_lost_to_an_automatic_request():
    """«Pianificare un QSO» pressed in the instant a part of the page refreshed by itself: nothing was chosen."""
    from streamlit.runtime.scriptrunner_utils.script_requests import RerunData, ScriptRequests
    assert clicks.install() and clicks._waiting_choices_kept()

    def asked(*requests):
        r = ScriptRequests()
        for auto, fields in requests:
            c = _state(auto)
            del c.widget_states.widgets[:]
            for k, v in fields.items():
                c.widget_states.widgets.add(id=k, string_value=v)
            if auto:
                clicks.only_the_clock(c.widget_states)
            r.request_rerun(RerunData(widget_states=c.widget_states, fragment_id="f" if auto else None, is_auto_rerun=auto))
        d = r.on_scriptrunner_ready().rerun_data
        return {w.id: w.string_value for w in d.widget_states.widgets}, d.fragment_id_queue
    assert asked((False, {"goal": "plan"}), (True, {"goal": "plan"})) == ({"goal": "plan"}, [])
    assert asked((False, {"goal": "plan"}), (True, {}), (True, {})) == ({"goal": "plan"}, [])
    assert asked((True, {"goal": "old"}), (False, {"goal": "plan"})) == ({"goal": "plan"}, [])
    assert asked((False, {"goal": "plan", "gone": "x"}), (False, {"goal": "chain"})) == ({"goal": "chain"}, [])


def test_a_part_waits_until_the_page_just_drawn_has_been_delivered(monkeypatch):
    """The refresh of a part arrived as the page ended: Streamlit ignored the rest of the page and the window stayed old."""
    import asyncio
    from types import SimpleNamespace as N
    from streamlit.runtime.app_session import AppSession
    from streamlit.runtime.scriptrunner_utils.script_requests import ScriptRequestType
    got = []
    monkeypatch.setattr(AppSession, "request_rerun", lambda self, cs: got.append((cs.fragment_id, self._scriptrunner)))
    assert clicks.install()

    async def day():
        s = object.__new__(AppSession)
        s._event_loop, s._scriptrunner = asyncio.get_running_loop(), N(_requests=N(_state=ScriptRequestType.STOP))
        first, press, page = _state(True), _state(False), _state(False)
        press.fragment_id, page.fragment_id = "g", ""
        s.request_rerun(first)
        s.request_rerun(press)
        await asyncio.sleep(.03)
        assert got == []                                          # the end of the page is still on its way
        s._scriptrunner = None
        await asyncio.sleep(.03)
        assert got == [("f", None), ("g", None)]                  # in the order they came
        s.request_rerun(first)
        assert len(got) == 3                                      # nothing to wait for: at once
        s._scriptrunner = N(_requests=N(_state=ScriptRequestType.STOP))
        s.request_rerun(first)
        s.request_rerun(page)                                     # the whole page never waits
        assert [g[0] for g in got[3:]] == ["f", ""]
        await asyncio.sleep(.03)
        assert len(got) == 5
        monkeypatch.setattr(clicks, "_LATE_S", .02)
        s.request_rerun(first)
        await asyncio.sleep(.08)
        assert len(got) == 6                                      # never for ever
    asyncio.run(day())


def test_a_part_does_not_take_the_place_of_a_page_that_ends_while_it_asks(monkeypatch):
    """The page ended between the look and the request: the table at the bottom of EVE never reached the window."""
    import asyncio
    from types import SimpleNamespace as N
    from streamlit.runtime.app_session import AppSession
    from streamlit.runtime.scriptrunner_utils.script_requests import ScriptRequestType
    started = []

    def ask(self, cs):
        if self._scriptrunner is None or not self._scriptrunner.request_rerun(cs):
            self._create_scriptrunner(cs)
    monkeypatch.setattr(AppSession, "request_rerun", ask)
    monkeypatch.setattr(AppSession, "_create_scriptrunner", lambda self, cs: started.append(cs.fragment_id))
    assert clicks.install()

    async def day():
        s = object.__new__(AppSession)
        s._event_loop = asyncio.get_running_loop()
        requests = N(_state=ScriptRequestType.CONTINUE)

        def ends_now(cs):
            requests._state = ScriptRequestType.STOP
            return False
        s._scriptrunner = N(_requests=requests, request_rerun=ends_now)
        first, press = _state(True), _state(False)
        press.fragment_id = "g"
        s.request_rerun(first)
        s.request_rerun(press)
        await asyncio.sleep(.03)
        assert started == []                                      # the last boxes of the page are still on their way
        s._scriptrunner = None
        await asyncio.sleep(.03)
        assert started == ["f", "g"]
        requests._state = ScriptRequestType.CONTINUE
        s._scriptrunner = N(_requests=requests, request_rerun=ends_now)
        monkeypatch.setattr(clicks, "_LATE_S", .02)
        s.request_rerun(first)
        await asyncio.sleep(.08)
        assert started == ["f", "g", "f"]                         # never for ever
    asyncio.run(day())


def _clock_page():
    import streamlit as st

    from emelab import clicks
    clicks.install()
    clicks.page_starts(st.session_state)
    S = st.session_state
    S.setdefault("minute", "11:42")
    S["hour"] = S["minute"] if S.get("follow", True) else S["hour"]
    st.text_input("Ora", key="hour", on_change=lambda: S.__setitem__("follow", False))
    st.radio("Bersaglio", ["Venere", "Luna", "Tau A"], key="target")
    st.button("ok", key="ok")


def _send(at, **fields):
    """A request with these values, as the browser sends it (all the fields it has)"""
    from streamlit.proto.WidgetStates_pb2 import WidgetStates
    ws = WidgetStates()
    for k, v in fields.items():
        w = ws.widgets.add()
        w.id = at.button(key=k).proto.id if k == "ok" else (
            at.radio(key=k) if k == "target" else at.text_input(key=k)).proto.id
        if k == "ok":
            w.trigger_value = v
        else:
            w.string_value = v
    at._run(ws)
    assert not at.exception
    return at


def test_the_time_does_not_stop_when_a_press_leaves_as_the_minute_changes():
    """The browser had still 11:42 when another field was chosen: it was taken for a time written by hand."""
    from streamlit.testing.v1 import AppTest
    at = _send(AppTest.from_function(_clock_page, default_timeout=60).run(), hour="11:42", target="Venere")
    at.session_state["minute"] = "11:43"
    _send(at, hour="11:42", target="Luna")                        # the page moves the time to 11:43
    at.session_state["minute"] = "11:44"
    _send(at, hour="11:42", target="Tau A")                       # left before 11:43 arrived
    assert at.session_state["hour"] == "11:44" and "follow" not in at.session_state
    assert at.radio(key="target").value == "Tau A"
    at.session_state["minute"] = "11:45"
    _send(at, hour="11:43", target="Tau A", ok=True)
    assert at.session_state["hour"] == "11:45" and "follow" not in at.session_state


def test_a_time_written_by_hand_is_kept_even_if_it_is_the_one_of_before():
    from streamlit.testing.v1 import AppTest
    at = _send(AppTest.from_function(_clock_page, default_timeout=60).run(), hour="11:42", target="Venere")
    at.session_state["minute"] = "11:43"
    _send(at, hour="11:42", target="Luna")
    _send(at, hour="11:42", target="Luna", ok=False)              # nothing else changed: written by hand
    assert at.session_state["hour"] == "11:42" and at.session_state["follow"] is False
    _send(at, hour="09:15", target="Venere")
    assert at.session_state["hour"] == "09:15"


def test_field_of_a_page_not_there_is_not_a_choice():
    """Late values of the tab just left ran the on_change of its fields: the amplifier of a band was saved by itself."""
    from types import SimpleNamespace as N
    from streamlit.runtime.state.session_state import SessionState
    assert clicks._known_fields_only() and clicks._known_fields_only()

    class New(dict):
        widget_metadata = {"amp": N(value_type="string_value"), "stop": N(value_type="trigger_value")}

    def changed(wid, old):
        return SessionState._widget_changed(N(_new_widget_state=New(amp="SSPA", stop=True), _old_state=old), wid)
    assert not changed("amp", {})                                 # the server does not know the field
    assert changed("amp", {"amp": "TWT"})                         # chosen by the user
    assert changed("amp", {"amp": None})
    assert not changed("amp", {"amp": "SSPA"})
    assert changed("stop", {})                                    # a button always works


def test_amplifier_saved_for_a_band_is_shown_again_when_the_tab_is_reopened(tmp_path, monkeypatch):
    import json
    import os
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.setenv("EMELAB_TABS", "all")
    from streamlit.testing.v1 import AppTest
    from emelab import settings
    saved = {"24.048": {"kind": "TWT", "part": "RW1136", "maker": "Siemens"}}
    settings.save_settings(language="it", power_devices=saved)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300).run()
    for tab in ("⚡ RF Power", "🌙 Luna", "⚡ RF Power"):
        at.session_state["main_tab"] = tab
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        if "Power" in tab:
            at.selectbox(key="pw_band").set_value(24.048).run() if at.selectbox(key="pw_band").value != 24.048 else None
            assert at.radio(key="pw_kind").value == "TWT"
    now = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["power_devices"]
    assert now == saved


def test_a_page_just_finished_is_sent_whole_when_a_part_of_it_starts_again():
    """The timed refresh starts with the end of the page still to be sent: without its boxes the browser moved up what is
    below and wrote the refreshed parts over other boxes (GND Noise: the readings over a text, no chart)."""
    from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
    from streamlit.runtime.forward_msg_queue import ForwardMsgQueue
    clicks.install()

    def box(i, fragment=""):
        m = ForwardMsg()
        m.metadata.delta_path[:] = [0, i]
        m.delta.new_element.markdown.body = f"box {i}"
        m.delta.fragment_id = fragment
        return m

    def finished(how):
        m = ForwardMsg()
        m.script_finished = how
        return m
    q = ForwardMsgQueue()
    for m in (box(0), box(1, "live"), box(2), box(3, "measure"), box(4), finished(ForwardMsg.FINISHED_SUCCESSFULLY)):
        q.enqueue(m)
    q.clear(retain_lifecycle_msgs=True, fragment_ids_this_run=["live", "measure"])
    q.enqueue(box(1, "live"))
    sent = q.flush()
    assert [m.metadata.delta_path[1] for m in sent if m.HasField("delta")] == [0, 1, 2, 3, 4, 1]
    assert sent[5].script_finished == ForwardMsg.FINISHED_SUCCESSFULLY

    # a whole page that starts again takes the place of the one still waiting, as before
    q.enqueue(box(0))
    q.enqueue(finished(ForwardMsg.FINISHED_SUCCESSFULLY))
    q.clear(retain_lifecycle_msgs=True)
    assert [m.WhichOneof("type") for m in q.flush()] == ["script_finished"]
