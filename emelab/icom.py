# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Icom IC-9700 over CI-V, only to send: what the ⌨️ CW tab writes to the radio (keyer text, speed, split, Doppler),
always from a button or a switch of that tab. Plus the transverters (IF on the radio, RF in EMELab) used by the CW,
Dpol and Sun/Moon Noise tabs. The radio's display and settings are the job of «Display for IC-705/905/9700».

Two ways to reach the radio, because WSJT-X normally holds its USB serial port (Windows opens a COM port for one
program at a time):

* ``rigctld`` — Hamlib's rigctld, a small server that owns the port and lets several programs share it (WSJT-X
  ships it as rigctld-wsjtx.exe; WSJT-X then uses «Hamlib NET rigctl» on 127.0.0.1:4532).
* ``serial``  — CI-V straight on a COM port (the IC-9700 USB port when WSJT-X is closed, or the REMOTE jack with a
  CI-V cable, «CI-V USB Port = Link to [REMOTE]»).

Any other value of the setting ``radio_source`` means no link: nothing can be sent.

Frequencies above 1.4 GHz use the 6-byte BCD format of the SQ6EMM custom firmware (transverter RF on CI-V, as on the
IC-905)."""
from __future__ import annotations

import re
import socket
import time

from emelab import comports

DEFAULT_ADDR = 0xA2        # IC-9700 default CI-V address
CTRL_ADDR = 0xE0           # controller (PC)
PREAMBLE, EOM, OK, NG = 0xFE, 0xFD, 0xFB, 0xFA
HAMLIB_IC9700 = 3081       # Hamlib rig model of the IC-9700

MODES = {0x00: "LSB", 0x01: "USB", 0x02: "AM", 0x03: "CW", 0x04: "RTTY", 0x05: "FM", 0x07: "CW-R",
         0x08: "RTTY-R", 0x17: "DV", 0x22: "DD"}
MODE_CODES = {v: k for k, v in MODES.items()}


# ------------------------------------------------------------------ BCD and frames
def bcd_to_int(b: bytes, little: bool = True) -> int:
    """Icom BCD: two digits per byte; frequencies little-endian (lowest digits first), levels big-endian."""
    seq = b if not little else bytes(reversed(b))
    n = 0
    for x in seq:
        n = n * 100 + (x >> 4) * 10 + (x & 0x0F)
    return n


def int_to_bcd(n: int, nbytes: int, little: bool = True) -> bytes:
    out = []
    for _ in range(nbytes):
        n, r = divmod(n, 100)
        out.append(((r // 10) << 4) | (r % 10))
    return bytes(out if little else reversed(out))


def freq_bytes(hz: int) -> bytes:
    """5 bytes up to 9.99 GHz on the stock radio; 6 bytes above 1.4 GHz (custom firmware, as the IC-905)."""
    return int_to_bcd(int(hz), 6 if hz >= 1_400_000_000 else 5)


def frame(cmd: int, sub: int | None = None, data: bytes = b"", to: int = DEFAULT_ADDR, frm: int = CTRL_ADDR) -> bytes:
    body = bytes([cmd]) + (bytes([sub]) if sub is not None else b"") + bytes(data)
    return bytes([PREAMBLE, PREAMBLE, to, frm]) + body + bytes([EOM])


def split_frames(buf: bytes) -> tuple[list[tuple[int, int, bytes]], bytes]:
    """[(to, from, body)] of the complete frames in buf, and the bytes left over (an incomplete frame)."""
    out, i = [], 0
    while True:
        s = buf.find(bytes([PREAMBLE, PREAMBLE]), i)
        if s < 0:
            return out, b""
        e = buf.find(bytes([EOM]), s + 2)
        if e < 0:
            return out, buf[s:]
        f = buf[s + 2:e].lstrip(bytes([PREAMBLE]))
        if len(f) >= 3:
            out.append((f[0], f[1], bytes(f[2:])))
        i = e + 1


# ------------------------------------------------------------------ transports
class CivSerial:
    """CI-V on a COM port. Opened for one reading and closed again, so another program can use the port in between."""

    def __init__(self, port: str, baud: int = 115200, addr: int = DEFAULT_ADDR, timeout: float = 0.25):
        self.port, self.baud, self.addr, self.timeout = port, int(baud), int(addr), timeout
        self.ser = None

    def __enter__(self):
        import serial                  # pyserial
        if comports.is_dish(self.port):
            raise IOError(comports.RESERVED)
        self.ser = serial.Serial(self.port, self.baud, timeout=0.05, write_timeout=0.5)
        self.ser.reset_input_buffer()
        return self

    def __exit__(self, *a):
        try:
            self.ser.close()
        finally:
            self.ser = None

    def query(self, cmd: int, sub: int | None = None, data: bytes = b"") -> bytes | None:
        """The radio's answer (bytes after cmd/sub), b"" for OK, None for NG or no answer."""
        req = frame(cmd, sub, data, self.addr)
        self.ser.write(req)
        buf, end = b"", time.monotonic() + self.timeout
        while time.monotonic() < end:
            buf += self.ser.read(64)
            frames, rest = split_frames(buf)
            for to, frm, body in frames:
                if frm != self.addr or to not in (CTRL_ADDR, 0x00):
                    continue                   # our own echo or another device
                if body == bytes([OK]):
                    return b""
                if body == bytes([NG]):
                    return None
                head = bytes([cmd]) + (bytes([sub]) if sub is not None else b"")
                if body.startswith(head) and to == CTRL_ADDR:
                    return body[len(head):]
            buf = rest
        return None

    def send(self, cmd: int, sub: int | None, data: bytes = b"") -> bool:
        return self.query(cmd, sub, data) == b""


