# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Details found by looking at every page (22/12/2026): the menu always at the same height, dates and texts, names that
do not cover each other, the values that must not get lost."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

import plotly.graph_objects as go
import pytest

from emelab import autofill, i18n, sdrconnect, ui, ui_live, ui_skydome

SRC = Path(ui.__file__).resolve().parent


def test_menu_height_is_set_in_one_place():
    """A page with its own space at the top moves the menu when you open it."""
    assert "padding-top:2.1rem!important" in (SRC / "app.py").read_text(encoding="utf-8")
    assert "scrollbar-gutter:stable" in (SRC / "app.py").read_text(encoding="utf-8")
    for f in SRC.glob("ui*.py"):
        assert not re.search(r"MainBlockContainer[^}]*padding-top", f.read_text(encoding="utf-8")), f.name


def test_no_rule_hides_the_frames():
    """The Sun/Moon Noise chart is a frame like the 1-pixel scripts: a rule on all of them hid it."""
    css = (SRC / "app.py").read_text(encoding="utf-8")
    assert not re.search(r"(stIFrame|iframe)[^{}]*\{[^}]*(opacity|display|visibility)", css)


def test_live_values_missing_are_a_dash():
    p = dict(ui_live.panel_pairs({"az": 12.34}, "22:00", "OK1KIR", None))
    assert p["Luna Az"] == "12.3°"
    assert p["Luna El"] == "—" and p["Sole–Luna"] == "—"


def test_empty_cells_have_no_none():
    seen = {}
    i18n._call(lambda *a, **k: seen.update(k), "dataframe", [{"a": None}])
    assert seen["placeholder"] == ""
    i18n._call(lambda *a, **k: seen.update(k), "data_editor", [{"a": None}], placeholder="x")
    assert seen["placeholder"] == "x"
    assert "data_editor" in i18n._HANDLED                    # the pages really go through that call


def test_names_on_the_moon_map_never_cover_each_other():
    """The Moon turns with the hour: the names that were apart at nine were one over the other at eleven."""
    from datetime import timezone

    from emelab import moon_map, ui_moon
    n = 640
    for h in range(0, 24 * 28, 31):
        t = datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(hours=h)
        info = moon_map.render(t, 41.525, 13.274, 100.0, size=n, up="north" if h % 2 else "zenith")[1]
        feats, (xp, yp, vis) = info["features"], info["north"]
        up = ui_moon._north_side(yp, n) == "top center"
        assert not vis or not up or yp > 23
        box = [("N", xp - 5, yp - 19 if up else yp + 4, 10)] if vis else []
        for f, s in zip(feats, ui_moon._name_sides(feats, n, info["north"])):
            w, x, y = 6.2 * len(f["name"]), f["x"], f["y"]
            x0 = x - w / 2 if s.endswith("center") else x if s.endswith("right") else x - w
            y0 = y - 19 if s.startswith("top") else y + 4 if s.startswith("bottom") else y - 7
            assert x0 >= -1 and x0 + w <= n + 1 and y0 >= -1 and y0 + 13 <= n + 1, (t, f["name"], s)     # not cut by the edge
            for name, bx, by, bw in box:
                ox, oy = min(x0 + w, bx + bw) - max(x0, bx), min(y0 + 13, by + 13) - max(y0, by)
                assert ox <= 2 or oy <= 4, (t, f["name"], name)
            box.append((f["name"], x0, y0, w))


def test_italian_dates_only_on_time_axes():
    i18n.set_lang("it")
    t = datetime(2026, 12, 22)
    f = go.Figure(go.Scatter(x=[t, t + timedelta(days=9)], y=[1, 2]))
    i18n._date_ticks(f)
    assert [x.value for x in f.layout.xaxis.tickformatstops][:3] == ["%H:%M:%S\n%d/%m", "%H:%M\n%d/%m", "%d/%m\n%Y"]
    assert f.layout.xaxis.tickformatstops[0].dtickrange[1] < 60_000        # few seconds on the axis: the seconds too
    f = go.Figure(go.Scatter(x=[0.05, 0.1, 0.15], y=[1, 2, 3]))
    i18n._date_ticks(f)
    assert not f.layout.xaxis.tickformatstops


