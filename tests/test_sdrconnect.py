"""Noise radiometer from SDRconnect (WebSocket API): power from IQ, spur filter, windows, WebSocket client, DEMO."""
import base64
import hashlib
import json
import math
import socket
import struct
import threading
import time

import numpy as np
import pytest

from emelab import sdrconnect as sc
from emelab import ui_noise

pytest.importorskip("scipy")


def _noise(rng, n, p_dbfs, fs=2e6, birdie=None):
    amp = math.sqrt(10 ** (p_dbfs / 10) / 2)
    iq = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) * amp
    if birdie:
        iq += birdie[1] * np.exp(2j * np.pi * birdie[0] / fs * np.arange(n))
    return iq


def _read(p, p_dbfs, blocks=8, birdie=None, seed=1):
    rng = np.random.default_rng(seed)
    I, out = sc.Integrator(p, 2e6), []
    for _ in range(blocks):
        out += I.push(_noise(rng, 65536, p_dbfs, birdie=birdie))
    return out


@pytest.mark.parametrize("window", sc.WINDOWS)
@pytest.mark.parametrize("method", ["continuum", "median"])
def test_level_matches_band_power(window, method):
    """−40 dBFS white noise over 2 MHz → about −43 dBFS in the ~1 MHz measurement band, with every window."""
    p = sc.Params(window=window, method=method, integ_s=0.2)
    r = _read(p, -40.0)
    bins = r[0]["bins"]
    exp = -40 + 10 * math.log10(bins / p.fft_n)
    assert abs(r[0]["db"] - exp) < 0.1


def test_y_step_and_spur_filter():
    p = sc.Params(integ_s=0.2)
    cold = _read(p, -40.0, birdie=(150e3, 0.02))[0]
    hot = _read(p, -30.0, birdie=(150e3, 0.02), seed=2)[0]
    assert cold["spurs"] >= 1                                # the birdie is left out
    assert abs((hot["db"] - cold["db"]) - 10.0) < 0.1
    nospur = _read(sc.Params(integ_s=0.2, spur_filter=False), -40.0, birdie=(150e3, 0.02))[0]
    assert nospur["db"] > cold["db"] + 0.5                   # without the filter the birdie raises the level


def test_mask_notches_dc_and_offset():
    p = sc.Params(fft_n=1024, bw_hz=400e3, offset_hz=300e3, dc_hz=0, notches=[(300e3, 100e3)])
    m = sc.bin_mask(p, 2e6)
    f = (np.arange(1024) - 512) * 2e6 / 1024
    assert m.sum() > 0 and np.all(np.abs(f[m] - 300e3) <= 200e3)
    assert not np.any(np.abs(f[m] - 300e3) <= 50e3)


def test_params_from_dict_clamps():
    p = sc.Params.from_dict({"method": "x", "window": "y", "fft_n": 10, "integ_s": 999, "notches": [[1, 0], [2e3, 5e3]]})
    assert p.method == "continuum" and p.window == "blackmanharris" and p.fft_n == 256 and p.integ_s == 60
    assert p.notches == [(2e3, 5e3)]
    assert sc.sigma_db(1e6, 1.0) == pytest.approx(0.004343, rel=1e-3)


def test_parse_notches():
    assert ui_noise.parse_notches("150:10; -320:5, x:1; 3:0") == [(150e3, 10e3), (-320e3, 5e3)]
    assert ui_noise.y_of({"db": -40, "sem": 0.003}, {"db": -27.5, "sem": 0.004}) == {"y_db": 12.5, "y_err": 0.005}


# ---------------------------------------------------------------- WebSocket against a tiny fake SDRconnect
def _frame(op, payload):
    n = len(payload)
    h = bytes([0x80 | op]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536
                              else bytes([127]) + struct.pack(">Q", n))
    return h + payload


def _recv_client_frame(conn):
    b0, b1 = conn.recv(2)
    n = b1 & 0x7F
    if n == 126:
        n = struct.unpack(">H", conn.recv(2))[0]
    mask = conn.recv(4)
    data = b""
    while len(data) < n:
        data += conn.recv(n - len(data))
    return b0 & 0x0F, bytes(d ^ mask[i % 4] for i, d in enumerate(data))


