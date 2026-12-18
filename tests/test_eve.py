"""♀️ EVE · Venus Noise: ephemeris, expected noise, drift-scan fit, picture (Ivan 18/12/2026)."""
import math
from datetime import datetime, timezone

import numpy as np


def test_closest_approaches_match_the_known_inferior_conjunctions():
    from emelab import venus
    got = [d.date().isoformat() for d in venus.inferior_conjunctions(datetime(2020, 1, 1), 11)]
    for want in ("2020-06-03", "2022-01-08", "2025-03-22", "2026-10-25", "2028-06-01", "2030-01-05"):
        assert any(abs((datetime.fromisoformat(g) - datetime.fromisoformat(want)).days) <= 1 for g in got), want


def test_size_distance_and_retrograde_face():
    from emelab import astro, venus
    lat, lon = astro.locator_to_latlon("JN61PM")
    v = venus.now(datetime(2028, 6, 1, 10, tzinfo=timezone.utc), lat, lon)
    assert 0.28 < v.dist_au < 0.30 and 56 < v.diam_arcsec < 60 and v.elong_deg < 2
    assert 130 < v.light_time_s < 150
    # Venus shows nearly the same face at every inferior conjunction (sub-Earth longitude ~320–350° E)
    assert 320 < v.sub_lon < 355


def test_model_agrees_with_dl0shf_7m_at_10ghz():
    """DL0SHF, 7 m dish, 10 GHz, Tsys ~150 K, January 2014 (Venus ~0.27 AU, ~62″): 0.03 dB measured."""
    from emelab import venus
    dt = venus.delta_ta(10.368, 7.0, 0.6, 62.0)
    y = 10 * math.log10(1 + dt / 150)
    assert 0.02 < y < 0.045


def test_drift_scan_fit_recovers_y_and_ignores_a_linear_drift():
    from emelab import venus_scan
    rng = np.random.default_rng(3)
    fw = 200.0
    t = np.arange(-2 * fw, 2 * fw, 0.5)
    db = -40 + 5e-3 * np.exp(-4 * math.log(2) * (t / fw) ** 2) + 0.02 * t / (4 * fw) + rng.normal(0, 0.005, t.size)
    f = venus_scan.fit(t, db, 0.0, fw)
    assert abs(f["y_mdb"] - 5.0) < 4 * f["err_mdb"] and f["err_mdb"] < 1.0
    c = venus_scan.combine([{"y_mdb": 4.0, "err_mdb": 1.0}, {"y_mdb": 6.0, "err_mdb": 1.0}])
    assert abs(c["y_mdb"] - 5.0) < 1e-9 and abs(c["err_mdb"] - 1 / math.sqrt(2)) < 1e-9
    assert venus_scan.scans_needed(5.0, 2.0) == 4


def test_plan_parks_the_dish_where_venus_will_be():
    from emelab import astro, venus, venus_scan
    lat, lon = astro.locator_to_latlon("JN61PM")
    p = venus_scan.plan(datetime(2028, 5, 16, 17, tzinfo=timezone.utc), lat, lon, 0.0, 0.82)
    v = venus.now(p.tc, lat, lon)
    assert abs(p.az - v.az) < 1e-6 and 150 < p.fwhm_s < 400 and p.t0 < p.tc < p.t1


def test_picture_turns_with_the_date():
    from emelab import astro, venus_map
    lat, lon = astro.locator_to_latlon("JN61PM")
    a, ia = venus_map.render(datetime(2028, 5, 16, 17), lat, lon, size=96)
    b, ib = venus_map.render(datetime(2028, 6, 16, 7), lat, lon, size=96)
    assert a.shape == (96, 96, 3) and a.dtype == np.uint8
    assert abs(ia["sub_obs"][1] - ib["sub_obs"][1]) > 1 and not np.array_equal(a, b)
