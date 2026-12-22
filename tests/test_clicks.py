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
