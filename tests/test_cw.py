"""⌨️ CW tab: DeepCW port, EME pre-filter, live engine (fake sound card: never a source in the app), Doppler modes."""
import json
import os
import threading
import time
import urllib.request

import numpy as np
import pytest

from emelab import cw_doppler, cw_live, deepcw, morse

MSG = "VVV IZ0JNY DE OK1KIR OOO OOO RRR TNX 73"


@pytest.fixture(scope="module")
def model():
    m = deepcw.load_model()
    assert m is not None and m.narrow
    return m


def test_deepcw_decodes_clean_and_below_the_noise(model):
    assert deepcw.decode(morse.synth(MSG, wpm=15, pitch=700), 700, model) == MSG
    got = deepcw.decode(morse.synth(MSG, wpm=12, pitch=700, snr_db=-3, seed=3), 700, model)
    assert "DE OK1KIR OOO OOO RRR TNX 73" in got


def test_streaming_gives_the_same_text_for_any_block_size(model):
    x = morse.synth(MSG, wpm=15, pitch=650, snr_db=6, seed=2)
    out = []
    for blk in (37, 800, 5000):
        s = deepcw.DeepCwStream(model, 650)
        for i in range(0, len(x), blk):
            s.process(x[i:i + blk])
        s.flush()
        out.append(" ".join(s.text.split()))
    assert out[0] == out[1] == out[2]


def _run(model, x, f0, bw, eme):
    s = deepcw.DeepCwStream(model, f0)
    t = deepcw.EmeTone(f0, bw)
    for i in range(0, len(x), 320):
        c = x[i:i + 320]
        s.process(t.process(c) if eme else c)
    s.flush()
    return " ".join(s.text.split())


@pytest.mark.parametrize("spread,snr", [(25, 10), (150, 10)])
def test_eme_prefilter_reads_a_spread_signal(model, spread, snr):
    """Libration spread (Rayleigh fading over «spread» Hz): DeepCW alone fails, with the rebuilt tone it reads."""
    x = morse.synth(MSG, wpm=12, pitch=700, snr_db=snr, spread_hz=spread, seed=3)
    bw = deepcw.eme_bw(spread)
    assert "OK1KIR" not in _run(model, x, 700, bw, False)
    assert "RRR TNX 73" in _run(model, x, 700, bw, True)


def test_doppler_modes_as_wsjtx():
    d0, d = -14820.0, -9640.0
    assert cw_doppler.corrections("CFOM", d0, d) == (d0 / 2, -d0 / 2)
    assert cw_doppler.corrections("Full", d0, d) == (d, -d)
    assert cw_doppler.corrections("OwnEcho", d0, d) == (d0, 0.0)
    assert cw_doppler.corrections("OnDxEcho", d0, d) == (d, d - d0)
    assert cw_doppler.corrections("CallDx", d0, d) == (0.0, -d0)
    assert cw_doppler.corrections("None", d0, d) == (0.0, 0.0)
    for m in ("CFOM", "OwnEcho"):                       # my own echo lands on the pitch
        assert cw_doppler.own_echo_offset(m, d0, d) == pytest.approx(0.0)
    assert cw_doppler.PARTNER["OwnEcho"] == "OnDxEcho" and cw_doppler.PARTNER["None"] == "Full"


class FakeCard:
    """Stands in for q65lab.Capture in the tests (48 kHz float samples written by the test)."""
    rate = 48000

    def __init__(self, device=None, channel="Mono", rate=48000, seconds=20.0):
        self.device = device
        self.buf = np.zeros(48000 * 20, np.float32)
        self.n = 0
        self.level_db = -30.0
        self._lock = threading.Lock()

    def start(self):
        return self

    def stop(self):
        pass

    def write(self, x):
        with self._lock:
            idx = (self.n + np.arange(len(x))) % len(self.buf)
            self.buf[idx] = x
            self.n += len(x)


def _audio48(text, pitch, **kw):
    from scipy import signal
    return signal.resample_poly(morse.synth(text, pitch=pitch, fs=3200, **kw), 15, 1).astype(np.float32)


def test_engine_tracks_the_nearest_signal_and_decodes(model):
    card, msgs = FakeCard(), []
    eng = cw_live.CwEngine(card, pitch=700, span=100, spread_hz=0.0, publish=msgs.append)
    x = _audio48(MSG, 731, wpm=14, snr_db=8, seed=5)
    for i in range(0, len(x), 4800):
        card.write(x[i:i + 4800])
        eng.feed(eng.dec.process(eng._pull()), now=1_800_000_000 + i / 48000)
    eng.deep.flush()
    assert abs(eng.target - 731) <= 4
    text = " ".join(s for _, s in eng.transcript)
    assert "OK1KIR" in text and "TNX 73" in text
    cols = [json.loads(m) for m in msgs if '"col"' in m]
    assert len(cols) > 300 and len(cols[-1]["v"]) == 101 and cols[-1]["df"] == 2.0
    assert any('"pend"' in m for m in msgs)


