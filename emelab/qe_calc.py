# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""W7PUA's QE and SQE calculators (Bob Larkin, «Sun noise, quiet sky and Earth», Microwave Update 2003;
https://microwavers.es/Y1.html, http://www.janbob.com/electron/Calc_SQE.html).

QE: from the noise difference Earth − quiet sky (dB) and the two temperatures TE, TQ → receiver temperature and NF.
SQE: adds the noise difference Sun − quiet sky and the solar flux → G/T and antenna gain.

    i    = s·λ² / (8πk)                (K per unit of linear gain; s in W/m²/Hz, one polarisation)
    yEQ  = (TE + TR) / (TQ + TR)       →  TR = (TE − TQ·yEQ) / (yEQ − 1)
    T    = TR + TQ
    g/t  = (ySQ − 1) / i               g = T·(g/t)

The paper assumes a Sun smaller than the beam; EMELab also shows the gain corrected for the size of the Sun
(beam filling of a uniform disk in a Gaussian beam, the same correction used in 📊 Analisi)."""
from __future__ import annotations

import math

from . import sky

T0 = 290.0
TQ_DEFAULT = 30.0           # quiet sky seen by a small dish, K (3 background + spillover + feed + atmosphere)
TE_DEFAULT = 250.0          # Earth (trees, ground) seen by the whole antenna, K
VAPOUR_FROM_GHZ = 15.0      # W7PUA: above about 15 GHz add the water vapour to TQ


def intensity_k(sfu: float, f_ghz: float) -> float:
    """Solar intensity i (K): antenna temperature per unit of linear gain = s·λ²/(8πk), i.e. 0.2882·SFU·λ²."""
    lam = sky.C / (f_ghz * 1e9)
    return sfu * 1e-22 * lam ** 2 / (8 * math.pi * sky.K_B)


def sfu_at(flux_15g4: float, f_ghz: float) -> float:
    """Solar flux (SFU) at f from the 15.4 GHz value, with the same spectrum EMELab uses (Tb ∝ f^−0.3, S ∝ Tb·f²)."""
    return flux_15g4 * (f_ghz / 15.4) ** 1.7


def tq_suggested(f_ghz: float, el_deg: float | None) -> float:
    """TQ to start with: 30 K, plus above ~15 GHz the water vapour (W7PUA at 24 GHz: +60 K at 30°, +30 K at 90°,
    i.e. 30 K × air mass). Below 10° the air mass rule gives a sky warmer than the ground (331 K at 6°): there it stays at
    its 10° value."""
    if f_ghz < VAPOUR_FROM_GHZ:
        return TQ_DEFAULT
    el = 30.0 if el_deg is None else min(90.0, max(10.0, el_deg))
    return TQ_DEFAULT + 30.0 / math.sin(math.radians(el))


def nf_db(t_k: float) -> float:
    return 10 * math.log10(1 + t_k / T0)


def receiver(yeq_db: float, tq: float, te: float) -> dict | None:
    """QE: TR (K) and NF (dB) from Earth − quiet sky. None when the numbers have no solution (yEQ ≤ 1 or TR < 0)."""
    y = 10 ** (yeq_db / 10)
    if y <= 1.0 or te <= tq:
        return None
    tr = (te - tq * y) / (y - 1)
    if tr <= 0:
        return None
    return {"y": y, "tr": tr, "nf_db": nf_db(tr), "t_sys": tr + tq,
            # sensitivities (relative change of TR per relative change of each input, from the paper)
            "s_te": te / (te - tq * y), "s_tq": -tq * y / (te - tq * y),
            "s_y": y * (tq - te) / ((te - tq * y) * (y - 1))}


def tr_range(yeq_db: float, tq: float, te: float, dy_db: float = 0.1) -> tuple[float, float] | None:
    """TR for yEQ ± dy_db (the reading uncertainty): a higher Y gives a lower TR."""
    lo, hi = receiver(yeq_db + dy_db, tq, te), receiver(yeq_db - dy_db, tq, te)
    if not lo or not hi:
        return None
    return lo["tr"], hi["tr"]


def sun_beam_factor(f_ghz: float, hpbw_deg: float, sun_diam_deg: float = 0.533) -> float:
    """Fraction of the flux of the whole Sun that the beam collects (1 for a Sun much smaller than the beam)."""
    d = sun_diam_deg * sky.SUN_RADIO_DIAM_FACTOR
    th = math.radians(d) / 2
    om_s = 2 * math.pi * (1 - math.cos(th))
    return 1.133 * math.radians(hpbw_deg) ** 2 * sky.disk_fill(d, hpbw_deg) / om_s


def sqe(yeq_db: float, ysq_db: float, tq: float, te: float, sfu: float, f_ghz: float,
        hpbw_deg: float | None = None, sun_diam_deg: float = 0.533) -> dict | None:
    """SQE: receiver (as QE) + G/T and gain from Sun − quiet sky. Gain corrected for the Sun's size when hpbw is known."""
    r = receiver(yeq_db, tq, te)
    ys = 10 ** (ysq_db / 10)
    if r is None or ys <= 1.0 or sfu <= 0:
        return None
    i = intensity_k(sfu, f_ghz)
    gt = (ys - 1) / i
    g = r["t_sys"] * gt
    out = dict(r, i=i, gt=gt, gt_db=10 * math.log10(gt), g=g, g_dbi=10 * math.log10(g), ysq=ys)
    if hpbw_deg:
        k = sun_beam_factor(f_ghz, hpbw_deg, sun_diam_deg)
        out.update(k=k, g_dbi_corr=10 * math.log10(g / k), gt_db_corr=10 * math.log10(gt / k))
    return out
