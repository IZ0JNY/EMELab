"""📚 Letteratura: the collection file (every entry sourced, identifiers well formed, text in both languages), the band
filter, and the closed menu in the 🔊 LNA and ⚡ RF Power tabs in both languages."""
import os
import re

import pytest

from emelab import literature as L


def test_collection_is_complete_and_sourced():
    lit = L.load()
    assert lit["date"] and len(lit["entries"]) >= 25
    ids = [e["id"] for e in lit["entries"]]
    assert len(ids) == len(set(ids))
    for e in lit["entries"]:
        assert e["title"] and e["url"].startswith("https://"), e["id"]
        assert e["it"] and e["en"], e["id"]                              # what it says, in both languages
        assert set(e["bands"]) <= set(L.BANDS) and e["bands"], e["id"]
        assert set(e["topics"]) <= set(L.TOPICS) and e["topics"], e["id"]
        assert e["kind"] in ("ieee", "academic", "amateur", "book"), e["id"]
        if e.get("doi"):
            assert re.fullmatch(r"10\.\d{4,9}/\S+", e["doi"]), e["id"]
        if e.get("isbn"):
            assert len(re.sub(r"[^0-9X]", "", e["isbn"])) in (10, 13), e["id"]
    assert any(e["kind"] == "ieee" for e in lit["entries"]) and any(e["kind"] == "amateur" for e in lit["entries"])
    for band in (10.368, 24.048, 47.088, 76.032, 134.928):           # something for every band, in both tabs
        assert L.for_band(lit, band, L.LNA_TOPICS), band
        assert L.for_band(lit, band, L.PA_TOPICS), band


def test_band_and_topic_filter():
    lit = {"entries": [{"id": "a", "title": "A", "bands": [10], "topics": ["lna"], "year": 2001},
                       {"id": "b", "title": "B", "bands": [10, 24], "topics": ["pa"], "year": 2020},
                       {"id": "c", "title": "C", "bands": [10], "topics": ["book"], "year": 2030},
                       {"id": "d", "title": "D", "bands": [24], "topics": ["lna"], "year": 2010}]}
    assert [e["id"] for e in L.for_band(lit, 10.368, L.LNA_TOPICS)] == ["a", "c"]      # books last
    assert [e["id"] for e in L.for_band(lit, 10.368, L.PA_TOPICS)] == ["b", "c"]
    assert [e["id"] for e in L.for_band(lit, 24.048)] == ["b", "d"]                    # newest first
    assert L.nominal(134.928) == 134 and L.nominal(122.25) == 122
    assert L.ids({"doi": "10.1/x", "isbn": "978"}) == [("DOI", "10.1/x", "https://doi.org/10.1/x"), ("ISBN", "978", None)]


@pytest.mark.parametrize("lang", ["it", "en"])
def test_tabs_show_literature(tmp_path, monkeypatch, lang):
    pytest.importorskip("erfa")
    from emelab import astro, db as edb, i18n
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", lang)
    monkeypatch.setenv("EMELAB_TABS", "all")
    D = edb.DB()
    lat, lon = astro.locator_to_latlon("JN45FA")
    D.save_station(callsign="IZ0XXX", locator="JN45FA", lat=lat, lon=lon, height_m=100.0)
    D.save_setup("24 GHz demo", 24.048, {"band_ghz": 24.048, "D_m": 1.2, "eta_ap": 0.6, "gain_dbi": 47, "tx_w": 20,
                                         "nf_db": 1.2, "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12})
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    try:
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        head = ("📚 Letteratura per" if lang == "it" else "📚 Literature for") + " 24GHz"
        labels = [x.label for x in at.expander]
        assert any(lb.startswith(head) for lb in labels), labels                # LNA tab: band of the setup
        assert sum(lb.startswith(head[:-6]) for lb in labels) >= 2, labels      # and the RF Power tab
        html = "".join(m.value for m in at.markdown if "class='lit'" in m.value)
        assert "<details>" in html and "The Journey to EME on 24 GHz, Part 2" in html and "QST" in html
        assert ("Sintesi dell'abstract" if lang == "it" else "Abstract in brief") in html.replace("&#x27;", "'")
    finally:
        i18n.set_lang("it")
