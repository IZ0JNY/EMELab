"""The dish controller's COM port is the dish's only (22/12/2026: the 24GHz nanoHam board kept COM6 open)."""
import time

import pytest

from emelab import comports, dish, gpsdo, icom, nanoham as nh
from tests.fake_dish import FakeController


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    comports.dish_leaves()
    yield
    comports.dish_leaves()
    for p in nh.active_ports():
        nh.stop_reader(p)


class Port:
    """A COM port only one can open, as on Windows."""
    owner = None

    def __init__(self, who):
        if Port.owner:
            raise PermissionError(13, "Access is denied.")
        Port.owner = who

    def readline(self):
        time.sleep(0.05)
        return b""

    def close(self):
        Port.owner = None


def test_connecting_the_dish_takes_the_port_back_from_nanoham(monkeypatch):
    Port.owner = None
    monkeypatch.setattr(nh.Reader, "_open", lambda self: Port("nanoHam"))
    b = nh.new_board("24GHz")
    b.port = "COM6"
    srv = nh.Service()
    monkeypatch.setattr(nh.SERVICE, "tick", lambda now=None: None)       # left running by a test that opened the whole app
    monkeypatch.setattr(nh, "SERVICE", srv)
    srv.configure([b], start=False)
    for _ in range(50):
        if Port.owner:
            break
        time.sleep(0.02)
    assert Port.owner == "nanoHam"
    f = FakeController()
    seen = []

    def make(port="", **kw):
        srv.tick()                                       # the background service runs meanwhile: it must stay away
        time.sleep(0.1)
        seen.append(Port("dish").owner)
        from emelab import dish_bus
        return dish_bus.Bus(host="127.0.0.1", tcp_port=f.port)
    d = dish.DishControl(make_bus=make)
    d.pages = lambda: None
    try:
        d.connect(port="com6")
        assert seen == ["dish"] and "COM6" not in nh.active_ports()
        assert not d.armed and d.freed == "nanoHam 24GHz"
        assert nh.link_state(b, None) == "NO PORTA"
    finally:
        d.disconnect()
    assert nh.reader("COM6") is not None                 # the dish is off: nanoHam can use its port again


def test_failed_connection_gives_the_port_back():
    def make(**kw):
        raise OSError("could not open port 'COM6': FileNotFoundError")

    class Bad:
        open = staticmethod(lambda: make())
        close = staticmethod(lambda: None)
    d = dish.DishControl(make_bus=lambda **kw: Bad)
    with pytest.raises(dish.DishError, match="non trovata"):
        d.connect(port="COM6")
    assert not comports.is_dish("COM6")


def test_port_held_by_the_dish_is_not_opened_by_the_other_tabs():
    comports.dish_takes("COM6")
    assert nh.reader("com6") is None and comports.is_dish("com6") and not comports.is_dish("COM7")
    assert gpsdo.read_serial("COM6", 0.1)["error"] == comports.RESERVED
    assert icom.start_rigctld("none", "COM6", tcp=1)[1] == comports.RESERVED
    ok, msg = icom.write({"radio_source": "serial", "radio_port": "COM6"}, "cw_stop", True)
    assert not ok and msg == comports.RESERVED           # an error to show, not an exception


def test_busy_message_names_the_program(monkeypatch):
    lst = '"DriverDish.App.exe","1","Console","1","9 K"\n"wsjtx.exe","2","Console","1","9 K"\n"explorer.exe","3","Console","1","9 K"\n'
    assert comports.running_programs(lst) == ["DriverDish", "WSJT-X"]
    e = PermissionError(13, "Access is denied.")
    monkeypatch.setattr(comports, "running_programs", lambda: ["WSJT-X"])
    assert dish._open_error(e, "COM6") == "COM6 è occupata da un altro programma. Aperti adesso: WSJT-X"
    monkeypatch.setattr(comports, "running_programs", lambda: [])
    assert "DriverDish" not in dish._open_error(e, "COM6")
