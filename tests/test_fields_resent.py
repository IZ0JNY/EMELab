# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Two quick changes of tab: the fields of a page came back at the first option of their lists and were saved so."""
from streamlit.testing.v1 import AppTest


def _page():
    import streamlit as st

    from emelab import clicks
    clicks.install()
    clicks.page_starts(st.session_state)
    if "kind" not in st.session_state:
        st.session_state["kind"], st.session_state["watt"] = "TWT", 18.2
    st.radio("Tipo", ["SSPA", "TWT"], key="kind")
    st.number_input("Potenza", 1.0, 100.0, key="watt")
    st.button("ok", key="ok")
    st.dataframe([{"a": 1}], key="tab", on_select="rerun")


def _sent(at):
    return at.radio(key="kind").proto.set_value, at.number_input(key="watt").proto.set_value


def test_value_is_sent_again_when_the_field_was_not_in_the_page_before():
    at = AppTest.from_function(_page, default_timeout=60).run()
    assert not at.exception
    at.run()
    assert _sent(at) == (False, False)                          # same page: the browser has them already
    at.session_state["fields_drawn"] = set()                    # the page in between was cut short
    at.run()
    assert _sent(at) == (True, True)
    assert not at.dataframe[0].proto.selection_state            # the selection of a table is not a field
    assert at.radio(key="kind").value == "TWT" and at.number_input(key="watt").value == 18.2


def test_a_new_choice_is_kept():
    at = AppTest.from_function(_page, default_timeout=60).run()
    at.radio(key="kind").set_value("SSPA").run()
    at.button(key="ok").click().run()
    assert at.radio(key="kind").value == "SSPA"