def test_errors_in_plain_words():
    e = ConnectionRefusedError(111, "Connection refused")
    assert "Errno" not in sdrconnect.error_text(e) and "SDRconnect" in sdrconnect.error_text(e)
    assert autofill._why(TimeoutError()) == "nessuna risposta"
    assert i18n.tr(sdrconnect.error_text(e), "en").startswith("SDRconnect does not answer")


def test_utc_text():
    assert ui._utc_txt("2026-12-22T21:16:00Z") == "2026-12-22 21:16 UTC"
    assert ui._utc_txt(None) == "—"


def test_dome_names_do_not_cover_each_other():
    pts = [("Cyg A", 323.0, 5.0), ("V404 Cyg", 316.0, 2.5), ("Cyg X-1", 320.0, 0.8), ("Luna", 160.0, 75.0)]
    side = ui_skydome._label_sides(pts)
    assert side["Luna"] == "top center"
    assert side == {**side, "Cyg A": "top left", "V404 Cyg": "middle left", "Cyg X-1": "top right"}   # apart from each other


def test_qe_values_survive_the_other_pages():
    """TQ, TE and the solar flux went to their minimum after Moon or cold sky."""
    src = (SRC / "ui_noise.py").read_text(encoding="utf-8")
    assert 'S.setdefault("qe_tq"' not in src and "qe_keep" in src


def test_name_at_the_edge_of_the_sky_is_not_cut():
    """V404 Cyg at 0.1° next to Cyg A: every side was taken and its name went under the axis."""
    sides = ui_skydome._label_sides([("Cyg A", 326.0, 3.0), ("V404 Cyg", 318.2, 0.1)])
    assert sides["V404 Cyg"].startswith("top")


def test_hour_at_the_horizon_is_not_cut():
    """23/12/2026: the Moon rises at 15:45, its «16» was drawn half below the axis of the Sky dome."""
    from datetime import datetime, timedelta, timezone
    for h in range(0, 48, 3):
        t = datetime(2026, 12, 23, 3, 52, tzinfo=timezone.utc) + timedelta(hours=h)
        tracks, *_ = ui_skydome._background(t, 41.52, 13.29, 100.0)
        fig = ui_skydome._dome([], 24.0, {"t_c": 7.0, "rh": 90.0, "p_hpa": 1013.0}, tracks, None, None, 0.35, [], [], [])
        hours = [y for tr in fig.data if tr.type == "scatter" and tr.mode == "text" and tr.textfont.size == 9 for y in tr.y]
        assert hours and min(hours) > 4, t


def test_no_name_is_cut_by_the_edges_of_the_sky():
    """23/12/2026: «Cas A» at 358° of azimuth was cut at the right edge. One body all around, at every height."""
    for name in ("Cas A", "V404 Cyg", "Cyg X-1"):
        for az in range(0, 361, 2):
            for el in range(1, 90, 4):
                w, side = 1.6 * (len(name) + 1), ui_skydome._label_sides([(name, az, el)])[name]
                x = az - w / 2 if side.endswith("center") else az if side.endswith("right") else az - w
                assert -1 <= x and x + w <= 361, (name, az, el, side)
                assert not (el > 84 and side.startswith("top")), (name, az, el, side)


def test_names_around_the_pointing_are_not_cut_nor_covered():
    f = ui_skydome._zoom_side
    assert f(0.0, 0.0, 40, [], 5.0) == "top center"
    assert f(0.0, 0.97, 9, [], 5.0) == "bottom center" and f(0.0, -0.97, 9, [], 5.0) == "top center"
    assert f(0.05, 0.02, 9, [(0.0, 0.0, 9, "top center")], 5.0) == "bottom center"


