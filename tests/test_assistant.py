"""🧭 Assistant: every answer to «What do you want to do today?» opens its part of the page, with the searches."""
import os
import re

import pytest

pytest.importorskip("erfa")


def margin_of(row):
    from emelab import dx
    mode = row["Modo"].split("-")[1].split()[0]
    return min(row["Lo ricevi a (dB)"], row["Ti riceve a (dB)"]) - dx.q65_threshold_db(mode, row["Mutual spread (Hz)"])


def test_every_goal_of_the_assistant_opens(tmp_path, monkeypatch):
    """«Plan a QSO» always ended in an error: the backup panel on the same page had a button with the same key."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.setenv("EMELAB_RENDER", "")                       # only the open tab, as in the real program
    from emelab import astro, db as edb, ui, weather
    monkeypatch.setattr(ui, "_learned_offset", lambda *a, **k: {"n": 9, "offset_db": -5.0, "mad_db": 1.0, "rows": []})
    monkeypatch.setattr(weather, "open_meteo_series", lambda *a, **k: [])
    D = edb.DB()
    lat, lon = astro.locator_to_latlon("JN61PM")
    D.save_station(callsign="IZ0XXX", locator="JN61PM", lat=lat, lon=lon, height_m=100.0)
    D.save_setup("24 demo", 24.048, {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "gain_dbi": 52, "tx_w": 20,
                                     "nf_db": 0.7, "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12})
    D.upsert_station("OK1KIR", locator="JO70EB", eme=1, data={"directory": {"24G": {"antenna": "4.5 m dish", "power_w": 30}}})
    D.commit()
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    for goal in ("chain", "analyse", "plan"):
        at.radio(key="wz_goal").set_value(goal).run()
        assert not at.exception, (goal, [e.value for e in at.exception])
    at.button(key="wz_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Culmine" in getattr(d.value, "columns", []) for d in at.dataframe)
    at.button(key="wz_rank_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Momento migliore (UTC)" in getattr(d.value, "columns", []) for d in at.dataframe)
    assert any("presunto" in m.value and "atmosfera standard" in m.value for m in at.markdown)      # the budget is without a forecast
    # the message for the sked says the same numbers as the table above it, with what EMELab learned from the QSOs
    row = next(d.value for d in at.dataframe if "Lo ricevi a (dB)" in getattr(d.value, "columns", [])).iloc[0]
    text = next(c.value for c in at.code if "sked" in c.value)
    mine, yours = map(float, re.search(r"about (-?\d+) dB at my end and (-?\d+) dB at yours", text).groups())
    assert abs(mine - row["Lo ricevi a (dB)"]) < 0.6 and abs(yours - row["Ti riceve a (dB)"]) < 0.6, text
    assert abs(row["Margine (dB)"] - margin_of(row)) < 0.15, row


def test_the_moon_distance_is_from_the_station_like_in_the_other_tabs():
    """The Assistant gave it from the centre of the Earth: up to 6,400 km more than Live and Planner at the same moment."""
    from datetime import datetime, timezone

    from emelab import astro, wizard
    at = (41.525, 13.274, 200.0)
    now = wizard.sky_now_text(*at, [])
    assert abs(now["dist_km"] - astro.sky(now["now"], *at).moon.dist_km) < 0.01
    w = wizard.moon_windows(*at, [{"az_da": 0, "az_a": 360, "el_min": 5}], datetime(2026, 12, 24, tzinfo=timezone.utc), 2)[0]
    assert abs(w["dist_km"] - astro.sky(w["best_utc"], *at).moon.dist_km) < 0.01
