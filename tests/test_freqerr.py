"""📐 Errore di frequenza: the own station's error estimated from decodes with the Doppler of both legs removed."""
import io
import math
import os
import random
import wave
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("erfa")

from emelab import db as edb, freqerr as fe  # noqa: E402

ME = {"callsign": "IZ0XXX", "locator": "JN61", "lat": 41.5, "lon": 13.0, "height_m": 100.0}
PARTNERS = {"OK1KIR": "JO70", "DL7YC": "JO62", "PA3DZL": "JO22", "G4NNS": "IO91", "SM6FHZ": "JO67",
            "ES5PC": "KO38", "F5JWF": "JN18", "HB9Q": "JN47", "W5LUA": "EM13", "VK3NX": "QF22"}


def synth(err_hz=None, dx_doppler="CFOM", my_doppler="CFOM", start=datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc),
          hours=4, seed=1, nominal=None, drift_hz_h=0.0):
    """Decodes as WSJT-X would write them for a station whose receiver is tuned err_hz[band] above the dial."""
    err_hz = err_hz or {"10G": 30.0, "24G": 48.0}
    nominal = nominal or {"10G": 1000, "24G": 700}
    rnd = random.Random(seed)
    eps = {c: rnd.gauss(0, 6) for c in PARTNERS}          # every partner a few Hz off
    rows = []
    for b, e in err_hz.items():
        ghz = fe.BAND_MHZ[b] / 1000
        for k in range(int(hours * 60 / 2)):
            t = start + timedelta(minutes=2 * k)
            call = list(PARTNERS)[k % len(PARTNERS)]
            lat, lon = fe.astro.locator_to_latlon(PARTNERS[call])
            tm = fe.mid_time(t, "Q65")
            dop = 0.0
            if my_doppler != "CFOM":
                dop += fe.leg_hz_per_ghz(tm, ME["lat"], ME["lon"], ME["height_m"]) * ghz
            if dx_doppler != "CFOM":
                dop += fe.leg_hz_per_ghz(tm, lat, lon) * ghz
            ee = e + drift_hz_h * (t - start).total_seconds() / 3600
            df = round(nominal[b] + dop + eps[call] - ee + rnd.gauss(0, 2))
            rows.append({"utc": t, "call": call, "grid": PARTNERS[call] if k % 3 else None, "snr": -20, "dt": 2.6,
                         "df": df, "mode": "Q65", "message": f"IZ0XXX {call} {PARTNERS[call]}", "band": b})
    return rows


def _loc(call):
    return PARTNERS.get(call)


def test_legs_sum_to_the_mutual_doppler():
    t = datetime(2026, 11, 20, 20, 0, tzinfo=timezone.utc)
    a, b = (41.5, 13.0), fe.astro.locator_to_latlon("JO70")
    m = fe.astro.mutual(t, a, b)["doppler_hz_per_ghz"]
    assert fe.leg_hz_per_ghz(t, *a) + fe.leg_hz_per_ghz(t, *b) == pytest.approx(m, rel=1e-6)
    assert 2 * fe.leg_hz_per_ghz(t, *a) == pytest.approx(fe.astro.sky(t, *a).doppler_hz_per_ghz, rel=1e-3)


def test_error_found_with_cfom_on_both_sides():
    res = fe.residuals(synth(), ME, _loc, {"10G": 1000, "24G": 700}.get)
    est = fe.estimate(res)
    assert est["10G"]["error_hz"] == pytest.approx(30, abs=6)
    assert est["24G"]["error_hz"] == pytest.approx(48, abs=6)
    assert est["10G"]["stations"] == len(PARTNERS)
    assert est["10G"]["uncertainty_hz"] < 6


def test_uncorrected_doppler_is_removed_when_told():
    rows = synth(dx_doppler="None", my_doppler="None")
    res = fe.residuals(rows, ME, _loc, {"10G": 1000, "24G": 700}.get, my_doppler="None", dx_doppler="None",
                       window_hz=400)
    est = fe.estimate(res)
    assert est["10G"]["error_hz"] == pytest.approx(30, abs=6)
    # with the wrong assumption almost everything falls outside the window or follows the Doppler
    wrong = fe.residuals(rows, ME, _loc, {"10G": 1000, "24G": 700}.get, window_hz=50000)
    chk = fe.doppler_check(wrong, "10G")
    assert chk and abs(chk["dop_me"]) > 0.5


def test_split_between_if_radio_and_transverter_lo():
    a, ppb = 20.0, 1.5                                  # 20 Hz from the IC-9700, 1.5 ppb on the LO
    err = {b: a + ppb * fe.lo_mhz(b) / 1000 for b in ("10G", "24G")}
    est = fe.estimate(fe.residuals(synth(err), ME, _loc, {"10G": 1000, "24G": 700}.get))
    s = fe.split_if_lo(est)
    assert s["if_hz"] == pytest.approx(a, abs=10)
    assert s["lo_ppb"] == pytest.approx(ppb, abs=0.6)


