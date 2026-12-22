# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""⌨️ CW tab, live part: the IC-9700's receive audio (USB Audio CODEC, shared with WSJT-X) → DeepCW and the waterfall.

Everything runs in a background thread that keeps going between Streamlit reruns: capture, decimation to 3200 Hz,
one waterfall column every 100 ms (2 Hz rows around the pitch), tracking of the signal nearest to the pitch and
DeepCW (a step every 250 ms: pending text at once, final text after ~2 s). The page gets it all from a small local
server (Server-Sent Events, 127.0.0.1) about 10 times per second and draws it in the browser (canvas), so nothing
waits for a rerun. The waterfall's smoothing, floor and contrast are done in the browser on the picture only: the
decoder always gets the real audio (Ivan, 2/12). Receive only: nothing is ever sent to the radio from here."""
from __future__ import annotations

import json
import threading
import time
import wave
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from emelab import deepcw

FS = deepcw.SAMPLE_RATE           # 3200 Hz: DeepCW's rate, also used for the waterfall
COL_S = 0.1                       # one waterfall column every 100 ms
FFT_N = 1600                      # 0.5 s → 2 Hz rows
ROW_HZ = FS / FFT_N
TRACK_COLS = 15                   # tracking looks at the last 1.5 s
REC_S = 120                       # audio kept for «● Rec» (the last minute is saved)

_lock = threading.Lock()
_ENGINE: "CwEngine | None" = None
_SERVER: "LiveServer | None" = None


def span_for_band(band: str | None) -> int:
    """Half width of the waterfall (Hz): ±100 Hz at 10GHz (spread 10–40 Hz), ±250 Hz from 24GHz up (Ivan, 2/12)."""
    return 100 if (band or "10G") == "10G" else 250


class Decimator:
    """Any capture rate → 3200 Hz, streaming: low-pass at 1400 Hz with state, then linear interpolation."""

    def __init__(self, rate: int, out: int = FS):
        from scipy import signal
        self.rate, self.out = int(rate), int(out)
        self.sos = signal.butter(8, 1400 / (self.rate / 2), output="sos") if self.rate > self.out else None
        self.zi = np.zeros((self.sos.shape[0], 2)) if self.sos is not None else None
        self.step = self.rate / self.out
        self.pos = 0.0               # position of the next output sample, in input samples from the start of «prev»
        self.prev = np.zeros(1)

    def process(self, x: np.ndarray) -> np.ndarray:
        from scipy import signal
        x = np.asarray(x, np.float64)
        if self.sos is not None:
            x, self.zi = signal.sosfilt(self.sos, x, zi=self.zi)
        if self.rate == self.out:
            return x.astype(np.float32)
        y = np.concatenate([self.prev[-1:], x])           # sample 0 = last sample of the previous block
        idx = np.arange(self.pos, len(y) - 1, self.step)
        i = idx.astype(int)
        fr = idx - i
        out = y[i] * (1 - fr) + y[i + 1] * fr
        self.pos = (idx[-1] + self.step - (len(y) - 1)) if len(idx) else self.pos - (len(y) - 1)
        self.prev = y
        return out.astype(np.float32)


class CwEngine:
    """Capture + waterfall + tracking + DeepCW in one thread. «source» is a q65lab.Capture-like object
    (buf, n, rate, _lock, level_db, start(), stop())."""

    def __init__(self, source, pitch: float = 700.0, span: int = 100, search: float = 100.0, track: bool = True,
                 eme: str = "auto", spread_hz: float = 0.0, publish=None):
        self.src = source
        self.pitch, self.span, self.search, self.track = float(pitch), int(span), float(search), bool(track)
        self.eme_mode, self.spread_hz = eme, float(spread_hz or 0.0)
        self.target = self.pitch
        self.publish = publish or (lambda m: None)
        self.model = deepcw.load_model()
        self.error = None if self.model else "DeepCW non disponibile (onnxruntime o modello mancante)"
        self.deep = deepcw.DeepCwStream(self.model, self.pitch, 0.25, self._on_text, self._on_pending) if self.model else None
        self.tone = deepcw.EmeTone(self.pitch, deepcw.eme_bw(self.spread_hz))
        self.dec = Decimator(source.rate)
        self.ring = np.zeros(FS * REC_S, np.float32)       # decimated audio (waterfall FFT and «● Rec»)
        self.nring = 0
        self.t0 = None                                     # UTC of decimated sample 0
        self.read_n = 0
        self.next_col = FFT_N
        self.cols: deque = deque(maxlen=TRACK_COLS)        # linear power rows around the pitch, for tracking
        self.transcript: list[list] = []                   # [["23:41", "text"], …] by UTC minute
        self.pending = ("", [])
        self.snr_db = None
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self.thread = None

    # -- settings from the page / the tab ---------------------------------------------------------------------
    def configure(self, pitch=None, span=None, search=None, track=None, eme=None, spread_hz=None, target=None):
        with self.lock:
            if pitch is not None and abs(float(pitch) - self.pitch) > 0.1:
                self.pitch = float(pitch)
                self._retarget(self.pitch)
            if span is not None:
                self.span = int(span)
            if search is not None:
                self.search = float(search)
            if track is not None:
                self.track = bool(track)
            if eme is not None:
                self.eme_mode = eme
            if spread_hz is not None:
                self.spread_hz = float(spread_hz or 0.0)
                self.tone.configure(bw_hz=deepcw.eme_bw(self.spread_hz))
            if target is not None:
                self._retarget(float(target))

    @property
    def eme_on(self) -> bool:
        """EME pre-filter («tono ricostruito»): automatic when the Moon's spread is 5 Hz or more."""
        return self.eme_mode == "on" or (self.eme_mode == "auto" and self.spread_hz >= 5.0)

    def _retarget(self, f: float):
        self.target = min(max(f, 100.0), 1500.0)
        if self.deep:
            self.deep.target_hz = self.target
        self.tone.configure(target_hz=self.target)

    # -- thread -------------------------------------------------------------------------------------------------
    def start(self):
        try:
            self.src.start()
        except Exception as e:
            self.error = str(e)
        self.thread = threading.Thread(target=self._run, daemon=True, name="cw-engine")
        self.thread.start()
        return self

    def stop(self):
        self._stop.set()
        try:
            self.src.stop()
        except Exception:
            pass

    def _pull(self) -> np.ndarray | None:
        s = self.src
        with s._lock:
            n = s.n
            if n <= self.read_n:
                return None
            L = len(s.buf)
            if n - self.read_n > L:                         # fell behind (should not happen): skip ahead
                self.read_n = n - L
            idx = np.arange(self.read_n, n) % L
            x = s.buf[idx].copy()
            self.read_n = n
        return x

    def _run(self):
        while not self._stop.is_set():
            try:
                x = self._pull()
                if x is not None:
                    self.feed(self.dec.process(x))
            except Exception as e:                         # keep the thread alive, show the problem
                self.error = str(e)
            self._stop.wait(0.05)

    def feed(self, y: np.ndarray, now: float | None = None):
        """Decimated audio (3200 Hz) in: waterfall columns, tracking and DeepCW."""
        if not len(y):
            return
        now = time.time() if now is None else now
        with self.lock:
            if self.t0 is None:
                self.t0 = now - len(y) / FS
            L = len(self.ring)
            i = 0
            while i < len(y):
                k = min(len(y) - i, max(1, self.next_col - self.nring))
                p = self.nring % L
                a = min(k, L - p)
                self.ring[p:p + a] = y[i:i + a]
                if a < k:
                    self.ring[:k - a] = y[i + a:i + k]
                self.nring += k
                i += k
                if self.nring >= self.next_col:
                    self._column()
                    self.next_col += int(COL_S * FS)
            if self.deep:
                self.deep.process(self.tone.process(y) if self.eme_on else y)

    def _column(self):
        L = len(self.ring)
        idx = np.arange(self.nring - FFT_N, self.nring) % L
        seg = self.ring[idx] * np.hanning(FFT_N)
        p = np.abs(np.fft.rfft(seg)) ** 2 / FFT_N
        lo = max(1, int(round((self.pitch - self.span) / ROW_HZ)))
        hi = min(len(p) - 1, int(round((self.pitch + self.span) / ROW_HZ)))
        band = p[lo:hi + 1]
        self.cols.append((lo, band))
        floor = float(np.median(band)) if len(band) else 1e-12
        db = 10 * np.log10(np.maximum(band, 1e-14) / max(floor, 1e-14))
        if self.track:
            self._track()
        self.snr_db = self._snr()
        t = self.t0 + self.nring / FS
        lvl = getattr(self.src, "level_db", None)
        self.publish(json.dumps({"k": "col", "t": round(t, 2), "f0": round(lo * ROW_HZ, 2), "df": ROW_HZ,
                                 "v": [round(float(v), 1) for v in db], "p": self.pitch, "tg": round(self.target, 1),
                                 "bw": round(self.tone.bw_hz if self.eme_on else 3 * deepcw.BIN_HZ, 1),
                                 "eme": self.eme_on, "snr": None if self.snr_db is None else round(self.snr_db, 1),
                                 "lvl": None if lvl is None else round(float(lvl), 1), "err": self.error}))

    def _avg(self):
        if not self.cols:
            return None, None
        lo = self.cols[-1][0]
        rows = [b for l, b in self.cols if l == lo and len(b) == len(self.cols[-1][1])]
        return lo, np.mean(rows, axis=0)

    def _track(self):
        """Locks on the signal NEAREST to the pitch (not the strongest) within ±search, as CWKey: a strong station
        nearby does not steal the decoder. Moves only when the signal is ≥ 6 dB over the floor and > 4 Hz away."""
        lo, a = self._avg()
        if a is None or len(a) < 5:
            return
        k = max(1, int(round(max(self.spread_hz, 6.0) / ROW_HZ)))        # sum over the spread
        s = np.convolve(a, np.ones(k), mode="same")
        floor = np.median(s)
        f = (lo + np.arange(len(s))) * ROW_HZ
        ok = (np.abs(f - self.pitch) <= self.search) & (s > 4.0 * floor)
        if not ok.any():
            return
        # local maxima above the threshold, the one nearest to the pitch
        peaks = [i for i in np.flatnonzero(ok) if s[i] >= s[max(0, i - 1)] and s[i] >= s[min(len(s) - 1, i + 1)]]
        if not peaks:
            return
        i = min(peaks, key=lambda j: abs(f[j] - self.pitch))
        if abs(f[i] - self.target) > 4.0:
            self._retarget(float(f[i]))

    def _snr(self):
        lo, a = self._avg()
        if a is None:
            return None
        f = (lo + np.arange(len(a))) * ROW_HZ
        half = max(self.spread_hz, 6.0) / 2 + ROW_HZ
        sig = a[np.abs(f - self.target) <= half]
        floor = np.median(a)
        if not len(sig) or floor <= 0:
            return None
        # signal power in its band over noise in 500 Hz (the usual CW reference), from the strongest 1.5 s
        ex = max(float(sig.sum() - floor * len(sig)), 1e-14)
        return 10 * np.log10(ex / (floor * 500 / ROW_HZ))

    # -- DeepCW callbacks -----------------------------------------------------------------------------------------
    def _utc(self, sec: float) -> float:
        return (self.t0 or time.time()) + sec

    def _on_text(self, s: str, chars):
        t = self._utc(chars[0][1]) if chars else time.time()
        m = datetime.fromtimestamp(t, timezone.utc).strftime("%H:%M")
        if self.transcript and self.transcript[-1][0] == m:
            self.transcript[-1][1] += s
        else:
            self.transcript.append([m, s.lstrip()])
            del self.transcript[:-200]
        self.publish(json.dumps({"k": "txt", "m": m, "s": s, "c": [[c, round(self._utc(x), 2)] for c, x in chars]}))

    def _on_pending(self, s: str, chars):
        self.pending = (s, chars)
        self.publish(json.dumps({"k": "pend", "s": s, "c": [[c, round(self._utc(x), 2)] for c, x in chars]}))

    # -- page commands --------------------------------------------------------------------------------------------
    def clear(self):
        with self.lock:
            self.transcript.clear()
        self.publish(json.dumps({"k": "clear"}))

    def history(self) -> str:
        return json.dumps({"k": "hist", "lines": self.transcript[-60:]})

    def record(self, folder: Path, seconds: float = 60.0) -> Path | None:
        """«● Rec»: the last minute of audio (3200 Hz) as a .wav, to try a hard case again."""
        with self.lock:
            n = int(min(seconds * FS, self.nring, len(self.ring)))
            if n <= 0:
                return None
            idx = np.arange(self.nring - n, self.nring) % len(self.ring)
            x = self.ring[idx].copy()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / ("cw-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".wav")
        pcm = (np.clip(x / max(1e-6, float(np.max(np.abs(x)))) * 0.9, -1, 1) * 32767).astype(np.int16)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(FS)
            w.writeframes(pcm.tobytes())
        return path


class LiveServer:
    """Server-Sent Events on 127.0.0.1 for the CW page; /set changes pitch, target, tracking, clears, records."""

    def __init__(self, port: int = 0):
        import http.server
        srv = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, body=b"ok", ctype="text/plain"):
                self.send_response(code)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/set"):
                    from urllib.parse import parse_qs, urlparse
                    q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                    try:
                        msg = apply_from_page(q)
                        self._reply(200, (msg or "ok").encode())
                    except Exception as e:
                        self._reply(400, str(e).encode())
                    return
                if not self.path.startswith("/stream"):
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                seq = srv.seq
                try:
                    eng = _ENGINE
                    if eng:
                        self.wfile.write(f"data: {eng.history()}\n\n".encode())
                        self.wfile.flush()
                    while True:
                        with srv.cond:
                            srv.cond.wait_for(lambda: srv.seq != seq, timeout=5.0)
                            new = [m for n, m in srv.msgs if n > seq] if srv.seq != seq else []
                            seq = srv.seq
                        out = "".join(f"data: {m}\n\n" for m in new) or ": ping\n\n"
                        self.wfile.write(out.encode())
                        self.wfile.flush()
                except Exception:
                    return

        self.cond = threading.Condition()
        self.msgs: deque = deque(maxlen=200)
        self.seq = 0
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="cw-live").start()

    def publish(self, msg: str):
        with self.cond:
            self.seq += 1
            self.msgs.append((self.seq, msg))
            self.cond.notify_all()