def _fake_server(got, need=1):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    rng, frames = np.random.default_rng(3), []            # ready before anyone connects: a slow PC must not look like a pause
    for _ in range(40):
        iq = _noise(rng, 16384, -30.0)
        a = np.empty(2 * iq.size, "<i2")
        a[0::2] = np.clip(iq.real * 32768, -32767, 32767)
        a[1::2] = np.clip(iq.imag * 32768, -32767, 32767)
        frames.append(_frame(2, struct.pack("<H", 2) + a.tobytes()))

    def run():
        conn, _ = srv.accept()
        req = b""
        while b"\r\n\r\n" not in req:
            req += conn.recv(1024)
        key = [l.split(b": ")[1] for l in req.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     b"Sec-WebSocket-Accept: " + acc + b"\r\n\r\n")
        conn.settimeout(10)
        try:
            asked = 0
            while True:
                op, data = _recv_client_frame(conn)
                j = json.loads(data)
                got.append(j)
                if j["event_type"] == "iq_stream_enable" and j["value"] == "true":
                    asked += 1
                    if asked >= need:
                        break
            conn.sendall(_frame(1, json.dumps({"event_type": "property_changed", "property": "device_sample_rate",
                                               "value": "2000000"}).encode()))
            conn.sendall(_frame(1, json.dumps({"event_type": "property_changed", "property": "lna_state",
                                               "value": "3"}).encode()))
            for f in frames:
                conn.sendall(f)
            time.sleep(1.0)
        except Exception:
            pass
        finally:
            conn.close()
            srv.close()

    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1]


def test_websocket_reader_against_fake_sdrconnect():
    got = []
    port = _fake_server(got)
    r = sc.Radiometer("127.0.0.1", port, sc.Params(integ_s=0.1), demo=False)
    try:
        _until(lambda: r.readings, 30)
        assert any(j["event_type"] == "iq_stream_enable" for j in got)
        assert r.props.get("lna_state") == "3"
        assert r.readings, r.error
        bins = sc.Integrator(r.params, 2e6).used_bins
        assert abs(r.readings[0][1] - (-30 + 10 * math.log10(bins / r.params.fft_n))) < 0.3
    finally:
        r.stop()


def test_iq_stream_asked_again_when_no_samples(monkeypatch):
    """SDRconnect ignores the first request (▶ pressed later): EMELab asks again and the samples arrive."""
    monkeypatch.setattr(sc, "IQ_RETRY_S", 1.5)
    got = []
    port = _fake_server(got, need=2)
    r = sc.Radiometer("127.0.0.1", port, sc.Params(integ_s=0.1), demo=False)
    try:
        _until(lambda: r.readings, 30)
        assert r.iq_asks >= 1, (r.error, r.texts, r.bin_types, got)
        assert r.readings, r.error
        assert r.bin_types.get(2, 0) > 0 and r.texts >= 2
    finally:
        r.stop()


class FakeSDR:
    """SDRconnect as seen from its port: answers the properties, sends IQ between «true» and «false», notes how each
    client leaves."""

    def __init__(self, started="true", iq=True):
        self.started, self.iq, self.log, self.left = started, iq, [], []
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        n = 0
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            n += 1
            threading.Thread(target=self._serve, args=(n, conn), daemon=True).start()

    def _serve(self, n, conn):
        req = b""
        while b"\r\n\r\n" not in req:
            c = conn.recv(1024)
            if not c:                                       # only a look at the port
                return
            req += c
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")
        on, lock, blk = [False], threading.Lock(), np.random.default_rng(1).integers(-900, 900, 65536, "<i2").tobytes()

        def pump():
            while on[0] is not None:
                if on[0] and self.iq:
                    try:
                        with lock:
                            conn.sendall(_frame(2, struct.pack("<H", 2) + blk))
                    except OSError:
                        self.left.append((n, "reset"))
                        return
                time.sleep(0.01)
        threading.Thread(target=pump, daemon=True).start()
        try:
            while True:
                op, data = _recv_client_frame(conn)
                if op == 8:
                    self.left.append((n, "closed"))
                    break
                j = json.loads(data)
                if j["event_type"] == "get_property":
                    v = {"started": self.started, "device_sample_rate": "2000000", "device_center_frequency": "145000000"}
                    with lock:
                        conn.sendall(_frame(1, json.dumps({"event_type": "get_property_response", "property": j["property"],
                                                           "value": v.get(j["property"], "")}).encode()))
                elif j["event_type"] == "iq_stream_enable":
                    self.log.append((n, j["value"]))
                    on[0] = j["value"] == "true"
        except (OSError, ValueError):
            self.left.append((n, "gone"))
        on[0] = None
        with lock:
            conn.close()


