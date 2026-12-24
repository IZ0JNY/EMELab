import math
import random
from datetime import datetime
from types import SimpleNamespace

import pytest

from emelab import i18n, recenter as rc
from emelab import rotor


@pytest.fixture(autouse=True)
def _italian():
    old = i18n._lang
    i18n.set_lang("it")
    yield
    i18n.set_lang(old)


def response_db(off_az_sky, off_el, hpbw, y_db, moon_az=0.0, moon_el=0.0):
    """Total power (dB over cold sky) with the beam at (off_az_sky, off_el) and the Moon at (moon_az, moon_el)."""
    w = rc.width_deg(hpbw)
    r2 = (off_az_sky - moon_az) ** 2 + (off_el - moon_el) ** 2
    ex = (10 ** (y_db / 10) - 1) * math.exp(-4 * math.log(2) * r2 / w ** 2)
    return 10 * math.log10(1 + ex)


@pytest.mark.parametrize("hpbw,y", [(0.875, 2.4), (0.365, 2.4), (0.186, 1.0)])
@pytest.mark.parametrize("maz,mel", [(0.0, 0.0), (0.05, -0.03), (-0.12, 0.08)])
def test_analyse_finds_the_moon(hpbw, y, maz, mel):
    d = rc.step_deg(hpbw)
    pts = {}
    for name, sa, se in rc.PLAN:
        pts[name] = {"db": response_db(sa * d, se * d, hpbw, y, maz, mel), "sem": 0.002}
    res = rc.analyse(pts, d, d, y, rc.width_deg(hpbw))
    assert res["ok"]
    assert res["az"] == pytest.approx(maz, abs=0.002)
    assert res["el"] == pytest.approx(mel, abs=0.002)


def test_flat_cross_is_refused():
    pts = {name: {"db": 0.0, "sem": 0.01} for name, _, _ in rc.PLAN}
    res = rc.analyse(pts, 0.1, 0.1, 2.4)
    assert not res["ok"] and res["az"] == 0.0


def test_moon_far_outside_is_clipped():
    hpbw, y = 0.365, 2.4
    d = rc.step_deg(hpbw)
    pts = {n: {"db": response_db(sa * d, se * d, hpbw, y, 0.6, 0.0), "sem": 0.001} for n, sa, se in rc.PLAN}
    res = rc.analyse(pts, d, d, y)
    assert not res["az_info"]["ok"] and res["az"] == pytest.approx(1.5 * d, abs=0.001)


def test_steps_and_thresholds_for_ivans_dish():
    assert rc.step_deg(0.875) == 0.25
    assert 0.15 <= rc.step_deg(0.365) <= 0.18
    assert rc.drop_for_echo_loss(0.875, 2.4) == pytest.approx(0.17, abs=0.02)
    assert rc.drop_for_echo_loss(0.365, 2.4) == pytest.approx(0.09, abs=0.02)
    assert rc.moon_y_db(47.088) == 1.0 and rc.dwell_s(1.0) > rc.dwell_s(2.4)


def test_dropwatch():
    w = rc.DropWatch(drop_db=0.1)
    assert w.due(0) == "nessuna croce ancora"
    w.set_ref(5.0, now=0)
    w.feed(4.95)
    assert w.due(10) is None
    w.feed(4.85)
    assert w.due(20) is None
    w.feed(4.8)
    assert "sceso" in w.due(30)
    w.feed(5.0)
    assert w.due(40) is None
    assert "minuti" in w.due(rc.EVERY_S + 1)


