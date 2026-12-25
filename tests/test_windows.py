"""EMELab on several monitors: extra windows of the same server, the STOP in each, places kept for the next start."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from emelab import desktop, dish, settings, windows
from tests.fake_dish import FakeController

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_RENDER", "open")
    monkeypatch.setenv("EMELAB_DESKTOP", "window")
    monkeypatch.setattr(windows, "_tabs", {})
    settings.save_settings(language="it")
    return tmp_path


def _app(tab=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "emelab_main.py"), default_timeout=90)
    if tab:
        at.query_params["w"], at.query_params["tab"] = "2", tab
    return at.run()


def _keys(at):
    return {b.key for b in at.button}


def test_extra_window_opens_on_its_tab_and_keeps_it(cfg):
    at = _app("moon")
    assert not at.exception and "Luna" in at.session_state["main_tab"]
    assert "update_info" not in at.session_state                  # pop-ups are left to the main window
    assert json.loads((cfg / "windows" / "tab-2.json").read_text(encoding="utf-8"))["tab"] == "moon"
    at.session_state["main_tab"] = "📡 Log QSO"
    at.run()
    assert not at.exception and at.query_params["tab"] in ("log", ["log"])


def test_picking_a_tab_asks_the_desktop_for_a_window(cfg):
    at = _app()
    assert not at.exception
    next(g for g in at.get("button_group") if g.key == "win_pick").set_value("live").run()
    assert not at.exception and at.session_state["win_pick"] is None
    (f,) = (cfg / "windows").glob("open-*.json")
    assert json.loads(f.read_text(encoding="utf-8")) == {"tab": "live"}


def test_stop_in_every_window_while_the_motors_are_enabled(cfg, monkeypatch):
    f, d = FakeController(), dish.DishControl()
    d.pages = lambda: None
    monkeypatch.setattr(dish, "_one", d)
    try:
        d.connect(host="127.0.0.1", tcp_port=f.port)
        d.confirm_limits((80, 210), (-1, 90))
        assert "dish_estop_b3" not in _keys(_app("moon"))
        for _ in range(50):                                      # just connected: it wants to see the dish still first
            try:
                d.arm()
                break
            except dish.DishError:
                time.sleep(0.2)
        assert "dish_estop_b3" in _keys(_app())
        at = _app("moon")
        next(b for b in at.button if b.key == "dish_estop_b3").click().run()
        assert not at.exception and not d.armed and f.stops
    finally:
        d.disconnect()


def test_settings_survive_many_writers(cfg):
    settings.save_settings(keep=1)
    bad = []

    def work(n):
        for i in range(30):
            settings.save_settings(**{f"k{n}": i})
            if settings.load_settings().get("keep") != 1:
                bad.append(n)
    ts = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not bad and settings.load_settings() == {"language": "it", "keep": 1, **{f"k{n}": 29 for n in range(4)}}


def test_free_monitor():
    m = [[0, 0, 1920, 1080], [1920, 0, 3840, 1080], [-1920, 0, 0, 1080]]
    assert desktop.free_monitor(m, [[10, 10, 1500, 900]]) == m[1]
    assert desktop.free_monitor(m, [[10, 10, 1500, 900], [1912, -8, 3848, 1088]]) == m[2]
    assert desktop.free_monitor(m[:1], [[10, 10, 1500, 900]]) is None


class _Event(list):
    def __iadd__(self, f):
        self.append(f)
        return self

    def wait(self, t):
        return True


class _Window:
    def __init__(self, url=""):
        self.url, self.title, self.events = url, "", SimpleNamespace(closed=_Event(), shown=_Event())

    def set_title(self, t):
        self.title = t

    def destroy(self):
        for f in self.events.closed:
            f()


def _wait(what, s=10, show=lambda: ""):
    t0 = time.monotonic()
    while not what():
        assert time.monotonic() - t0 < s, show()
        time.sleep(0.05)


def test_windows_come_back_unless_closed_by_hand(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "win_place", lambda w: {"rect": [1, 2, 3, 4], "max": False})
    monkeypatch.setattr(desktop, "win_set_place", lambda w, p: None)
    monkeypatch.setattr(desktop, "win_rect", lambda w: [0, 0, 100, 100])
    monkeypatch.setattr(desktop, "win_monitors", lambda: [[0, 0, 1000, 800]])
    monkeypatch.setattr(desktop, "win_set_icon", lambda t: None)

    def start():
        made = []
        view = SimpleNamespace(create_window=lambda title, url, **k: made.append(_Window(url)) or made[-1])
        w = desktop.Windows(view, _Window(), "http://x", tmp_path)
        t = threading.Thread(target=w.run, daemon=True)
        t.start()
        return w, made, t
    w, made, t = start()
    for tab in ("live", "moon"):
        windows.write_json(tmp_path / f"open-{tab}.json", {"tab": tab})
        _wait(lambda: any(tab in m.url for m in made))
    windows.write_json(tmp_path / "tab-2.json", {"tab": "log", "title": "📡 Log QSO"})     # another tab chosen there
    _wait(lambda: made[0].title == "📡 Log QSO — EMELab")
    made[1].destroy()                                            # closed by hand: the rest goes on
    assert t.is_alive() and list(w.open) == ["2"]
    w.main.destroy()                                             # the main one: everything closes
    t.join(5)
    _wait(lambda: not w.open)
    w, made, t = start()
    _wait(lambda: made)
    time.sleep(0.3)
    assert [m.url for m in made] == ["http://x/?w=2&tab=log"]
    w.main.destroy()
    t.join(5)


@pytest.mark.skipif(os.name != "nt", reason="real windows: only on Windows")
def test_real_windows(tmp_path):
    """The program itself: a second window opens, is moved, is closed alone, and comes back in its place."""
    import ctypes
    u = ctypes.windll.user32
    env = {**os.environ, "APPDATA": str(tmp_path)}
    for k in ("EMELAB_CONFIG", "EMELAB_RENDER", "PYTEST_CURRENT_TEST"):
        env.pop(k, None)
    folder = tmp_path / "EMELab" / "windows"

    def state():
        for _ in range(20):                                      # Windows refuses it in the instant it is being replaced
            d = windows.read_json(folder / "state.json", {})
            if d or not (folder / "state.json").exists():
                break
            time.sleep(0.02)
        return d or {}

    def tops(pid):
        out, kind = {}, ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

        def each(h, _):
            p, t = ctypes.c_ulong(), ctypes.create_unicode_buffer(200)
            u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(p))
            u.GetWindowTextW(ctypes.c_void_p(h), t, 200)
            if p.value == pid and u.IsWindowVisible(ctypes.c_void_p(h)) and "EMELab" in t.value:
                out[t.value] = h
            return 1
        u.EnumWindows(kind(each), 0)
        return out

    def close(pid, extra):
        for t, h in tops(pid).items():
            if t.startswith("EMELab —") != extra:
                u.PostMessageW(ctypes.c_void_p(h), 0x0010, None, None)              # WM_CLOSE

    def start():
        return subprocess.Popen([sys.executable, "-m", "emelab.desktop"], cwd=ROOT, env=env)
    p = start()
    try:
        _wait(lambda: state().get("main"), 120)                                      # server up, places being noted
        windows.write_json(folder / "open-a.json", {"tab": "moon"})
        _wait(lambda: any("Luna" in t or "Moon" in t for t in tops(p.pid)), 90)      # its page is up: title from the tab
        _wait(lambda: len(state().get("open", [])) == 1, 20)
        close(p.pid, extra=True)
        _wait(lambda: len(tops(p.pid)) == 1 and state().get("open") == [], 20)
        assert p.poll() is None                                                      # EMELab goes on
        windows.write_json(folder / "open-b.json", {"tab": "moon"})
        _wait(lambda: any("Luna" in t or "Moon" in t for t in tops(p.pid)), 90)
        h = next(h for t, h in tops(p.pid).items() if "Luna" in t or "Moon" in t)
        assert u.IsZoomed(ctypes.c_void_p(h))                                        # opened full screen
        u.ShowWindow(ctypes.c_void_p(h), 9)                                          # as the user: restore, then drag
        time.sleep(1)
        u.SetWindowPos(ctypes.c_void_p(h), None, 40, 60, 960, 640, 0x0014)
        _wait(lambda: [o["place"]["rect"][:2] for o in state().get("open", [])] == [[40, 60]], 20, state)
        saved = state()["open"]
        main = next(h for t, h in tops(p.pid).items() if t.startswith("EMELab —"))
        u.SetWindowPos(ctypes.c_void_p(main), None, 70, 30, 940, 650, 0x0014)
        time.sleep(1)
        u.ShowWindow(ctypes.c_void_p(main), 3)                                       # the user makes it full screen
        _wait(lambda: state().get("main") == {"rect": [70, 30, 1010, 680], "max": True}, 20, state)
        close(p.pid, extra=False)
        assert p.wait(40) == 0
        p = start()
        _wait(lambda: any("Luna" in t or "Moon" in t for t in tops(p.pid)), 150)
        time.sleep(2)
        assert state()["open"] == saved
        main = next(h for t, h in tops(p.pid).items() if t.startswith("EMELab —"))
        assert u.IsZoomed(ctypes.c_void_p(main))                                     # as it was left, not small in the middle
        assert state()["main"] == {"rect": [70, 30, 1010, 680], "max": True}
        u.ShowWindow(ctypes.c_void_p(main), 9)
        _wait(lambda: state()["main"] == {"rect": [70, 30, 1010, 680], "max": False}, 20, state)
        close(p.pid, extra=False)
        assert p.wait(40) == 0
    finally:
        if p.poll() is None:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
