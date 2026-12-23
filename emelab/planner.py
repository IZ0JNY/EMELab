# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Moon windows for one station, mutual windows with another station, and a ranking of the next days."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import analysis, astro


def windows(station: dict, setup: dict, start: datetime, days: int = 14, step_min: int = 10, min_el: float = 10.0,
            partner: tuple[float, float] | None = None, wx_series: list[dict] | None = None,
            partner_min_el: float = 10.0, horizon: list[dict] | None = None) -> list[dict]:
    """Samples every step_min minutes while the Moon is above min_el and above your free horizon (sectors of azimuth
    with their lowest usable elevation, see wizard.el_min), and above the partner's horizon. The passes under way at the
    start and at the end of the period are whole, so that each one begins and ends when the Moon does."""
    from .wizard import el_min
    start = astro.utc(start)
    wx_by_hour = {w["utc"].replace(minute=0, second=0, microsecond=0): w for w in (wx_series or [])}

    def sample(t):
        s = astro.sky(t, station["lat"], station["lon"], station.get("height_m") or 0.0)
        if s.moon.el < min_el or (horizon and s.moon.el < el_min(horizon, s.moon.az)):
            return None
        pel = None
        if partner:
            ps = astro.sky(t, partner[0], partner[1], 0.0)
            pel = ps.moon.el
            if pel < partner_min_el:
                return None
        wx = wx_by_hour.get(t.replace(minute=0, second=0, microsecond=0))
        c = analysis.snapshot(station, setup, t, wx)
        return {"utc": t, "el": s.moon.el, "az": s.moon.az, "dist_km": s.moon.dist_km, "partner_el": pel,
                "sun_moon_deg": s.sun_moon_deg, "spread_hz": c["spread_hz"], "doppler_hz": c["doppler_hz"],
                "a_slant_db": c["moon"]["a_slant_db"], "tsys_moon": c["moon"]["tsys"] + c["moon"]["t_src"],
                "snr_1hz": c.get("echo", {}).get("snr_1hz_db"), "snr_spread": c.get("echo", {}).get("snr_spread_db"),
                "rh": (wx or {}).get("rh")}

    n, day = int(days * 24 * 60 / step_min), int(24 * 60 / step_min)
    got = [sample(start + timedelta(minutes=i * step_min)) for i in range(n)]
    before, after = [], []
    for side, i, step in ((before, 0, -1), (after, n - 1, 1)):
        if got and got[i]:
            for k in range(1, day):
                x = sample(start + timedelta(minutes=(i + step * k) * step_min))
                if x is None:
                    break
                side.append(x)
    return before[::-1] + [x for x in got if x] + after


def daily(samples: list[dict], sun_min_deg: float = 10.0, now: datetime | None = None) -> list[dict]:
    """One row per Moon pass (consecutive samples above the limits, also across midnight UTC): start, end,
    duration and the best moment (highest echo SNR with the Sun away from the Moon). With now, a pass already over is left
    out and the best moment is not in the past."""
    passes, cur = [], []
    step = _step(samples)
    for s in samples:
        if cur and (s["utc"] - cur[-1]["utc"]).total_seconds() > 1.5 * step:
            passes.append(cur)
            cur = []
        cur.append(s)
    if cur:
        passes.append(cur)
    rows = []
    for ss in passes:
        if now and (now - ss[-1]["utc"]).total_seconds() > step:
            continue
        ahead = [s for s in ss if not now or s["utc"] >= now] or ss[-1:]
        good = [s for s in ahead if s["sun_moon_deg"] >= sun_min_deg] or ahead
        best = max(good, key=lambda s: (s["snr_1hz"] if s["snr_1hz"] is not None else -s["a_slant_db"]))
        rows.append({"day": ss[0]["utc"].date(), "start": ss[0]["utc"], "end": ss[-1]["utc"], "from": ahead[0]["utc"],
                     "hours": (ss[-1]["utc"] - ss[0]["utc"]).total_seconds() / 3600,
                     "best_utc": best["utc"], "best_el": max(s["el"] for s in ss), "dist_km": best["dist_km"],
                     "snr_1hz": best["snr_1hz"], "snr_spread": best["snr_spread"], "spread_hz": best["spread_hz"],
                     "sun_moon_deg": min(s["sun_moon_deg"] for s in ss), "a_slant_db": best["a_slant_db"]})
    return rows


