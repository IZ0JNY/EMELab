"""🛒 Market Survey: the survey file, new products (🆕) and their datasheets, the comparison with the user's LNA,
the band/type filter, prices, the downloaded survey, and the tab in both languages."""
import os
from datetime import date

import pytest

from emelab import lna_market


def test_survey_file_is_complete_and_sourced():
    sv = lna_market.load()
    assert sv["date"] and sv["parts"] and sv["pa_parts"] and sv["makers"]
    for p in sv["parts"] + sv["pa_parts"]:
        assert p["part"] and p["maker"]
        assert p.get("source", "").startswith("http"), p["part"]          # every part has its page
    makers = {m["maker"] for m in sv["makers"]}
    assert {"Qorvo", "MACOM"} <= makers and any("YiFeng" in m for m in makers)
    for band in (10.368, 24.048, 47.088, 76.032):
        assert len([p for p in sv["parts"] if lna_market.in_band(p, band)]) >= 3, band
    assert any(p["part"] == "YPA47-4653C1" and lna_market.in_band(p, 47.088) for p in sv["pa_parts"])


def test_compare_with_my_lna():
    sv = {"parts": [{"part": "A", "maker": "x", "f_lo_ghz": 8, "f_hi_ghz": 12, "nf_db": 0.5},
                    {"part": "B", "maker": "x", "f_lo_ghz": 8, "f_hi_ghz": 12, "nf_db": 1.5},
                    {"part": "C", "maker": "x", "f_lo_ghz": 8, "f_hi_ghz": 12, "nf_db": None},
                    {"part": "D", "maker": "x", "f_lo_ghz": 20, "f_hi_ghz": 30, "nf_db": 0.5}]}
    setup = {"band_ghz": 10.368, "nf_db": 0.9, "line_loss_db": 0.2, "spill": 0.9}
    rows = lna_market.compare(sv, 10.368, setup)
    assert [r["part"] for r in rows] == ["A", "B", "C"]                 # best NF first, unknown last, other band out
    assert rows[0]["d_gt_db"] > 0 > rows[1]["d_gt_db"] and rows[2]["d_gt_db"] is None
    assert lna_market.compare(sv, 10.368, None)[0]["d_gt_db"] is None