def test_eme_prefilter_is_automatic_with_spread():
    eng = cw_live.CwEngine(FakeCard(), spread_hz=2.0)
    assert not eng.eme_on
    eng.configure(spread_hz=28.0)
    assert eng.eme_on and eng.tone.bw_hz == deepcw.eme_bw(28.0)
    eng.configure(eme="off")
    assert not eng.eme_on


def test_span_follows_the_band():
    assert cw_live.span_for_band("10G") == 100 and cw_live.span_for_band("24G") == 250


def test_decimator_keeps_a_tone():
    d = cw_live.Decimator(48000)
    t = np.arange(48000 * 2) / 48000
    y = np.concatenate([d.process(c) for c in np.array_split(np.sin(2 * np.pi * 700 * t).astype(np.float32), 37)])
    assert abs(len(y) - 6400) <= 2
    f = np.fft.rfftfreq(len(y[3200:]), 1 / 3200)[np.argmax(np.abs(np.fft.rfft(y[3200:])))]
    assert abs(f - 700) < 2


def test_live_server_streams_and_records(tmp_path, monkeypatch, model):
    monkeypatch.setattr(cw_live, "rec_dir", lambda: tmp_path)
    monkeypatch.setattr("emelab.q65lab.Capture", FakeCard)
    eng = cw_live.ensure(7, pitch=700.0, span=100)
    try:
        port = cw_live.server().port
        x = _audio48("TEST", 700, wpm=18)
        eng.src.write(x)
        time.sleep(0.6)
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/stream", timeout=5)
        first = r.readline().decode()
        assert first.startswith("data:") and json.loads(first[5:])["k"] == "hist"
        p = urllib.request.urlopen(f"http://127.0.0.1:{port}/set?rec=1", timeout=5).read().decode()
        assert p.endswith(".wav") and os.path.getsize(p) > 1000
        urllib.request.urlopen(f"http://127.0.0.1:{port}/set?target=640", timeout=5).read()
        assert eng.target == 640 and not eng.track
        assert cw_live.ensure(7, pitch=710.0) is eng and eng.pitch == 710.0      # same card: same engine
    finally:
        cw_live.stop()


def test_cw_tab_renders_with_a_card(tmp_path, monkeypatch):
    """The CW tab with the IC-9700 card found (fake): live page, correspondent and Doppler boxes, no exceptions."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import q65lab
    monkeypatch.setattr(q65lab, "input_devices", lambda: [{"index": 3, "name": "Microfono (USB Audio CODEC)",
                                                           "api": "MME", "rate": 48000}])
    monkeypatch.setattr(q65lab, "Capture", FakeCard)
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    try:
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert any(t.key == "cw_dx_call" for t in at.text_input)
        assert cw_live.engine() is not None
    finally:
        cw_live.stop()


def test_cw_link_is_chosen_in_the_cw_tab(tmp_path, monkeypatch):
    """The Radio tab is gone: the CW tab holds the link to the radio; without one the commands stay disabled."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import icom, q65lab, settings
    monkeypatch.setattr(q65lab, "input_devices", lambda: [])
    monkeypatch.setattr(icom, "rigctld_alive", lambda *a: False)
    settings.save_settings(radio_source="lan")                    # left by a version with the Radio tab
    from streamlit.testing.v1 import AppTest

    def page():
        from emelab import ui_cw
        ui_cw.tab()
    at = AppTest.from_function(page, default_timeout=60).run()
    assert not at.exception and at.radio(key="cw_link").value == "" and at.toggle(key="cw_cmd").disabled
    for src in ("serial", "rigctld"):
        at.radio(key="cw_link").set_value(src).run()
        assert not at.exception, [e.value for e in at.exception]
        assert settings.load_settings()["radio_source"] == src and not at.toggle(key="cw_cmd").disabled
    at.number_input(key="cw_link_tcp").set_value(4533).run()
    assert settings.load_settings()["radio_rport"] == 4533
    at.radio(key="cw_link").set_value("").run()
    assert at.toggle(key="cw_cmd").disabled


def test_transverters_in_the_station_tab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from streamlit.testing.v1 import AppTest

    def page():
        from emelab import ui_transverters
        ui_transverters.box()
    at = AppTest.from_function(page, default_timeout=60).run()
    assert not at.exception and list(at.dataframe[0].value["rf_mhz"]) == [10368.0, 24048.0, 47088.0]
