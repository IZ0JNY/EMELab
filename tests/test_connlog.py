"""🩺 Technical log: links that fail are written in a file with the versions, named callsign_version_date_time."""
import re
import time
import urllib.error
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from emelab import __version__, connlog


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path / "cfg"))
    monkeypatch.setattr(connlog, "folder", lambda: tmp_path / "docs")
    monkeypatch.setattr(connlog, "_wsjtx", None)
    monkeypatch.setattr(connlog, "_look", lambda: [])
    for x in (connlog._lines, connlog._now, connlog._wait, connlog._notes, connlog._looked, connlog._told, connlog._seen):
        x.clear()
    yield
    for x in (connlog._lines, connlog._now, connlog._wait, connlog._notes, connlog._looked, connlog._told, connlog._seen):
        x.clear()


def written():
    connlog.tick()
    p = connlog.settings.config_dir() / connlog.NAME
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def test_file_name_as_ivan_asked():
    t = datetime(2026, 12, 28, 14, 19, 5, tzinfo=timezone.utc)
    assert connlog.file_name("iz0jny", "0.3", t) == "IZ0JNY_0.3_2026-12-28_14-19-05.txt"
    assert connlog.file_name("IZ0JNY/P", "0.3", t).startswith("IZ0JNY-P_0.3_")
    assert connlog.file_name(None, "0.3", t).startswith("NOCALL_0.3_")


def test_a_state_is_written_only_when_it_changes():
    for _ in range(3):
        connlog.state("Controller parabola", False, "COM4 non trovata")
    connlog.state("Controller parabola", True, "collegato a COM4")
    lines = written()
    assert len(lines) == 2 and "PROBLEMA" in lines[0] and "COM4 non trovata" in lines[0] and "OK" in lines[1]


def test_lost_answers_are_counted_not_repeated(monkeypatch):
    for _ in range(50):
        connlog.note("Controller parabola", "risposta persa")
    assert len(written()) == 1
    monkeypatch.setattr(connlog, "NOTE_EVERY_S", 0.0)
    lines = written()
    assert len(lines) == 2 and "altre 49 volte" in lines[1]


def test_a_short_state_seen_by_looking_is_not_a_fault(monkeypatch):
    found = [("nanoHam 10GHz", False, "nessun dato")]
    monkeypatch.setattr(connlog, "_look", lambda: list(found))
    assert written() == []
    found[0] = ("nanoHam 10GHz", True, "dati in arrivo")
    assert written() == []
    monkeypatch.setattr(connlog, "SETTLE_S", 0.0)
    assert "OK" in written()[-1]
    found.clear()                                                  # switched off
    assert "SPENTO" in written()[-1]


def test_internet(monkeypatch):
    monkeypatch.setattr(connlog, "SETTLE_S", 0.0)
    connlog.internet("https://a.example/x?password=secret", None)
    connlog.internet("https://b.example/x", urllib.error.HTTPError("u", 404, "no", {}, None))
    assert written() == []                                         # they answer: nothing to say
    connlog.internet("https://a.example/x?password=secret", urllib.error.URLError("senza rete"))
    assert "senza rete" in written()[-1]
    connlog.internet("https://a.example/x?password=secret", None)
    lines = written()
    assert "raggiungibile" in lines[-1] and "secret" not in "".join(lines)


def test_wsjtx_silent_and_talking(tmp_path):
    li = SimpleNamespace(host="127.0.0.1", port=2237, multicast=None)
    s = SimpleNamespace(listener=li, last_seen=None, client="WSJT-X", version="3.0.0", errors=["ALL.TXT: rotto"],
                        tail=SimpleNamespace(path=tmp_path / "manca.adi"), all_tail=None)
    connlog._wsjtx = s
    got = {(a, b) for a, b, _ in connlog._look_wsjtx()}
    assert got == {("WSJT-X (UDP)", False), ("WSJT-X (wsjtx_log.adi)", False), ("WSJT-X", "note")}
    s.last_seen = datetime.now(timezone.utc)
    assert next(connlog._look_wsjtx())[1] is True


def test_the_dish_says_why_and_which_firmware(monkeypatch):
    from emelab import dish, dish_bus

    class NoPort:
        def __init__(self, **kw):
            pass

        def open(self):
            raise OSError("could not open port 'COM4': FileNotFoundError")

        def close(self):
            pass
    d = dish.DishControl(make_bus=NoPort)
    with pytest.raises(dish.DishError):
        d.connect("COM4")
    assert "COM4 non trovata" in written()[-1]
    with pytest.raises(dish_bus.BusError):
        d._again(lambda: (_ for _ in ()).throw(dish_bus.BusError("il Controller non risponde")))
    assert "risposta persa" in written()[-1]
    fake = SimpleNamespace(connected=True, link="COM4", firmware="4.3 / 5.x · build 12", error=None)
    monkeypatch.setattr(dish, "linked", lambda: True)
    monkeypatch.setattr(dish, "get", lambda: fake)
    assert list(connlog._look_dish())[0][1] is True
    assert "Controller parabola: firmware 4.3 / 5.x · build 12" in connlog.report("IZ0XXX", "JN61")


def test_the_file_to_be_mailed(tmp_path):
    connlog.state("GPSDO", True, "agganciato")
    connlog.state("SDRconnect", False, "non risponde")
    p, text = connlog.export("IZ0XXX", "JN61PM")
    assert p.parent == tmp_path / "docs" and re.fullmatch(rf"IZ0XXX_{re.escape(__version__)}_\d{{4}}-\d\d-\d\d_\d\d-\d\d-\d\d\.txt", p.name)
    assert p.read_text(encoding="utf-8-sig") == text
    now = text.split("COLLEGAMENTI ADESSO")[1]
    assert now.index("SDRconnect") < now.index("GPSDO")            # what does not work first
    assert f"EMELab: {__version__}" in text and "FIRMWARE" in text and "STORIA" in text


def test_gpsdo_outcomes():
    connlog.gpsdo({"error": "nessun GPSDO"})
    connlog.gpsdo({"port": "COM9", "sentences": 0})
    connlog.gpsdo({"model": "mini", "gps_ok": True, "pll_ok": False, "usb_release": 0x0117, "serial": "A1"})
    connlog.gpsdo({"model": "mini", "gps_ok": True, "pll_ok": True})
    lines = written()
    assert ["PROBLEMA" in x for x in lines] == [True, True, True, False]


def test_the_dish_thread_never_waits_for_the_disk(monkeypatch):
    """note() and state() only touch memory, also while the file is being written slowly."""
    monkeypatch.setattr(connlog, "flush", lambda: pytest.fail("disk"))
    t = time.monotonic()
    connlog.note("Controller parabola", "x")
    connlog.state("Controller parabola", False, "y")
    assert time.monotonic() - t < 0.1


def test_button_in_the_assistant(tmp_path, monkeypatch):
    pytest.importorskip("erfa")
    import os

    from streamlit.testing.v1 import AppTest

    from emelab import db as edb
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.setenv("EMELAB_RENDER", "")
    monkeypatch.setattr(connlog, "show", lambda p: True)
    D = edb.DB()
    D.save_station(callsign="IZ0XXX", locator="JN61PM", lat=41.5, lon=13.3, height_m=100.0)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300).run()
    at.button(key="techlog_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("LOG TECNICO" in c.value for c in at.code) and len(list((tmp_path / "docs").glob("IZ0XXX_*.txt"))) == 1
    at.button(key="techlog_close").click().run()
    assert not any("LOG TECNICO" in c.value for c in at.code)