class Rigctld:
    """Hamlib rigctld (shared with WSJT-X): the extended protocol, one command per line."""

    def __init__(self, host: str = "127.0.0.1", port: int = 4532, timeout: float = 1.5):
        self.host, self.port, self.timeout = host, int(port), timeout
        self.sock = None
        self._buf = b""

    def __enter__(self):
        self.sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock.settimeout(self.timeout)
        return self

    def __exit__(self, *a):
        try:
            self.sock.close()
        finally:
            self.sock = None

    def cmd(self, line: str) -> list[str] | None:
        """Lines of the answer to «+\\line» (without the RPRT line); None if Hamlib returned an error."""
        self.sock.sendall(("+\\" + line + "\n").encode())
        name = line.split()[0]
        out = []
        while True:
            while b"\n" not in self._buf:
                chunk = self.sock.recv(4096)
                if not chunk:
                    raise IOError("rigctld ha chiuso la connessione")
                self._buf += chunk
            ln, self._buf = self._buf.split(b"\n", 1)
            t = ln.decode(errors="replace").strip()
            if t.startswith("RPRT"):
                return out if t.split()[-1] == "0" else None
            if not t or t.startswith(name + ":"):            # the command echoed: «get_level: RFPOWER»
                continue
            # values come as «Frequency: 144100000» or bare («0.500000» after get_level, «0» after get_func)
            out.append(t.split(":", 1)[1].strip() if ":" in t else t)

    def send_line(self, line: str) -> bool:
        return self.cmd(line) is not None


# ------------------------------------------------------------------ commands (only from a button, commands on)
SETTERS = {   # key → (CI-V builder, rigctld line builder)
    "freq_hz": (lambda v: (0x05, None, freq_bytes(int(v))), lambda v: f"set_freq {int(v)}"),
    "mode": (lambda v: (0x06, None, bytes([MODE_CODES[v]])), lambda v: f"set_mode {v} 0"),
    # ⌨️ CW tab (phase 2, 3/12/2026): every one only from a button or a switch of the CW tab
    "cw_text": (lambda v: (0x17, None, cw_bytes(v)), lambda v: "send_morse " + cw_clean(v)),
    "cw_stop": (lambda v: (0x17, None, b"\xff"), lambda v: "stop_morse"),
    "key_wpm": (lambda v: (0x14, 0x0C, wpm_level(v)), lambda v: f"set_level KEYSPD {int(round(v))}"),
    "break_in": (lambda v: (0x16, 0x47, bytes([{"OFF": 0, "SEMI": 1, "FULL": 2}[v]])),
                 lambda v: {"OFF": ["set_func SBKIN 0", "set_func FBKIN 0"], "SEMI": ["set_func SBKIN 1"],
                            "FULL": ["set_func FBKIN 1"]}[v]),
    "split": (lambda v: (0x0F, None, bytes([1 if v else 0])), lambda v: f"set_split_vfo {1 if v else 0} VFOB"),
    "tx_freq_hz": (lambda v: (0x25, 0x01, freq_bytes(int(v))), lambda v: f"set_split_freq {int(v)}"),
}

CW_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/?.,=+-^ ")
CW_MAX = 30                 # characters per CI-V 17 frame (IC-9700)


