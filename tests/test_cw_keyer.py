"""⌨️ CW tab, phase 2: keyer (periods, macros, STOP), Doppler loop, CI-V/Hamlib commands. No radio: fake send."""
import json
import threading

from emelab import cw_keyer, icom, morse


class Clock:
    def __init__(self, t):
        self.t = t
        self.lock = threading.Lock()

    def __call__(self):
        return self.t

    def sleep(self, s):
        with self.lock:
            self.t += s


def _keyer(t0, **kw):
    sent, msgs, clk = [], [], Clock(t0)
    k = cw_keyer.Keyer(send=lambda key, v: (sent.append((key, v)) or (True, "ok")), publish=msgs.append,
                       clock=clk, sleep=clk.sleep)
    for a, v in kw.items():
        setattr(k, a, v)
    k.jobs = []
    k._spawn = k.jobs.append                 # run the sending thread by hand, in the test's own thread
    return k, sent, msgs, clk


def _join(k):
    for job in k.jobs:
        k._run(job)


DAY = 1_800_000_000 - 1_800_000_000 % 86400          # a UTC midnight


def test_cw_commands_for_the_ic9700():
    assert icom.cw_clean("ok1kir de iz0jny |SK| é!") == "OK1KIR DE IZ0JNY ^SK"
    assert icom.cw_bytes("A" * 40) == b"A" * 30
    assert icom.wpm_level(6) == b"\x00\x00" and icom.wpm_level(48) == b"\x02\x55"
    assert icom.SETTERS["cw_text"][0]("cq") == (0x17, None, b"CQ")
    assert icom.SETTERS["cw_stop"][0](True) == (0x17, None, b"\xff")
    assert icom.SETTERS["break_in"][1]("SEMI") == ["set_func SBKIN 1"]
    assert icom.SETTERS["tx_freq_hz"][1](144100000) == "set_split_freq 144100000"


def test_period_like_wsjtx():
    p = cw_keyer.Period(60, True)
    assert p.mine(DAY + 10) and not p.mine(DAY + 70) and p.mine(DAY + 125)
    assert p.next_mine(DAY + 70) == DAY + 120 and p.end_of_mine(DAY + 10) == DAY + 60
    q = cw_keyer.Period(150, False)
    assert not q.mine(DAY + 10) and q.mine(DAY + 160)


def test_expand_chunks_and_suggest():
    t = cw_keyer.expand("{CALL} DE {MYCALL} OOO {MYLOC}", call="OK1KIR", mycall="IZ0JNY", myloc="JN61PM")
    assert t == "OK1KIR DE IZ0JNY OOO JN61PM"
    c = cw_keyer.chunks(" ".join(["OK1KIR DE IZ0JNY"] * 5))
    assert all(len(x) <= 30 for x in c) and "".join(c).split() == ("OK1KIR DE IZ0JNY " * 5).split()
    assert cw_keyer.suggest(["IZ0JNY DE OK1KIR"], "OK1KIR", "IZ0JNY") == 1
    assert cw_keyer.suggest(["IZ0JNY DE OK1KIR OOO"]) == 2
    assert cw_keyer.suggest(["RO RO"]) == 3
    assert cw_keyer.suggest(["RRR TNX"]) == 4


def test_nothing_is_sent_with_commands_off():
    k, sent, _, _ = _keyer(DAY + 5)
    assert k.macro(0) == "comandi CW verso la radio spenti" and sent == []


def test_macro_fills_my_period_and_stops_before_the_end():
    k, sent, msgs, clk = _keyer(DAY + 5, enabled=True, wpm=20.0, repeat=True,
                                vars={"call": "OK1KIR", "mycall": "IZ0JNY"})
    assert k.macro(1) == "ok"
    _join(k)
    text = " ".join(v for key, v in sent if key == "cw_text")
    assert sent[0] == ("key_wpm", 20.0)
    assert text.split()[:4] == ["OK1KIR", "DE", "IZ0JNY", "OOO"] and text.count("OOO") >= 3
    assert clk.t <= DAY + 60 - cw_keyer.PAUSE_S + 0.5 and k.state == "idle"
    assert any(json.loads(m)["k"] == "tx" for m in msgs)


def test_macro_in_his_period_waits_for_mine():
    k, sent, _, clk = _keyer(DAY + 70, enabled=True, wpm=25.0, repeat=False)
    k.queue("RRR")
    assert k.state == "waiting" and k.start_at == DAY + 120
    _join(k)
    assert [v for key, v in sent if key == "cw_text"] == ["RRR"] and clk.t >= DAY + 120


def test_stop_sends_stop_and_cancels():
    k, sent, _, clk = _keyer(DAY + 70, enabled=True)
    k.queue("RRR")
    k.stop()
    _join(k)
    assert ("cw_stop", True) in sent and not any(key == "cw_text" for key, _ in sent) and k.state == "idle"


def test_doppler_loop_writes_and_holds_tx_while_sending():
    sent = []
    k = cw_keyer.Keyer()
    d = cw_keyer.DopplerLoop(send=lambda key, v: (sent.append((key, v)) or (True, "ok")),
                             compute=lambda: (144_100_100.4, 144_099_900.0), keyer=k, every=3600)
    d.step()
    assert sent == []                                    # switched off: nothing
    d.on = True
    k.state = "sending"
    d.step()
    assert sent == [("freq_hz", 144_100_100)]
    k.state = "idle"
    d.step()
    assert sent[-1] == ("tx_freq_hz", 144_099_900)
    d.step()
    assert len(sent) == 2                                # unchanged: not written again
    d.blocked = "WSJT-X"
    d.compute = lambda: (1.0, 2.0)
    d.step()
    assert len(sent) == 2


def test_doppler_if_through_the_transverter():
    from datetime import datetime, timezone
    me = {"lat": 41.6, "lon": 12.9, "height_m": 100}
    rx, tx = cw_keyer.doppler_if({}, me, "JO70FD", "CFOM", 10368.1e6, datetime(2026, 12, 3, 12, tzinfo=timezone.utc))
    assert 143e6 < rx < 145e6 and 143e6 < tx < 145e6
    assert abs((rx - 144.1e6) + (tx - 144.1e6)) < 2           # CFOM: ± D0/2, symmetric
    assert morse.seconds("PARIS ", 20) > 0
