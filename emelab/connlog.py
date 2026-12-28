# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Technical log of the links (Ivan, 28/12/2026: «un log che ci dica i problemi di collegamento con le varie cose», «il log
deve avere un file»): the dish Controller, WSJT-X, nanoHam, SDRconnect, GPSDO, camera, Q65 Lab audio, NTP and the internet
services, with the versions of firmware and programs («le versioni dei firmware usati e dei software, per farci capire
come aiutare»). Who uses EMELab makes the file from 🧭 Assistente and mails it to Ivan by hand; EMELab sends nothing.

Two ways in, both only in memory, so that the thread which drives the dish never waits for the disk:
* state(): a link works, does not work or is no longer used; written only when it changes;
* note(): something that happens many times (an answer lost on the cable); counted, at most one line a minute.
A thread of its own looks once a second at the readers already running (it never starts one) and writes the file.

The file is in Italian whatever the language of EMELab: Ivan reads it. Times are UTC, as in the logs of WSJT-X."""
from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import threading
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

from emelab import settings

NAME, OLD = "log-tecnico.log", "log-tecnico.1.log"
MAX_BYTES = 1_000_000
SETTLE_S = 3.0                        # a state seen by looking must last this long: a reader just started is not a fault
NOTE_EVERY_S = 60.0
WSJTX_SILENT_S = 40.0                 # WSJT-X sends a heartbeat every 15 s
EXPORT_LINES = 3000
WORD = {True: "OK", False: "PROBLEMA", None: "SPENTO"}

_lock = threading.Lock()
_lines: list[str] = []                # to be written
_now: dict[str, tuple] = {}           # link → (ok, detail) as written last
_wait: dict[str, tuple] = {}          # link → (ok, detail, since monotonic, UTC): not yet settled
_notes: dict[tuple, list] = {}        # (link, text) → [when last written, times since]
_looked: set[str] = set()             # links whose state comes from _look()
_told: set[tuple] = set()             # errors already written
_seen: dict[str, str] = {}            # what was read of the devices, kept after they are disconnected
_file = threading.Lock()
_thread = None
_wsjtx = None


def _utc() -> datetime:
    return datetime.now(timezone.utc)


def _add(link: str, word: str, text: str, when: datetime | None = None):
    text = " ".join(str(text).split())[:400]
    _lines.append(f"{when or _utc():%Y-%m-%d %H:%M:%S}  {word:<8}  {link}: {text}")
    del _lines[:-5000]


def _set(link: str, ok, detail: str, when: datetime | None = None):
    _wait.pop(link, None)
    if _now.get(link) != (ok, detail):
        _now[link] = (ok, detail)
        _add(link, WORD[ok], detail, when)


def state(link: str, ok: bool | None, detail: str):
    """The outcome of something just tried (a port opened, a reading): written at once, if it changed."""
    with _lock:
        _looked.discard(link)
        _set(link, ok, detail)


def _settle(link: str, ok, detail: str):
    if _now.get(link) == (ok, detail):
        _wait.pop(link, None)
    elif _wait.get(link, ())[:2] != (ok, detail):
        _wait[link] = (ok, detail, time.monotonic(), _utc())


def note(link: str, text: str):
    with _lock:
        n = _notes.get((link, text))
        if n is None:
            _notes[link, text] = [time.monotonic(), 0]
            _add(link, "AVVISO", text)
        else:
            n[1] += 1


# the words of the file stay here: they are Italian also when EMELab speaks English
def lost(error):
    """An answer of the dish Controller that did not arrive."""
    note("Controller parabola", f"risposta persa sul cavo: {error}")


def dish_failed(why: str):
    state("Controller parabola", False, "collegamento non riuscito: " + why)


def dish_one_by_one(firmware: str):
    note("Controller parabola", f"firmware {firmware}: rifiuta la lettura in blocco, letto un valore alla volta")


def dish_late(controller: bool):
    note("Controller parabola", "un giro di controllo troppo lungo con la parabola in movimento: "
         + ("il Controller ha risposto lentamente" if controller else "EMELab è rimasto fermo"))


def ntp(server: str, error=None):
    state("Server dell'ora (NTP)", error is None, server if error is None else f"{server}: {error}")


def audio(error: str | None = None):
    state("Audio Q65 Lab", error is None, error or "scheda audio aperta")


def internet(url: str, error: BaseException | None):
    """Outcome of a request. An answer of the server («not found») is not a broken link; the first good one is not written."""
    from urllib.parse import urlsplit
    link = "Internet " + (urlsplit(url).hostname or "?")
    if isinstance(error, urllib.error.HTTPError) and error.code < 500 and error.code not in (407, 429):
        error = None
    with _lock:
        if error is None:
            if link in _now or link in _wait:
                _settle(link, True, "raggiungibile")
        else:
            _settle(link, False, str(getattr(error, "reason", None) or error) or type(error).__name__)


def gpsdo(r: dict | None):
    """Outcome of a reading of the GPSDO."""
    from emelab import watchdog
    if not r:
        return
    if r.get("model"):
        rel = r.get("usb_release")
        _seen["GPSDO"] = r["model"] + (f", versione {rel >> 8:x}.{rel & 255:02x}" if rel else "") + \
            (f", numero di serie {r['serial']}" if r.get("serial") else "")
    if "sentences" in r and not r["sentences"]:
        state("GPSDO", False, f"{r.get('port')} aperta, ma non arrivano dati NMEA (porta o velocità sbagliata?)")
    elif r.get("error"):
        state("GPSDO", False, r["error"])
    elif watchdog.no_fix(r.get("pvt")):
        state("GPSDO", False, "si legge, ma il GPS è senza fix (antenna staccata o cielo coperto)")
    elif not (r.get("gps_ok", True) and r.get("pll_ok", True)):
        state("GPSDO", False, f"si legge, ma non è agganciato (GPS {'OK' if r.get('gps_ok') else 'NO'}, "
                              f"PLL {'OK' if r.get('pll_ok') else 'NO'})")
    else:
        state("GPSDO", True, r.get("model") or r.get("port") or "letto")


# ------------------------------------------------------------------ what the readers already running say
def _module(name: str):
    return sys.modules.get("emelab." + name)


def _look_dish():
    m = _module("dish")
    if m is None or not m.linked():
        return
    d = m.get()
    if d.connected:
        _seen["dish"] = f"firmware {d.firmware}"
        yield "Controller parabola", True, f"collegato a {d.link}, firmware {d.firmware}"
    else:
        yield "Controller parabola", False, f"{d.link}: {d.error or 'non risponde'}"


def _look_wsjtx():
    s = _wsjtx
    if s is None:
        return
    li = s.listener
    if li is not None:
        at = f"{li.multicast or li.host}:{li.port}"
        if s.last_seen and (_utc() - s.last_seen).total_seconds() < WSJTX_SILENT_S:
            yield "WSJT-X (UDP)", True, f"riceve da {s.client or 'WSJT-X'} {s.version or ''} su {at}"
        else:
            yield "WSJT-X (UDP)", False, f"nessun messaggio su {at}: WSJT-X chiuso, o «UDP Server» diverso nelle sue impostazioni"
    for link, tail in (("WSJT-X (wsjtx_log.adi)", s.tail), ("WSJT-X (ALL.TXT)", s.all_tail)):
        if tail is not None:
            ok = Path(tail.path).is_file()
            yield link, ok, f"{'segue' if ok else 'file non trovato:'} {tail.path}"
    for e in list(s.errors):
        if not e.startswith(("avvio", "meteo")):
            yield "WSJT-X", "note", e


def _look_nanoham():
    m = _module("nanoham")
    if m is None:
        return
    for b in list(m.SERVICE.boards):
        if not (b.enabled and b.configured):
            continue
        e = m.effective(b)
        rd = m._pc._READERS.get(e.link)
        s = m.link_state(e, rd)
        link = f"nanoHam {b.name}"
        if s == "LINK":
            who = rd.board_id()
            _seen[link] = "firmware non comunicato dalla scheda" + (f", numero di serie {who['chip']}" if who else "")
            yield link, True, f"dati in arrivo da {e.link}"
        elif s == "ERRORE":
            yield link, False, f"{e.link}: {rd.error}"
        elif s == "NO DATA":
            yield link, False, f"{e.link} aperta, ma non arrivano dati (fibra, modulo o scheda spenta)"
        elif s == "NO PORTA":
            yield link, False, f"{e.link} è usata dal Controller della parabola"


def _look_sdrconnect():
    m = _module("sdrconnect")
    r = m.current() if m else None
    if r is None or r.demo or not r.alive:
        return
    at = f"{r.host}:{r.port}"
    if r.receiving:
        yield "SDRconnect", True, f"IQ in arrivo da {at}"
    elif r.connected:
        yield "SDRconnect", False, f"collegato a {at}, ma non arrivano gli IQ (premere ▶ in SDRconnect)"
    else:
        yield "SDRconnect", False, f"{at}: {r.error or 'non risponde'}"


def _look_camera():
    m = _module("moontrack")
    s = m.current() if m else None
    if s is None or s.kind != "asi":
        return
    if time.time() - s.latest()[1] < 5:
        _seen["Telecamera"] = s.info.get("name") or "ZWO"
        yield "Telecamera", True, f"fotogrammi in arrivo da {s.info.get('name') or 'ZWO'}"
    else:
        yield "Telecamera", False, s.error or "non arrivano fotogrammi"


def _look() -> list[tuple]:
    """[(link, ok, detail)]; ok «note» for an error to be written as it is. Without the lock: it may touch the disk."""
    out = []
    for f in (_look_dish, _look_wsjtx, _look_nanoham, _look_sdrconnect, _look_camera):
        try:
            out += f()
        except Exception as e:                                      # noqa: BLE001 - one reader must not silence the others
            out.append(("Log tecnico", "note", f"{f.__name__}: {type(e).__name__}: {e}"))
    return out


def _take(found: list[tuple]):
    seen = set()
    for link, ok, detail in found:
        if ok == "note":
            if (link, detail) not in _told:
                _told.add((link, detail))
                _add(link, "AVVISO", detail)
            continue
        seen.add(link)
        _looked.add(link)
        _settle(link, ok, detail)
    for link in list(_looked - seen):
        if link in _now:
            _settle(link, None, "scollegato o non più in uso")
        else:
            _wait.pop(link, None)


def tick():
    """Once a second: look, settle, write."""
    found = _look()
    with _lock:
        _take(found)
        t = time.monotonic()
        for link, (ok, detail, since, when) in list(_wait.items()):
            if t - since >= SETTLE_S:
                _set(link, ok, detail, when)
        for (link, text), n in list(_notes.items()):
            if t - n[0] >= NOTE_EVERY_S:
                if n[1]:
                    _add(link, "AVVISO", f"{text} (altre {n[1]} volte nell'ultimo minuto)")
                    n[:] = [t, 0]
                else:
                    del _notes[link, text]
    flush()


def flush():
    with _file:
        with _lock:
            new = _lines[:]
        if not new:
            return
        p = settings.config_dir() / NAME
        try:
            if p.exists() and p.stat().st_size > MAX_BYTES:
                os.replace(p, p.with_name(OLD))
        except OSError:                                             # open elsewhere: next time
            pass
        try:
            with p.open("a", encoding="utf-8") as f:
                f.write("\n".join(new) + "\n")
        except OSError:                                             # disk full, file locked: kept for the next second
            return
        with _lock:
            del _lines[:len(new)]


def _run():
    while True:
        try:
            tick()
        except Exception as e:                                      # noqa: BLE001 - the log never stops EMELab
            print("log tecnico:", type(e).__name__, e, file=sys.stderr)
        time.sleep(1.0)


def start(wsjtx=None):
    """From the page, at every run; the thread starts once."""
    global _thread, _wsjtx
    from emelab import __version__
    _wsjtx = wsjtx
    with _lock:
        if _thread is not None:
            return
        _add("EMELab", "AVVIO", f"versione {__version__}, {_system()}")
        _thread = threading.Thread(target=_run, name="emelab-connlog", daemon=True)
        _thread.start()


# ------------------------------------------------------------------ the file to be mailed
def _system() -> str:
    return f"{platform.system()} {platform.release()} ({platform.version()})"


def file_name(callsign: str | None, version: str, when: datetime) -> str:
    """Ivan: «callsign_versioneEMELab_data_ora»."""
    call = re.sub(r"[^A-Z0-9-]+", "-", (callsign or "").upper()).strip("-") or "NOCALL"
    return f"{call}_{version}_{when:%Y-%m-%d}_{when:%H-%M-%S}.txt"


def _history() -> list[str]:
    out = []
    for n in (OLD, NAME):
        try:
            out += (settings.config_dir() / n).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            pass
    return out[-EXPORT_LINES:]


def _ports() -> list[str]:
    try:
        from serial.tools import list_ports
        return [f"{p.device}: {p.description or '?'}" for p in sorted(list_ports.comports(), key=lambda p: p.device)]
    except Exception as e:                                          # noqa: BLE001
        return [f"elenco non riuscito: {e}"]


# programs that matter for an EME station, by their name in the Windows list of installed programs
SOFTWARE = re.compile(r"wsjt|jtdx|jtalert|gridtracker|sdrconnect|sdrplay|sdr ?console|hdsdr|nano ?ham|bkt|display for|omnirig|"
                      r"log4om|driverdish|controllerdish|hamlib|zwo|asi ?studio|asicap|leo ?bodnar|gps clock|feedlab|"
                      r"webview2|ftdi|ch34\d|cp210", re.I)


def _installed() -> list[str]:
    """«name version» from the Windows list of installed programs (registry, only read)."""
    try:
        import winreg
    except ImportError:
        return []
    out = set()
    for hive, base in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"),
                       (winreg.HKEY_CURRENT_USER, "SOFTWARE")):
        try:
            k = winreg.OpenKey(hive, base + r"\Microsoft\Windows\CurrentVersion\Uninstall")
            keys = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        except OSError:
            continue
        for n in keys:
            try:
                with winreg.OpenKey(k, n) as sk:
                    name = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                    if not SOFTWARE.search(name):
                        continue
                    try:
                        v = str(winreg.QueryValueEx(sk, "DisplayVersion")[0])
                    except OSError:
                        v = ""
            except OSError:
                continue
            out.add(name if not v or v in name else f"{name}: {v}")
    return sorted(out, key=str.lower)


def _versions() -> list[str]:
    from emelab import __version__
    out = [f"EMELab: {__version__}", f"Windows: {_system()}" if os.name == "nt" else f"Sistema: {_system()}",
           f"Python: {platform.python_version()}"]
    try:
        import streamlit
        out.append(f"Streamlit: {streamlit.__version__}")
    except ImportError:
        pass
    m = _module("nanoham")
    if m is not None:
        out.append(f"nanoHam Console dentro EMELab: {m.CONSOLE_VERSION}")
    if _wsjtx is not None and _wsjtx.version:
        out.append(f"WSJT-X collegato adesso: {_wsjtx.version}")
    return out


def _devices() -> list[str]:
    out = [f"Controller parabola: {_seen.get('dish', 'non letto da quando EMELab è aperto (vedi STORIA)')}"]
    return out + [f"{k}: {v}" for k, v in sorted(_seen.items()) if k != "dish"]


def report(callsign: str | None, locator: str | None, when: datetime | None = None) -> str:
    from emelab import comports
    tick()
    with _lock:
        now = sorted(_now.items(), key=lambda x: (x[1][0] is not False, x[1][0] is None, x[0]))
    prog = _installed()
    out = ["LOG TECNICO DI EMELab", "",
           f"Stazione:  {callsign or '?'}  {locator or ''}".rstrip(),
           f"Creato il: {when or _utc():%Y-%m-%d %H:%M:%S} UTC (tutti gli orari sono UTC)", "",
           "--- FIRMWARE DEGLI APPARATI ---", *_devices(), "",
           "--- VERSIONI DEI PROGRAMMI ---", *_versions(), *(f"Installato: {x}" for x in prog), "",
           "--- COLLEGAMENTI ADESSO ---"]
    out += [f"{WORD[ok]:<8}  {link}: {detail}" for link, (ok, detail) in now] or ["nessun collegamento usato finora"]
    out += ["", "--- PORTE COM DEL PC ---", *(_ports() or ["nessuna"])]
    who = comports.running_programs()
    out += ["", "--- PROGRAMMI APERTI CHE POSSONO TENERE UNA PORTA ---", ", ".join(who) or "nessuno di quelli conosciuti"]
    out += ["", "--- STORIA ---", *(_history() or ["vuota"])]
    return "\n".join(out) + "\n"


def folder() -> Path:
    docs = Path.home() / "Documents"
    return (docs if docs.is_dir() else Path.home()) / "EMELab log"


def export(callsign: str | None, locator: str | None) -> tuple[Path, str]:
    """Writes the file to be mailed; returns where it is and its text."""
    from emelab import __version__
    when = _utc()
    text = report(callsign, locator, when)
    err = None
    for d in (folder(), settings.config_dir() / "log"):             # Windows can protect Documents
        try:
            d.mkdir(parents=True, exist_ok=True)
            p = d / file_name(callsign, __version__, when)
            p.write_text(text, encoding="utf-8-sig")                # with its mark: also the old Notepad reads the accents
            return p, text
        except OSError as e:
            err = e
    raise err


def show(path: Path) -> bool:
    """Opens the folder with the file selected, ready to be dragged into an email (Windows)."""
    if os.name != "nt":
        return False
    try:
        subprocess.Popen(f'explorer /select,"{path}"')
        return True
    except OSError:
        return False
