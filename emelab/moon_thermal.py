# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🌡️ Heat map of the Moon (asked by Ivan IZ0JNY, 18-12-2026): where the Moon is warm and where it is cold at a given
date and time, at the surface and as microwave brightness per band, and how far the Moon-noise peak seen by the dish
moves away from the centre of the disc because one side is warmer than the other.

The Sun heats the regolith, the Moon turns (one lunar day = 29.53 Earth days), the heat soaks into the first
decimetres and comes back out at night. Surface and subsurface temperatures come from a 1-D heat-conduction model
of the regolith, the one fitted to the LRO Diviner measurements (Hayne et al. 2017, JGR Planets 122, 2371):
density and conductivity growing with depth (H = 6 cm), radiative conductivity ∝ T³, heat capacity c(T),
albedo growing with the incidence angle, emissivity 0.95, geothermal flux 0.018 W/m². It is solved once per latitude
(0…90°, every 2.5°) for a whole lunar day and kept in a table T(latitude, local solar time, depth).

Microwaves come from below the surface: the brightness of a point is the temperature profile weighted by
exp(−z / (L·cos θt)) (L = absorption length of the band, θt = emission angle refracted into the regolith, ε' = 2.7),
times the Fresnel emissivity (mean of H and V). L per band is tuned so that the disc average swings as the measured
disc-average model of sky.MOON_TB (Krotikov & Troitskii; Linsky), whose mean T0 is kept: deeper at 10 GHz (small
swing, long lag), shallower at 47 GHz and above. The heat map follows the Sun with that lag («si riscalda, poi ruota»).

Beam: Gaussian main lobe of the band's half-power width. The Moon-noise response is the map convolved with the beam;
its peak is where a noise cross (emelab/recenter.py) centres the dish. With a uniform Moon that is the centre of the
disc; with the hot limb on one side it moves towards it: that offset (sky degrees, + = right / up as seen from the
station with the zenith up) is what has to be subtracted from a noise-centring correction."""
from __future__ import annotations

import functools
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from . import moon_map, sky

TABLE_FILE = Path(__file__).resolve().parent / "data" / "moon_thermal.npz"
SYNODIC_S = 29.530589 * 86400.0
SOLAR = 1361.0                   # W/m², at 1 AU
SIGMA = 5.670374419e-8
EMISS = 0.95
QB = 0.018                       # geothermal heat flux, W/m²
A0, A_A, A_B = 0.12, 0.06, 0.25  # albedo vs incidence (Hayne 2017)
RHO_S, RHO_D, H_RHO = 1100.0, 1800.0, 0.06
K_S, K_D, CHI = 7.4e-4, 3.4e-3, 2.7
CP = (-3.6125, 2.7431, 2.3616e-3, -1.2340e-5, 8.9093e-9)
EPS_R = 2.7                      # dielectric constant of the regolith (Apollo samples, ρ ≈ 1.5–1.8)

LATS = np.arange(0.0, 90.0 + 1e-9, 2.5)
N_LT = 240                       # local solar time samples over one lunar day (every 1.5°, 3 h)

# absorption length per band (m), tuned on sky.MOON_TB (tools: fit_absorption); 76/134 GHz follow the assumed swing
ABS_LEN_M = {10: 0.176, 24: 0.071, 47: 0.029, 76: 0.017, 134: 0.0082}


def grid(top: float = 0.002, ratio: float = 1.11, depth: float = 1.6) -> tuple[np.ndarray, np.ndarray]:
    """Layer thicknesses and node depths (m) of the regolith model: thin layers at the surface, growing below."""
    dz = [top]
    while sum(dz) < depth:
        dz.append(dz[-1] * ratio)
    dz = np.array(dz)
    z = np.concatenate([[0.0], np.cumsum(dz)[:-1] + dz[1:] / 2])
    z[0] = 0.0
    return dz, z


def _cp(T):
    c0, c1, c2, c3, c4 = CP
    return c0 + T * (c1 + T * (c2 + T * (c3 + T * c4)))


def albedo(inc_rad):
    return A0 + A_A * (inc_rad / (math.pi / 4)) ** 3 + A_B * (inc_rad / (math.pi / 2)) ** 8


def solve(lats=LATS, n_lt: int = N_LT, steps_per_day: int = 2880, days: int = 12) -> dict:
    """Periodic temperature of the regolith for each latitude over one lunar day. Implicit (backward Euler) scheme
    with the radiation linearised at every step; below the diurnal wave the mean profile is set to carry the
    geothermal flux after each lunar day, so a dozen days are enough to settle. Returns lat, local time (deg from
    noon, −180…180), z (m) and T[lat, local time, z] (K)."""
    lats = np.asarray(lats, dtype=float)
    dz, z = grid()
    n = len(z)
    rho = RHO_D - (RHO_D - RHO_S) * np.exp(-z / H_RHO)
    kc = K_D - (K_D - K_S) * (RHO_D - rho) / (RHO_D - RHO_S)
    cell = dz.copy()
    cell[0] = dz[0] / 2                                  # the surface node owns half of the first layer
    hgap = np.diff(z)
    cl = np.cos(np.radians(lats))[:, None]
    # start: equatorial mean ≈ 250 K at depth, colder towards the poles
    T = np.repeat((60.0 + 190.0 * np.cos(np.radians(lats)) ** 0.33)[:, None], n, axis=1)
    dt = SYNODIC_S / steps_per_day
    rec_every = steps_per_day // n_lt
    out = np.zeros((len(lats), n_lt, n))
    deep = z > 0.25
    for day in range(days):
        tsum = np.zeros_like(T)
        for k in range(steps_per_day):
            h = 2 * math.pi * (k + 1) / steps_per_day - math.pi           # hour angle, −π … π (0 = noon)
            mu = np.clip(cl[:, 0] * math.cos(h), 0, None)
            inc = np.arccos(np.clip(mu, 0, 1))
            qs = (1 - albedo(inc)) * SOLAR * mu
            K = kc * (1 + CHI * (T / 350.0) ** 3)
            Kh = 2 * K[:, :-1] * K[:, 1:] / (K[:, :-1] + K[:, 1:]) / hgap     # interface conductance
            C = rho * _cp(T) * cell / dt
            a = np.zeros_like(T)          # sub-diagonal
            c = np.zeros_like(T)          # super-diagonal
            b = C.copy()
            d = C * T
            a[:, 1:] = -Kh
            c[:, :-1] = -Kh
            b[:, 1:] += Kh
            b[:, :-1] += Kh
            t0 = T[:, 0]
            b[:, 0] += 4 * EMISS * SIGMA * t0 ** 3
            d[:, 0] += qs + 3 * EMISS * SIGMA * t0 ** 4
            d[:, -1] += QB
            # Thomas algorithm, vectorised over latitudes
            cp_ = np.zeros_like(T)
            dp = np.zeros_like(T)
            cp_[:, 0] = c[:, 0] / b[:, 0]
            dp[:, 0] = d[:, 0] / b[:, 0]
            for i in range(1, n):
                m = b[:, i] - a[:, i] * cp_[:, i - 1]
                cp_[:, i] = c[:, i] / m
                dp[:, i] = (d[:, i] - a[:, i] * dp[:, i - 1]) / m
            T[:, -1] = dp[:, -1]
            for i in range(n - 2, -1, -1):
                T[:, i] = dp[:, i] - cp_[:, i] * T[:, i + 1]
            tsum += T
            if day == days - 1 and (k + 1) % rec_every == 0:
                out[:, (k + 1) // rec_every - 1] = T
        if day < days - 1:
            # deep layers: mean temperature of the diurnal zone carried down with the geothermal gradient
            mean = tsum / steps_per_day
            i0 = int(np.argmax(deep))
            Kd = kc[i0:] * (1 + CHI * (mean[:, i0:] / 350.0) ** 3)
            grad = np.concatenate([np.zeros((len(lats), 1)), np.cumsum(QB / Kd[:, 1:] * hgap[i0:], axis=1)], axis=1)
            target = mean[:, i0:i0 + 1] + grad
            T[:, i0:] += target - mean[:, i0:]
    lt = np.linspace(-180.0, 180.0, n_lt + 1)[1:]
    return {"lat": lats, "lt": lt, "z": z, "T": out}


def build_table(path: Path = TABLE_FILE) -> Path:
    r = solve()
    np.savez_compressed(path, lat=r["lat"], lt=r["lt"], z=r["z"], T=r["T"].astype(np.float32))
    return path


@functools.lru_cache(maxsize=1)
def table() -> dict:
    if TABLE_FILE.exists():
        f = np.load(TABLE_FILE)
        return {k: f[k].astype(np.float64) for k in ("lat", "lt", "z", "T")}
    return solve()


def _lookup(lat_deg, lt_deg):
    """Profiles T(z) for arrays of selenographic latitude and local solar time (deg from noon), bilinear."""
    tb = table()
    L, H = tb["lat"], tb["lt"]
    al = np.clip(np.abs(lat_deg), L[0], L[-1])
    fi = np.interp(al, L, np.arange(len(L)))
    i0 = np.floor(fi).astype(int)
    i1 = np.minimum(i0 + 1, len(L) - 1)
    wi = (fi - i0)[..., None]
    step = H[1] - H[0]
    fj = ((np.asarray(lt_deg) - H[0]) / step) % len(H)
    j0 = np.floor(fj).astype(int) % len(H)
    j1 = (j0 + 1) % len(H)
    wj = (fj - np.floor(fj))[..., None]
    T = tb["T"]
    return ((1 - wi) * ((1 - wj) * T[i0, j0] + wj * T[i0, j1]) + wi * ((1 - wj) * T[i1, j0] + wj * T[i1, j1]))


def fresnel_emissivity(cos_i, eps_r: float = EPS_R):
    """Emissivity of a smooth dielectric half-space, mean of H and V polarisation, and the refracted cosine."""
    ci = np.clip(cos_i, 1e-4, 1.0)
    si2 = 1 - ci ** 2
    ct = np.sqrt(np.clip(1 - si2 / eps_r, 0, 1))
    n = math.sqrt(eps_r)
    rh = ((ci - n * ct) / (ci + n * ct)) ** 2
    rv = ((n * ci - ct) / (n * ci + ct)) ** 2
    return 1 - (rh + rv) / 2, ct


def brightness(profiles, cos_e, f_ghz: float | None, abs_len: float | None = None):
    """Surface temperature (f_ghz None) or microwave brightness temperature (K) of points with temperature
    profiles [..., z] seen at emission cosine cos_e."""
    if f_ghz is None and abs_len is None:
        return profiles[..., 0]
    tb = table()
    z = tb["z"]
    L = abs_len if abs_len is not None else ABS_LEN_M[sky.band_key(f_ghz)]
    e, ct = fresnel_emissivity(cos_e)
    Le = (L * ct)[..., None]
    edges = np.concatenate([[0.0], (z[1:] + z[:-1]) / 2, [z[-1] + (z[-1] - z[-2]) / 2]])
    w = np.exp(-edges[:-1] / Le) - np.exp(-edges[1:] / Le)        # exact weights of each layer
    w /= w.sum(axis=-1, keepdims=True)
    return e * (profiles * w).sum(axis=-1)


def disc(dt: datetime, lat: float, lon: float, h_m: float = 0.0, f_ghz: float | None = None, n: int = 241,
         up: str = "zenith", abs_len: float | None = None, scale: bool = True) -> dict:
    """Map (n × n, K, NaN off the disc) of the Moon seen from the station: surface temperature (f_ghz None) or
    microwave brightness at f_ghz. Pixel (row, col) → screen x right, y up, in units of the Moon radius ±1.04 like
    moon_map.render. With scale, the microwave map is scaled so that its disc mean T0 over a lunar day matches
    sky.MOON_TB (the swing and lag come from the model)."""
    g = moon_map.geometry(dt, lat, lon, h_m, up)
    c = (np.arange(n) + 0.5) / n * 2 - 1
    sx, sy = np.meshgrid(c * 1.04, -c * 1.04)
    r2 = sx ** 2 + sy ** 2
    inside = r2 < 1.0
    sz = np.sqrt(np.clip(1 - r2, 0, 1))
    P = sx[..., None] * g["right"] + sy[..., None] * g["up"] + sz[..., None] * g["v"]
    q = P @ g["axes"].T
    la = np.degrees(np.arcsin(np.clip(q[..., 2], -1, 1)))
    lo = np.degrees(np.arctan2(q[..., 1], q[..., 0]))
    lt = (lo - g["sub_sun"][1] + 180) % 360 - 180            # local solar time: 0 = noon, + = afternoon
    lat_eff = la - g["sub_sun"][0]                           # the Sun is up to 1.5° off the lunar equator
    prof = _lookup(lat_eff[inside], lt[inside])
    vals = brightness(prof, sz[inside], f_ghz, abs_len)
    if f_ghz is not None and scale:
        vals = vals * scale_factor(f_ghz)
    m = np.full((n, n), np.nan)
    m[inside] = vals
    alb = moon_map._albedo()
    H, W = alb.shape
    a = np.full((n, n), np.nan)
    a[inside] = alb[np.clip(((90 - la[inside]) / 180 * H).astype(int), 0, H - 1),
                    np.clip(((lo[inside] + 180) / 360 * W).astype(int), 0, W - 1)]
    hot = np.unravel_index(np.nanargmax(m), m.shape)
    return {"map": m, "albedo": a, "geometry": g, "n": n, "hot_px": (hot[1], hot[0]), "mean": float(np.nanmean(m)),
            "f_ghz": f_ghz}


@functools.lru_cache(maxsize=16)
def _day_curve(f_key: int, abs_len: float) -> tuple:
    """Disc-average brightness over a lunar day for an observer on the Moon–Earth line with no libration, as a
    function of the phase angle from full Moon (−180…180, negative while waxing): returns (phase, Tb) arrays."""
    n = 121
    c = (np.arange(n) + 0.5) / n * 2 - 1
    sx, sy = np.meshgrid(c, -c)
    inside = sx ** 2 + sy ** 2 < 1
    sz = np.sqrt(np.clip(1 - sx ** 2 - sy ** 2, 0, 1))[inside]
    la = np.degrees(np.arcsin(sy[inside]))
    lo = np.degrees(np.arctan2(sx[inside], sz))
    ph = np.arange(-180.0, 180.0, 6.0)
    tb = []
    for p in ph:
        # full Moon (p = 0): Sun behind the observer, noon at the disc centre; waxing (p < 0): Sun on the right
        # of the disc as seen from the northern hemisphere (west limb lit), so noon is at longitude −p
        lt = (lo + p + 180) % 360 - 180
        prof = _lookup(la, lt)
        tb.append(float(brightness(prof, sz, None if f_key == 0 else float(f_key), abs_len if f_key else None).mean()))
    return ph, np.array(tb)


def day_curve(f_ghz: float | None) -> tuple[np.ndarray, np.ndarray]:
    if f_ghz is None:
        return _day_curve(0, 0.0)
    b = sky.band_key(f_ghz)
    ph, tb = _day_curve(b, ABS_LEN_M[b])
    return ph, tb * scale_factor(f_ghz)


@functools.lru_cache(maxsize=16)
def _scale(b: int) -> float:
    ph, tb = _day_curve(b, ABS_LEN_M[b])
    return sky.MOON_TB[b][0] / float(tb.mean())


def scale_factor(f_ghz: float) -> float:
    return _scale(sky.band_key(f_ghz))


def harmonic(ph, tb) -> tuple[float, float, float]:
    """T0, T1, lag (deg) of Tb = T0 + T1·cos(Φ − ξ) fitted on a day curve."""
    r = np.radians(ph)
    t0 = float(tb.mean())
    a = 2 * float((tb * np.cos(r)).mean())
    b = 2 * float((tb * np.sin(r)).mean())
    return t0, math.hypot(a, b), math.degrees(math.atan2(b, a))


def fit_absorption(b: int) -> float:
    """Absorption length (m) for which the model swing T1/T0 matches sky.MOON_TB of band b."""
    t0, t1, _ = sky.MOON_TB[b]
    target = t1 / t0
    lo, hi = math.log(0.002), math.log(3.0)
    for _ in range(40):
        mid = (lo + hi) / 2
        ph, tb = _day_curve.__wrapped__(b, math.exp(mid))
        m0, m1, _ = harmonic(ph, tb)
        if m1 / m0 > target:
            lo = mid
        else:
            hi = mid
    return math.exp((lo + hi) / 2)


def _bilinear(a, x, y):
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    fx, fy = x - x0, y - y0
    return ((1 - fx) * (1 - fy) * a[y0, x0] + fx * (1 - fy) * a[y0, x0 + 1] + (1 - fx) * fy * a[y0 + 1, x0]
            + fx * fy * a[y0 + 1, x0 + 1])


def _balance(resp, px, py, d):
    """Point where a cross of ±d pixels reads the same on both sides of each arm (where recenter.py's cross stops),
    starting from the peak; d in pixels."""
    x, y = px, py
    for _ in range(3):
        for axis in (0, 1):
            def f(t):
                if axis == 0:
                    return _bilinear(resp, t + d, y) - _bilinear(resp, t - d, y)
                return _bilinear(resp, x, t + d) - _bilinear(resp, x, t - d)
            c0 = x if axis == 0 else y
            lo, hi = c0 - 0.5 * d, c0 + 0.5 * d
            flo, fhi = f(lo), f(hi)
            if flo * fhi > 0:
                continue
            for _ in range(40):
                mid = (lo + hi) / 2
                fm = f(mid)
                if fm * flo > 0:
                    lo, flo = mid, fm
                else:
                    hi = mid
            if axis == 0:
                x = (lo + hi) / 2
            else:
                y = (lo + hi) / 2
    return x, y


def beam_offset(dt: datetime, lat: float, lon: float, h_m: float, f_ghz: float, hpbw_deg: float,
                n: int = 241, cross_step_deg: float | None = None) -> dict:
    """Where the Moon-noise response peaks (sky degrees from the disc centre, x = right = towards higher
    azimuth, y = up = towards higher elevation, with the zenith up) for a Gaussian beam of hpbw_deg, and the
    brightness centroid of the disc. Also the map and the response for the plots."""
    from . import astro
    d = disc(dt, lat, lon, h_m, f_ghz, n, "zenith")
    radius = astro.sky(dt, lat, lon, h_m).moon.diam_deg / 2
    pix = 2 * 1.04 * radius / n                                    # degrees per pixel
    m = np.nan_to_num(d["map"], nan=0.0)
    # response grid: pad so the beam fits, FFT convolution
    sig = hpbw_deg / (2 * math.sqrt(2 * math.log(2))) / pix
    pad = int(math.ceil(4 * sig)) + 2
    big = np.pad(m, pad)
    N = big.shape[0]
    k = np.arange(N) - N // 2
    gx = np.exp(-0.5 * (k / sig) ** 2)
    ker = np.outer(gx, gx)
    resp = np.real(np.fft.ifft2(np.fft.fft2(big) * np.fft.fft2(np.fft.ifftshift(ker))))
    iy, ix = np.unravel_index(np.argmax(resp), resp.shape)

    def sub(a, i, axis):
        if 0 < i < a.shape[axis] - 1:
            l, c0, r = (a[iy, ix - 1], a[iy, ix], a[iy, ix + 1]) if axis == 1 else (a[iy - 1, ix], a[iy, ix], a[iy + 1, ix])
            den = l - 2 * c0 + r
            return i + (0.5 * (l - r) / den if den != 0 else 0.0)
        return float(i)

    cx = (N - 1) / 2
    px, py = sub(resp, ix, 1), sub(resp, iy, 0)
    bal = None
    if cross_step_deg:
        bal = _balance(resp, px, py, cross_step_deg / pix)
        bal = ((bal[0] - cx) * pix, -(bal[1] - cx) * pix)
    x_deg, y_deg = (px - cx) * pix, -(py - cx) * pix
    yy, xx = np.indices(m.shape)
    w = m.sum()
    c_x = ((xx * m).sum() / w - (n - 1) / 2) * pix
    c_y = -((yy * m).sum() / w - (n - 1) / 2) * pix
    if bal is not None:                       # what the noise cross of ±cross_step_deg converges to
        x_deg, y_deg = bal
    return {"x_deg": float(x_deg), "y_deg": float(y_deg), "r_deg": math.hypot(x_deg, y_deg),
            "centroid": (float(c_x), float(c_y)), "radius_deg": radius, "pix_deg": pix, "disc": d,
            "hpbw_deg": hpbw_deg}


ECHO_MU_EXP = 1.5      # echo per unit of projected disc ∝ μ^1.5 (limb-darkened, centre-weighted): ASSUMED law


@functools.lru_cache(maxsize=64)
def echo_loss_db(offset_deg: float, hpbw_deg: float, radius_deg: float, n: int = 161) -> float:
    """Own-echo loss (dB, ≥ 0) when the dish points offset_deg away from the centre of the Moon instead of at it:
    the echo is the Moon's reflection weighted twice by the beam (TX and RX, Gaussian main lobe), integrated over the
    disc, with the reflectivity per projected area ∝ μ^ECHO_MU_EXP (μ = cosine of the incidence): an assumed law that
    keeps most of the echo near the centre as measured at cm waves. Not the point-source formula: with the beam
    smaller than the Moon part of the disc stays in the beam."""
    c = (np.arange(n) + 0.5) / n * 2 - 1
    x, y = np.meshgrid(c * radius_deg, c * radius_deg)
    r2 = (x ** 2 + y ** 2) / radius_deg ** 2
    inside = r2 < 1
    w = np.where(inside, np.sqrt(np.clip(1 - r2, 0, 1)) ** ECHO_MU_EXP, 0.0)
    k = 4 * math.log(2) / hpbw_deg ** 2

    def p(dx):
        return float((w * np.exp(-2 * k * ((x - dx) ** 2 + y ** 2))).sum())      # beam² = two ways
    return max(0.0, 10 * math.log10(p(0.0) / p(float(offset_deg))))
