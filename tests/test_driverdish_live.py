"""DriverDish is gone from EMELab (Ivan, 22/12/2026): no telnet client, no reading, no text but the import of its settings."""
from pathlib import Path

from emelab import dish, ea3hmj, i18n_catalog

ROOT = Path(dish.__file__).parent


def test_geometry():
    assert abs(ea3hmj.angle_between(10, 0, 11, 0) - 1.0) < 1e-9
    assert abs(ea3hmj.angle_between(0, 89, 180, 89) - 2.0) < 1e-9
    assert abs(ea3hmj.pointing_loss_db(0.1, 1.0) - 0.12) < 1e-9


def test_nothing_talks_to_driverdish():
    for p in ROOT.glob("*.py"):
        s = p.read_text(encoding="utf-8")
        for w in ("dd_live", "dd_host", "driverdish_query", "DriverDishMonitor", "dish_native"):
            assert w not in s, (p.name, w)


def test_driverdish_named_only_by_its_import():
    left = [a for a, b in i18n_catalog.ENTRIES if "DriverDish" in a]
    assert all("Importa" in a or "Prende da" in a or "config\\main" in a or "non riconosciuto" in a or "EA3HMJ" in a for a in left), left


def test_other_tabs_read_the_controller(monkeypatch):
    from emelab import ui_live
    monkeypatch.setattr(dish, "_one", None)
    assert ui_live.dd_status() == (None, "off")

    class D:
        open, connected, last, error, error_since = True, True, {"dish_az": 1.0, "tracking": True}, None, None
    monkeypatch.setattr(dish, "_one", D())
    assert ui_live.dd_status() == (D.last, None)
