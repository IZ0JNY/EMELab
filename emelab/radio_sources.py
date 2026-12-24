# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Fixed radio sources for the «prova generale» of the ♀️ EVE tab (Ivan 18/12/2026: «un modo di fare una misura
simile?»): drift scans on sources about as weak as Venus, visible now. Jupiter left out at Ivan's request.

Flux densities from Baars et al. 1977 (A&A 61, 99), with the secular decrease of Cas A (Baars: (0.97 − 0.30 log f[GHz])
%/yr from epoch 1965) and of Tau A (0.21 %/yr from 1980). Positions J2000. All assumed: a few % to 10 % off at
10–47 GHz, more at 76/134 GHz (extrapolated)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from emelab import astro

K_B = 1.380649e-23
C = 299792458.0


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    ra_deg: float
    dec_deg: float
    size_arcmin: float        # equivalent Gaussian size (FWHM)

    def flux_jy(self, f_ghz: float, when: datetime | None = None) -> float:
        nu = math.log10(f_ghz * 1000)
        yr = (when or datetime.now()).year + ((when or datetime.now()).timetuple().tm_yday - 1) / 365.25
        if self.key == "taua":
            return 10 ** (3.915 - 0.299 * nu) * (1 - 0.0021) ** (yr - 1980)
        if self.key == "casa":
            rate = max(0.002, (0.97 - 0.30 * math.log10(f_ghz)) / 100)
            return 10 ** (5.745 - 0.770 * nu) * (1 - rate) ** (yr - 1965)
        if self.key == "cyga":
            return 10 ** (4.695 + 0.085 * nu - 0.178 * nu ** 2)
        raise KeyError(self.key)


SOURCES = {
    "taua": Source("taua", "Tau A", 83.6331, 22.0145, 6.0),
    "casa": Source("casa", "Cas A", 350.8500, 58.8150, 5.0),
    "cyga": Source("cyga", "Cyg A", 299.8682, 40.7339, 2.0),
}


def altaz(src: Source, dt: datetime, lat: float, lon: float, h_m: float = 0.0) -> tuple[float, float, float]:
    """(azimuth, geometric elevation, elevation with radio refraction) of a J2000 source; precession and nutation
    from the same GCRS→ITRS matrix as the Moon (aberration, 20″, neglected)."""
    tt, ut = astro._jd(astro.utc(dt))
    m = np.asarray(astro._gcrs_to_itrs(tt, ut))
    a, d = math.radians(src.ra_deg), math.radians(src.dec_deg)
    u = m @ np.array([math.cos(d) * math.cos(a), math.cos(d) * math.sin(a), math.sin(d)])
    loc = astro._enu(lat, lon) @ u
    el = math.degrees(math.asin(max(-1.0, min(1.0, loc[2]))))
    az = math.degrees(math.atan2(loc[0], loc[1])) % 360
    return az, el, el + (astro.radio_refraction_deg(el, h_m / 1000) if el > -1 else 0.0)


def delta_ta(src: Source, f_ghz: float, D_m: float, eta_ap: float, hpbw_deg: float,
             when: datetime | None = None) -> float:
    """Antenna temperature (K): S·Ae/2k, reduced for a source not much smaller than the beam (Gaussian ⊗ Gaussian)."""
    ae = eta_ap * math.pi * D_m ** 2 / 4
    hp = hpbw_deg * 60
    k = hp ** 2 / (hp ** 2 + src.size_arcmin ** 2)
    return src.flux_jy(f_ghz, when) * 1e-26 * ae / (2 * K_B) * k


def transit(src: Source, day_start: datetime, lat: float, lon: float, h_m: float = 0.0) -> tuple[datetime, float]:
    """Time (UTC) and elevation of the highest point in the 24 h from day_start, to the minute."""
    from datetime import timedelta

    def el_at(m):
        return altaz(src, day_start + timedelta(minutes=m), lat, lon, h_m)[1], m
    m = max(el_at(5 * i) for i in range(24 * 12))[1]
    el, m = max(el_at(k) for k in range(max(0, m - 4), m + 5))
    return day_start + timedelta(minutes=m), el
