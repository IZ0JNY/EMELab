"""Sun/Moon Noise views: button zoom, cold-sky suggestion and check."""
from datetime import datetime, timezone

import pytest

from emelab import viewctl


def test_zoom_range_narrows_and_stays_inside():
    assert viewctl.zoom_range(0, 360, 0) == [0, 360]
    r = viewctl.zoom_range(0, 360, 2, 350)
    assert r[1] - r[0] == pytest.approx(90) and r[1] <= 360 and r[0] >= 0


def test_crop_keeps_size():
    from PIL import Image
    img = Image.new("RGB", (200, 100))
    assert viewctl.crop(img, 2).size == (200, 100)


def test_cold_sky_point_is_clear():
    pytest.importorskip("erfa")
    from emelab import ui_noise_views as v
    t = datetime(2026, 12, 18, 17, 0, tzinfo=timezone.utc)
    sg = v.suggest(t, 41.75, 12.95, 100.0, 10.368, 2.4, 0.65, 12.0)
    b = sg["best"]
    assert b is not None and abs(b["el"] - sg["moon"]["el"]) < 0.01 and b["daz"] >= 10
    assert v.check(b["az"], b["el"], t, 41.75, 12.95, 100.0, 10.368, 2.4, 0.65, 12.0) == []
    mo = sg["moon"]
    assert v.check(mo["az"], mo["el"], t, 41.75, 12.95, 100.0, 10.368, 2.4, 0.65, 12.0)    # on the Moon: not cold
