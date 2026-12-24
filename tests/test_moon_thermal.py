"""🌡️ Heat map of the Moon: regolith model, microwave brightness per band, offset of the Moon-noise peak."""
import random
from datetime import datetime, timezone

import numpy as np
import pytest

pytest.importorskip("erfa")

from emelab import moon_thermal as mt, recenter as rc, rotor, sky

ROME = (41.75, 12.95, 100.0)


def test_regolith_table_matches_diviner():
    """Equator: ~385 K at noon, ~95 K before dawn, ~255 K at depth (Hayne et al. 2017); colder towards the poles."""
    t = mt.table()
    eq = t["T"][0]
    assert 375 < eq[:, 0].max() < 395
    assert 85 < eq[:, 0].min() < 105
    assert 240 < eq[:, -1].mean() < 270
    i60 = int(np.argmin(abs(t["lat"] - 60)))
    assert t["T"][i60, :, 0].max() < eq[:, 0].max() - 50
    # the hottest hour of the surface is just after noon, the heat lags more below
    lt = t["lt"]
    assert -3 <= lt[np.argmax(eq[:, 0])] < 20
    iz = int(np.argmin(abs(t["z"] - 0.05)))
    assert lt[np.argmax(eq[:, iz])] > lt[np.argmax(eq[:, 0])]


def test_table_file_is_the_solver():
    """The shipped table is what solve() gives (a short check on two latitudes)."""
    r = mt.solve(lats=[0.0, 45.0], days=8)
    t = mt.table()
    for i, la in enumerate((0.0, 45.0)):
        j = int(np.argmin(abs(t["lat"] - la)))
        assert np.abs(r["T"][i, :, 0] - t["T"][j, :, 0]).max() < 3.0


@pytest.mark.parametrize("f_ghz, swing", [(7.8, 16.0), (19.35, 40.2), (37.0, 76.1)])
def test_equator_swings_like_tognolatti(f_ghz, swing):
    """Brightness swing (K, max − min over the lunar day) at the equator seen from above: within 7 K of the curves of
    Di Carlofelice & Tognolatti (Icarus 357, 114240, 2021), which the penetration depth is fitted to."""
    eq = mt.table()["T"][0]
    tb = mt.brightness(eq, np.ones(len(eq)), None, abs_len=mt.ABS_LEN_M_GHZ / f_ghz)
    assert np.ptp(tb) == pytest.approx(swing, abs=7.0)


@pytest.mark.parametrize("band", [10, 24, 47, 76, 134])
def test_moon_table_is_the_thermal_model(band):
    """sky.MOON_TB, used for the noise measurements, and the heat map agree: mean, swing and lag over the lunar day."""
    t0, t1, lag = sky.MOON_TB[band]
    m0, m1, mlag = mt.harmonic(*mt.day_curve(float(band)))
    assert m0 == pytest.approx(t0, abs=1.0)
    assert m1 == pytest.approx(t1, abs=0.6)
    assert mlag == pytest.approx(lag, abs=0.6)


@pytest.mark.parametrize("band, hpbw, offset", [(10, 0.82, 0.0039), (24, 0.35, 0.0122), (47, 0.18, 0.0768),
                                                (76, 0.11, 0.1441)])
def test_noise_offset_like_the_article(band, hpbw, offset):
    """18/12/2026 18 UTC, 2.4 m dish: same offsets as the independent calculation of the article on iz0jny.it."""
    t = datetime(2026, 12, 18, 18, 0, tzinfo=timezone.utc)
    r = mt.beam_offset(t, 41.52, 13.29, 100.0, float(band), hpbw, cross_step_deg=hpbw / 2)
    assert r["r_deg"] == pytest.approx(offset, rel=0.1)


def test_limb_is_colder_at_microwaves():
    e, _ = mt.fresnel_emissivity(np.array([1.0, 0.2]))
    assert 0.9 < e[0] < 0.97 and e[1] < e[0]


def test_noise_peak_moves_towards_the_warm_limb():
    """18/12/2026 17 UTC, waxing gibbous in the south: the lit, warm limb is on the right (west, higher azimuth).
    The Moon-noise peak moves that way, more at 47 GHz than at 10 GHz, and the correction points back."""
    t = datetime(2026, 12, 18, 17, 0, tzinfo=timezone.utc)
    out = {}
    for f in (10.368, 24.048, 47.088):
        hp = sky.hpbw_deg(f, 2.4)
        out[f] = mt.beam_offset(t, *ROME, f, hp, n=161, cross_step_deg=rc.step_deg(hp))
    assert all(r["x_deg"] > 0 for r in out.values())
    assert out[10.368]["r_deg"] < 0.007 < out[24.048]["r_deg"] < 0.03 < out[47.088]["r_deg"] < 0.12
    d = out[47.088]["disc"]
    assert np.nanmax(d["map"]) > d["mean"] + 50


def test_surface_map_has_day_and_night():
    t = datetime(2026, 12, 18, 17, 0, tzinfo=timezone.utc)
    d = mt.disc(t, *ROME, None, n=121)
    assert np.nanmax(d["map"]) > 330 and np.nanmin(d["map"]) < 130


def test_thermal_correction_sent_after_a_good_check(monkeypatch):
    from tests.test_recenter import FakeDish
    random.seed(2)
    monkeypatch.setattr(rotor, "enabled", lambda: True)
    monkeypatch.setattr(rotor, "_log", lambda e: None)
    rotor._state["last_t"] = 0.0
    fd = FakeDish(el=35.0, hpbw=0.365, y=2.4, moon_az_axis=0.08, moon_el=0.05)
    cr = rc.Cross(hpbw_deg=0.365, get_status=fd.status, y_db=2.4, measure=fd.measure, send=fd.send, sleep=fd.sleep,
                  settle_s=0.0)
    cr.run()
    v = rc.Verify(cr, extra=(-0.03, -0.012))
    v.run()
    assert v.verdict["ok"] and v.extra_done
    assert fd.off == pytest.approx([cr.result["az"] - 0.03, cr.result["el"] - 0.012], abs=2e-3)
    assert "peak_db" in v.after


def test_echo_loss_small_at_24_and_counts_at_47():
    """Pointing at the noise peak instead of the centre: ~0.06 dB at 24 GHz, ~0.5 dB at 47 GHz (2.4 m); zero at 0."""
    r = 0.262
    assert mt.echo_loss_db(0.0, sky.hpbw_deg(47.088, 2.4), r) == 0.0
    assert mt.echo_loss_db(0.03, sky.hpbw_deg(24.048, 2.4), r) < 0.15
    assert 0.3 < mt.echo_loss_db(0.09, sky.hpbw_deg(47.088, 2.4), r) < 0.8
