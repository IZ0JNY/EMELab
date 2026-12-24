"""0.1.30: the Planner windows with Dpol and the weather (rain and clouds) at both ends."""
from datetime import datetime, timedelta, timezone

import pytest


def test_weather_quality_rain_both_sides():
    from emelab import planner
    t = datetime(2026, 12, 3, 21, 0, tzinfo=timezone.utc)
    row = {"best_utc": t, "best_el": 35.0}
    dry = {"utc": t, "t_c": 8.0, "rh": 60.0, "p_hpa": 1010.0, "cloud_pct": 10.0, "rain_mmh": 0.0, "rain_prob": 5,
           "gust_ms": 4.0}
    wet = dict(dry, cloud_pct=100.0, rain_mmh=4.0, rain_prob=90)
    me, dx_loc = (41.65, 13.29), (50.0, 14.4)
    a = planner.weather_quality(24.048, row, [dry], [dry], dx_loc, me)
    b = planner.weather_quality(24.048, row, [dry], [wet], dx_loc, me)
    assert a["label"].startswith("✅") and a["rain_me_db"] < 0.1
    if "rain_dx_db" in b:                    # the Moon is up at the DX at that moment
        assert b["rain_dx_db"] > 0.5 and b["atm_total_db"] > a["atm_total_db"]
    assert b["label"].startswith("❌")


def test_qso_chances_carry_dpol():
    from emelab import astro, dx, planner
    stn = {"lat": 41.6, "lon": 13.0, "height_m": 100.0}
    setup = {"band_ghz": 10.368, "D_m": 3.0, "eta_ap": 0.6, "gain_dbi": 48, "tx_w": 100, "nf_db": 0.7,
             "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12}
    t0 = datetime(2026, 11, 25, tzinfo=timezone.utc)
    dxl = astro.locator_to_latlon("EM12KX")                  # Texas: H, against our V
    rows = planner.daily(planner.windows(stn, setup, t0, 3, 15, 5.0, dxl))
    planner.qso_chances(rows, dx.station("10G", 3.0, 100), (stn["lat"], stn["lon"]), dx.station("10G", 3.0, 100), dxl, "10G")
    q = next(r["qso"] for r in rows if r.get("qso"))
    assert -90 <= q["dpol_deg"] <= 90 and q["pol_me"] == "V" and q["pol_dx"] == "H"
    assert abs(q["pol_loss_db"] - dx.pol_loss_db(q["pol_mismatch_deg"])) < 1e-9


def test_weather_between_two_hours_and_probability_text():
    """The planner takes the weather at the minute, like the 🌧️ Meteo e pioggia tab, not that of the hour just begun;
    the probability is never written 100 %."""
    from emelab import dx, planner
    t = datetime(2026, 12, 24, 22, 30, tzinfo=timezone.utc)
    h = t.replace(minute=0)
    dry = {"utc": h, "t_c": 8.0, "rh": 60.0, "p_hpa": 1010.0, "rain_prob": 0, "gust_ms": 2.0, "rain_mmh": 0.0}
    series = [dry, {**dry, "utc": h + timedelta(hours=1), "rain_prob": 80, "gust_ms": 6.0}]
    q = planner.weather_quality(24.048, {"best_utc": t, "best_el": 60.0}, series, None, None, (41.8, 12.6))
    assert q["pp_me"] == 40 and q["gust_me"] == 4
    station = {"lat": 41.8, "lon": 12.6, "height_m": 50.0}
    setup = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "tx_w": 20, "nf_db": 0.7, "line_loss_db": 0.2, "spill": 0.9,
             "edge_taper_db": 12}
    s = planner.windows(station, setup, h, days=1 / 24, step_min=30, wx_series=[dry, {**dry, "utc": h + timedelta(hours=1), "rh": 80.0}])
    assert [x["rh"] for x in s if x["utc"] in (h, t)] == [60, 70]
    assert dx.percent(dx.probability(20)) == "99 %" and dx.percent(dx.probability(0)) == "50 %" and dx.percent(0) == "0 %"