def cw_clean(text: str) -> str:
    """Text the IC-9700 keyer can send: upper case, Morse characters only; |SK| → ^SK (Icom joins the next two)."""
    t = re.sub(r"\|([A-Z]{2})\|", r"^\1", (text or "").upper())
    return " ".join("".join(c for c in t if c in CW_CHARS).split())


def cw_bytes(text: str) -> bytes:
    return cw_clean(text)[:CW_MAX].encode("ascii")


def wpm_level(wpm: float) -> bytes:
    """Keyer speed 6–48 WPM → CI-V level 0–255 (14 0C)."""
    w = max(6.0, min(48.0, float(wpm)))
    return int_to_bcd(round((w - 6) / 42 * 255), 2, little=False)


def write(sets: dict, key: str, value) -> tuple[bool, str]:
    """Sends one setting to the radio. Never called by EMELab on its own: only by a button or a switch of the ⌨️ CW
    tab, with «Comandi CW verso la radio» on. (ok, message)."""
    if key not in SETTERS:
        return False, f"impostazione sconosciuta: {key}"
    civ, rig = SETTERS[key]
    src = sets.get("radio_source")
    try:
        if src == "serial" and sets.get("radio_port"):
            with CivSerial(sets["radio_port"], sets.get("radio_baud", 115200),
                           int(sets.get("radio_addr", DEFAULT_ADDR))) as r:
                ok = r.send(*civ(value))
        elif src == "rigctld":
            with Rigctld(sets.get("radio_host", "127.0.0.1"), sets.get("radio_rport", 4532)) as r:
                lines = rig(value)
                ok = all([r.send_line(x) for x in (lines if isinstance(lines, list) else [lines])])
        else:
            return False, "nessun collegamento con la radio: sceglilo nella scheda ⌨️ CW"
    except Exception as e:
        return False, str(e)
    return ok, "inviato" if ok else "la radio ha rifiutato il comando"


def linked(sets: dict) -> bool:
    """True when a way to send to the radio is chosen (an old «wsjtx» or «lan» setting means none)."""
    return sets.get("radio_source") in ("rigctld", "serial")


def rigctld_command(wsjtx_dir: str, port: str, baud: int = 115200, tcp: int = 4532) -> str:
    """Command line to start rigctld-wsjtx (shipped with WSJT-X) for the IC-9700, to share the port."""
    exe = (wsjtx_dir.rstrip("\\/") + "\\rigctld-wsjtx.exe") if wsjtx_dir else "rigctld-wsjtx.exe"
    return f'"{exe}" -m {HAMLIB_IC9700} -r {port} -s {int(baud)} -t {int(tcp)}'


RIGCTLD_DIRS = [r"C:\WSJT\wsjtx\bin", r"C:\Program Files\wsjtx\bin", r"C:\Program Files (x86)\wsjtx\bin",
                r"C:\WSJT\wsjtx-improved\bin"]


def find_rigctld(extra_dirs: list[str] | None = None) -> str | None:
    """Path of rigctld-wsjtx.exe (shipped with WSJT-X), or of a Hamlib rigctld on the PATH."""
    import os
    import shutil
    for d in (extra_dirs or []) + RIGCTLD_DIRS:
        p = os.path.join(d, "rigctld-wsjtx.exe")
        if d and os.path.isfile(p):
            return p
    return shutil.which("rigctld-wsjtx") or shutil.which("rigctld")


def rigctld_alive(host: str = "127.0.0.1", port: int = 4532) -> bool:
    try:
        with socket.create_connection((host, int(port)), 0.5):
            return True
    except OSError:
        return False


_RIGCTLD_PROC = None


