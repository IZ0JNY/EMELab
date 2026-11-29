"""0.1.30: report of the EME session at «■ Termina sessione», compared with the session before on the same band."""
from datetime import datetime, timedelta, timezone


def _fill(D, t0, snr_shift):
    for k, (call, snr) in enumerate([("DL7XYZ", -18), ("DL7XYZ", -16), ("OK1KIR", -12), ("G3WDG", -20)]):
        D.add_decode(utc=t0 + timedelta(minutes=k + 1), call=call, snr=snr + snr_shift, df=k, message=f"IZ0JNY {call} {k}",
                     band="10G", mode="Q65")
    D.add_measurement({"utc": (t0 + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"), "band_ghz": 10.368,
                       "kind": "echo", "snr_db": 10.0 + snr_shift}) if hasattr(D, "add_measurement") else None


def test_report_and_comparison(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import db, session_report as sr
    D = db.DB(tmp_path / "e.sqlite")
    t1 = datetime(2026, 11, 20, 20, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 27, 20, 0, tzinfo=timezone.utc)
    _fill(D, t1, 0)
    _fill(D, t2, 2)
    D.add_decode(utc=t2 + timedelta(minutes=9), call="W5LUA", snr=-22, df=9, message="CQ W5LUA", band="10G", mode="Q65")
    assert sr.at_stop(t1, t1 + timedelta(minutes=30), D)
    assert sr.at_stop(t2, t2 + timedelta(minutes=30), D)
    assert sr.at_stop(t2, t2 + timedelta(seconds=30), D) is None           # pressed by mistake: no report
    reps = sr.reports(D)
    assert [r["start"][:10] for r in reps] == ["2026-11-27", "2026-11-20"]
    r = reps[0]
    assert r["decodes"] == 5 and r["calls"] == 4 and r["bands"] == ["10G"] and r["snr_best"] == -10
    c = sr.compare(r, sr.previous(reps, r))
    assert c["prev"]["start"].startswith("2026-11-20")
    assert [x["call"] for x in c["common"]] == ["DL7XYZ", "G3WDG", "OK1KIR"]
    assert c["d_snr_common"] == 2.0 and c["d_decodes"] == 1
    sr.delete(D, r["id"])
    assert len(sr.reports(D)) == 1


def test_stop_button_saves_the_report(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import db, session, session_report as sr
    D = db.DB()
    now = datetime.now(timezone.utc)
    session.start(now - timedelta(minutes=40))
    D.add_decode(utc=now - timedelta(minutes=10), call="OK1KIR", snr=-15, df=1, message="IZ0JNY OK1KIR JO70",
                 band="24G", mode="Q65")
    session._on_stop()
    assert not session.active()
    reps = sr.reports(D)
    assert len(reps) == 1 and reps[0]["stations"][0]["call"] == "OK1KIR"
