import os

import pytest


def pytest_collection_modifyitems(config, items):
    """EMELAB_TEST_SHARD=2/4 runs the 2nd of 4 parts of the suite (the CI runs all the parts, on 4 machines)."""
    shard = os.environ.get("EMELAB_TEST_SHARD")
    if shard:
        k, n = map(int, shard.split("/"))
        config.hook.pytest_deselected(items=[it for i, it in enumerate(items) if i % n != k - 1])
        items[:] = items[k - 1::n]


@pytest.fixture(autouse=True)
def _all_tabs(monkeypatch):
    """The app tests look at every tab: on a fresh settings folder EMELab would show only the default ones."""
    monkeypatch.setenv("EMELAB_TABS", "all")
    monkeypatch.setenv("EMELAB_RENDER", "all")      # the app draws only the open tab: in the tests, all of them


@pytest.fixture(autouse=True)
def _italian_again():
    """The language is kept by the process: a test that opened the app in English must not change the next one."""
    yield
    from emelab import i18n
    i18n.set_lang("it")


def menu_labels(at) -> list[str]:
    """Labels of the tabs in the three-row menu, row after row (as the user reads them)."""
    return [f"{o.content_icon} {o.content}".strip() for g in at.get("button_group") if (g.key or "").startswith("menu_")
            for o in g.proto.options]
