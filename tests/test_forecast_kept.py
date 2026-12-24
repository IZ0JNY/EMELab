"""The weather forecast comes back by itself after a failure, in every tab that uses it."""
import os
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("erfa")


class Clock(datetime):
    ahead = timedelta(0)

    @classmethod
    def now(cls, tz=None):
        return datetime.now(tz) + cls.ahead


@pytest.fixture
def kept(monkeypatch):
    from emelab import ui_meteo
    monkeypatch.setattr(ui_meteo._st, "session_state", {})
    monkeypatch.setattr(ui_meteo, "datetime", Clock)
    monkeypatch.setattr(Clock, "ahead", timedelta(0))
    return ui_meteo.kept_forecast


def test_a_failure_is_tried_again_after_a_minute_and_a_good_one_after_half_an_hour(kept):
    calls, answer = [], [OSError("no net")]

    def fetch():
        calls.append(1)
        if isinstance(answer[0], Exception):
            raise answer[0]
        return answer[0]

    def at(seconds):
        Clock.ahead = timedelta(seconds=seconds)
        return kept(("x",), fetch)
    assert at(0) == (None, answer[0]) and at(50) == (None, answer[0])
    assert len(calls) == 1                                  # offline: no wait at every click
    answer[0] = ["one"]
    assert at(61) == (["one"], None) and at(1800) == (["one"], None)
    assert len(calls) == 2
    answer[0] = OSError("no net")
    assert at(61 + 1801) == (["one"], None)                 # reading again failed: the last good one stays
    answer[0] = ["two"]
    assert at(61 + 1801 + 30) == (["one"], None)
    assert at(61 + 1801 + 62) == (["two"], None)
    assert len(calls) == 4
    assert at(0) == (["two"], None) and len(calls) == 5     # the PC clock was put back


def test_the_assistant_gets_the_forecast_after_a_first_failure_and_drops_it_when_the_station_moves(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.setenv("EMELAB_RENDER", "")
    from emelab import astro, db as edb, ui_meteo, weather
    calls = []

    def series(lat, lon, start, days, timeout=10.0):
        calls.append((lat, lon))
        if len(calls) == 1:
            raise OSError("no net")
        t0 = start.replace(hour=0, minute=0, second=0, microsecond=0)
        return [{"utc": t0 + timedelta(hours=h), "t_c": 9.0, "rh": 88.0, "p_hpa": 1010.0, "wind_ms": 1.0, "gust_ms": 2.0,
                 "rain_prob": 0.0, "rain_mmh": 0.0, "cloud_pct": 10.0} for h in range(24 * days)]
    monkeypatch.setattr(weather, "open_meteo_series", series)
    D = edb.DB()
    lat, lon = astro.locator_to_latlon("JN61PM")
    D.save_station(callsign="IZ0XXX", locator="JN61PM", lat=lat, lon=lon, height_m=100.0)
    D.save_setup("24 demo", 24.048, {"band_ghz": 24.048, "D_m": 2.4, "nf_db": 0.7, "tx_w": 20})
    D.commit()
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)

    def text():
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        return " | ".join(e.value for e in [*at.markdown, *at.caption])
    assert "Previsioni meteo non disponibili" in text()
    assert "Previsioni meteo non disponibili" in text() and len(calls) == 1
    monkeypatch.setattr(ui_meteo, "FORECAST_RETRY_S", 0)
    page = text()
    assert "Meteo da te adesso" in page and "umidità 88 %" in page and "non disponibili" not in page
    assert at.session_state["wz_fc"] and len(calls) == 2
    lat2, lon2 = astro.locator_to_latlon("JO62QM")
    D.save_station(callsign="IZ0XXX", locator="JO62QM", lat=lat2, lon=lon2, height_m=30.0)
    D.commit()
    text()
    assert calls[-1] == (lat2, lon2) and at.session_state["wz_fc_at"] == (lat2, lon2)


def test_the_sun_picture_and_the_sdrconnect_version_are_asked_again_after_a_minute(monkeypatch):
    from emelab import sdrconnect, ui_noise_views, weather
    now, calls, down = [1e9], [], [True]

    def answer(good):
        def get(*a, **k):
            calls.append(1)
            if down[0]:
                raise OSError("no net")
            return good
        return get
    monkeypatch.setattr("time.time", lambda: now[0])
    monkeypatch.setattr(ui_noise_views, "_picture", answer(b"sun"))
    monkeypatch.setattr(ui_noise_views, "_FAILED", {})
    monkeypatch.setattr(weather, "_get", answer(b"The current version is 1.0.11"))
    monkeypatch.setattr(sdrconnect, "_LATEST", {})
    for ask, good in ((lambda: ui_noise_views._fetch("u"), b"sun"), (sdrconnect.latest_version, "1.0.11")):
        calls.clear()
        down[0] = True
        assert ask() is None and ask() is None and len(calls) == 1
        down[0] = False
        now[0] += 61
        assert ask() == good
