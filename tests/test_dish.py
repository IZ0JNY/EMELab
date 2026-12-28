"""EMELab driving the dish: the protections are tried one by one on a controller made of numbers (fake_dish)."""
import json
import struct
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from emelab import dish, rotor, settings
from emelab import dish_bus as bus
from tests.fake_dish import FakeController

ST = {"lat": 41.525, "lon": 13.274, "height_m": 100}
UP = datetime(2026, 12, 22, 20, 0, tzinfo=timezone.utc)      # Moon at AZ 115 EL 63


def arrived(d):
    """Both axes: with the azimuth alone the elevation could still be on its way, and a test took it for a movement."""
    return abs(d.last["err_az"]) < .01 and abs(d.last["err_el"]) < .01


def until(f, t=6.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < t:
        if f():
            return True
        time.sleep(0.02)
    return False


def stop_done(d, n=1):
    """The n-th stop is over, not only begun: from here on the motors can be enabled again."""
    return until(lambda: sum(w.startswith("STOP") for _, w, _ in d.events) >= n and time.monotonic() > d._settle
                 and not any(d.coils[1:3]))


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setattr(dish, "PERIOD_S", 0.05)
    monkeypatch.setattr(dish, "SETTLE_S", 0.3)
    monkeypatch.setattr(dish, "LOST_S", 2.5)                 # the real one: with less, a busy test PC is a «PC stood still»
    monkeypatch.setattr(dish, "JUMP_DEG_S", 200.0)
    t0 = time.time()
    shift = [0.0]
    d = dish.DishControl(clock=lambda: UP + timedelta(seconds=time.time() - t0 + shift[0]))
    d.shift = shift
    fakes = []

    def go(confirm=True, arm=True, **kw):
        f = FakeController(**kw)
        fakes.append(f)
        d.connect(host="127.0.0.1", tcp_port=f.port)
        if confirm:
            d.confirm_limits((80, 210), (0, 90))
        if arm:
            assert until(lambda: time.monotonic() > d._settle)
            d.arm()
        return d, f
    yield go
    d.disconnect()
    for f in fakes:
        f.close()


def test_rtu_frame_and_crc():
    assert bus.crc16(bytes.fromhex("010300000001")) == bytes.fromhex("840a")          # known Modbus example
    assert bus.decode([0x4300, 0x0D0E], "f") == pytest.approx(128.051, abs=1e-3)
    assert struct.unpack(">f", bus.encode(128.051, "f"))[0] == pytest.approx(128.051, abs=1e-4)

    class Port:
        def __init__(self, ans):
            self.ans, self.sent = ans, b""

        def reset_input_buffer(self):
            pass

        def write(self, b):
            self.sent += b

        def read(self, n):
            r, self.ans = self.ans[:n], self.ans[n:]
            return r

        def close(self):
            pass
    b = bus.Bus(port="COMx")
    body = bytes([2, 3, 4]) + bus.encode(80.5, "f")
    b._ser = p = Port(body + bus.crc16(body))
    assert bus.decode(b.read_regs(2, 0, 2), "f") == 80.5
    assert p.sent[:6] == bytes([2, 3, 0, 0, 0, 2]) and p.sent[6:] == bus.crc16(p.sent[:6])
    b._ser = Port(body + b"\0\0")
    with pytest.raises(bus.BusError, match="CRC"):
        b.read_regs(2, 0, 2)
    b._ser = Port(b"")
    with pytest.raises(bus.BusError, match="non risponde"):
        b.write_coil(4)


def test_connecting_only_reads_and_every_command_needs_the_users_ok(rig):
    d, f = rig(confirm=False, arm=False)
    time.sleep(0.3)
    assert d.last["dish_az"] == pytest.approx(120) and not d.armed
    for cmd in (lambda: d.goto(az=100), lambda: d.jog("az", 0.1), lambda: d.park(), lambda: d.track("moon", ST)):
        with pytest.raises(dish.DishError):
            cmd()
    assert f.writes == []
    with pytest.raises(dish.DishError, match="limiti"):       # limits not confirmed yet
        d.arm()
    d.confirm_limits((80, 210), (0, 90))
    with pytest.raises(dish.DishError, match="bloccati"):
        d.goto(az=100)
    assert f.positions == [] and f.stops == 0
    assert f.param(3, "PositionMin") == 0 and f.param(3, "PositionMax") == 90      # the second barrier, in the controller


@pytest.mark.parametrize("az,el", [(79, None), (80.1, None), (210, None), (None, -0.5), (None, 91), (None, 0.1), (float("nan"), None), (300, 40)])
def test_no_command_outside_the_limits(rig, az, el):
    d, f = rig()
    with pytest.raises(dish.DishError):
        d.goto(az=az, el=el)
    assert f.positions == [] and d.motion is None


def test_the_controller_gets_the_users_limits(rig):
    d, f = rig(arm=False)
    d.confirm_limits((85, 205), (-1, 90))
    assert f.param(2, "PositionMin") == 85 and f.param(3, "PositionMin") == -1
    d.confirm_limits((80, 210), (0, 90))
    assert f.param(2, "PositionMin") == 80
    with pytest.raises(dish.DishError, match="90"):
        d.confirm_limits((80, 210), (0, 100))
    f.put(3, bus.ALL_REGS["PositionMax"][0], bus.encode(185, "f"))      # someone widens the controller's elevation
    assert until(lambda: "larghi" in (d.limits_problem() or ""))
    with pytest.raises(dish.DishError, match="larghi"):
        d.arm()
    d.confirm_limits((80, 210), (0, 90))
    assert f.param(3, "PositionMax") == 90
    f.put(2, bus.ALL_REGS["PositionMax"][0], bus.encode(200, "f"))      # changed behind our back
    assert until(lambda: d.params["az"]["PositionMax"] == 200)
    with pytest.raises(dish.DishError, match="cambiati"):
        d.arm()
    f.put(2, bus.ALL_REGS["PositionMax"][0], bus.encode(float("nan"), "f"))
    assert until(lambda: d.limits("az") is None)
    with pytest.raises(dish.DishError, match="non validi"):
        d.arm()


def test_last_barrier_refuses_even_an_internal_mistake(rig):
    d, f = rig()
    with pytest.raises(bus.BusError):
        d._write({"az": 250.0, "el": None})
    d.armed = False
    with pytest.raises(bus.BusError):
        d._write({"az": 100.0, "el": None})
    assert f.positions == []


def test_goto_arrives_and_stays_enabled(rig):
    d, f = rig(speed=30)
    d.goto(az=130, el=45)
    assert until(lambda: d.message == "arrivata")
    assert d.armed and d.motion is None and f.pos[2] == pytest.approx(130, abs=.02) and f.stops == 0


def test_emergency_stop_takes_the_control_away(rig):
    d, f = rig()
    d.track("moon", ST)
    assert until(lambda: len(f.positions) > 6)
    t = time.monotonic()
    assert d.stop() and time.monotonic() - t < 0.5
    n, p = len(f.positions), f.pos[2]
    time.sleep(0.6)
    assert len(f.positions) == n and f.pos[2] == p and not d.armed
    with pytest.raises(dish.DishError, match="bloccati"):
        d.track("moon", ST)
    with pytest.raises(dish.DishError, match="bloccati"):
        d.jog("az", 0.1)
    d.arm()
    d.jog("az", 0.1)                                          # only after the user enables them again
    assert len(f.positions) == n + 1


def test_tracking_sends_target_plus_offset(rig):
    d, f = rig(speed=60)
    d.set_offset(az=0.17)
    d.track("moon", ST)
    assert until(lambda: d.last and abs(d.last.get("err_az", 9)) < .01 and abs(d.last["err_el"]) < .01)
    az, el = dish.target_azel("moon", d._clock(), ST)
    assert f.pos[2] == pytest.approx(az + 0.17, abs=.02) and f.pos[3] == pytest.approx(el, abs=.02)
    assert d.last["tracking"] is True and d.last["target"] == "Moon"


@pytest.mark.parametrize("fault,words", [("silent", "non risponde"), ("reverse", "si allontana"), ("stuck", "encoder non cambia")])
def test_faults_stop_and_lock(rig, monkeypatch, fault, words):
    monkeypatch.setattr(dish, "STALL_ON_S", 0.5)
    d, f = rig(speed=3)
    f.faults.add(fault)
    d.goto(az=140) if fault != "silent" else None
    if fault == "silent":
        f.faults.clear()
        d.goto(az=140)
        time.sleep(0.2)
        f.faults.add("silent")
    assert until(lambda: not d.armed)
    assert words in d.message and d.motion is None
    if fault == "silent":                                     # the stop could not arrive: it goes first when the link is back
        assert f.stops == 0
        n = len(f.positions)
        f.faults.clear()
        assert until(lambda: f.stops > 0)
        assert len(f.positions) == n and not d.armed
    else:
        assert f.stops > 0


def test_encoder_jump_limit_switch_stow_and_axis_fault(rig, monkeypatch):
    monkeypatch.setattr(dish, "JUMP_DEG_S", 5.0)
    d, f = rig(speed=2)
    ways = [("salto", lambda: f.pos.__setitem__(2, f.pos[2] + 5)), ("finecorsa", lambda: f.coils.__setitem__(18, True)),
            ("emergenza", lambda: f.coils.__setitem__(22, True)),
            ("fermo", lambda: f.put(2, 70, bus.encode(1 | 2 << 8, "i")))]
    for words, do in ways:
        f.coils[18] = f.coils[22] = False
        f.put(2, 70, bus.encode(0, "i"))
        assert until(lambda: time.monotonic() > d._settle and not d.coils[22])
        time.sleep(0.15)
        d.arm()
        d.goto(az=170 if f.pos[2] < 140 else 100)
        time.sleep(0.2)
        do()
        assert until(lambda: not d.armed), words
        assert words in d.message, d.message


def test_position_outside_the_limits_stops_but_may_come_back(rig):
    d, f = rig(az=212.0, speed=20)
    d.goto(az=200)
    assert until(lambda: d.message == "arrivata")
    f.goal[2] = None
    d.goto(az=209)
    f.goal[2] = 230                                           # a controller that does not respect the order
    assert until(lambda: not d.armed)
    assert "limiti" in d.message or "allontana" in d.message
    assert f.pos[2] < 214


def test_movement_nobody_asked_for_is_stopped(rig):
    d, f = rig(arm=False, speed=5)
    assert until(lambda: d._rest.get("az") is not None)
    f.goal[2] = 150
    assert until(lambda: f.stops > 0)
    assert "senza comando" in d.message and f.pos[2] < 123
    assert f.positions == []


def test_other_axis_moving_by_itself_is_stopped(rig):
    d, f = rig(speed=5)
    assert until(lambda: d._rest.get("el") is not None)
    d.goto(az=150)
    f.goal[3] = 80
    assert until(lambda: not d.armed)
    assert "EL: si muove senza comando" in d.message


def test_stop_is_repeated_while_the_dish_still_turns(rig):
    d, f = rig(speed=3)
    d.goto(az=200)
    f.faults.add("ignore_stop")
    d.stop()
    assert until(lambda: f.stops > 3)
    assert "togli corrente" in d.message or "senza comando" in d.message


def test_log_says_where_the_dish_stopped(rig):
    d, f = rig(speed=3)
    d.goto(az=200)
    time.sleep(0.4)
    d.stop()
    what = lambda n: [e[2] for e in d.events if e[0:2][1] == n]
    assert "AZ 1" in what("STOP")[-1] and "EL " in what("STOP")[-1]
    assert until(lambda: what("ferma"), 6) and what("ferma")[-1].startswith("AZ 1")


def test_clock_jump_no_page_and_closing_stop(rig, monkeypatch):
    monkeypatch.setattr(dish, "NO_PAGE_S", 0.3)
    d, f = rig(speed=60)
    d.events.clear()
    d.track("moon", ST)
    time.sleep(0.3)
    d.shift[0] = 5
    assert until(lambda: not d.armed) and "orologio" in d.message
    assert stop_done(d, 1)
    d.arm()
    d.track("moon", ST)
    d.pages = lambda: 0
    assert until(lambda: not d.armed) and "pagina" in d.message
    d.pages = lambda: 1
    assert stop_done(d, 2)
    d.arm()
    d.track("moon", ST)
    n = f.stops
    assert dish.request_close() and f.stops > n and not d.armed      # the desktop window is closing


def test_quick_stop_of_the_page(rig, monkeypatch):
    import http.client
    d, f = rig(speed=2)
    monkeypatch.setattr(dish, "_one", d)
    port, path = dish.quick_stop()

    def post(p):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        c.request("POST", p)
        return c.getresponse().status
    d.goto(az=200)
    assert post("/stop/wrong") == 404 and d.armed
    with d._lk:                                               # even while something else holds the controller thread
        import threading
        t = threading.Thread(target=post, args=(path,))
        t.start()
        assert until(lambda: f.stops > 0, 0.5)
    t.join(3)
    assert not d.armed and d.motion is None


def test_a_crash_while_moving_leaves_a_stop_for_the_next_connection(rig):
    d, f = rig(arm=False)
    d.disconnect()
    dish._flag("moving").touch()
    d.connect(host="127.0.0.1", tcp_port=f.port)
    assert f.stops == 1 and not d.armed and not dish._flag("moving").exists()


def test_set_target_and_end_of_window(rig):
    d, f = rig()
    with pytest.raises(dish.DishError, match="orizzonte"):
        d.track("sun", ST)                                    # 20 UTC in December
    d.shift[0] = 3 * 3600                                     # Moon beyond AZ 210
    with pytest.raises(dish.DishError, match="fuori dai limiti"):
        d.track("moon", ST)
    assert f.positions == []


def test_moon_windows():
    w = dish.windows("moon", ST, {"az": (80, 210), "el": (0, 90)}, datetime(2026, 12, 22, 11, tzinfo=timezone.utc), 3)
    assert [(a.strftime("%d %H:%M"), b.strftime("%d %H:%M")) for a, b, _ in w][:2] == [("22 16:55", "22 22:28"), ("23 18:05", "23 23:37")] \
        or abs((w[0][0] - datetime(2026, 12, 22, 16, 56, tzinfo=timezone.utc)).total_seconds()) < 120
    assert 74 < w[0][2] < 77 and len(w) == 3


def test_windows_from_a_kept_path_are_the_same_and_quick(monkeypatch):
    """23/12: at every step of a noise map the week of the Moon was worked out again, and the page stood still."""
    t0, lim = datetime(2026, 12, 21, 22, tzinfo=timezone.utc), {"az": (80, 210), "el": (-1, 90)}
    path, n, real = dish.sky_path("moon", ST, t0, 7.75), [], dish.target_azel
    monkeypatch.setattr(dish, "target_azel", lambda *a: (n.append(1), real(*a))[1])
    for off in ((0.0, 0.0), (2.0, -2.0), (-1.3, 0.4)):
        kept = dish.windows("moon", ST, lim, t0, 7.75, off, path=path)
        few = len(n)
        assert kept == dish.windows("moon", ST, lim, t0, 7.75, off) and len(kept) >= 7
        assert few < 150 < len(n) - few
        n.clear()


@pytest.mark.parametrize("fw,custom,track", [(4, False, False), (5, True, False), (6, True, True)])
def test_firmware_generations(rig, fw, custom, track):
    d, _ = rig(firmware=fw, arm=False)
    assert (d.has_custom, d.has_track) == (custom, track)


def test_block_with_holes_is_read_one_by_one(rig):
    d, f = rig(arm=False)
    d.disconnect()
    f.holes = {40, 41}
    d.connect(host="127.0.0.1", tcp_port=f.port)
    assert d.params["az"]["Parking"] == 90 and d.last["dish_az"] == pytest.approx(120)


def slow_answers(f, seconds):
    """Every answer comes this late; returns the list of the requests that arrive."""
    asked, answer = [], f.answer

    def late(unit, pdu):
        asked.append((unit, bytes(pdu)))
        time.sleep(seconds)
        return answer(unit, pdu)
    f.answer = late
    return asked


def test_old_firmware_one_value_at_a_time_is_still_watched(rig):
    """Manuel, 28/12/2026, firmware 4.3 / 5.x: over 50 questions for each round, the dish unwatched for seconds and stopped."""
    d, f = rig(arm=False, firmware=5)
    d.disconnect()
    f.holes = {40, 41}                                        # the block is refused, the single values are not
    d.connect(host="127.0.0.1", tcp_port=f.port)
    assert set(d.params["az"]) == {*bus.AXIS_REGS, *bus.CUSTOM_REGS}
    asked = slow_answers(f, 0.03)
    t = d._t_read
    assert until(lambda: d._t_read != t)
    del asked[:]
    t = d._t_read
    assert until(lambda: d._t_read != t)
    assert len(asked) <= 16
    f.put(2, 8, bus.encode(70.0, "f"))                        # a limit changed in the controller: seen at the next round
    assert until(lambda: d.controller_limits()["az"][0] == 70.0, 2)
    f.put(3, 42, bus.encode(33.0, "f"))                       # all the others in their turn
    assert until(lambda: d.params["el"]["Parking"] == 33.0, 12)
    assert d.write_params("el", {"Parking": 44.0})["bad"] == {} and d.params["el"]["Parking"] == 44.0


def test_answers_too_slow_stop_the_dish_and_say_so(rig, monkeypatch):
    d, f = rig(firmware=5)
    d.goto(az=150)
    monkeypatch.setattr(dish, "LOST_S", -0.8)                 # a round over 0.2 s is late
    slow_answers(f, 0.08)
    assert until(lambda: "non risponde in tempo" in d.message) and not d.armed and d.motion is None
    assert any(w == "controllo in ritardo" for _, w, _ in d.events)


def test_time_before_the_movement_is_not_time_unwatched(rig):
    d, f = rig(firmware=5)
    d.goto(az=150)
    now = time.monotonic()
    d._t_loop = now - 10                                      # the round before the press lasted long: nothing was moving
    d._watch_pc(now)
    assert d.motion and d.armed
    d.motion["t0"], d._t_loop = now - 10, now - 10
    d._watch_pc(now)
    assert "EMELab è rimasto fermo" in d.message and not d.armed and d.motion is None


def test_firmware_6_reads_everything_in_every_round(rig):
    """Ivan, 28/12/2026: with the new firmware nothing changes, not even when it refuses the blocks."""
    d, f = rig(arm=False)
    asked = slow_answers(f, 0)
    n = lambda: sum(1 for u, p in asked if u == 2)
    t = d._t_read
    assert until(lambda: d._t_read != t)
    del asked[:]
    t = d._t_read
    assert until(lambda: d._t_read != t)
    assert {p[0] for _, p in asked} == {1, 3} and n() in (3, 6)          # three blocks for an axis
    d.disconnect()
    f.holes = {40, 41}
    d.connect(host="127.0.0.1", tcp_port=f.port)
    d._halt.set()
    del asked[:]
    d._read()
    assert n() >= len(bus.AXIS_REGS) + 2


def test_parameters_backup_write_readback(rig):
    d, f = rig()
    r = d.write_params("az", {"OffSet": -13.2, "PWMlowSpeed": 5000})
    assert r["bad"] == {} and f.param(2, "OffSet") == pytest.approx(-13.2) and not d.armed
    assert json.loads(open(r["copy"]).read())["az"]["OffSet"] == pytest.approx(-13.28, abs=1e-4)
    for bad in ({"PositionMin": 220}, {"Position": 100}, {"EncoderType": 104}, {"EncoderBits": 99}, {"Precision": 0}, {"Parking": 300}):
        with pytest.raises(dish.DishError):
            d.write_params("az", bad)
    n = len(f.writes)
    assert d.limits_problem() is None                         # a small zero correction keeps the limits
    assert d.write_params("az", {"OffSet": -20.0})["bad"] == {} and "conferma" in d.limits_problem()
    d.confirm_limits((80, 210), (0, 90))
    n += 1
    assert until(lambda: time.monotonic() > d._settle)
    d.arm()
    d.goto(az=150)
    with pytest.raises(dish.DishError, match="ferma"):
        d.write_params("az", {"OffSet": 0})
    assert len(f.writes) == n
    assert dish.new_zero(-13.28, 128.051, 128.113) == pytest.approx(-13.218)


def test_rotor_corrections_reach_the_dish(rig, monkeypatch):
    d, f = rig(speed=60)
    monkeypatch.setattr(dish, "_one", d)
    settings.save_settings(dish_native=True, rotor_enabled=True)
    d.track("moon", ST)
    assert until(lambda: d.last and d.last["moving"] is False)
    rotor._state["last_t"] = 0
    assert rotor.apply(0.05, -0.02, d.last)["ok"]
    assert d.off == {"az": pytest.approx(0.05), "el": pytest.approx(-0.02)}
    d.stop()
    assert not rotor.apply(0.05, 0, d.last)["ok"]


def test_driverdish_settings_import():
    drv = "<S><comPort>COM6</comPort><comPortBaudrate>115200</comPortBaudrate></S>"
    app = "<S><AzimuthOffsetLocal>0,17</AzimuthOffsetLocal><AltitudeOffsetLocal>0</AltitudeOffsetLocal></S>"
    assert dish.driverdish_config(app, drv) == {"port": "COM6", "baud": 115200, "off_az": 0.17, "off_el": 0.0}
    with pytest.raises(dish.DishError):
        dish.driverdish_config("<!DOCTYPE x><S/>", "")


# ------------------------------------------------------------------ noise centring, lag, settings
def _raster(d, monkeypatch):
    from emelab import recenter as rc
    monkeypatch.setattr(dish, "_one", d)
    return rc.Raster(hpbw_deg=.35, get_status=lambda: d.last, y_db=2.4, measure=lambda a, b: {"db": -40.0, "sem": .01},
                     is_moving=lambda: d.last["moving"], settle_s=0, dwell_s=.05)


def test_stop_ends_the_noise_map_and_nothing_moves_after(rig, monkeypatch):
    monkeypatch.setattr(rotor, "MIN_INTERVAL_S", 0.0)
    d, f = rig(az=115.0, el=63.0, speed=20)
    d.track("moon", ST)
    d.set_offset(0.1, 0.05)
    assert until(lambda: not d.last["moving"])
    job = _raster(d, monkeypatch)
    job.start()
    assert until(lambda: len(job.cells) >= 1, 20), (job.state, job.error, job.step)
    assert abs(d.off["az"] - 0.1) > 0.4                      # the map is under way, away from the start
    d.stop()
    n = len(f.positions)
    assert until(lambda: job.state != "in corso", 3)
    assert job.state == "fermata" and job.halted and not d.armed
    time.sleep(0.5)
    assert len(f.positions) == n                             # not even back to the start
    assert d.off["az"] == pytest.approx(0.1, abs=2e-3) and d.off["el"] == pytest.approx(0.05, abs=2e-3)


def test_offset_refused_by_a_stop_in_the_same_instant_is_not_kept(rig, monkeypatch):
    d, f = rig(az=115.0, el=63.0, speed=20)
    d.track("moon", ST)
    d.set_offset(0.1, 0.05)
    assert until(lambda: not d.last["moving"])
    write = d._write

    def stopped(cmd):
        d.armed = False                                      # the STOP comes between the check and the command
        write(cmd)
    monkeypatch.setattr(d, "_write", stopped)
    with pytest.raises(dish.DishError):
        d.add_offset(az=0.25)
    assert d.off == {"az": 0.1, "el": 0.05} and not d.armed
    assert dish.openems_local.load_settings()["dish_off_az"] == 0.1


def test_map_that_leaves_the_limits_is_refused_by_the_dish(rig, monkeypatch):
    monkeypatch.setattr(rotor, "MIN_INTERVAL_S", 0.0)
    d, f = rig(az=115.0, el=63.0, speed=20, confirm=False, arm=False)
    d.confirm_limits((80, 116), (0, 90))
    assert until(lambda: time.monotonic() > d._settle)
    d.arm()
    d.track("moon", ST)
    assert until(lambda: not d.last["moving"])
    job = _raster(d, monkeypatch)
    job.start()
    assert until(lambda: job.state != "in corso", 25)
    assert job.state == "errore" and max(v for u, v in f.positions if u == 2) <= 116


def test_steady_lag_is_taken_away_but_never_more_than_allowed(rig, monkeypatch):
    monkeypatch.setattr(dish, "TRIM_S", 0.5)
    d, f = rig(az=115.0, el=63.0, speed=20)
    f.lag = 0.02
    d.track("moon", ST)
    assert until(lambda: abs(d.last["err_az"]) < 0.006 and d.motion["trim"]["az"] > 0.012, 12)
    f.lag = 0.3                                              # something else is wrong: not hidden
    time.sleep(3)
    assert d.motion is None or d.motion["trim"]["az"] <= dish.TRIM_MAX + 1e-9
    assert d.off["az"] == 0.0


def test_motor_current_is_never_invented(rig):
    d, f = rig(arm=False)
    assert until(lambda: "cur_az" in (d.last or {}))
    assert d.last["cur_az"] is None                          # no sensor: not a zero
    f.put(2, 34, bus.encode(1.42, "f"))
    assert until(lambda: d.last["cur_az"] is not None)
    assert d.last["cur_az"] == pytest.approx(1.42, abs=1e-3)


def test_settings_are_never_read_half_written(tmp_path, monkeypatch):
    import threading
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    settings.save_settings(dish_limits={"az": [80, 210]}, pad="x" * 50000)
    halt = threading.Event()

    def write():
        i = 0
        while not halt.is_set():
            i += 1
            settings.save_settings(n=i)
    t = threading.Thread(target=write)
    t.start()
    try:
        for _ in range(300):
            assert settings.load_settings().get("dish_limits")
    finally:
        halt.set()
        t.join()


def _place(f):
    """Where the dish really points, whatever the zero is."""
    return [f.pos[u] - f.param(u, "OffSet") for u in (2, 3)]


@pytest.mark.parametrize("az,el", [(0.3, 0.0), (-0.25, 0.4), (0.0, -0.2), (0.45, -0.45)])
@pytest.mark.parametrize("tracking", [True, False])
def test_apply_offset_changes_the_zero_and_not_the_place(rig, az, el, tracking):
    d, f = rig(az=115.3, el=62.8, speed=20)
    zero = [f.param(2, "OffSet"), f.param(3, "OffSet")]
    d.set_offset(az, el)
    if tracking:
        d.track("moon", ST)
        assert until(lambda: abs(d.last["err_az"]) < .01 and abs(d.last["err_el"]) < .01)
    here, stops = _place(f), f.stops
    d.apply_offset()
    far = []
    assert until(lambda: far.append(max(abs(a - b) for a, b in zip(_place(f), here))) or not d.applying, 10)
    assert max(far) < 0.03 and f.stops > stops                    # the Moon itself moves a little
    assert [f.param(2, "OffSet"), f.param(3, "OffSet")] == pytest.approx([zero[0] - az, zero[1] - el], abs=1e-3)
    assert d.off == {"az": 0.0, "el": 0.0} and settings_off() == [0.0, 0.0]
    assert d.applied == "offset applicato"
    assert bool(d.motion) == tracking and d.armed == tracking     # what he had asked for goes on, nothing else starts
    if tracking:
        time.sleep(0.6)
        assert d.motion and abs(d.last["err_az"]) < .05 and abs(d.last["err_el"]) < .05
        assert max(abs(a - b) for a, b in zip(_place(f), here)) < 0.05


def settings_off():
    s = dish.openems_local.load_settings()
    return [s["dish_off_az"], s["dish_off_el"]]


@pytest.mark.parametrize("fault", ["refuse_write", "deaf_write"])
@pytest.mark.parametrize("tracking", [True, False])
def test_apply_offset_that_is_not_written_changes_nothing(rig, fault, tracking):
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.set_offset(0.3, -0.2)
    if tracking:
        d.track("moon", ST)
        assert until(lambda: arrived(d))
    zero, here = f.param(2, "OffSet"), _place(f)
    f.faults.add(fault)
    d.apply_offset()
    assert until(lambda: not d.applying, 10)
    assert d.off == {"az": 0.3, "el": -0.2} and f.param(2, "OffSet") == zero
    assert not d.armed and not d.motion and d.message.startswith("offset non applicato")
    assert max(abs(a - b) for a, b in zip(_place(f), here)) < 0.03


def test_apply_offset_when_only_one_axis_is_written(rig):
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.set_offset(0.3, -0.2)
    d.track("moon", ST)
    assert until(lambda: arrived(d))
    f.faults.add("refuse_el")
    d.apply_offset()
    assert until(lambda: not d.applying, 10)
    assert d.off == {"az": 0.0, "el": -0.2} and not d.armed and not d.motion and "AZ" in d.message


def test_stop_ends_apply_offset(rig):
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.set_offset(0.3, 0.0)
    d.track("moon", ST)
    assert until(lambda: arrived(d))
    zero, n = f.param(2, "OffSet"), len(f.positions)
    d.apply_offset()
    time.sleep(0.1)
    n = len(f.positions)
    d.stop()
    assert until(lambda: not d.applying, 10)
    assert f.param(2, "OffSet") == zero and d.off["az"] == 0.3 and len(f.positions) == n and not d.armed and not d.motion


@pytest.mark.parametrize("when", ["before", "stopping", "writing", "restarting"])
def test_stop_wins_at_any_moment_of_apply_offset(rig, monkeypatch, when):
    """The STOP pressed while Apply offset is sending its own stop was taken for that one: the offset was written and the
    tracking started again by itself."""
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.set_offset(0.3, 0.0)
    d.track("moon", ST)
    assert until(lambda: arrived(d))
    zero, pressed = f.param(2, "OffSet"), []

    def his_stop():
        if not pressed:
            pressed.append(threading.Thread(target=d.stop))
            pressed[0].start()
            time.sleep(0.05)
    order, write, arm = d._order_stop, d.write_params, d.arm
    if when == "stopping":
        monkeypatch.setattr(d, "_order_stop", lambda: (order(), his_stop())[0])
    if when == "writing":
        monkeypatch.setattr(d, "write_params", lambda *a, **k: (his_stop(), write(*a, **k))[1])
    if when == "restarting":
        monkeypatch.setattr(d, "arm", lambda: (his_stop(), arm()))
    if when == "before":                                          # after the press, before its thread gets to run
        real = d._apply
        monkeypatch.setattr(d, "_apply", lambda *a, **k: (his_stop(), pressed[0].join(), real(*a, **k)))
    d.apply_offset()
    assert until(lambda: pressed and not d.applying and not pressed[0].is_alive(), 15)
    n = len(f.positions)
    time.sleep(0.6)
    assert not d.armed and not d.motion and len(f.positions) == n and "STOP" in d.message
    if when in ("before", "stopping"):
        assert f.param(2, "OffSet") == zero and d.off["az"] == 0.3


@pytest.mark.parametrize("where", ["_trim", "_check", "_write"])
def test_a_stop_in_the_middle_of_a_tracking_step_is_one_stop(rig, monkeypatch, where):
    """23/12: the step under way found the motors locked and gave a second stop: Apply offset took it for the user's STOP
    and gave up by itself; after a real STOP the page said «motori bloccati» instead."""
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.set_offset(0.3, 0.0)
    d.track("moon", ST)
    assert until(lambda: arrived(d))
    real, hit, stops = getattr(d, where), [], []

    def slow(*a, **k):
        if threading.current_thread() is d._thread and not hit:
            hit.append(threading.Thread(target=d.stop, args=("STOP",)))
            stops.append(d._stops)
            hit[0].start()
            assert until(lambda: not d.armed)
        return real(*a, **k)
    monkeypatch.setattr(d, where, slow)
    assert until(lambda: hit and not hit[0].is_alive())
    n = len(f.positions)
    time.sleep(0.5)
    assert d._stops == stops[0] + 1 and d.message == "STOP" and d.connected and not d.motion and len(f.positions) == n


def test_apply_offset_handled_just_after_a_stop_does_nothing(rig):
    """The two presses close together and the STOP handled first (seen 23/12): the zero is not written, the STOP stays."""
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.track("moon", ST)
    d.set_offset(0.2, 0.0)
    zero = d.params["az"]["OffSet"]
    d.stop("STOP")
    with pytest.raises(dish.DishError, match="ancora ferma"):
        d.apply_offset()
    time.sleep(0.2)
    assert d.params["az"]["OffSet"] == zero and d.message == "STOP" and not d.armed and not d.applying


def test_apply_offset_refused_before_writing(rig):
    d, f = rig(az=81.0, el=40.0)
    with pytest.raises(dish.DishError, match="già zero"):
        d.apply_offset()
    d.set_offset(1.5, 0.0)
    with pytest.raises(dish.DishError, match="fuori dai limiti"):
        d.apply_offset()                                          # 79.5°: the dish would be outside
    assert not [w for w in f.writes if w[1] == bus.ALL_REGS["OffSet"][0]] and not d.applying


def test_large_apply_asks_the_limits_again(rig):
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.set_offset(1.5, 0.0)
    d.track("moon", ST)
    assert until(lambda: arrived(d))
    d.apply_offset()
    assert until(lambda: not d.applying, 10)
    assert d.off["az"] == 0.0 and not d.armed and not d.motion and "conferma" in d.message and "limiti" in d.message


def test_slow_reading_is_not_a_jump(rig, monkeypatch):
    """A PC under load: the axis was asked long before, so it had the time to turn that much."""
    d, f = rig(az=100.0, el=50.0, speed=2)
    ask = d.bus.read_block

    def slow(unit, regs):
        time.sleep(0.7 if f.goal[2] and len(d.history) % 2 else 0)
        return ask(unit, regs)
    monkeypatch.setattr(d.bus, "read_block", slow)
    monkeypatch.setattr(dish, "JUMP_DEG_S", 3.0)
    d.goto(az=108.0)
    time.sleep(3)
    assert "salto" not in d.message


COMMANDS = {
    "arm": lambda d: d.arm(), "track": lambda d: d.track("moon", ST), "goto": lambda d: d.goto(120.0, 50.0),
    "jog": lambda d: d.jog("az", 1.0), "park": lambda d: d.park(), "set_offset": lambda d: d.set_offset(0.5, 0.2),
    "take_back": lambda d: d.take_back(0.1, 0.1), "apply_offset": lambda d: d.apply_offset()}


@pytest.mark.parametrize("at", ["first", "before order", "after order", "end"])
@pytest.mark.parametrize("command", list(COMMANDS))
def test_stop_wins_against_every_command_of_the_same_instant(rig, monkeypatch, command, at):
    """Two presses at once, on a busy PC: the command is handled while the STOP is at work. In the third round of 0.2.9
    Apply offset took that STOP for an old one and wrote the offset."""
    d, f = rig(az=115.3, el=62.8, speed=20)
    d.set_offset(0.3, 0.0)
    d.track("moon", ST)
    assert until(lambda: arrived(d))
    zero, order, ran = f.param(2, "OffSet"), d._order_stop, []

    def press():
        if not ran:
            def go():
                try:
                    COMMANDS[command](d)
                except dish.DishError:
                    pass
            ran.append(threading.Thread(target=go))
            ran[0].start()
            ran[0].join(0.4)

    def ordered():
        if at == "before order":
            press()
        ok = order()
        if at == "after order":
            press()
        return ok
    monkeypatch.setattr(d, "_order_stop", ordered)
    if at == "first":
        monkeypatch.setattr(dish, "ON_STOP", [press])
    d.stop()
    if at == "end":
        press()
    ran[0].join(5)
    assert until(lambda: not d.applying and not d._stopping, 15)
    n = len(f.positions)
    time.sleep(0.5)
    assert not d.armed and not d.motion and len(f.positions) == n and "STOP" in d.message
    assert f.param(2, "OffSet") == zero


@pytest.mark.parametrize("kind", ["Cross", "Mesh", "Raster"])
def test_an_answer_lost_on_the_cable_does_not_end_the_noise_centring(rig, monkeypatch, kind):
    """23/12: one late answer in the instant of a step ended the mesh, and the way back too: the offset of the mesh stayed."""
    from emelab import recenter as rc
    monkeypatch.setattr(rotor, "MIN_INTERVAL_S", 0.0)
    monkeypatch.setattr(dish, "_one", None)
    d, f = rig(az=115.0, el=63.0, speed=20)
    monkeypatch.setattr(dish, "_one", d)
    d.track("moon", ST)
    d.set_offset(0.1, 0.05)
    assert until(lambda: not d.last["moving"])
    read, n = d._read, [0]

    def lossy():                                             # one answer in two is lost
        n[0] += 1
        if n[0] % 2:
            raise bus.BusError("il Controller non risponde")
        read()
    monkeypatch.setattr(d, "_read", lossy)
    job = getattr(rc, kind)(hpbw_deg=.35, get_status=lambda: d.last if d.connected else None, y_db=2.4,
                            is_moving=lambda: d.last["moving"], settle_s=0, dwell_s=.02, measure=lambda a, b: {"db": -40.0, "sem": .01})
    job.start()
    assert until(lambda: job.state != "in corso", 100), job.step
    assert job.state == "fatta" and not job.error, (job.error, d.message, list(d.events)[-6:])
    assert d.off["az"] == pytest.approx(0.1, abs=2e-3) and d.off["el"] == pytest.approx(0.05, abs=2e-3) and d.armed


def test_a_controller_silent_for_good_ends_the_noise_centring(rig, monkeypatch):
    monkeypatch.setattr(rotor, "MIN_INTERVAL_S", 0.0)
    d, f = rig(az=115.0, el=63.0, speed=20)
    d.track("moon", ST)
    assert until(lambda: not d.last["moving"])
    job = _raster(d, monkeypatch)
    job.get_status = lambda: d.last if d.connected else None
    job.start()
    assert until(lambda: len(job.cells) >= 1, 20)
    f.faults.add("silent")
    assert until(lambda: not d.armed, 8)                     # the motors are locked at once…
    assert until(lambda: job.state != "in corso", 30)        # …the job may wait for the STOP orders repeated on the dead cable
    assert job.state == "fermata" and not d.armed and not d.motion and d.off["az"] == pytest.approx(0, abs=2e-3)


@pytest.mark.parametrize("what", ["step", "clear", "goto", "arm"])
def test_an_answer_lost_on_the_cable_does_not_refuse_a_press(rig, monkeypatch, what):
    """Seen 23/12: a +0.01° step pressed just when one answer was missing did nothing («Controller not connected»)."""
    d, f = rig(speed=60)
    if what == "arm":
        d.stop()
        assert until(lambda: not d.last["moving"] and time.monotonic() > d._settle)
    if what in ("step", "clear"):
        d.track("moon", ST)
    if what == "clear":
        d.add_offset(az=0.02)
    with d._lk:                                               # one reading fails, the press comes before the next one
        d._note_error(bus.BusError("nessuna risposta"))
        assert d.connected and d.error
        {"step": lambda: d.jog("az", 0.01), "clear": lambda: d.set_offset(0.0, 0.0),
         "goto": lambda: d.goto(az=d.last["dish_az"] + 0.5), "arm": d.arm}[what]()
    if what == "step":
        assert d.off["az"] == pytest.approx(0.01)
    if what == "clear":
        assert d.off["az"] == 0
    assert d.armed and until(lambda: d.error is None)


@pytest.mark.parametrize("what", ["step", "goto", "track", "apply"])
def test_the_answer_to_a_command_lost_on_the_cable_does_not_stop_the_dish(rig, what):
    """24/12: one confirmation lost during a step of the noise map stopped map and tracking and locked the motors."""
    d, f = rig(az=115.0, el=63.0, speed=60)
    d.bus._sock.settimeout(0.15)
    if what in ("step", "apply"):
        d.track("moon", ST)
        d.set_offset(0.1, 0.05)
        assert until(lambda: not d.last["moving"])
    stops, zero = d._stops, f.param(2, "OffSet")
    with d._lk:                                               # the next answers are those of this very command
        f.lose = 2
        if what == "step":
            d.jog("az", 0.25)
        elif what == "goto":
            d.goto(az=118.0)
        elif what == "track":
            d.track("moon", ST)
    if what == "apply":
        d.apply_offset()
        assert until(lambda: not d.applying, 15)
        assert d.applied == "offset applicato", d.message
        assert f.param(2, "OffSet") == pytest.approx(zero - 0.1, abs=1e-3) and d.off == {"az": 0.0, "el": 0.0}
    assert f.lose == 0 and d._stops == stops and d.armed and d.motion, (d.message, list(d.events)[-4:])
    if what == "step":
        assert d.off["az"] == pytest.approx(0.35)


def test_a_command_never_confirmed_stops_the_dish(rig):
    d, f = rig(speed=60)
    d.bus._sock.settimeout(0.1)
    f.lose = 99
    with pytest.raises(dish.DishError):
        d.goto(az=125.0)
    assert not d.armed and not d.motion and f.stops


def test_a_stop_while_a_command_is_sent_again_wins(rig):
    """The second sending goes through the protections too: after a STOP nothing is sent."""
    d, f = rig(speed=1)
    d.bus._sock.settimeout(0.5)
    f.lose = 99
    t = threading.Thread(target=lambda: pytest.raises(dish.DishError, d.goto, az=125.0))
    t.start()
    assert until(lambda: len(f.positions) == 1)
    d.stop()
    t.join(5)
    n = len(f.positions)
    assert n == 1 and f.goal == {2: None, 3: None} and not d.armed and not d.motion
    time.sleep(0.3)
    assert len(f.positions) == n


def test_a_controller_silent_for_long_still_refuses(rig):
    d, f = rig()
    with d._lk:
        d._t_read -= dish.LOST_S + 0.1
        d._note_error(bus.BusError("nessuna risposta"))
        assert not d.connected
        with pytest.raises(dish.DishError):
            d.arm()
