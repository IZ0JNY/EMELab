"""W7PUA QE/SQE calculator: the worked example of the 2003 Microwave Update paper (10.368 GHz, 1 m dish)."""
import pytest

from emelab import qe_calc as q


def test_paper_example():
    r = q.sqe(4.07, 5.94, 30.0, 250.0, 315.0, 10.368)
    assert q.intensity_k(315.0, 10.368) == pytest.approx(0.0760, abs=0.0005)
    assert r["tr"] == pytest.approx(112, abs=1)
    assert r["nf_db"] == pytest.approx(1.4, abs=0.05)
    assert r["t_sys"] == pytest.approx(142, abs=1)
    assert r["gt_db"] == pytest.approx(15.9, abs=0.1)
    assert r["g_dbi"] == pytest.approx(37.4, abs=0.1)
    assert r["s_te"] == pytest.approx(1.44, abs=0.01)


def test_no_solution_and_range():
    assert q.receiver(0.0, 30, 250) is None
    assert q.receiver(10.0, 30, 250) is None          # TE < TQ·y → negative TR
    lo, hi = q.tr_range(4.07, 30, 250)
    assert lo < 112 < hi


def test_the_suggested_cold_sky_is_always_colder_than_the_ground():
    for f in (10.368, 24.048, 47.088):
        assert all(q.tq_suggested(f, el) < q.TE_DEFAULT for el in (None, -20, 0, 5.7, 8, 10, 30, 90))
    assert q.receiver(0.7, q.tq_suggested(24.048, 5.7), q.TE_DEFAULT)      # so the calculator has an answer


def test_vapour_and_sun_size():
    assert q.tq_suggested(10.368, 30) == 30.0
    assert q.tq_suggested(24.048, 30) == pytest.approx(90.0)
    assert q.tq_suggested(24.048, 90) == pytest.approx(60.0)
    assert q.sun_beam_factor(10.368, 5.0) == pytest.approx(1.0, abs=0.01)   # small Sun: no correction
    r = q.sqe(4.0, 12.0, 60, 250, 900, 24.048, hpbw_deg=0.36)            # 2.4 m at 24 GHz: Sun larger than the beam
    assert r["k"] < 0.6 and r["g_dbi_corr"] > r["g_dbi"]
