import pytest


@pytest.fixture(autouse=True)
def _all_tabs(monkeypatch):
    """The app tests look at every tab: on a fresh settings folder EMELab would show only the default ones."""
    monkeypatch.setenv("EMELAB_TABS", "all")
    monkeypatch.setenv("EMELAB_RENDER", "all")      # the app draws only the open tab: in the tests, all of them


def menu_labels(at) -> list[str]:
    """Labels of the tabs in the three-row menu, row after row (as the user reads them)."""
    return [f"{o.content_icon} {o.content}".strip() for g in at.get("button_group") if (g.key or "").startswith("menu_")
            for o in g.proto.options]
