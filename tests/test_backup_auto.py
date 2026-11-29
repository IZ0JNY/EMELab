"""0.1.30: automatic backup at the end of every EME session and once a week."""
from datetime import datetime, timedelta


def test_auto_backup_end_of_session(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import backup, db, session, settings
    D = db.DB(tmp_path / "emelab.sqlite")
    D.upsert_station("IK0ABC")
    D.commit()
    usb = tmp_path / "usb"
    settings.save_settings(auto_backup_copy=True, backup_dir=str(usb))
    session.start()
    session._on_stop()
    for t in __import__("threading").enumerate():
        if t.name == "emelab-auto-backup":
            t.join(60)
    a = backup.auto_settings()["last"]
    assert a["reason"] == "fine sessione" and not a.get("error"), a
    arch = backup.list_archives(backup.auto_dir())
    assert len(arch) == 1 and arch[0]["auto"] and arch[0]["counts"]["stations"] == 1
    assert (usb / arch[0]["name"]).exists()
    assert not backup.auto_due()                       # just made: the weekly one is not due


def test_auto_backup_keeps_the_last_five(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import backup
    for i in range(7):
        (backup.auto_dir() / f"{backup.PREFIX}2026110{i}-1200.zip").write_bytes(b"x")
    backup._prune_auto()
    assert len(list(backup.auto_dir().glob("*.zip"))) == backup.AUTO_KEEP


def test_auto_due_and_off(tmp_path):
    from emelab import backup
    now = datetime(2026, 11, 29, 20, 0).astimezone()
    assert backup.auto_due({}, now)
    assert not backup.auto_due({"auto_backup_on": False}, now)
    recent = {"when": (now - timedelta(days=2)).isoformat()}
    old = {"when": (now - timedelta(days=9)).isoformat()}
    assert not backup.auto_due({"auto_backup": recent}, now)
    assert not backup.auto_due({"backup": recent, "auto_backup": old}, now)      # one made by hand counts too
    assert backup.auto_due({"auto_backup": old}, now)
