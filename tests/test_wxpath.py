"""🌧️ Meteo e pioggia: rain (ITU-R P.838-3 / P.618), clouds and the hour-by-hour link with both ends."""
import math
from datetime import datetime, timedelta, timezone

import pytest

from emelab import wxpath


@pytest.mark.parametrize("f,kh,ah,kv,av", [(10, 0.01217, 1.2571, 0.01129, 1.2156), (20, 0.09164, 1.0568, 0.09611, 0.9847),
                                           (30, 0.2403, 0.9485, 0.2291, 0.9129)])
def test_p838_coefficients_match_the_table(f, kh, ah, kv, av):
    k, a = wxpath.rain_coeffs(f, 0.0, 0.0)          # horizontal path, horizontal polarisation
    assert k == pytest.approx(kh, rel=0.02) and a == pytest.approx(ah, rel=0.01)
    k, a = wxpath.rain_coeffs(f, 0.0, 90.0)
    assert k == pytest.approx(kv, rel=0.02) and a == pytest.approx(av, rel=0.01)


def test_rain_specific_against_oe2igl_tables():
    """OE2IGL/DF3GJ calculator: 10 GHz 10 mm/h ≈ 0.21 dB/km, 76 GHz 100 mm/h ≈ 30 dB/km."""
    assert wxpath.rain_specific(10.368, 10, 30) == pytest.approx(0.21, abs=0.03)
    assert wxpath.rain_specific(76.032, 100, 30) == pytest.approx(30.4, rel=0.1)
    assert wxpath.rain_specific(24.048, 0) == 0.0


def test_rain_slant_grows_at_low_elevation_and_stops_above_the_rain_height():
    lo = wxpath.rain_slant(24.048, 3, 10, 0.1, 3.0, 42)["a_db"]
    hi = wxpath.rain_slant(24.048, 3, 60, 0.1, 3.0, 42)["a_db"]
    assert lo > hi > 0
    assert wxpath.rain_slant(24.048, 3, 30, 3.5, 3.0, 42)["a_db"] == 0.0     # station above the rain height


def test_side_splits_the_causes_and_adds_sky_noise():
    dry = wxpath.side(24.048, 30, {"t_c": 10, "rh": 70, "p_hpa": 1010, "cloud_low": 0, "cloud_mid": 0, "rain_mmh": 0,
                                   "freezing_m": 2500}, 42)
    wet = wxpath.side(24.048, 30, {"t_c": 10, "rh": 95, "p_hpa": 1005, "cloud_low": 100, "cloud_mid": 80, "rain_mmh": 2,
                                   "freezing_m": 2500}, 42)
    assert dry["a_rain_db"] == 0 and dry["a_cloud_db"] == 0 and dry["a_db"] == pytest.approx(dry["a_gas_db"])
    assert wet["a_rain_db"] > 0.5 and wet["a_cloud_db"] > 0.1 and wet["t_sky"] > dry["t_sky"] + 30
    assert wet["a_db"] == pytest.approx(wet["a_o2_db"] + wet["a_h2o_db"] + wet["a_cloud_db"] + wet["a_rain_db"])
    assert "acqua liquida delle nubi" in wet["assumed"]
    no_fl = wxpath.side(24.048, 30, {"t_c": 10, "rh": 95, "rain_mmh": 2}, 42)
    assert "altezza della pioggia" in no_fl["assumed"]


def test_timeline_rain_costs_signal_in_both_directions():
    pytest.importorskip("erfa")
    from emelab import dx
    t0 = datetime(2026, 11, 29, 0, 0, tzinfo=timezone.utc)
    me = dx.station("24G", 2.4, 40, "offset", tsys_K=120)
    other = dx.station("24G", 3.0, 30, "prime")
    hours = {t0 + timedelta(hours=i): None for i in range(50)}

    def series(rain):
        return {t: {"utc": t, "t_c": 8, "rh": 85, "p_hpa": 1008, "cloud_low": 90 if rain else 0, "cloud_mid": 50,
                    "rain_mmh": rain, "freezing_m": 2400} for t in hours}
    my_loc, dx_loc = (41.5, 12.9), (52.5, 13.4)
    dry = wxpath.timeline(t0, 24, 60, me, my_loc, other, dx_loc, "24G", series(0), series(0))
    wet = wxpath.timeline(t0, 24, 60, me, my_loc, other, dx_loc, "24G", series(3), series(0))
    assert dry and len(dry) == len(wet)
    for d, w in zip(dry, wet):
        assert w["rx_db"] < d["rx_db"] and w["tx_db"] < d["tx_db"] and w["echo_db"] < d["echo_db"]
        assert w["wx_loss_rx_db"] > 0.5
    flags = wxpath.best_hours(wet)
    assert any(flags) and len(wxpath.windows(wet)) >= 1


def test_link_at_without_override_is_unchanged():
    pytest.importorskip("erfa")
    from emelab import dx
    t = datetime(2026, 11, 29, 3, 0, tzinfo=timezone.utc)
    a, b = dx.station("10G", 2.4, 60), dx.station("10G", 3.0, 30)
    r1 = dx.link_at(t, a, (41.5, 12.9), b, (52.5, 13.4), "10G")
    r2 = dx.link_at(t, a, (41.5, 12.9), b, (52.5, 13.4), "10G", atm_a=(r1["atm_a_db"], r1["t_sky_a"]),
                    atm_b=(r1["atm_b_db"], r1["t_sky_b"]))
    assert r1["snr_a_hears_b"] == pytest.approx(r2["snr_a_hears_b"])
