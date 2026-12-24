# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Noise radiometer on the 144 MHz IF from SDRconnect (SDRplay, RSP1A) through its WebSocket API (v1.0.3).

SDRconnect sends JSON text frames ({"event_type", "property", "value"}; API 1.0.4: `iq_stream_enable` is an event type) and binary frames that start with a 2-byte
little-endian payload type: 2 = IQ of the primary device, signed 16-bit interleaved (IQIQ). EMELab only asks for the
IQ stream (`iq_stream_enable`) and reads a few properties (sample rate, centre frequency, LNA state, overload); it
never changes the gain. The WebSocket API has no IF gain reduction nor RF AGC property: AGC off and a fixed gain are
set by hand in SDRconnect, EMELab checks that they stay the same during a measurement.

Measurement (like the Continuum mode of SDR Console, with its options):
* FFT of `fft_n` points (window: Blackman-Harris by default, Hann, Hamming, flat-top, rectangular), averaged over the integration time;
* measurement band: `bw_hz` wide, centred `offset_hz` from the centre frequency (inside the sampled band);
* the DC bins and the bins of a «notch» list are left out; with the spur filter on, bins standing more than
  `spur_db` above the median of the band are left out too (birdies, carriers, the EME signal itself);
* method «continuum» = integral (mean power) of the remaining bins, «median» = median of the bins (robust, corrected
  by ln 2 for the exponential distribution of noise power per bin), «min» = lower 25 % mean (very robust, biased);
* result in dBFS (full scale = 1.0 for IQ/32768), one value every `integ_s`, optionally smoothed (moving average).

Radiometer equation: σ(dB) ≈ 4.34 / √(B·τ), e.g. 0.004 dB with 1 MHz and 1 s.
A minimal RFC 6455 client is included so that no extra package is needed on the EME PC."""
from __future__ import annotations

import atexit
import base64
import json
import math
import os
import socket
import struct
import threading
import time
from collections import deque
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone

import numpy as np

DEFAULT_PORT = 5454                      # SDRconnect WebSocket port: check it in SDRconnect's settings
IQ_PRIMARY = 2
METHODS = ("continuum", "median", "min")
DISPLAY_S = 0.1                          # fast display: one spectrum / power point every 0.1 s (10 per second)
DISPLAY_BINS = 1024
WINDOWS = ("blackmanharris", "hann", "hamming", "flattop", "rect")    # FFT windows (Blackman-Harris 4 terms: −92 dB)


def window(name: str, n: int) -> np.ndarray:
    """FFT window; the noise power is normalised by Σw², so every window gives the same level on white noise."""
    from scipy.signal import get_window
    if name == "rect":
        return np.ones(n, np.float32)
    return get_window(name if name in WINDOWS else "blackmanharris", n, fftbins=True).astype(np.float32)


# ---------------------------------------------------------------- settings
@dataclass
class Params:
    sample_rate: float = 2_000_000.0     # only used for DEMO; with SDRconnect the device's own rate is read
    fft_n: int = 4096
    bw_hz: float = 1_000_000.0           # measurement bandwidth
    offset_hz: float = 0.0               # centre of the measurement band from the centre frequency
    integ_s: float = 1.0                 # integration time (one value per integ_s)
    smooth_n: int = 1                    # moving average of the last n values (1 = off)
    method: str = "continuum"
    window: str = "blackmanharris"
    dc_hz: float = 5_000.0               # half-width left out around DC (0 Hz)
    spur_filter: bool = True
    spur_db: float = 3.0
    notches: list = field(default_factory=list)   # [(offset_hz, width_hz), …] left out
    fixed_mask: bool = False             # spur filter decided once (first reading) and then frozen: the band never
                                         # changes bin by bin, so a spur near the threshold cannot make steps (EVE)
    target_db: float = 0.1               # precision wanted on Y: steadiness and uncertainty are judged against it

    @classmethod
    def from_dict(cls, d: dict | None) -> "Params":
        d = dict(d or {})
        ok = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        p = cls(**ok)
        p.method = p.method if p.method in METHODS else "continuum"
        p.window = p.window if p.window in WINDOWS else "blackmanharris"
        p.fft_n = int(min(max(p.fft_n, 256), 65536))
        p.integ_s = float(min(max(p.integ_s, 0.1), 60.0))
        p.smooth_n = int(min(max(p.smooth_n, 1), 120))
        p.notches = [(float(a), float(b)) for a, b in (p.notches or []) if b and float(b) > 0]
        p.target_db = float(min(max(p.target_db, 0.01), 2.0))
        return p

    def to_dict(self) -> dict:
        return asdict(self)


IF_EDGE = 0.45                           # usable part of the IF: ±45 % of the sample rate (the edges roll off)


def fit_band(offset_hz: float, bw_hz: float, fs: float, lo_hz: float | None = None,
             hi_hz: float | None = None) -> tuple[float, float]:
    """Keeps the measurement band inside the allowed offsets [lo_hz, hi_hz] from the centre (default: the usable
    received IF, ±45 % of fs): width at most the allowed span, centre moved inwards."""
    lo = -IF_EDGE * fs if lo_hz is None else lo_hz
    hi = IF_EDGE * fs if hi_hz is None else hi_hz
    span = max(hi - lo, 1000.0)
    bw = float(min(max(bw_hz, 1000.0), span))
    off = float(min(max(offset_hz, lo + bw / 2), hi - bw / 2))
    return off, bw


def allowed_offsets(fc_hz: float, fs: float, if_band: tuple[float, float] | None) -> tuple[float, float] | None:
    """Offsets from the receiver centre where a measurement makes sense: the usable received span (±45 % of fs)
    intersected with the transverter's IF band (e.g. 144–146 MHz). None when they do not overlap."""
    lo, hi = -IF_EDGE * fs, IF_EDGE * fs
    if if_band and fc_hz:
        lo, hi = max(lo, if_band[0] - fc_hz), min(hi, if_band[1] - fc_hz)
    return (lo, hi) if hi - lo >= 2000 else None


def sigma_db(bw_hz: float, integ_s: float) -> float:
    """Radiometer equation: spread of one reading (dB)."""
    return 4.343 / math.sqrt(max(bw_hz * integ_s, 1.0))


