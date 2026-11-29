# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Frequency error of the own station per band, estimated from what WSJT-X already writes.

Every Q65 decode in ALL.TXT carries the audio frequency DF of the received signal. With the dial on the band
(USB) and the partner transmitting at the agreed audio frequency (the Rx frequency of the band preset), DF is

    DF = nominal + Doppler not corrected + ε_partner − δ_me

where the Doppler of each leg (station → Moon) is removed by the station itself when it uses CFOM in WSJT-X
(Constant Frequency On Moon), ε_partner is the partner's transmit error and δ_me the error of my receiving
chain (how much higher than the dial my receiver is really tuned). Over many different partners their ε average
out: the median of the residuals of many stations is −δ_me. It is an ESTIMATE (presunto): it assumes the partners
transmit on the nominal audio frequency and correct their own Doppler; stations marked as references (GPS-locked
beacons, stations known to be on frequency) give a better one.

Own echoes (WSJT-X Echo mode, all_echo.txt) do NOT show δ_me: transmitter and receiver use the same reference, so
its error cancels in the echo. A non-zero echo DF means a difference between transmit and receive (split, RIT/XIT,
a different Tx offset) or a wrong Doppler correction.

A carrier of known frequency (a harmonic of the GPSDO, a beacon) recorded in a WAV gives δ_me directly.

