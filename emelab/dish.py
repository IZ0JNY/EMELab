# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""EMELab drives the dish itself, in place of DriverDish (Ivan, 22-12-2026: «voglio controllare la mia parabola coi
motori da qui»). It talks to the motor controller (emelab/dish_bus.py), computes the target and writes its position
every half second, as the controller expects.

Rules, enforced here whatever the page asks (Ivan: «i limiti sono importantissimi», «la parabola non deve agire di sua
iniziativa e ogni movimento strano va bloccato», «un pulsantone STOP che toglie subito controllo»):
* connecting only reads; nothing moves until the user enables the motors (off at every connection) and presses a button;
* limits twice: those confirmed by the user in EMELab and those stored in the controller. Every position sent lies
  inside both, MARGIN degrees from the edge; if the controller's limits change, they must be confirmed again;
* STOP, and every protection, removes the control: motors locked, nothing more is sent until the user enables them;
  the stop order is repeated until the axes are still, also when the link comes back;
* protections: controller silent, position outside the limits, encoder jump, motor on with a still encoder, moving away
  from the target, movement nobody asked for, limit switch or stow input, axis fault, PC clock jump, PC asleep,
  EMELab without an open page, EMELab closing (see also request_close, used by the desktop window);
* parameters are written only with the axes still: a copy of all of them is saved first, then each one is read back.

