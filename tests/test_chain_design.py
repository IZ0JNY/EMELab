"""🔧 Chain Design: stages filled from the device catalogue (own components, catalogue, market survey), A vs B deltas,
each swap on its own, and the ranked suggestions from the chain, the measurements and the QSO reports."""
import pytest

from emelab import chain_design as cd, db as edb, parts


@pytest.fixture
def D(tmp_path):
    D = edb.DB(tmp_path / "t.sqlite")
    parts.save(D, part="MY-LNA-24", maker="Me", type="lna", f_lo_ghz=23.5, f_hi_ghz=24.5, gain_db=28.0, nf_db=0.9)
    parts.save(D, part="CAVO-K", maker="H+S", type="cable", f_lo_ghz=0.0, f_hi_ghz=26.5, extra={"loss_db_m": 1.0,
                                                                                               "loss_f_ghz": 24.0, "length_m": 2})
    return D


def test_options_and_values(D):
    op = cd.options(D, 24.048, "lna", {"parts": [{"part": "NEW1", "maker": "X", "f_lo_ghz": 20, "f_hi_ghz": 30, "nf_db": 0.6}]})
    keys = [o["key"] for o in op]
    assert keys[0] == "mine:MY-LNA-24|Me"                     # own components first
    assert "market:NEW1|X" in keys
    by = {o["key"]: o for o in op}
    s = cd.new_stage("LNA", "lna", a="mine:MY-LNA-24|Me", b="market:NEW1|X")
    va, ass_a = cd.values(s, "a", by, "rx")
    assert va == {"gain_db": 28.0, "nf_db": 0.9} and not ass_a
    vb, ass_b = cd.values(s, "b", by, "rx")
    assert vb["nf_db"] == 0.6 and vb["gain_db"] == 20.0 and ass_b == {"gain_db", "nf_db"}     # market values: presunto
    s["vb"] = {"_dev": "market:NEW1|X", "gain_db": 25.0}
    assert cd.values(s, "b", by, "rx")[0]["gain_db"] == 25.0
    s["b"] = cd.SAME
    assert cd.values(s, "b", by, "rx")[0] == va
    cab = cd.options(D, 24.048, "cable")
    v, _ = cd.values(cd.new_stage("Cavo", "cable", a=cab[0]["key"]), "a", {cab[0]["key"]: cab[0]}, "rx")
    assert cd.loss_db("cable", v, 24.048) == pytest.approx(2.0, abs=0.01)


def test_delta_and_single_swaps():
    sw = cd.to_chain(cd.new_stage("Relè", "switch"), {"loss_db": 0.2}, 24.0, "rx")
    a = [sw, {"name": "LNA", "gain_db": 25.0, "nf_db": 1.5}, {"name": "TRV", "gain_db": 15.0, "nf_db": 3.0}]
    b = [sw, {"name": "LNA", "gain_db": 25.0, "nf_db": 0.9}, a[2]]
    tx = [{"name": "PA", "gain_db": 20.0, "psat_dbm": 43.0, "p1db_dbm": 41.0, "vdc": 24.0, "idc_a": 4.0}]
    A, B = cd.evaluate(a, tx, 30.0, 20.0), cd.evaluate(b, tx, 30.0, 20.0)
    d = cd.delta(A, B)
    assert d["d_nf_db"] < 0 and d["d_tsys_K"] < 0 and d["d_gt_db"] > 0 and d["d_p_db"] == 0
    assert d["d_echo_db"] == pytest.approx(d["d_gt_db"])
    rows = cd.single_swaps(a, b, tx, tx, ["Relè", "LNA", "TRV"], ["PA"], 30.0, 20.0, [1], [])
    assert rows[0]["stage"] == "LNA" and rows[0]["d_gt_db"] == pytest.approx(d["d_gt_db"])


def test_suggestions_from_catalogue_measurements_and_qsos(D):
    from datetime import datetime, timezone
    setup = {"id": 1, "name": "24", "band_ghz": 24.048, "D_m": 1.2, "eta_ap": 0.6, "gain_dbi": 47, "nf_db": 1.5,
             "line_loss_db": 0.3}
    cfg = {"rx": [cd.new_stage("Relè", "switch", va={"loss_db": 0.3}), cd.new_stage("LNA", "lna", va={"nf_db": 1.5}),
                  cd.new_stage("TRV", "trv")], "tx": [cd.new_stage("PA", "pa")]}
    survey = {"parts": [{"part": "NEW1", "maker": "X", "f_lo_ghz": 20, "f_hi_ghz": 30, "nf_db": 0.6}]}
    opts_rx = [cd.options(D, 24.048, s["role"], survey) for s in cfg["rx"]]
    opts_tx = [cd.options(D, 24.048, s["role"], survey) for s in cfg["tx"]]
    vals = lambda sts, ops, k: [cd.values(s, "a", {o["key"]: o for o in op}, k)[0] for s, op in zip(sts, ops)]
    # QSO reports: I hear them worse than they hear me
    for i, (s, r) in enumerate((("-26", "-20"), ("-25", "-19"), ("-24", "-21"))):
        D.add_qso(utc=datetime(2026, 11, 1 + i, tzinfo=timezone.utc), call=f"T{i}EST", band="1.25cm", freq_mhz=24048.1,
                  mode="Q65", rst_sent=s, rst_rcvd=r)
    sug = cd.suggest(D, 24.048, setup, cfg, opts_rx, opts_tx, vals(cfg["rx"], opts_rx, "rx"), vals(cfg["tx"], opts_tx, "tx"),
                     30.0, 10.0)
    areas = [s["area"] for s in sug]
    lna = next(s for s in sug if s["area"] == "LNA")
    assert "NEW1" in lna["text"] and lna["source"] == "mercato" and lna["gain_db"] > 0
    assert "Perdite prima dell'LNA" in areas
    assert "Ricezione o trasmissione?" in areas and "QSO al limite" in areas
    gains = [s["gain_db"] for s in sug if s["gain_db"] is not None]
    assert gains == sorted(gains, reverse=True)                # most useful first
    for s in sug:                                              # every template has its English text
        from emelab import i18n
        i18n.set_lang("en")
        try:
            assert i18n.tr(s["tmpl"]) != s["tmpl"]
        finally:
            i18n.set_lang("it")