class FakeDish:
    """DriverDish + radiometer: the Moon sits at (moon_az_axis, moon_el) in dish offsets."""

    def __init__(self, el, hpbw, y, moon_az_axis, moon_el, off_az=0.0, off_el=0.0, drift_db_s=0.0):
        self.el, self.hpbw, self.y = el, hpbw, y
        self.moon = (moon_az_axis, moon_el)
        self.off = [off_az, off_el]
        self.t = 0.0
        self.drift = drift_db_s
        self.sent = []

    def status(self):
        return {"tracking": True, "moving": False, "off_az": self.off[0], "off_el": self.off[1], "dish_el": self.el}

    def send(self, cmds, host, port):
        for c in cmds:
            sign = 1 if c[2] == "+" else -1
            self.off[0 if c.startswith("ao") else 1] += sign * float(c[3:])
            self.sent.append(c)
        return ["ok"] * len(cmds)

    def sleep(self, s):
        self.t += s
        rotor._state["last_t"] -= s          # the rotor's minimum interval passes with the fake clock

    def measure(self, t0, t1):
        c = math.cos(math.radians(self.el))
        db = response_db((self.off[0] - self.moon[0]) * c, self.off[1] - self.moon[1], self.hpbw, self.y)
        return {"db": db + self.drift * self.t + random.gauss(0, 0.003), "sem": 0.003}


@pytest.mark.parametrize("drift", [0.0, 0.002])
def test_cross_runs_and_returns_home(monkeypatch, drift):
    random.seed(1)
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=40.0, hpbw=0.365, y=2.4, moon_az_axis=0.06, moon_el=-0.04, off_az=0.1, off_el=-0.1,
                  drift_db_s=drift)
    # the Moon relative to where DriverDish points now (offset included)
    fd.moon = (fd.off[0] + 0.06, fd.off[1] - 0.04)
    cr = rc.Cross(hpbw_deg=0.365, get_status=fd.status, y_db=2.4, measure=fd.measure, send=fd.send, sleep=fd.sleep,
                  settle_s=0.0)
    cr.run()
    assert cr.state == "fatta", cr.error
    assert fd.off == pytest.approx([0.1, -0.1], abs=1e-6)          # back where it started
    assert cr.result["az"] == pytest.approx(0.06, abs=0.01)
    assert cr.result["el"] == pytest.approx(-0.04, abs=0.01)
    assert all(abs(float(c[3:])) <= rotor.MAX_STEP_DEG for c in fd.sent)


def test_cross_waits_while_transmitting(monkeypatch):
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=30.0, hpbw=0.875, y=2.4, moon_az_axis=0.0, moon_el=0.0)
    tx = {"n": 0}

    def transmitting():                       # TX for the first few checks of every point
        tx["n"] += 1
        return tx["n"] % 5 in (1, 2)
    cr = rc.Cross(hpbw_deg=0.875, get_status=fd.status, y_db=2.4, measure=fd.measure, send=fd.send, sleep=fd.sleep,
                  transmitting=transmitting, settle_s=0.0)
    cr.run()
    assert cr.state == "fatta", cr.error


def test_cross_stops_on_error_and_returns(monkeypatch):
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=30.0, hpbw=0.875, y=2.4, moon_az_axis=0.0, moon_el=0.0)
    n = {"k": 0}

    def measure(t0, t1):
        n["k"] += 1
        return fd.measure(t0, t1) if n["k"] < 4 else None
    cr = rc.Cross(hpbw_deg=0.875, get_status=fd.status, y_db=2.4, measure=measure, send=fd.send, sleep=fd.sleep,
                  settle_s=0.0)
    cr.run()
    assert cr.state == "errore" and "radiometro" in cr.error
    assert fd.off == pytest.approx([0.0, 0.0], abs=1e-6)


@pytest.mark.parametrize("flip", [False, True])
def test_correction_is_verified(monkeypatch, flip):
    random.seed(2)
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=35.0, hpbw=0.365, y=2.4, moon_az_axis=0.08, moon_el=0.05)
    cr = rc.Cross(hpbw_deg=0.365, get_status=fd.status, y_db=2.4, measure=fd.measure, send=fd.send, sleep=fd.sleep,
                  settle_s=0.0)
    cr.run()
    assert cr.state == "fatta"
    if flip:                                  # ao/eo with the opposite sign of what EMELab thinks
        cr.result = dict(cr.result, az=-cr.result["az"], el=-cr.result["el"])
    v = rc.Verify(cr)
    v.run()
    assert v.state == "fatta", v.error
    assert v.verdict["ok"] is (not flip)
    if flip:
        assert "invertito" in v.verdict["msg"]