DishControl offers .last, .error, .history and .connected, which 🔴 Live, 🌌 Volta
celeste, the noise centring and the watchdog read the dish from here."""
from __future__ import annotations

import atexit
import collections
import json
import math
import threading
import time
from datetime import datetime, timedelta, timezone

from emelab import comports, connlog
from emelab import dish_bus as bus
from emelab import settings as openems_local

PERIOD_S = 0.5
LOST_S = 2.5                     # no good reading for this long while moving → stop
LIVE = ("Position", "PositionMin", "PositionMax", "ReadCurrent", "AxisState")      # read in every round, whatever the firmware
AT_A_TIME = 2                    # the other parameters read in each round when the controller gives them one by one
TRIES = 3                        # a command whose answer is lost on the cable is sent again
STALL_S, STALL_STEP = 15.0, 0.02  # the error must shrink by this much in this time until the target is reached
STALL_ON_S = 6.0                 # the same while the controller says that the motor is on
REACHED_DEG = 0.05
RUNAWAY_DEG = 0.5                # farther than the closest approach by this much → stop
JUMP_DEG_S = 3.0                 # an axis cannot turn this fast: encoder glitch
MARGIN = 0.25                    # commands stay this far inside the limits
REST_DEG = 0.5                   # an axis that was still and is now this far away moved by itself
SETTLE_S = 3.0                   # time given to the axes to stand still
CLOCK_S = 1.0                    # step of the PC clock that stops tracking
NO_PAGE_S = 30.0                 # no EMELab page open for this long → stop
OFFSET_MAX = 5.0
TRIM_MAX = 0.05                  # most that is added to follow a moving target without lag
TRIM_S, TRIM_STEADY, TRIM_MIN = 8.0, 0.03, 0.003
ON_STOP: list = []               # called at every STOP: whoever is moving the dish ends there
EL_TOP = 90.0                    # Ivan: «elevazione si deve fermare a 90 massimo»
ENCODER_KEYS = {"EncoderType", "EncoderBits", "EncoderMulti", "Turn", *bus.CUSTOM_REGS}
AXES = (("az", bus.AZ), ("el", bus.EL))
TARGETS = {"moon": "🌕 Luna", "sun": "☀️ Sole", "venus": "🟡 Venere", "taua": "Tau A", "casa": "Cas A", "cyga": "Cyg A",
           "radec": "⭐ Stella (coordinate RA/Dec)"}
STATUS_NAME = {"moon": "Moon", "sun": "Sun", "venus": "Venus", "taua": "TauA", "casa": "CasA", "cyga": "CygA",
               "radec": "RA/Dec", "point": "AZ/EL"}
FAULTS = {1: "encoder senza letture recenti", 2: "motore alimentato ma asse fermo", 3: "finecorsa minimo", 4: "finecorsa massimo",
          5: "calibrazione fallita"}
AZ_TYPES = {0: "NULL ENCODER", 1: "ENCODER BINARY 32", 2: "ENCODER DEGREE*1000", 3: "ENCODER BINARY 16",
            4: "ENCODER BINARY 17", 5: "ENCODER CUSTOM"}
EL_TYPES = {100: "NULL ENCODER", 101: "SOLAR360 NO MB", 102: "MODBUS BWN417", 103: "MODBUS WITMOTION Y", 104: "SOLAR360 MB",
            105: "ENCODER DEGREE*1000", 106: "ENCODER BINARY 32", 107: "ENCODER BINARY 16", 108: "MODBUS WITMOTION X",
            109: "ENCODER CUSTOM"}


class DishError(Exception):
    """Why something was not done, in Italian for the page."""


def target_azel(key: str, when: datetime, station: dict, radec: tuple[float, float] | None = None) -> tuple[float, float]:
    """AZ and EL (with radio refraction) of a target, degrees."""
    from emelab import astro
    lat, lon, h = station["lat"], station["lon"], station.get("height_m") or 0.0
    if key in ("moon", "sun"):
        s = astro.sky(when, lat, lon, h)
        b = s.moon if key == "moon" else s.sun
        return b.az, b.el_radio
    if key == "venus":
        from emelab import venus
        v = venus.now(when, lat, lon, h)
        return v.az, v.el_radio
    from emelab import radio_sources as rs
    if key == "radec":
        if not radec:
            raise DishError("scrivi RA e Dec")
        src = rs.Source("radec", "RA / Dec", float(radec[0]), float(radec[1]), 0.0)
    else:
        src = rs.SOURCES[key]
    az, _, el = rs.altaz(src, when, lat, lon, h)
    return az, el


def valid_limits(p: dict | None) -> bool:
    """Limits that make sense: numbers, min < max, within one turn or so."""
    try:
        lo, hi = float(p["PositionMin"]), float(p["PositionMax"])
    except (TypeError, KeyError, ValueError):
        return False
    return math.isfinite(lo) and math.isfinite(hi) and -360 <= lo < hi <= 720 and hi - lo >= 1


def reachable(key, when, station, lims, off=(0.0, 0.0), radec=None) -> tuple[bool, float]:
    """(inside the limits and above the horizon, EL) of a target. lims = {"az": (lo, hi), "el": (lo, hi)}, None = unknown."""
    az, el = target_azel(key, when, station, radec)
    return _inside(az, el, lims, off), el


def _inside(az: float, el: float, lims: dict, off) -> bool:
    return el > 0 and all(lims.get(a) and lims[a][0] <= v + o <= lims[a][1] for a, v, o in (("az", az, off[0]), ("el", el, off[1])))


def sky_path(key, station, start: datetime, days: float = 7.0, radec=None, step_min: float = 10.0) -> list[tuple[float, float]]:
    """AZ and EL of a target every step_min: the slow part of windows(), the same for every offset and limit."""
    return [target_azel(key, start + timedelta(minutes=i * step_min), station, radec) for i in range(int(days * 1440 / step_min) + 1)]


def windows(key, station, lims, start: datetime, days: float = 7.0, off=(0.0, 0.0), radec=None, step_min: float = 10.0, path=None):
    """Times when the dish can follow a target: [(from, to, highest EL)], edges to about 10 s. A window already open
    at `start` begins at `start`. path: sky_path() with the same key, station, start, days, radec and step_min."""
    path = path or sky_path(key, station, start, days, radec, step_min)
    f = lambda t: reachable(key, t, station, lims, off, radec)

    def edge(a, b, inside_b):
        while (b - a).total_seconds() > 10:
            m = a + (b - a) / 2
            if f(m)[0] == inside_b:
                b = m
            else:
                a = m
        return b

    out, cur, prev = [], None, None
    for i in range(int(days * 1440 / step_min) + 1):
        t = start + timedelta(minutes=i * step_min)
        ok, el = _inside(*path[i], lims, off), path[i][1]
        if ok and cur is None:
            cur = [start if prev is None else edge(prev, t, True), t, el]
        if ok:
            cur[1], cur[2] = t, max(cur[2], el)
        elif cur:
            out.append((cur[0], edge(prev, t, False), cur[2]))
            cur = None
        prev = t
    if cur:
        out.append(tuple(cur))
    return out


class DishControl:
    def __init__(self, make_bus=None, clock=None):
        self._make_bus = make_bus or (lambda **kw: bus.Bus(**kw))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.bus = None
        self.link = ""
        self.freed = ""                      # the tab that had the port and let go of it at the last connection
        self.params: dict = {"az": None, "el": None}
        self.general: dict = {}
        self.coils: list[bool] = []
        self.has_custom = self.has_track = False
        self._turn: dict = {}                # where the reading one by one has got to
        self._n_coils, self._spent = 28, 0.0
        self.last: dict | None = None
        self.error: str | None = None
        self.error_since = None
        self.connected = False
        self.history = collections.deque(maxlen=3600)
        self.events = collections.deque(maxlen=100)
        self.armed = False
        self.motion: dict | None = None
        self.message = ""                # why the last movement ended
        self.target_key, self.radec, self.station = "moon", None, None
        s = openems_local.load_settings()
        self.has_current = {"az": False, "el": False}
        self.off = {"az": float(s.get("dish_off_az") or 0.0), "el": float(s.get("dish_off_el") or 0.0)}
        self._lk = threading.RLock()     # motion state; always taken before the bus
        self._halt = threading.Event()
        self._thread = None
        self._t_read = 0.0
        self._asked: dict = {}           # when each axis was asked for its last reading
        self.host, self.port = "emelab", 0
        self._log_rest = 0.0             # when to write in the log where the dish stopped
        self._written = 0                # parameter writings so far
        self._stops = 0                  # orders to stop so far: one more = give up what was being done
        self._stopping: list = []        # a stop at work, from its first instant to its end
        self.applying = ""               # what «Applica offset» is doing now
        self.applied = ""                # how the last one went
        self._rest: dict = {}            # where each axis was left still
        self._settle, self._hold_stop, self._owed = 0.0, False, False
        self._skew = self._t_loop = self._no_page = None
        self.pages = _open_pages

    # ------------------------------------------------------------ connection (reads only)
    @property
    def alive(self) -> bool:
        return True

    @property
    def open(self) -> bool:
        return self.bus is not None

    def connect(self, port: str = "", baud: int = bus.BAUD, host: str = "", tcp_port: int = bus.TCP_PORT):
        self.disconnect()
        self.freed = comports.dish_takes("" if host else port)    # nanoHam, Radio and GPSDO let go of this port
        try:
            self._connect(port, baud, host, tcp_port)
        except BaseException:
            comports.dish_leaves()                               # they can use it again
            raise
        if self.freed:
            self.log("porta liberata", f"{port}: {self.freed}")

    def _connect(self, port, baud, host, tcp_port):
        b = self._make_bus(port=port, baud=baud, host=host, tcp_port=tcp_port)
        try:
            self._open_port(b)
            self.bus = b
            self.has_custom = self.has_track = False
            self._turn, self._n_coils, self._spent = {}, 28, 0.0
            self._again(self._probe)
            self._rest, self._settle, self._hold_stop, self._owed = {}, 0.0, False, False
            if _flag("moving").exists():                      # EMELab died while the dish was moving: only a stop
                self._again(lambda: b.write_coil(bus.COIL_STOP, True))
                openems_local.remove(_flag("moving"))
            self._again(lambda: self._read(whole=True))
        except (bus.BusError, OSError, ImportError) as e:
            b.close()
            self.bus = None
            self._note_error(e)
            why = _open_error(e, port or host)
            connlog.dish_failed(why)
            raise DishError(why) from e
        if b.one_by_one(bus.AZ, bus.AXIS_REGS):
            connlog.dish_one_by_one(self.firmware)
        self.link = host or port
        self.error = self.error_since = None
        self.message, self.armed, self._skew, self._t_loop, self._no_page = "", False, None, None, None
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._halt,), name="DishControl", daemon=True)
        self._thread.start()
        self.log("collegata", self.link)

    @staticmethod
    def _open_port(b, wait_s: float = 5.0):
        """Opens the port; if it is busy, tries again for a moment (another tab may be ending a short reading, an EMELab just
        closed may still be giving it back)."""
        end = time.monotonic() + wait_s
        while True:
            try:
                return b.open()
            except OSError as e:
                if not _busy(e) or time.monotonic() > end:
                    raise
                time.sleep(0.2)

    def disconnect(self):
        if self.motion is not None:
            self.stop("scollegamento")
        self.armed = False
        self._halt.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=3)
        if self.bus is not None:
            self.bus.close()
        self.bus, self.connected, self.last = None, False, None
        comports.dish_leaves()

    def _probe(self):
        self.general = {}
        try:
            w = self.bus.read_regs(bus.GENERAL, 0, 10)
            self.general = {k: bus.decode(w[a:a + 2], "f") for k, a in (("temp_c", 2), ("hum", 6), ("press", 8))}
            self.general["version_raw"] = bus.decode(w[0:2], "i")
            self.general["build"] = bus.decode(self.bus.read_regs(bus.GENERAL, 26, 2), "i")
        except bus.Refused:
            pass
        for name, regs in (("has_custom", bus.CUSTOM_REGS), ("has_track", bus.TRACK_REGS)):
            try:
                self.bus.read_block(bus.AZ, regs)
                setattr(self, name, True)
            except bus.Refused:
                pass

    @property
    def firmware(self) -> str:
        fam = "6.x" if self.has_track else "4.3 / 5.x" if self.has_custom else "4.x"
        b = self.general.get("build")
        return fam + (f" · build {b}" if b and 0 < b < 1_000_000 else "")

    # ------------------------------------------------------------ reading
    def _read_axis(self, ax: str, unit: int, whole: bool) -> dict:
        """The parameters of an axis. A controller that refuses the blocks (older firmwares) answers one value at a time,
        over 50 for each round: seconds in which nobody watches the dish. Then each round asks what the protections need
        and a few of the others in turn; whole = all of them, now. Never with firmware 6.x (Ivan, 28/12/2026: «chi ha il
        nuovo come me deve rimanere identico»)."""
        groups = [bus.AXIS_REGS] + [bus.CUSTOM_REGS] * self.has_custom + [bus.TRACK_REGS] * self.has_track
        p, rest, old = {}, [], self.params[ax]
        for regs in groups:
            if whole or not old or self.has_track or not self.bus.one_by_one(unit, regs):
                p.update(self.bus.read_block(unit, regs))
            else:
                p.update(self.bus.read_each(unit, [k for k in regs if k in LIVE]))
                rest += [k for k in regs if k not in LIVE]
        if rest:
            i = self._turn.get(ax, 0) % len(rest)
            p.update(self.bus.read_each(unit, (rest + rest)[i:i + AT_A_TIME]))
            self._turn[ax] = i + AT_A_TIME
        return p

    def _read(self, whole: bool = False):
        """Both axes and the state bits; raises BusError. Values that cannot be true are an error, not a reading."""
        new, gen, asked, got = {}, self._written, {}, {}
        for ax, unit in AXES:
            asked[ax] = time.monotonic()
            p = self._read_axis(ax, unit, whole)
            if not math.isfinite(p["Position"]) or abs(p["Position"]) > 720:
                raise bus.BusError("posizione illeggibile")
            new[ax], got[ax] = p, time.monotonic()
        for n in (28, 23, 9):                                 # 5.0 and later, 4.x, older
            if n > self._n_coils and not self.has_track:
                continue
            try:
                coils = self.bus.read_coils(0, n)
                self._n_coils = n
                break
            except bus.Refused:
                if n == 9:
                    raise
        now = time.monotonic()
        with self._lk:
            if gen != self._written:                          # read while parameters were being written: already old
                return
            old, was, before = self.params, self.coils, self._asked
            self._asked = asked
            if not whole:                                     # joined here: old values never cover those just written
                new = {ax: {**(self.params[ax] or {}), **p} for ax, p in new.items()}
            self.params, self.coils = new, coils
            self._t_read = now
            self.connected, self.error, self.error_since = True, None, None
            jump = None
            if self.motion and old["az"] and old["el"]:
                for ax, _ in AXES:
                    d = abs((new[ax]["Position"] - old[ax]["Position"] + 180) % 360 - 180)
                    if d > max(1.0, JUMP_DEG_S * (got[ax] - before.get(ax, 0.0))):      # the longest time between the two
                        jump = ax
            hit = self.motion and len(was) > bus.COIL_EL_DOWN_LIMIT and any(
                c and not w for c, w in zip(coils[bus.COIL_AZ_CW_LIMIT:bus.COIL_STOW], was[bus.COIL_AZ_CW_LIMIT:bus.COIL_STOW]))
            self._publish()
        if jump:
            self.stop(f"encoder {jump.upper()}: salto improvviso della lettura")
        elif hit:
            self.stop("finecorsa toccato")

    def _publish(self):
        """Status in the shape the other tabs already read ."""
        now = self._clock()
        m = self.motion
        st = {"dish_az": self.params["az"]["Position"], "dish_el": self.params["el"]["Position"],
              "off_az": self.off["az"], "off_el": self.off["el"], "tracking": bool(m and m["kind"] == "track"), "utc": now}
        key = m["key"] if m else self.target_key
        st["target"] = STATUS_NAME.get(key, "")
        tgt = m.get("target") if m and m["kind"] == "goto" else None
        if tgt is None and self.station:
            try:
                tgt = target_azel(key, now, self.station, self.radec)
            except DishError:
                tgt = None
        if tgt:
            st["target_az"], st["target_el"] = tgt
            off = self.off if not (m and m["kind"] == "goto") else {"az": 0.0, "el": 0.0}
            st["err_az"] = (tgt[0] + off["az"] - st["dish_az"] + 180) % 360 - 180
            st["err_el"] = tgt[1] + off["el"] - st["dish_el"]
        mv = any(self.coils[1:3])
        if m:
            tol = [max(0.02, 2 * abs(self.params[a]["Precision"])) for a in ("az", "el")]
            mv = mv or abs(st.get("err_az", 0)) > tol[0] or abs(st.get("err_el", 0)) > tol[1]
        st["moving"] = mv
        if m and m["kind"] == "track" and self._t_read != m.get("t_err") and "err_az" in st:
            m["t_err"] = self._t_read
            m.setdefault("errs", []).append((self._t_read, st["err_az"], st["err_el"]))
        for ax, _ in AXES:
            i = self.params[ax].get("ReadCurrent")
            self.has_current[ax] = self.has_current[ax] or bool(i) or (len(self.coils) > 27 and bool(self.coils[26 + (ax == "el")]))
            st["cur_" + ax] = i if self.has_current[ax] and i is not None and math.isfinite(i) else None
        st["raw"] = "\n".join(f"{k}: {v}" for k, v in st.items())
        self.last = st
        self.history.append((now, {k: v for k, v in st.items() if k != "raw"}))

    def _note_error(self, e):
        self.error = str(e) or e.__class__.__name__
        if self.bus is None or not isinstance(e, bus.BusError) or time.monotonic() - self._t_read > LOST_S:
            self.connected = False                            # one answer lost on the cable is not a lost Controller: a
                                                              # press in that instant must not be refused
        self.error_since = self.error_since or self._clock()

    def _run(self, halt):
        while not halt.is_set():
            t0 = time.monotonic()
            try:
                self._watch_pc(t0)
                self._read()
                if self._owed:                                # the link is back: the stop that did not arrive goes first
                    self._order_stop()
                self._supervise()
                self._watch_rest()
                self._drive()
                if self._log_rest and time.monotonic() > self._log_rest:
                    self._log_rest = 0.0
                    self.log("ferma", self._where().strip(" ·"))
            except bus.BusError as e:
                connlog.lost(e)
                self._note_error(e)
                if self.motion and time.monotonic() - self._t_read > LOST_S:
                    self.stop("il Controller non risponde: " + self.error)
                elif self.armed and time.monotonic() - self._t_read > LOST_S:
                    self.stop("il Controller non risponde: " + self.error)
                elif not self.motion and time.monotonic() - self._t_read > 5:
                    try:                                      # cable back in, controller restarted: reopen
                        self.bus.close()
                        self.bus.open()
                    except (OSError, ImportError):
                        halt.wait(2)
            except Exception as e:                            # never leave a moving dish without supervision
                self._note_error(e)
                self.stop(f"errore interno: {e}")
            halt.wait(max(0.05, PERIOD_S - (time.monotonic() - t0)))

    # ------------------------------------------------------------ limits
    def controller_limits(self) -> dict:
        return {ax: (round(p["PositionMin"], 3), round(p["PositionMax"], 3)) if valid_limits(p) else None
                for ax, p in self.params.items()}

    def own_limits(self) -> dict | None:
        """The limits confirmed by the user: {"az": [lo, hi], "el": [lo, hi], "seen": the controller's at that time}."""
        o = openems_local.load_settings().get("dish_limits")
        try:
            ok = all(-360 <= float(o[a][0]) < float(o[a][1]) <= 720 for a in ("az", "el")) and o["seen"]
        except (TypeError, KeyError, ValueError, IndexError):
            ok = False
        return o if ok else None

    def limits(self, ax: str) -> tuple[float, float] | None:
        """What an axis may do: the narrower of EMELab's and the controller's limits."""
        o, c = self.own_limits(), self.controller_limits()[ax]
        if not o or not c:
            return None
        lo, hi = max(float(o[ax][0]), c[0]), min(float(o[ax][1]), c[1])
        return (lo, hi) if hi - lo > 2 * MARGIN else None

    def limits_problem(self) -> str | None:
        c = self.controller_limits()
        for ax in ("az", "el"):
            if not c[ax]:
                return f"limiti {ax.upper()} non validi nel Controller: controllali in «Encoder e assi»"
        o = self.own_limits()
        if not o:
            return "conferma prima i limiti AZ ed EL della parabola"
        if any(c[ax][0] < float(o[ax][0]) - 0.01 or c[ax][1] > float(o[ax][1]) + 0.01 for ax in ("az", "el")):
            return "i limiti nel Controller sono più larghi di quelli confermati: confermali di nuovo"
        if any(abs(a - b) > 0.01 for ax in ("az", "el") for a, b in zip(o["seen"][ax], c[ax])):
            return "i limiti nel Controller sono cambiati: controllali e confermali di nuovo"
        if not self.limits("az") or not self.limits("el"):
            return "i limiti di EMELab e del Controller non hanno una zona in comune"
        return None

    def confirm_limits(self, az: tuple[float, float], el: tuple[float, float]):
        """The user's limits: kept by EMELab and, where the controller has others, written there too (backup, write,
        read back), so that both barriers stop the dish at the same place. Nothing moves."""
        c = self.controller_limits()
        if not c["az"] or not c["el"]:
            raise DishError("limiti non letti dal Controller")
        for ax, v in (("az", az), ("el", el)):
            if not (math.isfinite(v[0]) and math.isfinite(v[1]) and v[1] - v[0] > 2 * MARGIN):
                raise DishError("il limite minimo deve essere più basso del massimo")
            if v[0] < -360 or v[1] > 720:
                raise DishError(f"valore non valido: {ax.upper()}")
        if el[1] > EL_TOP + 0.01:
            raise DishError(f"l'elevazione si ferma a {EL_TOP:g}° al massimo")
        if self.motion:
            raise DishError("ferma prima la parabola")
        self.armed = False
        for ax, v in (("az", az), ("el", el)):
            new = {k: float(x) for k, x, now in (("PositionMin", v[0], c[ax][0]), ("PositionMax", v[1], c[ax][1])) if abs(x - now) > 0.01}
            if new and self.write_params(ax, new)["bad"]:
                raise DishError(f"il Controller non ha accettato i limiti {ax.upper()}")
        c = self.controller_limits()
        openems_local.save_settings(dish_limits={"az": list(az), "el": list(el), "seen": {k: list(v) for k, v in c.items()}})
        self.log("limiti confermati", f"AZ {az[0]:g}…{az[1]:g} EL {el[0]:g}…{el[1]:g}")

    # ------------------------------------------------------------ enabling
    def arm(self):
        """The user gives EMELab the control of the motors. Nothing moves."""
        with self._lk:
            if self.bus is None or not self.connected or time.monotonic() - self._t_read > LOST_S:
                raise DishError("Controller non collegato")
            why = self.limits_problem()
            if why:
                raise DishError(why)
            if len(self.coils) > bus.COIL_STOW and self.coils[bus.COIL_STOW]:
                raise DishError("ingresso di emergenza (stow) attivo sul Controller")
            if any(self.coils[1:3]) or self._stopping or self._owed or time.monotonic() < self._settle:
                raise DishError("la parabola non è ancora ferma: riprova fra qualche secondo")
            self.armed, self.message = True, ""
        self.log("motori abilitati")

    # ------------------------------------------------------------ movement
    def _check(self, az: float | None, el: float | None):
        if self.bus is None or not self.connected or time.monotonic() - self._t_read > LOST_S:
            raise DishError("Controller non collegato")
        if not self.armed:
            raise DishError("motori bloccati: accendi «Abilita i motori»")
        if len(self.coils) > bus.COIL_STOW and self.coils[bus.COIL_STOW]:
            raise DishError("ingresso di emergenza (stow) attivo sul Controller")
        why = self.limits_problem()
        if why:
            raise DishError(why)
        for ax, v in (("az", az), ("el", el)):
            lo, hi = self.limits(ax)
            if v is not None and not (math.isfinite(v) and lo + MARGIN <= v <= hi - MARGIN):
                raise DishError(f"{ax.upper()} {v:.2f}° fuori dai limiti {lo:g}°…{hi:g}° (margine {MARGIN:g}°)")

    def _begin(self, kind, key, cmd, target=None):
        now = time.monotonic()
        self.message = ""
        self.motion = {"kind": kind, "key": key, "cmd": cmd, "target": target, "best": {}, "t": {}, "t0": now}
        self._skew = self._no_page = None
        for ax in ("az", "el"):
            if cmd.get(ax) is not None:
                self._rest.pop(ax, None)
        _flag("moving").touch()

    @staticmethod
    def _again(fn, for_s: float = 0.0):
        """A request whose answer is lost on the cable is made again, at least TRIES times and for_s seconds: they all give
        the same result when made twice (absolute values). A refusal of the controller is an answer."""
        n, end = 0, time.monotonic() + for_s
        while True:
            try:
                return fn()
            except bus.Refused:
                raise
            except bus.BusError as e:
                connlog.lost(e)      # in memory: no waiting here
                n += 1
                if n >= TRIES and time.monotonic() >= end:
                    raise
                time.sleep(0.02)

    def _write(self, cmd: dict):
        """Positions to the axes; inside the lock, so nothing can be sent after a STOP. The only place that moves the dish."""
        for ax, unit in AXES:
            if cmd.get(ax) is not None:
                lim = self.limits(ax)
                if not self.armed or not lim or not lim[0] <= cmd[ax] <= lim[1]:
                    raise bus.Refused("comando bloccato dalle protezioni")
                self.bus.write_value(unit, "Position", cmd[ax])

    def track(self, key: str, station: dict, radec=None):
        with self._lk:
            if key not in TARGETS:
                raise DishError("bersaglio sconosciuto")
            if not station or station.get("lat") is None or station.get("lon") is None:
                raise DishError("inserisci la posizione nella scheda Stazione")
            t = target_azel(key, self._clock(), station, radec)
            if t[1] <= 0:
                raise DishError("il bersaglio è sotto l'orizzonte")
            cmd = {"az": t[0] + self.off["az"], "el": t[1] + self.off["el"]}
            self._check(cmd["az"], cmd["el"])
            self.target_key, self.station, self.radec = key, dict(station), radec
            self._begin("track", key, cmd)
            self._send_first(cmd)
        self.log("tracking", TARGETS[key])

    def goto(self, az: float | None = None, el: float | None = None, why: str = "AZ/EL"):
        with self._lk:
            self._check(az, el)
            cur = self.last or {}
            cmd = {"az": az, "el": el}
            self._begin("goto", "point", cmd, (cur["dish_az"] if az is None else az, cur["dish_el"] if el is None else el))
            self._send_first(cmd)
        self.log("vai a", why + "".join(f" {a.upper()} {v:.3f}°" for a, v in cmd.items() if v is not None))

    def _send_first(self, cmd):
        try:
            self._again(lambda: self._write(cmd))             # each time through the protections: after a STOP nothing goes
        except bus.BusError as e:
            self.stop("comando non arrivato: " + str(e))
            raise DishError("comando non arrivato: " + str(e)) from e
        self._publish()

    def jog(self, axis: str, step: float):
        """A step by hand: of the axis when still, of the offset while tracking."""
        with self._lk:
            if self.motion and self.motion["kind"] == "track":
                self.add_offset(**{axis: step})
                return
            if not self.last:
                raise DishError("Controller non collegato")
            v = self.last["dish_" + axis] + step
            self.goto(**{axis: v}, why="a mano")

    def park(self, name: str = "Parking"):
        v = {}
        for ax, _ in AXES:
            p = self.params[ax]
            if not p:
                raise DishError("Controller non collegato")
            if name == "PositionStow" and p[name] == -1:      # −1 = no stow position for this axis
                continue
            v[ax] = p[name]
        if not v:
            raise DishError("nessuna posizione impostata")
        self.goto(**v, why="parcheggio" if name == "Parking" else "posizione di vento")

    def set_offset(self, az: float | None = None, el: float | None = None):
        with self._lk:
            new = {"az": self.off["az"] if az is None else float(az), "el": self.off["el"] if el is None else float(el)}
            if any(not math.isfinite(v) or abs(v) > OFFSET_MAX for v in new.values()):
                raise DishError(f"offset oltre ±{OFFSET_MAX:g}°")
            m = self.motion
            if m and m["kind"] == "track":
                t = target_azel(m["key"], self._clock(), self.station, self.radec)
                cmd = {"az": t[0] + new["az"], "el": t[1] + new["el"]}
                self._check(cmd["az"], cmd["el"])
                old, self.off = self.off, new
                m.update(cmd=cmd, best={}, t={}, errs=[])
                try:
                    self._send_first(cmd)
                except DishError:                             # a STOP in this very instant: the dish did not get it
                    self.off = old
                    raise
            else:
                self.off = new
                if self.params["az"] and self.last:
                    self._publish()
        openems_local.save_settings(dish_off_az=round(new["az"], 4), dish_off_el=round(new["el"], 4))
        self.log("offset", f"AZ {new['az']:+z.3f}° EL {new['el']:+z.3f}°")

    def take_back(self, az: float, el: float):
        """After a STOP: a temporary offset (map or cross of the noise) leaves the books. Moves nothing: with a tracking
        already restarted by Ivan the offset stays as it is."""
        with self._lk:
            if self.motion is None:
                self.set_offset(self.off["az"] + az, self.off["el"] + el)

    def add_offset(self, az: float = 0.0, el: float = 0.0):
        self.set_offset(self.off["az"] + az, self.off["el"] + el)

    def stop(self, why: str = "STOP", own: bool = False) -> bool:
        """Stops both axes and takes the control away: nothing is sent any more until arm(). True when the controller has
        confirmed the order. own = the first step of Apply offset, which goes on after it: not counted, so that a STOP of
        the user pressed in the same moment is never taken for this one."""
        self._stopping.append(own)                            # first of all: whoever looks from now on sees a stop at work
        try:
            return self._stop(why, own)
        finally:
            self._stopping.pop()

    def _stop(self, why: str, own: bool) -> bool:
        moving = self.motion is not None
        if not own:
            self._stops += 1
        self.message = why
        self.armed = False                                    # before anything else: writes still to come are refused
        self.motion = None
        for f in ON_STOP:
            f()
        first = self._order_stop()                            # at once, without waiting for whoever holds the lock
        with self._lk:
            self.armed = False                                # again: whoever held the lock may have been enabling them
            self.motion = None
            self.message = why
        ok = self._order_stop() or first                      # again: a position already on its way may have come after
        self.log("STOP" if ok else "STOP senza conferma", why + (self._where() if moving else ""))
        if moving:
            self._log_rest = time.monotonic() + 3.0           # and where the dish really came to rest
        if self.last and self.params["az"]:
            with self._lk:
                self._publish()
        return ok

    def _where(self) -> str:
        p = [(self.params[ax] or {}).get("Position") for ax, _ in AXES]
        return "" if None in p else f" · AZ {p[0]:.3f}° EL {p[1]:.3f}°"

    def _order_stop(self) -> bool:
        b, ok = self.bus, False
        if b is not None:
            b.urgent.set()
            try:
                for _ in range(4):
                    try:
                        b.write_coil(bus.COIL_STOP, True)
                        ok = True
                        break
                    except (bus.BusError, OSError):
                        time.sleep(0.02)
            finally:
                b.urgent.clear()
        self._owed = b is not None and not ok
        self._rest, self._hold_stop = {}, True
        self._settle = time.monotonic() + SETTLE_S
        if ok:
            openems_local.remove(_flag("moving"))
        return ok

    def _watch_pc(self, now: float):
        """Clock steps, rounds of control that last too long and an EMELab without pages, while something moves."""
        old_t, self._t_loop = self._t_loop or now, now
        total = getattr(self.bus, "spent", 0.0)
        spent, self._spent = total - self._spent, total
        skew = self._clock().timestamp() - now
        old, self._skew = self._skew, skew
        if _flag("close").exists():
            if self.motion:
                self.stop("EMELab si chiude")
            openems_local.remove(_flag("close"))
        m = self.motion
        if not m:
            return
        late = now - old_t > LOST_S + 1
        if self.has_track:
            why = "il PC è rimasto fermo" if late else ""
        else:                                                 # older firmwares answer slowly: whose fault it was, and only
            gap = now - max(old_t, m["t0"])                   # the time in which nobody watched the moving dish
            slow = spent > gap / 2
            why = "" if gap <= LOST_S + 1 else "il Controller non risponde in tempo" if slow else "EMELab è rimasto fermo oltre 3 secondi"
            if why:
                self.log("controllo in ritardo", f"{gap:.1f} s, attesa del Controller {spent:.1f} s")
                connlog.dish_late(slow)
        if why:
            self.stop(why)
        elif old is not None and abs(skew - old) > CLOCK_S:
            self.stop("l'orologio del PC è saltato")
        elif self.pages() == 0:
            self._no_page = self._no_page or now
            if now - self._no_page > NO_PAGE_S:
                self.stop("nessuna pagina di EMELab aperta")
        else:
            self._no_page = None

    def _watch_rest(self):
        """Axes that nobody asked to move must stay where they are."""
        now, why, again = time.monotonic(), None, False
        with self._lk:
            m = self.motion
            for ax, _ in AXES:
                if m and m["cmd"].get(ax) is not None:
                    continue
                v = self.params[ax]["Position"]
                if now < self._settle:
                    prev = self._rest.get("~" + ax)
                    self._rest["~" + ax] = v
                    if self._hold_stop and prev is not None and abs(v - prev) > 0.05 and now > self._settle - SETTLE_S + 0.8:
                        again = True
                    continue
                r0 = self._rest.setdefault(ax, v)
                if abs((v - r0 + 180) % 360 - 180) > REST_DEG:
                    why = f"asse {ax.upper()}: si muove senza comando"
        if why:
            self.stop(why)
        elif again:                                           # still turning after the STOP
            self._order_stop()
            self.message = "la parabola gira ancora dopo lo STOP: togli corrente ai motori"

    def _supervise(self):
        with self._lk:
            m = self.motion
            if not m:
                return
            now, why = time.monotonic(), None
            if len(self.coils) > bus.COIL_STOW and self.coils[bus.COIL_STOW]:
                why = "ingresso di emergenza (stow) attivo sul Controller"
            why = self.limits_problem() or why
            for ax, _ in AXES:
                p, goal = self.params[ax], m["cmd"].get(ax)
                if goal is None:
                    continue
                lim = self.limits(ax)
                if lim:                                       # outside is allowed only while coming back in
                    out = max(lim[0] - p["Position"], p["Position"] - lim[1], 0.0)
                    if out > m.setdefault("out", {}).setdefault(ax, out) + 0.05:
                        why = f"asse {ax.upper()}: posizione fuori dai limiti"
                fault = (p.get("AxisState", 0) >> 8) & 0xFF
                if fault and now - m["t0"] > 1.0:
                    why = f"asse {ax.upper()}: " + FAULTS.get(fault, str(fault))
                err = abs(goal - p["Position"])
                best = m["best"].get(ax)
                if best is None or err <= max(REACHED_DEG, 2 * abs(p["Precision"])):
                    m["best"][ax], m["t"][ax] = err, now
                elif err <= best - STALL_STEP:
                    m["best"][ax], m["t"][ax] = err, now
                elif err > best + RUNAWAY_DEG:
                    why = f"asse {ax.upper()}: si allontana dal bersaglio"
                elif now - m["t"][ax] > (STALL_ON_S if self.coils[unit_coil(ax)] else STALL_S):
                    why = f"asse {ax.upper()}: il motore è comandato ma l'encoder non cambia"
        if why:
            self.stop(why)
            return
        if m["kind"] == "goto" and now - m["t0"] > 1.0 and not any(self.coils[1:3]) and all(
                g is None or abs(g - self.params[a]["Position"]) <= max(0.02, 2 * abs(self.params[a]["Precision"]))
                for a, g in m["cmd"].items()):
            with self._lk:
                if self.motion is m:
                    self.motion, self.message = None, "arrivata"
                    self._rest, self._hold_stop, self._settle = {}, False, now + SETTLE_S
                    openems_local.remove(_flag("moving"))
                    self._publish()

    def _trim(self, m) -> dict:
        """The axes follow a moving target a little behind (0.02° in azimuth on Ivan's dish, 22/12/2026): a steady error
        is added to the command, slowly and never more than TRIM_MAX. Errors that change (a step, a gust) are not touched."""
        tr = m.setdefault("trim", {"az": 0.0, "el": 0.0})
        h = m.setdefault("errs", [])
        if len(h) and h[-1][0] - h[0][0] >= TRIM_S:
            for i, ax in ((1, "az"), (2, "el")):
                v = sorted(x[i] for x in h)
                mid = v[len(v) // 2]
                if v[-1] - v[0] < TRIM_STEADY and abs(mid) > TRIM_MIN:
                    tr[ax] = max(-TRIM_MAX, min(TRIM_MAX, tr[ax] + 0.7 * mid))
            h.clear()
        return tr

    def _drive(self):
        with self._lk:
            m = self.motion
            if not m or m["kind"] != "track" or not self.armed:       # a STOP in progress
                return
            why = None
            t = target_azel(m["key"], self._clock(), self.station, self.radec)
            trim = self._trim(m)
            cmd = {"az": t[0] + self.off["az"] + trim["az"], "el": t[1] + self.off["el"] + trim["el"]}
            if t[1] <= 0:
                why = "il bersaglio è tramontato"
            else:
                try:
                    self._check(cmd["az"], cmd["el"])
                except DishError as e:
                    why = str(e)
            if not self.armed:                                # stopped while this step was being worked out: nothing to send,
                return                                        # and no second stop, which Apply offset takes for the user's
            if why is None:
                m["cmd"] = cmd
                try:
                    self._write(cmd)
                except bus.BusError:
                    if self.armed:
                        raise                                 # a real fault of the link
        if why:
            self.stop(why)

    # ------------------------------------------------------------ parameters
    def snapshot(self) -> dict:
        """All the writable parameters, to keep or compare."""
        out = {"utc": self._clock().isoformat(timespec="seconds"), "firmware": self.firmware}
        for ax, _ in AXES:
            p = self.params[ax]
            if not p:
                raise DishError("Controller non collegato")
            out[ax] = {k: v for k, v in p.items() if bus.ALL_REGS[k][2]}
        return out

    def save_copy(self) -> str:
        d = openems_local.config_dir() / "dish"
        d.mkdir(exist_ok=True)
        s = self.snapshot()
        p = d / f"controller-{self._clock():%Y%m%d-%H%M%S}.json"
        p.write_text(json.dumps(s, indent=1), encoding="utf-8")
        return str(p)

    def write_params(self, axis: str, values: dict) -> dict:
        """Saves a copy, writes each value and reads all back. Returns {"copy", "written": {...}, "bad": {...}}."""
        unit = dict(AXES)[axis]
        with self._lk:
            if self.motion or any(self.coils[1:3]):
                raise DishError("ferma prima la parabola: i parametri si scrivono ad assi fermi")
            if not self.connected or not self.params[axis]:
                raise DishError("Controller non collegato")
            check_params(axis, {**self.params[axis], **values})
            for k in values:
                if k not in bus.ALL_REGS or not bus.ALL_REGS[k][2] or k not in self.params[axis]:
                    raise DishError(f"parametro non scrivibile: {k}")
            self._rest, self._settle, self._hold_stop = {}, time.monotonic() + SETTLE_S, False
            self.armed = False                                # new limits or zero: enable the motors again by hand
            copy, old_zero = self.save_copy(), self.params[axis]["OffSet"]
            bad = {}
            try:
                for k, v in values.items():
                    self._again(lambda k=k, v=v: self.bus.write_value(unit, k, v))
                self._written += 1
                time.sleep(0.05)
                self._again(lambda: self._read(whole=True), 2 * LOST_S)           # what was written must be known: else the offset would count twice
            except bus.BusError as e:
                raise DishError(f"scrittura interrotta: {e}. Copia dei valori di prima: {copy}") from e
            for k, v in values.items():
                got = self.params[axis][k]
                if abs(float(got) - float(v)) > (1e-3 if bus.ALL_REGS[k][1] == "f" else 0):
                    bad[k] = got
        o = self.own_limits()
        if o and (abs(values.get("OffSet", old_zero) - old_zero) > 0.5 or set(values) & ENCODER_KEYS):
            openems_local.save_settings(dish_limits={**o, "seen": None})      # degrees mean another place now: confirm again
        self.log("parametri " + axis.upper(), ", ".join(f"{k}={v:g}" for k, v in values.items()))
        return {"copy": copy, "written": values, "bad": bad}

    # ------------------------------------------------------------ the offset becomes the zero of the encoders
    def apply_offset(self):
        """Ivan's press: the pointing offset goes into the zero of the encoders and EMELab's offset returns to 0. The dish
        does not move: it is stopped first, because the controller holds its goal in degrees of the old zero; a tracking
        that was on starts again from there. Works on its own, so the page and the STOP stay free."""
        mine = self._stops            # one more STOP from this press on, whoever gives it: give up. Read before the check below
        with self._lk:
            if self.applying:
                raise DishError("sto già applicando l'offset")
            if self.bus is None or not self.connected or not self.params["az"]:
                raise DishError("Controller non collegato")
            if self.motion and self.motion["kind"] != "track":
                raise DishError("ferma prima la parabola")
            # the two presses close together, STOP handled first or still at work: STOP wins
            if self._stopping or self._owed or time.monotonic() < self._settle:
                raise DishError("la parabola non è ancora ferma: riprova fra qualche secondo")
            off = {ax: v for ax, v in self.off.items() if abs(v) > 5e-4}
            if not off:
                raise DishError("l'offset è già zero")
            for ax, v in off.items():
                p = self.params[ax]
                new, (lo, hi) = p["Position"] - v, self.limits(ax) or (math.inf, -math.inf)
                if not lo + MARGIN <= new <= hi - MARGIN:
                    raise DishError(f"offset non applicato: {ax.upper()} diventerebbe {new:.2f}°, fuori dai limiti")
            again = self.motion and (self.motion["key"], dict(self.station), self.radec)
            self.applying, self.applied = "fermo la parabola", ""
        threading.Thread(target=self._apply, args=(off, again, mine), name="DishApplyOffset", daemon=True).start()

    def _apply(self, off: dict, again, mine: int):
        done = []

        def go_on():
            if self._stops != mine:
                raise DishError("fermato dallo STOP")
        try:
            go_on()
            self.stop("applico l'offset", own=True)
            self._wait_still(go_on)
            for ax, v in off.items():
                go_on()
                self.applying = "scrivo lo zero"
                p = self.params[ax]
                zero, was = p["OffSet"], p["Position"]
                with self._lk:
                    go_on()
                    r = self.write_params(ax, {"OffSet": round(zero - v, 4)})
                    now = self.params[ax]["Position"]
                    if r["bad"]:
                        raise DishError(f"il Controller non ha accettato l'offset {ax.upper()}")
                    if abs((now - was + v + 180) % 360 - 180) > 0.05:
                        self._again(lambda: self.bus.write_value(dict(AXES)[ax], "OffSet", zero))
                        self._written += 1
                        raise DishError(f"rimesso lo zero di prima, la lettura non torna: {ax.upper()}")
                    self.set_offset(**{ax: 0.0})
                done.append(f"{ax.upper()} {was:.3f}° → {now:.3f}°")
            self.message = "offset applicato"
            self.applied = "offset applicato"
            self.log("offset applicato", ", ".join(done))
            if again:
                self.applying = "riprendo il tracking"
                self._wait_still(go_on)
                with self._lk:
                    go_on()
                    self.arm()
                    go_on()
                    self.track(*again)
        except (DishError, bus.BusError, OSError) as e:
            self.armed = False
            self.message = (f"offset applicato ({', '.join(done)})" if done else "offset non applicato") + f": {e}"
            self.log("offset", self.message)
        finally:
            self.applying = ""

    def _wait_still(self, go_on, wait_s: float = 12.0):
        """Until both axes stand still and the pause after a STOP is over."""
        end, ref, t0 = time.monotonic() + wait_s, None, 0.0
        while time.monotonic() < end:
            go_on()
            p = tuple(self.params[ax]["Position"] for ax, _ in AXES)
            now = time.monotonic()
            if ref is None or max(abs(a - b) for a, b in zip(p, ref)) > 0.01 or any(self.coils[1:3]) or not self.connected:
                ref, t0 = p, now
            elif now - t0 > 1.0 and now > self._settle and self._t_read > t0:
                return
            time.sleep(0.05)
        raise DishError("la parabola non sta ferma")

    def log(self, what: str, detail: str = ""):
        t = self._clock()
        self.events.append((t, what, detail))
        try:
            with (openems_local.config_dir() / "dish_log.csv").open("a", encoding="utf-8") as f:
                f.write(f"{t:%Y-%m-%d %H:%M:%S};{what};{detail}\n")
        except OSError:
            pass


def unit_coil(ax: str) -> int:
    return bus.COIL_AZ_MOVING if ax == "az" else bus.COIL_EL_MOVING


def _flag(name: str):
    """Small files shared with the desktop window: «moving» while EMELab moves the dish, «close» asks for a STOP."""
    return openems_local.config_dir() / f"dish_{name}.flag"


def _open_pages() -> int | None:
    """EMELab pages connected now; None when it cannot be known (tests, scripts)."""
    try:
        from streamlit import runtime
        return runtime.get_instance()._session_mgr.num_active_sessions() if runtime.exists() else None
    except Exception:
        return None


def request_close(timeout: float = 3.0) -> bool:
    """For the desktop window, a separate process that ends EMELab at once: asks for a STOP first, if something moves."""
    if not _flag("moving").exists():
        return True
    _flag("close").touch()
    t0 = time.monotonic()
    while _flag("moving").exists() and time.monotonic() - t0 < timeout:
        time.sleep(0.05)
    return not _flag("moving").exists()


def check_params(axis: str, p: dict):
    """Refuses values that would leave the axis without protection or without a position."""
    if not valid_limits(p):
        raise DishError("il limite minimo deve essere più basso del massimo")
    for k in ("PositionMin", "PositionMax", "Parking", "OffSet", "Precision", "FastSpeed"):
        if k in p and not math.isfinite(float(p[k])):
            raise DishError(f"valore non valido: {k}")
    if not p["PositionMin"] <= p["Parking"] <= p["PositionMax"]:
        raise DishError("il parcheggio è fuori dai limiti")
    if p["PositionStow"] != -1 and not p["PositionMin"] <= p["PositionStow"] <= p["PositionMax"]:
        raise DishError("la posizione di vento è fuori dai limiti")
    if not 0 < p["Precision"] <= 1:
        raise DishError("la precisione deve stare fra 0 e 1°")
    if not 0 <= p["PWMlowSpeed"] <= p["PWMHighSpeed"] <= 65535:
        raise DishError("PWM lento e veloce: 0 ≤ lento ≤ veloce ≤ 65535")
    if not 1 <= p["EncoderBits"] <= 32:
        raise DishError("i bit dell'encoder vanno da 1 a 32")
    if p["EncoderType"] not in (AZ_TYPES if axis == "az" else EL_TYPES):
        raise DishError("tipo di encoder sconosciuto per questo asse")
    if p["EncoderType"] in (5, 109) and p.get("EncoderDiv", 1) == 0:
        raise DishError("il divisore dell'encoder non può essere zero")


def new_zero(offset: float, reading: float, true_angle: float) -> float:
    """Controller offset that makes the present reading equal to the true angle."""
    return offset + (true_angle - reading + 180) % 360 - 180


def driverdish_config(app_xml: str = "", driver_xml: str = "") -> dict:
    """Port, speed and pointing offsets from DriverDish's setting files (read only, to start from them)."""
    import xml.etree.ElementTree as ET
    out = {}
    for text, names in ((driver_xml, {"comPort": "port", "comPortBaudrate": "baud"}),
                        (app_xml, {"AzimuthOffsetLocal": "off_az", "AltitudeOffsetLocal": "off_el"})):
        if not text.strip():
            continue
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise DishError("file di DriverDish non riconosciuto")
        try:
            root = ET.fromstring(text.lstrip("\ufeff"))
        except ET.ParseError as e:
            raise DishError("file di DriverDish non riconosciuto") from e
        for a, b in names.items():
            v = (root.findtext(a) or "").strip()
            if v:
                out[b] = v if b == "port" else int(v) if b == "baud" else float(v.replace(",", "."))
    return out


def _busy(e: Exception) -> bool:
    low = str(e).lower()
    return isinstance(e, PermissionError) or "access" in low and "denied" in low or "permission" in low or "negato" in low


def _open_error(e: Exception, name: str) -> str:
    t = str(e)
    low = t.lower()
    if isinstance(e, ImportError):
        return "manca pyserial"
    if _busy(e):
        who = comports.running_programs()                      # not EMELab: its other tabs have let go of the port
        if who:
            return f"{name} è occupata da un altro programma. Aperti adesso: {', '.join(who)}"
        return f"{name} è occupata da un altro programma o da una seconda finestra di EMELab"
    if "could not open" in low or "filenotfound" in low:
        return f"{name} non trovata: controlla il cavo e la porta"
    return f"{name}: {t}"


# ------------------------------------------------------------------ the one controller of this PC
_one: DishControl | None = None
_one_lock = threading.Lock()


def get() -> DishControl:
    global _one
    with _one_lock:
        if _one is None:
            _one = DishControl()
        return _one


def linked() -> bool:
    """True while EMELab holds the link with the controller: the other tabs read the dish then."""
    return _one is not None and _one.open


_quick: tuple[int, str] | None = None


def quick_stop() -> tuple[int, str]:
    """(port, path) of a tiny listener on this PC only: the STOP button of the page calls it when it is pressed, so the
    stop does not wait for the page to be redrawn. It can do nothing else."""
    global _quick
    with _one_lock:
        if _quick is None:
            import http.server
            import secrets
            path = "/stop/" + secrets.token_urlsafe(16)

            class H(http.server.BaseHTTPRequestHandler):
                def do_POST(self):
                    ok = self.path == path
                    if ok and _one is not None:
                        _one.stop("STOP")
                    self.send_response(204 if ok else 404)
                    self.end_headers()

                def log_message(self, *a):
                    pass
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, name="DishStop", daemon=True).start()
            _quick = (srv.server_address[1], path)
        return _quick


@atexit.register
def shutdown():
    """EMELab closing: a dish that is moving is stopped."""
    if _one is not None and _one.bus is not None:
        _one.disconnect()
