"""Every elevation on the pages is the one with the radio refraction, as in Tracking. The refraction is made 3° here:
an elevation written without it stands out by 3°, instead of a few hundredths that show only now and then."""
import os
import re
from datetime import datetime, timezone

import pytest

pytest.importorskip("erfa")
T = datetime(2027, 1, 14, 13, 0, tzinfo=timezone.utc)            # Sun and Moon both up
LAT, LON = 41.5, 13.3


@pytest.fixture
def three_degrees(monkeypatch):
    from emelab import astro
    monkeypatch.setattr(astro, "radio_refraction_deg", lambda el, h_km=0.0: 3.0)
    astro.sky.cache_clear() if hasattr(astro.sky, "cache_clear") else None
    yield
    astro.sky.cache_clear() if hasattr(astro.sky, "cache_clear") else None


def test_best_moment_of_the_planner(tmp_path, monkeypatch, three_degrees):
    """The line said EL 30° and the table under it 31° for the same minute."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.setenv("EMELAB_RENDER", "")
    from emelab import astro, db as edb, i18n, weather
    monkeypatch.setattr(weather, "open_meteo_series", lambda *a, **k: [])
    D = edb.DB()
    lat, lon = astro.locator_to_latlon("JN61PM")
    D.save_station(callsign="IZ0XXX", locator="JN61PM", lat=lat, lon=lon, height_m=100.0)
    D.save_setup("24 demo", 24.048, {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "gain_dbi": 52, "tx_w": 20,
                                     "nf_db": 0.7, "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12})
    D.upsert_station("DL7YC", locator="JO62PK", eme=1, data={"directory": {"24G": {"antenna": "2.4 m dish", "power_w": 20}}})
    D.commit()
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    i18n.set_lang("it")
    at.session_state["main_tab"] = "🗓️ Pianificatore"
    at.session_state["em_p_pcall"] = "DL7YC"
    at.run()
    at.date_input(key="sg_day").set_value(T.date()).run()
    assert not at.exception, [e.value for e in at.exception]
    line = next(m.value for m in at.markdown if m.value.startswith("Momento migliore"))
    hh, mm, mine, yours = map(int, re.search(r"\*\*(\d+):(\d+) UTC\*\* · EL (\d+)° / (\d+)°", line).groups())
    t = T.replace(hour=hh, minute=mm)
    dx_loc = astro.locator_to_latlon("JO62PK")
    assert mine == pytest.approx(astro.sky(t, lat, lon, 100.0).moon.el + 3, abs=0.6), line
    assert yours == pytest.approx(astro.sky(t, *dx_loc, 0.0).moon.el + 3, abs=0.6), line


def test_sky_dome_cold_sky_and_charts(three_degrees):
    from emelab import plots, skydome, ui_noise_views, ui_skydome
    bl = skydome.bodies(T, LAT, LON, 0.0, 24.048)
    sun, moon = (next(b for b in bl if b["kind"] == k) for k in ("sun", "moon"))
    # the dish on the Moon, by its own reading, is ON the Moon
    r = skydome.noise_when_pointing("Luna", T, LAT, LON, 0.0, 24.048, 2.4, 0.6, bl=bl, az_el=(moon["az"], moon["el_radio"]))
    assert next(x for x in r["rows"] if x["name"] == "Luna")["sep_deg"] < 0.01 and r["target"]["el_radio"] == moon["el_radio"]
    tracks = {"Luna": [(T, moon["az"], moon["el_radio"])] * 2, "Sole": [(T, sun["az"], sun["el_radio"])] * 2}
    fig = ui_skydome._dome(bl, 24.048, {"t_c": 15.0, "rh": 60.0, "p_hpa": 1013.0}, tracks, None, r["target"], r["hpbw"], [], [], [])
    assert any(f"{sun['el_radio']:+.0f}°" in a.text for a in fig.layout.annotations)
    assert any(moon["el_radio"] in (t.y or ()) for t in fig.data if t.type == "scatter")
    assert not any(moon["el"] in (t.y or ()) for t in fig.data if t.type == "scatter")
    best = ui_noise_views.suggest(T, LAT, LON, 0.0, 24.048, 2.4, 0.6, 12.0)["best"]
    assert best["el"] == moon["el_radio"]                                   # «same elevation as the Moon»
    row = plots.rows_from_measurements([{"kind": "sun", "utc": T, "calc": {"sun": {"el": 20.0, "el_radio": 23.0}}}])[0]
    assert row["sun_el"] == 23.0 and "sun_el_radio" not in plots.numeric_columns([row, dict(row)])
