"""Notice of a new WSJT-X version when EMELab opens (wsjtx_update)."""
import sys
import types
from pathlib import Path

import pytest

from emelab import lna_market, updates, wsjtx_service, wsjtx_update as wu

ROOT = Path(__file__).resolve().parents[1]
DL = "https://github.com/WSJTX/wsjtx/releases/download/"


def _rel(v, exe=True, **kw):
    names = ([f"wsjtx-{v}-win64.exe"] if exe else []) + [f"wsjtx-{v}-Darwin.pkg"]
    return dict({"tag_name": f"v{v}", "assets": [{"browser_download_url": f"{DL}v{v}/{n}"} for n in names]}, **kw)


RELEASES = [_rel("3.0.2"), _rel("3.3.0-beta8"), _rel("3.3.0-beta13"), _rel("3.3.0-beta2"), _rel("3.2.0-rc1"),
            _rel("3.3.0-beta14", exe=False), _rel("3.4.0", draft=True), {"tag_name": "nightly", "assets": []}]


@pytest.fixture
def fresh(monkeypatch):
    """As at a new start of EMELab; the thread runs at once."""
    monkeypatch.setattr(wu, "_state", {"started": False, "done": False, "latest": None, "installed": None})
    monkeypatch.delenv("EMELAB_NO_UPDATE_CHECK", raising=False)
    monkeypatch.setattr(lna_market, "_get_json", lambda url, timeout: RELEASES)

    class Now:
        def __init__(self, target, **kw):
            self.start = target
    monkeypatch.setattr(wu, "threading", types.SimpleNamespace(Thread=Now))
    return monkeypatch


def test_version_order():
    order = ["3.0.2", "3.2.0-rc1", "3.3.0-beta2", "3.3.0-beta8", "3.3.0-beta13", "3.3.0-rc1", "3.3.0", "3.3.1"]
    assert sorted(reversed(order), key=wu.version_key) == order
    assert wu.version_key("v3.3.0") == wu.version_key("3.3")
    assert wu.version_key("Not for Release") is None and wu.version_key("") is None and wu.version_key(None) is None


def test_newest_has_a_windows_installer():
    assert wu.newest(RELEASES) == {"version": "3.3.0-beta13", "url": f"{DL}v3.3.0-beta13/wsjtx-3.3.0-beta13-win64.exe"}
    assert wu.newest(RELEASES + [_rel("3.3.0")])["version"] == "3.3.0"
    assert wu.newest({"message": "API rate limit exceeded"}) is None and wu.newest(None) is None


@pytest.mark.parametrize("inst, told", [("3.3.0-beta2", True), ("3.0.2", True), ("3.3.0-beta13", False),
                                        ("3.3.0", False), (None, False)])
def test_older_same_newer_and_unknown(fresh, inst, told):
    fresh.setattr(wu, "installed", lambda: inst)
    wu.start()
    n = wu.notice()
    assert bool(n) is told and not wu.pending()
    if told:
        assert n["installed"] == inst and n["version"] == "3.3.0-beta13" and n["url"].endswith("-win64.exe")


def test_the_heartbeat_wins_over_the_registry(fresh):
    fresh.setattr(wu, "installed", lambda: "3.3.0-beta2")
    wu.start()
    assert wu.notice("3.3.0-beta13") is None and wu.notice("3.0.2")["installed"] == "3.0.2"
    assert wu.notice("Not for Release")["installed"] == "3.3.0-beta2"


def test_no_network_is_silent(fresh):
    fresh.setattr(wu, "installed", lambda: "3.3.0-beta2")
    fresh.setattr(lna_market, "_get_json", lambda url, timeout: None)
    wu.start()
    assert not wu.pending() and wu.notice() is None


def test_version_from_the_heartbeat():
    svc = wsjtx_service.Service(lambda: None, lambda: None)
    hb = {"type": "heartbeat", "id": "WSJT-X", "max_schema": 3, "version": "3.3.0-beta13", "revision": "abc"}
    svc.on_message(dict(hb, id="JTDX", version="2.2.159"), None)
    svc.on_message(dict(hb, revision="improved"), None)
    assert svc.version is None
    svc.on_message(hb, None)
    assert svc.version == "3.3.0-beta13" and not svc.errors


def test_installed_reads_the_windows_program_list(monkeypatch):
    progs = {"wsjtx": {"DisplayName": "wsjtx built using CMake", "DisplayVersion": "3.3.0-beta2"},
             "wsjtx 64": {"DisplayName": "WSJT-X", "DisplayVersion": "3.3.0-beta13"},
             "imp": {"DisplayName": "WSJT-X Improved", "DisplayVersion": "3.4.0"}, "other": {}}

    def open_key(k, name):
        if k == "HKLM" and "WOW6432Node" not in name:
            return "root"
        if k == "root":
            return progs[name]
        raise OSError

    def value(k, n):
        if n not in k:
            raise OSError
        return k[n], 1
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
        HKEY_LOCAL_MACHINE="HKLM", HKEY_CURRENT_USER="HKCU", OpenKey=open_key, QueryValueEx=value,
        QueryInfoKey=lambda k: (len(progs), 0, 0), EnumKey=lambda k, i: list(progs)[i]))
    assert wu.installed() == "3.3.0-beta13"


@pytest.mark.parametrize("lang, text", [("it", "è disponibile (stai usando la 3.3.0-beta2)"),
                                        ("en", "is available (you are using 3.3.0-beta2)")])
def test_popup_when_emelab_opens(fresh, tmp_path, lang, text):
    from streamlit.testing.v1 import AppTest
    from emelab import settings
    fresh.setenv("EMELAB_CONFIG", str(tmp_path))
    fresh.setenv("EMELAB_RENDER", "")
    fresh.setattr(updates, "check", lambda *a: None)
    fresh.setattr(wu, "installed", lambda: "3.3.0-beta2")
    settings.save_settings(language=lang)
    at = AppTest.from_file(str(ROOT / "emelab_main.py"), default_timeout=90).run()
    assert not at.exception and any(text in m.value for m in at.markdown)
    at.run()                                                       # said once per launch
    assert not at.exception and not any(text in m.value for m in at.markdown)
