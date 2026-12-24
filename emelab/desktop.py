"""EMELab as a desktop program (Windows): starts the app server locally and shows it in its own window.

The window is a native WebView2 window (pywebview). If that is not available, the default browser opens
the app instead and the server stays up until "Chiudi EMELab" is pressed in the sidebar.

    python -m emelab.desktop                 # normal start
    python -m emelab.desktop --browser       # use the default browser
    python -m emelab.desktop --server-only --port 8765    # just the server (tests, LAN use)
    python -m emelab.desktop --selftest      # check that every component imports, then exit
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from emelab import settings

ROOT = Path(__file__).resolve().parent.parent           # folder with emelab_main.py
IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    p = Path(base) / "EMELab"
    p.mkdir(parents=True, exist_ok=True)
    return p


def python_exe() -> str:
    """Console interpreter next to the running one (EMELab.exe / pythonw.exe -> python.exe)."""
    exe = Path(sys.executable)
    alt = exe.with_name("python.exe")
    if exe.name.lower() != "python.exe" and alt.exists():
        return str(alt)
    return str(exe)


# the program: entry script, window title, AppUserModelID (same as the installer's shortcuts: the taskbar
# shows their icon), icon file and name used in messages
APPS = {
    "emelab": dict(main="emelab_main.py", title="EMELab — Laboratorio di misure e pianificazione EME",
                   app_id="IZ0JNY.EMELab", ico="emelab.ico", name="EMELab", emoji="🌕"),
    "noise": dict(main="emelab_noise.py", title="EMELab — Sun/Moon Noise (RSP1A)",
                  app_id="IZ0JNY.EMELab.Noise", ico="emelab.ico", name="EMELab Sun-Moon Noise", emoji="☀️"),
}
APP = APPS["emelab"]
APP_ID = APP["app_id"]


def icon_path() -> Path | None:
    for p in (ROOT.parent / APP["ico"], ROOT / "windows" / APP["ico"]):
        if p.exists():
            return p
    return None


def win_identity() -> None:
    """Windows: group the window under EMELab's shortcut (icon, pinning) rather than under Python."""
    if not IS_WIN:
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP["app_id"])
    except Exception:
        pass


def win_set_icon(title: str) -> None:
    """Windows: EMELab's icon on the window (title bar, Alt+Tab); the interpreter is python.org's own."""
    ico = icon_path()
    if not IS_WIN or ico is None:
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        u.FindWindowW.restype = ctypes.c_void_p
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        hwnd = u.FindWindowW(None, title)
        if not hwnd:
            return
        for which, size in ((1, 32), (0, 16)):          # ICON_BIG, ICON_SMALL
            h = u.LoadImageW(None, str(ico), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u.SendMessageW(hwnd, 0x0080, which, h)               # WM_SETICON
    except Exception:
        pass


class _Placement(ctypes.Structure):                          # WINDOWPLACEMENT, in physical pixels
    _fields_ = [("length", ctypes.c_uint), ("flags", ctypes.c_uint), ("show", ctypes.c_uint),
                ("min", ctypes.c_long * 2), ("max", ctypes.c_long * 2), ("rect", ctypes.c_long * 4)]


def _hwnd(window) -> int:
    return int(window.native.Handle.ToInt64())


def win_place(window) -> dict | None:
    """Where a window is: normal rectangle and whether it is maximised (also while it is minimised)."""
    if not IS_WIN:
        return None
    p = _Placement(length=ctypes.sizeof(_Placement))
    if not ctypes.windll.user32.GetWindowPlacement(ctypes.c_void_p(_hwnd(window)), ctypes.byref(p)):
        return None
    return {"rect": list(p.rect), "max": p.show == 3 or (p.show == 2 and bool(p.flags & 2))}


def win_set_place(window, place: dict) -> None:
    """Puts a window back; Windows itself brings it on screen when that monitor is no longer there."""
    if not IS_WIN:
        return
    p = _Placement(length=ctypes.sizeof(_Placement), show=3 if place.get("max") else 1)
    p.rect[:] = [int(v) for v in place["rect"]]
    for _ in range(2):                                       # twice: a monitor with another scale resizes it on arrival
        ctypes.windll.user32.SetWindowPlacement(ctypes.c_void_p(_hwnd(window)), ctypes.byref(p))
        time.sleep(0.2)


def win_monitors() -> list[list[int]]:
    """Rectangles of the monitors [left, top, right, bottom], the main one first."""
    if not IS_WIN:
        return []
    out = []
    kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_long * 4),
                              ctypes.c_ssize_t)
    cb = kind(lambda m, dc, r, x: out.append(list(r.contents)) or 1)
    ctypes.windll.user32.EnumDisplayMonitors(None, None, cb, 0)
    return sorted(out, key=lambda r: (r[0] != 0 or r[1] != 0, r[0], r[1]))


