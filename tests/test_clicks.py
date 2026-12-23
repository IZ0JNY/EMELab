"""A press that leaves together with the automatic refresh of a part of the page must be run once."""
from emelab import clicks


def _state(auto):
    from streamlit.proto.ClientState_pb2 import ClientState
    c = ClientState(is_auto_rerun=auto, fragment_id="f")
    a = c.widget_states.widgets.add()
    a.id, a.trigger_value = "button", True
    b = c.widget_states.widgets.add()
    b.id, b.double_value = "number", 3.5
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
    assert got == [["number"], ["button", "number"], None]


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