def test_moon_at_the_zenith_of_the_pacific_does_not_cover_the_colour_bar():
    from emelab import ui_dpol
    assert ui_dpol._beside(158.0, 16) == {"xanchor": "right", "xshift": -16}
    assert ui_dpol._beside(-179.0, 16) == ui_dpol._beside(13.3, 16) == {"xanchor": "left", "xshift": 16}


def test_the_line_of_now_does_not_cross_the_declination():
    from datetime import datetime, timedelta

    from emelab import ui_moon
    t = datetime(2026, 12, 23, 9, 25)
    ext = [(t + timedelta(hours=4), 27.6, "max"), (t + timedelta(days=13), -27.6, "min")]
    near, far = ui_moon._dec_plot([(t, 27.5), (t + timedelta(days=20), 0.0)], ext, t).layout.annotations
    assert near.x == t and near.xanchor == "left" and near.xshift > 0
    assert far.x == ext[1][0] and far.xanchor is None


def test_a_better_dish_surface_never_costs_db():
    """A setup without its surface error is taken as 0.30 mm everywhere: halving it gains, it does not lose (22/12/2026)."""
    from emelab import analysis
    s = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "gain_dbi": 53.0, "nf_db": 0.7, "line_loss_db": 0.2, "edge_taper_db": 12}
    r = next(x for x in analysis.improvements(s) if "RMS" in x["label"])
    assert r["d_gt"] > 0.2 and r["d_echo"] == pytest.approx(2 * r["d_gt"])


def test_table_texts_are_shown_whole():
    """Notes were cut in the tables of RF Power, GPSDO, Market and Library: the column is as wide as the text, or the rows wrap."""
    note = "TWT modificato per 24 GHz; 18.2 W misurati al feed con twist WR-42 diretto (14 W con guida flessibile)"
    rows = [{"Sigla": "RW1136", "Note": note}, {"Sigla": None, "Note": ""}]
    cfg, high = ui.whole_cells(rows, {"Sigla": 180, "Note": 1500})
    assert high is None and cfg["Note"]["width"] > 6 * len(note) and cfg["Sigla"]["width"] < 90
    cfg, high = ui.whole_cells(rows, {"Note": 440})
    assert cfg["Note"]["width"] == 440 and high > 64   # Streamlit wraps only over 64 px


def test_dome_names_leave_the_stars_uncovered():
    """«Ori A» was written over the belt of Orion: unreadable (23/12/2026)."""
    belt = [(208.0, 43.2), (209.5, 43.6), (211.0, 44.2)]
    assert ui_skydome._label_sides([("Ori A", 208.5, 38.0)])["Ori A"] == "top center"
    assert ui_skydome._label_sides([("Ori A", 208.5, 38.0)], belt)["Ori A"] != "top center"


def test_status_line_leaves_out_whole_items_and_never_the_warning(monkeypatch):
    """A long reason of a protection cut the other texts of the line in the middle; the warning stays first."""
    from types import SimpleNamespace

    from emelab import dish, ui_dish
    out = []
    d = SimpleNamespace(last={}, motion=None, applying=None, message="", armed=False, link="COM6", firmware="6.x", error="il Controller non risponde")
    monkeypatch.setattr(dish, "get", lambda: d)
    monkeypatch.setattr(ui_dish, "_windows_now", lambda *a: None)
    monkeypatch.setattr(ui_dish, "_hpbw", lambda D: (24.0, 0.35))
    monkeypatch.setattr(ui_dish._st, "html", out.append)
    ui_dish._status_bar(None)
    bits = out[0].split("class='dbits'>")[1]
    assert bits.index("⚠️") < bits.index("COM6")
    assert ".dbits{" in ui_dish.CSS and "flex-wrap:wrap" in ui_dish.CSS


