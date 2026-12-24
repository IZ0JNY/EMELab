# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""A warning that went away closed the sections below it, with the result just asked for inside (Planner, «Compute from
the climate»): the browser knew them by their place in the page. Now each one has a key that does not move."""
from streamlit.testing.v1 import AppTest


def _page():
    import types

    import streamlit as _st

    from emelab import i18n
    S = _st.session_state
    keys = S.setdefault("keys", {})
    keys.clear()

    def noted(kind):
        def draw(label, **kw):
            assert keys.get(f"{kind} {label}") in (None, kw["key"])
            keys[f"{kind} {label}"] = kw["key"]
            return getattr(_st, kind)(label, **kw)
        return draw
    st = i18n.wrap(types.SimpleNamespace(warning=_st.warning, write=_st.write, button=_st.button, **{
        k: noted(k) for k in ("expander", "tabs", "popover")}))
    if S.get("warn", True):
        st.warning("Previsioni non disponibili")
        with st.expander("solo con l'avviso"):
            st.write("x")
    for name in ("a", "b", "c"):
        with st.expander(name):
            st.write("dentro " + name)
    st.tabs(["uno", "due"])
    with st.popover("menu"):
        st.write("voce")
    with st.expander("mia", key="mia"):
        st.write("y")

    def part(name):
        with st.expander("parte " + name):
            st.button("ok " + name, key="ok_" + name)
    for name in ("p", "q"):
        _st.fragment(part)(name)


def test_sections_tabs_and_popups_keep_their_key_when_a_warning_goes_away():
    at = AppTest.from_function(_page, default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    before = dict(at.session_state["keys"])
    assert len(set(before.values())) == len(before) == 9            # every one has its own
    assert before["expander mia"] == "mia"
    at.session_state["warn"] = False
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["keys"] == {k: v for k, v in before.items() if "solo con" not in k}


def test_a_part_that_refreshes_alone_keeps_its_own_key():
    at = AppTest.from_function(_page, default_timeout=60).run()
    before = dict(at.session_state["keys"])
    for name in ("q", "p", "q"):
        at.button(key="ok_" + name).click().run()                  # only its part of the page runs
        assert not at.exception, [e.value for e in at.exception]
        assert at.session_state["keys"] == before