def win_rect(window) -> list[int] | None:
    r = (ctypes.c_long * 4)()
    ok = IS_WIN and ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(_hwnd(window)), ctypes.byref(r))
    return list(r) if ok else None


def free_monitor(monitors: list[list[int]], windows: list[list[int]]) -> list[int] | None:
    """The first monitor without the centre of an EMELab window (pure function)."""
    mid = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in windows]
    return next((m for m in monitors if not any(m[0] <= x < m[2] and m[1] <= y < m[3] for x, y in mid)), None)


class Windows:
    """The windows of EMELab: the main one and those opened with «🗗 Apri in un'altra finestra» (emelab/windows.py).
    state.json keeps the open ones with tab and position; closing the main window closes them all."""

    def __init__(self, webview, main, url: str, folder: Path):
        self.webview, self.main, self.url, self.folder = webview, main, url, folder
        folder.mkdir(parents=True, exist_ok=True)
        for f in [*folder.glob("open-*.json"), *folder.glob("tab-*.json"), *folder.glob("*.tmp")]:
            settings.remove(f)                               # left by a previous run
        self.saved = _read_json(folder / "state.json") or {}
        self.last = dict(self.saved.get("last") or {})       # tab → where its window was when it was closed
        self.place = self.saved.get("main")
        self.open: dict[str, dict] = {}                      # number → window, tab, title, place
        self.ending = False
        self._saving = threading.Lock()                      # a window closed by hand and the check every second
        main.events.closed += self._main_closed

    def restore_main(self):
        if self.place:
            self._quiet(win_set_place, self.main, self.place)

    def run(self):
        """In its own thread, from when the server answers until the main window is closed."""
        for w in self.saved.get("open") or []:
            self._quiet(self.add, w["tab"], w.get("place"))
        n, done = 0, set()
        while not self.ending:
            for f in self.folder.glob("open-*.json"):
                tab = None if f.name in done else (_read_json(f) or {}).get("tab")
                if not settings.remove(f):
                    done.add(f.name)                         # still there: not opened twice
                if tab:
                    self._quiet(self.add, tab, self.last.get(tab))
            n += 1
            if n % 4 == 0:
                self._quiet(self.note)
            time.sleep(0.25)

    def add(self, tab: str, place: dict | None = None):
        if self.ending:
            return
        spot = None
        if not place:                                        # full screen on a free monitor, else on the last one
            screens = win_monitors()
            spot = free_monitor(screens, [r for r in map(win_rect, self._all()) if r]) or (screens or [None])[-1]
        if spot:
            x0, y0, x1, y1 = spot
            dx, dy = (x1 - x0) // 10, (y1 - y0) // 10
            place = {"rect": [x0 + dx, y0 + dy, x1 - dx, y1 - dy], "max": True}
        k = str(next(i for i in range(2, 1000) if str(i) not in self.open))
        settings.remove(self.folder / f"tab-{k}.json")
        w = self.webview.create_window(f"EMELab {k}", url=f"{self.url}/?w={k}&tab={tab}", width=1440, height=920,
                                       min_size=(900, 600), background_color="#07090F")
        if w is None:
            return
        self.open[k] = {"window": w, "tab": tab, "title": "", "place": place}
        w.events.closed += lambda *a: self._closed(k)
        w.events.shown.wait(15)
        self._quiet(win_set_icon, f"EMELab {k}")
        if place:
            self._quiet(win_set_place, w, place)

    def note(self):
        """Tab, title and position of every window; written only when something changed."""
        self.place = win_place(self.main) or self.place
        for k, o in list(self.open.items()):
            t = _read_json(self.folder / f"tab-{k}.json") or {}
            o["tab"] = t.get("tab") or o["tab"]
            if t.get("title") and t["title"] != o["title"]:
                o["title"] = t["title"]
                o["window"].set_title(f"{t['title']} — EMELab")
            o["place"] = win_place(o["window"]) or o["place"]
        self.save()

    def save(self):
        with self._saving:
            new = {"main": self.place, "last": dict(self.last),
                   "open": [{"tab": o["tab"], "place": o["place"]} for o in list(self.open.values())]}
            if new != self.saved and not self.ending:        # read after the list: the main one closes all the others
                tmp = self.folder / "state.tmp"
                tmp.write_text(json.dumps(new), encoding="utf-8")
                settings.put(tmp, self.folder / "state.json")
                self.saved = new

    def _all(self):
        return [self.main, *(o["window"] for o in list(self.open.values()))]

    def _closed(self, k: str):
        o = self.open.pop(k, None)
        if o and not self.ending:                            # closed by hand: not opened again at the next start
            if o["place"]:
                self.last[o["tab"]] = o["place"]
            self._quiet(self.save)

    def _main_closed(self, *a):
        self.ending = True                                   # first: the windows closed now stay in state.json
        for o in list(self.open.values()):
            threading.Thread(target=self._quiet, args=(o["window"].destroy,), daemon=True).start()

    @staticmethod
    def _quiet(fn, *a):
        try:
            return fn(*a)
        except Exception as e:                               # a window just closed, a file being written
            print("finestre:", type(e).__name__, e, file=sys.stderr)


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def patch_downloads() -> None:
    """Windows/WebView2: pywebview's "Save as" dialog has only an "All files (*.*)" filter and no default
    extension, so with hidden extensions a .stp/.stl/.pdf could be saved without it. Same dialog, with a
    filter for the file's own type and that extension as default (added when the user leaves it out)."""
    if not IS_WIN:
        return
    try:
        import os as _os
        from webview.platforms import edgechromium as ec
    except Exception:
        return

    def on_download_starting(self, sender, args):
        if not ec.webview_settings["ALLOW_DOWNLOADS"]:
            args.Cancel = True
            return
        name = _os.path.basename(args.ResultFilePath)
        ext = _os.path.splitext(name)[1].lstrip(".")
        dialog = ec.WinForms.SaveFileDialog()
        try:
            with ec.winreg.OpenKey(ec.winreg.HKEY_CURRENT_USER,
                                   r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as k:
                dialog.InitialDirectory = ec.winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0]
        except Exception:
            pass
        every = "*.*"
        dialog.Filter = (f"{ext.upper()} (*.{ext})|*.{ext}|" if ext else "") + f"All files ({every})|{every}"
        if ext:
            dialog.DefaultExt = ext
            dialog.AddExtension = True
        dialog.RestoreDirectory = True
        dialog.FileName = name
        if dialog.ShowDialog(self.form) == ec.WinForms.DialogResult.OK:
            fn = dialog.FileName
            if ext and not fn.lower().endswith("." + ext.lower()):
                fn += "." + ext
            args.ResultFilePath = fn
        else:
            args.Cancel = True

    try:
        ec.EdgeChrome.on_download_starting = on_download_starting
    except Exception:
        pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int, address: str = "127.0.0.1", mode: str = "window") -> subprocess.Popen:
    env = os.environ.copy()
    env["EMELAB_DESKTOP"] = mode
    env["EMELAB_PARENT"] = str(os.getpid())                # the server ends with us, whatever happens (emelab/parent.py)
    env["MPLBACKEND"] = "Agg"
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [python_exe(), "-m", "streamlit", "run", str(ROOT / APP["main"]),
           "--server.port", str(port), "--server.address", address, "--server.headless", "true",
           "--browser.gatherUsageStats", "false", "--server.fileWatcherType", "none",
           "--global.developmentMode", "false", "--server.maxUploadSize", "200", "--theme.base", "light"]
    log = open(config_dir() / ("server.log" if APP is APPS["emelab"] else f"server-{APP['main'][:-3]}.log"), "w",
               encoding="utf-8")
    return subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)


