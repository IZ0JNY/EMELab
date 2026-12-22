"""The dish controller's COM port is the dish's only (22/12/2026: the 24GHz nanoHam board kept COM6 open)."""
import time

import pytest

from emelab import comports, dish, gpsdo, icom, nanoham as nh
from tests.fake_dish import FakeController


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    comports.set_dish("")
    yield
    comports.set_dish("")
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
        assert not d.armed
    finally:
        d.disconnect()


def test_reserved_port_is_never_given_or_opened():
    comports.set_dish("COM6")
    boards = nh.default_boards()
    ports = [("COM6", "USB Serial Port", 0x0403), ("COM7", "USB Serial Port", 0x0403)]
    assert not nh.auto_port(boards, "24G", ports[:1]) and boards[1].port == ""
    assert nh.auto_port(boards, "24G", ports) and boards[1].port == "COM7"
    assert nh.reader("COM6") is None
    assert gpsdo.read_serial("COM6", 0.1)["error"] == comports.RESERVED
    assert icom.start_rigctld("none", "COM6", tcp=1)[1] == comports.RESERVED
    with pytest.raises(IOError, match="riservata"):
        icom.CivSerial("com6").__enter__()


def test_saved_nanoham_board_loses_the_dish_port():
    from emelab import settings, ui_dish, ui_nanoham
    b = nh.new_board("24GHz")
    b.port = "COM6"
    settings.save_settings(nanoham={"boards": [nh.board_to_dict(b)]}, dish_port="COM6", dish_link="serial")
    ui_dish.startup()
    assert next(x for x in ui_nanoham.load_cfg()["boards"] if x.name == "24GHz").port == ""


def test_busy_message_names_the_program(monkeypatch):
    lst = '"DriverDish.App.exe","1","Console","1","9 K"\n"wsjtx.exe","2","Console","1","9 K"\n"explorer.exe","3","Console","1","9 K"\n'
    assert comports.running_programs(lst) == ["DriverDish", "WSJT-X"]
    e = PermissionError(13, "Access is denied.")
    monkeypatch.setattr(comports, "running_programs", lambda: ["WSJT-X"])
    assert dish._open_error(e, "COM6") == "COM6 è occupata da un altro programma. Aperti adesso: WSJT-X"
    monkeypatch.setattr(comports, "running_programs", lambda: [])
    assert "DriverDish" not in dish._open_error(e, "COM6")
