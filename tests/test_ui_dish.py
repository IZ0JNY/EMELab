"""🎯 Tracking and 🧭 Encoder pages: without a controller nothing is invented; with one (a test-only controller made of
numbers) the page shows its readings, and STOP takes the control away."""
import time

import pytest

from emelab import dish
from tests.fake_dish import FakeController

APP = """
import streamlit as st
from emelab import db, i18n, ui, ui_dish
i18n.set_lang(LANG)
D = db.DB()
ui_dish.sidebar_stop()
ui._pointing_tab(D)
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import db
    D = db.DB()
    D.save_station(callsign="T3ST", locator="JN61PM", lat=41.525, lon=13.274, height_m=100)
    d = dish.DishControl()
    d.pages = lambda: None
    monkeypatch.setattr(dish, "_one", d)
    yield d
    d.disconnect()
    from emelab import i18n
    i18n.set_lang("it")


def _run(lang="it", page=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_string(APP.replace("LANG", repr(lang)), default_timeout=40)
    if page:
        at.session_state["dish_page"] = page
    return at.run()


@pytest.mark.parametrize("lang", ["it", "en"])
def test_without_controller_no_numbers_and_no_commands(env, lang):
    at = _run(lang)
    assert not at.exception
    b = {x.key: x for x in at.button}
    assert not b["dish_estop_b"].disabled
    for k in ("dish_arm", "dish_go", "dish_park", "dish_stow", "dish_jaz1"):
        assert b[k].disabled, k
    assert not _run(lang, "enc").exception and not _run(lang, "err").exception


@pytest.mark.parametrize("lang", ["it", "en"])
def test_page_with_controller(env, lang):
    f = FakeController(speed=20)
    try:
        env.connect(host="127.0.0.1", tcp_port=f.port)
        at = _run(lang)
        assert not at.exception
        b = {x.key: x for x in at.button}
        assert b["dish_arm"].disabled and "dish_lim_ok" in b                    # limits first
        assert [next(x for x in at.number_input if x.key == "dish_lim_" + k).value for k in ("az0", "az1", "el0", "el1")] == [80, 210, -1, 90]
        for k, v in (("dish_lim_el0", 0.0), ("dish_lim_el1", 90.0)):
            next(x for x in at.number_input if x.key == k).set_value(v)
        at.run()
        next(x for x in at.button if x.key == "dish_lim_ok").click()
        at.run()
        assert env.own_limits()["az"] == [80, 210] and env.own_limits()["el"] == [0, 90]
        time.sleep(max(0.0, env._settle - time.monotonic()) + 0.1)               # limits just written: axes given time to be still
        next(x for x in at.button if x.key == "dish_arm").click()
        at.run()
        assert env.armed and f.positions == []
        at.run()                                                                # the other boxes follow by themselves
        next(x for x in at.button if x.key == "dish_jaz1").click()
        at.run()
        t0 = time.time()
        while env.motion and time.time() - t0 < 5:
            time.sleep(0.05)
        assert f.pos[2] == pytest.approx(120.1, abs=.02) and len(f.positions) == 1
        assert any(x.key == "dish_estop_b3" for x in at.button), (env.armed, env.message)                 # also in the sidebar
        next(x for x in at.button if x.key == "dish_estop_b").click()
        at.run()
        assert not env.armed and f.stops >= 1
        assert not _run(lang, "enc").exception
        assert not at.exception
    finally:
        env.disconnect()
        f.close()


def test_charts_are_about_the_chosen_target_during_a_step_by_hand(env):
    from types import SimpleNamespace
    from emelab import ui_dish
    ui_dish._st.session_state["dish_target"] = "radec"
    try:
        assert ui_dish._shown(SimpleNamespace(motion={"kind": "goto", "key": "point"})) == "radec"
        assert ui_dish._shown(SimpleNamespace(motion=None)) == "radec"
        assert ui_dish._shown(SimpleNamespace(motion={"kind": "track", "key": "sun"})) == "sun"
    finally:
        del ui_dish._st.session_state["dish_target"]


def _svg(img):
    import base64
    import re
    return base64.b64decode(re.search(r"base64,([^\"]+)", img)[1]).decode()


def test_azimuth_drawing_turned_to_where_one_looks():
    import re

    from emelab import dials

    def seen(up):
        s = _svg(dials.dial(100., (80., 210.), up=up))
        at = {n: (float(x), float(y)) for x, y, n in re.findall(r'<text x="([\d.]+)" y="([\d.]+)"[^>]*>(\w+)</text>', s)}
        return at, float(re.search(r"rotate\((-?[\d.]+)\)", s)[1])
    n, rn = seen(0)
    assert n["N"][1] < n["S"][1] and n["E"][0] > n["W"][0] and rn == 10
    s, rs = seen(180)
    assert s["S"][1] < s["N"][1] and s["E"][0] < s["W"][0] and rs == -170
    e, _ = seen(90)
    assert e["E"][1] < e["W"][1] and e["S"][0] > e["N"][0]


def test_view_turns_only_the_drawing(env):
    from emelab import settings
    f = FakeController(speed=20)
    try:
        env.connect(host="127.0.0.1", tcp_port=f.port)
        at = _run()

        def state():
            return dict(env.off), env.own_limits(), env.armed, list(f.positions), list(f.writes)

        def saved():
            return settings.load_settings()["dish_view_up"]
        before = state()
        next(x for x in at.button if x.key == "dish_view_l").click()
        at.run()
        assert not at.exception and saved() == 345
        next(x for x in at.number_input if x.key == "dish_view").set_value(180)
        at.run()
        assert saved() == 180
        next(x for x in at.button if x.key == "dish_view_n").click()
        at.run()
        assert saved() == 0 and state() == before
    finally:
        f.close()


def test_an_old_refusal_goes_away_with_the_next_command(env):
    f = FakeController(speed=20)
    try:
        env.connect(host="127.0.0.1", tcp_port=f.port)
        env.confirm_limits((80, 210), (-1, 90))
        at = _run()

        def press():
            next(x for x in at.button if x.key == "dish_arm").click()
            at.run()
            assert not at.exception
        env._settle = time.monotonic() + 60
        press()
        assert not env.armed and "riprova" in at.session_state["dish_no"]
        env._settle = 0.0
        press()
        assert env.armed and "dish_no" not in at.session_state
    finally:
        f.close()
