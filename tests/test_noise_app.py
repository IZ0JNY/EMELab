"""The ☀️ Sun/Moon Noise test app (only that tab) starts and draws the tab."""
import os
os.environ["EMELAB_DEMO"] = "1"   # simulated samples for the tests only (never in the app)
import os

import pytest

pytest.importorskip("erfa")


def test_noise_app_runs(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_noise.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    text = " ".join(m.value for m in at.markdown) + " ".join(e.label for e in at.expander)
    assert "144 MHz" in text


def test_desktop_knows_the_noise_app():
    from emelab import desktop
    assert desktop.APPS["noise"]["main"] == "emelab_noise.py"
    assert os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "emelab_noise.py"))
