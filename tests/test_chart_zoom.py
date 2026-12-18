import plotly.graph_objects as go
import streamlit as st

from emelab import charts


def test_defaults_no_wheel_zoom_and_keep_own_config():
    fig = go.Figure(go.Scatter(x=[1, 2], y=[3, 4]), layout=dict(title="Banda 10GHz"))
    cfg = charts.defaults(fig, {"displayModeBar": False}, "k")
    assert cfg["scrollZoom"] is False and cfg["displayModeBar"] is False
    assert fig.layout.uirevision == "k|Banda 10GHz"
    assert fig.layout.dragmode == "pan"
    own = go.Figure(layout=dict(dragmode="select"))
    charts.defaults(own)
    assert own.layout.dragmode == "select"


def test_defaults_keep_existing_uirevision():
    fig = go.Figure(layout=dict(uirevision="sd"))
    charts.defaults(fig)
    assert fig.layout.uirevision == "sd"


def test_install_patches_st_and_columns(monkeypatch):
    seen = []
    from streamlit.delta_generator import DeltaGenerator
    from streamlit.elements.plotly_chart import PlotlyMixin
    monkeypatch.setattr(DeltaGenerator, "plotly_chart",
                        lambda self, fig, *a, config=None, **kw: seen.append(config), raising=False)
    monkeypatch.setattr(st, "plotly_chart", st.plotly_chart)
    charts.install()
    st.plotly_chart(go.Figure())
    DeltaGenerator.plotly_chart(st._main, go.Figure(), config={"x": 1})
    assert seen[0]["scrollZoom"] is False and seen[1] == {**charts.CONFIG, "x": 1}
    assert PlotlyMixin.plotly_chart is not DeltaGenerator.plotly_chart


def test_extent_numbers_dates_and_categories():
    f = go.Figure(go.Scatter(x=[3, 1, 7], y=[0, 1, 2]))
    assert charts._extent(f, "x")[:3] == (1.0, 7.0, False)
    d = go.Figure(go.Scatter(x=["2026-12-18 10:00", "2026-12-18 12:00"], y=[1, 2]))
    lo, hi, is_date, _ = charts._extent(d, "x")
    assert is_date and hi - lo == 2 * 3600 * 1000
    assert charts._extent(go.Figure(go.Bar(x=["a", "b"], y=[1, 2])), "x") is None
    fixed = go.Figure(go.Scatter(x=[0], y=[0]), layout=dict(xaxis=dict(range=[-180, 180])))
    assert charts._extent(fixed, "x")[:2] == (-180.0, 180.0)


def test_range_zoom_and_pan_stay_inside():
    assert charts._range(0, 100, 0, None) == (0, 100)
    assert charts._range(0, 100, 1, None) == (25, 75)
    assert charts._range(0, 100, 2, 0.0) == (0, 25)
    assert charts._range(0, 100, 2, 1.0) == (75, 100)
