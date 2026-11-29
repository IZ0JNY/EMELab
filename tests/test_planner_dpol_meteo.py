"""0.1.30: the Planner windows with Dpol and the weather (rain and clouds) at both ends."""
from datetime import datetime, timedelta, timezone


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
