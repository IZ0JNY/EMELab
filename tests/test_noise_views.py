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


def test_hot_spots_finds_bright_regions_on_the_disc():
    import io
    from PIL import Image, ImageDraw
    from emelab import ui_noise_views as v
    img = Image.new("L", (512, 512), 0)
    d = ImageDraw.Draw(img)
    r = v.R_AIA * 512
    d.ellipse([256 - r, 256 - r, 256 + r, 256 + r], fill=60)
    d.ellipse([300, 200, 316, 216], fill=250)              # the brightest
    d.ellipse([180, 300, 194, 314], fill=180)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    spots = v.hot_spots(buf.getvalue())
    assert len(spots) == 2 and spots[0][2] > spots[1][2] > v.HOT_K
    assert spots[0][0] > 0 > spots[0][1] and spots[1][0] < 0 < spots[1][1]   # right/up, then left/down
