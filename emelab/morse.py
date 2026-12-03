# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Morse code table and timing (from CWKey). synth() makes test audio only: it is never a source in the app."""
from __future__ import annotations

import numpy as np

CODE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
    "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.", "/": "-..-.", "?": "..--..", ".": ".-.-.-", ",": "--..--", "=": "-...-",
}


def keying(text: str, wpm: float) -> list[tuple[bool, float]]:
    """(key down?, seconds) segments of a text at «wpm» (PARIS: dot = 1.2/wpm s)."""
    dot = 1.2 / wpm
    out: list[tuple[bool, float]] = []
    for w, word in enumerate(text.upper().split()):
        if w:
            out.append((False, 7 * dot))
        for c, ch in enumerate(word):
            sym = CODE.get(ch)
            if not sym:
                continue
            if c:
                out.append((False, 3 * dot))
            for e, el in enumerate(sym):
                if e:
                    out.append((False, dot))
                out.append((True, dot if el == "." else 3 * dot))
    return out


def seconds(text: str, wpm: float) -> float:
    """Time to send a text at «wpm» (to fit a macro in a T/R period)."""
    return sum(d for _, d in keying(text, wpm))


def synth(text: str, wpm: float = 15, pitch: float = 700, fs: int = 3200, snr_db: float | None = None,
          lead_s: float = 0.5, tail_s: float = 1.0, rise_ms: float = 5, seed: int = 1, spread_hz: float = 0.0) -> np.ndarray:
    """CW test audio. snr_db in 500 Hz; spread_hz > 0 adds random phase/amplitude fading (EME-like)."""
    rng = np.random.default_rng(seed)
    segs = [(False, lead_s)] + keying(text, wpm) + [(False, tail_s)]
    n = int(sum(d for _, d in segs) * fs) + 1
    env = np.zeros(n)
    t = 0.0
    for on, d in segs:
        a, b = int(t * fs), min(n, int((t + d) * fs))
        if on:
            env[a:b] = 1.0
        t += d
    r = max(1, int(rise_ms * fs / 1000))
    env = np.convolve(env, np.ones(r) / r, mode="same")
    tt = np.arange(n) / fs
    if spread_hz > 0:
        # narrow-band complex noise of width spread_hz around the pitch: Rayleigh fading and a spread spectrum
        k = max(1, int(fs / spread_hz))
        z = rng.standard_normal(n) + 1j * rng.standard_normal(n)
        z = np.convolve(z, np.ones(k) / np.sqrt(k), mode="same")
        z /= np.sqrt(np.mean(np.abs(z) ** 2))
        x = 0.5 * env * np.real(z * np.exp(2j * np.pi * pitch * tt)) * np.sqrt(2)
    else:
        x = 0.5 * env * np.sin(2 * np.pi * pitch * tt)
    if snr_db is not None:
        p_sig = 0.5 ** 2 / 2
        # noise power in 500 Hz → total noise power over fs/2
        p_noise = p_sig / 10 ** (snr_db / 10) * (fs / 2) / 500
        x = x + rng.standard_normal(n) * np.sqrt(p_noise)
    return x.astype(np.float32)