def test_weather_now_is_the_same_in_every_tab():
    """Assistant, Moon and Sky dome took the hour just begun while Live and New measurement take the minute."""
    from emelab import wxpath
    h = datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)
    fc = [{"utc": h, "t_c": 10.0, "rh": 80.0, "rain_prob": None}, {"utc": h + timedelta(hours=1), "t_c": 8.0, "rh": 90.0, "rain_prob": 5}]
    w = wxpath.wx_of(fc, h + timedelta(minutes=30))
    assert w["t_c"] == 9 and w["rh"] == 85 and w["rain_prob"] is None
    assert wxpath.wx_of([], h) is None and wxpath.wx_of(None, h) is None
    for name in ("ui_moon", "ui_skydome", "ui"):               # nobody picks the row of the whole hour again
        src = open(f"emelab/{name}.py", encoding="utf-8").read()
        assert 'get("utc") == h' not in src and '["utc"] == nowh' not in src


def test_moon_elevation_is_the_same_in_every_tab():
    """With the Moon low the Moon tab and Tracking (radio refraction) showed 0.1° more than New measurement, Live, Sky dome, Dpol."""
    from emelab import analysis, astro, dpol, moon, skydome
    from emelab.ui_live import station_view
    t = datetime(2026, 12, 24, 17, 10, tzinfo=timezone.utc)
    lat, lon = 41.8, 12.6
    want = astro.sky(t, lat, lon, 0.0).moon.el_radio
    setup = {"band_ghz": 24.048, "D_m": 2.4, "nf_db": 0.7}
    got = [station_view(t, (lat, lon), None, 24.048)["el"],
           analysis.snapshot({"lat": lat, "lon": lon, "height_m": 0.0}, setup, t)["moon"]["el_radio"],
           next(b for b in skydome.bodies(t, lat, lon, 0.0, 24.048) if b["name"] == "Luna")["el_radio"],
           dpol.world(t, (lat, lon), 10.0)["me_el_radio"]]
    assert 5 < want < 15 and all(abs(g - want) < 0.03 for g in got), (want, got)


def test_low_target_has_one_elevation_and_the_log_shows_it_too():
    """EVE wrote Venus' elevation without refraction at the top and with it in the table; so did the QSO log and its statistics."""
    import copy

    from emelab import astro, logbook, ui_eve, venus
    t = datetime(2026, 12, 24, 17, 10, tzinfo=timezone.utc)
    b = astro.sky(t, 41.8, 12.6, 0.0).moon
    assert astro.shown_el(b.el) == pytest.approx(b.el_radio, abs=0.01) and astro.shown_el(None) is None
    assert logbook.statistics([{"utc": t, "band": "24G", "calc": {"moon_el": b.el}}])["moon_el"]["median"] == pytest.approx(b.el_radio, abs=0.01)
    v = venus.now(t, 41.8, 12.6, 0.0)
    lo, hi = copy.copy(v), copy.copy(v)
    lo.el_radio, hi.el_radio = 8.0, 50.0
    assert ui_eve.band_row("24G", None, lo, 100.0, 1e6)["atm_db"] > ui_eve.band_row("24G", None, hi, 100.0, 1e6)["atm_db"]


def test_expected_noise_uses_the_weather_of_now(monkeypatch):
    """Sun/Moon Noise gave the expected Y with a standard air while Moon and New measurement used the weather of now."""
    from emelab import analysis, ui_moon, ui_noise
    seen = []
    monkeypatch.setattr(ui_moon, "_weather_now", lambda: {"t_c": 3.0, "rh": 90.0, "p_hpa": 1000.0})
    monkeypatch.setattr(ui_noise.active, "setup", lambda D: {"band_ghz": 24.048, "D_m": 2.4})
    monkeypatch.setattr(analysis, "snapshot", lambda s, u, t, wx, f: seen.append(wx) or {"moon": {"el_radio": 20.0, "y_db": 2.5}})
    D = type("D", (), {"station": lambda self: {"lat": 41.8, "lon": 12.6}})()
    assert ui_noise._expected(D, "moon", with_el=True) == (2.5, 20.0) and seen[0]["rh"] == 90.0