def _step(samples):
    """Sampling step: the smallest gap between consecutive samples (the first two may straddle a gap)."""
    d = [(b["utc"] - a["utc"]).total_seconds() for a, b in zip(samples, samples[1:])]
    return min(d) if d else 600.0


def perigees(start: datetime, days: int = 400) -> list[tuple[datetime, float, str]]:
    """Moon perigees and apogees (geocentric distance minima/maxima) in the period: the echo is up to 2.3 dB
    stronger at perigee. The samples are at fixed hours and begin before the start, so that an event close to the start is
    found and its time does not depend on the moment of the calculation."""
    import numpy as np
    start = astro.utc(start)
    g0 = start.replace(minute=0, second=0, microsecond=0) - timedelta(hours=start.hour % 3 + 3)
    ts = [g0 + timedelta(hours=3 * i) for i in range(int(days * 8) + 2)]
    d = np.array([astro.moon_geocentric_km(t) for t in ts])
    out = []
    for i in range(1, len(d) - 1):
        kind = "perigeo" if d[i] < d[i - 1] and d[i] <= d[i + 1] else "apogeo" if d[i] > d[i - 1] and d[i] >= d[i + 1] else None
        if kind:                                   # refine to the hour with a parabola through the 3 samples
            a, b, c = d[i - 1], d[i], d[i + 1]
            den = a - 2 * b + c
            x = 0.5 * (a - c) / den if den else 0.0
            out.append((ts[i] + timedelta(hours=3 * x), float(b - 0.25 * (a - c) * x), kind))
    return [p for p in out if p[0] >= start]


MONTHS_IT = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]