def rec_dir() -> Path:
    try:
        from emelab import settings
        return Path(settings.config_dir()) / "cw"
    except Exception:
        return Path.home() / "EMELab" / "cw"


def apply_from_page(q: dict) -> str | None:
    if "stop" in q or "macro" in q or "send" in q:               # keyer (phase 2): only from a key of the page
        from emelab import cw_keyer
        k = cw_keyer.keyer()
        if "stop" in q:
            return k.stop()
        if "macro" in q:
            return k.macro(int(q["macro"]), q.get("shift") == "1")
        return k.queue(q["send"], q["send"][:20])
    eng = _ENGINE
    if not eng:
        return "no engine"
    if "target" in q:
        eng.configure(target=float(q["target"]), track=False)
    if "track" in q:
        eng.configure(track=q["track"] == "1")
    if "clear" in q:
        eng.clear()
    if "rec" in q:
        p = eng.record(rec_dir())
        return str(p) if p else "no audio"
    return None


def server() -> LiveServer:
    global _SERVER
    with _lock:
        if _SERVER is None:
            _SERVER = LiveServer()
        return _SERVER


def engine() -> CwEngine | None:
    return _ENGINE


def ensure(device: int | None, channel: str = "Mono", **cfg) -> CwEngine:
    """The running engine for this audio device (started once, kept between reruns); settings applied at once."""
    global _ENGINE
    srv = server()
    with _lock:
        e = _ENGINE
        if e is not None and getattr(e.src, "device", None) == device and not e._stop.is_set():
            e.configure(**{k: v for k, v in cfg.items() if k in ("pitch", "span", "search", "track", "eme", "spread_hz")})
            return e
        if e is not None:
            e.stop()
        from emelab import q65lab
        src = q65lab.Capture(device, channel, 48000, seconds=20.0)
        _ENGINE = CwEngine(src, publish=srv.publish, **cfg).start()
        return _ENGINE


