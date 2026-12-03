# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
# Port to Python of CWKey's DeepCw.cs (github.com/IZ0JNY/HF-Sun-SDR, GPL-3.0-or-later), itself a port of the DeepCW
# reference (github.com/e04/deepcw-engine, MIT, Copyright (c) 2026 e04). Model: data/deepcw/model_narrow.onnx (MIT).
"""DeepCW: CW decoding with a neural network (CTC output), as in CWKey.

Input: spectrogram at 3200 Hz, FFT of 256 points (12.5 Hz rows) every 48 samples (15 ms), normalised on the noise;
output: one column of probabilities every 30 ms over 41 characters plus the «blank». The «narrow» model looks only at
3 rows (37.5 Hz) around the signal. DeepCwStream keeps the last 12 s, runs the model every step (0.25 s) and stitches
the probabilities of the overlapping windows; text becomes final when stable (about 2 s), the pending text of the last
2 s is available at once (grey in the CW tab)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SAMPLE_RATE = 3200
FFT_LENGTH = 256
HOP_LENGTH = 48
OUTPUT_STRIDE = 2
BIN_HZ = SAMPLE_RATE / FFT_LENGTH            # 12.5 Hz
CHARS = ",./0123456789?ABCDEFGHIJKLMNOPQRSTUVWXYZ "
BLANK = 41
CLASSES = 42
SPACE = 40

MODEL_DIR = Path(__file__).with_name("data") / "deepcw"


class DeepCwModel:
    """The ONNX network (onnxruntime). bins = 3 for «narrow»."""

    def __init__(self, path: Path | str | None = None, bins: int = 3):
        import onnxruntime as ort
        self.path = str(path or MODEL_DIR / "model_narrow.onnx")
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(self.path, so, providers=["CPUExecutionProvider"])
        self.bins = bins

    @property
    def narrow(self) -> bool:
        return self.bins == 3

    def run(self, spec: np.ndarray) -> np.ndarray:
        """Spectrogram [frames × bins] → logits [out_frames × 42]."""
        x = np.ascontiguousarray(spec, dtype=np.float32)[None, None, :, :]
        return self.session.run(None, {"spectrogram": x})[0][0]


_MODEL: DeepCwModel | None = None


def load_model() -> DeepCwModel | None:
    """The bundled narrow model, loaded once; None if onnxruntime or the file is missing."""
    global _MODEL
    if _MODEL is None:
        try:
            _MODEL = DeepCwModel()
        except Exception:
            return None
    return _MODEL


@dataclass(frozen=True)
class Span:
    char: str
    start: int
    end: int


def _log_softmax(a: np.ndarray) -> np.ndarray:
    mx = a.max(axis=-1, keepdims=True)
    return a - (mx + np.log(np.exp(a - mx).sum(axis=-1, keepdims=True)))


def _smooth(v: float) -> float:
    t = min(1.0, max(0.0, v))
    return t * t * (3 - 2 * t)


class Stitcher:
    """Stitches the probabilities of the overlapping windows and decodes CTC (as PosteriorStitcher)."""
    HOP = HOP_LENGTH * OUTPUT_STRIDE                     # 96 samples = 30 ms
    FPS = SAMPLE_RATE / HOP
    MAX_SEGMENT_SAMPLES = int(12 * SAMPLE_RATE)
    LEFT_CONTEXT = round(4.0 * FPS)
    FREEZE_GUARD = round(2.0 * FPS)
    WORD_BOUNDARY = math.ceil(134.0 / OUTPUT_STRIDE)

    def __init__(self):
        self.reset()

    def reset(self):
        self.row_base = 0
        self.sums: list[np.ndarray] = []
        self.weights: list[float] = []
        self.covered = self.frozen = self.committed = 0
        self.prev_sym = 0                                # 0 none, 1 character, 2 space
        self.blank_frames = 0
        self.has_text = False
        self.pending: list[Span] = []
        self.pending_text = ""

    @property
    def context_start_frame(self) -> int:
        return max(0, self.frozen - self.LEFT_CONTEXT)

    def window_start_frame(self, end_sample: int) -> int:
        return max(self.context_start_frame, math.ceil((end_sample - self.MAX_SEGMENT_SAMPLES) / self.HOP))

    def add_window(self, start: int, logits: np.ndarray, final: bool):
        T = len(logits)
        if T <= 0:
            if final:
                self.frozen = self.covered
            return
        end = start + T
        while self.row_base + len(self.weights) < end:
            self.sums.append(np.zeros(CLASSES, np.float32))
            self.weights.append(0.0)
        lp = _log_softmax(np.asarray(logits, np.float32))
        # one-step dilation: every character also counts in the neighbouring columns (the blank does not)
        dl = lp.copy()
        if T > 1:
            nb = np.maximum(np.vstack([lp[:1] * 0 - np.inf, lp[:-1]]), np.vstack([lp[1:], lp[:1] * 0 - np.inf]))
            chars = np.arange(CLASSES) != BLANK
            dl[:, chars] = np.maximum(lp[:, chars], nb[:, chars])
        dl = _log_softmax(dl)
        for f in range(max(0, self.frozen - start), T):
            left = math.inf if start == 0 else f / self.FPS
            right = math.inf if final else (T - 1 - f) / self.FPS
            w = max(1e-3, _smooth(left / 2.0) * _smooth(right / 1.0))
            row = start + f - self.row_base
            if row < 0:
                continue
            self.sums[row] += w * dl[f]
            self.weights[row] += w
        self.covered = max(self.covered, end)
        self.frozen = self.covered if final else max(self.frozen, end - self.FREEZE_GUARD)

    def take(self, final: bool) -> tuple[str, list[Span], bool]:
        start = self.committed
        n = self.covered - start
        if n <= 0:
            return "", [], False
        starts_word = not self.has_text or self.prev_sym == 2
        argmax = np.full(n, BLANK, dtype=np.int64)
        for i in range(n):
            row = start + i - self.row_base
            w = self.weights[row] if 0 <= row < len(self.weights) else 0.0
            if w > 0:
                argmax[i] = int(np.argmax(self.sums[row] / w))
        idx = argmax.copy()
        # long pauses without characters = space between words
        previous = -2 if self.prev_sym == 1 else (SPACE if self.prev_sym == 2 else -1)
        f = 0
        while f < n:
            if idx[f] != BLANK:
                previous = int(idx[f])
                f += 1
                continue
            rs = f
            while f < n and idx[f] == BLANK:
                f += 1
            following = int(idx[f]) if f < n else -1
            run_len = f - rs + (self.blank_frames if rs == 0 else 0)
            if run_len >= self.WORD_BOUNDARY and previous not in (-1, SPACE) and following >= 0 and following != SPACE:
                idx[rs:f] = SPACE
        spans: list[Span] = []
        prev_index, active = -1, -1
        for f in range(n):
            c = int(idx[f])
            if c == BLANK:
                prev_index, active = -1, -1
                continue
            if c == prev_index:
                if active >= 0:
                    s = spans[active]
                    spans[active] = Span(s.char, s.start, start + f)
                continue
            prev_index = c
            if c >= len(CHARS):
                active = -1
                continue
            spans.append(Span(CHARS[c], start + f, start + f))
            active = len(spans) - 1
        limit = math.inf if final else self.frozen
        cc = 0
        for i, s in enumerate(spans):
            if s.end + 1 >= limit:
                break
            if s.char != " ":
                cc = i + 1
        text, prepend = "", False
        committed = spans[:cc]
        if cc > 0:
            text, prepend = self._lane_text(committed, starts_word)
            self.has_text = True
            self.committed = spans[cc - 1].end + 1
            self.prev_sym, self.blank_frames = 1, 0
        next_start = math.inf
        for s in spans[cc:]:
            if s.char != " ":
                next_start = s.start
                break
        release = min(self.covered if final else self.frozen, next_start) - 1
        ps, bf = self.prev_sym, self.blank_frames
        f = self.committed
        while f < release:
            if argmax[f - start] == SPACE:
                ps, bf = 2, 0
            else:
                bf += 1
            f += 1
        if release > self.committed:
            self.prev_sym, self.blank_frames, self.committed = ps, bf, int(release)
        drop = min(self.committed - self.row_base, len(self.weights))
        if drop > 0:
            del self.sums[:drop]
            del self.weights[:drop]
            self.row_base += drop
        # text still pending (the last 2 s): shown at once, may still change
        self.pending = [s for s in spans[cc:] if s.end >= self.committed]
        pt, lead = self._lane_text(self.pending, self.prev_sym == 2)
        self.pending_text = " " + pt if lead and self.has_text and pt else pt
        return text, committed, prepend

    @staticmethod
    def _lane_text(spans: list[Span], prepend: bool) -> tuple[str, bool]:
        out: list[str] = []
        lead, pend = prepend, False
        for s in spans:
            if s.char == " ":
                if not out:
                    lead = True
                else:
                    pend = True
                continue
            if pend:
                out.append(" ")
                pend = False
            out.append(s.char)
        return "".join(out), lead


class DeepCwStream:
    """Continuous decoding of one signal: audio at 3200 Hz in, final text and pending text out.

    on_text(text, chars) gets the final text (chars = [(char, seconds from the start of the stream)]);
    on_pending(text, chars) the provisional text of the last ~2 s, replacing the previous one."""
    MIN_PENDING_SECONDS = 2.0

    def __init__(self, model: DeepCwModel, target_hz: float = 700.0, step_seconds: float = 0.25,
                 on_text=None, on_pending=None):
        self.model = model
        self.st = Stitcher()
        self.buf = np.zeros(SAMPLE_RATE * 20, np.float32)
        self.total = 0
        self.step = int(step_seconds * SAMPLE_RATE)
        self.next_end = int(self.MIN_PENDING_SECONDS * SAMPLE_RATE)
        self._target = float("nan")
        self._tables_for = float("nan")
        self.target_hz = target_hz
        self.on_text, self.on_pending = on_text, on_pending
        self.transcript: list[str] = []
        self.last_run_ms = 0.0

    @property
    def target_hz(self) -> float:
        return self._target

    @target_hz.setter
    def target_hz(self, v: float):
        v = float(v)
        if not abs(v - self._target) <= 0.01:
            self._target = v

    def reset(self):
        self.st.reset()
        self.total = 0
        self.next_end = int(self.MIN_PENDING_SECONDS * SAMPLE_RATE)
        self.transcript.clear()

    def process(self, x: np.ndarray):
        """Audio at 3200 Hz (any length): runs the model each time a step boundary is crossed."""
        x = np.asarray(x, np.float32)
        i = 0
        L = len(self.buf)
        while i < len(x):
            k = min(len(x) - i, self.next_end - self.total) if self.next_end > self.total else 0
            if k > 0:
                p = self.total % L
                a = min(k, L - p)
                self.buf[p:p + a] = x[i:i + a]
                if a < k:
                    self.buf[:k - a] = x[i + a:i + k]
                self.total += k
                i += k
            if self.total >= self.next_end:
                self._run_window(self.st.window_start_frame(self.total), self.total, False)
                self.next_end += self.step

    def flush(self):
        """Decodes what is left (end of a file)."""
        while True:
            start = self.st.context_start_frame
            end = min(self.total, start * Stitcher.HOP + Stitcher.MAX_SEGMENT_SAMPLES)
            final = end >= self.total
            self._run_window(start, end, final)
            if final:
                return

    # -- spectrogram ---------------------------------------------------------------------------------------------
    def _tables(self):
        if self._tables_for == self._target:
            return
        bins = self.model.bins
        center = bins // 2
        half = center
        d = np.arange(-half, half + 1)
        self._row_index = center + d
        f = self._target + d * BIN_HZ
        n = np.arange(FFT_LENGTH)
        win = 0.5 - 0.5 * np.cos(2 * np.pi * n / FFT_LENGTH)
        w = 2 * np.pi * f[:, None] / SAMPLE_RATE
        self._cos = (win * np.cos(w * n)).astype(np.float32)
        self._sin = (win * np.sin(w * n)).astype(np.float32)
        self._tables_for = self._target

    def spectrogram(self, audio: np.ndarray) -> np.ndarray:
        """Centred spectrogram (reflected edges), normalised as «noise_q90_log1p»."""
        self._tables()
        pad = FFT_LENGTH // 2
        p = np.pad(np.asarray(audio, np.float32), pad, mode="reflect")
        frames = 1 + (len(p) - FFT_LENGTH) // HOP_LENGTH
        fr = np.lib.stride_tricks.as_strided(p, shape=(frames, FFT_LENGTH),
                                             strides=(p.strides[0] * HOP_LENGTH, p.strides[0]))
        m = np.sqrt((fr @ self._cos.T) ** 2 + (fr @ self._sin.T) ** 2)        # frames × rows
        spec = np.zeros((frames, self.model.bins), np.float32)
        spec[:, self._row_index] = m
        pop = np.sort(m.ravel())
        q = 0.9
        rayleigh = math.sqrt(-2 * math.log(1 - q))
        noise = max(pop[int(math.floor(q * (len(pop) - 1)))] / rayleigh, pop[-1] * 1e-3, 1e-5)
        return np.log1p(spec / noise).astype(np.float32)

    def _run_window(self, start_frame: int, end_sample: int, final: bool):
        import time
        start_sample = start_frame * Stitcher.HOP
        start_sample = max(start_sample, self.total - len(self.buf) + 1)
        n = end_sample - start_sample
        if n <= FFT_LENGTH:
            return
        idx = np.arange(start_sample, end_sample) % len(self.buf)
        seg = self.buf[idx]
        t0 = time.perf_counter()
        logits = self.model.run(self.spectrogram(seg))
        self.last_run_ms = (time.perf_counter() - t0) * 1000
        self.st.add_window(start_sample // Stitcher.HOP, logits, final)
        text, spans, prepend = self.st.take(final)
        sec = Stitcher.HOP / SAMPLE_RATE
        if text:
            s = (" " if prepend and self.transcript else "") + text
            self.transcript.append(s)
            if self.on_text:
                try:
                    self.on_text(s, [(sp.char, sp.start * sec) for sp in spans if sp.char != " "])
                except Exception:
                    pass
        if self.on_pending:
            try:
                self.on_pending(self.st.pending_text, [(sp.char, sp.start * sec) for sp in self.st.pending if sp.char != " "])
            except Exception:
                pass

    @property
    def text(self) -> str:
        return "".join(self.transcript)


def decode(audio: np.ndarray, target_hz: float, model: DeepCwModel | None = None) -> str:
    """Whole recording at 3200 Hz → text (tests, «decode a .wav»)."""
    m = model or load_model()
    s = DeepCwStream(m, target_hz)
    for i in range(0, len(audio), 800):
        s.process(audio[i:i + 800])
    s.flush()
    return " ".join(s.text.split())


class EmeTone:
    """EME pre-filter for DeepCW («tono ricostruito»): on EME the Moon's libration spreads the tone over 10–300 Hz and
    makes it fade many times per second, which DeepCW (37 Hz wide, trained on clean tones) reads as broken signs.
    Here the band around the signal (spread + margin) is mixed to 0 Hz, its power is smoothed over a fraction of a dot
    and its square root re-modulates a clean tone at the same frequency: same keying, no spread. Streaming and causal
    (about 30 ms of delay). Only the decoder input: the waterfall always shows the real audio."""

    def __init__(self, target_hz: float = 700.0, bw_hz: float = 40.0, smooth_ms: float = 40.0, fs: int = SAMPLE_RATE):
        self.fs = fs
        self.n = 0
        self._cfg = None
        self.target_hz, self.bw_hz, self.smooth_ms = float(target_hz), float(bw_hz), float(smooth_ms)
        self._setup()

    def _setup(self):
        from scipy import signal
        cfg = (round(self.bw_hz, 1), round(self.smooth_ms, 1))
        if cfg == self._cfg:
            return
        self._cfg = cfg
        bw = min(max(self.bw_hz, 10.0), 0.8 * self.fs)
        self._sos = signal.butter(4, bw / 2 / (self.fs / 2), output="sos")
        self._zi = np.zeros((self._sos.shape[0], 2), complex)
        self._k = max(1, int(self.smooth_ms * self.fs / 1000))
        self._tail = np.zeros(self._k - 1)

    def configure(self, target_hz: float | None = None, bw_hz: float | None = None, smooth_ms: float | None = None):
        if target_hz is not None:
            self.target_hz = float(target_hz)
        if bw_hz is not None:
            self.bw_hz = float(bw_hz)
        if smooth_ms is not None:
            self.smooth_ms = float(smooth_ms)
        self._setup()

    def process(self, x: np.ndarray) -> np.ndarray:
        from scipy import signal
        x = np.asarray(x, np.float64)
        if not len(x):
            return x.astype(np.float32)
        t = (self.n + np.arange(len(x))) / self.fs
        lo = np.exp(-2j * np.pi * self.target_hz * t)
        zb, self._zi = signal.sosfilt(self._sos, x * lo, zi=self._zi)
        p = np.concatenate([self._tail, np.abs(zb) ** 2])
        c = np.cumsum(np.concatenate([[0.0], p]))
        sm = (c[self._k:] - c[:-self._k]) / self._k
        self._tail = p[len(p) - (self._k - 1):] if self._k > 1 else np.zeros(0)
        self.n += len(x)
        return (np.sqrt(np.maximum(sm, 0)) * np.sin(2 * np.pi * self.target_hz * t) * 2.0).astype(np.float32)


def eme_bw(spread_hz: float | None) -> float:
    """Pre-filter band for a Doppler spread: the spread plus a margin for the residual frequency error."""
    s = max(0.0, float(spread_hz or 0.0))
    return max(30.0, 1.5 * s + 15.0)