def monthly_climate(lat: float, lon: float, setup: dict, el_deg: float = 30.0, year_end: datetime | None = None) -> list[dict]:
    """Monthly mean weather of the last 12 months (Open-Meteo archive) → zenith attenuation, sky temperature at
    el_deg and the change of G/T and of the echo SNR relative to the best month."""
    import json
    import math
    import urllib.parse
    from . import atmos, weather
    end = astro.utc(year_end or datetime.now(timezone.utc)) - timedelta(days=7)
    start = end - timedelta(days=365)
    q = {"latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}", "start_date": str(start.date()), "end_date": str(end.date()),
         "daily": "temperature_2m_mean,relative_humidity_2m_mean", "timezone": "UTC"}
    js = json.loads(weather._get("https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(q), 20))
    d = js["daily"]
    acc = {}
    for t, tc, rh in zip(d["time"], d["temperature_2m_mean"], d["relative_humidity_2m_mean"]):
        if tc is None or rh is None:
            continue
        acc.setdefault(int(t[5:7]), []).append((tc, rh))
    return monthly_from_means({m: (sum(a for a, _ in v) / len(v), sum(b for _, b in v) / len(v)) for m, v in acc.items()},
                              setup, el_deg)


def monthly_from_means(means: dict, setup: dict, el_deg: float = 30.0) -> list[dict]:
    import math
    from . import analysis, atmos
    f = float(setup["band_ghz"])
    rows = []
    for m in sorted(means):
        tc, rh = means[m]
        z = atmos.zenith_attenuation(f, tc, rh)["total"]
        a = atmos.slant_attenuation(z, el_deg)
        tsky = atmos.sky_temperature(a, tc)
        ts = analysis.tsys_cold(setup, tsky)["sys"]
        rows.append({"month": m, "t_c": tc, "rh": rh, "rho": atmos.vapour_density(tc, rh), "a_zen_db": z, "a_db": a,
                     "t_sky": tsky, "tsys": ts})
    if rows:
        best_ts = min(r["tsys"] for r in rows)
        best_a = min(r["a_db"] for r in rows)
        for r in rows:
            r["d_gt_db"] = -10 * math.log10(r["tsys"] / best_ts) - (r["a_db"] - best_a)
            r["d_echo_db"] = r["d_gt_db"] - (r["a_db"] - best_a)        # echo: atmosphere twice + noise
    return rows


def weather_quality(f_ghz: float, row: dict, series_me: list[dict] | None, series_dx: list[dict] | None,
                    partner: tuple[float, float] | None, me: tuple[float, float] | None = None,
                    pol_me: str | None = "V", pol_dx: str | None = "V") -> dict:
    """Forecast at the best moment of a window, at both ends: rain probability, gusts (pointing) and the one-way
    attenuation towards the Moon at each end with gases, clouds and rain (ITU-R P.676/P.840/P.838/P.618, the same
    model as the 🌧️ Meteo e pioggia tab, 0.1.30) → ✅ good / ⚠️ fair / ❌ poor."""
    from . import wxpath
    t = row["best_utc"].replace(minute=0, second=0, microsecond=0)

    def at(series):
        return next((w for w in series or [] if w["utc"] == t), None)
    me_w, dxw = at(series_me), at(series_dx)
    out = {"label": "—"}
    bad = fair = 0
    atm_total = 0.0
    for tag, w, el, lat, pol in (("me", me_w, row.get("best_el"), (me or (45.0, 0.0))[0], pol_me),
                                 ("dx", dxw, None, (partner or (45.0, 0.0))[0], pol_dx)):
        if not w:
            continue
        if tag == "dx" and partner:
            el = astro.sky(row["best_utc"], partner[0], partner[1]).moon.el
        pp, gust, rain = w.get("rain_prob"), w.get("gust_ms"), w.get("rain_mmh") or 0.0
        out[f"pp_{tag}"], out[f"gust_{tag}"] = pp, gust
        if el is not None and el > 0:
            sd = wxpath.side(f_ghz, el, w, lat, pol=pol)
            out[f"atm_{tag}_db"] = round(sd["a_db"], 2)
            out[f"rain_{tag}_db"] = round(sd["a_rain_db"] + sd["a_cloud_db"], 2)
            atm_total += sd["a_db"]
            if sd["a_rain_db"] >= 1.0:
                bad += 1
            elif sd["a_rain_db"] + sd["a_cloud_db"] >= 0.3:
                fair += 1
        if (pp is not None and pp >= 60) or rain >= 0.5 or (gust is not None and gust >= 15):
            bad += 1
        elif (pp is not None and pp >= 30) or (gust is not None and gust >= 10):
            fair += 1
    out["atm_total_db"] = round(atm_total, 2)
    if atm_total > (1.5 if f_ghz > 20 else 0.6):
        fair += 1
    out["label"] = "❌ sconsigliate" if bad else ("⚠️ discrete" if fair else "✅ buone")
    return out


def qso_chances(rows: list[dict], me: dict, my_loc: tuple, dx_model: dict, dx_loc: tuple, band: str,
                mode: str | None = None, offset_db: float = 0.0, step_min: float = 30.0, h_me: float = 0.0) -> None:
    """For every Moon pass with the other station: the moment with the best QSO margin (Q65, both directions, the
    same model as the ranking of who you can work), the estimated probability there and where the Moon is (AZ/EL)
    from both stations at that moment. Written into each row as row["qso"] (None when no common moment)."""
    from . import dx
    for r in rows:
        n = max(int((r["end"] - r["start"]).total_seconds() / 60 / step_min), 0)
        times = sorted({r["start"] + timedelta(minutes=step_min * i) for i in range(n + 1)} | {r["best_utc"], r["end"]})
        times = [t for t in times if t >= r.get("from", r["start"])]                     # not in the part already gone
        best = None
        for t in times:
            k = dx.link_at(t, me, my_loc, dx_model, dx_loc, band, h_a=h_me, mode=mode)
            if k and (best is None or k["margin_db"] > best["margin_db"]):
                best = k
        if best is None:
            r["qso"] = None
            continue
        r["qso"] = {**moon_both(best["utc"], my_loc, dx_loc, h_me), "utc": best["utc"], "margin_db": best["margin_db"],
                    "probability": dx.probability(best["margin_db"], offset_db), "mode": best["mode"],
                    "snr_me": best["snr_a_hears_b"] + offset_db, "snr_dx": best["snr_b_hears_a"],
                    "dpol_deg": best["dpol_deg"], "pol_mismatch_deg": best["pol_mismatch_deg"],
                    "pol_loss_db": best["pol_loss_db"], "pol_me": best["pol_a"], "pol_dx": best["pol_b"]}


def moon_both(t: datetime, my_loc: tuple, dx_loc: tuple, h_me: float = 0.0) -> dict:
    """Moon azimuth and elevation (°) from your station and from the other station at time t."""
    a = astro.sky(t, my_loc[0], my_loc[1], h_me).moon
    b = astro.sky(t, dx_loc[0], dx_loc[1], 0.0).moon
    return {"az_me": a.az, "el_me": a.el, "az_dx": b.az, "el_dx": b.el}