def _until(ok, s=10):
    t0 = time.monotonic()
    while not ok() and time.monotonic() - t0 < s:
        time.sleep(0.05)
    return ok()


def test_the_iq_stream_is_given_back_when_the_reader_stops(monkeypatch):
    monkeypatch.setattr(sc, "IQ_RETRY_S", 60.0)                     # a busy test PC is not a stream that does not come
    f = FakeSDR()
    r = sc.Radiometer("127.0.0.1", f.port, sc.Params(integ_s=0.1))
    assert _until(lambda: r.receiving and r.readings)
    assert sc._iq_flag("on").exists()
    r.stop(5)
    assert not r.alive and not r.receiving and not sc._iq_flag("on").exists()
    assert _until(lambda: f.left == [(1, "closed")]), f.left
    assert f.log == [(1, "true"), (1, "false")]                     # asked once, given back once


def test_a_new_reader_starts_after_the_old_one_has_left(monkeypatch):
    monkeypatch.setattr(sc, "IQ_RETRY_S", 60.0)
    f = FakeSDR()
    try:
        a = sc.radiometer("127.0.0.1", f.port, sc.Params(integ_s=0.1), False)
        assert _until(lambda: a.receiving)
        sc.stop(3)
        b = sc.radiometer("127.0.0.1", f.port, sc.Params(integ_s=0.1), False)
        assert _until(lambda: b.receiving)
        assert f.log == [(1, "true"), (1, "false"), (2, "true")]
    finally:
        sc.stop(3)


def test_a_stream_that_does_not_come_is_released_and_the_connection_made_again(monkeypatch):
    monkeypatch.setattr(sc, "IQ_RETRY_S", 0.2)
    f = FakeSDR(iq=False)
    r = sc.Radiometer("127.0.0.1", f.port, sc.Params(integ_s=0.1))
    try:
        assert _until(lambda: any(n == 2 for n, _ in f.log), 15)
        first = [v for n, v in f.log if n == 1]
        assert first == ["true"] + ["false", "true"] * sc.RECONNECT_ASKS + ["false"]
        assert (1, "closed") in f.left
        f.iq = True
        assert _until(lambda: r.receiving)
    finally:
        r.stop(3)


def test_the_window_closing_asks_the_reader_to_leave(monkeypatch):
    monkeypatch.setenv("EMELAB_PARENT", "4242")
    assert sc.request_close("4242", 0.1)                            # nothing running: nothing to wait for
    f = FakeSDR()
    r = sc.Radiometer("127.0.0.1", f.port, sc.Params(integ_s=0.1))
    assert _until(lambda: r.receiving)
    assert sc.request_close("4242")
    assert _until(lambda: f.left == [(1, "closed")]) and _until(lambda: not r.alive)


@pytest.mark.parametrize("how,text", [("closed", "Apri SDRconnect"), ("stopped", "premi ▶"), ("silent", "non manda i dati IQ")])
def test_tracking_says_what_the_radiometer_is_missing(monkeypatch, how, text):
    from emelab import ui_recenter as ur
    monkeypatch.setattr(sc, "IQ_RETRY_S", 0.2)
    f = FakeSDR(started="false" if how == "stopped" else "true", iq=False)
    if how == "closed":
        f.srv.close()
    assert "avvia prima" in ur._radio_missing(None)
    r = sc.Radiometer("127.0.0.1", f.port, sc.Params(integ_s=0.1))
    try:
        assert _until(lambda: text in ur._radio_missing(r)), ur._radio_missing(r)
    finally:
        r.stop(3)


def test_demo_reader_gives_y():
    r = sc.Radiometer(params=sc.Params(integ_s=0.1), demo=True)
    try:
        time.sleep(0.8)
        cold = r.window(0.5)
        r.demo_hot_db = 6.0
        time.sleep(0.8)
        hot = r.window(0.3)
        assert cold and hot and abs(hot["db"] - cold["db"] - 6.0) < 0.3
    finally:
        r.stop()


def test_unsteady_judged_on_the_precision_wanted():
    p = sc.Params(target_db=0.1)
    assert ui_noise.unsteady({"n": 20, "sd": 0.05, "sem": 0.011, "drift": 0.01}, p) is None   # ±0.05 noise is fine
    assert ui_noise.unsteady({"n": 20, "sd": 0.05, "sem": 0.011, "drift": 0.2}, p) == "deriva"
    assert ui_noise.unsteady({"n": 20, "sd": 0.3, "sem": 0.07, "drift": 0.0}, p) == "incerta"
    assert ui_noise.unsteady({"n": 2, "sd": 0.0, "sem": 0.0}, p) == "corta"