def test_a_pass_going_on_keeps_its_true_start(monkeypatch):
    """Seen 23/12: «from 19:00» or «from 21:00» for the same Moon, only because it was opened at that hour."""
    from datetime import timezone
    from types import SimpleNamespace as NS

    from emelab import dish, ui_dish
    stn = {"lat": 41.525, "lon": 13.274, "height_m": 200.0}
    d = NS(off={"az": 0.0, "el": 0.0})
    monkeypatch.setattr(ui_dish, "_shown", lambda d: "moon")
    monkeypatch.setattr(ui_dish, "_useful_limits", lambda d: {"az": (80.5, 209.5), "el": (-.5, 89.5)})
    got = []
    for h, m in ((16, 30), (18, 41), (20, 1), (22, 20)):

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 22, h, m, tzinfo=timezone.utc)
        monkeypatch.setattr(ui_dish, "datetime", Clock)
        w = ui_dish._windows_now(NS(station=lambda: stn), d)
        assert w[0][1] > Clock.now() and len(w) >= 6
        got.append(w[0])
    for a, b, e in got[1:]:
        assert abs((a - got[0][0]).total_seconds()) < 30 and abs((b - got[0][1]).total_seconds()) < 30 and abs(e - got[0][2]) < .2
    assert dish.reachable("moon", got[0][0] + timedelta(minutes=2), stn, {"az": (80.5, 209.5), "el": (-.5, 89.5)}, (0, 0), None)[0]
    assert not dish.reachable("moon", got[0][0] - timedelta(minutes=2), stn, {"az": (80.5, 209.5), "el": (-.5, 89.5)}, (0, 0), None)[0]


def test_useful_label_stays_clear_of_the_now_line_and_of_the_pass():
    """«useful 19:00–23:28» had the line of now through it; every day of a year, Moon, Sun and Venus."""
    from datetime import datetime, timedelta, timezone

    from emelab import dish, ui_dish
    stn = {"lat": 41.525, "lon": 13.274, "h_m": 100}
    bad = 0
    for k in ("moon", "sun", "venus"):
        for day in range(0, 365, 5):
            now = datetime(2027, 1, 1, (day * 7) % 24, 17, tzinfo=timezone.utc) + timedelta(days=day)
            ts = [now - timedelta(hours=1) + timedelta(minutes=30 * i) for i in range(37)]
            el = [dish.target_azel(k, t, stn, None)[1] for t in ts]
            up = [t for t, e in zip(ts, el) if e > 2]
            if len(up) < 6:
                continue
            x, y = ui_dish._useful_place(up[0], up[-1], now, ts, el)
            assert ts[0] <= x <= ts[-1] - timedelta(hours=5)
            bad += x < now < x + timedelta(hours=5) or any(x <= t <= x + timedelta(hours=5) and abs(e - y) < 6 for t, e in zip(ts, el))
    assert bad == 0


def test_dish_and_cold_sky_names_leave_the_crosshair_free():
    """The arm of the crosshair ran through «Parabola», which touched «cielo freddo» when the dish is on the suggested point."""
    from emelab.ui_skydome import _label_sides, _off_cross
    dish, cold = "🎯 Parabola", "❄️ cielo freddo"
    for el in range(5, 90, 5):
        for star in ([], [(190.5, el + 6.0)], [(190.0, el - 7.0)]):
            s = _label_sides([(dish, 190.0, float(el)), (cold, 190.4, el + 0.3)], star, (dish, cold))
            assert s[dish] != s[cold], (el, star, s)
    assert _off_cross("x", "bottom center").endswith("<br>x") and _off_cross("x", "top center").startswith("x<br>")


