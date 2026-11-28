"""🌐 Dpol tab: the spatial polarisation offset on a world grid, the Faraday estimate and the frequency in use."""
import math
from datetime import datetime, timezone

import numpy as np

from emelab import astro, dpol, dx

T = datetime(2026, 11, 28, 22, 0, tzinfo=timezone.utc)
ME = (41.526, 13.275)                                   # JN61PM


def test_same_as_dx_and_wsjtx_formula():
    """The vectorised Dpol is the one of the Live tab / Planner (dx.pol_angle, WSJT-X astro.f90)."""
    for o in [(52.0, 5.0), (40.0, -75.0), (-33.9, 151.2), (35.6, 139.7), (-23.0, -46.0)]:
        a, b = astro.sky(T, *ME), astro.sky(T, *o)
        ref = dx.spatial_pol_offset(dx.pol_angle(ME[0], a.moon.az, a.moon.el), dx.pol_angle(o[0], b.moon.az, b.moon.el))
        got = dpol.at(T, ME, [o])[0]["dpol"]
        assert abs(got - ref) < 1e-6
        assert abs(dpol.at(T, ME, [o])[0]["el_dx"] - b.moon.el) < 0.05


def test_world_grid():
    w = dpol.world(T, ME, 1.0)
    assert w["dpol"].shape == (180, 360)
    up = w["el"] > 0
    assert np.isnan(w["dpol"][~up]).all() and not np.isnan(w["dpol"][up]).any()
    assert np.nanmax(np.abs(w["dpol"])) <= 90.0
    # at our own place Dpol is 0
    i, j = int(ME[0] + 90), int(ME[1] + 180)
    assert abs(w["dpol"][i, j]) < 3.0
    # the sub-lunar point has the Moon at the zenith and roughly half the Earth sees the Moon
    sla, slo = w["sub"]
    _, el, _ = dpol.moon_azel_pa(T, np.array([sla]), np.array([slo]))
    assert el[0] > 88.0
    area = np.sum(up * np.cos(np.radians(w["lat"]))[:, None]) / np.sum(np.cos(np.radians(w["lat"]))[:, None] * np.ones_like(up))
    assert 0.45 < area < 0.52


def test_horizon_line_has_moon_on_horizon():
    lo, la = dpol.horizon_line(T, 73)
    ok = ~np.isnan(lo)
    _, el, _ = dpol.moon_azel_pa(T, la[ok], lo[ok])
    assert np.abs(el).max() < 1.0


def test_fold_and_loss():
    assert dpol.fold(100.0) == -80.0 and dpol.fold(-100.0) == 80.0 and dpol.fold(180.0) == 0.0
    assert abs(dpol.loss_db(45.0) - 3.01) < 0.01 and abs(dpol.loss_db(60.0) - 6.02) < 0.01
    assert dpol.loss_db(90.0) == 30.0


def test_faraday_scales_with_one_over_f2_and_is_negligible_above_10ghz():
    rows = {round(r["f_mhz"]): r for r in dpol.faraday_table(T, ME, 10368.0)}
    r144, r10 = rows[144], rows[10368]
    assert abs(r144["one_way_deg"] / r10["one_way_deg"] - (10368.0 / 144.0) ** 2) < 1e-6
    assert r10["path_deg"] < 0.5 and r10["current"]
    # ITU-R P.531 formula, by hand: 2.36e4 · B∥ · N_T / f²
    f = dpol.faraday_one_way(T, *ME, 1000.0, vtec=20.0)
    assert math.isclose(f["deg"], math.degrees(2.36e4 * f["b_par_t"] * f["stec_tecu"] * 1e16 / 1e18), rel_tol=1e-9)
    assert 5e-6 < abs(f["b_par_t"]) < 7e-5


def test_real_freq():
    trvs = [{"name": "10GHz", "rf_mhz": 10368.0, "if_mhz": 144.0}, {"name": "24GHz", "rf_mhz": 24048.0, "if_mhz": 144.0}]
    assert dpol.real_freq(24048100000, trvs, 10.368) == (24048.1, "wsjtx", None)
    mhz, src, trv = dpol.real_freq(144100000, trvs, 24.048)            # IF: the setup in use says which transverter
    assert src == "wsjtx_if" and trv == "24GHz" and abs(mhz - 24048.1) < 1e-6
    assert dpol.real_freq(None, trvs, 10.368) == (10368.0, "setup", None)
    assert dpol.real_freq(7074000, trvs, 47.088)[1] == "setup"         # HF: not an EME band, the setup in use


def test_pass_and_series():
    ts = dpol.pass_times(ME, T, 30.0, 15.0)
    assert ts and all(dpol.moon_azel_pa(t, np.array([ME[0]]), np.array([ME[1]]))[1][0] > 0 for t in ts[:3])
    s = dpol.series(ME, [(52.0, 5.0), (35.6, 139.7)], ts[0], 6.0, 30.0)
    assert s["dpol"].shape == (13, 2)


def test_land_mask():
    m = dpol.land_mask(360, 180)
    assert m[90 - 42, 180 + 13] and not m[90 - 30, 180 - 40]        # Italy is land, the mid-Atlantic is not


def test_pass_around_holds_the_time_or_the_next_pass():
    ts = dpol.pass_around(ME, T)
    el = [dpol.moon_azel_pa(t, np.array([ME[0]]), np.array([ME[1]]))[1][0] for t in ts]
    assert ts and min(el) > 0 and ts[0] <= T <= ts[-1]           # 22 UTC: the Moon is up at JN61PM
    later = dpol.pass_around(ME, datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc))
    assert later and all(dpol.moon_azel_pa(t, np.array([ME[0]]), np.array([ME[1]]))[1][0] > 0 for t in later[::6])
