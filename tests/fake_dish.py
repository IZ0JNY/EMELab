"""A dish controller made of numbers, for the tests only: answers Modbus TCP and RTU-shaped requests like the
register map of ControllerDish, and turns its two axes at a fixed speed. Faults can be switched on by name."""
import socket
import struct
import threading
import time

from emelab import dish_bus as bus


class FakeController:
    def __init__(self, az=120.0, el=40.0, speed=4.0, firmware=6):
        self.regs = {2: dict.fromkeys(range(78), 0), 3: dict.fromkeys(range(78), 0)}
        self.holes = set()
        self.pos = {2: az, 3: el}
        self.goal = {2: None, 3: None}
        self.speed, self.firmware = speed, firmware
        self.coils = [False] * 28
        self.lag = 0.0                      # azimuth behind what was asked, as a real motor on a moving target
        self.faults = set()                 # silent, stuck, reverse, ignore_stop
        self.positions, self.stops, self.writes = [], 0, []
        self.lose = 0                       # so many answers to a written value are lost on the cable (the value arrives)
        for u, lo, hi, off, typ in ((2, 80.0, 210.0, -13.28, 1), (3, -1.0, 185.0, 18.45, 104)):
            base = {"OffSet": off, "FastSpeed": 1.0, "Precision": 0.005, "PositionMin": lo, "PositionMax": hi,
                    "PositionStow": 90.0 if u == 2 else 50.0, "DecimalLen": 3, "PWMlowSpeed": 6000, "PWMHighSpeed": 16383,
                    "TimeOutSec": 5, "EncoderMulti": 1, "EncoderBits": 18, "EncoderType": typ, "PulseDelay": 0, "Turn": 0,
                    "Parking": 90.0 if u == 2 else 65.0, "EncoderDiv": 1, "EncoderMul": 1}
            for k, (a, kind, _) in bus.ALL_REGS.items():
                self.put(u, a, bus.encode(base.get(k, 0), kind))
        self.t = time.monotonic()
        self.lock = threading.Lock()
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        self.alive = True
        threading.Thread(target=self._serve, daemon=True).start()

    def put(self, u, a, four):
        self.regs[u][a], self.regs[u][a + 1] = struct.unpack(">HH", four)

    def param(self, u, name):
        a, kind, _ = bus.ALL_REGS[name]
        return bus.decode([self.regs[u][a], self.regs[u][a + 1]], kind)

    def _step(self):
        now = time.monotonic()
        dt, self.t = now - self.t, now
        for u, coil in ((2, 1), (3, 2)):
            g = self.goal[u]
            if g is not None and u == 2:
                g -= self.lag
            moving = g is not None and abs(g - self.pos[u]) > 0.002
            if moving and "stuck" not in self.faults:
                d = max(-self.speed * dt, min(self.speed * dt, g - self.pos[u]))
                self.pos[u] += -d if "reverse" in self.faults else d
            self.coils[coil] = moving
            self.put(u, 0, bus.encode(self.pos[u], "f"))

    def answer(self, unit, pdu):
        with self.lock:
            self._step()
            fc, a, n = pdu[0], *struct.unpack(">HH", pdu[1:5])
            if fc == 1:
                if a + n > len(self.coils):
                    return bytes([0x81, 2])
                bits = self.coils[a:a + n]
                return bytes([1, (n + 7) // 8]) + bytes(sum(b << i for i, b in enumerate(bits[k:k + 8])) for k in range(0, n, 8))
            if fc == 3:
                top = {4: 44, 5: 54, 6: 78}[self.firmware]
                r = {i: 0 for i in range(28)} if unit == 1 else {k: v for k, v in self.regs[unit].items() if k < top and k not in self.holes}
                if any(i not in r for i in range(a, a + n)):
                    return bytes([0x83, 2])
                return bytes([3, 2 * n]) + struct.pack(f">{n}H", *(r[i] for i in range(a, a + n)))
            if fc == 5:
                if a == 4:
                    self.stops += 1
                    if "ignore_stop" not in self.faults:
                        self.goal = {2: None, 3: None}
                else:
                    raise AssertionError(f"coil {a} written")
                return pdu
            if fc == 16:
                v = bus.decode(list(struct.unpack(">HH", pdu[6:10])), "f")
                if a == 0:
                    self.positions.append((unit, v))
                    self.goal[unit] = v
                else:
                    self.writes.append((unit, a))
                    if "refuse_write" in self.faults or ("refuse_el" in self.faults and unit == 3):
                        return bytes([0x90, 4])
                    if "deaf_write" in self.faults:           # says yes and keeps the old value
                        return pdu[:5]
                    if a == bus.ALL_REGS["OffSet"][0]:        # another zero: other degrees at the same place, the goal in degrees stays
                        self.pos[unit] += v - self.param(unit, "OffSet")
                    self.put(unit, a, pdu[6:10])
                return pdu[:5]
            return bytes([fc | 0x80, 1])

    def _serve(self):
        while self.alive:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    def _client(self, c):
        try:
            while self.alive:
                h = c.recv(7, socket.MSG_WAITALL)
                if len(h) < 7:
                    return
                tid, _, n, u = struct.unpack(">HHHB", h)
                pdu = c.recv(n - 1, socket.MSG_WAITALL)
                if "silent" in self.faults:
                    continue
                a = self.answer(u, pdu)
                if pdu[0] == 16 and self.lose:
                    self.lose -= 1
                    continue
                c.sendall(struct.pack(">HHHB", tid, 0, len(a) + 1, u) + a)
        except OSError:
            pass

    def close(self):
        self.alive = False
        self.srv.close()
