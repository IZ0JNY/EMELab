# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""⌨️ CW tab, phase 2: keyer of the IC-9700 with the sked macros and the T/R periods, and the Doppler correction
written to the radio. Ivan's rule: EMELab writes to the radio only from a button or a switch he presses. Here:

* nothing is sent unless «Comandi CW verso la radio» is on (switched off at every start of EMELab);
* a macro or a typed line is sent only when its key is pressed; with «Ripeti nel periodo» it is repeated until the
  end of MY period and then stops; a macro pressed in the correspondent's period waits for the start of mine;
* Esc / ■ STOP stops the keyer at once (CI-V 17 FF / Hamlib stop_morse);
* the Doppler frequencies are written every 2 s only while «Correzione Doppler ON» is on, and never while WSJT-X has
  its own Doppler tracking on (two programs correcting the same radio would fight).

The text goes to the radio in pieces of at most 30 characters (one CI-V 17 frame), each sent shortly before the
previous one ends, so a STOP or the end of the period cuts it within a fraction of a second."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone

from emelab import cw_doppler, icom, morse

# sked macros (Ivan, 2/12: CW EME QSOs are always on sked, no CQ). Shift bank in the second list.
DEFAULT_MACROS = [
    ("Chiamate", "{CALL} DE {MYCALL}"),
    ("Chiamate + OOO", "{CALL} DE {MYCALL} OOO"),
    ("RO", "RO RO RO"),
    ("RRR", "RRR RRR RRR"),
    ("TNX 73", "TNX 73 DE {MYCALL} |SK|"),
    ("Chiamate + MMM", "{CALL} DE {MYCALL} MMM"),
    ("Chiamate + TTT", "{CALL} DE {MYCALL} TTT"),
    ("? AGN", "? ? AGN DE {MYCALL}"),
]
DEFAULT_SHIFT = [
    ("RO RRR", "RO RO RRR"),
    ("NIL", "SRI NIL DE {MYCALL}"),
    ("QRT", "QRT DE {MYCALL} |SK|"),
    ("QSY +5", "QSY 5 KHZ UP"),
    ("Mio call", "{MYCALL} {MYCALL}"),
    ("Locatore", "{MYLOC} {MYLOC}"),
    ("YES", "YES YES"),
    ("NO", "NO NO"),
]
PERIODS = (60, 120, 150)
PAUSE_S = 3.0              # silence before the end of my period (the echo and his receive start)


def expand(text: str, call: str = "", mycall: str = "", myloc: str = "", callloc: str = "") -> str:
    out = (text or "").replace("{CALL}", call or "").replace("{MYCALL}", mycall or "")
    out = out.replace("{MYLOC}", (myloc or "")[:6]).replace("{CALLLOC}", (callloc or "")[:6])
    return " ".join(out.split())


def suggest(lines: list[str], call: str = "", mycall: str = "") -> int:
    """Index (0-7) of the next sked macro from what the correspondent sent last: calls → OOO → RO → RRR → 73."""
    t = " ".join(lines[-2:]).upper()
    words = t.split()
    if "73" in words or "TNX" in words or "RRR" in words or "RR" in words:
        return 4
    if "RO" in words:
        return 3
    if any(w.strip("O") == "" and len(w) >= 2 for w in words) and "O" in t:
        return 2
    if call and mycall and call.upper() in t and mycall.upper() in t:
        return 1
    return 0


