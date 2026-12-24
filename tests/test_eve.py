"""♀️ EVE · Venus Noise: ephemeris, expected noise, drift-scan fit, picture (Ivan 18/12/2026)."""
import math
from datetime import datetime, timedelta, timezone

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


def test_rehearsal_sources_are_about_as_weak_as_venus():
    """Ivan 18/12: a similar measurement now. Tau A > Cas A > Cyg A ≈ Venus at 10GHz with a 2.4 m dish."""
    from emelab import radio_sources as rs, sky
    t = datetime(2026, 12, 18, 23, tzinfo=timezone.utc)
    hp = sky.hpbw_deg(10.368, 2.4)
    dt = {k: rs.delta_ta(s, 10.368, 2.4, 0.6, hp, t) for k, s in rs.SOURCES.items()}
    assert 0.35 < dt["taua"] < 0.6 and 0.2 < dt["casa"] < 0.4 and 0.1 < dt["cyga"] < 0.2
    assert "jupiter" not in rs.SOURCES                     # Ivan: «lascia perdere Giove»


def test_tau_a_transits_high_at_midnight_in_december():
    from emelab import astro, radio_sources as rs
    lat, lon = astro.locator_to_latlon("JN61PM")
    t, el = rs.transit(rs.SOURCES["taua"], datetime(2026, 12, 18, 12, tzinfo=timezone.utc), lat, lon)
    assert 69 < el < 72 and t.hour in (22, 23)
    assert abs(el - (90 - abs(lat - 22.01))) < 0.5


def test_drift_plan_works_for_a_fixed_source():
    from emelab import astro, radio_sources as rs, venus_scan
    lat, lon = astro.locator_to_latlon("JN61PM")
    src = rs.SOURCES["taua"]
    p = venus_scan.plan(datetime(2026, 12, 18, 22, tzinfo=timezone.utc), lat, lon, 0.0,
                        venus_scan.effective_fwhm_deg(0.82, 0.1),
                        pos=lambda dt: (lambda a: (a[0], a[2]))(rs.altaz(src, dt, lat, lon)))
    # Tau A (dec +22°) crosses at ~15″/s·cos δ
    assert abs(p.rate_deg_s - 15.04 / 3600 * math.cos(math.radians(22))) < 0.0008


def test_gain_stability_white_noise_gives_radiometer_floor():
    import math
    import numpy as np
    from emelab import gain_stability as gs
    rng = np.random.default_rng(3)
    t = np.arange(0, 3600, 1.0)
    db = rng.normal(0, gs.ideal_mdb(2e6, 1.0) / 1000, t.size)
    al = gs.allan(t, db)
    assert abs(al[0][1] / gs.ideal_mdb(2e6, 1.0) - 1) < 0.15
    f = gs.scan_floor(t, db, 240, 60)
    assert f["drift_factor"] < 1.6 and f["sigma_mdb"] < 1.0
    # a slow 20 mdB wander makes one scan several times worse and needs more scans for Venus
    drift = 0.02 * np.sin(2 * math.pi * t / 900)
    g = gs.scan_floor(t, db + drift, 240, 60)
    assert g["drift_factor"] > 2.5
    assert gs.verdict(4.5, g["sigma_mdb"], 240)["scans"] > gs.verdict(4.5, f["sigma_mdb"], 240)["scans"]


def test_stability_analysis_per_target():
    from datetime import datetime, timedelta, timezone
    import numpy as np
    from emelab import ui_eve
    rng = np.random.default_rng(5)
    t0 = datetime(2026, 12, 18, 20, 0, tzinfo=timezone.utc)
    r = [(t0 + timedelta(seconds=i), float(-60 + rng.normal(0, 0.003))) for i in range(3600)]
    setup = {"D_m": 2.4, "eta_ap": 0.6, "nf_db": 0.8, "band_ghz": 10.368}
    res = ui_eve.stability_analysis(r, t0, None, "10G", setup, 2e6, 41.9, 12.5, 100, 200)
    assert set(res["targets"]) == {"venus", "taua", "casa", "cyga"}
    tv, ta = res["targets"]["venus"], res["targets"]["taua"]
    assert tv["scans"] >= ta["scans"] and ta["level"] in ("ok", "hard", "no")
    assert 30 < tv["scan_s"] < 900


def test_bw_options_and_scan_noise():
    from emelab import ui_eve
    o = ui_eve.bw_options_khz(2e6, 100e3)
    assert 100 in o and max(o) <= 1800
    one, scan = ui_eve.scan_noise_mdb(1e6, 1.0, 800)
    assert 4.0 < one < 4.6 and scan < one / 25


