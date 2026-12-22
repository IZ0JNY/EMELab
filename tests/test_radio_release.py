# SPDX-License-Identifier: GPL-3.0-or-later
"""EMELab lets go of the IC-9700's network (22/12/2026: it kept «Display for IC-705/905/9700» out)."""
import threading
import time

import pytest
from streamlit.testing.v1 import AppTest

from emelab import icom, icom_lan, settings
from tests.fake_icom_lan import FakeRadio


@pytest.fixture
def radio(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    r = FakeRadio()
    monkeypatch.setattr(icom_lan.get, "__defaults__", (r.port, r.civ_port))
    settings.save_settings(lang="it", radio_source="lan", radio_lan_host="127.0.0.1", radio_lan_user=r.user,
                           radio_lan_password=r.password, radio_lan_port=r.port, radio_scope=False)
    icom_lan.allow()
    yield r
    icom_lan.allow()
    r.stop()


def _window():
    def page():
        from emelab import ui_radio
        ui_radio.tab()
    at = AppTest.from_function(page, default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _again(at):
    """The next automatic refresh of a window."""
    if "rad_state" in at.session_state:
        del at.session_state["rad_state"]
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def _free(radio):
    """The radio got a regular goodbye: token given back and both streams closed."""
    time.sleep(0.2)
    return icom_lan.current() is None and 0x01 in radio.token_magics and {radio.ctrl, radio.civ} <= set(radio.closed)


def test_another_source_frees_the_network_at_once_in_every_window(radio):
    a, b = _window(), _window()
    assert icom_lan.current()
    a.radio(key="rad_src").set_value("wsjtx").run()
    assert _free(radio)
    _again(b)                                       # the other window follows, it does not take the LAN back
    assert b.radio(key="rad_src").value == "wsjtx" and icom_lan.current() is None
    assert settings.load_settings()["radio_source"] == "wsjtx"
    b.radio(key="rad_src").set_value("lan").run()   # and back, without a restart
    assert icom_lan.current()


def test_disconnect_holds_until_reconnect(radio):
    a, b = _window(), _window()
    a.button(key="rad_lan_off").click().run()
    assert _free(radio)
    for w in (a, b, a):
        _again(w)
        assert icom_lan.current() is None and w.button(key="rad_lan_off").disabled
    ok, msg = icom.write(settings.load_settings(), "power_pct", 5)      # nor does a command (Radio or CW tab)
    assert not ok and "Ricollega" in msg and icom_lan.current() is None
    a.radio(key="rad_src").set_value("wsjtx").run()                     # nor choosing the LAN again
    a.radio(key="rad_src").set_value("lan").run()
    assert icom_lan.current() is None
    icom_lan._RELEASED = False                                          # EMELab started again
    c = _window()
    assert icom_lan.current() is None
    c.button(key="rad_lan_re").click().run()
    assert icom_lan.current() and not c.button(key="rad_lan_off").disabled


def test_a_reading_under_way_does_not_reopen_the_session(radio):
    old, stop = settings.load_settings(), threading.Event()     # a window still holding the settings of before

    def reads():
        while not stop.is_set():
            icom.read(old)
    t = threading.Thread(target=reads)
    t.start()
    try:
        time.sleep(1.0)
        assert icom_lan.current()
        icom_lan.release()
        time.sleep(1.0)
        assert icom_lan.current() is None
    finally:
        stop.set()
        t.join(5)


def test_wsjtx_only_never_touches_the_network(radio, monkeypatch):
    settings.save_settings(radio_source="wsjtx")
    monkeypatch.setattr(icom_lan, "get", lambda *a, **k: pytest.fail("LAN"))
    _again(_window())
    assert not radio.peer


def test_the_first_source_is_wsjtx(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    assert _window().radio(key="rad_src").value == "wsjtx"


def test_wsjtx_only_is_the_default_once(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import settings, ui_radio
    settings.save_settings(radio_source="lan", radio_lan_host="10.0.0.9", radio_lan_user="u", radio_lan_password="p")
    ui_radio.wsjtx_by_default()
    s = settings.load_settings()
    assert s["radio_source"] == "wsjtx" and (s["radio_lan_host"], s["radio_lan_user"], s["radio_lan_password"]) == ("10.0.0.9", "u", "p")
    settings.save_settings(radio_source="lan")                    # chosen again by the user: it stays
    ui_radio.wsjtx_by_default()
    assert settings.load_settings()["radio_source"] == "lan"
    settings.save_settings(radio_source="rigctld", radio_wsjtx_default=False)
    ui_radio.wsjtx_by_default()
    assert settings.load_settings()["radio_source"] == "rigctld"
