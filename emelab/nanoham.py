# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""NanoHam boards in EMELab (core of the NanoHam tab): a thin wrapper of nanoHam Console's link. link.py,
analysis.py and __init__.py of the «nanoham_pc» package (repo IZ0JNY/nanoHam) are copied unchanged into
emelab/nanoham_pc/ by tools/sync_nanoham_console.py, so the tab and the Console read, command and log a NanoHam in
exactly the same way: fiber COM port, Wi-Fi «nanoham.local:4000» or both, «#ID» serial number and name, «#WIFI»
state, network search, outputs Out1/Out2, CSV log, log analysis.

What EMELab adds here: one NanoHam per setup (10GHz, 24GHz, 47GHz…: the board name is the band), the channels shown
in the 🔴 Live tab («live»), board_for_band, the baud rate fixed at 115200, the fiber cable found by itself for the
setup in use, and a background service that keeps the readers open, writes the CSV log and runs the guard of
nanoHam Console 0.6.5: fiber silent → read the Wi-Fi, and set the NanoHam's WIFIMODE back to the chosen link."""
from __future__ import annotations

import dataclasses
import threading
import time

from emelab import comports, nanoham_pc
from emelab.nanoham_pc import analysis  # noqa: F401  (the 🔎 Analisi page)
from emelab.nanoham_pc import link as _pc

CONSOLE_VERSION = getattr(nanoham_pc, "__version__", "")

# the link of nanoHam Console, used as it is
BAUD, STALE_S, HISTORY_S, DEMO_PORT = _pc.BAUD, _pc.STALE_S, _pc.HISTORY_S, _pc.DEMO_PORT
TCP_PREFIX, TCP_PORT, WIFI_HOST, WIFI_MODES = _pc.TCP_PREFIX, _pc.TCP_PORT, _pc.WIFI_HOST, _pc.WIFI_MODES
OUT_STATE_CH = _pc.OUT_STATE_CH
Channel, Output, Board, Reader, CsvLog, AlarmArm = _pc.Channel, _pc.Output, _pc.Board, _pc.Reader, _pc.CsvLog, _pc.AlarmArm
parse_line, link_state, alarm_of = _pc.parse_line, _pc.link_state, _pc.alarm_of
serial_ports, guess_fiber_port, nanoham_outputs = _pc.serial_ports, _pc.guess_fiber_port, _pc.nanoham_outputs
stop_reader, active_ports, logger = _pc.stop_reader, _pc.active_ports, _pc.logger
wifi_value_ok, label_ok, signal_bars = _pc.wifi_value_ok, _pc.label_ok, _pc.signal_bars

BANDS = ("10GHz", "24GHz", "47GHz", "76GHz", "134GHz")   # one NanoHam per setup, all EMELab bands
BANDS_ON = ("10GHz", "24GHz", "47GHz")    # Ivan's setups today: the 76 and 134 GHz boards start OFF
LIVE_DEFAULT = (1, 5, 6, 7)               # shown in the 🔴 Live strip until chosen: V Helix, T box, T heatsink, PTT


def reader(port: str, baud: int = BAUD):
    """The reader of one port; None on the dish controller's port, which is never opened from here."""
    return None if comports.is_dish(port) else _pc.reader(port, baud)


def release_port(port: str, wait_s: float = 2.0):
    """Closes the reader of this port, if any, and waits until the port is really free."""
    for p, r in list(_pc._READERS.items()):
        if p.strip().upper() == port.strip().upper():
            stop_reader(p)
            r._thread.join(wait_s)


def current_logger():
    """The CSV logger, None until logging was first switched on."""
    return _pc._LOGGER


def nanoham_channels() -> list:
    """The NanoHam channels of nanoHam Console, with EMELab's default choice for the 🔴 Live strip."""
    chans = _pc.nanoham_channels()
    for c in chans:
        c.live = c.n in LIVE_DEFAULT
    return chans


def is_live(c) -> bool:
    return bool(getattr(c, "live", False))