def wait_ready(port: int, proc: subprocess.Popen | None = None, timeout: float = 120) -> bool:
    url = f"http://127.0.0.1:{port}/_stcore/health"
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.read().decode().strip() == "ok":
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        from emelab import dish                          # a dish that is moving is stopped before EMELab ends
        dish.request_close()
    except Exception:
        pass
    try:
        from emelab import sdrconnect                    # and SDRconnect is told that EMELab leaves its IQ stream
        sdrconnect.request_close(str(os.getpid()))
    except Exception:
        pass
    if IS_WIN:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    else:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


LOADING = """<html><body style="font-family:Segoe UI,Arial;background:#0e1117;color:#ddd;display:flex;align-items:center;
justify-content:center;height:95vh;margin:0"><div style="text-align:center"><div style="font-size:42px">@EMOJI@</div>
<div style="font-size:22px;margin-top:8px">@NAME@</div><div style="opacity:.7;margin-top:6px">avvio in corso…</div>
</div></body></html>"""


def selftest() -> int:
    import importlib
    mods = ["numpy", "scipy", "matplotlib", "plotly", "streamlit", "pandas", "erfa", "pypdf", "emelab", "emelab.ui",
            "emelab.astro", "emelab.dx", "emelab.wizard", "emelab.logbook", "emelab.report", "emelab.solar"]
    opt = ["webview"]
    bad = 0
    for m in mods + opt:
        try:
            importlib.import_module(m)
            print("ok  ", m)
        except Exception as e:
            print("FAIL", m, e)
            bad += m in mods
    return 1 if bad else 0


