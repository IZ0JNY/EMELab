# SPDX-License-Identifier: GPL-3.0-or-later
"""nanoHam tab: protocol, channels, alarms, link state per board, settings and the tab in both languages."""
import os
os.environ["EMELAB_DEMO"] = "1"   # the simulated board, for the tests only (never in the app)
import csv
import os
import time

from emelab import nanoham as link


def test_parse_line():
    assert link.parse_line(b"CH1,7.532\n") == (1, 7.532)
    assert link.parse_line("CH4,0.000\r\n") == (4, 0.0)
    assert link.parse_line("CH12,-1.5") == (12, -1.5)
    for bad in ("", "CH1", "CH,1.0", "CH1;2.0", "Modulo 0x48 trovato", "CH1=7.5", "CH1,abc", "CH1,nan"):
        assert link.parse_line(bad) is None


class _Quiet:
    def readline(self):
        time.sleep(0.05)
        return b""

    def close(self):
        pass


def _rd():
    return link.Reader("TEST", opener=lambda p, b: _Quiet())


def test_port_error_status():
    r = link.Reader("COM_NONE", opener=lambda p, b: (_ for _ in ()).throw(OSError("no port")))
    time.sleep(0.1)
    r.stop()
    assert r.status() == "ERRORE" and "no port" in r.error


def test_reader_latest_and_stale():
    r = _rd()
    r.stop()
    t = 1000.0
    assert r.feed("CH1,5.000", t)
    assert not r.feed("garbage", t)
    assert r.raw(1, t + 0.5) == 5.0
    assert r.raw(1, t + 1.5) is None                  # no data for > 1 s → NO DATA
    assert r.lines_ok == 1 and r.lines_bad == 1
    assert r.status(t + 0.5) == "LINK"


def test_scale_and_alarms():
    c = link.Channel(2, "V Master", "V", scale=10.0, offset=0.5, decimals=2, alarm_min=10, alarm_max=30)
    assert c.value(1.2) == 12.5
    assert link.alarm_of(c, 12.5) is None
    assert "> 30.00" in link.alarm_of(c, 31)
    assert "< 10.00" in link.alarm_of(c, 9)
    assert link.alarm_of(c, None) == "NO DATA"
    c.alarm_nodata = False
    assert link.alarm_of(c, None) is None


def test_logic_channel():
    c = link.Channel(7, "PTT", kind="logic", on_text="TX", off_text="RX", alarm_state="ON")
    assert c.value(0.9) == 1.0 and c.value(0.1) == 0.0
    assert c.fmt(1.0) == "TX" and c.fmt(0.0) == "RX"
    assert link.alarm_of(c, 1.0) == "TX"
    assert link.alarm_of(c, 0.0) is None
    c.alarm_state = ""
    assert link.alarm_of(c, 1.0) is None


def test_three_default_boards_and_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import ui_nanoham
    d = ui_nanoham.load_cfg()
    assert [b.name for b in d["boards"]] == ["10GHz", "24GHz", "47GHz", "76GHz", "134GHz"]
    assert [b.enabled for b in d["boards"]] == [True, True, True, False, False]   # 76/134 GHz start OFF
    assert not any(b.configured for b in d["boards"])                      # nothing opened until a port is chosen
    assert [c.name for c in d["boards"][0].channels][:4] == ["V Helix", "V Master", "V Slave", "V Aux"]
    d["boards"][0].channels[1].alarm_max = 15.0
    d["boards"][1].port = "COM9"
    d["boards"][1].enabled = False                                           # no reader opened on a missing port
    ui_nanoham.save_cfg(d)
    e = ui_nanoham.load_cfg()
    assert e["boards"][0].channels[1].alarm_max == 15.0
    assert e["boards"][1].port == "COM9"


def test_link_state():
    b = link.Board(name="24GHz")
    assert link.link_state(b, None) == "NO PORTA"
    b.port = "COM5"
    r = _rd()
    r.stop()
    r.feed("CH1,5.0", 100.0)
    assert link.link_state(b, r, 100.5) == "LINK"
    assert link.link_state(b, r, 102.0) == "NO DATA"
    b.enabled = False
    assert link.link_state(b, r, 100.5) == "SPENTA"


