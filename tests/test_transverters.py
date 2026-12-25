"""Transverters: offsets, catalogue and the list in the Station tab."""
from emelab import transverters


def test_transverter_offsets_if_144():
    trvs = transverters.DEFAULT_TRANSVERTERS
    assert transverters.lo_hz(trvs[0]) == 10_224_000_000
    assert transverters.rf_to_if(24_048_200_000, trvs) == 144_200_000 and transverters.rf_to_if(432_000_000, trvs) == 432_000_000


def test_transverter_catalog_kuhne():
    by = {c["model"]: c for c in transverters.TRANSVERTER_CATALOG}
    for m, rf in (("MKU 10 G5", 10368), ("MKU 24 G3", 24048), ("MKU 47 G2", 47088)):
        assert by[m]["verified"] and by[m]["rf_mhz"] == rf and by[m]["if_mhz"] == 144
    assert [t["model"] for t in transverters.DEFAULT_TRANSVERTERS] == ["Kuhne MKU 10 G5", "Kuhne MKU 24 G3", "Kuhne MKU 47 G2"]
    assert all(t["model"] in [transverters.catalog_label(c) for c in transverters.TRANSVERTER_CATALOG] for t in transverters.DEFAULT_TRANSVERTERS)


def test_transverters_in_the_station_tab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from streamlit.testing.v1 import AppTest

    def page():
        from emelab import ui_transverters
        ui_transverters.box()
    at = AppTest.from_function(page, default_timeout=60).run()
    assert not at.exception and list(at.dataframe[0].value["rf_mhz"]) == [10368.0, 24048.0, 47088.0]