class Period:
    """T/R periods counted from UTC midnight, as WSJT-X: «first» = even periods."""

    def __init__(self, seconds: int = 60, tx_first: bool = True):
        self.seconds, self.tx_first = int(seconds), bool(tx_first)

    def index(self, t: float) -> int:
        return int((t % 86400) // self.seconds)

    def mine(self, t: float) -> bool:
        return (self.index(t) % 2 == 0) == self.tx_first

    def start(self, t: float) -> float:
        return t - (t % 86400) % self.seconds

    def next_mine(self, t: float) -> float:
        """Start of my next period (now if mine has just started)."""
        s = self.start(t)
        if self.mine(t):
            return s
        return s + self.seconds

    def end_of_mine(self, t: float) -> float:
        return self.start(t) + self.seconds


def chunks(text: str, n: int = icom.CW_MAX) -> list[str]:
    """Pieces of at most n characters cut at spaces; a trailing space keeps the word gap to the next piece."""
    out, cur = [], ""
    for w in text.split():
        add = (cur + " " + w) if cur else w
        if len(add) + 1 > n and cur:
            out.append(cur + " ")
            cur = w
        else:
            cur = add
    if cur:
        out.append(cur)
    return out


class Keyer:
    """Sends one message at a time through «send(key, value) -> (ok, msg)» (icom.write with the Radio tab's source)."""

    def __init__(self, send=None, publish=None, clock=time.time, sleep=None):
        self.send = send or (lambda k, v: (False, "nessuna radio"))
        self.publish = publish or (lambda m: None)
        self.clock = clock
        self._sleep = sleep
        self.enabled = False
        self.wpm = 12.0
        self.period = Period()
        self.repeat = True
        self.vars = {}
        self.macros = list(DEFAULT_MACROS)
        self.shift = list(DEFAULT_SHIFT)
        self.state = "idle"                  # idle | waiting | sending
        self.text = ""
        self.label = ""
        self.start_at = 0.0
        self.error = None
        self._job = 0
        self._lock = threading.Lock()
        self._wake = threading.Event()

    # -- from the page -------------------------------------------------------------------------------------------
    def macro(self, i: int, shift: bool = False) -> str:
        bank = self.shift if shift else self.macros
        if not 0 <= i < len(bank):
            return "macro sconosciuta"
        label, text = bank[i]
        return self.queue(expand(text, **self.vars), f"{'⇧' if shift else ''}F{i + 1} {label}")

    def queue(self, text: str, label: str = "") -> str:
        """A message to send: now if my period has more than PAUSE_S + 1 s left, else at the start of my next one."""
        if not self.enabled:
            return "comandi CW verso la radio spenti"
        text = icom.cw_clean(text)
        if not text:
            return "testo vuoto"
        now = self.clock()
        if self.period.mine(now) and self.period.end_of_mine(now) - PAUSE_S - now > 1.0:
            at = now
        else:
            at = self.period.next_mine(now + 0.001)
            if at <= now:
                at = now
        with self._lock:
            self._job += 1
            job = self._job
            self.text, self.label, self.start_at = text, label or text[:20], at
            self.state = "waiting" if at > now + 0.2 else "sending"
        self._status()
        self._spawn(job)
        return "ok"

    def _spawn(self, job: int):
        threading.Thread(target=self._run, args=(job,), daemon=True, name="cw-keyer").start()

    def stop(self, why: str = "stop") -> str:
        with self._lock:
            self._job += 1
            was = self.state
            self.state = "idle"
        if was == "sending" or why == "stop":
            ok, msg = self.send("cw_stop", True)
            if not ok:
                self.error = msg
        self._wake.set()
        self._status()
        return "ok"

    # -- sending -------------------------------------------------------------------------------------------------
    def _wait(self, seconds: float, job: int) -> bool:
        """Sleeps up to «seconds»; False if the job was cancelled meanwhile."""
        end = self.clock() + seconds
        while True:
            if job != self._job:
                return False
            left = end - self.clock()
            if left <= 0:
                return True
            if self._sleep:
                self._sleep(min(left, 0.05))
            else:
                self._wake.wait(min(left, 0.05))
                self._wake.clear()

    def message(self, now: float) -> str:
        """The text to send from «now»: repeated to fill my period when «Ripeti» is on."""
        end = self.period.end_of_mine(now) - PAUSE_S
        if not self.repeat:
            return self.text
        one = morse.seconds(self.text + " ", self.wpm) + 7 * 1.2 / self.wpm
        n = max(1, int((end - now) // one))
        return " ".join([self.text] * n)

    def _run(self, job: int):
        if not self._wait(self.start_at - self.clock(), job):
            return
        now = self.clock()
        if not self.period.mine(now):
            with self._lock:
                if job == self._job:
                    self.state = "idle"
            self._status()
            return
        with self._lock:
            if job != self._job:
                return
            self.state = "sending"
        self._status()
        end = self.period.end_of_mine(now) - PAUSE_S
        ok, msg = self.send("key_wpm", self.wpm)
        due = now                                        # when the radio will have finished what it got so far
        for piece in chunks(self.message(now)):
            if job != self._job:
                return
            dur = morse.seconds(piece, self.wpm) + (3 * 1.2 / self.wpm if piece.endswith(" ") else 0)
            if max(due, self.clock()) + dur > end:      # would run into his period: stop here
                break
            if not self._wait(due - self.clock() - 0.6, job):     # keep at most ~0.6 s queued in the radio
                return
            ok, msg = self.send("cw_text", piece)
            if not ok:
                self.error = msg
                break
            self.publish(json.dumps({"k": "tx", "s": piece, "t": round(self.clock(), 2)}))
            due = max(due, self.clock()) + dur
        self._wait(due - self.clock(), job)
        with self._lock:
            if job == self._job:
                self.state = "idle"
        self._status()

    def _status(self):
        now = self.clock()
        self.publish(json.dumps({"k": "key", "state": self.state, "label": self.label, "on": self.enabled,
                                 "at": round(self.start_at, 1), "now": round(now, 1),
                                 "mine": self.period.mine(now), "end": round(self.period.end_of_mine(now) if
                                                                            self.period.mine(now) else
                                                                            self.period.next_mine(now), 1),
                                 "err": self.error}))

    @property
    def transmitting(self) -> bool:
        return self.state == "sending"


class DopplerLoop:
    """Writes RX (VFO A) and TX (split VFO B) to the radio every «every» seconds while switched on.
    compute() → (rx_if_hz, tx_if_hz) or None; keyer: TX is not moved while it is sending (option)."""

    def __init__(self, send=None, compute=None, keyer: Keyer | None = None, publish=None, every: float = 2.0):
        self.send = send or (lambda k, v: (False, "nessuna radio"))
        self.compute = compute or (lambda: None)
        self.keyer = keyer
        self.publish = publish or (lambda m: None)
        self.every = every
        self.on = False
        self.blocked = None                  # reason (WSJT-X Doppler tracking on, commands off…)
        self.hold_tx = True
        self.last = (None, None)
        self.last_t = None
        self.error = None
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="cw-doppler").start()

    def step(self):
        if not self.on or self.blocked:
            return
        f = self.compute()
        if not f:
            self.error = "Doppler non calcolabile (stazione o frequenza mancanti)"
            return
        rx, tx = int(round(f[0])), int(round(f[1]))
        errs = []
        if rx != self.last[0]:
            ok, msg = self.send("freq_hz", rx)
            if ok:
                self.last = (rx, self.last[1])
            else:
                errs.append(msg)
        if tx != self.last[1] and not (self.hold_tx and self.keyer and self.keyer.transmitting):
            ok, msg = self.send("tx_freq_hz", tx)
            if ok:
                self.last = (self.last[0], tx)
            else:
                errs.append(msg)
        self.error = "; ".join(errs) or None
        self.last_t = time.time()
        self.publish(json.dumps({"k": "dop", "rx": self.last[0], "tx": self.last[1], "t": round(self.last_t, 1),
                                 "err": self.error}))

    def _run(self):
        while not self._stop.is_set():
            try:
                self.step()
            except Exception as e:
                self.error = str(e)
            self._stop.wait(self.every)


def doppler_if(sets: dict, me: dict, dx_loc: str | None, mode: str, f_rf_hz: float, now: datetime | None = None):
    """(RX IF, TX IF) in Hz for the radio: working RF frequency + the mode's corrections, minus the transverter LO."""
    from emelab import astro
    if not me.get("lat") or not f_rf_hz:
        return None
    now = now or datetime.now(timezone.utc)
    g = f_rf_hz / 1e9
    s = astro.sky(now, me["lat"], me["lon"], me.get("height_m") or 0.0)
    d0 = s.doppler_hz_per_ghz * g
    d = None
    if dx_loc:
        try:
            b = astro.locator_to_latlon(dx_loc)
            d = astro.mutual(now, (me["lat"], me["lon"]), b, me.get("height_m") or 0.0, 0.0)["doppler_hz_per_ghz"] * g
        except Exception:
            d = None
    rx, tx = cw_doppler.corrections(mode, d0, d)
    trvs = sets.get("radio_trvs") or icom.DEFAULT_TRANSVERTERS
    return icom.rf_to_if(int(round(f_rf_hz + rx)), trvs), icom.rf_to_if(int(round(f_rf_hz + tx)), trvs)


def period_label(sec: int) -> str:
    return f"{sec // 60} min" if sec % 60 == 0 else f"{sec / 60:.1f}".replace(".", ",") + " min"


def fmt_utc(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%H:%M:%S")


# ---------------------------------------------------------------------------------------------------------------
# one keyer and one Doppler loop for the whole app (kept between Streamlit reruns, as the CW engine)
_KEYER: Keyer | None = None
_DOPPLER: DopplerLoop | None = None
_lock = threading.Lock()


def radio_send(key: str, value):
    """icom.write with the connection chosen in the 📟 Radio tab (read again at every command)."""
    from emelab import settings
    return icom.write(settings.load_settings(), key, value)


def keyer() -> Keyer:
    global _KEYER
    with _lock:
        if _KEYER is None:
            from emelab import cw_live
            _KEYER = Keyer(send=radio_send, publish=cw_live.server().publish)
        return _KEYER


def doppler() -> DopplerLoop:
    global _DOPPLER
    k = keyer()
    with _lock:
        if _DOPPLER is None:
            from emelab import cw_live
            _DOPPLER = DopplerLoop(send=radio_send, keyer=k, publish=cw_live.server().publish)
        return _DOPPLER
