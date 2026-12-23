"""Buttons and switches that broke the page when pressed (found by pressing every one of them, 23/12/2026)."""
import pytest

pytest.importorskip("erfa")
from streamlit.testing.v1 import AppTest


def test_gpsdo_nmea_read_shows_the_result(tmp_path, monkeypatch):
    """The result was stored under the button's own key, which Streamlit refuses: «Read» always gave an error."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import gpsdo
    monkeypatch.setattr(gpsdo, "serial_ports", lambda: [("COM9", "NMEA")])
    monkeypatch.setattr(gpsdo, "read_serial", lambda *a: {"sentences": 4, "fix": True, "sats_used": 9, "sats_seen": 12,
                                                          "utc": "17:00:00"})

    def page():
        from emelab import ui_gpsdo
        ui_gpsdo._status_box({})
    at = AppTest.from_function(page, default_timeout=60).run()
    at.button(key="gp_nmea_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("17:00:00" in i.value for i in at.info)


def test_nanoham_hide_switch_is_one_setting_on_two_pages(tmp_path, monkeypatch):
    """Measures and charts have the same switch: each kept its own value and they switched each other back for ever,
    with the page frozen."""
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))

    def page():
        from emelab import ui_nanoham
        cfg = ui_nanoham.load_cfg()
        ui_nanoham._hide_toggle(cfg, "nh_hide_off")
        ui_nanoham._hide_toggle(cfg, "nh_hide_off_g")
    from emelab import ui_nanoham
    at = AppTest.from_function(page, default_timeout=20).run()
    for key, want in (("nh_hide_off", False), ("nh_hide_off_g", True), ("nh_hide_off_g", False), ("nh_hide_off", True)):
        at.toggle(key=key).set_value(want).run()
        assert not at.exception
        assert [t.value for t in at.toggle] == [want, want] and ui_nanoham.load_cfg()["hide_off"] is want


def _full_log(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    from emelab import analysis, db as edb
    D = edb.DB()
    D.save_station(callsign="IZ0XXX", locator="JN61PM", lat=41.52, lon=13.29, height_m=100.0)
    setup = {"band_ghz": 24.048, "D_m": 2.4, "eta_ap": 0.6, "gain_dbi": 53.3, "tx_w": 20, "nf_db": 0.7,
             "line_loss_db": 0.2, "spill": 0.9, "edge_taper_db": 12}
    sid = D.save_setup("24", 24.048, setup)
    t0 = datetime(2026, 11, 20, 11, 15, tzinfo=timezone.utc)
    for i in range(30):
        t, b = t0 + timedelta(hours=i), "10G" if i % 2 else "24G"
        D.add_qso(utc=t, call=f"DL{i}XX" if i % 3 else "OK1KIR", band=b, freq_mhz=24048.1, mode="Q65", rst_sent=str(-10 - i % 7),
                  rst_rcvd="-12", locator="JN79DW", calc={"ground_km": 939.0, "eme_path_km": 714130.0, "moon_el": 20.0 + i,
                                                          "moon_az": 120.0, "mutual_spread_hz": 100.0 + i})
        snap = analysis.snapshot(D.station(), setup, t, {"t_c": 10, "rh": 70})
        D.add(utc=t, setup_id=sid, band_ghz=24.048, kind=("sun", "moon", "cold_sky", "ground")[i % 4], y_db=3.123456,
              calc=snap, t_c=10.123456, rh=70)
    D.commit()
    return D


def test_log_and_diary_with_many_rows(tmp_path, monkeypatch):
    """Found with a full log: six decimals in the measurements table, «715.0» km, one legend entry per QSO in the map,
    the direction of the Sun beside a cold-sky reading, «10 GHz» and other colours than the bands' own in the charts."""
    import json
    _full_log(tmp_path, monkeypatch)

    def diary():
        from emelab import db, ui
        ui._log(db.DB())

    def log():
        from emelab import db, ui
        ui._logbook_tab(db.DB())

    def charts():
        from emelab import db, ui
        ui._charts_tab(db.DB())

    from emelab import ui
    assert ui._dec(2)(-0.001) == "0.00" and ui._dec(0)(239.0) == "239" and ui._dec(1)(float("nan")) == ""
    at = AppTest.from_function(diary, default_timeout=60).run()
    assert not at.exception
    df = at.dataframe[0].value
    assert df[df["Tipo"].str.startswith("Cielo freddo")]["EL"].isna().all()
    assert df[df["Tipo"].str.startswith("Rumore lunare")]["EL"].notna().all()
    at = AppTest.from_function(log, default_timeout=60).run()
    assert not at.exception
    assert set(next(d.value for d in at.dataframe if "Distanza (km)" in d.value.columns)["Distanza (km)"]) == {"939"}
    fig = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert [t["name"] for t in fig["data"] if t.get("showlegend")] == ["10GHz", "24GHz"]
    at = AppTest.from_function(charts, default_timeout=60).run()
    assert not at.exception
    from emelab.logbook import BAND_COLORS
    cols = {t.get("name"): (t.get("marker") or {}).get("color") for p in at.get("plotly_chart")
            for t in json.loads(p.proto.spec)["data"]}
    assert cols["10GHz"] == BAND_COLORS["10G"] and cols["24GHz"] == BAND_COLORS["24G"]
    at.radio(key="pl_src").set_value("Misure").run()
    names = {t.get("name") for p in at.get("plotly_chart") for t in json.loads(p.proto.spec)["data"]}
    assert not at.exception and "cold_sky" not in names and any("Cielo freddo" in (n or "") for n in names)