def start_rigctld(exe: str, port: str, baud: int = 115200, tcp: int = 4532):
    """Starts rigctld for the IC-9700 (only from the «Avvia rigctld» button). (ok, message)."""
    global _RIGCTLD_PROC
    import subprocess
    import sys
    if rigctld_alive("127.0.0.1", tcp):
        return True, "rigctld è già in ascolto"
    if comports.is_dish(port):
        return False, comports.RESERVED
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        _RIGCTLD_PROC = subprocess.Popen([exe, "-m", str(HAMLIB_IC9700), "-r", port, "-s", str(int(baud)),
                                          "-t", str(int(tcp))], creationflags=flags,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except Exception as e:
        return False, str(e)
    for _ in range(20):
        if rigctld_alive("127.0.0.1", tcp):
            return True, "rigctld avviato"
        if _RIGCTLD_PROC.poll() is not None:
            err = (_RIGCTLD_PROC.stderr.read() or b"").decode(errors="replace").strip()[-300:]
            return False, "rigctld si è chiuso: " + (err or "porta COM occupata da WSJT-X? Chiudi prima WSJT-X")
        time.sleep(0.25)
    return False, "rigctld non risponde"


# ------------------------------------------------------------------ transverters (IF on the radio, RF in EMELab)
# Commercial transverters. verified=True: values from the maker's product page (Kuhne shop, read 2026-11-27);
# verified=False: only band and usual IF, shown in orange as assumed.
KUHNE = "https://shop.kuhne-electronic.com/kuhne/en/shop/konverter-transverte/transverter/"
TRANSVERTER_CATALOG = [
    {"maker": "Kuhne electronic", "model": "MKU 10 G5", "band": "10GHz", "rf_range": "10000–10500 MHz",
     "if_range": "28–440 MHz", "rf_mhz": 10368.0, "if_mhz": 144.0, "lo": "PLL interno (ref. 10 MHz esterna)",
     "pout_w": 0.2, "nf_db": 1.3, "drive": "0.5–5 W", "rf_conn": "SMA (RX/TX separati)",
     "supply": "13.8 V, 580 mA", "verified": True,
     "url": "https://shop.kuhne-electronic.de/funk/en/shop/konverter-transverte/transverter/MKU+10+G5+3+cm+Transverter/?card=2018"},
    {"maker": "Kuhne electronic", "model": "MKU 24 G3", "band": "24GHz", "rf_range": "24048–24050 MHz",
     "if_range": "144–146 MHz", "rf_mhz": 24048.0, "if_mhz": 144.0, "lo": "LO esterno 11952 MHz (×2 = 23904)",
     "pout_w": 2.0, "nf_db": 3.5, "drive": "0.5–5 W", "rf_conn": "SMA", "supply": "13.8 V, 2 A in TX",
     "verified": True, "url": KUHNE + "MKU+24+G3+Transverter/?card=1757"},
    {"maker": "Kuhne electronic", "model": "MKU 47 G2", "band": "47GHz", "rf_range": "47088–47090 MHz",
     "if_range": "144–146 MHz", "rf_mhz": 47088.0, "if_mhz": 144.0, "lo": "LO esterno 11736 MHz (×4 = 46944)",
     "pout_w": 0.03, "nf_db": 6.0, "drive": "1–5 W", "rf_conn": "guida WR-19 (UG383/U)", "supply": "13.8 V, 400 mA in TX",
     "verified": True, "url": KUHNE + "MKU+47+G2+Transverter/?card=1611"},
    {"maker": "Down East Microwave", "model": "DEM 10368-144", "band": "10GHz", "rf_range": "10368 MHz",
     "if_range": "144 MHz", "rf_mhz": 10368.0, "if_mhz": 144.0, "lo": "10224 MHz", "verified": False, "url": ""},
    {"maker": "SG Lab", "model": "Transverter 10 GHz", "band": "10GHz", "rf_range": "10368 MHz",
     "if_range": "144 / 432 MHz", "rf_mhz": 10368.0, "if_mhz": 144.0, "lo": "10224 MHz", "verified": False, "url": ""},
]
DEFAULT_TRANSVERTERS = [{"name": "10GHz", "model": "Kuhne MKU 10 G5", "rf_mhz": 10368.0, "if_mhz": 144.0, "on": True},
                        {"name": "24GHz", "model": "Kuhne MKU 24 G3", "rf_mhz": 24048.0, "if_mhz": 144.0, "on": True},
                        {"name": "47GHz", "model": "Kuhne MKU 47 G2", "rf_mhz": 47088.0, "if_mhz": 144.0, "on": True}]


def catalog_label(c: dict) -> str:
    return f"{c['maker'].split()[0]} {c['model']}"
IF_SPAN_MHZ = 2.0          # a transverter's IF band: if_mhz … if_mhz + 2 MHz (144–146)


def lo_hz(trv: dict) -> int:
    """Local-oscillator offset added to the IF: 10368 − 144 MHz = 10224 MHz."""
    return round((float(trv["rf_mhz"]) - float(trv["if_mhz"])) * 1e6)


def rf_to_if(hz: int, trvs: list[dict]) -> int:
    """For a frequency command: an RF frequency typed in EMELab becomes the IF to send to the radio."""
    for t in trvs:
        if t.get("on", True) and abs(hz - float(t["rf_mhz"]) * 1e6) < 50e6:
            return int(hz - lo_hz(t))
    return int(hz)
