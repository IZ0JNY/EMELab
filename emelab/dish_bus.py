# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Modbus link with the dish controller (ControllerDish of José EA3HMJ, firmware 4.x and later), written from its
public register map (docs/firmware_map_en.md in ControllerDishTool 1.4). No DriverDish code is used.

Serial (Modbus RTU, 115200 8N1) or Ethernet (Modbus TCP, port 502). Slave IDs: 1 general, 2 azimuth, 3 elevation.
Every parameter is a 32-bit float or integer in two registers, high word first. Nothing here decides to move the
dish: see emelab/dish.py for the rules."""
from __future__ import annotations

import socket
import struct
import threading
import time

GENERAL, AZ, EL = 1, 2, 3
BAUD = 115200
TCP_PORT = 502
COIL_AZ_MOVING, COIL_EL_MOVING, COIL_STOP = 1, 2, 4
COIL_AZ_CW_LIMIT, COIL_AZ_CCW_LIMIT, COIL_EL_UP_LIMIT, COIL_EL_DOWN_LIMIT, COIL_STOW = 18, 19, 20, 21, 22

# name → (address, kind, writable from the «Encoder e assi» page)
AXIS_REGS = {
    "Position": (0, "f", False), "OffSet": (2, "f", True), "FastSpeed": (4, "f", True), "Precision": (6, "f", True),
    "PositionMin": (8, "f", True), "PositionMax": (10, "f", True), "PositionStow": (12, "f", True),
    "DecimalLen": (14, "i", True), "PWMlowSpeed": (16, "i", True), "PWMHighSpeed": (18, "i", True),
    "TimeOutSec": (20, "i", True), "EncoderMulti": (22, "i", True), "EncoderBits": (24, "i", True),
    "EncoderType": (26, "i", True), "PulseDelay": (28, "i", True), "Turn": (30, "i", True),
    "ReadEncoder": (32, "i", False), "ReadCurrent": (34, "f", False), "ReadVoltage": (36, "f", False),
    "ReadTemperature": (38, "f", False), "Parking": (42, "f", True),
}
CUSTOM_REGS = {            # firmware 4.3 and later: configurable encoder
    "EncoderRegister": (44, "i", True), "EncoderFormat": (46, "i", True), "EncoderSubtract": (48, "i", True),
    "EncoderMul": (50, "i", True), "EncoderDiv": (52, "i", True),
}
TRACK_REGS = {             # firmware 6.x: continuous tracking
    "SpeedLow": (54, "f", True), "SpeedHigh": (56, "f", True), "TrackKp": (58, "f", True), "ReverseBand": (60, "f", True),
    "Backlash": (62, "f", True), "SensorLag": (64, "f", True), "TrackError": (66, "f", False),
    "TrackRef": (68, "f", False), "AxisState": (70, "i", False), "TrackKi": (74, "f", True),
}
ALL_REGS = {**AXIS_REGS, **CUSTOM_REGS, **TRACK_REGS}


class BusError(OSError):
    """No answer, or an answer that cannot be trusted."""


class Refused(BusError):
    """The controller answered with a Modbus exception (e.g. a register its firmware does not have)."""


def crc16(data: bytes) -> bytes:
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return struct.pack("<H", c)


def decode(regs: list[int], kind: str):
    return struct.unpack(">f" if kind == "f" else ">i", struct.pack(">HH", *regs))[0]


def encode(value, kind: str) -> bytes:
    return struct.pack(">f", float(value)) if kind == "f" else struct.pack(">i", int(value))


class Bus:
    """One transaction at a time (lock). `port` like COM6, or `host` for Modbus TCP."""

    def __init__(self, port: str = "", baud: int = BAUD, host: str = "", tcp_port: int = TCP_PORT, timeout: float = 0.35):
        self.port, self.baud, self.host, self.tcp_port, self.timeout = port, int(baud), host, int(tcp_port), timeout
        self.lock = threading.RLock()
        self._ser = self._sock = None
        self._tid = 0
        self._single: set = set()
        self.spent = 0.0                         # seconds passed waiting for answers
        self.urgent = threading.Event()          # a STOP is waiting: the other requests let it go first

    # -- link
    def open(self):
        with self.lock:
            if self.host:
                self._sock = socket.create_connection((self.host, self.tcp_port), timeout=3.0)
                self._sock.settimeout(self.timeout * 2)
                return
            import serial                                     # pyserial
            # DTR/RTS low before opening: on ESP32 boards they can reset the processor
            s = serial.Serial()
            s.port, s.baudrate, s.timeout, s.write_timeout = self.port, self.baud, self.timeout, 0.5
            s.dtr = s.rts = False
            s.open()
            self._ser = s

    def close(self):
        with self.lock:
            for x in (self._ser, self._sock):
                try:
                    if x is not None:
                        x.close()
                except OSError:
                    pass
            self._ser = self._sock = None

    # -- frames
    def _recv(self, n: int) -> bytes:
        if self._ser is not None:
            return self._ser.read(n)
        data = b""
        while len(data) < n:
            chunk = self._sock.recv(n - len(data))
            if not chunk:
                raise BusError("il Controller ha chiuso la connessione")
            data += chunk
        return data

    def _need(self, n: int) -> bytes:
        d = self._recv(n)
        if len(d) < n:
            raise BusError("il Controller non risponde")
        return d

    def transact(self, unit: int, pdu: bytes) -> bytes:
        """Sends one request and returns the PDU of its answer, checked (address, function, CRC or transaction)."""
        stop = pdu[0] == 5 and pdu[1:3] == bytes([0, COIL_STOP])
        while self.urgent.is_set() and not stop:
            time.sleep(0.002)
        with self.lock:
            if self._ser is None and self._sock is None:
                raise BusError("Controller non collegato")
            t0 = time.monotonic()
            try:
                return self._tcp(unit, pdu) if self._sock is not None else self._rtu(unit, pdu)
            except BusError:
                raise
            except (OSError, ValueError) as e:                # pyserial errors are OSError
                raise BusError(str(e) or "il Controller non risponde") from e
            finally:
                self.spent += time.monotonic() - t0

    def _rtu(self, unit, pdu):
        s = self._ser
        time.sleep(0.002)                                     # ≥ 3.5 characters of silence between frames
        s.reset_input_buffer()
        f = bytes([unit]) + pdu
        s.write(f + crc16(f))
        head = self._need(3)
        if head[0] != unit or head[1] & 0x7F != pdu[0]:
            raise BusError("risposta di un altro dispositivo")
        n = 2 if head[1] & 0x80 else (head[2] + 2 if pdu[0] in (1, 3) else 5)
        body = head + self._need(n)
        if crc16(body[:-2]) != body[-2:]:
            raise BusError("risposta rovinata (CRC)")
        return self._ok(body[1:-2])

    def _tcp(self, unit, pdu):
        self._tid = (self._tid + 1) & 0xFFFF
        self._sock.sendall(struct.pack(">HHHB", self._tid, 0, len(pdu) + 1, unit) + pdu)
        while True:
            tid, _, n, u = struct.unpack(">HHHB", self._need(7))
            ans = self._need(n - 1)
            if tid == self._tid:                              # an older, late answer is skipped
                break
        if u != unit or ans[0] & 0x7F != pdu[0]:
            raise BusError("risposta di un altro dispositivo")
        return self._ok(ans)

    @staticmethod
    def _ok(ans: bytes) -> bytes:
        if ans[0] & 0x80:
            raise Refused(f"il Controller rifiuta la richiesta (codice {ans[1]})")
        return ans

    # -- requests
    def read_regs(self, unit: int, addr: int, n: int) -> list[int]:
        a = self.transact(unit, struct.pack(">BHH", 3, addr, n))
        if a[1] != 2 * n or len(a) != 2 + 2 * n:
            raise BusError("risposta di lunghezza sbagliata")
        return list(struct.unpack(f">{n}H", a[2:]))

    def read_coils(self, addr: int, n: int) -> list[bool]:
        a = self.transact(GENERAL, struct.pack(">BHH", 1, addr, n))
        if a[1] != (n + 7) // 8:
            raise BusError("risposta di lunghezza sbagliata")
        return [bool(a[2 + i // 8] >> (i % 8) & 1) for i in range(n)]

    def write_coil(self, addr: int, on: bool = True):
        self.transact(GENERAL, struct.pack(">BHH", 5, addr, 0xFF00 if on else 0))

    def write_value(self, unit: int, name: str, value):
        addr, kind, _ = ALL_REGS[name]
        self.transact(unit, struct.pack(">BHHB", 16, addr, 2, 4) + encode(value, kind))

    def read_block(self, unit: int, regs: dict) -> dict:
        """All of `regs` in one reading; one by one where the controller refuses the block (older firmwares)."""
        lo = min(a for a, _, _ in regs.values())
        n = max(a for a, _, _ in regs.values()) + 2 - lo
        if not self.one_by_one(unit, regs):
            try:
                w = self.read_regs(unit, lo, n)
                return {k: decode(w[a - lo:a - lo + 2], kind) for k, (a, kind, _) in regs.items()}
            except Refused:
                pass
        out = self.read_each(unit, regs)
        self._single.add((unit, lo))
        return out

    def one_by_one(self, unit: int, regs: dict) -> bool:
        """The controller has refused this block: each value costs a request and an answer."""
        return (unit, min(a for a, _, _ in regs.values())) in self._single

    def read_each(self, unit: int, names) -> dict:
        return {k: decode(self.read_regs(unit, ALL_REGS[k][0], 2), ALL_REGS[k][1]) for k in names}