def stop():
    global _ENGINE
    with _lock:
        if _ENGINE is not None:
            _ENGINE.stop()
            _ENGINE = None


# ---------------------------------------------------------------------------------------------------------------
# the page: waterfall (time → right, frequency up), letters under the signs, text by UTC minute
CSS = """<style>
 body{margin:0;font-family:"Source Sans Pro","Source Sans 3",sans-serif;color:#e9edf5;background:transparent}
 .box{background:#0b0f1a;border-radius:10px;padding:6px 10px 4px}
 .hd{display:flex;justify-content:space-between;gap:10px;font-size:12.5px;color:#cfd6e4;margin-bottom:3px;white-space:nowrap}
 .hd input{width:70px;vertical-align:middle}
 canvas{width:100%;display:block;cursor:crosshair}
 #tx{background:#0b0f1a;border-radius:10px;padding:8px 12px;margin-top:8px;font-family:"Source Code Pro",Consolas,monospace;
     font-size:16px;line-height:1.5;overflow-y:auto}
 #tx .t{color:#7d8799;font-size:12px;margin-right:10px}#tx .g{color:#7d8799}
 .bar{display:flex;gap:8px;margin-top:6px;align-items:center;font-size:12.5px;color:#31333f;flex-wrap:wrap}
 .btn{font-size:12.5px;border:1px solid #ccc;background:#fff;border-radius:6px;padding:2px 9px;cursor:pointer;color:#31333f}
 .btn.on{background:#ff4b4b;color:#fff;border-color:#ff4b4b}
 .lg{color:#7d8799;font-size:11.5px;font-family:"Source Sans Pro",sans-serif;margin-top:4px}
 #tx .x{color:#ffae42}
 .kb{display:flex;gap:5px;margin-top:7px;flex-wrap:wrap;align-items:stretch}
 .fk{flex:1 1 0;min-width:86px;border:1px solid #d0d3da;background:#fff;border-radius:7px;padding:3px 4px;cursor:pointer;
     color:#31333f;font-size:12.5px;line-height:1.15;text-align:center}
 .fk b{display:block;font-size:11px;color:#6b6f7b;font-weight:600}
 .fk.sg{border-color:#21a366;box-shadow:0 0 0 2px #21a36655;background:#effaf3}
 .fk.sh{background:#f3f0ff}
 .fk:disabled{opacity:.45;cursor:not-allowed}
 .kr{display:flex;gap:6px;margin-top:6px;align-items:center;font-size:12.5px;color:#31333f;flex-wrap:wrap}
 .kr input[type=text]{flex:1 1 180px;font-family:"Source Code Pro",Consolas,monospace;font-size:14px;padding:3px 7px;
     border:1px solid #ccc;border-radius:6px;text-transform:uppercase}
 .stop{background:#d33f49;color:#fff;border:none;border-radius:7px;padding:4px 14px;font-weight:700;cursor:pointer}
 .pill{border-radius:10px;padding:1px 8px;font-size:12px;white-space:nowrap}
</style>"""