def board_from_dict(d: dict):
    """A board saved in EMELab's settings.json. The Console's Board has no «live» field: EMELab keeps the channels
    shown in the 🔴 Live under the board («live»: [n…]); settings saved before 0.1.31 had it on each channel."""
    b = Board.from_dict(d)
    b.baud = BAUD                                   # always 115200, as the Console
    if not d.get("channels"):
        b.channels = nanoham_channels()
    if isinstance(d.get("live"), list):
        live = {int(n) for n in d["live"] if str(n).isdigit()}
    elif d.get("channels"):                         # a channel saved without «live»: the default choice
        live = {c.get("n") for c in d["channels"] if isinstance(c, dict) and c.get("live", c.get("n") in LIVE_DEFAULT)}
    else:
        live = set(LIVE_DEFAULT)
    for c in b.channels:
        c.live = c.n in live
    return b


def board_to_dict(b) -> dict:
    return b.to_dict() | {"live": [c.n for c in b.channels if is_live(c)]}


def band_key(name: str) -> str:
    """«10G» for a board called «10GHz», «10 GHz» or «10G» (the board name is the band of its setup)."""
    return str(name or "").replace(" ", "").upper().replace("GHZ", "G")


def board_for_band(boards: list, band: str):
    """The board of the band in use (Ivan runs one NanoHam at a time: the 10GHz one on 10GHz, and so on)."""
    k = band_key(band)
    return next((b for b in boards if band_key(b.name) == k), None)


def new_board(name: str):
    b = Board(name=name)
    b.channels = nanoham_channels()
    return b


def default_boards() -> list:
    """One board per band, each waiting for its COM port (found by itself for the setup in use); 76/134 GHz OFF."""
    out = [new_board(b) for b in BANDS]
    for b in out:
        b.enabled = b.name in BANDS_ON
    return out


def load_boards(d: dict | None) -> list:
    """Boards from EMELab's settings.json («nanoham» → «boards»), or the default ones. A band missing from older
    settings (76GHz, 134GHz before 0.1.33) is added, OFF."""
    boards = [board_from_dict(b) for b in ((d or {}).get("boards") or []) if isinstance(b, dict)]
    if not boards:
        return default_boards()
    have = {band_key(b.name) for b in boards}
    for name in BANDS:
        if band_key(name) not in have:
            nb = new_board(name)
            nb.enabled = False
            boards.append(nb)
    return boards


def auto_port(boards: list, band: str, ports=None) -> bool:
    """As nanoHam Console: the board of the setup in use, reading the fiber with no COM port chosen yet, gets the
    port of the fiber's USB-serial cable (FTDI) if one is plugged in and no other board uses it. True if set."""
    b = board_for_band(boards, band)
    if b is None or b.port.strip() or b.mode == "WIFI" or not b.enabled:
        return False
    ports = _pc._ports() if ports is None else ports
    p = guess_fiber_port([x for x in ports if not comports.is_dish(x[0])])
    if not p or any(x.port == p and x.enabled for x in boards if x is not b):
        return False
    b.port = p
    return True


_ARMS: dict[str, tuple[str, AlarmArm]] = {}
_ARMS_LOCK = threading.Lock()


def armed(b, rd, now: float) -> bool:
    """Alarms of a board stay off at start-up (and after a new port or address is chosen) until its data have been
    arriving for a few seconds, as in nanoHam Console. One AlarmArm per board, shared by the tab and the 🔴 Live
    strip; the guard's switch between fiber and Wi-Fi does not make it quiet again (a real fault must still ring)."""
    if rd is None:
        return False
    with _ARMS_LOCK:
        x = _ARMS.get(b.name)
        if x is None or x[0] != b.link:
            x = _ARMS[b.name] = (b.link, AlarmArm())
    return x[1].update(link_state(effective(b), rd, now), now)


# ---------------------------------------------------------------- background service
GUARD_FIBER_SILENT_S = 6.0        # fiber silent this long → read the Wi-Fi (nanoHam Console 0.6.5)
GUARD_WIFI_SILENT_S = 10.0        # on the Wi-Fi fallback and that is silent too → back to the fiber
GUARD_RETRY_S = 300.0             # on the Wi-Fi fallback: try the fiber again after this long
GUARD_SYNC_S = 10.0               # at most one WIFIMODE every this many seconds