def test_raster_finds_the_moon_and_returns(monkeypatch):
    random.seed(3)
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=40.0, hpbw=0.365, y=2.4, moon_az_axis=-1.3, moon_el=0.7)
    ra = rc.Raster(hpbw_deg=0.365, get_status=fd.status, y_db=2.4, measure=fd.measure, send=fd.send, sleep=fd.sleep,
                   settle_s=0.0)
    ra.run()
    assert ra.state == "fatta", ra.error
    assert len(ra.cells) == 81 and fd.off == pytest.approx([0.0, 0.0], abs=1e-6)
    assert ra.result["ok"], ra.result["why"]
    assert ra.result["az"] == pytest.approx(-1.3, abs=0.15)
    assert ra.result["el"] == pytest.approx(0.7, abs=0.15)
    v = rc.Verify(ra)
    v.run()
    assert v.verdict["ok"], v.verdict


def test_raster_skips_points_beyond_the_limit(monkeypatch):
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=30.0, hpbw=0.875, y=2.4, moon_az_axis=0.6, moon_el=0, off_az=0.6)
    fd.moon = (1.0, 0.0)
    ra = rc.Raster(hpbw_deg=0.875, get_status=fd.status, y_db=2.4, measure=fd.measure, send=fd.send, sleep=fd.sleep,
                   settle_s=0.0)
    ra.run()
    assert ra.state == "fatta", ra.error
    assert all(abs(0.6 + c["az"]) <= 2.0 + 1e-9 for c in ra.cells) and len(ra.cells) == 7 * 9
    assert fd.off == pytest.approx([0.6, 0.0], abs=1e-6)


def test_dropwatch_every_5_min():
    w = rc.DropWatch(every_s=300)
    w.set_ref(5.0, now=0)
    assert w.due(299) is None and "minuti" in w.due(301)


@pytest.mark.parametrize("hpbw,y", [(0.875, 2.4), (0.365, 2.4), (0.186, 1.0)])
def test_tight_mesh_centres_and_stays_within_half_degree(monkeypatch, hpbw, y):
    random.seed(5)
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=30.0, hpbw=hpbw, y=y, moon_az_axis=0.04, moon_el=-0.03, off_az=0.1)
    fd.moon = (0.14, -0.03)
    me = rc.Mesh(hpbw_deg=hpbw, get_status=fd.status, y_db=y, measure=fd.measure, send=fd.send, sleep=fd.sleep,
                 settle_s=0.0)
    me.run()
    assert me.state == "fatta", me.error
    assert len(me.cells) == 25 and fd.off == pytest.approx([0.1, 0.0], abs=1e-6)
    assert me.limit == rotor.OFFSET_LIMIT_DEG
    assert me.result["az"] == pytest.approx(0.04, abs=0.015)
    assert me.result["el"] == pytest.approx(-0.03, abs=0.015)
    v = rc.Verify(me)
    v.run()
    assert v.verdict["ok"], v.verdict


def test_durations():
    assert rc.duration_s("cross", 0.365, 2.4) < rc.duration_s("mesh", 0.365, 2.4) < rc.duration_s("raster", 0.365, 2.4)


def test_steps_of_a_map_do_not_move_the_useful_window(monkeypatch):
    """The hours of the useful window changed by minutes at every step of the map (23/12)."""
    job = rc.Raster(0.35, lambda: {}, 2.4, lambda a, b: {})
    monkeypatch.setattr(rc, "_ACTIVE", [job])
    monkeypatch.setattr(rc.dish.get(), "off", {"az": -1.8, "el": 1.4})
    job.base, job.state = (0.2, -0.1), "in corso"
    assert rc.steady_offset() == (0.2, -0.1)                  # also with a step half written (offset yes, count not yet)
    job.state = "fatta"                                       # the correction sent with «Applica» stays: it counts
    assert rc.steady_offset() == (-1.8, 1.4)


