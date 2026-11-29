"""💾 Backup e ripristino: one archive with all the data, restored exactly, with a safety backup first; the database
is copied while open (WAL, another connection writing) and restored into the open connection."""
import json
import sqlite3
import zipfile

import pytest


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = tmp_path / "cfg"
    c.mkdir()
    monkeypatch.setenv("EMELAB_CONFIG", str(c))
    return c


def _populate(cfg):
    from emelab import db as edb, settings
    D = edb.DB()
    D.save_station(callsign="IZ0XXX", locator="jn45fa", lat=45.0, lon=9.0, height_m=100.0)
    D.save_setup("10 GHz", 10.368, {"D_m": 1.2})
    settings.save_settings(tabs=["live"], wsjtx_presets={"10": {"mode": "Q65-60D"}})
    (cfg / "datasheets").mkdir()
    (cfg / "datasheets" / "lna.pdf").write_bytes(b"%PDF-1.4 lna")
    (cfg / "literature_mine.json").write_text("[]", encoding="utf-8")
    (cfg / "webview").mkdir()
    (cfg / "webview" / "cache.bin").write_bytes(b"x" * 100)
    (cfg / "terrain").mkdir()
    (cfg / "terrain" / "tile.png").write_bytes(b"t")
    (cfg / "server.log").write_text("log")
    (cfg / "q65lab").mkdir()
    (cfg / "q65lab" / "a.wav").write_bytes(b"RIFF")
    return D


def test_backup_contains_user_data_not_caches(cfg, tmp_path):
    from emelab import backup as bk
    D = _populate(cfg)
    out = bk.create(tmp_path / "usb", D.path)
    assert out.name.startswith("EMELab-backup-") and out.suffix == ".zip"
    names = set(zipfile.ZipFile(out).namelist())
    assert {"emelab_backup.json", "emelab.sqlite", "settings.json", "datasheets/lna.pdf", "literature_mine.json",
            "q65lab/a.wav"} <= names
    assert not any(n.startswith(("webview", "terrain")) or n == "server.log" or n.endswith(("-wal", "-shm")) for n in names)
    man = bk.read_manifest(out)
    assert man["counts"]["setups"] == 1 and man["counts"]["locator"] == "JN45FA"
    assert not list((tmp_path / "usb").glob("*.tmp"))
    no_wav = bk.create(tmp_path / "usb2", D.path, include_q65=False)
    assert "q65lab/a.wav" not in zipfile.ZipFile(no_wav).namelist()


def test_open_db_with_pending_wal_is_copied(cfg, tmp_path):
    """A row committed by another open connection (still in the -wal file) is in the backup."""
    from emelab import backup as bk
    D = _populate(cfg)
    other = sqlite3.connect(str(D.path))
    other.execute("PRAGMA journal_mode=WAL")
    other.execute("INSERT INTO setups (name, band_ghz, created_utc, data) VALUES ('24', 24.048, '2026-11-28T00:00:00Z', '{}')")
    other.commit()
    out = bk.create(tmp_path / "usb", D.path)
    assert bk.read_manifest(out)["counts"]["setups"] == 2
    other.close()


def test_restore_replaces_data_and_makes_safety_backup(cfg, tmp_path):
    from emelab import backup as bk, settings
    D = _populate(cfg)
    arch = bk.create(tmp_path / "usb", D.path)
    # the data change after the backup
    D.save_setup("47 GHz", 47.088, {})
    D.save_station(callsign="IZ0YYY")
    settings.save_settings(tabs=["moon"])
    (cfg / "datasheets" / "new.pdf").write_bytes(b"%PDF new")
    (cfg / "datasheets" / "lna.pdf").write_bytes(b"changed")
    r = bk.restore(arch, D.path)
    # the open connection sees the restored database
    assert len(D.setups()) == 1 and D.station()["callsign"] == "IZ0XXX"
    assert settings.load_settings()["tabs"] == ["live"]
    assert (cfg / "datasheets" / "lna.pdf").read_bytes() == b"%PDF-1.4 lna"
    assert not (cfg / "datasheets" / "new.pdf").exists()
    assert (cfg / "webview" / "cache.bin").exists() and (cfg / "terrain" / "tile.png").exists()   # caches untouched
    assert r["safety"].parent == cfg / "backups" and r["failed"] == []
    # the safety backup holds the data of before: restoring it brings them back
    bk.restore(r["safety"], D.path)
    assert len(D.setups()) == 2 and D.station()["callsign"] == "IZ0YYY"
    assert (cfg / "datasheets" / "new.pdf").exists()
    found = bk.list_archives(tmp_path / "usb", bk.safety_dir())
    assert any(a["safety"] for a in found) and any(not a["safety"] for a in found)


def test_bad_archives_are_refused_and_nothing_changes(cfg, tmp_path):
    from emelab import backup as bk
    D = _populate(cfg)
    junk = tmp_path / "x.zip"
    junk.write_bytes(b"not a zip")
    with pytest.raises(ValueError):
        bk.restore(junk, D.path)
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("emelab_backup.json", json.dumps({"app": "EMELab"}))
        z.writestr("../outside.txt", "x")
    with pytest.raises(ValueError):
        bk.restore(evil, D.path)
    broken = tmp_path / "broken.zip"
    with zipfile.ZipFile(broken, "w") as z:
        z.writestr("emelab_backup.json", json.dumps({"app": "EMELab", "db": "emelab.sqlite"}))
        z.writestr("emelab.sqlite", b"SQLite format 3\x00" + b"\x00" * 200)
    with pytest.raises(Exception):
        bk.restore(broken, D.path)
    assert D.station()["callsign"] == "IZ0XXX"
    assert not (tmp_path / "outside.txt").exists()
    assert not list((cfg / "backups").glob("*.zip")) if (cfg / "backups").exists() else True


def test_safety_backups_are_pruned(cfg, tmp_path):
    from emelab import backup as bk
    D = _populate(cfg)
    arch = bk.create(tmp_path / "usb", D.path)
    for i in range(7):
        (bk.safety_dir() / f"EMELab-backup-2026010{i}-000000-prima-del-ripristino.zip").write_bytes(arch.read_bytes())
    bk.restore(arch, D.path)
    assert len(list(bk.safety_dir().glob("*.zip"))) == bk.SAFETY_KEEP


def test_panel_backup_and_restore_in_app(cfg, tmp_path, monkeypatch):
    """The panel in 🗄️ Database makes a backup to the chosen folder and restores it after the confirmation."""
    import os
    from streamlit.testing.v1 import AppTest
    from emelab import settings
    D = _populate(cfg)
    settings.save_settings(backup_dir=str(tmp_path / "usb"), tabs=None)   # every tab (conftest)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    at.button(key="bk_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    zips = list((tmp_path / "usb").glob("EMELab-backup-*.zip"))
    assert len(zips) == 1
    assert any(zips[0].name in s.value for s in at.success), [s.value for s in at.success]
    D.save_setup("47 GHz", 47.088, {})
    at.run()
    assert at.button(key="bk_rst").disabled
    at.checkbox(key="bk_ok").check().run()
    at.button(key="bk_rst").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(D.setups()) == 1
    assert any("prima-del-ripristino" in s.value for s in at.success)
    assert not at.checkbox(key="bk_ok").value and at.button(key="bk_rst").disabled