def test_stats_and_clean_band():
    from datetime import datetime, timedelta, timezone
    t = datetime(2026, 12, 1, tzinfo=timezone.utc)
    r = [(t + timedelta(seconds=i), -40.0 + (0.3 if i >= 10 else 0.0)) for i in range(20)]
    w = sc.stats(r)
    assert w["n"] == 20 and abs(w["drift"] - 0.3) < 1e-9
    n = 1024
    sp = np.full(n, -70.0) + np.random.default_rng(0).normal(0, 0.2, n)
    for k in range(80, 600, 23):                     # spurs everywhere below bin 600
        sp[k] += 8
    off = sc.clean_band(sp, 2e6, 150e3, 5e3)
    assert off is not None and off > (600 - n // 2) * 2e6 / n


def test_page_sets_band_and_notches():
    r = sc.Radiometer(params=sc.Params(integ_s=0.2), demo=True)
    old = sc._RADIO
    sc._RADIO = r
    try:
        v = sc.PARAMS_VER
        assert sc.apply_from_page({"off": "150000", "bw": "200000"})
        assert r.params.offset_hz == 150000 and r.params.bw_hz == 200000 and sc.PARAMS_VER == v + 1
        assert sc.apply_from_page({"notch": "120000:3000"}) and r.params.notches == [(120000.0, 3000.0)]
        assert sc.apply_from_page({"clear_notches": "1"}) and r.params.notches == []
        assert not sc.apply_from_page({"x": "1"})
    finally:
        r.stop()
        sc._RADIO = old


def test_if_to_rf_with_the_transverter_of_the_setup_in_use():
    from emelab import transverters
    trvs = transverters.DEFAULT_TRANSVERTERS
    assert ui_noise.transverter_for(24.048, trvs)["name"] == "24GHz"
    assert ui_noise.transverter_for(47.088, trvs)["name"] == "47GHz"
    assert ui_noise.transverter_for(76.032, trvs) is None
    p = sc.Params(bw_hz=1e6, offset_hz=100e3)
    r = ui_noise.rf_info(144_000_000, p, ui_noise.transverter_for(10.368, trvs))
    assert r["lo_hz"] == 10_224_000_000 and r["rf_hz"] == pytest.approx(10_368_100_000)
    assert r["rf_lo_hz"] == pytest.approx(10_367_600_000) and r["in_if_band"]
    r = ui_noise.rf_info(144_000_000, sc.Params(), ui_noise.transverter_for(24.048, trvs))
    assert r["rf_hz"] == pytest.approx(24_048_000_000)
    assert not ui_noise.rf_info(150_000_000, sc.Params(), ui_noise.transverter_for(47.088, trvs))["in_if_band"]
    assert ui_noise.rf_info(None, sc.Params(), trvs[0]) is None


def test_sdrconnect_version_check():
    page = "<p>The current version is <b>1.0.11</b> and the minimum version of the nRSP-ST firmware is 1.0.23</p>"
    assert sc.latest_version(page) == "1.0.11"
    assert sc.newer_available("1.0.6", "1.0.11") and not sc.newer_available("1.0.11", "1.0.11")
    assert not sc.newer_available(None, "1.0.11") and not sc.newer_available("1.0.11", None)
    assert sc.installed() is None or isinstance(sc.installed(), dict)


def test_installed_finds_the_program_files_folder(tmp_path, monkeypatch):
    d = tmp_path / "SDRplay" / "SDRconnect"
    d.mkdir(parents=True)
    (d / "SDRconnect_headless.exe").write_bytes(b"")
    (d / "SDRconnect.exe").write_bytes(b"")
    for k in ("ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    r = sc.installed()
    assert r and r["exe"].endswith("SDRconnect.exe") and r["folder"] == str(d)


def test_last_y_goes_to_new_measurement(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    t = datetime.now(timezone.utc)
    cold = {"db": -40.0, "sd": 0.05, "n": 20, "to": t}
    hot = {"db": -27.9, "sd": 0.05, "n": 20, "to": t}
    rec = ui_noise.save_last("sun", {"y_db": 12.1, "y_err": 0.02}, cold, hot, 3)
    assert ui_noise.load_last()["y_db"] == 12.1
    ss = {}
    ui_noise.fill_new(ss, rec)
    assert ss["em_n_y"] == 12.1 and ss["em_n_kind"] == "sun" and ss["em_y_hot"]["db"] == -27.9
    assert ss["em_n_setup"] == 3 and ss["em_noise_applied"] == rec["t"]


def test_band_stays_inside_the_if():
    fs = 2e6
    assert sc.fit_band(950e3, 200e3, fs) == (800e3, 200e3)      # pushed inwards from the IF edge
    assert sc.fit_band(-990e3, 50e3, fs) == (-875e3, 50e3)
    assert sc.fit_band(0, 5e6, fs) == (0, 1.8e6)               # never wider than 90 % of the IF
    r = sc.Radiometer(params=sc.Params(integ_s=0.1), demo=True)
    try:
        r.set_params(sc.Params(offset_hz=1.5e6, bw_hz=100e3))
        assert abs(r.params.offset_hz) + r.params.bw_hz / 2 <= sc.IF_EDGE * r.fs + 1
    finally:
        r.stop()


def test_other_clients_from_netstat():
    text = """
  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:5454           0.0.0.0:0              LISTENING       900
  TCP    127.0.0.1:5454         127.0.0.1:53001        ESTABLISHED     900
  TCP    127.0.0.1:53001        127.0.0.1:5454         ESTABLISHED     4242
  TCP    127.0.0.1:53002        127.0.0.1:5454         TIME_WAIT       0
  TCP    127.0.0.1:53003        127.0.0.1:8590         ESTABLISHED     77
"""
    assert sc.parse_netstat(text, 5454) == {4242}
    assert sc.is_emelab_process("python.exe") and sc.is_emelab_process("PYTHONW.EXE")
    assert not sc.is_emelab_process("SDRconnect.exe")
    assert sc.other_clients() == [] or __import__("os").name == "nt"


def test_allowed_is_received_span_inside_transverter_if():
    fs = 2e6
    # SDRconnect on 144.000, IF 144–146: only 144.000–144.900 is usable
    assert sc.allowed_offsets(144e6, fs, (144e6, 146e6)) == (0.0, 900e3)
    assert sc.allowed_offsets(145e6, fs, (144e6, 146e6)) == (-900e3, 900e3)
    assert sc.allowed_offsets(150e6, fs, (144e6, 146e6)) is None
    assert sc.fit_band(-400e3, 100e3, fs, 0.0, 900e3) == (50e3, 100e3)
    r = sc.Radiometer(params=sc.Params(integ_s=0.1), demo=True)
    try:
        r.if_band = (144e6, 146e6)
        for _ in range(20):
            if r.props.get("device_center_frequency"):
                break
            time.sleep(0.05)
        r.set_params(sc.Params(offset_hz=-500e3, bw_hz=100e3))
        assert r.params.offset_hz - r.params.bw_hz / 2 >= 0
    finally:
        r.stop()


def test_reader_centres_sdrconnect_on_the_if():
    """Only device_center_frequency is sent (once), to the middle of the transverter IF."""
    got = []
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def run():
        conn, _ = srv.accept()
        req = b""
        while b"\r\n\r\n" not in req:
            req += conn.recv(1024)
        key = [l.split(b": ")[1] for l in req.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     b"Sec-WebSocket-Accept: " + acc + b"\r\n\r\n")
        conn.sendall(_frame(1, json.dumps({"event_type": "get_property_response", "property": "device_center_frequency",
                                           "value": "144000000"}).encode()))
        conn.settimeout(3)
        try:
            while True:
                got.append(json.loads(_recv_client_frame(conn)[1]))
        except Exception:
            pass
        conn.close()
        srv.close()

    threading.Thread(target=run, daemon=True).start()
    r = sc.Radiometer("127.0.0.1", srv.getsockname()[1], sc.Params(), demo=False)
    r.want_fc = 145e6
    try:
        for _ in range(40):
            if any(j.get("property") == "device_center_frequency" and j["event_type"] == "set_property" for j in got):
                break
            time.sleep(0.1)
        sets = [j for j in got if j["event_type"] == "set_property" and j["property"] != "iq_stream_enable"]
        assert sets == [{"event_type": "set_property", "property": "device_center_frequency", "value": "145000000"}]
    finally:
        r.stop()


def test_notch_removed_from_the_page():
    r = sc.radiometer("127.0.0.1", 1, sc.Params(integ_s=0.1, notches=[(100e3, 2e3), (200e3, 2e3)]), demo=True)
    try:
        assert sc.apply_from_page({"unnotch": "100000"})
        assert r.params.notches == [(200e3, 2e3)]
    finally:
        sc.stop()


def test_zoomed_view_has_full_resolution():
    full = np.ones(4096)
    sp, a, b = sc.view_spectrum(full, 0.5, 0.525)          # ~50 kHz of 2 MHz
    assert sp.size >= 100 and abs(a - 0.5) < 1e-3 and abs(b - 0.525) < 1e-3
    sp, a, b = sc.view_spectrum(full, 0.0, 1.0)
    assert sp.size <= sc.DISPLAY_BINS and a == 0.0


def test_propose_band_inside_allowed_with_numbers():
    n = 1024
    sp = np.full(n, -70.0) + np.random.default_rng(1).normal(0, 0.2, n)
    for k in range(520, 900, 17):                   # spurs in the upper part
        sp[k] += 10
    b = sc.propose_band(sp, 2e6, 100e3, 5e3, lo_hz=0.0, hi_hz=900e3, spur_db=3.0)
    assert b and b["off"] - b["bw"] / 2 >= 0 and b["off"] + b["bw"] / 2 <= 900e3
    assert b["spurs"] == 0 and b["ripple_db"] < 0.5
    full = np.full(n, -70.0)
    full[::5] += 10                                 # spurs everywhere: still a proposal, with its spurs counted
    b = sc.propose_band(full, 2e6, 100e3, 5e3, lo_hz=0.0, hi_hz=900e3)
    assert b and b["spurs"] > 0


def test_propose_band_narrows_when_dc_is_always_inside():
    sp = np.full(1024, -70.0)
    b = sc.propose_band(sp, 2e6, 1e6, 5e3, lo_hz=-900e3, hi_hz=900e3)
    assert b and b.get("narrowed") and b["bw"] < 1e6
    assert not (b["off"] - b["bw"] / 2 < 5e3 and b["off"] + b["bw"] / 2 > -5e3)


def test_propose_band_narrows_to_avoid_spurs():
    # flat noise with a spur every 40 kHz: no 60 kHz window is clean, a narrower one between two spurs is
    fs, n = 2e6, 4096
    rng = np.random.default_rng(1)
    spec = -70 + 0.1 * rng.standard_normal(n)
    f = (np.arange(n) - n // 2 + 0.5) * fs / n
    for c in np.arange(-900e3, 900e3, 40e3):
        spec[np.argmin(abs(f - c))] += 12
    r = sc.propose_band(spec, fs, 60e3, 5e3, lo_hz=100e3, hi_hz=800e3)
    assert r["spurs"] == 0 and r.get("spur_narrowed") and r["bw"] < 40e3 and r["from_bw"] == 60e3


def test_round_widths():
    assert sc.round_bw(36_490.0) == 36_000.0 and sc.round_bw(4_270.0) == 4_000.0 and sc.round_bw(300.0) == 1_000.0
    assert sc.bw_step(36e3, True, 1.8e6) == 50e3 and sc.bw_step(36e3, False, 1.8e6) == 20e3
    assert sc.bw_step(50e3, False, 1.8e6) == 20e3 and sc.bw_step(1e3, False, 1.8e6) == 1e3
    assert sc.bw_step(20e3, False, 1.8e6) == 19e3 and sc.bw_step(7e3, True, 1.8e6) == 8e3 and sc.bw_step(20e3, True, 1.8e6) == 50e3
    assert sc.bw_step(500e3, True, 600e3) == 500e3
    assert sc.bw_steps_khz(800, 36.49) == list(range(1, 21)) + [36, 50, 100, 200, 500]


def test_overview_spectrum_covers_whole_span():
    full = np.full(4096, 1e-6)
    ov = sc.overview_spectrum(full)
    assert ov.size == 512 and abs(float(ov[0]) + 60.0) < 1e-3


def test_renotch_from_page():
    r = sc.radiometer("127.0.0.1", 1, sc.Params(notches=[(300e3, 3e3), (100e3, 2e3)]), demo=True)
    try:
        assert sc.apply_from_page({"renotch": "300000:301000:5000"})
        assert sorted(r.params.notches) == [(100e3, 2e3), (301e3, 5e3)]
    finally:
        sc.stop()
