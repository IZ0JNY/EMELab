# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🎯 Moon recentring from Moon noise (asked by Ivan IZ0JNY, 10-12-2026: «solo SDR», no camera).

A small cross around the Moon, measured with the ☀️ Sun/Moon Noise radiometer (RSP1A on the 144 MHz IF):
centre → +AZ → centre → −AZ → centre → +EL → centre → −EL → centre. The dish is moved ONLY through EMELab's own
offsets (ao/eo, emelab/rotor.py, with all its limits) and always comes back to where it started. Each side point is
compared with the mean of the two centre readings around it, so a slow gain drift cancels. A Gaussian through
−d, 0, +d (on the Moon-noise excess, with the band's Y) gives where the Moon noise is highest = where the Moon is; that is the proposed correction, which Ivan
sends himself with «Applica la correzione» (manual rule, see rotor.py).

The cross is made in dish-axis degrees: the azimuth step is the sky step divided by cos(elevation), so the result
is already an azimuth-axis offset and needs no conversion.

DropWatch: after a cross the centred Moon-noise level is the reference; while receiving, EMELab compares each
RX window with it and says when a new cross is due (level down by more than drop_for_echo_loss() for DROP_WINDOWS windows in a
row, or EVERY_S since the last cross)."""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from emelab import dish, i18n, rotor

def _t(tpl: str, **kw) -> str:
    """Message for the interface in the language in use (the template is in the i18n catalogue)."""
    return i18n.tr(tpl).format(**kw)


STEP_OF_WIDTH = 0.3             # sky step of the cross as a fraction of the Moon-noise response width
STEP_MIN_DEG, STEP_MAX_DEG = 0.02, 0.25
SETTLE_S = 0.5                  # wait after the rotor has stopped before integrating (Ivan: the dish is fast)
SLEW_DEG_S = 0.4                # Ivan: about 2–3 s for 1° (10/12/2026)
MOVE_START_S = 0.5              # start/stop of each step, plus the «moving» question
MOVE_S = None                   # measured time per step (saved after every run) replaces the model when known
DWELL_S = 4.0                   # integration on each point
MOVE_TIMEOUT_S = 20.0
# Ivan's measured Moon noise (10/12/2026): 2.3–2.5 dB at 10 and 24 GHz, 1 dB at 47 GHz
MOON_Y_DB = {10: 2.4, 24: 2.4, 47: 1.0}
MOON_DIAM_DEG = 0.52
ECHO_LOSS_DB = 1.0              # a new cross is asked when the pointing error costs about this much on the echo
DROP_MIN_DB = 0.05
DROP_WINDOWS = 2                # … for this many RX windows in a row
EVERY_S = 600.0                 # and a cross every 10 minutes anyway (Ivan, 10/12)

# (name, az sign, el sign); every side point is followed by a return to the centre
PLAN = [("C0", 0, 0), ("AZ+", 1, 0), ("C1", 0, 0), ("AZ−", -1, 0), ("C2", 0, 0),
        ("EL+", 0, 1), ("C3", 0, 0), ("EL−", 0, -1), ("C4", 0, 0)]


def width_deg(hpbw_deg: float) -> float:
    """Width of the Moon-noise response (the beam convolved with the Moon disc), as a Gaussian."""
    return math.hypot(float(hpbw_deg), 0.8 * MOON_DIAM_DEG)


def step_deg(hpbw_deg: float) -> float:
    """Sky step of the cross: STEP_OF_WIDTH of the Moon-noise response, within STEP_MIN_DEG … STEP_MAX_DEG, to
    0.005°. The response is wide because the Moon is (≈0.52°), so at 47 GHz the step is larger than the beam/5:
    the cross is a dedicated moment, what counts is a clear drop on the side points.
    Ivan's 2.4 m: ≈0.29° at 10GHz, ≈0.17° at 24GHz, ≈0.14° at 47GHz."""
    d = max(STEP_MIN_DEG, min(STEP_MAX_DEG, STEP_OF_WIDTH * width_deg(hpbw_deg)))
    return round(round(d / 0.005) * 0.005, 3)


def az_step(d_sky: float, el_deg: float) -> float:
    return round(rotor.az_axis_from_sky(d_sky, el_deg), 3)


def excess(rel_db: float, y_db: float) -> float:
    """Moon-noise excess of a point relative to the centre (centre = 1), from its total power in dB relative to
    the centre and the Moon noise Y of the band (cold sky = centre − Y)."""
    yl = 10 ** (y_db / 10)
    return (10 ** (rel_db / 10) * yl - 1) / (yl - 1)


def peak(y_minus: float, y_plus: float, sem: float, d: float, y_db: float) -> dict:
    """y_db: source noise measured at the centre of the cross (see analyse, which refines it)."""
    return _peak(y_minus, y_plus, sem, d, y_db)


def _peak(y_minus: float, y_plus: float, sem: float, d: float, y_db: float) -> dict:
    """Where the Moon noise is highest along one arm. y_minus / y_plus are the side readings in dB relative to the
    centre (both negative when the Moon is near the centre); sem is the standard error of one difference.
    Three-point Gaussian fit on the Moon-noise excess (exact for a Gaussian response).
    Returns {"x", "ok", "why", "curv"}: x in the same units as d (+ = towards the + side)."""
    curv = -(y_plus + y_minus)                       # how much both sides are below the centre (dB)
    noise = 3.0 * math.sqrt(2.0) * max(sem, 1e-4)
    if curv <= noise and abs(y_plus - y_minus) > 2 * noise:     # one side higher than the centre: Moon beyond it
        return {"x": math.copysign(1.5 * d, y_plus - y_minus), "ok": False, "curv": curv,
                "why": "la sorgente è fuori dalla croce: applica questa correzione e ripeti la croce"}
    if curv <= noise:
        return {"x": 0.0, "ok": False, "curv": curv,
                "why": "i due lati non sono più bassi del centro: rumore lunare non visibile o croce troppo piccola"}
    em, ep = excess(y_minus, y_db), excess(y_plus, y_db)
    if em <= 0.02 or ep <= 0.02:
        x = math.copysign(1.5 * d, y_plus - y_minus)
        return {"x": x, "ok": False, "curv": curv,
                "why": "la sorgente è fuori dalla croce: applica questa correzione e ripeti la croce"}
    lm, lp = math.log(em), math.log(ep)
    den = -(lm + lp)                                 # 2·ln(centre=1) − ln(+) − ln(−)
    x = d * (lp - lm) / (2.0 * den) if den > 1e-9 else 0.0
    if abs(x) > 1.5 * d:
        return {"x": math.copysign(1.5 * d, x), "ok": False, "curv": curv,
                "why": "la sorgente è fuori dalla croce: applica questa correzione e ripeti la croce"}
    return {"x": x, "ok": True, "curv": curv, "why": ""}


def analyse(points: dict[str, dict], d_az: float, d_el: float, y_db: float, w_deg: float | None = None,
            az_scale: float = 1.0) -> dict:
    """points: name → {"db", "sem"} for every name of PLAN; w_deg the response width (width_deg), az_scale
    = cos(elevation) to turn azimuth-axis degrees into sky degrees. Each side point is compared with the mean of the two
    centre readings around it. Returns the proposed offset changes (axis degrees) and the centred reference."""
    def rel(side, before, after):
        c = (points[before]["db"] + points[after]["db"]) / 2.0
        return points[side]["db"] - c
    sems = [p.get("sem") or 0.0 for p in points.values()]
    sem = math.sqrt(sum(s * s for s in sems) / len(sems)) * math.sqrt(1.5)   # side − mean of 2 centres
    # y_db is the source noise with the beam ON the source; the centre of the cross is off by (x_az, x_el), so its
    # own noise is lower: refine it from the estimate (a few rounds are enough)
    yc = y_db
    for _ in range(4):
        az = _peak(rel("AZ−", "C1", "C2"), rel("AZ+", "C0", "C1"), sem, d_az, yc)
        el = _peak(rel("EL−", "C3", "C4"), rel("EL+", "C2", "C3"), sem, d_el, yc)
        if w_deg is None:
            break
        r2 = (az["x"] * az_scale) ** 2 + el["x"] ** 2
        kept = math.exp(-4 * math.log(2) * r2 / w_deg ** 2)
        yc = 10 * math.log10(1 + (10 ** (y_db / 10) - 1) * kept)
    centres = [points[k]["db"] for k in ("C0", "C1", "C2", "C3", "C4")]
    drift = centres[-1] - centres[0]
    return {"az": round(az["x"], 3), "el": round(el["x"], 3), "az_info": az, "el_info": el,
            "ok": az["ok"] and el["ok"], "ref_db": round(sum(centres) / len(centres), 3), "drift_db": round(drift, 3),
            "sem_db": round(sem, 4)}


def moon_y_db(f_ghz: float) -> float:
    """Moon noise of the band (Ivan's measurements; 76/134 GHz until measured: the 47 GHz value)."""
    best = min(MOON_Y_DB, key=lambda b: abs(b - float(f_ghz)))
    return MOON_Y_DB[best]


def dwell_s(y_db: float) -> float:
    """Integration per point: 4 s with ≈2.4 dB of Moon noise, longer when the Moon is weaker (≈8 s at 1 dB)."""
    excess = max(10 ** (y_db / 10) - 1, 0.05)
    return round(min(15.0, max(DWELL_S, DWELL_S * (0.74 / excess) ** 0.5 * 1.4 if excess < 0.5 else DWELL_S)), 1)


def drop_for_echo_loss(hpbw_deg: float, y_db: float = 2.4, echo_loss_db: float = ECHO_LOSS_DB) -> float:
    """Moon-noise drop (dB of total power) when the pointing error costs echo_loss_db on the echo.
    Echo (TX + RX through the same beam): 2 × 12 (θ/HPBW)² dB. Moon noise: the beam convolved with the disc, taken
    as a Gaussian of width W = √(HPBW² + (0.8 · Moon)²). Ivan's 2.4 m with Y = 2.4 dB: ≈0.17 dB at 10GHz,
    ≈0.09 dB at 24GHz."""
    theta = hpbw_deg * math.sqrt(echo_loss_db / 24.0)
    w = width_deg(hpbw_deg)
    excess = 10 ** (y_db / 10) - 1
    kept = math.exp(-4 * math.log(2) * (theta / w) ** 2)
    return max(DROP_MIN_DB, 10 * math.log10((1 + excess) / (1 + excess * kept)))


# --------------------------------------------------------------------------------------------- the cross, running
_ACTIVE: list = []                                   # the job that moves the dish now


def _done(job):
    if job in _ACTIVE:
        _ACTIVE.remove(job)


def steady_offset() -> tuple[float, float]:
    """The offset (AZ, EL) of the dish without the steps of a map, a mesh or a cross at work: they go away at the end.
    It is the one of when the job started; reading «offset now − steps done» caught a step half written.
    The correction of «Applica» stays, so it counts."""
    base = next((j.base for j in list(_ACTIVE) if j.state == "in corso" and j.base), None)
    if base is None:
        off = dish.get().off
        base = off["az"], off["el"]
    return base


def halt_all():
    for j in list(_ACTIVE):
        j.halt()


dish.ON_STOP.append(halt_all)


@dataclass
class Cross:
    """One cross, run in a background thread. get_status() → last dish reading (rotor.apply needs it),
    measure(t0, t1) → {"db", "sem"} of the radiometer readings between t0 and t1, transmitting() → bool."""
    hpbw_deg: float
    get_status: object
    y_db: float
    measure: object
    transmitting: object = lambda: False
    host: str = "127.0.0.1"
    port: int = 9999
    settle_s: float = SETTLE_S
    dwell_s: float | None = None                      # None: from y_db (dwell_s())
    send: object = None                               # tests: replaces the telnet connection
    is_moving: object = None                          # direct «moving» query (fast); None: the 2 s status reader
    sleep: object = time.sleep
    state: str = "pronta"                             # pronta → in corso → fatta | errore | fermata
    step: str = ""
    error: str | None = None
    result: dict | None = None
    points: dict = field(default_factory=dict)
    net: list = field(default_factory=lambda: [0.0, 0.0])
    base: tuple | None = None                         # the offset of the dish when the job started
    started: datetime | None = None
    limit: float = rotor.OFFSET_LIMIT_DEG
    move_times: list = field(default_factory=list)
    halted: bool = False
    _stop: threading.Event = field(default_factory=threading.Event)

    reason = "croce rumore lunare"

    def start(self):
        self.started = datetime.now(timezone.utc)
        off = dish.get().off
        self.base = off["az"], off["el"]
        self.state = "in corso"
        _ACTIVE.append(self)
        threading.Thread(target=self.run, name="MoonCross", daemon=True).start()

    def stop(self):
        self._stop.set()

    def halt(self):
        """The dish was stopped (STOP or a protection): this job is over and moves nothing more, not even back."""
        self.halted = True
        self._stop.set()

    def _pause(self, s: float):
        if self.sleep is time.sleep:
            self._stop.wait(s)                       # a STOP ends the wait at once
        else:
            self.sleep(s)
        if self.halted:
            raise RuntimeError("fermata")

    def _reading(self) -> dict:
        """The status of the dish. One answer of the controller lost on the cable is waited for: when it does not come
        back within dish.LOST_S the dish stops by itself and this job ends there."""
        t0 = time.monotonic()
        while not (st := self.get_status()):
            if time.monotonic() - t0 > MOVE_TIMEOUT_S or self._stop.is_set():
                raise RuntimeError("la parabola non risponde")
            self._pause(0.1)
        return st

    def _back(self):
        """To where the job started; after a STOP only the stored offset goes back, the dish stays where it is."""
        if abs(self.net[0]) <= 1e-6 and abs(self.net[1]) <= 1e-6:
            return
        if self.halted:
            dish.get().take_back(-self.net[0], -self.net[1])
            self.net = [0.0, 0.0]
            return
        self._stop.clear()
        if self.halted:                              # the STOP arrived right now
            return self._back()
        self._move(-self.net[0], -self.net[1])

    def _move(self, daz: float, d_el: float):
        """Send an offset change (in ≤ MAX_STEP_DEG pieces) and wait for the rotor to settle."""
        daz, d_el = round(daz, 3), round(d_el, 3)     # thousandths: keep the books in them
        while abs(daz) > 1e-6 or abs(d_el) > 1e-6:
            a = round(max(-rotor.MAX_STEP_DEG, min(rotor.MAX_STEP_DEG, daz)), 3)
            e = round(max(-rotor.MAX_STEP_DEG, min(rotor.MAX_STEP_DEG, d_el)), 3)
            if self.halted:
                raise RuntimeError("fermata")
            t0 = time.monotonic()
            while True:                               # rotor.preflight: interval, TRACKING ON, not moving
                st = self._reading()
                why = rotor.preflight(st, asked=True)
                if why is None:
                    r = rotor.apply(a, e, st, self.host, self.port, reason=self.reason, send=self.send, limit=self.limit, asked=True)
                    if r["ok"]:
                        break
                    why = r["error"]
                    if why != "Controller non collegato":     # an answer lost in this very instant: nothing was sent, again
                        raise RuntimeError(why)
                elif "attendi" not in why and "muovendo" not in why:
                    raise RuntimeError(why)
                if time.monotonic() - t0 > MOVE_TIMEOUT_S or self._stop.is_set():
                    raise RuntimeError(why)
                self._pause(0.5)
            self.net[0] = round(self.net[0] + a, 3)
            self.net[1] = round(self.net[1] + e, 3)
            daz, d_el = round(daz - a, 3), round(d_el - e, 3)
        self._settle()

    def _settle(self):
        """Wait for the rotator to stop: asking «moving» directly when possible (the status reader is
        only every 2 s), then settle_s more. The time it took is kept to estimate the next durations."""
        t0 = time.monotonic()
        if self.is_moving is not None:
            self._pause(0.3)
            while True:
                try:
                    mv = self.is_moving()
                except OSError:
                    mv = None
                if mv is False:
                    break
                if time.monotonic() - t0 > MOVE_TIMEOUT_S:
                    raise RuntimeError("il rotore non si ferma")
                self._pause(0.3)
        else:
            self._pause(2.2)                           # one period of the status reader, so «moving» is fresh
            while (self.get_status() or {}).get("moving"):
                if time.monotonic() - t0 > MOVE_TIMEOUT_S:
                    raise RuntimeError("il rotore non si ferma")
                self._pause(0.5)
        self.move_times.append(time.monotonic() - t0)
        self._pause(self.settle_s)

    def _integrate(self) -> dict:
        while True:
            while self.transmitting():               # never measure while transmitting
                if self._stop.is_set():
                    raise RuntimeError("fermata")
                self._pause(0.5)
            t0 = datetime.now(timezone.utc)
            self._pause(self.dwell_s if self.dwell_s is not None else dwell_s(self.y_db))
            if self.transmitting():                  # TX started meanwhile: measure this point again
                continue
            m = self.measure(t0, datetime.now(timezone.utc))
            if not m:
                raise RuntimeError("nessuna lettura dal radiometro (☀️ Sun/Moon Noise avviato?)")
            return m

    def run(self):
        here = (0, 0)
        try:
            st0 = self._reading()
            el = float(st0.get("dish_el") or st0.get("target_el") or 0.0)
            d = step_deg(self.hpbw_deg)
            d_az, d_el = az_step(d, el), d
            for name, sa, se in PLAN:
                if self._stop.is_set():
                    raise RuntimeError("fermata")
                self.step = name
                want = (sa, se)
                if want != here:
                    self._move((want[0] - here[0]) * d_az, (want[1] - here[1]) * d_el)
                    here = want
                self.points[name] = self._integrate()
            res = analyse(self.points, d_az, d_el, self.y_db, width_deg(self.hpbw_deg), d / d_az if d_az else 1.0)
            res.update(d_sky=d, d_az=d_az, d_el=d_el, dish_el=el, utc=datetime.now(timezone.utc))
            self.result, end = res, "fatta"
        except Exception as e:                       # noqa: BLE001 - every failure ends with the dish back home
            self.error = str(e)
            end = "fermata" if str(e) == "fermata" else "errore"
        finally:
            self.step = "ritorno al centro"
            try:
                self._back()
            except Exception as e:                   # noqa: BLE001
                self.error = (self.error + " · " if self.error else "") + \
                    _t("ritorno al centro non riuscito ({a}): controlla l'offset", a=e)
                end = "errore"
            if self.halted:
                self.error, end = None, "fermata"
            self.step, self.state = "", end
            _done(self)


RASTER_SPAN_DEG = 2.0          # Ivan (10/12): heat map ±2° in AZ and EL, as dish offsets
RASTER_N = 9                   # 9 × 9 points, 0.5° apart: the Sun/Moon noise is ≈0.5° wide, none can slip through
RASTER_LIMIT_DEG = 2.0         # dish offset allowed during the raster and to go to its peak (Ivan: «puoi fare 2°»)


def raster_dwell_s(y_db: float) -> float:
    """Coarse map: half the integration of the cross (≥2 s): it only has to find the source."""
    return max(2.0, round(dwell_s(y_db) / 2, 1))


def raster_grid(span: float = RASTER_SPAN_DEG, n: int = RASTER_N) -> list[tuple[float, float]]:
    """Sky offsets (az, el) of the raster, row by row in a serpentine (no long jumps back), from the top row."""
    vals = [round(-span + 2 * span * i / (n - 1), 3) for i in range(n)]
    out = []
    for r, el in enumerate(reversed(vals)):
        row = vals if r % 2 == 0 else list(reversed(vals))
        out += [(az, el) for az in row]
    return out


def smooth(cells: list[dict], step: float, width: float, n: int = 97, span: float | None = None):
    """The measured points as a smooth picture (they are few and far apart: joined by straight lines the round spot looks
    like a polygon). A sum of Gaussians as wide as the response of the beam goes through every point; places without a
    measured point nearby stay empty. Returns (axis, rows of values)."""
    import numpy as np
    p = np.array([(c["az"], c["el"]) for c in cells], float)
    v = np.array([c["db"] for c in cells], float)
    span = span or float(np.abs(p).max()) or step
    ax = np.linspace(-span, span, n)
    s2 = 2 * max(width / 2.355, 0.75 * step) ** 2
    lo = v.min()
    K = np.exp(-((p[:, None] - p[None]) ** 2).sum(2) / s2)
    w = np.linalg.solve(K + 1e-4 * np.eye(len(p)), v - lo)
    gx, gy = np.meshgrid(ax, ax)
    d2 = (gx[..., None] - p[:, 0]) ** 2 + (gy[..., None] - p[:, 1]) ** 2
    z = np.clip(np.exp(-d2 / s2) @ w, 0, None)
    z[np.max(np.abs(np.stack([gx[..., None] - p[:, 0], gy[..., None] - p[:, 1]])), 0).min(-1) > 0.51 * step] = np.nan
    return ax, z


def raster_peak(cells: list[dict], y_db: float, span: float = RASTER_SPAN_DEG, tight: bool = False) -> dict:
    """cells: {"az", "el" (dish offset changes from the start, degrees), "db"}. Quadratic surface through the top of the map
    (moontrack.fit_peak_2d). Returns {"az", "el"} of the peak (offset changes), the start level and the best level."""
    import numpy as np
    x = np.array([c["az"] for c in cells], float)
    y = np.array([c["el"] for c in cells], float)
    db = np.array([c["db"] for c in cells], float)
    lin = 10 ** (db / 10)
    if tight:                                        # tight mesh: no cold sky in it, take it from the source's Y
        ex = lin - lin.max() / 10 ** (y_db / 10)
    else:
        ex = lin - np.percentile(lin, 20)           # cold sky ≈ the lower part of the map
    p = None
    top = ex >= 0.3 * ex.max() if ex.max() > 0 else np.zeros_like(ex, bool)
    if top.sum() >= 6 and len(set(x[top])) >= 3 and len(set(y[top])) >= 3:
        # Gaussian = parabola in ln(excess): quadratic surface through the top cells, its vertex is the peak
        xt, yt, lt = x[top], y[top], np.log(ex[top])
        A = np.c_[xt * xt, yt * yt, xt * yt, xt, yt, np.ones_like(xt)]
        c, *_ = np.linalg.lstsq(A, lt, rcond=None)
        M = np.array([[2 * c[0], c[2]], [c[2], 2 * c[1]]])
        if np.all(np.linalg.eigvalsh(M) < 0):
            px, py = np.linalg.solve(M, [-c[3], -c[4]])
            if x.min() <= px <= x.max() and y.min() <= py <= y.max():
                p = (float(px), float(py))
    if p is None and top.any():                     # too few cells on the source: weighted centre
        w = ex[top]
        p = (float((x[top] * w).sum() / w.sum()), float((y[top] * w).sum() / w.sum()))
    db = db.tolist()
    best = max(cells, key=lambda c: c["db"])
    start = min(cells, key=lambda c: c["az"] ** 2 + c["el"] ** 2)
    rise = best["db"] - min(db)
    out = {"az": round(p[0], 3) if p else best["az"], "el": round(p[1], 3) if p else best["el"],
           "best_db": best["db"], "start_db": start["db"], "rise_db": round(rise, 3), "ok": True, "why": ""}
    if tight:
        if abs(out["az"]) >= span - 1e-6 or abs(out["el"]) >= span - 1e-6:
            out.update(ok=False, why="il massimo è sul bordo della mesh: applica la correzione e ripeti la mesh")
    elif rise < 0.3 * y_db:
        out.update(ok=False, why=_t("la mappa sale solo di {a} dB (sorgente {b} dB): Luna o Sole fuori dalla mappa ±2°, o "
                                    "radiometro non attivo", a=f"{rise:.2f}", b=f"{y_db:.1f}"))
    elif abs(out["az"]) >= span - 1e-6 or abs(out["el"]) >= span - 1e-6:
        out.update(ok=False, why="il massimo è sul bordo della mappa: spostati verso di lui e rifai la mappa")
    return out


@dataclass
class Raster(Cross):
    """Heat map ±2° (dish offsets, AZ and EL) around where the dish points now: Ivan brings the dish near
    the Sun or the Moon, presses once (= approval of these moves), EMELab maps the noise and goes back to the start.
    Result: the cells + the peak, shown to Ivan and sent only when he approves it. Points that would take the
    dish offset beyond ±limit are skipped."""
    reason = "mappa rumore"
    limit: float = RASTER_LIMIT_DEG
    cells: list = field(default_factory=list)
    grid: list = field(default_factory=list)

    def grid_points(self):
        return raster_grid()

    def default_dwell(self) -> float:
        return raster_dwell_s(self.y_db)

    def peak(self) -> dict:
        return raster_peak(self.cells, self.y_db)

    def run(self):
        here = (0.0, 0.0)
        end = "errore"
        if self.dwell_s is None:
            self.dwell_s = self.default_dwell()
        try:
            st0 = self._reading()
            el = float(st0.get("dish_el") or st0.get("target_el") or 0.0)
            oa, oe = float(st0.get("off_az") or 0.0), float(st0.get("off_el") or 0.0)
            self.grid = [(a, e) for a, e in self.grid_points() if abs(oa + a) <= self.limit + 1e-9 and abs(oe + e) <= self.limit + 1e-9]
            if len(self.grid) < 9:
                raise RuntimeError(_t("con l'offset attuale (AZ {a}°, EL {b}°) la mappa uscirebbe da ±{c}°: "
                                      "azzera l'offset e avvicinati alla sorgente a mano",
                                      a=f"{oa:+z.2f}", b=f"{oe:+z.2f}", c=self.limit))
            for i, (a, e) in enumerate(self.grid):
                if self._stop.is_set():
                    raise RuntimeError("fermata")
                self.step = f"{i + 1}/{len(self.grid)}"
                self._move(round(a - here[0], 4), round(e - here[1], 4))
                here = (a, e)
                m = self._integrate()
                self.cells.append({"az": a, "el": e, "db": m["db"], "sem": m.get("sem")})
            pk = self.peak()
            pk.update(dish_el=el, utc=datetime.now(timezone.utc))
            self.result, end = pk, "fatta"
        except Exception as e:                       # noqa: BLE001
            self.error = str(e)
            end = "fermata" if str(e) == "fermata" else "errore"
        finally:
            self.step = "ritorno al punto di partenza"
            try:
                self._back()
            except Exception as e:                   # noqa: BLE001
                self.error = (self.error + " · " if self.error else "") + \
                    _t("ritorno non riuscito ({a}): controlla l'offset", a=e)
                end = "errore"
            if self.halted:
                self.error, end = None, "fermata"
            self.step, self.state = "", end
            _done(self)


MESH_N = 5                     # tight mesh: 5 × 5 points over ±(cross step), for the checks every 5–10 minutes


@dataclass
class Mesh(Raster):
    """«Mesh stretta» (Ivan, 10/12): after the first centring a small 5 × 5 grid over ±(cross step) around where
    the dish points now, with its own little heat map; within Ivan's ±0.5° offsets, full integration per point."""
    reason = "mesh rumore"
    limit: float = rotor.OFFSET_LIMIT_DEG

    def grid_points(self):
        return raster_grid(step_deg(self.hpbw_deg), MESH_N)

    def default_dwell(self) -> float:
        return dwell_s(self.y_db)

    def peak(self) -> dict:
        return raster_peak(self.cells, self.y_db, step_deg(self.hpbw_deg), tight=True)


def move_time_s(step: float) -> float:
    """Time of one step of `step` degrees with Ivan's rotator (≈0.4°/s plus start and stop)."""
    return MOVE_START_S + abs(step) / SLEW_DEG_S


def duration_s(kind: str, hpbw_deg: float, y_db: float, move_s: float | None = None) -> float:
    """Rough length of a map / mesh / cross: points × (step + settle + integration) + the way back. move_s: the
    rotator's measured time per step for this kind (saved after every run), else move_time_s() of the step."""
    d = step_deg(hpbw_deg)
    if kind == "raster":
        n, step, dw, back = RASTER_N ** 2, 2 * RASTER_SPAN_DEG / (RASTER_N - 1), raster_dwell_s(y_db), 2 * RASTER_SPAN_DEG
    elif kind == "mesh":
        n, step, dw, back = MESH_N ** 2, 2 * d / (MESH_N - 1), dwell_s(y_db), 2 * d
    else:
        n, step, dw, back = len(PLAN), d, dwell_s(y_db), 0.0
    mv = move_s if move_s else move_time_s(step)
    return n * (max(mv + SETTLE_S + dw, rotor.MIN_INTERVAL_S)) + (move_time_s(back) if back else 0.0)


def expected_gain_db(res: dict, hpbw_deg: float, y_db: float) -> float:
    """How much the noise should rise from the centre of the cross to the source after the correction."""
    w = width_deg(hpbw_deg)
    c = math.cos(math.radians(min(abs(res.get("dish_el") or 0.0), 80.0)))
    r2 = (res["az"] * c) ** 2 + res["el"] ** 2
    ex = 10 ** (y_db / 10) - 1
    return 10 * math.log10((1 + ex) / (1 + ex * math.exp(-4 * math.log(2) * r2 / w ** 2)))


def verdict(after: dict, res: dict, points: dict, hpbw_deg: float, y_db: float) -> dict:
    """After the correction: are we on the source again? after = {"db", "sem"} measured on the new centre.
    Compared with the centre readings of the cross (ref_db) and with the best point of the cross."""
    gain = after["db"] - res["ref_db"]
    want = expected_gain_db(res, hpbw_deg, y_db)
    tol = max(0.03, 3 * math.hypot(after.get("sem") or 0.0, res.get("sem_db") or 0.0))
    best = max(p["db"] for p in points.values()) - res["ref_db"]
    if gain >= max(want, best) - tol:
        return {"ok": True, "gain_db": round(gain, 3), "want_db": round(want, 3),
                "msg": _t("di nuovo centrati: {a} dB rispetto al centro della croce (atteso {b} dB)", a=f"{gain:+z.2f}",
                          b=f"{want:+z.2f}")}
    if gain < -tol:
        return {"ok": False, "gain_db": round(gain, 3), "want_db": round(want, 3),
                "msg": _t("il rumore è sceso di {a} dB invece di salire: il verso dell'offset potrebbe essere invertito. "
                          "Riporta la correzione indietro e controlla il verso", a=f"{-gain:.2f}")}
    return {"ok": False, "gain_db": round(gain, 3), "want_db": round(want, 3),
            "msg": _t("salito di {a} dB ma ne aspettavo {b}: rifai la croce", a=f"{gain:+z.2f}", b=f"{want:+z.2f}")}


class Verify:
    """«Applica la correzione»: send it (Ivan's press is the approval), wait, measure the new centre, judge."""

    def __init__(self, cross: "Cross", extra: tuple[float, float] | None = None):
        """extra: a further (AZ, EL) axis-degree change sent after a good check, the 🌡️ thermal correction of the
        Moon (moon_thermal: the noise peak is not the centre of the disc when one limb is warmer)."""
        self.cross, self.state, self.error, self.after, self.verdict = cross, "pronta", None, None, None
        self.extra, self.extra_done = extra, False

    def start(self):
        self.state = "in corso"
        _ACTIVE.append(self.cross)
        threading.Thread(target=self.run, name="MoonCrossVerify", daemon=True).start()

    def run(self):
        c, res = self.cross, self.cross.result
        try:
            c.net = [0.0, 0.0]
            c._stop.clear()
            if type(c) is not Raster:                # cross and mesh corrections stay within Ivan's ±0.5°; going to
                c.limit = rotor.OFFSET_LIMIT_DEG     # the peak of the ±2° map may use the raster's 2°
            c._move(res["az"], res["el"])
            self.after = c._integrate()
            if isinstance(c, Mesh):
                gain = self.after["db"] - res["start_db"]
                want = res["best_db"] - res["start_db"]
                ok = gain >= want - max(0.03, 3 * (self.after.get("sem") or 0.0) * 1.414)
                self.verdict = {"ok": ok, "gain_db": round(gain, 3), "want_db": round(want, 3),
                                "msg": _t("di nuovo centrati: {a} dB rispetto alla partenza (il punto migliore della "
                                          "mesh era {b} dB)", a=f"{gain:+z.2f}", b=f"{want:+z.2f}")
                                if ok else (_t("salito di {a} dB ma la mesh diceva {b} dB: ", a=f"{gain:+z.2f}",
                                               b=f"{want:+z.2f}")
                                            + i18n.tr("il verso dell'offset potrebbe essere invertito" if gain < -0.03
                                                      else "rifai la mesh"))}
            elif isinstance(c, Raster):
                gain = self.after["db"] - res["start_db"]
                want = res["best_db"] - res["start_db"]
                ok = gain >= want - max(0.05, 0.1 * want)
                self.verdict = {"ok": ok, "gain_db": round(gain, 3), "want_db": round(want, 3),
                                "msg": _t("sulla sorgente: {a} dB rispetto alla partenza (il punto migliore della mappa era "
                                          "{b} dB). Ora fai la croce per centrare fine", a=f"{gain:+z.2f}",
                                          b=f"{want:+z.2f}")
                                if ok else (_t("salito di {a} dB ma la mappa diceva {b} dB: ", a=f"{gain:+z.2f}", b=f"{want:+z.2f}")
                                            + i18n.tr("il verso dell'offset potrebbe essere invertito" if gain < 0
                                                      else "rifai la mappa"))}
            else:
                self.verdict = verdict(self.after, res, c.points, c.hpbw_deg, c.y_db)
            if self.extra and self.verdict and self.verdict["ok"] and (abs(self.extra[0]) >= 0.001 or abs(self.extra[1]) >= 0.001):
                c._move(self.extra[0], self.extra[1])
                self.extra_done = True
                self.after = dict(c._integrate(), peak_db=self.after["db"])   # the new reference of the watch
            self.state = "fatta"
        except Exception as e:                       # noqa: BLE001
            if c.halted:
                c._back()
            self.error, self.state = str(e), "errore"
        finally:
            _done(c)


# --------------------------------------------------------------------------------------------- when a cross is due
@dataclass
class DropWatch:
    ref_db: float | None = None
    ref_t: float | None = None
    low: int = 0
    last_db: float | None = None

    def set_ref(self, ref_db: float, now: float | None = None):
        self.ref_db, self.ref_t, self.low, self.last_db = ref_db, (time.time() if now is None else now), 0, None

    target: str | None = None                          # "moon" or "sun": the noise the reference was measured on
    fed_t: float = 0.0
    drop_db: float = 0.1
    every_s: float = EVERY_S

    def feed(self, window_db: float) -> None:
        """One RX window (mean dB of the radiometer while receiving)."""
        self.last_db = window_db
        if self.ref_db is None:
            return
        self.low = self.low + 1 if self.ref_db - window_db > self.drop_db else 0

    def due(self, now: float | None = None) -> str | None:
        """Why a new cross is due (Italian, for the interface), or None."""
        now = time.time() if now is None else now
        if self.ref_db is None:
            return "nessuna croce ancora"
        if self.low >= DROP_WINDOWS:
            return _t("rumore sceso di {a} dB", a=f"{self.ref_db - (self.last_db or self.ref_db):.2f}")
        if self.ref_t is not None and now - self.ref_t >= self.every_s:
            return _t("{a} minuti dall'ultimo centraggio", a=f"{(now - self.ref_t) / 60:.0f}")
        return None