Across bands the error splits in a part constant in Hz (the IF radio at 144 MHz: same Hz on every band) and a part
proportional to the LO frequency (the transverter LO, multiplied from its reference): E = a + b·f_LO."""
from __future__ import annotations

import io
import math
import statistics as _stat
from datetime import datetime, timedelta, timezone

from . import astro, stations

IF_MHZ = 144.0
BAND_MHZ = {"10G": 10368.0, "24G": 24048.0, "47G": 47088.0, "76G": 76032.0, "122G": 122250.0, "134G": 134928.0}
DOPPLER_MODES = ("CFOM", "None")          # what a station does with its own leg (WSJT-X Astro window)
WINDOW_HZ = 400.0                         # residuals farther than this: the partner was on another audio frequency
MIN_PER_STATION = 1
GPSDO_MAX_MHZ = 810.0                     # Leo Bodnar mini: output 400 Hz … 810 MHz (presunto, see the manual)


def lo_mhz(band: str) -> float:
    """Transverter LO for the 144 MHz IF (10368 → 10224 MHz)."""
    return BAND_MHZ[band] - IF_MHZ


def _t(x) -> datetime:
    if isinstance(x, datetime):
        return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
    return datetime.strptime(str(x).replace("Z", "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ Doppler of one leg
_LEG: dict = {}


def leg_hz_per_ghz(t: datetime, lat: float, lon: float, h_m: float = 0.0) -> float:
    """One-way Doppler station ↔ Moon centre at 1 GHz (Hz; + = approaching). The sum of the two legs is the
    Doppler of the whole path (astro.mutual); a station on CFOM removes its own leg."""
    key = (round(lat, 3), round(lon, 3), round(h_m), t.replace(microsecond=0))
    v = _LEG.get(key)
    if v is None:
        _, vr, _ = astro._apparent_rotation(astro.utc(t), lat, lon, h_m)
        v = -vr / astro.C_KM_S * 1e9
        if len(_LEG) > 200_000:
            _LEG.clear()
        _LEG[key] = v
    return v


def mid_time(utc, mode: str | None) -> datetime:
    """Centre of the transmission: start of the period + ~40 % of the T/R length (Q65-60: +24 s)."""
    tr = 60
    m = (mode or "").upper().replace("Q65", "").strip("-")
    if m[:-1].isdigit():
        tr = int(m[:-1])
    return _t(utc) + timedelta(seconds=0.4 * tr)


# ------------------------------------------------------------------ robust statistics
def mad(xs) -> float:
    if len(xs) < 2:
        return 0.0
    m = _stat.median(xs)
    return 1.4826 * _stat.median([abs(x - m) for x in xs])


def _slope(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = _stat.fmean(xs), _stat.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else None


# ------------------------------------------------------------------ residuals
def residuals(decodes: list[dict], me: dict, locator_of=None, nominal=None, my_doppler="CFOM", dx_doppler="CFOM",
              window_hz: float = WINDOW_HZ, my_call: str | None = None, worked: set | None = None) -> list[dict]:
    """One row per usable decode: {utc, band, call, df, nominal, dop_me, dop_dx, removed, residual, to_me, qso}.

    decodes: database rows (utc, call, grid, df, mode, band, message); me: {lat, lon, height_m}; locator_of(call) →
    locator from 👥 Stazioni EME / CALL3.TXT when the decode has none; nominal(band) → expected audio Hz;
    my_doppler / dx_doppler: "CFOM" (the station removes its own leg) or "None"; my_doppler may be a dict per band."""
    if not me or me.get("lat") is None:
        return []
    nominal = nominal or (lambda b: 1000.0)
    my = (my_call or "").upper()
    worked = worked or set()
    lat, lon, h = float(me["lat"]), float(me["lon"]), float(me.get("height_m") or 0.0)
    locs: dict = {}
    out = []
    for r in decodes:
        b, call, df = r.get("band"), r.get("call"), r.get("df")
        if b not in BAND_MHZ or not call or df is None:
            continue
        if call not in locs:
            g = (r.get("grid") or "").strip()
            if len(g) < 4 and locator_of:
                try:
                    g = (locator_of(call) or "").strip()
                except Exception:
                    g = ""
            try:
                locs[call] = astro.locator_to_latlon(g) if len(g) >= 4 else None
            except Exception:
                locs[call] = None
        elif not locs[call] and len((r.get("grid") or "")) >= 4:
            try:
                locs[call] = astro.locator_to_latlon(r["grid"])
            except Exception:
                pass
        dx = locs.get(call)
        if dx is None:
            continue
        t = mid_time(r["utc"], r.get("mode"))
        ghz = BAND_MHZ[b] / 1000
        dop_me = leg_hz_per_ghz(t, lat, lon, h) * ghz
        dop_dx = leg_hz_per_ghz(t, dx[0], dx[1]) * ghz
        mine = my_doppler.get(b, "CFOM") if isinstance(my_doppler, dict) else my_doppler
        removed = (0.0 if mine == "CFOM" else dop_me) + (0.0 if dx_doppler == "CFOM" else dop_dx)
        nom = float(nominal(b))
        res = float(df) - nom - removed
        if abs(res) > window_hz:
            continue
        msg = (r.get("message") or "").upper().split()
        out.append({"utc": _t(r["utc"]), "band": b, "call": call, "df": float(df), "nominal": nom, "dop_me": dop_me,
                    "dop_dx": dop_dx, "removed": removed, "residual": res, "snr": r.get("snr"),
                    "to_me": bool(my) and msg[:1] == [my], "qso": (call, b) in worked})
    return out


def estimate(res: list[dict], refs=(), only_to_me: bool = False) -> dict:
    """Per band: the estimated error of my receiving chain E = −median of the per-station medians (Hz; + = my
    receiver is tuned higher than the dial says: signals appear lower). refs: calls known to be on frequency."""
    refs = {c.upper() for c in refs}
    out = {}
    for b in sorted({r["band"] for r in res}, key=lambda k: BAND_MHZ.get(k, 9e9)):
        rb = [r for r in res if r["band"] == b and (not only_to_me or r["to_me"] or r["qso"])]
        if not rb:
            continue
        per = {}
        for r in rb:
            per.setdefault(r["call"], []).append(r["residual"])
        meds = {c: _stat.median(v) for c, v in per.items() if len(v) >= MIN_PER_STATION}
        if not meds:
            continue
        vals = list(meds.values())
        e = -_stat.median(vals)
        spread = mad(vals) if len(vals) >= 3 else (max(abs(v + e) for v in vals) if len(vals) > 1 else None)
        unc = (1.253 * spread / math.sqrt(len(vals))) if spread else None
        ref = [x for c in meds if c in refs for x in per[c]]
        e_ref = -_stat.median(ref) if ref else None
        out[b] = {"band": b, "error_hz": e, "uncertainty_hz": unc, "spread_hz": spread, "n": len(rb),
                  "stations": len(meds), "ppb": e / (BAND_MHZ[b] / 1000), "error_ref_hz": e_ref, "n_ref": len(ref),
                  "per_station": sorted(({"call": c, "median": meds[c], "n": len(per[c]),
                                          "partner_hz": meds[c] + e} for c in meds), key=lambda x: -x["n"]),
                  "first": min(r["utc"] for r in rb), "last": max(r["utc"] for r in rb), "few": len(meds) < 3}
    return out


def doppler_check(res: list[dict], band: str) -> dict | None:
    """Does the residual follow the Doppler? Slope of residual vs each leg (≈ 0 if the Doppler correction assumed is
    right, ≈ ±1 if a leg is corrected differently from what was assumed). Only with > 100 Hz of Doppler range."""
    rb = [r for r in res if r["band"] == band]
    out = {}
    for k in ("dop_me", "dop_dx"):
        xs = [r[k] for r in rb]
        if len(xs) >= 10 and max(xs) - min(xs) > 100:
            out[k] = _slope(xs, [r["residual"] for r in rb])
    return out or None


def by_session(res: list[dict], gap_min: float = 45.0) -> list[dict]:
    """Per band and operating session: median error, its drift (Hz/h) and the warm-up (minutes from the start)."""
    out = []
    for b in sorted({r["band"] for r in res}, key=lambda k: BAND_MHZ.get(k, 9e9)):
        rb = sorted((r for r in res if r["band"] == b), key=lambda r: r["utc"])
        cur = []
        for r in rb + [None]:
            if cur and (r is None or (r["utc"] - cur[-1]["utc"]).total_seconds() > gap_min * 60):
                t0 = cur[0]["utc"]
                xs = [(x["utc"] - t0).total_seconds() / 3600 for x in cur]
                k = _slope(xs, [-x["residual"] for x in cur]) if xs[-1] - xs[0] > 0.25 else None
                out.append({"band": b, "start": t0, "end": cur[-1]["utc"], "n": len(cur),
                            "stations": len({x["call"] for x in cur}),
                            "error_hz": -_stat.median([x["residual"] for x in cur]), "drift_hz_h": k})
                cur = []
            if r is not None:
                cur.append(r)
    return out


def split_if_lo(est: dict) -> dict | None:
    """E = a + b·f_LO over the bands measured: a (Hz) = the IF radio, b (Hz/GHz = ppb) = the transverter LOs (same
    reference). Needs two bands; with more it is a least-squares fit."""
    pts = [(lo_mhz(b) / 1000, v["error_hz"]) for b, v in est.items() if v["stations"] >= 2]
    if len(pts) < 2:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    k = _slope(xs, ys) if len(pts) >= 3 else (ys[1] - ys[0]) / (xs[1] - xs[0])
    if k is None:
        return None
    a = _stat.fmean(ys) - k * _stat.fmean(xs)
    return {"if_hz": a, "if_ppm": a / IF_MHZ, "lo_ppb": k, "bands": len(pts)}


# ------------------------------------------------------------------ own echoes (all_echo.txt)
def echo_band(row: dict, me: dict) -> str | None:
    """The band of an echo cycle (all_echo.txt has no frequency): its Doppler divided by the own-echo Doppler per GHz
    at that time; None when the Moon's Doppler is too small to tell."""
    try:
        per_ghz = 2 * leg_hz_per_ghz(row["utc"], float(me["lat"]), float(me["lon"]), float(me.get("height_m") or 0.0))
    except Exception:
        return None
    if abs(per_ghz) < 40 or not row.get("doppler_hz"):
        return None
    ghz = row["doppler_hz"] / per_ghz
    best = min(BAND_MHZ, key=lambda b: abs(BAND_MHZ[b] / 1000 - ghz))
    return best if abs(BAND_MHZ[best] / 1000 - ghz) < 0.15 * BAND_MHZ[best] / 1000 else None