def has_wifi(b) -> bool:
    return bool(b.host.strip()) and (b.mode == "BOTH" or bool(b.wifi_ssid))


class Guard:
    """The link guard of nanoHam Console 0.6.5, for one board. On the fiber: the NanoHam must have its Wi-Fi as
    chosen («Fibra e Wi-Fi» or «Fibra ottica»), else WIFIMODE is sent over the fiber (it keeps transmitting there).
    Fiber silent for 6 s while the board has a Wi-Fi → the PC reads the Wi-Fi instead; there it asks the board to
    transmit on the fiber again (WIFIMODE) and goes back to the fiber within 5 s, or after 5 minutes. A Wi-Fi that is
    silent too → back to the fiber (and its alarms) for 5 minutes. EMELab keeps the fallback in memory: the saved
    link never changes by itself."""

    def __init__(self):
        self.on_wifi = False                  # reading the Wi-Fi because the fiber is silent
        self.since: float | None = None       # fiber silent since
        self.wsince: float | None = None      # Wi-Fi fallback silent since
        self.retry_at = 0.0
        self.next_try = 0.0
        self.sync_at = 0.0

    def step(self, b, now: float, rd_of=None) -> None:
        rd_of = rd_of or (lambda x: reader(x.link, BAUD) if x.enabled and x.configured else None)
        if b.wifi or not b.enabled or b.mode not in ("BOTH", "FIBER"):
            self.on_wifi, self.since, self.wsince = False, None, None
            return
        if not self.on_wifi:                                   # reading the fiber
            rd = rd_of(b)
            stt = link_state(b, rd, now)
            w = rd.wifi() if rd is not None and stt == "LINK" else None
            if (w and w["mode"] != b.mode and (b.mode == "FIBER" or b.wifi_ssid or w["ssid"])
                    and now - self.sync_at > GUARD_SYNC_S):
                self.sync_at = now
                rd.send(f"WIFIMODE,{b.mode}\n".encode())        # safe on the fiber: it keeps transmitting there
            if not has_wifi(b) or not b.port:
                self.since = None
                return
            if stt in ("NO DATA", "ERRORE") and now >= self.next_try:
                self.since = self.since or now
                if now - self.since > GUARD_FIBER_SILENT_S:      # silent fiber: go to the Wi-Fi
                    self.since, self.on_wifi, self.retry_at = None, True, now + GUARD_RETRY_S
            else:
                self.since = None
            return
        if not has_wifi(b):
            self.on_wifi = False
            return
        wb = dataclasses.replace(b, source="wifi")
        rd = rd_of(wb)
        stt = link_state(wb, rd, now)
        if stt != "LINK" or rd is None:                        # the Wi-Fi is silent too: back to the fiber
            self.wsince = self.wsince or now
            if now - self.wsince > GUARD_WIFI_SILENT_S:
                self.wsince, self.on_wifi, self.next_try = None, False, now + GUARD_RETRY_S
            return
        self.wsince = None
        w = rd.wifi()
        if w and w["mode"] != b.mode and now - self.sync_at > GUARD_SYNC_S:
            self.sync_at = now
            rd.send(f"WIFIMODE,{b.mode}\n".encode())            # the board was left on «Wi-Fi only»
            self.retry_at = now + 5.0
        elif w and w["mode"] == b.mode and now >= self.retry_at:
            self.retry_at = now + GUARD_RETRY_S                # the fiber should talk now: try it again
            self.on_wifi = False


