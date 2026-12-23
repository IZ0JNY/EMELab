"""🌙 Moon tab: phases, libration, declination extremes, rise/transit/set and per-band values."""
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("erfa")

from emelab import astro, moon

ROME = (41.9, 12.5)


def test_full_and_new_moon_times():
    """Full Moon 24 Nov 2026 14:53 UTC, new Moon 9 Dec 2026 00:51 UTC (published ephemerides): within 15 minutes."""
    ph = moon.next_phases(datetime(2026, 11, 20, tzinfo=timezone.utc), 20)
    full = next(t for t, k in ph if k == "full")
    new = next(t for t, k in ph if k == "new")
    assert abs((full - datetime(2026, 11, 24, 14, 53, tzinfo=timezone.utc)).total_seconds()) < 900
    assert abs((new - datetime(2026, 12, 9, 0, 51, tzinfo=timezone.utc)).total_seconds()) < 900


def test_libration_stays_in_its_range():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    vals = [moon.libration(t0 + timedelta(days=d)) for d in range(0, 60, 2)]
    assert all(abs(l) < 8.2 and abs(b) < 7.0 for l, b in vals)
    assert max(abs(l) for l, _ in vals) > 4 and max(abs(b) for _, b in vals) > 5


def test_declination_extremes_two_weeks_apart():
    ext = moon.declination_extremes(moon.declination_series(datetime(2026, 11, 1, tzinfo=timezone.utc), 30))
    kinds = [k for _, _, k in ext]
    assert "max" in kinds and "min" in kinds
    gap = (ext[1][0] - ext[0][0]).total_seconds() / 86400
    assert ext[0][2] != ext[1][2] and 12 < gap < 15.5


def test_rise_transit_set_are_consistent():
    ev = moon.day_events(datetime(2026, 11, 25, tzinfo=timezone.utc), *ROME, 50.0, hours=48)
    assert ev["rises"] and ev["sets"] and ev["transits"]
    for t in ev["rises"] + ev["sets"]:
        assert abs(moon.azel(t, *ROME, 50.0)[2]) < 0.1
    t, el = ev["transits"][0]
    assert el > max(moon.azel(t + timedelta(minutes=m), *ROME, 50.0)[2] for m in (-20, 20))


def test_now_per_band_scales_with_frequency():
    n = moon.now(datetime(2026, 11, 25, 22, tzinfo=timezone.utc), *ROME, 50.0)
    b10, b24 = n["bands"]["10G"], n["bands"]["24G"]
    assert b24["doppler_hz"] / b10["doppler_hz"] == pytest.approx(24.0482 / 10.3682, rel=1e-6)
    assert b10["setup_assumed"] and n["wx_assumed"]
    assert b10["dgrd"]["total"] >= 0 and b24["dgrd"]["total"] > b10["dgrd"]["total"]
    assert n["t_gal_10g"] < 0.5


def test_moon_map_matches_libration_and_phase():
    """The rendered view agrees with the optical libration (Meeus) within 1°, and the full Moon is lit, the new Moon dark."""
    from emelab import moon_map
    for t in (datetime(2026, 11, 24, 15, tzinfo=timezone.utc), datetime(2026, 12, 9, 1, tzinfo=timezone.utc)):
        g = moon_map.geometry(t, 0.0, 0.0, 0.0)
        l_, b_ = moon.libration(t)
        assert abs(g["sub_obs"][0] - b_) < 1.0 and abs(g["sub_obs"][1] - l_) < 1.0
    full, _ = moon_map.render(datetime(2026, 11, 24, 15, tzinfo=timezone.utc), *ROME, 50.0, 120)
    new, info = moon_map.render(datetime(2026, 12, 9, 1, tzinfo=timezone.utc), *ROME, 50.0, 120)
    assert full.shape == (120, 120, 3) and full.mean() > 2.5 * new.mean()
    assert any(f["name"] == "Tycho" for f in info["features"])


def test_event_times_do_not_depend_on_the_moment_of_the_calculation():
    """The perigee of 24/12/2026 (08:33 UTC) was lost from 07 UTC on, and the full Moon moved by a minute."""
    from emelab import planner
    day = datetime(2026, 12, 24, tzinfo=timezone.utc)
    for m in (0, 378, 440, 480, 512):
        t, _, kind = planner.perigees(day + timedelta(minutes=m), 20)[0]
        assert kind == "perigeo" and f"{t:%d %H:%M}" == "24 08:33"
    assert planner.perigees(day + timedelta(minutes=520), 20)[0][2] == "apogeo"
    full = {f"{next(t for t, k in moon.next_phases(day + timedelta(minutes=97 * i)) if k == 'full'):%d %H:%M}" for i in range(1, 12)}
    assert len(full) == 1


@pytest.fixture
def rome_clock(monkeypatch):
    import time
    if not hasattr(time, "tzset"):
        pytest.skip("the time zone of a process cannot be changed on Windows")
    monkeypatch.setenv("TZ", "Europe/Rome")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_local_times_follow_the_summer_time_of_each_date(rome_clock):
    """In winter an event of July was written one hour behind, and the day of the change was taken as 24 hours."""
    from emelab import ui_dpol, ui_horizon, ui_moon
    summer, winter = (datetime(2027, m, 4, 12, 0, tzinfo=timezone.utc) for m in (7, 1))
    assert ui_moon._t(summer) == "14:00 (12:00 UTC)" and ui_moon._t(winter) == "13:00 (12:00 UTC)"
    assert summer.astimezone(ui_dpol._local_tz()).hour == summer.astimezone(ui_horizon._local_tz()).hour == 14
    a, b = ui_moon.local_day(datetime(2027, 3, 28, 15, 0))
    assert (a.hour, b.hour, (b - a).total_seconds() / 3600) == (23, 22, 23)


@pytest.mark.parametrize("body", ["sun", "moon"])
def test_highest_right_after_the_culmination_is_the_next_one(body):
    """Minutes after the culmination, the end of the 24 hours was taken for the highest point (Sun «at 10:59», AZ 178°)."""
    t = astro.highest(body, datetime(2026, 12, 24, tzinfo=timezone.utc), *ROME).t
    after = [astro.highest(body, t + timedelta(minutes=m), *ROME) for m in (1, 5, 20, 45, 300)]
    assert (max(s.t for s in after) - min(s.t for s in after)).total_seconds() < 60
    assert 23.8 < (after[0].t - t).total_seconds() / 3600 < 25.2
    assert abs((getattr(after[0], body).az - 180 + 90) % 180 - 90) < 1.5       # not exactly south: the declination changes
