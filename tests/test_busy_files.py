# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Windows refuses to replace or delete a file while someone else has it open, for a few milliseconds. EMELab gave up at
the first refusal: a window closed by hand came back at the next start."""
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from emelab import desktop, dish, settings, windows
from tests.test_windows import _Window


@pytest.fixture
def busy(monkeypatch):
    """Every file is refused the first three times it is replaced or deleted."""
    seen, replace, unlink = {}, os.replace, Path.unlink

    def often(kind, path):
        k = (kind, str(path))
        seen[k] = seen.get(k, 0) + 1
        if seen[k] % 4:
            raise PermissionError(13, "Access is denied", str(path))

    def _replace(a, b):
        often("put", b)
        replace(a, b)

    def _unlink(self, missing_ok=False):
        if self.exists():
            often("del", self)
        unlink(self, missing_ok=missing_ok)
    monkeypatch.setattr(os, "replace", _replace)
    monkeypatch.setattr(Path, "unlink", _unlink)
    return seen


@pytest.fixture
def view(monkeypatch):
    monkeypatch.setattr(desktop, "win_place", lambda w: {"rect": [1, 2, 3, 4], "max": False})
    monkeypatch.setattr(desktop, "win_set_place", lambda w, p: None)
    monkeypatch.setattr(desktop, "win_rect", lambda w: [0, 0, 100, 100])
    monkeypatch.setattr(desktop, "win_monitors", lambda: [[0, 0, 1000, 800]])
    monkeypatch.setattr(desktop, "win_set_icon", lambda t: None)
    return SimpleNamespace(create_window=lambda title, url, **k: _Window(url))


def test_a_window_closed_by_hand_is_noted_even_if_the_file_is_busy(tmp_path, view, busy):
    w = desktop.Windows(view, _Window(), "http://x", tmp_path)
    w.add("live")
    w.add("moon")
    w.save()
    w.open["3"]["window"].destroy()
    w.main.destroy()
    assert [o["tab"] for o in desktop.Windows(view, _Window(), "http://x", tmp_path).saved["open"]] == ["live"]


def test_the_check_every_second_and_a_closed_window_write_one_after_the_other(tmp_path, view, monkeypatch):
    inside, together, put = [], [], settings.put

    def slow(a, b):
        inside.append(1)
        together.append(len(inside))
        time.sleep(0.05)
        put(a, b)
        inside.pop()
    monkeypatch.setattr(settings, "put", slow)
    w = desktop.Windows(view, _Window(), "http://x", tmp_path)
    for tab in ("live", "moon", "log"):
        w.add(tab)
    ts = [threading.Thread(target=w.save), *(threading.Thread(target=w.open[k]["window"].destroy) for k in ("3", "4"))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert set(together) == {1}
    assert [o["tab"] for o in desktop._read_json(tmp_path / "state.json")["open"]] == ["live"]


def test_a_request_that_cannot_be_deleted_opens_one_window_only(tmp_path, view, monkeypatch):
    w = desktop.Windows(view, _Window(), "http://x", tmp_path)
    monkeypatch.setattr(settings, "remove", lambda p: False)
    windows.write_json(tmp_path / "open-a.json", {"tab": "live"})
    t = threading.Thread(target=w.run, daemon=True)
    t.start()
    time.sleep(1.2)
    assert t.is_alive() and len(w.open) == 1
    w.main.destroy()
    t.join(5)


def test_the_dish_is_stopped_at_closing_even_if_the_flag_is_busy(tmp_path, monkeypatch):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    dish._flag("close").touch()

    def refused(self, missing_ok=False):
        raise PermissionError(13, "Access is denied", str(self))
    monkeypatch.setattr(Path, "unlink", refused)
    why = []
    d = SimpleNamespace(_t_loop=None, _skew=0.0, _clock=lambda: datetime.now(timezone.utc), motion={"kind": "track", "t0": time.monotonic()},
                        bus=None, _spent=0.0)

    def stop(reason):
        why.append(reason)
        d.motion = None
    d.stop = stop
    dish.DishControl._watch_pc(d, time.monotonic())
    assert why == ["EMELab si chiude"]


def test_settings_are_saved_and_deleted_files_go(tmp_path, monkeypatch, busy):
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    settings.save_settings(a=1)
    assert settings.load_settings() == {"a": 1}
    f = tmp_path / "x"
    f.touch()
    assert settings.remove(f) and not f.exists() and settings.remove(f)