class Service:
    """Runs in the background while EMELab is open (any tab): keeps the readers of the enabled boards open, writes
    the CSV log and runs each board's Guard every 250 ms. The tab hands it the boards with configure()."""

    def __init__(self):
        self.boards: list = []
        self.guards: dict[str, Guard] = {}
        self.log: tuple[str | None, float] = (None, 1.0)
        self.error: str | None = None
        self._lock = threading.Lock()
        self._started = False

    def configure(self, boards: list, log_dir: str | None = None, every_s: float = 1.0, start: bool = True):
        with self._lock:
            self.boards = [dataclasses.replace(b) for b in boards]
            self.log = (log_dir, every_s)
            names = {b.name for b in boards}
            self.guards = {k: g for k, g in self.guards.items() if k in names}
        self.tick()
        if start and not self._started:
            self._started = True
            threading.Thread(target=self._run, daemon=True, name="nanoham-service").start()

    def effective(self, b):
        """The board as it is read now: the same, or on the Wi-Fi when the guard has left a silent fiber."""
        g = self.guards.get(b.name)
        return dataclasses.replace(b, source="wifi") if g and g.on_wifi and not b.wifi else b

    def tick(self, now: float | None = None):
        now = time.time() if now is None else now
        with self._lock:
            boards, (folder, every) = list(self.boards), self.log
        eff = []
        for b in boards:
            if b.enabled and b.configured:
                self.guards.setdefault(b.name, Guard()).step(b, now)
                eff.append(self.effective(b))
        want = {b.link for b in eff if not comports.is_dish(b.link)}
        for p in active_ports():
            if p not in want:
                stop_reader(p)
        for b in eff:
            reader(b.link, BAUD)
        if folder or current_logger() is not None:
            logger().configure(eff, folder, every)

    def _run(self):
        while True:
            try:
                self.tick()
                self.error = None
            except Exception as e:                    # never stop the loop
                self.error = str(e)
            time.sleep(0.25)


SERVICE = Service()


def effective(b):
    return SERVICE.effective(b)


def link_label(b, w: dict | None) -> str:
    """«LINK OPTICAL», «LINK Wi-Fi», or «LINK OPTICAL + Wi-Fi» when read on the fiber while the NanoHam is also on
    the Wi-Fi network (as nanoHam Console). b = the board as read now (effective)."""
    if b.wifi:
        return "LINK Wi-Fi"
    if w and w.get("mode") == "BOTH" and w.get("state") == "OK":
        return "LINK OPTICAL + Wi-Fi"
    return "LINK OPTICAL"


GRAPH_TYPES = ("line", "step", "points", "area", "bars")
BAR_BINS = 40


def default_graphs(b) -> list[dict]:
    """One graph per unit (kV, V, °C, A, states) with the active channels, as nanoHam Console."""
    groups: dict[str, list] = {}
    for c in b.channels:
        if c.enabled:
            groups.setdefault("stati" if c.logic else (c.unit or "valore"), []).append(c.n)
    return [{"title": u, "series": ser, "height": 200 if u == "stati" else 260} for u, ser in groups.items()]


def clean_graphs(raw) -> list[dict] | None:
    """Graphs as saved ({title, series, height, type}); None if not a list."""
    if not isinstance(raw, list):
        return None
    out = []
    for g in raw:
        if not isinstance(g, dict):
            continue
        ser = []
        for s in g.get("series") or []:
            if str(s).isdigit() and int(s) not in ser:
                ser.append(int(s))
        try:
            h = max(150, min(800, int(g.get("height") or 260)))
        except (TypeError, ValueError):
            h = 260
        out.append({"title": str(g.get("title") or ""), "series": ser, "height": h,
                    "type": g.get("type") if g.get("type") in GRAPH_TYPES else "line"})
    return out


def bins_of(pts: list[tuple[float, float]], t0: float, t1: float, n: int = BAR_BINS) -> list[float | None]:
    """Mean value in each of n equal time slices of [t0, t1] (None where there is no data): the «Barre» chart."""
    sums, cnt = [0.0] * n, [0] * n
    span = (t1 - t0) or 1.0
    for t, v in pts:
        k = int((t - t0) / span * n)
        if 0 <= k < n:
            sums[k] += v
            cnt[k] += 1
    return [sums[k] / cnt[k] if cnt[k] else None for k in range(n)]