def test_new_products_since_last_look(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    sv = lna_market.load()
    for p in sv["parts"] + sv["pa_parts"]:
        assert p.get("first_seen"), p["part"]
        assert lna_market.link(p).startswith("http")                    # 📄 opens the datasheet (or the product page)
    new = lna_market.new_parts(sv, lna_market.seen_date())             # first look: everything after the first survey
    names = {p["part"] for p in new}
    assert {"TGM2635-CP", "QPA2811"} <= names                          # Qorvo X-band GaN 100 W / 60 W (Ivan's example)
    assert all(p["kind"] in ("LNA", "SSPA") for p in new) and not any(p["part"] == "TGA2238" for p in new)
    lna_market.mark_seen(sv)                                           # «✔ Li ho visti»
    assert lna_market.new_parts(sv, lna_market.seen_date()) == []
    later = dict(sv, pa_parts=sv["pa_parts"] + [{"part": "X1", "maker": "y", "f_lo_ghz": 9, "f_hi_ghz": 11,
                                                 "first_seen": "2099-01-01", "source": "https://x"}])
    assert [p["part"] for p in lna_market.new_parts(later, lna_market.seen_date())] == ["X1"]


def test_devices_by_band_and_type():
    from emelab import ui_lna_market as u
    sv = lna_market.load()
    fin = u.devices(sv, 10.368, "SSPA finale")
    assert fin and all(r["dev_type"] == "SSPA finale" for r in fin)
    assert fin[0]["part"] == "QPB1024"                                  # strongest first (500 W)
    assert any(r["part"] == "QPA1022D" for r in u.devices(sv, 10.368, "Driver"))
    assert u.devices(sv, 10.368, "Transistor discreto") and not u.devices(sv, 47.088, "Transistor discreto")
    every = u.devices(sv, 24.048)
    assert {"LNA", "Transistor discreto"} <= {r["dev_type"] for r in every}
    assert u.devices(sv, 76.032, "LNA")


def test_price_text():
    assert lna_market.price({"price": None}) == ""
    assert lna_market.price({"price": 85, "price_currency": "EUR", "price_seller": "Mouser",
                             "price_date": "2026-11-28"}) == "€ 85 (1 pz, Mouser, 2026-11-28)"
    assert lna_market.price({"price": 1234.5, "price_currency": "USD"}) == "$ 1 234.50 (1 pz)"


def test_downloaded_survey_wins_when_newer(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    base = lna_market.load()
    (tmp_path / "lna_market.json").write_text(json.dumps(dict(base, date="2000-01-01")), encoding="utf-8")
    assert lna_market.load()["date"] == base["date"]                    # older download: the shipped one
    (tmp_path / "lna_market.json").write_text(json.dumps(dict(base, date="2099-01-01")), encoding="utf-8")
    assert lna_market.load()["date"] == "2099-01-01"
    (tmp_path / "lna_market.json").write_text("{broken", encoding="utf-8")
    assert lna_market.load()["date"] == base["date"]
    monkeypatch.setenv("EMELAB_NO_UPDATE_CHECK", "1")
    assert lna_market.refresh(force=True) is False                      # switched off: never contacts GitHub


def test_age_and_ideas():
    assert lna_market.age_days({"date": "2026-11-01"}, date(2026, 11, 26)) == 25
    assert lna_market.age_days({"date": None}) is None
    for band in (10.368, 24.048, 47.088, 76.032, 122.25, 134.928):
        assert lna_market.ideas(band)


@pytest.mark.parametrize("lang", ["it", "en"])
def test_market_survey_tab(tmp_path, monkeypatch, lang):
    pytest.importorskip("erfa")
    from emelab import astro, db as edb, i18n, parts
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", lang)
    monkeypatch.setenv("EMELAB_TABS", "all")
    monkeypatch.setenv("EMELAB_NO_UPDATE_CHECK", "1")
    D = edb.DB()
    lat, lon = astro.locator_to_latlon("JN45FA")
    D.save_station(callsign="IZ0XXX", locator="JN45FA", lat=lat, lon=lon, height_m=100.0)
    D.save_setup("10 GHz demo", 10.368, {"band_ghz": 10.368, "D_m": 1.2, "eta_ap": 0.6, "gain_dbi": 40, "tx_w": 20,
                                         "nf_db": 0.9, "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12})
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    try:
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        head = ("🛒 Mercato componenti: semiconduttori LNA e SSPA in commercio" if lang == "it"
                else "🛒 Market Survey: LNA and SSPA semiconductors on the market")
        assert head in [h.value for h in at.subheader]
        col = "ΔG/T se sostituisce il tuo (dB)" if lang == "it" else "ΔG/T if it replaces yours (dB)"
        assert any(col in df.value.columns for df in at.dataframe)
        md = " ".join(m.value for m in at.markdown)
        assert "[TGM2635-CP](https://www.qorvo.com/products/r/ra004526)" in md     # 🆕 list: part → datasheet
        at.button(key="lm_add").click().run()
        assert not at.exception
        assert any(r["origin"] in ("mine", "edited") for r in parts.devices(edb.DB(), 10.368, "LNA"))
        at.selectbox(key="lm_type").set_value("SSPA finale").run()
        assert not at.exception
        at.button(key="mk_tab_seen").click().run()                      # «✔ Li ho visti»: no 🆕 left
        assert not at.exception
        assert not lna_market.new_parts(lna_market.load(), lna_market.seen_date())
        at.selectbox(key="lm_band").set_value(76.032).run()
        assert not at.exception
    finally:
        i18n.set_lang("it")