def test_qe_start_values_stay_marked_as_assumed(monkeypatch):
    """TQ starts from the elevation of the Moon: a few minutes later it was no longer called assumed, though untouched."""
    from streamlit.testing.v1 import AppTest

    def page():
        import streamlit as st
        from emelab import qe_calc, ui_noise
        qe_calc.tq_suggested = lambda f, el: st.session_state["now"]
        ui_noise._expected = lambda *a, **k: (None, None)
        ui_noise.active.setup = lambda D: {"band_ghz": 24.048}
        st.session_state["qe_shown"] = True
        ui_noise.qe_box({})

    def assumed(at):
        return next((m.value for m in at.markdown if "●" in m.value), "")
    from emelab import qe_calc, ui_noise
    for o, n in ((qe_calc, "tq_suggested"), (ui_noise, "_expected"), (ui_noise.active, "setup")):
        monkeypatch.setattr(o, n, getattr(o, n))                 # put back at the end
    at = AppTest.from_function(page, default_timeout=60)
    at.session_state["now"] = 103.5
    at.run(timeout=30)
    assert not at.exception and "TQ, TE, SFU" in assumed(at)
    at.session_state["now"] = 104.4                              # the Moon has moved
    at.run()
    assert at.number_input(key="qe_tq").value == 103.5 and "TQ, TE, SFU" in assumed(at)
    at.number_input(key="qe_tq").set_value(80.0).run()           # typed by hand: not assumed any more
    assert "TQ" not in assumed(at) and "TE, SFU" in assumed(at)
    at.button(key="qe_defaults").click().run()
    assert at.number_input(key="qe_tq").value == 104.4 and "TQ, TE, SFU" in assumed(at)


def test_stop_stays_in_the_other_tabs_during_apply_offset(monkeypatch):
    from types import SimpleNamespace

    from emelab import dish, ui_dish
    shown = []
    page = SimpleNamespace(button=lambda *a, **k: shown.append(k.get("key")), container=ui_dish.st.container)
    monkeypatch.setattr(ui_dish, "st", page)                     # not its button: that proxy is shared by all the pages
    monkeypatch.setattr(ui_dish, "_quick_js", lambda: None)
    for armed, applying, there in ((True, "", True), (False, "fermo la parabola", True), (False, "", False)):
        monkeypatch.setattr(dish, "_one", SimpleNamespace(open=True, armed=armed, applying=applying))
        shown.clear()
        ui_dish.sidebar_stop()
        assert bool(shown) == there


def test_crowded_names_in_the_sky_step_aside():
    """23/12/2026 21:59: «Cyg A» was drawn over «Cyg X-1» low in the north-west. Every few hours for a year."""
    from datetime import datetime, timedelta, timezone

    from emelab import skydome
    rank, covered, n = {"sun": 0, "moon": 1, "planet": 2}, [], 0

    def ink(name, az, el, side):
        w = 1.6 * len(name)
        y = {"t": el + 4.0, "b": el - 7.8, "m": el - 1.8}[side[0]]
        gap = 2.1 if side[0] == "m" else 0.0
        return (az - w / 2 if side.endswith("center") else az + gap if side.endswith("right") else az - gap - w), y, w, 3.6

    for h in [0] + list(range(1, 365 * 24, 11)):
        t = datetime(2026, 12, 23, 20, 59, tzinfo=timezone.utc) + timedelta(hours=h)
        bl = sorted((b for b in skydome.bodies(t, 41.52, 13.29, 100.0) if b["el"] > 0),
                    key=lambda b: (rank.get(b["kind"], 3), -(b.get("flux_jy") or 0)))
        pts = [(b["name"], b["az"], b["el"]) for b in bl]
        side = ui_skydome._label_sides(pts)
        r = [ink(*p, side[p[0]]) for p in pts]
        n += 1
        hit = [(pts[i][0], pts[j][0]) for i in range(len(r)) for j in range(i)
               if r[i][0] < r[j][0] + r[j][2] and r[j][0] < r[i][0] + r[i][2] and
               r[i][1] < r[j][1] + r[j][3] and r[j][1] < r[i][1] + r[i][3]]
        assert h or not hit, hit
        covered += [(t, x) for x in hit]
    assert len(covered) <= n * 0.005, covered           # only bodies really on the same spot at the horizon