def test_channels_from_rows():
    from emelab import ui_nanoham
    rows = [{"n": 2, "name": "V 48 TWT", "kind": "analog", "unit": "V", "scale": 10.0, "alarm_max": None,
             "alarm_min": float("nan"), "enabled": True},
            {"n": 2, "name": "dup"}, {"n": None, "name": "no CH"},
            {"n": 7, "name": "PTT", "kind": "logic", "on_text": "TX", "off_text": "RX", "alarm_state": "—", "enabled": True},
            {"n": 5, "name": "T box", "unit": "°C", "alarm_max": "60,5", "alarm_min": "", "enabled": True}]
    ch = ui_nanoham.channels_from_rows(rows)
    assert [c.n for c in ch] == [2, 5, 7]
    assert ch[1].alarm_max == 60.5 and ch[1].alarm_min is None and ch[2].alarm_state == ""
    assert ch[0].name == "V 48 TWT" and ch[0].scale == 10.0 and ch[0].alarm_min is None
    assert ch[2].logic and ch[2].fmt(1.0) == "TX"


def _tab_app():
    from emelab import ui_nanoham
    ui_nanoham.tab()


def test_tab_renders_with_demo_board(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from streamlit.testing.v1 import AppTest
    from emelab import settings, i18n
    i18n.set_lang("it")                       # another test may have left the interface in English
    settings.save_settings(nanoham={"boards": [{"name": "10GHz", "port": "DEMO"}, {"name": "24GHz"},
                                               {"name": "47GHz", "enabled": False}]})
    at = AppTest.from_function(_tab_app, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    md = " ".join(m.value for m in at.markdown)
    cap = " ".join(c.value for c in at.caption)
    # default: the boards without link are hidden, listed on one line
    assert "Nascoste" in cap and "24GHz (NO PORTA)" in cap and "47GHz (SPENTA)" in cap
    assert "24GHz" not in md and "47GHz" not in md
    settings.save_settings(nanoham={**settings.load_settings()["nanoham"], "hide_off": False})
    at = AppTest.from_function(_tab_app, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    md = " ".join(m.value for m in at.markdown)
    assert "10GHz" in md and "24GHz" in md and "47GHz" in md
    assert "NO PORTA" in md and "SPENTA" in md
    link.stop_reader("DEMO")


def test_tab_in_english(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from streamlit.testing.v1 import AppTest
    from emelab import i18n
    i18n.set_lang("en")
    try:
        at = AppTest.from_function(_tab_app, default_timeout=60)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        texts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [t.label for t in at.tabs] \
            + [i.value for i in at.info] + [e.label for e in at.expander] + [b.label for b in at.button]
        it = [t for t in texts for w in (" della ", " delle ", "Nessun", "scheda", "Misure", "porta", " è ", "Fibra",
                                          "Configurazione", "Stato", "Sola lettura") if w in t]
        assert not it, it
    finally:
        i18n.set_lang("it")


def test_csv_log(tmp_path):
    r = _rd()
    r.stop()
    now = time.time()
    r.feed("CH1,7.000", now)
    r.feed("CH2,25.000", now)
    b = link.Board(name="10GHz")
    b.channels[1].alarm_max = 24.0
    log = link.CsvLog(tmp_path)
    p = log.write(b, r, 1.0, now)
    assert log.write(b, r, 1.0, now + 0.2) is None          # too soon
    rows = list(csv.reader(open(p, encoding="utf-8"), delimiter=";"))
    assert rows[0][:3] == ["UTC", "V Helix (kV)", "V Master (V)"]
    assert rows[1][1:3] == ["7.000", "25.000"]
    assert "V Master" in rows[1][-1] and "V Slave: NO DATA" in rows[1][-1]


def test_demo_reader():
    r = link.Reader(link.DEMO_PORT)
    time.sleep(0.5)
    r.stop()
    assert r.status() == "LINK"
    assert 6.5 < r.raw(1) < 7.5
    assert r.raw(8) == 0.0


def test_live_choice_defaults_and_band_board():
    from emelab import nanoham as nh
    chans = {c.n: c.live for c in nh.nanoham_channels()}
    assert [n for n, v in chans.items() if v] == [1, 5, 6, 7]
    # settings saved before «Nel Live»: the default choice; an explicit choice is kept
    b = nh.board_from_dict({"name": "24GHz", "channels": [{"n": 1, "name": "V Helix"}, {"n": 2, "name": "V M", "live": True},
                                                          {"n": 5, "name": "T", "live": False}]})
    assert [c.live for c in b.channels] == [True, True, False]
    boards = nh.default_boards()
    assert nh.board_for_band(boards, "24G").name == "24GHz"
    assert nh.board_for_band(boards, "10GHz").name == "10GHz"
    assert nh.board_for_band(boards, "134G").name == "134GHz"
    assert nh.board_for_band(boards, "122G") is None
    # settings saved with three boards (before 0.1.33): 76 and 134 GHz added, OFF
    old = nh.load_boards({"boards": [{"name": "10GHz"}, {"name": "24GHz"}, {"name": "47GHz"}]})
    assert [(b.name, b.enabled) for b in old][3:] == [("76GHz", False), ("134GHz", False)]


def test_live_items_and_strip():
    from emelab import nanoham as nh, ui_live, ui_nanoham
    boards = nh.default_boards()
    boards[0].port = "COM7"
    raw = {1: 6.9, 5: 72.0, 6: 40.0, 7: 1.0}
    b, link, items = ui_nanoham.live_items(boards, "10G", 0.0, raw=lambda bd, n: raw.get(n))
    assert b.name == "10GHz"
    assert items == [("V Helix", "6.900 kV", "ok"), ("T box", "72.0 °C", "bad"), ("T heatsink", "40.0 °C", "ok"),
                     ("PTT (In 1)", "TX", "ok")]
    h = ui_live.nanoham_strip(b, link, items)
    assert "nanoHam 10GHz" in h and "72.0 °C" in h and "class='bad'" in h
    assert ui_live.nanoham_strip(b, "NO PORTA", items) == ""
    assert ui_live.nanoham_strip(None, "", []) == ""


# ---------------------------------------------------------------- nanoHam Console 0.6.5 inside the tab
def test_console_files_copied_unchanged():
    """link.py, analysis.py and __init__.py come from nanoHam Console through tools/sync_nanoham_console.py."""
    from pathlib import Path
    from emelab import nanoham as nh
    d = Path(nh.__file__).parent / "nanoham_pc"
    assert sorted(p.name for p in d.glob("*.py")) == ["__init__.py", "analysis.py", "link.py"]
    src = (d / "SOURCE.txt").read_text(encoding="utf-8")
    assert "sync_nanoham_console.py" in src and "commit:" in src
    assert nh.Board is nh._pc.Board and nh.Reader is nh._pc.Reader and nh.stop_reader is nh._pc.stop_reader       # a wrapper, not a copy
    assert nh.CONSOLE_VERSION


def test_sync_script_finds_the_package_anywhere(tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("sync_nh", Path(__file__).parent.parent / "tools" / "sync_nanoham_console.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    pkg = tmp_path / "nanoHam" / "pc-console" / "nanoham_pc"       # folders renamed in the nanoHam repo
    pkg.mkdir(parents=True)
    for f in m.FILES:
        (pkg / f).write_text(f"# {f}\n", encoding="utf-8")
    out = m.sync(tmp_path / "nanoHam", tmp_path / "dest")
    assert [p.read_text(encoding="utf-8") for p in out] == [f"# {f}\n" for f in m.FILES]
    assert "pc-console/nanoham_pc" in (tmp_path / "dest" / "SOURCE.txt").read_text(encoding="utf-8")


def test_live_choice_saved_with_the_board(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import nanoham as nh, ui_nanoham
    d = ui_nanoham.load_cfg()
    b = d["boards"][1]
    for c in b.channels:
        c.live = c.n in (2, 9)
    b.mode, b.wifi_ssid, b.wifi_name = "BOTH", "casa", "nanoham-24g"
    b.outputs[0].name = "Ventola"
    ui_nanoham.save_cfg(d)
    e = ui_nanoham.load_cfg()["boards"][1]
    assert [c.n for c in e.channels if nh.is_live(c)] == [2, 9]
    assert (e.mode, e.wifi_ssid, e.wifi_name, e.outputs[0].name, e.baud) == ("BOTH", "casa", "nanoham-24g", "Ventola", 115200)
    nh.SERVICE.configure([], start=False)


def test_no_port_is_assigned_by_itself(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import nanoham as nh, ui_nanoham
    monkeypatch.setattr(nh._pc, "_ports", lambda: [("COM7", "USB Serial Port", 0x0403)])
    cfg = ui_nanoham.load_cfg()
    monkeypatch.setattr(nh.SERVICE, "configure", lambda *a, **k: None)
    ui_nanoham.apply(cfg)
    assert all(b.port == "" for b in cfg["boards"])


def test_link_labels():
    from emelab import nanoham as nh
    b = nh.new_board("10GHz")
    assert nh.link_label(b, None) == "LINK OPTICAL"
    assert nh.link_label(b, {"mode": "BOTH", "state": "OK"}) == "LINK OPTICAL + Wi-Fi"
    b.source = "wifi"
    assert nh.link_label(b, None) == "LINK Wi-Fi"


class _FakeRd:
    def __init__(self, state="LINK", w=None):
        self.state, self.w, self.sent = state, w, []

    def status(self, now=None):
        return self.state

    def wifi(self):
        return self.w

    def send(self, data):
        self.sent.append(data)
        return True


def test_guard_fiber_silent_goes_to_wifi_and_back(monkeypatch):
    from emelab import nanoham as nh
    b = nh.new_board("10GHz")
    b.port, b.mode, b.wifi_ssid, b.host = "COM7", "BOTH", "casa", "nanoham.local"
    fiber, wifi = _FakeRd("NO DATA"), _FakeRd("LINK", {"mode": "WIFI", "state": "OK", "ssid": "casa"})
    monkeypatch.setattr(nh, "link_state", lambda bd, rd, now=None: rd.state if rd else "NO PORTA")
    rd_of = lambda bd: wifi if bd.wifi else fiber
    g = nh.Guard()
    g.step(b, 100.0, rd_of)
    g.step(b, 105.0, rd_of)
    assert not g.on_wifi                                         # silent for 5 s: still on the fiber
    g.step(b, 107.0, rd_of)
    assert g.on_wifi                                             # silent for more than 6 s: the Wi-Fi
    g.step(b, 108.0, rd_of)
    assert wifi.sent == [b"WIFIMODE,BOTH\n"]                    # the board was on «Wi-Fi only»
    wifi.w = {"mode": "BOTH", "state": "OK", "ssid": "casa"}
    g.step(b, 112.0, rd_of)
    assert g.on_wifi
    g.step(b, 113.5, rd_of)
    assert not g.on_wifi                                         # 5 s after WIFIMODE: try the fiber again


def test_guard_fiber_sets_wifimode_as_chosen(monkeypatch):
    from emelab import nanoham as nh
    b = nh.new_board("24GHz")
    b.port, b.mode = "COM7", "FIBER"
    fiber = _FakeRd("LINK", {"mode": "BOTH", "state": "OK", "ssid": "casa"})
    monkeypatch.setattr(nh, "link_state", lambda bd, rd, now=None: rd.state if rd else "NO PORTA")
    g = nh.Guard()
    g.step(b, 100.0, lambda bd: fiber)
    g.step(b, 101.0, lambda bd: fiber)                           # at most one every 10 s
    assert fiber.sent == [b"WIFIMODE,FIBER\n"] and not g.on_wifi


def test_alarms_quiet_at_start(monkeypatch):
    from emelab import nanoham as nh
    b = nh.new_board("47GHz")
    b.port = "COM9"
    monkeypatch.setattr(nh, "link_state", lambda bd, rd, now=None: "LINK")
    rd = object()
    assert not nh.armed(b, rd, 1000.0)
    assert not nh.armed(b, rd, 1003.0)
    assert nh.armed(b, rd, 1005.5)


def test_demo_outputs_wifi_scan_and_label():
    from emelab import nanoham as nh
    r = nh.Reader(nh.DEMO_PORT)
    try:
        time.sleep(0.3)
        assert r.set_output(1, True)
        time.sleep(0.4)
        assert r.raw(21) == 1.0
        nets = r.scan_wifi(timeout_s=3)
        assert nets and nets[0]["rssi"] >= nets[-1]["rssi"]
        assert r.set_label("Ampli 10G")
        assert r.board_id()["label"] == "Ampli 10G"
    finally:
        r.stop()


def test_graph_types_and_bins():
    from emelab import nanoham as nh, ui_nanoham
    assert nh.bins_of([(0.0, 1.0), (0.5, 3.0), (9.9, 5.0)], 0.0, 10.0, 10) == [2.0] + [None] * 8 + [5.0]
    b = nh.new_board("10GHz")
    r = _rd()
    r.stop()
    now = time.time()
    for k in range(20):
        r.feed(f"CH1,{7 + k / 100:.3f}", now - 20 + k)
    for kind in nh.GRAPH_TYPES:
        fig = ui_nanoham.figure(b, {"title": "kV", "series": [1], "height": 260, "type": kind}, 1, now, rd=r)
        tr = fig.data[0]
        assert (tr.type == "bar") == (kind == "bars")
        if kind == "step":
            assert tr.line.shape == "hv"
        if kind == "area":
            assert tr.fill == "tozeroy"
    assert nh.clean_graphs([{"title": "x", "series": ["1", 2, 2], "type": "pie"}]) == \
        [{"title": "x", "series": [1, 2], "height": 260, "type": "line"}]


def test_analysis_of_a_log(tmp_path):
    from emelab import nanoham as nh, ui_nanoham
    r = _rd()
    r.stop()
    b = nh.new_board("10GHz")
    log = nh.CsvLog(tmp_path)
    t0 = time.time() - 120
    p = None
    for k in range(100):
        r.feed(f"CH1,{7.0 + 0.001 * k:.3f}", t0 + k)
        r.feed(f"CH7,{1 if 30 <= k < 50 else 0}", t0 + k)
        p = log.write(b, r, 1.0, t0 + k) or p
    data = nh.analysis.load_csv([str(p)])
    res = nh.analysis.analyze(data)
    rows = ui_nanoham.channel_rows(res)
    helix = next(x for x in rows if x["Misura"] == "V Helix")
    assert 7.0 <= helix["Media"] <= 7.1
    assert "TRANSMISSION" in nh.analysis.summary(res, "en") and "TRASMISSIONE" in nh.analysis.summary(res, "it")


def test_split_shown_hides_boards_without_link():
    from types import SimpleNamespace as N
    from emelab.ui_nanoham import split_shown
    bs = [N(name="10GHz"), N(name="24GHz"), N(name="47GHz")]
    st = ["LINK", "NO DATA", "NO PORTA"]
    shown, hidden = split_shown(bs, st, True)
    assert [b.name for b in shown] == ["10GHz"]
    assert hidden == [("24GHz", "NO DATA"), ("47GHz", "NO PORTA")]
    shown, hidden = split_shown(bs, st, False)
    assert len(shown) == 3 and hidden == []


def test_demo_never_in_the_app(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.delenv("EMELAB_DEMO")
    from emelab import settings, ui_nanoham
    settings.save_settings(nanoham={"boards": [{"name": "10GHz", "port": "DEMO"}, {"name": "24GHz"}]})
    cfg = ui_nanoham.load_cfg()
    assert cfg["boards"][0].port == "" and not cfg["boards"][0].demo
    names, _ = ui_nanoham._port_options(cfg["boards"][0])
    assert "DEMO" not in names


def test_on_off_per_board(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import settings, ui_nanoham
    settings.save_settings(nanoham={"boards": [{"name": "10GHz"}, {"name": "24GHz"}]})
    cfg = ui_nanoham.load_cfg()
    assert ui_nanoham.set_enabled(cfg, "24GHz", False)
    assert not ui_nanoham.set_enabled(cfg, "24GHz", False)
    assert settings.load_settings()["nanoham"]["boards"][1]["enabled"] is False
