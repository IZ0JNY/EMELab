"""EME session: pop-ups and alarms only between «▶ Inizia sessione EME» and «■ Termina sessione» (Ivan, 0.1.28)."""
from datetime import datetime, timedelta, timezone


def test_start_stop_and_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import session
    assert not session.active()
    t0 = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)
    session.start(t0)
    assert session.started(now=t0 + timedelta(minutes=30)) == t0
    assert session.active(now=t0 + timedelta(hours=11))
    assert not session.active(now=t0 + timedelta(hours=13))      # forgotten on: ends by itself
    session.stop()
    assert not session.active(now=t0 + timedelta(minutes=1))


def test_bad_values_mean_no_session():
    from emelab import session
    assert session.started({"eme_session_utc": "rubbish"}) is None
    assert session.started({"eme_session_utc": None}) is None
    now = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)
    assert session.started({"eme_session_utc": (now + timedelta(hours=1)).isoformat()}, now) is None   # in the future


def test_elapsed():
    from emelab import session
    t = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)
    assert session.elapsed(t, t + timedelta(minutes=12)) == "12 min"
    assert session.elapsed(t, t + timedelta(minutes=65)) == "1 h 05 min"