def test_equation_of_a_fit_reads_like_an_equation():
    from emelab import plots
    assert plots.equation([-0.0142, -17.34]) == "y = −0.0142·x − 17.34"
    assert plots.equation([2, 3]) == "y = 2·x + 3"


def test_every_parameter_of_the_charts_has_a_name(tmp_path, monkeypatch):
    """«f_ghz», «moon_a_slant_db»… were in the lists of the Charts tab as written in the program."""
    from emelab import i18n, plots
    D = _full_log(tmp_path, monkeypatch)
    for rows in (plots.rows_from_qsos(D.qsos()), plots.rows_from_measurements(D.measurements())):
        cols = plots.numeric_columns(rows)
        assert len(cols) > 5 and not [c for c in cols if c not in plots.LABELS]
    i18n.set_lang("en")
    try:
        same = [v for v in plots.LABELS.values() if i18n.tr(v) == v]
    finally:
        i18n.set_lang("it")
    assert set(same) <= {"Mutual spread (Hz)"}, same


def test_time_axis_with_numpy_dates_can_be_zoomed():
    """The fitted line of the time series has numpy dates: no zoom buttons and English months in the Italian page."""
    import datetime as dt
    import numpy as np
    import plotly.graph_objects as go
    from emelab import charts, i18n
    t = [dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc), dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)]
    fig = go.Figure([go.Scatter(x=t, y=[1, 2]),
                     go.Scatter(x=np.array(["2026-07-01", "2026-12-01"], "datetime64[ns]"), y=[1, 2])])
    lo, hi, is_date, _ = charts._extent(fig, "x")
    assert is_date and round((hi - lo) / 86_400_000) == 153
    i18n._date_ticks(fig)
    assert fig.layout.xaxis.tickformatstops


def test_every_text_of_the_printed_tables_is_whole():
    """The PDF of the diary and of the log had fixed column widths: kinds, headers and «(presunto)» were cut."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    from emelab import report
    head = ["Data UTC", "Tipo", "T Luna (K)", "Note"]
    rows = [["2026-12-23 17:40", "Messa a fuoco (spostamento del feed)", "239", "n" * 34]] * 3
    widths, fs, pads = report._fit_columns(head, rows, 6.5)
    room = 0.92 * 8.27 * 72
    assert abs(sum(widths) - 1) < 1e-9 and 5 < fs <= 6.5
    for i, w in enumerate(widths):
        for text, weight in ((head[i], "bold"), (rows[0][i], "normal")):
            size = TextPath((0, 0), text, size=fs, prop=FontProperties(weight=weight)).get_extents().x1
            assert size + pads[i] * w * room <= w * room, text


def test_mode_on_qsl_labels_is_never_mfsk():
    from emelab import report
    q = {"call": "OK1KIR", "band": "10G", "mode": "MFSK", "submode": "Q65"}
    assert report.mode_on_label(q) == "Q65"
    assert report.mode_on_label({**q, "mode": "CW", "submode": None}) == "CW"
    assert report.mode_on_label({"call": "PA0PLY", "band": "24G"}) == ""