JS = r"""<script>
const CFG = __CFG__, T = CFG.txt, BASE = `http://127.0.0.1:${CFG.port}`;
const host = document.getElementById('cwl');
host.innerHTML = `<div class="box"><div class="hd"><span id="hl"></span>
  <span>${T.floor} <input type="range" id="fl" min="-6" max="12" step="0.5" value="2"> ${T.contrast} <input type="range" id="ct" min="6" max="30" step="1" value="16"></span>
  <span id="hr"></span></div><canvas id="wf"></canvas></div>
 <div id="tx"></div>
 <div class="bar"><button class="btn" id="trk">🎯 ${T.track}</button><button class="btn" id="rec">● Rec</button>
  <button class="btn" id="clr">✕ ${T.clear}</button><span id="msg" style="color:#6b6f7b"></span></div>
 <div id="kbox"></div>
 <div class="lg">${T.legend}</div>`;
const cv = document.getElementById('wf'), tx = document.getElementById('tx');
const WF_H = CFG.wfh, SPAN_S = 60, COLS = SPAN_S * 10;
cv.style.height = WF_H + 'px'; tx.style.height = CFG.txh + 'px';
let cols = [], last = null, lastT = 0, pend = {s: '', c: []}, chars = [], lines = [], track = CFG.track, txc = [];
const trkB = document.getElementById('trk'); trkB.classList.toggle('on', track);
trkB.onclick = () => { track = !track; trkB.classList.toggle('on', track); fetch(`${BASE}/set?track=${track ? 1 : 0}`); };
document.getElementById('clr').onclick = () => fetch(`${BASE}/set?clear=1`);
document.getElementById('rec').onclick = () => fetch(`${BASE}/set?rec=1`).then(r => r.text()).then(t => {
  document.getElementById('msg').textContent = T.saved + ' ' + t; });
function esc(s){ return s.replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }
function hl(s){ return esc(s).replace(/\b([A-Z0-9]{1,3}[0-9][A-Z0-9]{0,3}[A-Z])\b/g, m => CFG.calls.includes(m) ? `<span style="color:#7ee787;font-weight:600">${m}</span>` : m); }
function drawText(){ const atEnd = tx.scrollTop + tx.clientHeight >= tx.scrollHeight - 4;
  let h = lines.map(([m, s, x], i) => x ? `<div class="x"><span class="t">${m}</span>▶ ${esc(s)}</div>` :
    `<div><span class="t">${m}</span>${hl(s)}${i === lines.length - 1 ? `<span class="g">${esc(pend.s)}</span>` : ''}</div>`).join('');
  if (!lines.length && pend.s) h = `<div><span class="t">··:··</span><span class="g">${esc(pend.s)}</span></div>`;
  if (!lines.length && !pend.s) h = `<div class="g" style="font-size:13px">${T.empty}</div>`;
  tx.innerHTML = h; if (atEnd) tx.scrollTop = tx.scrollHeight; }
const es = new EventSource(`${BASE}/stream`);
es.onmessage = e => { const d = JSON.parse(e.data);
  if (d.k === 'col') { cols.push(d); if (cols.length > COLS) cols.shift(); last = d; lastT = Date.now(); }
  else if (d.k === 'txt') { const L = lines[lines.length - 1];
    if (L && L[0] === d.m && !L[2]) L[1] += d.s; else lines.push([d.m, d.s.trimStart()]); if (lines.length > 300) lines.shift();
    chars.push(...d.c); if (chars.length > 400) chars.splice(0, chars.length - 400); drawText(); kSuggest(); }
  else if (d.k === 'tx') { const m = new Date(d.t * 1000).toISOString().slice(11, 16), L = lines[lines.length - 1];
    if (L && L[0] === m && L[2]) L[1] += d.s; else lines.push([m, d.s, 1]); txc.push([d.s, d.t]); drawText(); }
  else if (d.k === 'key') { kState(d); }
  else if (d.k === 'dop') { kDop(d); }
  else if (d.k === 'pend') { pend = d; drawText(); }
  else if (d.k === 'hist') { lines = d.lines; drawText(); }
  else if (d.k === 'clear') { lines = []; chars = []; pend = {s: '', c: []}; drawText(); } };
es.onerror = () => { document.getElementById('hl').textContent = T.nolink; };
cv.onclick = ev => { if (!last) return; const r = cv.getBoundingClientRect(), H = r.height - 34;
  const y = ev.clientY - r.top; if (y > H) return; const n = last.v.length, f = last.f0 + (n - 1) * last.df * (1 - y / H);
  track = false; trkB.classList.remove('on'); fetch(`${BASE}/set?target=${f.toFixed(1)}`); };
// colours of the waterfall: dark blue noise → white peaks (graphics only)
function col(v){ v = Math.max(0, Math.min(1, v)); return [Math.min(255, v * v * 330), Math.min(255, v * v * 245 + v * 80), Math.min(255, 22 + v * 215)]; }
const off = document.createElement('canvas'), og = off.getContext('2d');
function draw(){ const dpr = window.devicePixelRatio || 1, r = cv.getBoundingClientRect();
  const W = Math.round(r.width * dpr), Hc = Math.round(WF_H * dpr); if (cv.width !== W || cv.height !== Hc) { cv.width = W; cv.height = Hc; }
  const g = cv.getContext('2d'), H = Hc - 34 * dpr; g.fillStyle = '#0b0f1a'; g.fillRect(0, 0, W, Hc);
  if (!last) { g.fillStyle = '#7d8799'; g.font = (13 * dpr) + 'px sans-serif'; g.fillText(T.wait, 10 * dpr, 20 * dpr); requestAnimationFrame(draw); return; }
  const n = last.v.length, tNow = last.t, fl = +document.getElementById('fl').value, ct = +document.getElementById('ct').value;
  // grid: one column per 100 ms, one row per 2 Hz; same layout only (a change of pitch/span starts a new picture)
  const same = cols.filter(c => c.v.length === n && c.f0 === last.f0);
  off.width = COLS; off.height = n; const img = og.createImageData(COLS, n), D = img.data;
  for (let i = 0; i < D.length; i += 4) { D[i] = 11; D[i + 1] = 15; D[i + 2] = 26; D[i + 3] = 255; }
  const raw = new Float32Array(COLS * n).fill(NaN);
  for (const c of same) { const x = COLS - 1 - Math.round((tNow - c.t) * 10); if (x < 0) continue;
    for (let j = 0; j < n; j++) raw[(n - 1 - j) * COLS + x] = c.v[j]; }
  for (let y = 0; y < n; y++) for (let x = 0; x < COLS; x++) { let a = 0, w = 0;         // 3×3 smoothing, graphics only
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) { const X = x + dx, Y = y + dy;
      if (X < 0 || Y < 0 || X >= COLS || Y >= n) continue; const v = raw[Y * COLS + X]; if (isNaN(v)) continue;
      const k = (dx === 0 && dy === 0) ? 2 : 1; a += v * k; w += k; }
    if (!w) continue; const [R, G, B] = col((a / w - fl) / ct), k = (y * COLS + x) * 4; D[k] = R; D[k + 1] = G; D[k + 2] = B; }
  og.putImageData(img, 0, 0); g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high'; g.drawImage(off, 0, 0, W, H);
  const Y = f => H * (1 - (f - last.f0) / ((n - 1) * last.df));
  g.setLineDash([6 * dpr, 5 * dpr]); g.lineWidth = 1.2 * dpr;
  g.strokeStyle = '#ff6b6b'; g.beginPath(); g.moveTo(0, Y(last.p)); g.lineTo(W, Y(last.p)); g.stroke();
  g.strokeStyle = '#ffd166'; g.beginPath(); for (const s of [-1, 1]) { const y = Y(last.tg + s * last.bw / 2); g.moveTo(0, y); g.lineTo(W, y); } g.stroke(); g.setLineDash([]);
  g.font = 'bold ' + (12 * dpr) + 'px sans-serif'; g.fillStyle = '#ff8a8a'; g.fillText(`pitch ${last.p} Hz`, 8 * dpr, Y(last.p) + 14 * dpr);
  g.fillStyle = '#ffd166'; g.fillText(`DeepCW ${last.tg.toFixed(0)} Hz${last.eme ? ' · EME ' + last.bw.toFixed(0) + ' Hz' : ''}`, 8 * dpr,
    Y(last.tg + last.bw / 2) > 18 * dpr ? Y(last.tg + last.bw / 2) - 5 * dpr : Y(last.tg + last.bw / 2) + 14 * dpr);
  g.font = (11 * dpr) + 'px sans-serif'; g.fillStyle = '#9aa4b5'; g.textAlign = 'right';
  const step = last.df * (n - 1) > 300 ? 100 : 40;
  for (let f = Math.ceil(last.f0 / step) * step; f <= last.f0 + (n - 1) * last.df; f += step) g.fillText(f + ' Hz', W - 4 * dpr, Y(f) + 4 * dpr);
  g.textAlign = 'left'; g.fillStyle = '#0b0f1a'; g.fillRect(0, H, W, 34 * dpr);
  g.font = 'bold ' + (15 * dpr) + 'px "Source Code Pro",Consolas,monospace';
  const X = t => W * (1 - (tNow - t) / SPAN_S);
  g.fillStyle = '#e9edf5'; for (const [c, t] of chars) { const x = X(t); if (x >= 0 && x < W) g.fillText(c, x - 4 * dpr, H + 16 * dpr); }
  g.fillStyle = '#7d8799'; for (const [c, t] of pend.c) { const x = X(t); if (x >= 0 && x < W) g.fillText(c, x - 4 * dpr, H + 16 * dpr); }
  g.font = (10.5 * dpr) + 'px sans-serif'; g.fillStyle = '#7d8799';
  for (let s = 0; s <= SPAN_S; s += 10) g.fillText(s === SPAN_S ? T.now : '−' + (SPAN_S - s) + ' s', Math.min(W - 40 * dpr, W * s / SPAN_S + 2 * dpr), H + 30 * dpr);
  const age = (Date.now() - lastT) / 1000;
  document.getElementById('hl').innerHTML = age > 2 ? `<span style="color:#ffae42">${T.stale}</span>` :
    `${T.live} · ±${Math.round((n - 1) * last.df / 2)} Hz` + (last.err ? ` · <span style="color:#ff6b6b">${esc(last.err)}</span>` : '');
  document.getElementById('hr').innerHTML = (last.snr != null ? `SNR ≈ ${last.snr.toFixed(0)} dB · ` : '') +
    (last.lvl != null ? `audio ${last.lvl.toFixed(0)} dBFS` : '');
  requestAnimationFrame(draw); }
// ---- keyer (phase 2): the macros are sent only when their key is pressed; Esc / STOP stops at once
const K = CFG.key; let shift = false, kst = {state: 'idle'}, sug = 0, dop = null;
function kSuggest(){ if (!K) return; const rx = lines.filter(l => !l[2]).slice(-2).map(l => l[1]).join(' ').toUpperCase(), w = rx.split(/\s+/);
  let i = 0; if (w.includes('73') || w.includes('TNX') || w.includes('RRR') || w.includes('RR')) i = 4; else if (w.includes('RO')) i = 3;
  else if (w.some(x => x.length >= 2 && /^O+$/.test(x))) i = 2; else if (K.call && rx.includes(K.call) && K.mycall && rx.includes(K.mycall)) i = 1;
  sug = i; kDraw(); }
function kSend(q){ fetch(`${BASE}/set?${q}`).then(r => r.text()).then(t => { if (t !== 'ok') document.getElementById('kmsg').textContent = t; }); }
function kStop(){ kSend('stop=1'); }
function kMacro(i){ kSend(`macro=${i}&shift=${shift ? 1 : 0}`); }
function kDraw(){ if (!K) return; const bank = shift ? K.shift : K.macros;
  document.getElementById('fks').innerHTML = bank.map((l, i) => `<button class="fk${shift ? ' sh' : ''}${!shift && i === sug ? ' sg' : ''}" data-i="${i}"${K.on ? '' : ' disabled'}><b>${shift ? '⇧' : ''}F${i + 1}${!shift && i === sug ? ' 💡' : ''}</b>${esc(l)}</button>`).join('');
  for (const b of document.querySelectorAll('.fk')) b.onclick = () => kMacro(+b.dataset.i); }
function kState(d){ kst = d; }
function kDop(d){ dop = d; }
function hms(s){ s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
function kTick(){ if (!K) return; const now = Date.now() / 1000, P = K.period, idx = Math.floor((now % 86400) / P), mine = (idx % 2 === 0) === K.first;
  const left = P - (now % 86400) % P; let h = mine ? `<span class="pill" style="background:#fff1e0;color:#b55a00">▶ ${T.myp} · ${hms(left)}</span>` :
    `<span class="pill" style="background:#e8f1ff;color:#1c5fb8">👂 ${T.hisp} · ${hms(left)}</span>`;
  if (kst.state === 'sending') h += ` <b style="color:#d33f49">● TX ${esc(kst.label || '')}</b>`;
  else if (kst.state === 'waiting') h += ` <b style="color:#b55a00">⏳ ${esc(kst.label || '')} · ${T.wait2} ${hms(kst.at - now)}</b>`;
  if (kst.err) h += ` <span style="color:#d33f49">${esc(kst.err)}</span>`;
  if (dop && dop.rx) h += ` · Doppler RX ${(dop.rx / 1e6).toFixed(6)} TX ${(dop.tx / 1e6).toFixed(6)} MHz` + (dop.err ? ` <span style="color:#d33f49">${esc(dop.err)}</span>` : '');
  document.getElementById('kst').innerHTML = h; }
if (K) {
  document.getElementById('kbox').innerHTML = `<div class="kb"><div id="fks" style="display:flex;gap:5px;flex:1 1 auto;flex-wrap:wrap"></div>
    <button class="fk" id="shb" style="flex:0 0 52px;min-width:52px"><b>Shift</b>⇧</button></div>
   <div class="kr"><input type="text" id="free" placeholder="${T.free}"${K.on ? '' : ' disabled'}>
    <button class="btn" id="fsend"${K.on ? '' : ' disabled'}>${T.send}</button><button class="stop" id="kstop">■ STOP (Esc)</button>
    <span id="kst"></span><span id="kmsg" style="color:#d33f49"></span></div>` + (K.on ? '' : `<div class="lg" style="color:#b55a00">${T.off}</div>`);
  document.getElementById('shb').onclick = () => { shift = !shift; kDraw(); };
  document.getElementById('kstop').onclick = kStop;
  const fr = document.getElementById('free');
  const fsend = () => { const v = fr.value.trim(); if (v) { kSend('send=' + encodeURIComponent(v)); fr.value = ''; } };
  document.getElementById('fsend').onclick = fsend;
  fr.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); fsend(); } });
  const onKey = e => { if (e.key === 'Escape') { kStop(); return; }
    const m = /^F([1-8])$/.exec(e.key); if (!m || !K.on) return; e.preventDefault(); e.stopPropagation();
    shift = e.shiftKey; kMacro(+m[1] - 1); kDraw(); };
  const onShift = e => { if (e.key === 'Shift' && (e.type === 'keydown') !== shift) { shift = e.type === 'keydown'; kDraw(); } };
  for (const d of [document, (() => { try { return window.parent.document; } catch (_) { return null; } })()]) {
    if (!d) continue; d.addEventListener('keydown', onKey, true); d.addEventListener('keydown', onShift); d.addEventListener('keyup', onShift); }
  kDraw(); setInterval(kTick, 250); kTick();
}
requestAnimationFrame(draw); drawText();
</script>"""


