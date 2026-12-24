"""Planner: the other station is chosen by callsign from the EME stations database (corrections by hand included)
and its locator comes from there; an unknown callsign takes a locator by hand, which can be added to the database."""
import os

import pytest

pytest.importorskip("erfa")


def _app(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    from emelab import astro, db as edb
    D = edb.DB()
    lat, lon = astro.locator_to_latlon("JN61PM")
    D.save_station(callsign="IZ0XXX", locator="JN61PM", lat=lat, lon=lon, height_m=100.0)
    D.save_setup("24 demo", 24.048, {"band_ghz": 24.048, "D_m": 1.2, "eta_ap": 0.6, "gain_dbi": 46, "tx_w": 20,
                                     "nf_db": 0.7, "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12})
    D.upsert_station("OK1KIR", locator="JO70EB", eme=1, data={"call3": True})
    D.upsert_station("DF3GJ", locator="JO31", eme=1, data={"call3": True})
    D.commit()
    D.set_station_manual("DF3GJ", {"locator": "JO31AB"})      # the correction by hand wins
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_partner_by_callsign(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch)
    sb = at.selectbox(key="em_p_pcall")
    assert "OK1KIR · JO70EB" in sb.options and "DF3GJ · JO31AB" in sb.options
    sb.set_value("DF3GJ").run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("JO31AB" in c.value and "✏️" in c.value for c in at.caption)
    at.button(key="em_p_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    dxs = at.session_state["em_plan_dx"]
    assert (dxs["call"], dxs["locator"]) == ("DF3GJ", "JO31AB")
    assert any("DF3GJ · JO31AB" in c.value for c in at.caption)
    labels = [m.label for m in at.metric]
    assert any("Ora locale da DF3GJ" in x for x in labels) and "Probabilità di QSO adesso" in labels
    tab = next(d.value for d in at.dataframe if "Migliore" in getattr(d.value, "columns", []))
    assert {"Ora locale DX", "Luna da te AZ/EL (°)", "Luna dal DX AZ/EL (°)", "Migliore"} <= set(tab.columns)
    assert (tab["Migliore"] == "✅").any()
    # the «Segnale» sub-tab: the day every 30 minutes with the Moon from both stations and the local times
    day = [d.value for d in at.dataframe if "UTC" in getattr(d.value, "columns", []) and "Ora locale DX" in d.value.columns]
    assert day and {"Luna da te AZ/EL (°)", "Luna dal DX AZ/EL (°)", "Probabilità QSO"} <= set(day[0].columns)


@pytest.mark.parametrize("forecast", [True, False])
def test_the_standard_air_is_written_where_there_is_no_forecast(tmp_path, monkeypatch, forecast):
    """Without a forecast the Planner used the standard air without saying so, and the text still said the weather counts."""
    from datetime import timedelta

    from emelab import weather

    def series(lat, lon, t0, days):
        if not forecast:
            raise OSError("offline")
        return [{"utc": t0.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=h), "t_c": 9.0, "rh": 80.0, "p_hpa": 1010.0,
                 "cloud_pct": 10, "rain_mmh": 0.0, "rain_prob": 0, "wind_ms": 1.0, "gust_ms": 2.0}
                for h in range(24 * days)]
    monkeypatch.setattr(weather, "open_meteo_series", series)
    at = _app(tmp_path, monkeypatch)
    lines = lambda: [m.value for m in at.markdown if "presunto</span>" in m.value and "atmosfera standard" in m.value]
    at.button(key="em_p_go").click().run()                      # your own windows, 14 days: the forecast covers them all
    assert not at.exception and bool(lines()) != forecast, lines()
    at.number_input(key="em_p_days").set_value(30).run()        # beyond the 16 days of the forecast: from which day
    at.button(key="em_p_go").click().run()
    assert not at.exception and len(lines()) == 1 and ("oltre le previsioni" in lines()[0]) == forecast, lines()
    at.selectbox(key="em_p_pcall").set_value("DF3GJ").run()     # the day with the other station
    assert not at.exception, [e.value for e in at.exception]
    counts = any("entra nel calcolo" in c.value for c in at.caption)
    assert counts == forecast
    at.button(key="em_p_go").click().run()                      # the QSO probability of a pass is always without a forecast
    assert not at.exception and lines()


def test_unknown_callsign_locator_by_hand_and_added(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch)
    at.selectbox(key="em_p_pcall").set_value("➕").run()
    at.text_input(key="em_p_newcall").input("oh2dg").run()
    at.text_input(key="em_p_ploc_OH2DG").input("kp20lg").run()
    assert not at.exception, [e.value for e in at.exception]
    at.button(key="em_p_addst_OH2DG").click().run()
    assert not at.exception, [e.value for e in at.exception]
    from emelab import db as edb
    assert edb.DB().station_of("OH2DG")["locator"] == "KP20LG"
    assert at.selectbox(key="em_p_pcall").value == "OH2DG"
    assert any("KP20LG" in c.value for c in at.caption)
    from emelab import i18n
    i18n.set_lang("it")


def test_qso_chances_and_horizon():
    from datetime import datetime, timezone
    from emelab import astro, dx, planner
    stn = {"lat": 41.6, "lon": 13.0, "height_m": 100.0}
    setup = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "gain_dbi": 52, "tx_w": 18, "nf_db": 0.7,
             "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12}
    t0 = datetime(2026, 11, 25, tzinfo=timezone.utc)
    dxl = astro.locator_to_latlon("JO70EB")
    smp = planner.windows(stn, setup, t0, 2, 15, 10.0, dxl)
    rows = planner.daily(smp)
    me = dx.station("24G", 2.4, 18, "offset")
    planner.qso_chances(rows, me, (stn["lat"], stn["lon"]), dx.station("24G", 4.5, 30), dxl, "24G", "60E")
    q = rows[0]["qso"]
    assert 0 <= q["probability"] <= 1 and rows[0]["start"] <= q["utc"] <= rows[0]["end"]
    assert q["el_me"] >= 10 and q["el_dx"] >= 10 and 0 <= q["az_me"] < 360
    # a wall towards the south-east hides part of every pass: no sample behind it
    wall = [{"az_da": 0, "az_a": 120, "el_min": 5}, {"az_da": 120, "az_a": 200, "el_min": 80},
            {"az_da": 200, "az_a": 360, "el_min": 5}]
    smp2 = planner.windows(stn, setup, t0, 2, 15, 10.0, horizon=wall)
    assert smp2 and all(not (120 <= s["az"] <= 200) or s["el"] >= 80 for s in smp2)
    assert len(smp2) < len(planner.windows(stn, setup, t0, 2, 15, 10.0))


def test_best_rows_and_local_time():
    from datetime import datetime, timezone
    from emelab import tz, ui
    rows = [{"sun_moon_deg": 90, "snr_spread": -1.0}, {"sun_moon_deg": 90, "snr_spread": -1.8},
            {"sun_moon_deg": 5, "snr_spread": 3.0}, {"sun_moon_deg": 90, "snr_spread": -4.0}]
    assert ui.planner_best_rows(rows, 10.0) == [True, True, False, False]
    lt, name, assumed = tz.local_time(50.0, 14.4, datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc))
    if assumed:                     # without timezonefinder: solar time rounded to the hour, UTC+1 at 14.4° E
        assert (lt.hour, name) == (13, "UTC+1")
    else:                           # real zone: Prague is on summer time (CEST, UTC+2) in July
        assert (lt.hour, name) == (14, "Europe/Prague")


def test_local_time_without_timezonefinder(monkeypatch):
    from datetime import datetime, timezone
    from emelab import tz
    monkeypatch.setattr(tz, "zone_name", lambda lat, lon: None)
    lt, name, assumed = tz.local_time(41.6, -73.9, datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc))
    assert assumed and name == "UTC-5" and lt.hour == 7


def test_click_in_who_can_i_work_opens_planner(monkeypatch):
    from emelab import ui
    rk = [{"call": "OK1KIR"}, {"call": "DF3GJ"}]
    # the callback works on streamlit's session state: call it with a plain dict standing in
    fake = {"sg_rank_sel_0": {"selection": {"rows": [], "cells": [[1, "Nominativo"]]}}, "tabs_on": ["signal"]}
    monkeypatch.setattr(ui, "_st", type("S", (), {"session_state": fake}))
    ui._open_in_planner_cb("sg_rank_sel_0", rk, {"id": 7}, 12.0)
    assert fake["em_p_pcall"] == "DF3GJ" and fake["em_p_setup"] == 7 and fake["em_p_minel"] == 12.0
    assert fake["em_p_auto"] and fake["main_tab"] == "🗓️ Pianificatore" and "planner" in fake["tabs_on"]
    assert fake["sg_rank_sel_n"] == 1 and fake["pl_sub"] == "🗓️ Finestre"


def test_a_pass_under_way_keeps_its_true_start_and_end():
    """During a pass the table said that it began at the current hour, with fewer hours; the last one was cut at the end of
    the period."""
    from datetime import datetime, timedelta, timezone
    from emelab import planner
    stn = {"lat": 41.6, "lon": 13.0, "height_m": 100.0}
    setup = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "gain_dbi": 52, "tx_w": 18, "nf_db": 0.7,
             "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12}
    t0 = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
    whole = planner.daily(planner.windows(stn, setup, t0, 3, 15, 10.0))
    assert len(whole) == 3
    for h in (6, 10, 13):
        now = t0 + timedelta(hours=h, minutes=20)
        rows = planner.daily(planner.windows(stn, setup, t0 + timedelta(hours=h), 2, 15, 10.0), now=now)
        assert [(r["start"], r["end"], r["hours"]) for r in rows[:2]] == [(r["start"], r["end"], r["hours"]) for r in whole[:2]]
        assert rows[0]["best_utc"] >= now                            # but the best moment is still to come
    after = whole[0]["end"] + timedelta(minutes=40)
    rows = planner.daily(planner.windows(stn, setup, after.replace(minute=0), 2, 15, 10.0), now=after)
    assert rows[0]["start"] == whole[1]["start"]                     # a pass already over is left out


def test_who_can_i_work_gives_the_same_best_moment_at_every_minute():
    from datetime import datetime, timedelta, timezone
    from emelab import astro, dx
    t0 = datetime(2026, 12, 23, 9, tzinfo=timezone.utc)
    me, other = dx.station("24G", 2.4, 18, "offset"), dx.station("24G", 4.5, 30)
    o = [{"call": "OK1KIR", "loc": astro.locator_to_latlon("JO70EB"), "model": other}]
    got = {(r["best"]["utc"], r["hours_common"]) for m in (0, 7, 41, 95)
           for r in dx.rank(me, (41.6, 13.0), o, "24G", t0 + timedelta(minutes=m), 24.0)}
    assert len(got) == 1 and next(iter(got))[0].minute % 15 == 0


def test_a_sked_is_proposed_only_while_the_moon_is_up_at_both_ends():
    """It was always half an hour before and after the best moment, even with the Moon already down for one of the two."""
    from datetime import datetime, timedelta, timezone

    import numpy as np

    from emelab import astro, dx
    me, us = (41.52, 13.29), astro.locator_to_latlon("EM13QC")
    t0 = datetime(2026, 12, 24, 19, tzinfo=timezone.utc)
    clear = lambda times: [t <= datetime(2026, 12, 25, 1, 5, tzinfo=timezone.utc) for t in times]      # my obstacles
    r = dx.rank(dx.station("24G", 2.4, 18, "offset"), me, [{"call": "W5LUA", "loc": us, "model": dx.station("24G", 5.0, 80)}],
                "24G", t0, 6.1, 20.0, 5.0, my_ok=clear)[0]
    a, b = dx.sked_span(r["best"]["utc"], me, us, t0, 5.0, clear)
    assert a <= r["best"]["utc"] <= b <= datetime(2026, 12, 25, 1, 5, tzinfo=timezone.utc) and a < b
    assert dx.moon_elevations([a, b], np.array([me, us], float)).min() >= 5.0
    assert b - a < timedelta(hours=1)
    # both see it for hours: half an hour before and after, but never in the past
    de = astro.locator_to_latlon("JO62PK")
    best = datetime(2026, 12, 24, 22, tzinfo=timezone.utc)
    half = timedelta(minutes=30)
    assert dx.sked_span(best, me, de, t0, 5.0) == (best - half, best + half)
    assert dx.sked_span(best, me, de, best, 5.0) == (best, best + half)


def test_the_ranking_agrees_with_the_windows_and_its_margin_with_the_signals():
    """«Who can I work» gave the moment of the highest Moon and a margin without the correction learned from the QSOs: not
    the best moment, probability and margin shown by the windows of the same station."""
    from datetime import datetime, timedelta, timezone

    import pytest

    from emelab import astro, dx, planner
    me_loc, h = (41.6, 13.0), 100.0
    stn = {"lat": me_loc[0], "lon": me_loc[1], "height_m": h}
    setup = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "gain_dbi": 52, "tx_w": 18, "nf_db": 0.7,
             "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12}
    t0 = datetime(2026, 12, 24, 0, tzinfo=timezone.utc)
    me = dx.station("24G", 2.4, 18, "offset")
    for loc, d, w in (("JO62PK", 5.0, 40), ("EM13QC", 5.0, 80), ("JO70EB", 2.4, 5)):
        there, other = astro.locator_to_latlon(loc), dx.station("24G", d, w)
        for off in (0.0, -4.2, 2.0):
            r = dx.rank(me, me_loc, [{"call": loc, "loc": there, "model": other}], "24G", t0, 48.0, offset_db=off, h_me=h)[0]
            b = r["best"]
            assert b["margin_db"] == pytest.approx(min(b["snr_a_hears_b"], b["snr_b_hears_a"]) - b["threshold_db"])
            rows = planner.daily(planner.windows(stn, setup, t0, 2, 15, 10.0, there))
            planner.qso_chances(rows, me, me_loc, other, there, "24G", offset_db=off, h_me=h)
            q = max((x["qso"] for x in rows if x["qso"]["utc"] <= t0.replace(day=26)), key=lambda q: q["margin_db"])
            assert (b["utc"], r["probability"], b["snr_a_hears_b"]) == (q["utc"], q["probability"], q["snr_me"])
            # nothing better at any quarter of an hour of that pass
            row = next(x for x in rows if x["qso"] is q)
            n = int((row["end"] - row["start"]).total_seconds() // 900) + 1
            links = [dx.link_at(row["start"] + i * timedelta(minutes=15), me, me_loc, other, there, "24G", h_a=h, offset_db=off)
                     for i in range(n)]
            assert b["margin_db"] == pytest.approx(max(k["margin_db"] for k in links))
