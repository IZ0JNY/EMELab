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


def test_read_article_data_from_page_and_crossref():
    html = """<html><head><title>x</title>
    <meta name="citation_title" content="A 24 GHz LNA &amp; more"><meta name="citation_author" content="Rossi, M.">
    <meta name="citation_author" content="Bianchi, L."><meta name="citation_publication_date" content="2021/03/04">
    <meta name="citation_journal_title" content="IEEE Microwave and Wireless Components Letters">
    <meta name="citation_volume" content="31"><meta name="citation_firstpage" content="10"><meta name="citation_lastpage" content="13">
    <meta name="citation_doi" content="10.1109/LMWC.2021.1234567"><meta name="citation_issn" content="1531-1309">
    <meta property="og:description" content="We present an LNA."></head></html>"""
    d = L.parse_page(html, "https://ieeexplore.ieee.org/document/1")
    assert d["title"] == "A 24 GHz LNA & more" and d["authors"] == "Rossi, M., Bianchi, L." and d["year"] == 2021
    assert d["venue"] == "IEEE Microwave and Wireless Components Letters, vol. 31, pp. 10–13"
    assert d["doi"] == "10.1109/LMWC.2021.1234567" and d["issn"] == "1531-1309" and d["abstract"] == "We present an LNA."
    assert L.parse_page("<title>Paper</title>", "https://arxiv.org/abs/1310.3088")["arxiv"] == "1310.3088"
    cr = L.parse_crossref({"message": {"title": ["T"], "author": [{"given": "A", "family": "B"}], "DOI": "10.1/x",
                                       "issued": {"date-parts": [[2019, 5]]}, "container-title": ["J"], "volume": "3",
                                       "page": "1-2", "ISSN": ["1234-5678"], "abstract": "<jats:p>Abs</jats:p>"}})
    assert cr == {"title": "T", "authors": "A B", "year": 2019, "venue": "J, vol. 3, pp. 1-2", "doi": "10.1/x",
                  "isbn": None, "issn": "1234-5678", "abstract": "Abs"}


def test_my_entries_saved_on_this_pc(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    e = L.save_mine({"title": "Mine", "bands": [24], "topics": ["lna"], "year": 1990})
    assert (tmp_path / "literature_mine.json").exists() and e["mine"] and e["kind"] == "mine"
    rows = L.for_band(L.with_mine(L.load()), 24.048, L.LNA_TOPICS)
    assert rows[0]["title"] == "Mine"                                   # your own first
    L.delete_mine(e["id"])
    assert L.load_mine() == []


def test_add_from_link_in_the_tab(tmp_path, monkeypatch):
    pytest.importorskip("erfa")
    from emelab import astro, db as edb
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.setenv("EMELAB_TABS", "all")
    monkeypatch.setattr(L, "from_link", lambda url: {"url": url, "title": "Letto dalla pagina", "doi": "10.1/abc",
                                                     "year": 2024, "errors": []})
    D = edb.DB()
    lat, lon = astro.locator_to_latlon("JN45FA")
    D.save_station(callsign="IZ0XXX", locator="JN45FA", lat=lat, lon=lon, height_m=100.0)
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    at.text_input(key="lit_lna_url").set_value("https://example.org/paper").run()
    at.button(key="lit_lna_read").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.text_input(key="lit_lna_title").value == "Letto dalla pagina"
    at.button(key="lit_lna_save").click().run()
    assert not at.exception, [e.value for e in at.exception]
    mine = L.load_mine()
    assert mine and mine[0]["doi"] == "10.1/abc" and mine[0]["url"] == "https://example.org/paper" and mine[0]["year"] == 2024
    html = "".join(m.value for m in at.markdown if "class='lit'" in m.value)
    assert "Letto dalla pagina" in html and "✍️" in html