@pytest.mark.parametrize("cls", [rc.Raster, rc.Mesh])
def test_axis_numbers_have_room_in_the_low_chart(cls, monkeypatch):
    """While a correction is checked the chart is 150 px high: nine numbers on the EL axis ran into each other (23/12)."""
    from emelab import ui_recenter
    figs = []
    monkeypatch.setattr(ui_recenter, "st", SimpleNamespace(plotly_chart=lambda fig, **k: figs.append(fig)))
    job = cls(0.352, lambda: {}, 2.4, lambda a, b: {})
    job.cells = [{"az": a, "el": e, "db": -a * a - e * e} for a, e in job.grid_points()]
    for h in (150, 215):
        ui_recenter._heatmap(job, h)
    for fig in figs:
        y = fig.layout.yaxis
        numbers = int((y.range[1] - y.range[0]) / y.dtick) + 1
        assert (fig.layout.height - 72) / numbers >= 15


@pytest.mark.parametrize("cls", [rc.Mesh, rc.Cross])
def test_after_a_good_correction_the_noise_is_watched(cls, monkeypatch):
    """The reference was never taken after a good check, so «time for a check» could never come (23/12)."""
    from emelab import ui_recenter
    said = []
    page = SimpleNamespace(**{k: (lambda t, k=k: said.append((k, t))) for k in ("success", "warning", "info", "caption")})
    monkeypatch.setattr(ui_recenter, "st", page)
    monkeypatch.setattr(ui_recenter, "_transmitting", lambda: False)
    job = cls(0.352, lambda: {}, 2.4, lambda a, b: {})
    job.target, job.state = "moon", "fatta"
    ver = rc.Verify(job)
    ver.state, ver.after, ver.verdict = "fatta", {"db": -45.7}, {"ok": True, "msg": "di nuovo centrati"}
    watch = rc.DropWatch()
    rad = SimpleNamespace(alive=True, window=lambda s: {"db": -46.0})
    assert not ui_recenter._watch(watch, rad, 0.352, 2.4, "moon")            # nothing before the first correction
    ui_recenter._verdict(job, ver, watch)
    assert watch.ref_db == -45.7
    said.clear()
    assert not ui_recenter._watch(watch, rad, 0.352, 2.4, "sun") and not said      # another target: another noise
    assert ui_recenter._watch(watch, rad, 0.352, 2.4, "moon") and said[-1][0] == "caption"
    watch.fed_t = 0.0
    assert ui_recenter._watch(watch, rad, 0.352, 2.4, "moon") and said[-1][0] == "warning"      # down twice in a row
    ui_recenter._verdict(job, ver, watch)                                    # drawn again: the same reference
    assert watch.low == 2


def test_the_chart_keeps_its_place_when_the_watch_line_comes_and_goes(monkeypatch):
    """The line «Centrato … min fa» above the chart must not shift it: the browser would build it again."""
    from streamlit.testing.v1 import AppTest
    from emelab import ui_recenter as ur
    job = rc.Cross.__new__(rc.Cross)
    job.__dict__.update(state="fatta", points={"C1": {"db": 0.0}, "AZ+": {"db": 0.1}}, hpbw_deg=0.35, error="", step="", halted=False,
                        move_times=[], result={"az": 0.01, "el": 0.0, "ok": True, "drift_db": 0.0, "d_sky": 1.0, "d_az": 1.0})
    monkeypatch.setattr(ur, "_jobs", lambda j={"job": job, "verify": None, "watch": SimpleNamespace(), "shut": False}: j)
    monkeypatch.setattr(ur, "_why_not", lambda *a: None)
    monkeypatch.setattr(ur, "showing", lambda: True)
    monkeypatch.setattr(ur.active, "band_ghz", lambda D: 24.048)

    def place(line):
        monkeypatch.setattr(ur, "_watch", lambda *a: bool(line and ur.st.caption("Centrato 1 min fa") is not None))
        at = AppTest.from_string("from emelab import ui_recenter as u\nu._panel.__wrapped__(None, 0.35, 'moon')", default_timeout=30).run()
        assert not at.exception
        assert bool(at.caption) == line

        def walk(node, path):
            block = getattr(node, "proto", None)
            if "rc_map" in str(getattr(block, "id", "")) or "rc_map" in str(block)[:300]:
                yield path
            for i, c in getattr(node, "children", {}).items():
                yield from walk(c, path + (i,))
        found = list(walk(at.main, ()))
        assert found
        return min(found, key=len)
    assert place(False) == place(True)
