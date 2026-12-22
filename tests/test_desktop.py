

def test_no_message_cache_in_the_page():
    """Streamlit's cache of large messages breaks pages that refresh parts every second («Cached ForwardMsg MISS»)."""
    import tomllib
    from pathlib import Path
    c = tomllib.loads((Path(__file__).parents[1] / ".streamlit/config.toml").read_text(encoding="utf-8"))
    assert c["global"]["minCachedMessageSize"] >= 1e9
