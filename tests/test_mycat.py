"""📚 My Device Catalogue: a component added from its datasheet PDF. The reader finds part number, maker, category
and the values of each category (LNA, waveguide switch, cable with connectors, GaN FET, TWT); the PDF is kept on this
PC and linked to the component; the tab saves a component typed by hand and keeps it when it is saved again."""
import io
import os
import sqlite3

import pytest

from emelab import parts, parts_pdf as pp

HMC = """Analog Devices Welcomes Hittite Microwave Corporation
HMC751LC4
GaAs pHEMT MMIC LOW NOISE AMPLIFIER, 17 - 27 GHz
Electrical Specifications, TA = +25° C, Vdd = 3V, Idd = 70 mA
Parameter Min. Typ. Max. Units
Gain 22 25 dB
Noise Figure 2.2 2.6 dB
Output Power for 1 dB Compression (P1dB) 10 13 dBm
HMC751LC4 www.analog.com
"""
CABLE = """SUCOFLEX 126E microwave cable assembly, Huber+Suhner
Frequency range DC to 26.5 GHz
Attenuation at 24 GHz 1.25 dB/m
Connectors: 2.92 mm male to SMA female
"""
SWITCH = """Waveguide Switch WR-42 18 - 26.5 GHz  Model 45512H-1002
Insertion loss 0.1 0.2 dB
Isolation 60 70 dB
VSWR 1.10:1
Coil voltage 28 VDC
"""
GAN = """CGHV1F025 25 W, DC - 15 GHz, 40 V, GaN HEMT
Wolfspeed's CGHV1F025 is a gallium nitride (GaN) high electron mobility transistor (HEMT)
Saturated Output Power Psat 25 W
"""
TWT = """Traveling Wave Tube Amplifier VTU-6191 24.0 - 24.25 GHz
CPI Communications & Power Industries
Helix voltage 6200 V
Saturated output power 40 W
"""


