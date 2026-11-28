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
    assert labels == ["🧭 Assistente", "🔴 Live", "🌙 Luna", "🗓️ Pianificatore", "📡 Log QSO", "🏠 Stazione"]
    at.button(key="tabup_log").click().run()          # above 👥 Stazioni EME (hidden), then above 🗓️ Pianificatore
    at.button(key="tabup_log").click().run()
    labels = menu_labels(at)
    assert labels.index("📡 Log QSO") == labels.index("🗓️ Pianificatore") - 1
    at.checkbox(key="tabvis_moon").uncheck().run()
    assert "🌙 Luna" not in menu_labels(at)
    s = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert s["tabs_order"].index("log") < s["tabs_order"].index("planner") and "moon" not in s["tabs"]
    at.checkbox(key="tabvis_camera").check().run()
    assert "📷 Telecamera Astronomica" in menu_labels(at)
    at.button(key="tab_order_reset").click().run()
    labels = menu_labels(at)
    assert labels.index("🗓️ Pianificatore") < labels.index("📡 Log QSO")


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
    assert menu_labels(at) == ["🧭 Assistente", "🔴 Live", "🌙 Luna", "🗓️ Pianificatore", "📡 Log QSO",
                               "🏠 Stazione"]
    at.checkbox(key="tabvis_wsjtx").check().run()
    at2 = AppTest.from_file(os.path.join(root, "emelab_main.py"), default_timeout=300)
    at2.run()
    assert "📻 WSJT-X" in menu_labels(at2) and "🛰️ GPSDO" not in menu_labels(at2)


def test_groups_and_move_inside_a_row():
    from emelab import tab_groups as tg
    assert tg.group_of("live") == "eme" and tg.group_of("new") == "measure" and tg.group_of("lna") == "build"
    assert tg.group_of("a_new_tab") == "build"                       # unknown tabs go in the last row
    order = ["live", "station", "moon", "lna", "log"]
    assert tg.rows(order) == [("eme", "📡 Fare EME", ["live", "moon", "log"]),
                              ("build", "🔧 Costruire e progettare", ["station", "lna"])]
    assert tg.move(order, "log", -1) == ["live", "station", "log", "lna", "moon"]   # swaps with moon, its row neighbour
    assert tg.move(order, "live", -1) == order and tg.move(order, "lna", +1) == order


def test_menu_opens_only_the_chosen_tab(tmp_path, monkeypatch):
    """The app draws only the open tab; a click in another row of the menu opens that tab and the rows stay in sync."""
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
    menu = {g.key: g for g in at.get("button_group")}
    assert menu["menu_eme"].value == "wizard" and menu["menu_build"].value is None
    menu["menu_build"].set_value("station").run()
    assert not at.exception, [e.value for e in at.exception]
    menu = {g.key: g for g in at.get("button_group")}
    assert menu["menu_build"].value == "station" and menu["menu_eme"].value is None
    assert at.session_state["main_tab"] == "🏠 Stazione"
    assert not any("Schede da mostrare" in e.label for e in at.expander)       # the Assistant is no longer drawn