def echo_summary(rows: list[dict], me: dict, default_band: str | None = None) -> dict:
    """Echo DF per band (only cycles with an echo): median, spread, last values."""
    out = {}
    for r in rows:
        if r.get("snr_db") is None or r["snr_db"] <= -90:
            continue
        b = echo_band(r, me) or default_band
        if not b:
            continue
        out.setdefault(b, []).append(r)
    return {b: {"n": len(v), "df_median": _stat.median([x["df_hz"] for x in v]), "df_spread": mad([x["df_hz"] for x in v]),
                "first": v[0]["utc"], "last": v[-1]["utc"], "rows": v} for b, v in out.items()}


# ------------------------------------------------------------------ a carrier of known frequency in a WAV
def wav_carrier(data: bytes, seg_s: float = 5.0) -> dict:
    """Frequency of the strongest carrier (above 100 Hz) in a WAV, to a fraction of a hertz: whole-file FFT with
    zero padding and parabolic interpolation, plus the frequency every seg_s seconds (its drift)."""
    import wave

    import numpy as np
    with wave.open(io.BytesIO(data)) as w:
        fs, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError("serve un WAV PCM a 16 bit")
    x = np.frombuffer(raw, dtype="<i2").astype(float)
    if ch > 1:
        x = x.reshape(-1, ch)[:, 0]
    if len(x) < fs:
        raise ValueError("registrazione troppo corta")

    def peak(seg, pad=4):
        nfft = 1 << int(math.ceil(math.log2(len(seg) * pad)))
        win = np.hanning(len(seg))
        sp = np.abs(np.fft.rfft((seg - seg.mean()) * win, nfft))
        df = fs / nfft
        lo = int(100 / df)
        i = int(np.argmax(sp[lo:])) + lo
        if 0 < i < len(sp) - 1:
            a, b, c = np.log(sp[i - 1] + 1e-12), np.log(sp[i] + 1e-12), np.log(sp[i + 1] + 1e-12)
            d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else 0.0
        else:
            d = 0.0
        snr = 20 * math.log10(sp[i] / (float(np.median(sp[lo:])) + 1e-12))
        return (i + d) * df, snr

    f0, snr = peak(x[: int(fs * 120)])                 # at most 2 minutes for the main estimate
    nseg = int(fs * seg_s)
    track = []
    for k in range(0, len(x) - nseg + 1, nseg):
        f, s = peak(x[k:k + nseg], pad=8)
        if abs(f - f0) < 50:
            track.append((k / fs, f))
    drift = None
    if len(track) >= 3:
        drift = _slope([t / 60 for t, _ in track], [f for _, f in track])
    return {"f_hz": float(f0), "snr_db": float(snr), "seconds": len(x) / fs, "fs": fs, "track": track,
            "drift_hz_min": drift, "spread_hz": (max(f for _, f in track) - min(f for _, f in track)) if track else None}


def marker_options(band: str, max_mhz: float = GPSDO_MAX_MHZ, n_max: int = 120) -> list[dict]:
    """GPSDO output frequencies (integer kHz, ≤ max_mhz) whose harmonic N lands exactly on the band's calling
    frequency: a marker of exactly known frequency. Lowest N first (the strongest harmonic)."""
    rf_khz = round(BAND_MHZ[band] * 1000)
    out = []
    for n in range(2, n_max + 1):
        if rf_khz % n == 0 and rf_khz / n <= max_mhz * 1000:
            out.append({"n": n, "out_mhz": rf_khz / n / 1000, "rf_mhz": rf_khz / 1000})
        if len(out) >= 4:
            break
    return out


def wsjtx_offset_mhz(band: str, error_hz: float, current_mhz: float | None = None) -> float:
    """Transverter offset to enter in WSJT-X (Settings → Frequencies → Station Information) so that the dial is the
    real frequency: the LO is really higher by E → offset + E."""
    return (current_mhz if current_mhz else lo_mhz(band)) + error_hz / 1e6


def band_label(b) -> str:
    return stations.band_label(b)
