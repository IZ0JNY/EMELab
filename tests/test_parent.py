"""The server ends with the window that opened it, even when that is killed: a COM port is never left busy."""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CHILD = """
import os, socket, sys, threading, time
from emelab import dish, parent
class D:                                            # stands for the connected controller
    open = True
    def disconnect(self):
        open_file.write("released"); open_file.flush()
open_file = open(sys.argv[1], "w")
dish._one = D()
parent.watch()
time.sleep(60)
"""
PARENT = """
import os, subprocess, sys, time
p = subprocess.Popen([sys.executable, "-c", sys.argv[2], sys.argv[1]], env=dict(os.environ, EMELAB_PARENT=str(os.getpid())))
print(p.pid, flush=True)
time.sleep(60)
"""


def _alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return open(f"/proc/{pid}/stat").read().split(")")[1].split()[0] != "Z"
    except OSError:
        return False


def test_killed_window_leaves_no_server(tmp_path):
    f = tmp_path / "port.txt"
    env = dict(os.environ, PYTHONPATH=str(ROOT), EMELAB_CONFIG=str(tmp_path))
    p = subprocess.Popen([sys.executable, "-c", PARENT, str(f), CHILD], stdout=subprocess.PIPE, text=True, env=env, cwd=ROOT)
    pid = int(p.stdout.readline())
    t0 = time.monotonic()
    while not f.exists() and time.monotonic() - t0 < 30:
        time.sleep(0.1)
    time.sleep(1.5)
    assert _alive(pid)
    p.kill()                                        # as from the Task Manager, or a crash
    p.wait(10)
    t0 = time.monotonic()
    while _alive(pid) and time.monotonic() - t0 < 10:
        time.sleep(0.1)
    assert not _alive(pid)
    assert f.read_text() == "released"


def test_closing_and_reopening_leaves_nothing_behind(tmp_path, monkeypatch):
    """Close and open again at once, twice, with the real server."""
    from emelab import desktop
    monkeypatch.setenv("EMELAB_CONFIG", str(tmp_path))
    for _ in range(2):
        port = desktop.free_port()
        p = desktop.start_server(port, mode="window")
        try:
            assert desktop.wait_ready(port, p, 90)
        finally:
            desktop.stop(p)
        p.wait(10)
        assert not _alive(p.pid)
