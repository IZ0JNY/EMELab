"""CI-V frames and BCD (5 and 6 bytes), commands to a simulated IC-9700 (COM port and rigctld), transverters."""
import socket
import threading

import pytest

from emelab import icom


def test_bcd_frequencies_5_and_6_bytes():
    assert icom.bcd_to_int(bytes([0x00, 0x40, 0x17, 0x44, 0x01])) == 144_174_000
    assert icom.freq_bytes(144_174_000) == bytes([0x00, 0x40, 0x17, 0x44, 0x01])
    hz = 10_368_100_000                                  # SQ6EMM firmware: transverter RF, 6 bytes
    b = icom.freq_bytes(hz)
    assert len(b) == 6 and icom.bcd_to_int(b) == hz
    assert icom.bcd_to_int(icom.freq_bytes(24_048_160_000)) == 24_048_160_000
    assert icom.bcd_to_int(bytes([0x02, 0x55]), little=False) == 255


def test_split_frames_skips_echo_and_partial():
    f = icom.frame(0x03)
    ans = bytes([0xFE, 0xFE, 0xE0, 0xA2, 0x03]) + icom.freq_bytes(432_065_000) + bytes([0xFD])
    frames, rest = icom.split_frames(f + ans + b"\xFE\xFE\xE0")
    assert frames[0] == (0xA2, 0xE0, bytes([0x03]))
    assert frames[1][2][0] == 0x03 and icom.bcd_to_int(frames[1][2][1:]) == 432_065_000
    assert rest == b"\xFE\xFE\xE0"


class FakeRadio:
    """A simulated IC-9700 on the serial line: echoes the command (CI-V USB Echo Back) and answers."""

    def __init__(self):
        self.out = b""
        self.sets = []

    def reset_input_buffer(self):
        pass

    def close(self):
        pass

    def write(self, req):
        self.out += req                                   # echo
        body = req[4:-1]
        cmd, rest = body[0], body[1:]
        ans = None
        if cmd in (0x05, 0x06) or (cmd == 0x14 and len(rest) == 3):
            self.sets.append(body)
            ans = bytes([0xFB])
        else:
            ans = bytes([0xFA])
        self.out += bytes([0xFE, 0xFE, 0xE0, 0xA2]) + ans + bytes([0xFD])

    def read(self, n):
        b, self.out = self.out[:n], self.out[n:]
        return b


def test_commands_on_the_com_port(monkeypatch):
    r = FakeRadio()

    def enter(self):
        self.ser = r
        return self
    monkeypatch.setattr(icom.CivSerial, "__enter__", enter)
    sets = {"radio_source": "serial", "radio_port": "COM9"}
    assert icom.linked(sets)
    assert icom.write(sets, "key_wpm", 48)[0] and r.sets[-1] == bytes([0x14, 0x0C, 0x02, 0x55])
    assert icom.write(sets, "freq_hz", 10_368_200_000)[0] and icom.bcd_to_int(r.sets[-1][1:]) == 10_368_200_000
    assert not icom.write(sets, "split", True)[0]                # refused by the radio (NG)


@pytest.mark.parametrize("src", [None, "wsjtx", "lan"])          # «lan»: saved by a version with the Radio tab
def test_without_a_link_nothing_is_sent(src, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("network"))
    sets = {"radio_source": src, "radio_port": "COM9", "radio_lan_host": "10.0.0.9", "radio_lan_user": "u"}
    assert not icom.linked(sets) and not icom.write(sets, "freq_hz", 144_100_000)[0]


def test_commands_through_rigctld():
    srv, got = socket.socket(), []
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def serve():
        c, _ = srv.accept()
        f = c.makefile("rwb")
        for line in f:
            got.append(line.decode().strip()[2:])
            f.write(f"{got[-1].split()[0]}:\nRPRT 0\n".encode())
            f.flush()
    threading.Thread(target=serve, daemon=True).start()
    sets = {"radio_source": "rigctld", "radio_host": "127.0.0.1", "radio_rport": srv.getsockname()[1]}
    assert icom.write(sets, "cw_text", "ok1kir de iz0jny") == (True, "inviato")
    assert got == ["send_morse OK1KIR DE IZ0JNY"]


def test_find_rigctld_in_wsjtx_bin(tmp_path):
    (tmp_path / "rigctld-wsjtx.exe").write_bytes(b"")
    assert icom.find_rigctld([str(tmp_path)]).endswith("rigctld-wsjtx.exe")
    assert icom.rigctld_command(str(tmp_path), "COM4") .endswith("-m 3081 -r COM4 -s 115200 -t 4532")
    assert not icom.rigctld_alive("127.0.0.1", 1)


def test_transverter_offsets_if_144():
    trvs = icom.DEFAULT_TRANSVERTERS
    assert icom.lo_hz(trvs[0]) == 10_224_000_000
    assert icom.rf_to_if(24_048_200_000, trvs) == 144_200_000 and icom.rf_to_if(432_000_000, trvs) == 432_000_000


def test_transverter_catalog_kuhne():
    by = {c["model"]: c for c in icom.TRANSVERTER_CATALOG}
    for m, rf in (("MKU 10 G5", 10368), ("MKU 24 G3", 24048), ("MKU 47 G2", 47088)):
        assert by[m]["verified"] and by[m]["rf_mhz"] == rf and by[m]["if_mhz"] == 144
    assert [t["model"] for t in icom.DEFAULT_TRANSVERTERS] == ["Kuhne MKU 10 G5", "Kuhne MKU 24 G3", "Kuhne MKU 47 G2"]
    assert all(t["model"] in [icom.catalog_label(c) for c in icom.TRANSVERTER_CATALOG] for t in icom.DEFAULT_TRANSVERTERS)
