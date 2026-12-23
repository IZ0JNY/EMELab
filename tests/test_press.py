"""Buttons and switches that broke the page when pressed (found by pressing every one of them, 23/12/2026)."""
import pytest

pytest.importorskip("erfa")
from streamlit.testing.v1 import AppTest


def test_gpsdo_nmea_read_shows_the_result(tmp_path, monkeypatch):
    """The result was stored under the button's own key, which Streamlit refuses: «Read» always gave an error."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import gpsdo
    monkeypatch.setattr(gpsdo, "serial_ports", lambda: [("COM9", "NMEA")])
    monkeypatch.setattr(gpsdo, "read_serial", lambda *a: {"sentences": 4, "fix": True, "sats_used": 9, "sats_seen": 12,
                                                          "utc": "17:00:00"})

    def page():
        from emelab import ui_gpsdo
        ui_gpsdo._status_box({})
    at = AppTest.from_function(page, default_timeout=60).run()
    at.button(key="gp_nmea_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("17:00:00" in i.value for i in at.info)


def test_nanoham_hide_switch_is_one_setting_on_two_pages(tmp_path, monkeypatch):
    """Measures and charts have the same switch: each kept its own value and they switched each other back for ever,
    with the page frozen."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))

    def page():
        from emelab import ui_nanoham
        cfg = ui_nanoham.load_cfg()
        ui_nanoham._hide_toggle(cfg, "nh_hide_off")
        ui_nanoham._hide_toggle(cfg, "nh_hide_off_g")
    from emelab import ui_nanoham
    at = AppTest.from_function(page, default_timeout=20).run()
    for key, want in (("nh_hide_off", False), ("nh_hide_off_g", True), ("nh_hide_off_g", False), ("nh_hide_off", True)):
        at.toggle(key=key).set_value(want).run()
        assert not at.exception
        assert [t.value for t in at.toggle] == [want, want] and ui_nanoham.load_cfg()["hide_off"] is want