def html(port: int, track: bool = True, calls: list[str] | None = None, wf_h: int = 230, text_h: int = 300,
         key: dict | None = None) -> str:
    """key: the keyer bar (phase 2) = {"on", "macros", "shift" (labels), "period" (s), "first", "call", "mycall"}."""
    from emelab import i18n
    cfg = {"port": int(port), "track": bool(track), "calls": [c.upper() for c in (calls or []) if c],
           "wfh": int(wf_h), "txh": int(text_h), "key": key,
           "txt": {"floor": i18n.tr("fondo"), "contrast": i18n.tr("contrasto"), "track": i18n.tr("Insegui il segnale"),
                   "clear": i18n.tr("Pulisci"), "saved": i18n.tr("Salvato:"), "wait": i18n.tr("in attesa dell'audio…"),
                   "nolink": i18n.tr("nessun collegamento con EMELab"), "stale": i18n.tr("nessun audio da più di 2 s"),
                   "live": i18n.tr("in diretta"), "now": i18n.tr("adesso"),
                   "empty": i18n.tr("Il testo decodificato da DeepCW comparirà qui."),
                   "myp": i18n.tr("mio periodo"), "hisp": i18n.tr("suo periodo"), "wait2": i18n.tr("parte tra"),
                   "free": i18n.tr("testo libero, Invio per trasmettere"), "send": i18n.tr("Trasmetti"),
                   "off": i18n.tr("Macro bloccate: accendi «Comandi CW verso la radio» qui sopra."),
                   "legend": i18n.tr("bianco = decodificato e sicuro · grigio = DeepCW sta ancora ascoltando (≈2 s) · "
                                     "verde = nominativi · arancione = trasmesso · clic sulla cascata = decodifica quel segnale · "
                                     "fondo e contrasto cambiano solo il disegno, non la decodifica")}}
    return CSS + "<div id='cwl'></div>" + JS.replace("__CFG__", json.dumps(cfg))