class _D:
    def __init__(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row


def test_lna_datasheet():
    r = pp.read(HMC, "hmc751lc4.pdf")
    assert (r["part"], r["maker"], r["category"], r["tech"]) == ("HMC751LC4", "Analog Devices", "lna", "GaAs")
    assert (r["f_lo"], r["f_hi"], r["gain_db"], r["nf_db"], r["p1db_dbm"]) == (17.0, 27.0, 25.0, 2.2, 13.0)
    assert r["_lines"]["nf_db"] == "Noise Figure 2.2 2.6 dB"          # the PDF line, to check it


def test_cable_loss_per_metre_and_connectors():
    r = pp.read(CABLE, "sucoflex.pdf")
    assert (r["category"], r["maker"]) == ("cable", "Huber+Suhner")
    assert (r["f_hi"], r["loss_db_m"], r["loss_f_ghz"]) == (26.5, 1.25, 24.0)
    assert (r["conn_a"], r["conn_b"]) == ("2.92 mm (K)", "SMA")
    assert pp.read("Cable loss 38 dB/100 ft at 10 GHz")["loss_db_m"] == pytest.approx(38 / 30.48, abs=1e-3)


def test_switch_gan_fet_twt():
    s = pp.read(SWITCH, "sw.pdf")
    assert (s["category"], s["part"], s["waveguide"]) == ("passive", "45512H-1002", "WR-42")
    assert (s["il_db"], s["iso_db"], s["vswr"], s["coil_v"]) == (0.1, 70.0, 1.1, 28.0)
    g = pp.read(GAN, "")
    assert (g["category"], g["part"], g["maker"], g["tech"], g["f_hi"]) == ("gan_fet", "CGHV1F025", "Wolfspeed", "GaN", 15.0)
    assert g["psat_dbm"] == pytest.approx(43.98, abs=0.01)                # 25 W
    t = pp.read(TWT, "")
    assert (t["category"], t["part"], t["maker"], t["helix_kv"]) == ("twt", "VTU-6191", "CPI", 6.2)
    assert t["psat_dbm"] == pytest.approx(46.02, abs=0.01)
    assert pp.read("") == {"_lines": {}}                                   # a scan: nothing invented


def test_pdf_kept_and_extra_values_survive_a_correction(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    D = _D()
    path = pp.store(b"%PDF-1.4 test", "HMC751LC4", "Analog Devices")
    assert os.path.isfile(path) and os.path.dirname(path) == str(tmp_path / "datasheets")
    assert pp.store(b"%PDF-1.4 test", "HMC751LC4", "Analog Devices") == path      # same file stored once
    parts.save(D, part="SF126E", maker="Huber+Suhner", type="cable", f_hi_ghz=26.5, pdf_path=path, verified=1,
               extra={"loss_db_m": 1.25, "conn_a": "2.92 mm (K)", "conn_b": "SMA", "where": ["🔧 Laboratorio"], "x": None})
    parts.save(D, part="SF126E", maker="Huber+Suhner", type="cable", f_hi_ghz=26.5, notes="corretto", verified=1)
    r = parts.find(D, "SF126E", "Huber+Suhner")
    assert r["pdf_path"] == path and r["notes"] == "corretto"
    assert parts.extra(r) == {"loss_db_m": 1.25, "conn_a": "2.92 mm (K)", "conn_b": "SMA", "where": ["🔧 Laboratorio"]}
    pp.remove(path)
    assert not os.path.exists(path)
    pp.remove(__file__)                                                     # never outside the datasheets folder
    assert os.path.exists(__file__)


def test_driver_and_predriver_are_power_devices():
    D = _D()
    parts.save(D, part="MyDriver", maker="me", type="driver", f_lo_ghz=10.0, f_hi_ghz=10.5, psat_dbm=33.0, verified=1)
    parts.save(D, part="MyCable", maker="me", type="cable", f_lo_ghz=0.0, f_hi_ghz=26.5, verified=1)
    rows = parts.devices(D, 10.368, "PA")
    d = next(r for r in rows if r["part"] == "MyDriver")
    assert d["role"] == "driver" and d["origin"] == "mine"
    assert not any(r["part"] == "MyCable" for k in ("PA", "LNA", "SW", "TWT", "TRV") for r in parts.devices(D, 10.368, k))


def test_pdf_text_roundtrip(tmp_path):
    """a real PDF (made here with matplotlib) read by the same reader the app uses"""
    mpl = pytest.importorskip("matplotlib")
    mpl.use("Agg")
    import matplotlib.pyplot as plt
    from emelab import stations
    fig = plt.figure(figsize=(8.27, 11.69))
    for i, ln in enumerate(HMC.strip().splitlines()):
        fig.text(0.05, 0.95 - i * 0.03, ln, fontsize=10)
    buf = io.BytesIO()
    fig.savefig(buf, format="pdf")
    plt.close(fig)
    r = pp.read(stations.pdf_text(buf.getvalue()), "hmc751lc4.pdf")
    assert (r["part"], r["category"], r["nf_db"]) == ("HMC751LC4", "lna", 2.2)


SCRIPT = """
import sys
sys.path.insert(0, {root!r})
from emelab import ui_mycat, db
ui_mycat.tab(db.DB())
"""


def test_tab_adds_a_cable_by_hand(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_string(SCRIPT.format(root=root), default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    at.selectbox(key="mc_0_none_cat").set_value("cable").run()
    at.text_input(key="mc_0_none_part").set_value("SF126E").run()
    at.text_input(key="mc_0_none_maker").set_value("Huber+Suhner").run()
    at.number_input(key="mc_0_none_cable_f_hi").set_value(26.5).run()
    at.number_input(key="mc_0_none_cable_loss_db_m").set_value(1.25).run()
    at.selectbox(key="mc_0_none_cable_conn_a").set_value("2.92 mm (K)").run()
    at.selectbox(key="mc_0_none_cable_conn_b").set_value("SMA").run()
    at.button(key="mc_0_none_save").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("SF126E" in s.value for s in at.success)
    from emelab import db
    r = parts.find(db.DB(), "SF126E", "Huber+Suhner")
    assert r["type"] == "cable" and r["f_hi_ghz"] == 26.5 and r["verified"] == 1
    assert parts.extra(r)["conn_a"] == "2.92 mm (K)" and parts.extra(r)["loss_db_m"] == 1.25
    tab = [d.value for d in at.dataframe if "Connettori" in d.value.columns][0]
    assert tab.iloc[0]["Connettori"] == "2.92 mm (K) ↔ SMA" and "1.25 dB/m" in tab.iloc[0]["Dato chiave"]
    at.button(key="mc_edit_b").click().run()                     # edit: the form shows the saved values
    assert not at.exception, [e.value for e in at.exception]
    assert at.number_input(key="mc_2_none_cable_loss_db_m").value == 1.25


SCRIPT_MARKET = """
import sys
sys.path.insert(0, {root!r})
from emelab import ui, db
ui._power_tab(db.DB())
"""


def test_market_chip_used_in_the_sspa_simulation(tmp_path, monkeypatch):
    """a power chip of the market survey: the missing thermal data are asked for, then one click adds it to
    My Device Catalogue and selects it for the band in ⚡ RF Power"""
    pytest.importorskip("streamlit")
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_string(SCRIPT_MARKET.format(root=root), default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    from emelab import lna_market
    rows = sorted([p for p in lna_market.load()["pa_parts"] if lna_market.in_band(p, 10.368)],
                  key=lambda p: -(p.get("psat_dbm") or -99))
    at.selectbox(key="mkp_10.368").set_value(next(i for i, p in enumerate(rows) if p["part"] == "TGA2238")).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("R giunzione–case" in w.value and "PAE" in w.value for w in at.warning)      # asks for the datasheet
    k = "mku_TGA2238_Qorvo_none"
    assert at.number_input(key=f"{k}_psat_dbm").value == 47.78
    at.number_input(key=f"{k}_rth_jc").set_value(1.2).run()
    at.number_input(key=f"{k}_pae_pct").set_value(30.0).run()
    at.button(key=f"{k}_use").click().run()
    assert not at.exception, [e.value for e in at.exception]
    from emelab import db
    r = parts.find(db.DB(), "TGA2238", "Qorvo")
    assert r["type"] == "pa" and r["verified"] == 1 and parts.extra(r)["rth_jc"] == 1.2 and r["tech"] == "GaN"
    rows = parts.devices(db.DB(), 10.368, "PA")
    i = at.session_state["pw_dev_PA"]
    assert rows[i]["part"] == "TGA2238" and rows[i]["rth_jc"] == 1.2 and rows[i]["pae_pct"] == 30.0
    assert at.session_state["sp_psat"] == 47.78 and at.session_state["sp_eff"] == 30.0
    assert any("TGA2238" in s.value for s in at.success)


def test_common_components_of_eme_setups():
    """waveguides with the copper loss computed from the size, connectors up to their rated frequency, cables and the
    catalogue devices of the band; added to the library as ⚠️ to be checked"""
    from emelab import starter
    assert starter.wg_loss_db_m(0.900, 0.400, 10.368) == pytest.approx(0.105, abs=0.005)    # WR-90, ~0.11 dB/m
    assert starter.wg_loss_db_m(0.420, 0.170, 10.368) is None                               # WR-42 below cut-off
    r24 = starter.items(24.048)
    names = [r["part"] for r in r24]
    assert "Guida WR-42" in names and "Connettore 2.92 mm (K)" in names and "Connettore SMA" not in names
    assert "RW1136" in names and "Commutatore WR-42" in names                                # catalogue devices
    assert {r["category"] for r in r24} >= {"waveguide", "transition", "connector", "cable", "lna", "twt", "passive"}
    assert any(r["part"] == "Guida WR-12" for r in starter.items(76.032))
    D = _D()
    w = next(r for r in r24 if r["part"] == "Guida WR-42")
    parts.save(D, part=w["part"], maker=w["maker"], type="waveguide", verified=0, extra=w["extra"],
               f_lo_ghz=w["f_lo_ghz"], f_hi_ghz=w["f_hi_ghz"])
    h = next(r for r in starter.items(24.048) if r["part"] == "HMC751")
    parts.save(D, part=h["part"], maker=h["maker"], type="lna", verified=0, gain_db=h["gain_db"], nf_db=h["nf_db"])
    d = next(r for r in parts.devices(D, 24.048, "LNA") if r["part"] == "HMC751")
    assert d["check"] and not d["verified"]                                                  # still to be checked
    assert parts.extra(parts.find(D, "Guida WR-42", "—"))["loss_db_m"] == pytest.approx(0.34, abs=0.01)