# ---------------------------------------------------------------- power from IQ
def bin_mask(p: Params, fs: float) -> np.ndarray:
    """True for the FFT bins (fft-shifted order) used for the measurement."""
    f = (np.arange(p.fft_n) - p.fft_n // 2) * fs / p.fft_n
    half = min(p.bw_hz, fs * 0.9) / 2
    m = np.abs(f - p.offset_hz) <= half
    m &= np.abs(f) <= fs * 0.45                       # anti-alias roll-off at the band edges
    if p.dc_hz > 0:
        m &= np.abs(f) > p.dc_hz
    for c, w in p.notches:
        m &= np.abs(f - c) > w / 2
    return m


class Integrator:
    """Accumulates IQ, gives one reading (dBFS) per integration time."""

    def __init__(self, p: Params, fs: float):
        self.p, self.fs = p, float(fs)
        self.win = window(p.window, p.fft_n)
        self.wpow = float(np.sum(self.win ** 2))
        self.mask = bin_mask(p, self.fs)
        self.buf = np.zeros(0, np.complex64)
        self.acc = np.zeros(p.fft_n)
        self.nacc = 0
        self.need = max(1, int(round(p.integ_s * self.fs / p.fft_n)))
        self.used_bins = int(self.mask.sum())
        self.dacc = np.zeros(p.fft_n)        # fast display: spectrum and band power every DISPLAY_S
        self.dn = 0
        self.dneed = max(1, int(round(DISPLAY_S * self.fs / p.fft_n)))
        self.frames: list[dict] = []          # display frames completed by the last push()
        self.frozen: np.ndarray | None = None  # fixed_mask: bins of the band kept for good (spurs ±SPUR_GUARD out)

    def push(self, iq: np.ndarray) -> list[dict]:
        """iq: complex samples (full scale 1.0). Returns the readings completed by these samples."""
        out = []
        self.buf = np.concatenate([self.buf, iq.astype(np.complex64)])
        n = self.p.fft_n
        k = len(self.buf) // n
        if k:
            blk = self.buf[:k * n].reshape(k, n) * self.win
            spec = np.abs(np.fft.fftshift(np.fft.fft(blk, axis=1), axes=1)) ** 2 / (self.wpow * n)
            self.buf = self.buf[k * n:]
            for row in spec:
                self.dacc += row
                self.dn += 1
                if self.dn >= self.dneed:
                    self.frames.append(self._frame(self.dacc / self.dn))
                    self.dacc[:] = 0
                    self.dn = 0
                self.acc += row
                self.nacc += 1
                if self.nacc >= self.need:
                    out.append(self._reading(self.acc / self.nacc))
                    self.acc[:] = 0
                    self.nacc = 0
        return out

    def _frame(self, spec: np.ndarray) -> dict:
        """Fast display frame: band power (mean of the band bins, spur filter applied) and the spectrum in dBFS,
        reduced to at most DISPLAY_BINS points by averaging neighbouring bins."""
        v = spec[self.mask]
        if self.p.spur_filter and v.size > 8:
            v = v[v <= float(np.median(v)) * 10 ** (self.p.spur_db / 10)]
        p = float(np.mean(v)) * v.size if v.size else 0.0
        k = max(1, self.p.fft_n // DISPLAY_BINS)
        sp = spec[: (self.p.fft_n // k) * k].reshape(-1, k).mean(axis=1)
        return {"p": 10 * math.log10(p) if p > 0 else None,
                "spec": (10 * np.log10(np.maximum(sp, 1e-20))).astype(np.float32),
                "full": spec.copy()}                       # full resolution, for the zoomed view

    def _reading(self, spec: np.ndarray) -> dict:
        v = spec[self.mask]
        if v.size == 0:
            return {"db": None, "bins": 0, "spurs": 0}
        spurs = 0
        new_spurs = 0
        med_all = float(np.median(v))
        spur_max_db = 10 * math.log10(max(float(np.max(spec)), 1e-30) / max(med_all, 1e-30))
        if self.p.spur_filter and v.size > 8:
            thr = med_all * 10 ** (self.p.spur_db / 10)
            if self.p.fixed_mask:
                if self.frozen is None or self.frozen.size != v.size:
                    self.frozen = frozen_keep(v, thr)
                keep = self.frozen
                new_spurs = int(np.sum(v[keep] > thr))     # a spur that appeared or grew inside the kept band
            else:
                keep = v <= thr
            spurs = int((~keep).sum())
            v = v[keep]
        if self.p.method == "median":
            pw = float(np.median(v)) / _median_ratio(self.need)
        elif self.p.method == "min":
            q = np.sort(v)[: max(1, v.size // 4)]
            pw = float(np.mean(q))
        else:
            pw = float(np.mean(v))
        bw = v.size * self.fs / self.p.fft_n
        return {"db": 10 * math.log10(pw * v.size) if pw > 0 else None, "bins": int(v.size), "spurs": spurs,
                "bw_hz": bw, "new_spurs": new_spurs, "spur_max_db": spur_max_db}


SPUR_GUARD = 4                           # bins left out on each side of a spur (Blackman-Harris main lobe ±4 bins)


def frozen_keep(v: np.ndarray, thr: float, guard: int = SPUR_GUARD) -> np.ndarray:
    """Bins of the band to keep for good: every bin above thr is left out with `guard` bins on each side."""
    bad = v > thr
    if guard > 0 and bad.any():
        k = np.ones(2 * guard + 1)
        bad = np.convolve(bad.astype(float), k, mode="same") > 0
    return ~bad



def _median_ratio(k: int) -> float:
    """Median / mean of a noise bin averaged over k FFTs (Gamma(k) distribution): ln 2 for k = 1, → 1 for many."""
    from scipy.stats import gamma
    return float(gamma.median(max(k, 1), scale=1.0 / max(k, 1)))


STRONG_SPUR_DB = 30.0                    # a line this far above the band noise: watch for compression/intermodulation


def quality_of(q: list[tuple]) -> dict | None:
    """Readings with a new/grown spur inside the kept band, strongest line (dB over the band noise), overloads and
    gain changes (LNA state) during the period."""
    if not q:
        return None
    return {"n": len(q), "new_spur_readings": int(sum(1 for x in q if x[1] > 0)),
            "spur_max_db": float(max(x[2] for x in q)), "overloads": int(q[-1][3] - q[0][3]),
            "gain_changes": int(q[-1][4] - q[0][4])}


def error_text(e: BaseException) -> str:
    """The connection error in plain words (Italian: the page translates it)."""
    if isinstance(e, (OSError, TimeoutError)):
        return "SDRconnect non risponde: aprilo e accendi il server WebSocket (Preferences → Connections)"
    return str(e) or type(e).__name__


def iq_from_bytes(b: bytes) -> np.ndarray:
    a = np.frombuffer(b, dtype="<i2").astype(np.float32) / 32768.0
    if a.size % 2:
        a = a[:-1]
    return a[0::2] + 1j * a[1::2]


def stats(r: list[tuple[datetime, float]]) -> dict | None:
    """Mean (averaged in linear power), spread, standard error, and drift = mean of the second half − mean of the
    first half (a dish still moving, a source drifting out of the beam, a gain change)."""
    if not r:
        return None
    v = np.array([x[1] for x in r], float)
    m = 10 * math.log10(float(np.mean(10 ** (v / 10))))
    sd = float(np.std(v, ddof=1)) if v.size > 1 else 0.0
    h = v.size // 2
    drift = float(np.mean(v[h:]) - np.mean(v[:h])) if v.size >= 4 else 0.0
    return {"db": round(m, 4), "sd": round(sd, 4), "n": int(v.size), "sem": round(sd / math.sqrt(v.size), 4),
            "drift": round(drift, 4), "from": r[0][0], "to": r[-1][0]}


def propose_band(spec_db: np.ndarray, fs: float, bw_hz: float, dc_hz: float, near_hz: float = 0.0,
                 lo_hz: float | None = None, hi_hz: float | None = None, spur_db: float = 3.0) -> dict | None:
    """The cleanest band of width bw_hz (see _propose); when every window of that width holds spurs, the widest
    narrower band without spurs (down to MIN_PROP_BW), marked "spur_narrowed" with the width asked "from_bw"
    (Ivan, 1/12: never propose a band that ends on the spurs)."""
    best = _propose(spec_db, fs, bw_hz, dc_hz, near_hz, lo_hz, hi_hz, spur_db)
    if not best or best["spurs"] == 0:
        return best
    n = spec_db.size
    bw = best["bw"] * 0.8
    while bw >= max(MIN_PROP_BW, 8 * fs / n):
        r = _propose(spec_db, fs, bw, dc_hz, near_hz, lo_hz, hi_hz, spur_db)
        if r and r["spurs"] == 0:
            r["spur_narrowed"], r["from_bw"] = True, best["bw"]
            return r
        bw *= 0.8
    return best


MIN_PROP_BW = 5e3


def _spur_groups(mask: np.ndarray) -> int:
    """Number of separate spurs: runs of adjacent bins above the threshold."""
    m = np.asarray(mask, dtype=np.int8)
    return int(m[0] + (np.diff(m) == 1).sum()) if m.size else 0


def _propose(spec_db: np.ndarray, fs: float, bw_hz: float, dc_hz: float, near_hz: float = 0.0,
             lo_hz: float | None = None, hi_hz: float | None = None, spur_db: float = 3.0) -> dict | None:
    """The cleanest band of width bw_hz inside [lo_hz, hi_hz] (offsets from the centre; default the usable IF) in the
    spectrum (fft-shifted bins, dBFS). Each candidate is judged by its spurs (bins more than spur_db above the local
    median), its ripple (spread of the smoothed level, dB) and its tilt; DC is never inside. Always returns the best
    candidate with its numbers, even when nothing is perfectly clean, so the user can judge it:
    {off, bw, spurs, ripple_db, tilt_db, worst_db}."""
    n = spec_db.size
    f = (np.arange(n) - n // 2 + 0.5) * fs / n
    lo = -IF_EDGE * fs if lo_hz is None else lo_hz
    hi = IF_EDGE * fs if hi_hz is None else hi_hz
    bw = float(min(bw_hz, max(hi - lo, 2 * fs / n)))
    w = max(4, int(round(bw / fs * n)))
    best = None
    for i in range(0, n - w + 1, max(1, w // 16)):
        f0, f1 = f[i], f[i + w - 1]
        if f0 < lo or f1 > hi or (f0 < dc_hz and f1 > -dc_hz):
            continue
        seg = spec_db[i:i + w]
        med = float(np.median(seg))
        spurs = _spur_groups(seg > med + spur_db)
        k = max(1, w // 16)
        sm = np.convolve(seg, np.ones(k) / k, mode="valid")
        ripple = float(np.percentile(sm, 90) - np.percentile(sm, 10))
        tilt = float(np.polyfit(np.arange(seg.size), seg, 1)[0]) * seg.size
        worst = float(seg.max() - med)
        off = float(f[i:i + w].mean())
        score = spurs * 2.0 + ripple + 0.5 * abs(tilt) + 0.2 * max(0.0, worst - spur_db) \
            + 1e-3 * abs(off - near_hz) / max(bw, 1)
        if best is None or score < best[0]:
            best = (score, {"off": off, "bw": bw, "spurs": spurs, "ripple_db": round(ripple, 2),
                            "tilt_db": round(tilt, 2), "worst_db": round(worst, 1)})
    if best is None and bw > 4 * fs / n:
        # no window of this width avoids the centre (DC) inside the allowed span: try a narrower one
        r = _propose(spec_db, fs, bw / 2, dc_hz, near_hz, lo, hi, spur_db)
        if r:
            r["narrowed"] = True
        return r
    return best[1] if best else None


def clean_band(spec_db: np.ndarray, fs: float, bw_hz: float, dc_hz: float, near_hz: float = 0.0) -> float | None:
    """Centre offset (Hz) of the cleanest band (see propose_band)."""
    b = propose_band(spec_db, fs, bw_hz, dc_hz, near_hz)
    return b["off"] if b else None


# ---------------------------------------------------------------- minimal WebSocket client (RFC 6455)
class WSClient:
    def __init__(self, host: str, port: int, timeout: float = 3.0, path: str = "/"):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.sock.recv(1024)
            if not c:
                raise ConnectionError("connection closed during the handshake")
            head += c
        head, self._rest = head.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(head.split(b"\r\n", 1)[0].decode(errors="replace"))
        self.sock.settimeout(timeout)

    def _read(self, n: int) -> bytes:
        """n bytes; a timeout before the first byte is raised (nothing lost), one in the middle of a frame waits on
        (up to 10 timeouts), so a short socket timeout never cuts a frame in two."""
        out = self._rest[:n]
        self._rest = self._rest[n:]
        waits = 0
        while len(out) < n:
            try:
                c = self.sock.recv(max(65536, n - len(out)))
            except socket.timeout:
                if not out:
                    raise
                waits += 1
                if waits > 10:
                    raise ConnectionError("frame cut off")
                continue
            if not c:
                raise ConnectionError("connection closed")
            out += c
        if len(out) > n:
            self._rest, out = out[n:] + self._rest, out[:n]
        return out

    def _read_wait(self, n: int) -> bytes:
        """As _read, but inside a frame: a timeout before the first byte is waited out too."""
        for _ in range(10):
            try:
                return self._read(n)
            except socket.timeout:
                continue
        raise ConnectionError("frame cut off")

    def send(self, data, opcode: int = 1):
        payload = data.encode() if isinstance(data, str) else bytes(data)
        hdr = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        hdr += mask
        m = np.frombuffer(mask * (n // 4 + 1), np.uint8)[:n]
        self.sock.sendall(bytes(hdr) + (np.frombuffer(payload, np.uint8) ^ m).tobytes())

    def recv(self) -> tuple[int, bytes]:
        """(opcode, payload) of the next complete message; answers pings by itself."""
        parts, op0 = [], None
        while True:
            b0, b1 = self._read(2) if not parts else self._read_wait(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read_wait(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read_wait(8))[0]
            mask = self._read_wait(4) if b1 & 0x80 else None
            data = self._read_wait(n)
            if mask:
                data = (np.frombuffer(data, np.uint8) ^ np.frombuffer(mask * (n // 4 + 1), np.uint8)[:n]).tobytes()
            if op == 9:
                self.send(data, 10)
                continue
            if op == 10:
                continue
            if op == 8:
                raise ConnectionError("closed by SDRconnect")
            if op != 0:
                op0 = op
            parts.append(data)
            if b0 & 0x80:
                return op0 or op, b"".join(parts)

    def close(self, drain_s: float = 1.0):
        """A proper goodbye: what is still arriving is read until the other side closes. Closing a socket with unread
        data resets the connection, and SDRconnect is then cut off in the middle of an IQ block."""
        t0 = time.monotonic()
        try:
            self.send(b"", 8)
            self.sock.settimeout(0.3)
            while time.monotonic() - t0 < drain_s and self.sock.recv(262144):
                pass
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def msg(event: str, prop: str, value="", device: str | None = None) -> str:
    m = {"event_type": event, "property": prop, "value": str(value)}
    if device:
        m["device"] = device
    return json.dumps(m)


# ---------------------------------------------------------------- reader thread
IQ_RETRY_S = 3.0
RECONNECT_ASKS = 3                       # requests without an IQ sample before the connection is made again
WATCH = ("device_sample_rate", "device_center_frequency", "lna_state", "overload", "signal_power", "started",
         "selected_device_name", "can_control", "api_version", "device_stream_enable")


def _iq_flag(name: str, owner: str | None = None):
    """Small files shared with the desktop window (its pid in the name): «on» while EMELab holds SDRconnect's IQ
    stream, «close» asks the reader to give it back."""
    from . import settings
    return settings.config_dir() / f"iq_{owner or os.environ.get('EMELAB_PARENT') or os.getpid()}.{name}"


def _remove(flag):
    from . import settings
    settings.remove(flag)


def request_close(owner: str, timeout: float = 4.0) -> bool:
    """For the desktop window, before it ends the server at once: SDRconnect is told that EMELab is leaving. A client
    that only vanishes can leave SDRconnect sending the IQ stream to nobody until it is restarted."""
    on, ask = _iq_flag("on", owner), _iq_flag("close", owner)
    if not on.exists():
        return True
    ask.touch()
    t0 = time.monotonic()
    while on.exists() and time.monotonic() - t0 < timeout:
        time.sleep(0.05)
    _remove(ask)
    return not on.exists()


class Radiometer:
    """Background reader: SDRconnect (or DEMO) → readings [(utc, dBFS)]."""

    def __init__(self, host: str = "127.0.0.1", port: int = DEFAULT_PORT, params: Params | None = None,
                 demo: bool = False, keep_s: float = 4 * 3600):
        self.host, self.port, self.demo = host, int(port), demo
        self.params = params or Params()
        self.readings: deque = deque(maxlen=int(keep_s / max(self.params.integ_s, 0.1)) + 10)
        # quality of each reading: (utc, new spurs in the kept band, strongest line over the band noise dB,
        # overloads so far, gain changes so far)
        self.qual: deque = deque(maxlen=self.readings.maxlen)
        self.props: dict = {}
        self.error = ""
        self.connected = False
        self.frames = 0
        self.last_iq = 0.0                    # time.monotonic() of the last IQ block (the Live status light)
        self.if_band = None              # transverter IF band (Hz, absolute), set by the page from the setup in use
        self.want_fc = None              # centre wanted for SDRconnect (middle of the IF band), set once per connection
        self.fc_set = None               # the centre EMELab last sent
        self.iq_asks = 0                 # times the IQ stream was asked again because no samples came
        self.bin_types: dict = {}        # binary frames received per payload type (diagnostics)
        self.texts = 0                   # JSON messages received (diagnostics)
        self.events: dict = {}           # JSON messages per event_type (diagnostics)
        self.last_texts: deque = deque(maxlen=25)  # last JSON messages, except the frequent signal power
        self.overloads = 0
        self.gain_changes = 0
        self.demo_hot_db = 0.0           # DEMO: extra noise of the «source» (Y), set by the page
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._integ = None
        self._spec = None                # spectrum (dBFS) averaged over the last ~2 s, for «propose a clean band»
        self._t = threading.Thread(target=self._run, daemon=True, name="sdrconnect")
        self._t.start()

    # -- public
    def allowed(self) -> tuple[float, float] | None:
        try:
            fc = float(self.props.get("device_center_frequency") or 0)
        except (TypeError, ValueError):
            fc = 0.0
        return allowed_offsets(fc, self.fs, self.if_band)

    def set_params(self, p: Params):
        a = self.allowed()
        if a:
            p.offset_hz, p.bw_hz = fit_band(p.offset_hz, p.bw_hz, self.fs, *a)
        with self._lock:
            self.params = p
            self._integ = None

    def stop(self, wait_s: float = 0.0):
        self._stop.set()
        if wait_s and threading.current_thread() is not self._t:
            self._t.join(wait_s)

    @property
    def receiving(self) -> bool:
        """IQ samples are arriving now, not only some time ago."""
        return self.alive and self.frames > 0 and time.monotonic() - self.last_iq < 5.0

    @property
    def alive(self) -> bool:
        return self._t.is_alive()

    def series(self, since_s: float | None = None) -> list[tuple[datetime, float]]:
        with self._lock:
            r = list(self.readings)
        if since_s is not None and r:
            t0 = r[-1][0].timestamp() - since_s
            r = [x for x in r if x[0].timestamp() >= t0]
        n = max(1, self.params.smooth_n)
        if n > 1 and len(r) > 1:
            v = np.array([x[1] for x in r])
            c = np.cumsum(np.insert(v, 0, 0.0))
            sm = [(c[i + 1] - c[max(0, i + 1 - n)]) / (i + 1 - max(0, i + 1 - n)) for i in range(len(v))]
            r = [(r[i][0], float(sm[i])) for i in range(len(r))]
        return r

    def between(self, t0: datetime, t1: datetime | None = None) -> dict | None:
        """Statistics of the raw readings from t0 (to t1, default now): see stats()."""
        with self._lock:
            r = [x for x in self.readings if x[0] >= t0 and (t1 is None or x[0] <= t1)]
        return stats(r)

    def reset_mask(self):
        """Start again: the next reading decides the frozen spur mask (fixed_mask), e.g. before a drift scan."""
        with self._lock:
            self._integ = None

    def quality(self, t0: datetime, t1: datetime | None = None) -> dict | None:
        """What could spoil a weak measurement between t0 and t1: see quality_of()."""
        with self._lock:
            q = [x for x in self.qual if x[0] >= t0 and (t1 is None or x[0] <= t1)]
        return quality_of(q)

    def avg_spectrum(self) -> np.ndarray | None:
        return None if self._spec is None else self._spec.copy()

    def window(self, seconds: float) -> dict | None:
        """Mean, spread and number of raw readings in the last `seconds` (for cold sky / source)."""
        with self._lock:
            r = list(self.readings)
        if not r:
            return None
        t1 = r[-1][0]
        v = [x[1] for x in r if (t1 - x[0]).total_seconds() <= seconds]
        if not v:
            return None
        lin = [10 ** (x / 10) for x in v]
        m = 10 * math.log10(sum(lin) / len(lin))
        sd = float(np.std(v, ddof=1)) if len(v) > 1 else 0.0
        return {"db": round(m, 3), "sd": round(sd, 3), "n": len(v), "sem": round(sd / math.sqrt(len(v)), 4),
                "from": r[-len(v)][0], "to": t1}

    @property
    def fs(self) -> float:
        try:
            return float(self.props.get("device_sample_rate") or 0) or self.params.sample_rate
        except (TypeError, ValueError):
            return self.params.sample_rate

    # -- internals
    def _feed(self, iq: np.ndarray):
        with self._lock:
            if self._integ is None or self._integ.fs != self.fs:
                self._integ = Integrator(self.params, self.fs)
            now = datetime.now(timezone.utc)
            for r in self._integ.push(iq):
                if r["db"] is not None:
                    self.readings.append((now, r["db"]))
                    self.qual.append((now, r.get("new_spurs", 0), r.get("spur_max_db", 0.0), self.overloads,
                                      self.gain_changes))
                    self.last = r
            frames, self._integ.frames = self._integ.frames, []
        if frames:
            for f in frames:
                lin = 10 ** (f["spec"] / 10)
                self._spec = lin if self._spec is None or self._spec.shape != lin.shape else 0.95 * self._spec + 0.05 * lin
            last = self.readings[-1][1] if self.readings else None
            for f in frames:
                f.update(t=now.timestamp(), r=last)
            live().publish(self, frames)

    def _prop(self, p: str, v):
        if p == "lna_state" and "lna_state" in self.props and self.props["lna_state"] != v:
            self.gain_changes += 1
        if p == "overload" and str(v).lower() == "true":
            self.overloads += 1
        self.props[p] = v

    def _run(self):
        while not self._stop.is_set():
            try:
                self._demo_loop() if self.demo else self._ws_loop()
            except Exception as e:                        # noqa: BLE001 - shown in the page, retried
                self.error = error_text(e)
            self.connected = False
            self._stop.wait(2.0)

    def _ws_loop(self):
        ws = WSClient(self.host, self.port)
        try:
            self.connected, self.error = True, ""
            for p in WATCH:
                ws.send(msg("get_property", p))

            def ask_iq():
                # one request, one release at the end. Asked again, the stream is released first: one left on by a
                # client that vanished would make a plain «true» no change at all
                if self.iq_asks:
                    ws.send(msg("iq_stream_enable", "", "false"))
                    if str(self.props.get("started", "")).lower() == "false":
                        ws.send(msg("device_stream_enable", "", "true"))
                ws.send(msg("iq_stream_enable", "", "true"))

            ask_iq()
            _iq_flag("on").touch()
            asks0, t_flag = self.iq_asks, 0.0
            ws.sock.settimeout(1.0)
            # SDRconnect ignores the request while it is not receiving (▶ pressed later, device changed, another
            # client closed the stream): ask again every few seconds until IQ arrives, and refresh the properties.
            last_iq, last_ask = time.monotonic(), time.monotonic()
            sent_fc = None
            while not self._stop.is_set():
                now = time.monotonic()
                if now - t_flag > 0.2:
                    t_flag = now
                    if _iq_flag("close").exists():       # the window is being closed: let SDRconnect go first
                        self._stop.set()
                        break
                # centre SDRconnect on the middle of the transverter's IF (Ivan, 1/12): only the centre frequency,
                # once per connection or when the setup changes; gain and AGC are never touched
                want = self.want_fc
                if want and want != sent_fc and str(self.props.get("can_control", "true")).lower() != "false" \
                        and "device_center_frequency" in self.props:
                    try:
                        cur = float(self.props.get("device_center_frequency") or 0)
                    except (TypeError, ValueError):
                        cur = 0.0
                    if abs(cur - want) > 1000:
                        ws.send(msg("set_property", "device_center_frequency", str(int(round(want)))))
                        self.fc_set = want
                    sent_fc = want
                if now - last_iq > IQ_RETRY_S and now - last_ask > IQ_RETRY_S:
                    if self.iq_asks - asks0 >= RECONNECT_ASKS:
                        self.iq_asks += 1
                        break                            # a new connection may be served where this one is not
                    for p in WATCH:
                        ws.send(msg("get_property", p))
                    self.iq_asks += 1
                    ask_iq()
                    last_ask = now
                try:
                    op, data = ws.recv()
                except socket.timeout:
                    continue
                if op == 1:
                    try:
                        j = json.loads(data.decode("utf-8", "replace"))
                    except ValueError:
                        continue
                    self.texts += 1
                    ev = str(j.get("event_type", ""))
                    self.events[ev] = self.events.get(ev, 0) + 1
                    if ev != "property_changed" or j.get("property") not in ("signal_power", "signal_snr"):
                        self.last_texts.append(json.dumps(j)[:300])
                    if j.get("property"):
                        self._prop(j["property"], j.get("value"))
                elif op == 2 and len(data) > 2:
                    typ = struct.unpack("<H", data[:2])[0]
                    self.bin_types[typ] = self.bin_types.get(typ, 0) + 1
                    if typ == IQ_PRIMARY:
                        self.frames += 1
                        last_iq = self.last_iq = time.monotonic()
                        self._feed(iq_from_bytes(data[2:]))
            try:
                ws.send(msg("iq_stream_enable", "", "false"))
            except Exception:
                pass
        finally:
            ws.close()
            _remove(_iq_flag("on"))

    def _demo_loop(self):
        """Simulated receiver: white noise + a birdie, level raised by demo_hot_db while «on source»."""
        rng = np.random.default_rng()
        self.props.update({"device_sample_rate": self.params.sample_rate, "device_center_frequency": 144_000_000,
                           "lna_state": 4, "overload": "false", "selected_device_name": "DEMO"})
        self.connected, self.error = True, ""
        chunk = 65536
        t_next = time.monotonic()
        while not self._stop.is_set():
            fs = self.fs
            drift = 0.02 * math.sin(time.monotonic() / 300)          # slow gain drift, as a real LNA
            amp = math.sqrt(10 ** ((-40 + self.demo_hot_db + drift) / 10) / 2)
            iq = (rng.standard_normal(chunk) + 1j * rng.standard_normal(chunk)) * amp
            n = np.arange(chunk)
            iq += 0.01 * np.exp(2j * np.pi * 150_000 / fs * n)       # a birdie at +150 kHz
            self.frames += 1
            self.last_iq = time.monotonic()
            self._feed(iq)
            t_next += chunk / fs
            self._stop.wait(max(0.0, t_next - time.monotonic()))


def view_spectrum(full: np.ndarray, a: float, b: float) -> tuple[np.ndarray, float, float]:
    """The part [a, b] (fractions) of the full-resolution spectrum, in dBFS, reduced to at most DISPLAY_BINS points:
    zooming in shows the real FFT bins instead of the averaged overview. Returns (spectrum, from, to)."""
    n = full.size
    i0 = max(0, min(n - 2, int(math.floor(a * n))))
    i1 = max(i0 + 2, min(n, int(math.ceil(b * n))))
    seg = full[i0:i1]
    k = max(1, int(math.ceil(seg.size / DISPLAY_BINS)))
    m = (seg.size // k) * k
    seg = seg[:m].reshape(-1, k).mean(axis=1) if k > 1 else seg[:m]
    return (10 * np.log10(np.maximum(seg, 1e-20))).astype(np.float32), i0 / n, (i0 + m) / n


def overview_spectrum(full: np.ndarray, bins: int = 512) -> np.ndarray:
    """The whole span in dBFS, reduced to `bins` points (exactly 0..1: bins is a power of two like the FFT size)."""
    n = full.size
    k = max(1, n // bins)
    m = (n // k) * k
    seg = full[:m].reshape(-1, k).mean(axis=1) if k > 1 else full[:m]
    return (10 * np.log10(np.maximum(seg, 1e-20))).astype(np.float32)


# ---------------------------------------------------------------- fast display: Server-Sent Events on 127.0.0.1
class LiveServer:
    """Pushes the display frames (power, spectrum) to the page about 10 times per second: the chart is drawn in the
    browser (canvas), not by Streamlit, so it does not wait for a rerun. Only on 127.0.0.1."""

    def __init__(self, port: int = 0):
        import http.server
        srv = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.startswith("/set"):
                    from urllib.parse import parse_qs, urlparse
                    q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                    if "view" in q:                                  # zoom/pan: not a measurement parameter
                        try:
                            a, b = (float(x) for x in q["view"].split(":"))
                            srv.view = (max(0.0, min(a, b)), min(1.0, max(a, b)))
                            ok = True
                        except ValueError:
                            ok = False
                    else:
                        ok = apply_from_page(q)
                    self.send_response(200 if ok else 400)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"ok" if ok else b"no")
                    return
                if not self.path.startswith("/stream"):
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                seq = srv.seq
                try:
                    while True:
                        with srv.cond:
                            srv.cond.wait_for(lambda: srv.seq != seq, timeout=5.0)
                            new = [m for n, m in srv.msgs if n > seq] if srv.seq != seq else []
                            seq = srv.seq
                        out = "".join(f"data: {m}\n\n" for m in new) or ": ping\n\n"
                        self.wfile.write(out.encode())
                        self.wfile.flush()
                except Exception:
                    return

        self.cond = threading.Condition()
        self.view = (0.0, 1.0)            # part of the spectrum shown on the page (fractions): sent at full resolution
        self.proposal = None              # (offset, bw) of the band proposed by «Proponi banda pulita», drawn in green
        self.msgs: deque = deque(maxlen=50)
        self.seq = 0
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="noise-live").start()

    def publish(self, rad: "Radiometer", frames: list[dict]):
        p, fs = rad.params, rad.fs
        try:
            fc = float(rad.props.get("device_center_frequency") or 0)
        except (TypeError, ValueError):
            fc = 0.0
        ov = str(rad.props.get("overload", "")).lower() == "true"
        a, b = self.view
        for f in frames:
            sp, va, vb = view_spectrum(f.get("full"), a, b) if f.get("full") is not None else (f["spec"], 0.0, 1.0)
            ov_sp = None                     # zoomed: also a coarse whole-span row, so the waterfall never has gaps
            if f.get("full") is not None and (va > 0.0 or vb < 1.0):
                ov_sp = overview_spectrum(f["full"])
            m = json.dumps({"t": round(f["t"], 3), "p": None if f["p"] is None else round(f["p"], 4),
                            "r": None if f["r"] is None else round(f["r"], 4), "fc": fc, "fs": fs,
                            "bw": p.bw_hz, "off": p.offset_hz, "ov": ov, "demo": rad.demo, "dc": p.dc_hz,
                            "notch": p.notches, "allow": rad.allowed(), "va": va, "vb": vb, "prop": self.proposal,
                            "spec": [round(float(x), 1) for x in sp],
                            "sf": None if ov_sp is None else [round(float(x), 1) for x in ov_sp]}, separators=(",", ":"))
            with self.cond:
                self.seq += 1
                self.msgs.append((self.seq, m))
                self.cond.notify_all()


PARAMS_VER = 0                           # bumped when the page (canvas) changes the parameters


BW_STEPS_KHZ = tuple(range(1, 21)) + (50, 100, 200, 500, 1000)   # 1 kHz steps up to 20 kHz, then round (Ivan, 1/12)
START_BW_HZ = 100e3                      # width of the measurement band when the app starts
START_BW_DONE = False


def round_bw(bw_hz: float) -> float:
    """A width without odd decimals (Ivan, 1/12): always whole kHz, at least 1 kHz."""
    return max(1e3, round(bw_hz / 1e3) * 1e3)


def bw_steps_khz(max_khz: float, current_khz: float | None = None) -> list[float]:
    """The 1-2-5 widths (kHz) up to max_khz, plus the current width (rounded) when it is not one of them."""
    out = [float(v) for v in BW_STEPS_KHZ if v <= max_khz]
    if current_khz:
        c = round_bw(current_khz * 1e3) / 1e3
        if c not in out:
            out = sorted(out + [c])
    return out


def bw_step(bw_hz: float, up: bool, max_hz: float) -> float:
    """Next round 1-2-5 width above or below bw_hz (the − / + buttons by the band width)."""
    steps = [v * 1e3 for v in BW_STEPS_KHZ if v * 1e3 <= max_hz] or [BW_STEPS_KHZ[0] * 1e3]
    if up:
        return next((v for v in steps if v > bw_hz * 1.001), steps[-1])
    return next((v for v in reversed(steps) if v < bw_hz * 0.999), steps[0])


def apply_from_page(q: dict) -> bool:
    """Measurement band chosen on the spectrum (drag) or a notch added on a spur (right click), from the canvas:
    applied at once to the running reader and saved in EMELab's settings, like the boxes of «Parametri di misura»."""
    global PARAMS_VER
    rad = _RADIO
    if rad is None:
        return False
    d = rad.params.to_dict()
    try:
        if "bwstep" in q:                            # − / + by the width: next round width, same centre
            lo, hi = rad.allowed() or (-IF_EDGE * rad.fs, IF_EDGE * rad.fs)
            d["bw_hz"] = bw_step(float(d["bw_hz"]), q["bwstep"] == "up", hi - lo)
        elif "off" in q and "bw" in q:
            d["offset_hz"], d["bw_hz"] = round(float(q["off"]) / 100) * 100.0, max(round_bw(float(q["bw"])), 1000.0)
        elif "notch" in q:
            c, w = (float(x) for x in q["notch"].split(":"))
            d["notches"] = list(d.get("notches") or []) + [(c, max(w, 100.0))]
        elif "renotch" in q:                         # a notch edge dragged on the waterfall: new centre and width
            old, c, w = (float(x) for x in q["renotch"].split(":"))
            d["notches"] = [(c, max(w, 100.0)) if abs(float(n[0]) - old) <= 1.0 else n for n in (d.get("notches") or [])]
        elif "unnotch" in q:
            c = float(q["unnotch"])
            d["notches"] = [n for n in (d.get("notches") or []) if abs(float(n[0]) - c) > 1.0]
        elif "clear_notches" in q:
            d["notches"] = []
        else:
            return False
    except (ValueError, TypeError):
        return False
    p = Params.from_dict(d)
    rad.set_params(p)
    try:
        from . import settings as _s
        cfg = dict(_s.load_settings().get("noise") or {})
        cfg["params"] = p.to_dict()
        _s.save_settings(noise=cfg)
    except Exception:
        pass
    PARAMS_VER += 1
    return True


_LIVE: LiveServer | None = None
_LIVE_LOCK = threading.Lock()


def live() -> LiveServer:
    global _LIVE
    with _LIVE_LOCK:
        if _LIVE is None:
            try:
                _LIVE = LiveServer(LIVE_PORT)
            except OSError:
                _LIVE = LiveServer(0)          # port busy: any free one (the page asks for the port it is given)
        return _LIVE


LIVE_PORT = 8771

_RADIO: Radiometer | None = None


def radiometer(host: str, port: int, params: Params, demo: bool) -> Radiometer:
    """The one running reader, restarted when host/port/demo change; parameters are applied live."""
    global _RADIO
    r = _RADIO
    if r is not None and (r.host, r.port, r.demo) == (host, int(port), demo) and r.alive:
        if r.params != params:
            r.set_params(params)
        return r
    if r is not None:
        r.stop(3.0)                      # its «off» must not reach SDRconnect after the «on» of the new one
    _RADIO = Radiometer(host, port, params, demo)
    return _RADIO


def current() -> Radiometer | None:
    return _RADIO


def stop(wait_s: float = 0.0):
    global _RADIO
    if _RADIO is not None:
        _RADIO.stop(wait_s)
    _RADIO = None


@atexit.register
def shutdown():
    """EMELab closing: SDRconnect gets its IQ stream back."""
    stop(3.0)


def port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    """Does something answer on host:port (SDRconnect's WebSocket server)? Only a TCP connect, nothing is sent."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def live_state(host: str, port: int) -> dict:
    """For the Live status light (read-only, never starts the reader): is SDRconnect answering, is EMELab's
    reader connected, are IQ samples arriving."""
    rad = _RADIO
    measuring = bool(rad is not None and not rad.demo and rad.alive)
    iq_age = (time.monotonic() - rad.last_iq) if measuring and rad.last_iq else None
    return {"open": port_open(host, port), "measuring": measuring,
            "connected": bool(measuring and rad.connected), "iq_age_s": iq_age}


# ---------------------------------------------------------------- is SDRconnect installed? is there a newer one?
SDRCONNECT_PAGE = "https://www.sdrplay.com/sdrconnect/"
SDRCONNECT_DOWNLOAD = "https://sdrplay.com/download/sdrconnect-windows-x64/"
_VER_RE = r"current version is\s*v?(\d+(?:\.\d+){1,3})"


def _ver_tuple(v: str | None) -> tuple:
    import re
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


# ---------------------------------------------------------------- other programs connected to SDRconnect
def parse_netstat(text: str, port: int) -> set[int]:
    """PIDs of the programs with a connection TO SDRconnect's port (client side), from `netstat -ano`."""
    pids = set()
    for line in text.splitlines():
        f = line.split()
        if len(f) >= 5 and f[0].upper() == "TCP" and f[2].endswith(f":{port}") and not f[1].endswith(f":{port}"):
            if f[3].upper() == "ESTABLISHED":
                try:
                    pids.add(int(f[4]))
                except ValueError:
                    pass
    return pids


def other_clients(port: int = 5454) -> list[dict]:
    """Other programs connected to SDRconnect (Windows): [{pid, name}], this EMELab excluded. A program left open
    can keep the IQ stream for itself, and then SDRconnect sends it to nobody else."""
    if os.name != "nt":
        return []
    import subprocess
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10,
                             creationflags=flags).stdout
    except Exception:
        return []
    res = []
    for pid in sorted(parse_netstat(out, port) - {os.getpid()}):
        name = "?"
        try:
            t = subprocess.run(["tasklist", "/fi", f"PID eq {pid}", "/fo", "csv", "/nh"], capture_output=True,
                               text=True, timeout=10, creationflags=flags).stdout.strip()
            if t.startswith('"'):
                name = t.split('","')[0].strip('"')
        except Exception:
            pass
        res.append({"pid": pid, "name": name})
    return res


def is_emelab_process(name: str) -> bool:
    """Only EMELab's own Python may be closed from the page: never SDRconnect or other programs."""
    return name.lower() in ("python.exe", "pythonw.exe", "emelab.exe")


def close_process(pid: int) -> bool:
    import subprocess
    try:
        r = subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except Exception:
        return False


def installed() -> dict | None:
    """SDRconnect from the Windows «installed programs» list (registry, read only): {version, folder, exe}, or None.
    Also looks in the usual Program Files folder when the registry has no entry."""
    found = None
    try:
        import winreg
    except ImportError:                            # not Windows
        winreg = None
    if winreg is not None:
        roots = [(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                 (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
        for hive, path in roots:
            try:
                k = winreg.OpenKey(hive, path)
            except OSError:
                continue
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
                    name = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                except OSError:
                    continue
                if "sdrconnect" not in name.lower().replace(" ", ""):
                    continue
                def val(n):
                    try:
                        return str(winreg.QueryValueEx(sk, n)[0])
                    except OSError:
                        return ""
                found = {"name": name, "version": val("DisplayVersion"), "folder": val("InstallLocation")}
                break
            if found:
                break
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramW6432", ""),
                 os.environ.get("ProgramFiles(x86)", ""), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if not base:
            continue
        for sub in (os.path.join("SDRplay", "SDRconnect"), "SDRconnect"):
            folder = os.path.join(base, sub)
            if not os.path.isdir(folder):
                continue
            exes = sorted((f for f in os.listdir(folder) if f.lower().endswith(".exe") and "sdrconnect" in f.lower()),
                          key=lambda f: ("headless" in f.lower(), len(f)))
            exe = os.path.join(folder, exes[0]) if exes else ""
            ver = (found or {}).get("version") or (file_version(exe) if exe else "")
            return dict(found or {"name": "SDRconnect"}, version=ver, folder=folder, exe=exe)
    return found


def file_version(path: str) -> str:
    """Version written in a Windows .exe (file properties → Details), '' elsewhere or when missing."""
    try:
        import ctypes
        from ctypes import wintypes
        ver = ctypes.windll.version
        n = ver.GetFileVersionInfoSizeW(path, None)
        if not n:
            return ""
        buf = ctypes.create_string_buffer(n)
        ver.GetFileVersionInfoW(path, 0, n, buf)
        p, ln = ctypes.c_void_p(), wintypes.UINT()
        ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(ln))
        fi = ctypes.cast(p, ctypes.POINTER(wintypes.DWORD * 13)).contents
        ms, ls = fi[2], fi[3]                      # dwFileVersionMS / LS
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}" + (f".{ls & 0xFFFF}" if ls & 0xFFFF else "")
    except Exception:
        return ""


_LATEST: dict = {}


def latest_version(text: str | None = None, max_age_s: float = 12 * 3600) -> str | None:
    """Current SDRconnect version from sdrplay.com («The current version is 1.0.11»), checked at most twice a day
    (after a minute when the site did not answer)."""
    import re
    if text is None:
        if _LATEST and 0 <= time.time() - _LATEST["t"] < (max_age_s if _LATEST["v"] else 60):
            return _LATEST["v"]
        try:
            from .weather import _get
            text = _get(SDRCONNECT_PAGE, 8).decode("utf-8", "replace")
        except Exception:
            _LATEST.update(t=time.time(), v=None)
            return None
    m = re.search(_VER_RE, re.sub(r"<[^>]+>", " ", text), re.I)
    v = m.group(1) if m else None
    _LATEST.update(t=time.time(), v=v)
    return v


def newer_available(inst: str | None, latest: str | None) -> bool:
    return bool(inst and latest and _ver_tuple(latest) > _ver_tuple(inst))