def message_box(text: str) -> None:
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, APP["name"], 0x10)
            return
        except Exception:
            pass
    print(text, file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="emelab.desktop")
    ap.add_argument("--browser", action="store_true", help="apri nel browser predefinito")
    ap.add_argument("--server-only", action="store_true")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--address", default="127.0.0.1")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--app", choices=list(APPS), default="emelab", help="emelab | noise (only ☀️ Sun/Moon Noise)")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    global APP
    APP = APPS[a.app]
    win_identity()
    port = a.port or free_port()
    use_window = not (a.browser or a.server_only)
    if use_window:
        try:
            import webview  # noqa: F401
        except Exception:
            use_window = False
    proc = start_server(port, a.address, "window" if use_window else ("server" if a.server_only else "browser"))
    url = f"http://127.0.0.1:{port}"
    if a.server_only:
        ok = wait_ready(port, proc)
        print(APP["name"], "server", "pronto" if ok else "NON partito", url, flush=True)
        try:
            return proc.wait()
        except KeyboardInterrupt:
            stop(proc)
            return 0
    window = None
    if use_window:
        try:
            import webview
            try:
                webview.settings["ALLOW_DOWNLOADS"] = True
                webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
            except Exception:
                pass
            from . import i18n
            i18n.set_lang(i18n.default_lang())
            patch_downloads()
            title = i18n.tr(APP["title"])
            if APP is APPS["emelab"]:
                from . import splash
                loading = splash.html(i18n.tr, i18n.get_lang())                # startup screen with the dish and the Moon
            else:
                loading = i18n.tr(LOADING).replace("@NAME@", APP["name"]).replace("@EMOJI@", APP["emoji"])
            window = webview.create_window(title, html=loading, width=1440, height=920, min_size=(900, 600),
                                           background_color="#07090F")
            others = Windows(webview, window, url, config_dir() / "windows") if APP is APPS["emelab"] else None

            def load():
                window.events.shown.wait(30)             # before it is shown there is no window to put back in its place
                win_set_icon(title)
                if others:
                    others.restore_main()
                if wait_ready(port, proc):
                    window.load_url(url)
                    if others:
                        others.run()
                else:
                    window.load_html(loading.replace(i18n.tr("avvio in corso…"), i18n.tr("il server non è partito: vedi ")
                                                     + str(config_dir())))
            webview.start(load, private_mode=False, storage_path=str(config_dir() / "webview"))
            stop(proc)
            return 0
        except Exception as e:                       # no WebView2 / pywebview: fall back to the browser
            print("finestra nativa non disponibile:", e, file=sys.stderr)
    if not wait_ready(port, proc):
        from . import i18n
        i18n.set_lang(i18n.default_lang())
        message_box(i18n.tr(APP["name"] + " non è riuscito ad avviarsi. Dettagli in ") + str(config_dir()))
        stop(proc)
        return 1
    webbrowser.open(url)
    try:
        return proc.wait()                           # ends with "Chiudi EMELab" in the sidebar
    except KeyboardInterrupt:
        stop(proc)
        return 0


if __name__ == "__main__":
    sys.exit(main())