def test_reference_stations_and_only_to_me():
    res = fe.residuals(synth(), ME, _loc, {"10G": 1000, "24G": 700}.get, my_call="IZ0XXX")
    est = fe.estimate(res, refs=["OK1KIR"], only_to_me=True)
    assert est["10G"]["n_ref"] > 0 and est["10G"]["error_ref_hz"] is not None
    assert all(r["to_me"] for r in res)


def test_sessions_drift():
    res = fe.residuals(synth({"10G": 30.0}, drift_hz_h=10.0), ME, _loc, {"10G": 1000}.get)
    ses = fe.by_session(res)
    assert len(ses) == 1 and ses[0]["drift_hz_h"] == pytest.approx(10, abs=3)


def test_partner_without_locator_is_skipped():
    rows = [{"utc": datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc), "call": "XX9XX", "grid": None, "df": 1000,
             "band": "10G", "mode": "Q65", "message": ""}]
    assert fe.residuals(rows, ME, lambda c: None) == []


def test_echo_band_from_its_doppler():
    t = datetime(2026, 11, 20, 20, 0, tzinfo=timezone.utc)
    per_ghz = 2 * fe.leg_hz_per_ghz(t, ME["lat"], ME["lon"], ME["height_m"])
    for b in ("10G", "24G"):
        assert fe.echo_band({"utc": t, "doppler_hz": per_ghz * fe.BAND_MHZ[b] / 1000}, ME) == b
    s = fe.echo_summary([{"utc": t, "doppler_hz": per_ghz * 10.368, "df_hz": 3.0, "snr_db": -10.0}], ME)
    assert s["10G"]["df_median"] == 3.0


def _wav(f_hz, seconds=20, fs=12000, drift=0.0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fs)
        rnd = random.Random(3)
        ph, frames = 0.0, bytearray()
        for i in range(int(seconds * fs)):
            f = f_hz + drift * i / fs / 60
            ph += 2 * math.pi * f / fs
            v = int(8000 * math.sin(ph) + rnd.gauss(0, 300))
            frames += int.to_bytes(v & 0xFFFF, 2, "little")
        w.writeframes(bytes(frames))
    return buf.getvalue()


def test_wav_carrier_to_a_fraction_of_a_hertz():
    r = fe.wav_carrier(_wav(1012.3))
    assert r["f_hz"] == pytest.approx(1012.3, abs=0.1)
    r = fe.wav_carrier(_wav(1000.0, seconds=30, drift=2.0))
    assert r["drift_hz_min"] == pytest.approx(2.0, abs=0.5)


def test_markers_and_wsjtx_offset():
    m = fe.marker_options("10G")
    assert any(o["n"] == 16 and o["out_mhz"] == 648.0 for o in m)
    assert all(o["out_mhz"] * o["n"] == pytest.approx(10368.0) for o in m)
    assert fe.wsjtx_offset_mhz("10G", 30.0) == pytest.approx(10224.00003)


def test_tab_renders_with_decodes(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    D = edb.DB()
    D.save_station(**ME)
    for c, g in PARTNERS.items():
        D.upsert_station(c, locator=g, eme=1)
    D.commit()
    D.add_decodes(synth())
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    md = " ".join(m.value for m in at.markdown)
    assert "Errore stimato per banda" in md and "Hz" in md


def test_tab_in_english_has_no_italian_left(tmp_path, monkeypatch):
    """The tab with data, drawn in English: tables, charts and captions all translated (as test_i18n_sweep)."""
    from streamlit.testing.v1 import AppTest

    from emelab import i18n
    from emelab.i18n_catalog import ENTRIES
    from tests import test_i18n_sweep as sw
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "en")
    D = edb.DB()
    D.save_station(**ME)
    for c, g in PARTNERS.items():
        D.upsert_station(c, locator=g, eme=1)
    D.commit()
    D.add_decodes(synth())
    it, en = set(), set()
    for a, b in ENTRIES:
        it |= sw._words(a)
        en |= sw._words(b)
    italian = ({w for w in it - en if len(w) > 2} | sw.ALWAYS_ITALIAN) - sw.NOT_ITALIAN
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        texts = sw._texts(at)
        assert any("Estimated error per band" in t for _, t in texts)
        mine = ("Estimated", "estimated", "partner", "leg", "echo", "Warm-up", "session", "offset", "WAV", "Doppler")
        bad = [(k, t[:100], w) for k, t in texts if any(m in t for m in mine)
               for w in sw.WORD.findall(t) if w.lower() in italian]
        assert not bad, bad
    finally:
        i18n.set_lang("it")