def test_perigee_never_reads_minus_zero():
    """«356,888 km (-0.0 dB relative to perigee)»; at apogee the echo is weaker everywhere, not «+2.3 dB»."""
    ui_src, moon_src = ((SRC / f).read_text(encoding="utf-8") for f in ("ui.py", "ui_moon.py"))
    assert "round(now['perigee_db'], 1) + 0.0" in ui_src and f"{round(-0.02, 1) + 0.0:+.1f}" == "+0.0"
    assert "2.2 dB" not in ui_src + moon_src and "-40 * math.log10(p[1] / moon.PERIGEE_KM)" in moon_src


def test_names_are_drawn_over_every_symbol():
    """23/12/2026 22:17: the C of «Cyg X-1» was under the diamond of Cyg A, both near the horizon."""
    from datetime import datetime, timezone

    from emelab import skydome
    t = datetime(2026, 12, 23, 21, 17, tzinfo=timezone.utc)
    bl = skydome.bodies(t, 41.52, 13.29, 100.0)
    fig = ui_skydome._dome(bl, 24.0, {"t_c": 7.0, "rh": 90.0, "p_hpa": 1013.0}, ui_skydome._background(t, 41.52, 13.29, 100.0)[0],
                           None, None, 0.35, [], [], [])
    sc = [tr for tr in fig.data if tr.type == "scatter"]
    names = [i for i, tr in enumerate(sc) if tr.mode == "markers+text"]
    assert len(names) == sum(b["el"] > 0 for b in bl)
    assert all(tr.marker.opacity == 0 for tr in sc[min(names):] if tr.mode == "markers+text")
    assert not [i for i, tr in enumerate(sc) if i > min(names) and tr.mode == "markers" and tr.x[0] is not None]


def test_texts_call_every_tab_by_its_name():
    """A text that sends to a tab («📒 Diario misure») uses, in English too, the name written in the menu."""
    from emelab.i18n_catalog import ENTRIES
    src = (SRC / "app.py").read_text(encoding="utf-8")
    tabs = re.findall(r'\("\w+", "([^"]+)", ', src[src.index("TABS = ["):src.index("DEFAULT_ORDER")])
    en = dict(ENTRIES)
    assert len(tabs) > 30
    wrong = []
    for text, tr in ENTRIES:
        for tab in tabs:
            icon, name = tab.split(" ", 1)
            if tab in text and icon in tr and en.get(tab, tab).split(" ", 1)[1] not in tr:
                wrong.append((name, tr))
    assert not wrong


def test_no_number_reads_minus_zero():
    """«−0.000°» or «-0.00 dB» for a value that rounds to zero: numbers written with their sign use the z option.
    The browser's own templates (%{y:+.0f}) do not have it."""
    from emelab import ui_dish
    assert ui_dish.num(-0.0004) == ui_dish.num(0.0) and "−" not in ui_dish.num(-0.0004, sign=True)
    assert ui_dish.num(-0.0006).startswith("−")
    for f in SRC.glob("**/*.py"):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for m in re.finditer(r"\{+[^{}]*:\+,?\.\d+f\}", line):
                assert line[:m.start()].endswith("%"), f"{f.name}:{n} {m[0]}"


def test_no_number_reads_as_an_exponent():
    """Dpol by day: «1.01e+03» turns of Faraday at 144 MHz instead of «1010»."""
    from emelab.stations import sig
    assert [sig(v) for v in (1012.4, 112.0, 0.000413, 0.0, 25.0, 100000)] == ["1010", "112", "0.000413", "0", "25", "100000"]
    assert sig(1234.5, 4, sign=True) == "+1234" and sig(-0.5, sign=True) == "-0.5" and sig(1.234e-7, 2) == "1.2·10⁻⁷"
    for f in SRC.glob("*.py"):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            assert not re.search(r"\{[^{}]*:\+?\.[1-5]g\}", line), f"{f.name}:{n} {line.strip()[:80]}"
