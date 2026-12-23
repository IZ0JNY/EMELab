from tests.conftest import menu_labels
from emelab import tab_order as to

DEF = ["station", "moon", "planner", "log", "camera"]


def test_no_saved_order_is_default():
    assert to.merge(DEF, None) == DEF
    assert to.merge(DEF, []) == DEF


def test_saved_order_kept_and_unknown_dropped():
    assert to.merge(DEF, ["log", "station", "old", "moon", "planner", "camera"]) == ["log", "station", "moon", "planner", "camera"]


def test_new_tab_goes_after_its_default_predecessor():
    assert to.merge(DEF, ["log", "station", "planner", "camera"]) == ["log", "station", "moon", "planner", "camera"]
    assert to.merge(["new"] + DEF, DEF) == ["new"] + DEF


def test_move():
    assert to.move(DEF, "log", -1) == ["station", "moon", "log", "planner", "camera"]
    assert to.move(DEF, "station", -1) == DEF
    assert to.move(DEF, "camera", +1) == DEF
    assert to.move(DEF, "moon", +2) == ["station", "planner", "log", "moon", "camera"]


def test_assistant_moves_and_hides_tabs(tmp_path, monkeypatch):
    """In the Assistant: ⬆️ moves a tab earlier, unticking hides it, and both are saved in settings.json."""
    import json
    import os
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.delenv("EMELAB_TABS", raising=False)            # the real defaults of a fresh PC
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert not any("Schede da mostrare" in e.label for e in at.sidebar.expander)
    labels = menu_labels(at)
    assert labels == ["🧭 Assistente", "🔴 Live", "🏠 Stazione", "🌙 Luna", "📡 Log QSO", "🗓️ Pianificatore"]

    def apply():
        # the list is a fragment: the tab bar changes with «Aggiorna la barra delle schede» (since Streamlit 1.68
        # AppTest reruns only the fragment on a click inside it, as the browser does)
        if not at.button(key="tab_bar_apply").disabled:
            at.button(key="tab_bar_apply").click().run()
    at.button(key="tabup_planner").click().run()
    apply()
    labels = menu_labels(at)
    assert labels.index("🗓️ Pianificatore") == labels.index("📡 Log QSO") - 1
    at.checkbox(key="tabvis_moon").uncheck().run()
    apply()
    assert "🌙 Luna" not in menu_labels(at)
    s = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert s["tabs_order"].index("planner") < s["tabs_order"].index("log") and "moon" not in s["tabs"]
    at.checkbox(key="tabvis_camera").check().run()
    apply()
    assert "📷 Telecamera Astronomica" in menu_labels(at)
    at.button(key="tab_order_reset").click().run()
    apply()
    labels = menu_labels(at)
    assert labels.index("📡 Log QSO") < labels.index("🗓️ Pianificatore")


def test_new_defaults_once_on_a_pc_already_set_up(tmp_path, monkeypatch):
    """0.1.10: a PC with its own tab choice gets the new defaults once; afterwards its choice is kept."""
    import json
    import os
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    (tmp_path / "settings.json").write_text(json.dumps({"tabs": ["wsjtx", "gpsdo", "lna", "database"]}), encoding="utf-8")
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    assert menu_labels(at) == ["🧭 Assistente", "🔴 Live", "🏠 Stazione", "🌙 Luna", "📡 Log QSO",
                                          "🗓️ Pianificatore"]
    at.checkbox(key="tabvis_wsjtx").check().run()
    at2 = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at2.run()
    assert "📻 WSJT-X" in menu_labels(at2) and "🛰️ GPSDO" not in menu_labels(at2)


def test_menu_opens_only_the_chosen_tab(tmp_path, monkeypatch):
    """The app draws only the open tab; a click in the menu opens it."""
    import os
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.delenv("EMELAB_RENDER", raising=False)
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Schede da mostrare" in e.label for e in at.expander)           # the Assistant is open first
    menu = at.get("button_group")[0]
    assert menu.value == "wizard"
    menu.set_value("station").run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["main_tab"] == "🏠 Stazione"
    assert at.get("button_group")[0].value == "station"
    assert not any("Schede da mostrare" in e.label for e in at.expander)       # the Assistant is no longer drawn


def test_page_of_the_tab_left_is_emptied(tmp_path, monkeypatch):
    """At a change of tab the new page is drawn in the other place and the old place is emptied outright: nothing of
    the tab just left can stay inside the new one, even if the browser skips Streamlit's own clean-up (0.2.9)."""
    import os
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    monkeypatch.setenv("EMELAB_LANG", "it")
    monkeypatch.delenv("EMELAB_TABS", raising=False)
    from streamlit.testing.v1 import AppTest
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    at = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)

    def places():
        page = [x for x in at.main.children.values() if x.type == "empty" or "page_place" in str(getattr(x, "proto", ""))]
        return [x.type == "empty" for x in page]
    at.run()
    assert not at.exception
    first = places()
    assert sorted(first) == [False, True], first
    at.run()
    assert places() == first                                    # same tab: the page stays where it is
    at.session_state["main_tab"] = "📡 Log QSO"
    at.run()
    assert not at.exception and places() == first[::-1]
