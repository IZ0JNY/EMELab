"""76 and 134 GHz in every tab: atmosphere (ITU-R P.676 above 54 GHz), Moon/planet models, and the setup in use
(«Configurazione in uso») that every band selector starts from; the 🔴 Live band from WSJT-X or the setup."""
import pytest

from emelab import active, atmos, sky


def test_oxygen_and_vapour_above_54ghz():
    """ITU-R P.676 Annex 2, 15 °C, 60 % RH, sea level: 76 GHz O₂ ≈ vapour ≈ 0.4–0.5 dB at the zenith, 134 GHz
    vapour dominates (~1.5 dB) and dry air is small; 10/24/47 GHz values unchanged."""
    z76 = atmos.zenith_attenuation(76.032, 15, 60)
    z134 = atmos.zenith_attenuation(134.928, 15, 60)
    assert 0.3 < z76["oxygen"] < 0.6 and 0.35 < z76["vapour"] < 0.6
    assert 0.05 < z134["oxygen"] < 0.25 and 1.2 < z134["vapour"] < 2.0
    assert atmos.zenith_attenuation(10.368, 15, 60)["total"] == pytest.approx(0.054, abs=0.005)
    assert atmos.zenith_attenuation(47.088, 15, 60)["total"] == pytest.approx(0.91, abs=0.02)
    # the 118.75 GHz oxygen line: 122 GHz much more attenuated than 134 GHz
    assert atmos.gamma_oxygen(122.25) > 5 * atmos.gamma_oxygen(134.928)
    with pytest.raises(ValueError):
        atmos.gamma_oxygen(60.0)
    # sky noise at 20° grows with the band
    t = [atmos.sky_temperature(atmos.slant_attenuation(atmos.zenith_attenuation(f, 15, 60)["total"], 20), 15)
         for f in (10.368, 24.048, 76.032, 134.928)]
    assert t == sorted(t) and 100 < t[2] < 160 and 150 < t[3] < 230


def test_moon_tb_76_134_assumed():
    d = sky.moon_tb_detail(76.032, 0.0)
    assert d["model_band"] == 76 and d["assumed"] and 200 < d["tb"] < 300
    assert sky.moon_tb_detail(134.928, 0.0)["model_band"] == 134
    assert sky.moon_tb_detail(47.088, 0.0)["assumed"]            # swing extrapolated above 37 GHz
    assert not sky.moon_tb_detail(24.048, 0.0)["assumed"]


class _D:
    def __init__(self, rows):
        self.rows = rows

    def setups(self, band=None):
        return self.rows


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    return tmp_path


def test_setup_in_use_and_live_band(cfg):
    D = _D([{"id": 1, "name": "10GHz 2.4 m", "band_ghz": 10.368}, {"id": 4, "name": "76GHz 1 m", "band_ghz": 76.032}])
    assert active.band(D) == "10G"                       # nothing saved: the first setup
    active.set_setup(4)
    assert active.band(D) == "76G" and active.band_ghz(D) == pytest.approx(76.032)
    assert active.nearest([10.368, 24.048, 47.088, 76.032, 134.928], D) == 76.032
    assert active.nearest({"10GHz": 10.368, "76GHz": 76.032}, D, {"10GHz": 10.368, "76GHz": 76.032}.get) == "76GHz"
    assert active.setup_index([1, 4], D) == 1
    # Live: WSJT-X on an EME band leads; on the 144 MHz IF or off → the setup in use
    assert active.live_band(24_048_200_000, D) == ("24G", "wsjtx")
    assert active.live_band(144_200_000, D) == ("76G", "setup")
    assert active.live_band(None, D) == ("76G", "setup")
    assert active.band(_D([])) == "10G"
    assert active.band_key_of(134.928) == "134G"


def test_power_chips_by_role_and_links():
    from emelab import i18n, lna_market
    sv = lna_market.load()
    roles = {f: {lna_market.pa_role(p, f) for p in sv["pa_parts"] if lna_market.in_band(p, f)} for f in (76.032, 134.928)}
    assert {"pa", "driver"} <= roles[76.032] and {"pa", "driver"} <= roles[134.928]
    assert lna_market.pa_role({"psat_dbm": 28}, 76.032) == "pa" and lna_market.pa_role({"psat_dbm": 28}, 10.368) == "predriver"
    assert lna_market.lna_kind({"format": "modulo in guida (WR-10)", "f_lo_ghz": 75}) == "Modulo LNA"
    # a «Fonte» column of web addresses becomes a clickable link, in Italian and in English
    for lang, col in (("it", "Fonte"), ("en", "Source")):
        i18n._lang = lang
        kw = i18n._link_columns([{col: "https://example.org/a.pdf"}, {col: ""}], {})
        assert col in kw["column_config"]
        assert "column_config" not in i18n._link_columns([{col: "datasheet MACOM"}], {})
    i18n._lang = "it"