def test_fixed_spur_mask_keeps_the_band_steady():
    """A spur that hovers around the threshold makes steps with the moving filter, none with the frozen mask."""
    import numpy as np
    from emelab import sdrconnect as sc
    fs, n = 2e6, 4096
    rng = np.random.default_rng(2)
    t = np.arange(int(fs)) / fs

    def readings(fixed):
        p = sc.Params(fft_n=n, bw_hz=1e6, integ_s=0.25, spur_filter=True, spur_db=3.0, fixed_mask=fixed)
        it = sc.Integrator(p, fs)
        out = []
        for k in range(8):
            noise = (rng.normal(0, 0.01, t.size) + 1j * rng.normal(0, 0.01, t.size)) / np.sqrt(2)
            amp = 0.0016 if k % 2 else 0.0004          # spur crossing the 3 dB threshold every other block
            out += it.push((noise + amp * np.exp(2j * np.pi * 123_000 * t)).astype(np.complex64))
        return out
    mov = readings(False)
    fix = readings(True)
    assert all(r["new_spurs"] == 0 for r in mov)
    assert {r["bins"] for r in fix[1:]} == {fix[1]["bins"]}           # frozen: same bins every reading
    assert sc.frozen_keep(np.array([1, 1, 1, 9, 1, 1, 1, 1, 1, 1.0]), 2.0, guard=2).tolist() == \
        [True, False, False, False, False, False, True, True, True, True]


def test_quality_warnings():
    from emelab import sdrconnect as sc, ui_eve
    from datetime import datetime, timedelta, timezone
    t0 = datetime(2026, 12, 18, tzinfo=timezone.utc)
    q = [(t0 + timedelta(seconds=i), 1 if i in (5, 6, 7, 8, 9, 10) else 0, 35.0 if i == 3 else 10.0, 0, 0)
         for i in range(100)]
    qd = sc.quality_of(q)
    assert qd["new_spur_readings"] == 6 and qd["spur_max_db"] == 35.0 and qd["overloads"] == 0
    lv = [l for l, _ in ui_eve.quality_warnings(qd)]
    assert lv == ["bad", "warn"]
    assert ui_eve.quality_warnings(sc.quality_of([(t0, 0, 5.0, 0, 0), (t0, 0, 5.0, 1, 0)]))[0][0] == "bad"


def test_venus_names_never_cover_each_other():
    """The disc turns: with celestial north up Ovda, Thetis and Aphrodite were written one over the other (22/12/2026)."""
    from datetime import UTC, datetime, timedelta

    from emelab import ui_eve, venus_map
    for d in range(0, 480, 16):
        for up in ("zenith", "north"):
            _, info = venus_map.render(datetime(2026, 12, 22, 23, tzinfo=UTC) + timedelta(days=d), 41.9, 12.5, 50, size=560, up=up)
            fs = info["features"]
            boxes = [(x, y, 7.6 * len(f["name"]), 18) for f, (x, y) in
                     zip(fs, ui_eve.name_places(fs, 560, lambda s: 7.6 * len(s)), strict=True)]
            for i, a in enumerate(boxes):
                for b in boxes[i + 1:]:
                    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
                    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
                    assert w <= 1 or h <= 4, (d, up, fs)


def test_same_assumed_sun_in_every_tab():
    from emelab import skydome, ui_eve
    assert ui_eve.SUN_SFU_ASSUMED == skydome.QUIET_SUN_SFU_15G4 >= 500      # 200 is a value at 10.7 cm, not at 15.4 GHz


def test_best_day_of_venus_does_not_depend_on_the_day_the_page_is_opened():
    from emelab import ui_eve as u, venus
    st = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "nf_db": 0.7}
    seen = []
    for d in (23, 24):                                                   # one day in two: 26/05, then 27/05/2028
        t0 = datetime(2026, 12, d)
        w = u.windows(t0, venus.inferior_conjunctions(t0, 2.0), "24G", st, 41.52, 13.29, 100.0, 600.0, 1e5)
        seen.append([(x["side"], x["from"], x["to"], x["best"], round(x["y_best"], 3)) for x in w])
    assert seen[0] == seen[1] and len(seen[0]) == 2
    assert all(x[1] <= x[3] <= x[2] for x in seen[0])


def test_the_highest_point_is_one_number_in_the_whole_page():
    """25/12/2026 from Italy: 35° in the line above and 34° in the table, and «today» was the transit of tomorrow."""
    from emelab import ui_eve as u
    at = (41.52, 13.29, 100.0)
    t = datetime(2026, 12, 25, 14, 6, tzinfo=timezone.utc)
    top, el = u.next_top("venus", t, *at)
    assert top.date() == t.date() + timedelta(days=1) and abs(el - u.target_now("venus", top, *at)["el"]) < 1e-9
    for k in u.TARGETS:
        a, e = u.next_top(k, t, *at)
        assert t <= a < t + timedelta(hours=25.6) and u.next_top(k, t.replace(minute=59), *at) == (a, e)
        assert all(u.target_now(k, a + timedelta(minutes=m), *at)["el"] <= e + 1e-3 for m in (-20, 20))
    late = datetime(2026, 12, 31, 22, 50, tzinfo=timezone.utc)           # Tau A went through at 22:02: the next is tomorrow's
    assert late < u.next_top("taua", late, *at)[0] < late + timedelta(hours=24)
    setup = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "nf_db": 0.7}
    assert u.target_expected("venus", "24G", setup, t, *at, 600.0, 1e5)["el"] == el
