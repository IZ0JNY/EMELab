# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🎯 Tracking tab: EMELab drives the dish (emelab/dish.py). «Tracking» with the STOP, the dials, the
protections and the times when the Moon is inside the limits; «Encoder e assi» reads and writes the parameters of the
motor controller. Only numbers read from the controller are shown: without it the page says so."""
from __future__ import annotations

import html
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (loaded before the charts: plotly fails if another thread is still importing it)
import plotly.graph_objects as go
import streamlit as _st

from emelab import active, astro, dials, dish, ea3hmj, i18n, recenter, sunscan, ui_recenter
from emelab import dish_bus as bus
from emelab import settings as openems_local

st = i18n.wrap(_st)
T = i18n.tr
BLUE, ORANGE, GREEN, RED, GREY, GOLD = "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#8a8f98", "#b8900b"
PAGES = {"track": "🎯 Tracking", "enc": "🧭 Encoder e assi", "err": "📏 Errori e analisi"}
STEPS = (0.01, 0.1, 1.0)
DD_FOLDER = Path(r"C:\ea3hmj\DriverDish.App.NET\config\main")
DD_DRIVER, DD_APP = "DriverDish.Driver.ESP32i.dll.setting", "DriverDish.App.dll.setting"
MANUAL = "azel"

CSS = """<style>
.dcard{border:1px solid rgba(128,132,149,.35);border-radius:10px;padding:8px 14px}
.dcard h5{margin:0 0 4px 0;padding:0;font-size:.95rem}.dcard h5 span,.dgrey{font-weight:400;color:#8a8f98}
.dbar{display:flex;gap:20px;align-items:center;white-space:nowrap;overflow:hidden;height:42px;box-sizing:border-box;border-radius:10px;padding:7px 16px;font-size:.95rem;color:#1b1b1b;border:1px solid}
.dbar b{font-size:1.03rem}
.dbits{flex:1 1 0;min-width:0;display:flex;flex-wrap:wrap;gap:0 20px;height:26px;line-height:26px;overflow:hidden}.dbits>span{max-width:100%;overflow:hidden;text-overflow:ellipsis}
.dkv{display:grid;grid-template-columns:auto auto;gap:1px 12px;font-size:.9rem}
.dkv span:nth-child(2n){text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.dbig{font-size:1.7rem;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.1}
table.dtab{width:100%;border-collapse:collapse;font-size:.88rem}
table.dtab td,table.dtab th{padding:3px 6px;border-bottom:1px solid rgba(128,132,149,.2);text-align:right}
table.dtab td:first-child,table.dtab th:first-child{text-align:left}
.dprot{display:grid;grid-auto-rows:23px;font-size:.8rem;line-height:21px;white-space:nowrap}
.dprot div{display:grid;grid-template-columns:22px 1fr;border-radius:5px;padding:0 4px;margin:0 -4px}
.dprot .bad{background:#d3201c;color:#fff;font-weight:700}.dcard.alarm{border:2px solid #d3201c;padding:7px 13px}
.st-key-dish_all .dcard,.st-key-dish_err_box,.st-key-dish_pass_box,.st-key-bm_map,.st-key-dish_noise{box-sizing:border-box;overflow:hidden}
.dax{height:var(--h1);display:flex;flex-direction:column}.dax img.dial{flex:1;min-height:0;width:100%;object-fit:contain}
.dbot{height:var(--h2)}
.dpos{display:grid;grid-template-columns:1fr 1fr;border-top:1px solid rgba(128,132,149,.25);padding-top:3px}
.dpos div,.dsub div{font-size:.8rem;color:#6b7078;line-height:1.25}.dpos div:last-child,.dsub div:last-child{text-align:right}
.dpos b{display:block;font-size:2.05rem;line-height:1.1;font-variant-numeric:tabular-nums;white-space:nowrap}
.dpos i{font-style:normal;font-size:1.45rem;vertical-align:3px;margin-right:4px}
.dsub{display:grid;grid-template-columns:1fr 1fr 1fr;margin-top:3px}.dsub div:nth-child(2){text-align:center}
.dsub b{display:block;font-size:1rem;color:#31333f;font-variant-numeric:tabular-nums;white-space:nowrap}
.st-key-dish_err_box,.st-key-dish_pass_box{height:var(--h2)!important;border:1px solid rgba(128,132,149,.35);border-radius:10px;padding:8px 10px 0}
.st-key-bm_map{height:var(--hb)!important;border:1px solid rgba(128,132,149,.35);border-radius:10px;padding:8px 10px 0}
.st-key-dish_noise{padding:7px 12px!important;border-radius:10px!important;border-color:rgba(128,132,149,.35)!important}
.st-key-dish_right{height:var(--h1)!important;gap:8px!important}.st-key-dish_right>div:last-child{flex:1;min-height:0}
.st-key-dish_right>div:last-child>div,.st-key-dish_right .st-key-dish_noise{height:100%}
.st-key-dish_left{height:var(--h1)!important;justify-content:space-between;gap:0!important}
.st-key-dish_all{--h1:512px;--h2:270px;--hb:304px}
.st-key-dish_left,.st-key-dish_right{min-height:var(--h1);max-height:var(--h1);flex:none!important}
.st-key-dish_err_box,.st-key-dish_pass_box{min-height:var(--h2);max-height:var(--h2);flex:none!important}
.st-key-bm_map{min-height:var(--hb);max-height:var(--hb);flex:none!important}
.st-key-dish_left .stButton button,.st-key-dish_noise .stButton button{height:32px;min-height:32px;padding:0 .35rem;white-space:nowrap}
.st-key-dish_left [data-baseweb=select]>div,.st-key-dish_left [data-testid=stNumberInputContainer]{height:32px;min-height:32px}
.st-key-dish_left [data-testid=stButtonGroup] button{height:30px;min-height:30px}
.st-key-dish_left p{white-space:nowrap}
.st-key-dish_left [data-testid=stSelectbox] [role=group],.st-key-dish_left [data-testid=stSelectbox] input{height:32px!important;min-height:0!important}
[data-testid=stMain] [data-testid=stElementContainer][height="1px"]{overflow:hidden}
.st-key-dish_estop,.st-key-dish_estop>div,.st-key-dish_estop [data-testid=stButton]{width:100%}
.st-key-dish_left .st-key-dish_estop .stButton button{height:155px;border-radius:50%!important;width:155px!important;margin:0 auto;display:flex;border:9px solid #8d0f12!important;
 color:#fff!important;background:radial-gradient(circle at 38% 30%,#ff6a5e,#e0201b 45%,#b30f12)!important;box-shadow:0 4px 12px rgba(0,0,0,.35)}
.st-key-dish_estop button p{font-size:2.6rem!important;font-weight:900;line-height:1;white-space:nowrap;text-shadow:0 2px 2px rgba(0,0,0,.4)}
.st-key-dish_ra button[data-testid^=stNumberInputStep],.st-key-dish_dec button[data-testid^=stNumberInputStep],.st-key-dish_maz button[data-testid^=stNumberInputStep],.st-key-dish_mel button[data-testid^=stNumberInputStep]{display:none}
.st-key-dish_estop_bar button,.st-key-dish_estop_side button{background:#d3201c!important;color:#fff!important;border:none!important}
.st-key-dish_estop_bar button p,.st-key-dish_estop_side button p{font-weight:900!important}
.block-container{padding-bottom:0!important}.block-container>div>[data-testid=stVerticalBlock],.stMainBlockContainer>[data-testid=stVerticalBlock],
.st-key-page_place0,.st-key-page_place1{gap:.5rem}
.st-key-dish_all [data-testid=stVerticalBlock],.st-key-dish_all{gap:8px}.st-key-dish_all>[data-testid=stHorizontalBlock],.st-key-dish_dials [data-testid=stHorizontalBlock],.st-key-dish_charts [data-testid=stHorizontalBlock]{gap:12px}
.st-key-dish_all .st-key-dish_estop{gap:0}
.st-key-dish_all [data-testid=stHorizontalBlock]:has(>[class*=st-key-zc_]){margin-bottom:-36px;position:relative;z-index:2;gap:.3rem;pointer-events:none}
.st-key-dish_all [data-testid=stLayoutWrapper]:has(>[data-testid=stHorizontalBlock]>[class*=st-key-zc_]){margin-bottom:-8px}
.st-key-dish_all [class*=st-key-zc_]{pointer-events:auto}.st-key-dish_all [class*=st-key-zc_] button{height:28px!important;min-height:28px!important;padding:0 .4rem!important}
.st-key-dish_all .st-key-dish_dials{position:relative;gap:0}.st-key-dish_view_box{position:absolute!important;top:6px;right:calc(50% + 14px);width:auto!important;z-index:4}
.st-key-dish_view_box button{min-height:28px;height:28px;padding:0 .5rem}.st-key-dish_view_box button p{font-size:.82rem;white-space:nowrap}
.st-key-rc_map{position:relative}.st-key-rc_open{position:absolute!important;top:42px;left:0;width:100%!important;height:calc(100% - 42px)!important;z-index:3}
.st-key-rc_open *{width:100%;height:100%}.st-key-rc_open button{opacity:0;cursor:zoom-in}
.st-key-dish_right{position:relative}.st-key-dish_right :has(.st-key-rc_big){position:static!important}
.st-key-rc_big{position:absolute!important;top:0;bottom:0;right:0;left:-136.8%;width:236.8%!important;max-width:none!important;z-index:5;background:#fff;padding:14px 16px;
 box-sizing:border-box;border:1px solid rgba(128,132,149,.35);border-radius:10px;overflow:hidden}
.st-key-dish_noise button{padding:.2rem .3rem}
.st-key-dish_left:has(.st-key-dish_in) .st-key-dish_estop .stButton button{height:135px;width:135px!important}.st-key-dish_left:has(.st-key-dish_in) .st-key-dish_estop button p{font-size:2.25rem!important}
.st-key-dish_in [data-testid=stWidgetLabel]{min-height:0;margin:0}.st-key-dish_in [data-testid=stWidgetLabel] p{font-size:.75rem;line-height:1}
.st-key-dish_conn{height:42px;min-height:42px;justify-content:center}.st-key-dish_conn p{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.st-key-dish_noise [data-testid=stAlertContainer]{padding:5px 9px;min-height:0}.st-key-dish_noise [data-testid=stAlertContainer] p{font-size:.8rem;line-height:1.3}
.st-key-dish_noise [data-testid=stMarkdownContainer] p,.st-key-dish_noise [data-testid=stCaptionContainer] p{line-height:1.35}.st-key-dish_noise .st-key-rc_said p{font-size:.85rem}
.st-key-rc_big .modebar{display:none}
.st-key-dish_all [data-stale=true]{opacity:1!important;transition:none!important}
.st-key-dish_all .dcard h5{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dax.az h5{margin-right:112px}.st-key-dish_all .dax h5{display:flex;flex-wrap:wrap;gap:0 4px;flex:none;height:1.5em;line-height:1.5em}
.st-key-dish_limits [data-testid=stHorizontalBlock]{flex-wrap:nowrap}.st-key-dish_limits [data-testid=stColumn]:has(.st-key-dish_lim_ok){min-width:235px}
[data-testid=stHorizontalBlock]:has(>[data-testid=stColumn] .st-key-dish_off){flex-wrap:nowrap}[data-testid=stColumn]:has(.st-key-dish_off){min-width:145px}
/* a window narrower than the station's: the same blocks, but the ones on the right go below, each with the room its words need */
.st-key-dish_all{container:dish/inline-size;width:100%}
@container dish (max-width:1380px){
.st-key-dish_grid1>*>[data-testid=stHorizontalBlock],.st-key-dish_grid2>*>[data-testid=stHorizontalBlock]{flex-wrap:wrap;gap:12px}
.st-key-dish_grid1>*>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:nth-child(1),.st-key-dish_grid2>*>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:nth-child(1){flex:0 0 235px!important;width:235px!important;min-width:0!important}
.st-key-dish_grid1>*>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:nth-child(2),.st-key-dish_grid2>*>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:nth-child(3){flex:1 1 0!important;width:auto!important;min-width:0!important}
.st-key-dish_grid1>*>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:nth-child(3),.st-key-dish_grid2>*>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:nth-child(2){flex:0 0 100%!important;width:100%!important;min-width:0!important}
.st-key-dish_grid2>*>[data-testid=stHorizontalBlock]>[data-testid=stColumn]:nth-child(2){order:3}
.st-key-dish_right{flex-direction:row!important;align-items:stretch!important;gap:12px!important;height:auto!important;min-height:var(--hb);max-height:none}
.st-key-dish_right .st-key-dish_noise{height:auto;min-height:var(--hb)}
.st-key-dish_right>div{flex:1 1 0!important;min-width:0;width:auto!important}
.st-key-rc_big{left:247px;width:calc(100% - 247px)!important;top:calc(-12px - var(--h1));bottom:auto;height:var(--h1)!important}
}
</style>"""


def _frag(run_every):
    f = getattr(_st, "fragment", None)
    return f(run_every=run_every) if f else (lambda fn: fn)


def num(v, nd=3, sign=False) -> str:
    if v is None:
        return "—"
    s = f"{v:{'+' if sign else ''}z.{nd}f}".replace("-", "−")            # z: never «−0.000»
    return s.replace(".", ",") if i18n.get_lang() == "it" else s


def _local(t: datetime) -> datetime:
    return t.astimezone().replace(tzinfo=None)


def _say(fn, *a, done: str = "", **kw):
    """Runs a command; the reason of a refusal is shown, never hidden."""
    _st.session_state.pop("dish_no", None)             # the refusal of an earlier press is over
    try:
        r = fn(*a, **kw)
        if done:
            _st.toast(T(done))
        return r
    except dish.DishError as e:
        _st.session_state["dish_no"] = str(e)
    except (bus.BusError, OSError) as e:
        _st.session_state["dish_no"] = str(e)


def _quick_js():
    """The STOP buttons act on the press, before the click is over and without the page (dish.quick_stop)."""
    port, path = dish.quick_stop()
    try:
        _st.html(f"""<script>(()=>{{const w=window,u='http://127.0.0.1:{port}{path}';w.__dishStop=u;
if(w.__dishStopOn)return;w.__dishStopOn=1;document.addEventListener('pointerdown',e=>{{
if(e.target.closest&&e.target.closest('.st-key-dish_estop button,.st-key-dish_estop_bar button,.st-key-dish_estop_side button'))
fetch(w.__dishStop,{{method:'POST',mode:'no-cors',keepalive:true}}).catch(()=>{{}})}},true)}})()</script>""", unsafe_allow_javascript=True)
    except TypeError:                                   # older Streamlit: the button works through the page only
        pass


def _estop():
    _st.session_state.pop("dish_no", None)
    dish.get().stop("STOP")


def _hpbw(D):
    s = active.setup(D) or {}
    f, d = active.band_ghz(D), s.get("D_m")
    if not d:
        return f, None
    return f, sunscan.hpbw_deg(f, float(d), sunscan.k_from_taper(float(s.get("edge_taper_db") or 12.0)))


# ------------------------------------------------------------------ pages
def tab(D, errors_page):
    _st.html(CSS)
    p = st.segmented_control("Pagina del tracking", list(PAGES), format_func=PAGES.get, default="track", key="dish_page",
                             label_visibility="collapsed") or "track"
    if p == "err":
        errors_page(D)
        return
    d = dish.get()
    if not d.open:
        _connect_box(D, d)
    else:
        if note := _st.session_state.pop("dish_note", None):
            _st.toast(note, icon="🔌", duration="long")
        c = st.columns([8.4, 1], vertical_alignment="center")
        with c[0]:
            _frag(1)(_status_bar)(D)
        c[1].button("⏏️ Scollega", key="dish_off", width="stretch", on_click=_disconnect,
                    help="ferma la parabola se si muove, poi libera la porta")
    if p == "enc":
        _enc_page(D, d)
    else:
        with st.container(key="dish_all"):
            _track_page(D, d)
    _quick_js()


def _disconnect():
    dish.get().disconnect()


def _connect_box(D, d):
    from emelab import gpsdo
    sets = openems_local.load_settings()
    ports = sorted(p[0] for p in gpsdo.serial_ports())
    saved = sets.get("dish_port") or ""
    opts = list(dict.fromkeys(([saved] if saved else []) + ports))
    with st.container(key="dish_conn"):                    # as high as the status bar: the page below does not move
        c = st.columns([1, 1, .9, 1, 4.2], vertical_alignment="center")
        how = c[0].selectbox("Collegamento", ["serial", "tcp"], index=int(sets.get("dish_link") == "tcp"), key="dish_link", label_visibility="collapsed",
                             format_func={"serial": "USB / seriale", "tcp": "Ethernet"}.get)
        if how == "serial":
            port = c[1].selectbox("Porta COM", opts, index=0 if opts else None, key="dish_port", accept_new_options=True, label_visibility="collapsed")
            baud = c[2].number_input("Velocità", 9600, 921600, int(sets.get("dish_baud") or bus.BAUD), 9600, key="dish_baud", label_visibility="collapsed")
        else:
            port = c[1].text_input("Indirizzo del Controller", sets.get("dish_host") or "", key="dish_host", label_visibility="collapsed", placeholder="192.168.1.50")
            baud = c[2].number_input("Porta Modbus", 1, 65535, int(sets.get("dish_tcp") or bus.TCP_PORT), key="dish_tcp", label_visibility="collapsed")
        if c[3].button("🔌 Collega", type="primary", key="dish_on", width="stretch", disabled=not port):
            try:
                if how == "serial":
                    d.connect(port=str(port).strip(), baud=int(baud))
                    openems_local.save_settings(dish_port=str(port).strip(), dish_baud=int(baud), dish_link=how)
                else:
                    d.connect(host=str(port).strip(), tcp_port=int(baud))
                    openems_local.save_settings(dish_host=str(port).strip(), dish_tcp=int(baud), dish_link=how)
                _st.session_state.pop("dish_no", None)
                if d.freed:
                    _st.session_state["dish_note"] = f"{port} · {T('porta liberata, la usava')} {d.freed}"
                _st.rerun()
            except dish.DishError as e:
                _st.session_state["dish_no"] = str(e)
        no = _st.session_state.pop("dish_no", None)
        if no:
            c[4].markdown(f":red[**{T(no)}**]")
        else:
            c[4].markdown("**⚪ Controller non collegato.** Collegarsi legge soltanto: i motori restano bloccati.")


def _status_bar(D):
    d = dish.get()
    now = datetime.now(timezone.utc)
    r, m = d.last or {}, d.motion
    age = (now - r["utc"]).total_seconds() if r.get("utc") else None
    col, bits = ("#f1f3f6", "#c3c9d2"), []
    if d.applying:
        head = "🔧 " + T("APPLICO L'OFFSET")
        bits.append(T(d.applying))
    elif d.message == "offset applicato":
        col, head = ("#eaf6ec", "#bfe3c5"), "✅ " + T("OFFSET APPLICATO") + " · " + T("MOTORI BLOCCATI")
    elif d.message and not d.armed and d.message != "arrivata":
        col = ("#fdecec", "#e79a9a")
        head = "🔴 " + ("STOP" if d.message == "STOP" else T("STOP DI PROTEZIONE")) + " · " + T("MOTORI BLOCCATI")
        if d.message != "STOP":
            bits.append(f"<b>{html.escape(T(d.message))}</b>")
        else:
            bits.append(T("EMELab non invia più comandi"))
    elif not d.armed:
        head = "🔒 " + T("MOTORI BLOCCATI")
        bits.append(T("leggo soltanto"))
    elif m and m["kind"] == "track":
        col, head = ("#eaf6ec", "#bfe3c5"), "🟢 " + T("TRACKING ATTIVO")
        bits.append(T(dish.TARGETS.get(m["key"], "")))
    elif m:
        col, head = ("#e8f1fb", "#b5cfeb"), "🔵 " + T("IN MOVIMENTO")
    else:
        head = "🟡 " + T("MOTORI ABILITATI") + ", " + T("parabola ferma")
    if d.error:                                          # the warnings come first: they are never the part left out
        bits.insert(0, f"<b style='color:{RED}'>⚠️ {html.escape(T(d.error))}</b>")
    if no := _st.session_state.get("dish_no"):           # why the last command was refused
        bits.insert(0, f"<b style='color:{RED}'>⚠️ {html.escape(T(no))}</b>")
    bits.append(T("Controller") + f" <b>{html.escape(d.link)}</b> · fw {d.firmware}")
    if age is not None and not d.error:
        bits.append(T("Ultima lettura {s} s fa").format(s=num(age, 1)))
    _, hp = _hpbw(D)
    if m and m["kind"] == "track" and r.get("err_az") is not None:
        e = math.hypot(r["err_az"] * math.cos(math.radians(r["dish_el"])), r["err_el"])
        bits.append(T("Errore sul cielo") + f" <b>{num(e)}°</b>" + (" · " + T("perdita") + f" <b>{num(ea3hmj.pointing_loss_db(e, hp), 2)} dB</b>" if hp else ""))
    w = _windows_now(D, d)
    if w and w[0][0] <= now < w[0][1] and len(d.message) < 30 and not _st.session_state.get("dish_no"):      # the reason of a stop needs the place
        s = int((w[0][1] - now).total_seconds() // 60)
        bits.append(T("Fine finestra utile fra") + f" <b>{s // 60} h {s % 60:02d} min</b>")
    # what does not fit in the line (a long reason of a stop) goes away whole, never cut in the middle
    _st.html(f"<div class='dbar' style='background:{col[0]};border-color:{col[1]}'><b>{head}</b><div class='dbits'>" + "".join(f"<span>{b}</span>" for b in bits)
             + f"</div><span style='flex:none'><b>{_local(now):%H:%M:%S}</b> · {now:%H:%M} UTC</span></div>")


# ------------------------------------------------------------------ Tracking
def _radec():
    S = _st.session_state
    return (float(S.get("dish_ra") or 0.0) * 15.0, float(S.get("dish_dec") or 0.0))


def _target() -> str:
    return _st.session_state.get("dish_target") or "moon"


def _shown(d) -> str:
    """The target the charts and the table are about: the one being tracked, else the one chosen (not a step by hand)."""
    m = d.motion
    return m["key"] if m and m["kind"] == "track" else _target()


def _track_page(D, d):
    if d.open:
        _limits_box(d)
    grid = [235, 866, 330]                               # one grid for the two rows: every edge falls on the same lines
    c = st.container(key="dish_grid1").columns(grid, gap="small")
    with c[0], st.container(key="dish_left"):
        with st.container(key="dish_estop"):
            st.button("STOP", key="dish_estop_b", on_click=_estop)       # no help text: it would cover the status bar
        st.selectbox("Bersaglio", list(dish.TARGETS) + [MANUAL], key="dish_target",
                     label_visibility="collapsed", format_func=lambda k: dish.TARGETS.get(k, "✍️ AZ / EL a mano"))
        if _target() == MANUAL:
            a = st.container(key="dish_in").columns(2)
            r = d.last or {}
            a[0].number_input("AZ (°)", -360.0, 720.0, float(round(r.get("dish_az", 90.0), 2)), 0.1, key="dish_maz")
            a[1].number_input("EL (°)", -90.0, 200.0, float(round(r.get("dish_el", 45.0), 2)), 0.1, key="dish_mel")
        elif _target() == "radec":
            a = st.container(key="dish_in").columns(2)
            a[0].number_input("RA (ore)", 0.0, 24.0, 5.5755, 0.01, format="%.4f", key="dish_ra",
                              help="ascensione retta della stella in ore, dal catalogo (J2000)")
            a[1].number_input("Dec (°)", -90.0, 90.0, 22.0145, 0.1, format="%.4f", key="dish_dec",
                              help="declinazione della stella in gradi, dal catalogo (J2000)")
        _frag(1.5)(_controls)(D)
        _frag(1.5)(_jog)(D)
    with c[1], st.container(key="dish_dials"):
        _frag(1)(_dials)(D)
        _view_box()
    with c[2], st.container(key="dish_right"):
        _frag(3)(_beam)(D)
        ui_recenter.panel(D, _target())
    c = st.container(key="dish_grid2").columns(grid, gap="small")
    with c[0]:
        _frag(1)(_protection_card)(D)
    with c[1], st.container(key="dish_charts"):
        a = st.columns(2, gap="small")
        with a[0], st.container(key="dish_err_box"):
            _frag(5)(_error_chart)(D)
        with a[1], st.container(key="dish_pass_box"):
            _frag(60)(_pass_chart)(D)
    with c[2]:
        _frag(60)(_window_table)(D)


def _start(D):
    d, k = dish.get(), _target()
    _st.session_state.pop("dish_no", None)
    if k == MANUAL:
        _say(d.goto, _st.session_state.get("dish_maz"), _st.session_state.get("dish_mel"))
    else:
        _say(d.track, k, D.station() or {}, _radec() if k == "radec" else None)


def _controls(D):
    d = dish.get()
    on = bool(d.open and d.armed)
    trk = bool(d.motion)
    if not on:
        st.button("🔓 Abilita i motori", key="dish_arm", width="stretch", disabled=not d.open or bool(d.limits_problem()),
                  on_click=lambda: _say(d.arm))                      # no help text: it would cover the target box above
    else:
        st.button("🔒 Blocca i motori", key="dish_disarm", width="stretch", on_click=_estop)
    man = _target() == MANUAL
    st.button("▶ Vai alla posizione" if man else "▶ Avvia il tracking", type="primary", key="dish_go", width="stretch",
              disabled=not on or trk, on_click=_start, args=(D,))
    a = st.columns(2)
    p = {ax: (d.params[ax] or {}) for ax in ("az", "el")}
    where = lambda n: " · ".join(f"{ax.upper()} {num(p[ax].get(n), 1)}°" for ax in p)
    a[0].button("🅿️ Parcheggio", key="dish_park", width="stretch", disabled=not on or trk, on_click=lambda: _say(d.park),
                help=where("Parking"))
    a[1].button("🌬️ Vento", key="dish_stow", width="stretch", disabled=not on or trk,
                on_click=lambda: _say(d.park, "PositionStow"), help=where("PositionStow"))


def _jog(D):
    d = dish.get()
    m = d.motion
    trk = bool(m and m["kind"] == "track")
    st.markdown("**🎮 Aggiungi offset**" if trk else "**🎮 Muovi a mano**")
    step = st.segmented_control("Passo", STEPS, default=0.01 if trk else 0.1, key="dish_step_off" if trk else "dish_step", label_visibility="collapsed", width="stretch",
                                format_func=lambda v: num(v, 2 if v < 0.1 else 1 if v < 1 else 0) + "°") or (0.01 if trk else 0.1)
    off = not (d.open and d.armed) or bool(m and not trk)
    a = st.columns(4)
    for col, (lbl, ax, sg) in zip(a, (("◀", "az", -1), ("▲", "el", 1), ("▼", "el", -1), ("▶", "az", 1))):
        col.button(lbl, key="dish_j" + ax + str(sg), width="stretch", disabled=off, on_click=lambda ax=ax, sg=sg: _say(d.jog, ax, sg * step),
                   help=f"{ax.upper()} {'+' if sg > 0 else '−'}")
    some, a = any(d.off.values()), st.columns(2)
    a[0].button("Applica offset", key="dish_off_ok", width="stretch",
                disabled=not some or not d.connected or bool(m and not trk) or bool(d.applying) or ui_recenter.busy(),
                on_click=lambda: _say(d.apply_offset),
                help="lo scrive nello zero degli encoder del Controller e lo riporta a 0; la parabola resta dov'è")
    a[1].button("Azzera offset", key="dish_off0", width="stretch",
                disabled=not some or bool(m and not trk) or bool(d.applying) or ui_recenter.busy(),      # a map at work takes its own steps back at the end
                on_click=lambda: _say(d.set_offset, 0.0, 0.0))


# protection shown → words of the message of a stop that it caused
PROTECTIONS = (("Dentro i limiti AZ ed EL", "limiti"), ("Limiti anche nel Controller", "limiti nel Controller"),
               ("Controller che risponde", "non risponde"), ("Encoder senza salti", "salto"),
               ("L'encoder segue il motore", "encoder non cambia"), ("Va verso il bersaglio", "si allontana"),
               ("Nessun movimento non chiesto", "senza comando"), ("Finecorsa e stow liberi", "finecorsa|stow"),
               ("Orologio e PC regolari", "orologio|fermo|aperta"))


def protections(d) -> list[tuple[bool | None, str]]:
    """(✅ True, ❌ False, ➖ not known, text) of each protection, from the present readings and from the last stop."""
    out = []
    c = d.coils
    for i, (txt, words) in enumerate(PROTECTIONS):
        if not d.open or not d.params["az"] or (i < 2 and not d.own_limits()):      # limits still to be confirmed
            out.append((None, txt))
            continue
        ok = not (d.message and not d.armed and any(w in d.message for w in words.split("|")))
        if i == 0:
            lim = {ax: d.limits(ax) for ax in ("az", "el")}
            ok = ok and all(lim[ax] and lim[ax][0] <= d.params[ax]["Position"] <= lim[ax][1] for ax in lim)
        elif i == 1:
            ok = ok and d.limits_problem() is None
        elif i == 2:
            ok = ok and d.connected
        elif i == 7:
            ok = ok and not any(c[bus.COIL_AZ_CW_LIMIT:bus.COIL_STOW + 1])
        out.append((ok, txt))
    return out


def _target_now(D, d):
    r = d.last or {}
    if d.motion:
        return r.get("target_az"), r.get("target_el")
    k, S, stn = _target(), _st.session_state, D.station() or {}
    if k == MANUAL:
        return S.get("dish_maz"), S.get("dish_mel")
    if stn.get("lat") is None or stn.get("lon") is None:
        return None, None
    return dish.target_azel(k, datetime.now(timezone.utc), stn, _radec())


def _compass(a: float) -> str:
    n = ("N", "NE", "E", "SE", "S", "SO", "O", "NO") if i18n.get_lang() == "it" else ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return n[round(a / 45) % 8] if a % 45 == 0 else ""


def _view_up() -> float:
    """The azimuth drawn at the top of the dial: where one looks when sitting at the screen."""
    try:
        return float(openems_local.load_settings().get("dish_view_up") or 0.0) % 360
    except (TypeError, ValueError):
        return 0.0


def _view_box():
    """Turns only the drawing of the azimuth: numbers, limits, offset and commands do not know about it."""
    S, up = _st.session_state, _view_up()

    def put(v):
        S["dish_view"] = int(v) % 360
        openems_local.save_settings(dish_view_up=S["dish_view"])
    S.setdefault("dish_view", int(up))
    with st.container(key="dish_view_box"):
        with _st.popover(f"👁 {T('In alto')}: {_compass(up)} {up:.0f}°".replace(":  ", ": "), key="dish_view_menu"):
            st.markdown("**Dove guardi davanti allo schermo**")
            st.number_input("Gradi in alto nel disegno", 0, 359, step=1, key="dish_view", on_change=lambda: put(S["dish_view"]))
            c = _st.columns(3)
            c[0].button("↺ 15°", key="dish_view_l", width="stretch", on_click=lambda: put(_view_up() - 15))
            c[1].button("↻ 15°", key="dish_view_r", width="stretch", on_click=lambda: put(_view_up() + 15))
            c[2].button("N", key="dish_view_n", width="stretch", on_click=lambda: put(0))
            st.caption("Gira solo il disegno dell'azimut: numeri, limiti, offset e comandi restano quelli.")


def _dials(D):
    d = dish.get()
    r = d.last or {}
    tgt = _target_now(D, d)
    up = _view_up()
    c = st.columns(2, gap="small")                       # Ivan: side by side, the same size and the same arrangement
    k = _shown(d)
    icon = {"moon": "🌕", "sun": "☀️", "venus": "🟡"}.get(k, "")
    trk = bool(d.motion and d.motion["kind"] == "track")
    for col, ax, ttl, t in ((c[0], "az", "AZIMUT", tgt[0]), (c[1], "el", "ELEVAZIONE", tgt[1])):
        v, lim = r.get("dish_" + ax), d.limits(ax)
        off = d.off[ax] if (_target() != MANUAL and not d.motion) or trk else 0.0
        e = None if v is None or t is None else t + off - v if ax == "el" else (t + off - v + 180) % 360 - 180
        head = T(ttl) + (f" <span>· {T('limiti')} {num(lim[0], 0)}°…{num(lim[1], 0)}°"
                         + (f"</span> <span>· {T('margine')} {num(min(v - lim[0], lim[1] - v), 1)}°" if v is not None else "") + "</span>" if lim else "")
        cur = r.get("cur_" + ax)
        good = f" style='color:{GREEN}'" if trk and e is not None and abs(e) < .05 else ""
        col.html(f"<div class='dcard dax {ax}'><h5>{head}</h5>{dials.dial(v, lim, ax == 'el', _compass(270), 0.0 if ax == 'el' else up)}"
                 f"<div class='dpos'><div>{T('Parabola')}<b style='color:{BLUE}'>{num(v)}{'°' if v is not None else ''}</b></div>"
                 f"<div>{T('Bersaglio')}<b style='color:{GOLD}'><i>{icon}</i>{num(t)}{'°' if t is not None else ''}</b></div></div>"
                 f"<div class='dsub'><div>{T('Errore' if trk else 'Distanza')}<b{good}>{num(e, 3, True)}{'°' if e is not None else ''}</b></div>"
                 f"<div>Offset<b>{num(d.off[ax], 3, True)}°</b></div>"
                 f"<div>⚡ {T('Corrente')}<b>{num(cur, 2) if cur is not None else T('non disponibile')}</b></div></div></div>")


def _protection_card(D):
    p = protections(dish.get())
    bad = any(ok is False for ok, _ in p)
    _st.html(f"<div class='dcard dbot{' alarm' if bad else ''}'><h5>🛡️ {T('Protezioni')}</h5><div class='dprot'>" + "".join(
        f"<div{' class=bad' if ok is False else ''}><span>{ {True: '✅', False: '❌', None: '➖'}[ok]}</span><span>{T(x)}</span></div>" for ok, x in p)
        + "</div></div>")


def _beam(D):
    if ui_recenter.showing():                            # the map or the cross of the noise takes this place
        return
    d = dish.get()
    _, hp = _hpbw(D)
    r, k = d.last or {}, (d.motion or {}).get("key") or _target()
    stn = D.station() or {}
    fig, th = go.Figure(), np.linspace(0, 2 * np.pi, 90)
    lim = 0.5
    if hp:
        lim = max(0.45, hp * 0.75)
        for q, n, ds, col in ((hp / 2, "HPBW/2", "dash", ORANGE), (hp / 10, "HPBW/10", "solid", GREEN)):
            fig.add_scatter(x=q * np.cos(th), y=q * np.sin(th), mode="lines", line=dict(color=col, dash=ds, width=2), name=n)
    if k in ("moon", "sun") and stn.get("lat") is not None:
        s = astro.sky(datetime.now(timezone.utc), stn["lat"], stn["lon"], stn.get("height_m") or 0.0)
        q = (s.moon if k == "moon" else s.sun).diam_deg / 2
        fig.add_scatter(x=q * np.cos(th), y=q * np.sin(th), fill="toself", fillcolor="rgba(244,196,48,.25)", line=dict(color=GOLD),
                        name="Luna" if k == "moon" else "Sole")
    t = _target_now(D, d)
    if r.get("dish_az") is not None and t[0] is not None:
        off = d.off if k not in (MANUAL, "point") else {"az": 0.0, "el": 0.0}
        x = ((r["dish_az"] - off["az"] - t[0] + 180) % 360 - 180) * math.cos(math.radians(r["dish_el"]))
        y = r["dish_el"] - off["el"] - t[1]
        if max(abs(x), abs(y)) <= lim:
            fig.add_scatter(x=[x], y=[y], mode="markers", marker=dict(symbol="cross-thin", size=20, line=dict(width=3, color=BLUE)), name="Centro del fascio")
        else:
            fig.add_annotation(text=T("fascio lontano dal bersaglio") + f": {num(math.hypot(x, y), 1)}°", x=0, y=lim * .9, showarrow=False, font_color=RED)
    fig.update_layout(title=dict(text=T("Fascio e bersaglio"), font_size=15), height=290, margin=dict(l=5, r=5, t=34, b=45),
                      legend=dict(orientation="h", y=-.12, font_size=11), xaxis=dict(range=[-lim, lim], ticksuffix="°"),
                      yaxis=dict(range=[-lim, lim], scaleanchor="x", ticksuffix="°"))
    with st.container(key="bm_map"):
        st.plotly_chart(fig, width="stretch", key="dish_beam")


def _error_chart(D):
    d = dish.get()
    now = datetime.now(timezone.utc)
    _, hp = _hpbw(D)
    h = [(t, x) for t, x in list(d.history) if (now - t).total_seconds() < 600 and x.get("tracking") and x.get("err_az") is not None]
    fig = go.Figure()
    for k, n, col in (("err_az", "AZ", BLUE), ("err_el", "EL", ORANGE)):
        fig.add_scatter(x=[_local(t) for t, _ in h], y=[x[k] for _, x in h], name=n, line=dict(color=col, width=1.3))
    top = 0.1
    if hp:
        top = max(0.05, hp / 10 * 1.4)
        for y in (hp / 10, -hp / 10):
            fig.add_hline(y=y, line_dash="dot", line_color=GREEN)
        if h:
            fig.add_annotation(x=0, xref="paper", y=hp / 10, text="HPBW/10", showarrow=False, yshift=9, xanchor="left", font_size=11)
    if not h:
        fig.add_annotation(text=T("il grafico parte con il tracking"), x=.5, y=.5, xref="paper", yref="paper", showarrow=False, font_color=GREY)
        fig.update_xaxes(visible=False)
    else:
        top = max(top, min(1.0, 1.1 * max(max(abs(x["err_az"]), abs(x["err_el"])) for _, x in h[-60:])))
    fig.update_layout(title=dict(text="Errore di tracking, 10 minuti", font_size=15), height=256, margin=dict(l=5, r=5, t=34, b=5),
                      yaxis=dict(range=[-top, 1.3 * top], ticksuffix="°"),  # room at the top: the legend stays off «HPBW/10»
                      legend=dict(orientation="h", y=1.0, x=0, yanchor="top"))
    st.plotly_chart(fig, width="stretch", key="dish_err")


def _useful_limits(d) -> dict:
    """Limits for the times when a target can be followed: those in force, else (controller not connected) those confirmed."""
    own = d.own_limits() or {}
    out = {}
    for ax in ("az", "el"):
        lim = (d.limits(ax) if d.open and d.params[ax] else None) or own.get(ax)
        out[ax] = (float(lim[0]) + dish.MARGIN, float(lim[1]) - dish.MARGIN) if lim else None
    return out


@_st.cache_data(ttl=7200, max_entries=20, show_spinner=False)
def _sky_path(key, lat, lon, h, radec, start, days):
    return dish.sky_path(key, {"lat": lat, "lon": lon, "height_m": h}, start, days, radec)


@_st.cache_data(ttl=1800, max_entries=20, show_spinner=False)
def _windows(key, lat, lon, h, az, el, off, radec, start, days=7.0):
    """The path in the sky (1–2 s of work) is kept: a new offset or limit does not hold the page."""
    return dish.windows(key, {"lat": lat, "lon": lon, "height_m": h}, {"az": az, "el": el}, start, days, off, radec,
                        path=_sky_path(key, lat, lon, h, radec, start, days))


PASS_H = 18                      # no pass lasts longer: from so long before now the one going on is found from its true start


def _windows_now(D, d, days=7.0):
    k = _shown(d)
    stn, lim = D.station() or {}, _useful_limits(d)
    if k not in dish.TARGETS or stn.get("lat") is None or stn.get("lon") is None or not lim["az"] or not lim["el"]:
        return []
    now = datetime.now(timezone.utc)
    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=PASS_H)
    off = tuple(round(v, 1) for v in recenter.steady_offset())      # the steps of a map do not move the hours; 0.1° is less than a minute
    w = _windows(k, stn["lat"], stn["lon"], stn.get("height_m") or 0.0, lim["az"], lim["el"], off,
                 _radec() if k == "radec" else None, start, days + PASS_H / 24)
    return [x for x in w if x[1] > now]


def _why_no_window(D, d) -> str:
    stn = D.station() or {}
    if stn.get("lat") is None:
        return "inserisci la posizione nella scheda Stazione"
    if not d.own_limits():
        return "collega il Controller e conferma i limiti: qui compaiono gli orari utili"
    return "nessuna finestra utile nei prossimi 7 giorni"


def _useful_place(a, b, now, ts, el, taken=(), wide=5.0):
    """Start and height (°) of the «useful» label: inside the chart, clear of the line of now and of the pass curve."""
    span, gap = timedelta(hours=wide), timedelta(minutes=8)
    last = ts[-1] - span
    free = []
    for x in (a, max(now + gap, a), b - span):
        x = max(ts[0], min(x, last))
        for y in (8.0, 82.0):
            hit = (x - gap < now < x + span) + any(x <= t <= x + span and abs(e - y) < 8 for t, e in zip(ts, el))
            hit += any(abs(y - yy) < 10 and x < xx + span and xx < x + span for xx, yy in taken)
            free.append((hit, len(free), x, y))
    return min(free)[2:]


def _pass_chart(D):
    d = dish.get()
    k = _shown(d)
    k = k if k in dish.TARGETS else "moon"
    stn = D.station() or {}
    if stn.get("lat") is None:
        st.info("inserisci la posizione nella scheda Stazione")
        return
    now = datetime.now(timezone.utc)
    w = _windows_now(D, d)
    t0 = max((min(now, w[0][0]) if w else now) - timedelta(hours=1), now - timedelta(hours=10))
    ts = [t0 + timedelta(minutes=10 * i) for i in range(109)]
    el = [dish.target_azel(k, t, stn, _radec())[1] for t in ts]
    fig = go.Figure(go.Scatter(x=[_local(t) for t in ts], y=el, line=dict(color=GOLD, width=2.5), name=dish.TARGETS[k]))
    put = []
    for a, b, _ in w:
        if a < ts[-1]:
            fig.add_vrect(x0=_local(a), x1=_local(min(b, ts[-1])), fillcolor=GREEN, opacity=.13, line_width=0)
            put.append(_useful_place(a, min(b, ts[-1]), now, ts, el, put))
            fig.add_annotation(x=_local(put[-1][0]), y=put[-1][1], text=f"{T('utile')} {_local(a):%H:%M}–{_local(b):%H:%M}", showarrow=False, xanchor="left", xshift=4, font_size=12)
    fig.add_vline(x=_local(now), line_color=BLUE)
    fig.update_layout(title=dict(text="Passaggio e limiti, ora locale", font_size=15), height=256, margin=dict(l=5, r=5, t=34, b=5),
                      yaxis=dict(range=[0, 90], ticksuffix="°"), xaxis=dict(range=[_local(ts[0]), _local(ts[-1])]), showlegend=False)
    st.plotly_chart(fig, width="stretch", key="dish_pass")


def _window_table(D):
    d = dish.get()
    k = _shown(d)
    w = _windows_now(D, d)
    name = T(dish.TARGETS.get(k, "✍️ AZ / EL a mano")).split(" (")[0]
    head = f"<h5>{T('Finestra utile')} · {name} <span>· {T('ora locale')}</span></h5>"
    if not w:
        head = f"<h5>{T('Finestra utile')} · {name}</h5>"
        _st.html(f"<div class='dcard dbot'>{head}<span class='dgrey'>{T(_why_no_window(D, d)) if k in dish.TARGETS else '—'}</span></div>")
        return
    now = datetime.now(timezone.utc)
    days = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"] if i18n.get_lang() == "it" else ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    rows = ""
    for a, b, e in w[:6]:
        m = int((b - a).total_seconds() // 60)
        rows += (f"<tr{' style=background:rgba(44,160,44,.12)' if a <= now < b else ''}><td>{days[_local(a).weekday()]} {_local(a):%d/%m}</td>"
                 f"<td>{_local(a):%H:%M}</td><td>{_local(b):%H:%M}</td><td>{m // 60} h {m % 60:02d}</td><td>{e:.0f}°</td></tr>")
    _st.html(f"<div class='dcard dbot'>{head}<table class='dtab'><tr><th></th><th>{T('dalle')}</th><th>{T('alle')}</th><th>{T('durata')}</th>"
             f"<th>EL max</th></tr>{rows}</table></div>")


# ------------------------------------------------------------------ limits
def _limits_box(d, always=False):
    why = d.limits_problem()
    if not why and not always:
        return
    c0 = d.controller_limits()
    with st.container(border=True, key="dish_limits"):
        if why:
            st.info(why)
        if not c0["az"] or not c0["el"]:
            return
        raw = openems_local.load_settings().get("dish_limits") or {}

        lo, top = {"az": -360.0, "el": -90.0}, {"az": 720.0, "el": dish.EL_TOP}

        def start(ax, i):
            v = (raw.get(ax) or c0[ax])[i]
            return float(min(max(v, lo[ax]), top[ax]))
        c = st.columns([1, 1, 1, 1, 1.5, 2.6], vertical_alignment="bottom")
        v = [c[i].number_input(l, lo[ax], top[ax], start(ax, j), 1.0, key=f"dish_lim_{ax}{j}")
             for i, (l, ax, j) in enumerate((("AZ minimo (°)", "az", 0), ("AZ massimo (°)", "az", 1), ("EL minimo (°)", "el", 0), ("EL massimo (°)", "el", 1)))]
        if c[4].button("✅ Confermo questi limiti", key="dish_lim_ok", type="primary" if why else "secondary", width="stretch",
                       disabled=any(x is None for x in v)):
            _say(d.confirm_limits, (v[0], v[1]), (v[2], v[3]), done="Limiti confermati")
            _st.rerun()
        c[5].caption(T("EMELab non manda mai la parabola fuori da questi limiti. Nel Controller ci sono") +
                     f" AZ {c0['az'][0]:g}°…{c0['az'][1]:g}°, EL {c0['el'][0]:g}°…{c0['el'][1]:g}°: " + T("quando confermi, EMELab scrive i tuoi anche lì dopo aver salvato una copia."))
        if all(x is not None for x in v) and (v[0] < c0["az"][0] or v[1] > c0["az"][1] or v[2] < c0["el"][0] or v[3] > c0["el"][1]):
            st.error("Attenzione: più larghi dei limiti che ci sono ora nel Controller. Conferma solo se la parabola ci arriva senza toccare.")
        no = _st.session_state.get("dish_no")
        if no and always:
            st.error(no)


# ------------------------------------------------------------------ Encoder e assi
def _enc_page(D, d):
    if not d.open or not d.params["az"]:
        st.info("Collega il Controller: qui compaiono i parametri letti da lui.")
        _import_box(d)
        return
    c = st.columns([1, 1, 1.3, 1.3, 1.6], vertical_alignment="bottom")
    if c[0].button("🔄 Rileggi tutto", key="dish_reread", width="stretch"):
        for k in [k for k in _st.session_state if str(k).startswith("dishp_")]:
            del _st.session_state[k]
        _st.rerun()
    if c[1].button("💾 Salva una copia", key="dish_copy", width="stretch"):
        p = _say(d.save_copy)
        if p:
            _st.toast(T("Copia salvata") + ": " + Path(p).name)
    with c[2].popover("↩️ Ripristina una copia", width="stretch"):
        _restore_box(d)
    with c[3].popover("📥 Importa da DriverDish", width="stretch"):
        _import_box(d)
    with c[4].container(key="dish_estop_bar"):
        st.button("⛔ STOP", key="dish_estop_b2", on_click=_estop, width="stretch")
    no = _st.session_state.get("dish_no")
    if no:
        st.error(no)
    done = _st.session_state.pop("dish_done", None)
    if done:
        st.success(done)
    cols = st.columns(2, gap="medium")
    for col, ax in zip(cols, ("az", "el")):
        with col.container(border=True):
            _axis_form(D, d, ax)
    _limits_box(d, always=True)


def formula(p: dict) -> str:
    t, b = p["EncoderType"], p["EncoderBits"]
    return {1: f"360° − conteggio × 360° / 2^{b} + offset", 2: "conteggio / 1000 + offset", 104: "conteggio / 1000 + offset",
            105: "conteggio / 1000 + offset"}.get(t, "")


def _live_reading(ax):
    d = dish.get()
    p = d.params[ax]
    if not p:
        return
    _st.html(f"<div class='dcard'><h5>{T('Lettura dal vivo')}</h5><div class='dkv'><span>{T('Conteggio')}</span><span>{p['ReadEncoder']}</span>"
             f"<span>{T('Angolo del sensore')}</span><span>{num(p['Position'] - p['OffSet'])}°</span><span>Offset</span><span>{num(p['OffSet'])}°</span></div>"
             f"<div class='dbig' style='color:{BLUE};margin-top:4px'>{num(p['Position'])}°</div><div style='font-size:.78rem;color:{GREY}'>{T(formula(p))}</div></div>")


def _num(box, label, ax, name, p, new, step=None, fmt=None, key=None, **kw):
    f = bus.ALL_REGS[name][1] == "f"
    v = round(float(p[name]), 4) if f else int(p[name])
    x = box.number_input(label, value=v, step=step or (0.1 if f else 1), format=fmt or ("%.3f" if f else "%d"), key=key or f"dishp_{ax}_{name}", **kw)
    if abs(x - v) > (5e-5 if f else 0):
        new[name] = x


def _axis_form(D, d, ax):
    p, new = d.params[ax], {}
    types = dish.AZ_TYPES if ax == "az" else dish.EL_TYPES
    st.markdown("##### " + T("AZIMUT" if ax == "az" else "ELEVAZIONE"))
    c = st.columns([1.25, 1])
    with c[0]:
        opts = list(types) if p["EncoderType"] in types else [p["EncoderType"], *types]
        typ = st.selectbox("**1 · Tipo di encoder**", opts, index=opts.index(p["EncoderType"]), format_func=lambda k: types.get(k, str(k)), key=f"dishp_{ax}_type")
        if typ != p["EncoderType"]:
            new["EncoderType"] = typ
        b = st.columns(3)
        _num(b[0], "Bit", ax, "EncoderBits", p, new)
        _num(b[1], "Moltiplicatore", ax, "EncoderMulti", p, new)
        _num(b[2], "Giri", ax, "Turn", p, new)
        if d.has_custom and typ in (5, 109):
            b = st.columns(5)
            for q, (l, n) in zip(b, (("Registro encoder", "EncoderRegister"), ("Formato", "EncoderFormat"), ("Sottrai", "EncoderSubtract"), ("Moltiplica", "EncoderMul"), ("Dividi", "EncoderDiv"))):
                _num(q, l, ax, n, p, new)
    with c[1]:
        _frag(1)(_live_reading)(ax)
    st.markdown("**2 · Taratura dello zero**")
    c = st.columns([1.1, 1, 1.5], vertical_alignment="bottom")
    ref = c[0].selectbox("Riferimento", ["none", "sun", "moon", "hand"], key=f"dishp_{ax}_ref",
                         format_func={"none": "Lascia com'è", "sun": "☀️ Sole", "moon": "🌕 Luna", "hand": "📐 Angolo misurato"}.get,
                         help="Sole o Luna: porta prima la parabola sul massimo del rumore, poi scegli il riferimento")
    stn = D.station() or {}
    if ref != "none":
        true = None
        if ref == "hand":
            true = c[1].number_input("Angolo vero (°)", value=round(p["Position"], 3), step=0.01, format="%.3f", key=f"dishp_{ax}_true")
        elif stn.get("lat") is None:
            c[1].caption("inserisci la posizione nella scheda Stazione")
        else:
            true = dish.target_azel(ref, datetime.now(timezone.utc), stn)[0 if ax == "az" else 1]
            c[1].metric("Angolo vero (°)", num(true))
        if true is not None:
            z = dish.new_zero(p["OffSet"], p["Position"], true)
            ch = z - p["OffSet"]
            if abs(ch) > 5e-4:
                new["OffSet"] = round(z, 4)
            c[2].html(f"<div class='dcard' style='background:rgba(255,170,40,.12)'>Offset {num(p['OffSet'])}° → <b>{num(z)}°</b><br>"
                      f"<span style='font-size:.82rem'>{T('la lettura cambia di')} {num(ch, 3, True)}°</span></div>")
            if abs(ch) > 2:
                st.error("Cambio grande: con lo zero si spostano anche i limiti. Controlla dove si ferma davvero la parabola.")
            if d.off[ax] and ref != "hand":
                st.caption("Dopo la taratura azzera l'offset di EMELab nella pagina Tracking: altrimenti si somma.")
    else:
        _num(c[1], "Offset (°)", ax, "OffSet", p, new, 0.01)
    st.markdown("**3 · Limiti, sosta e velocità**")
    c = st.columns(4)
    for q, (l, n) in zip(c, (("Limite min (°)", "PositionMin"), ("Limite max (°)", "PositionMax"), ("Parcheggio (°)", "Parking"), ("Vento (°)", "PositionStow"))):
        _num(q, l, ax, n, p, new, 1.0, "%.2f", help="−1 = nessun movimento" if n == "PositionStow" else None)
    c = st.columns(4)
    for q, (l, n, s) in zip(c, (("Precisione (°)", "Precision", 0.001), ("Rallenta a (°)", "FastSpeed", 0.1), ("PWM lento", "PWMlowSpeed", 100), ("PWM veloce", "PWMHighSpeed", 100))):
        _num(q, l, ax, n, p, new, s)
    with st.expander("Altri parametri"):
        c = st.columns(3)
        for q, (l, n) in zip(c, (("Ritardo impulsi", "PulseDelay"), ("Tempo massimo (s)", "TimeOutSec"), ("Decimali", "DecimalLen"))):
            _num(q, l, ax, n, p, new)
        if d.has_track:
            st.caption("Inseguimento continuo (firmware 6)")
            names = [n for n in bus.TRACK_REGS if bus.TRACK_REGS[n][2]]
            c = st.columns(4)
            for i, n in enumerate(names):
                _num(c[i % 4], n, ax, n, p, new, 0.01)
    c = st.columns([1.7, 1], vertical_alignment="center")
    if new:
        c[0].markdown(f"**{len(new)}** " + T("modifiche da scrivere") + ": " + ", ".join(f"{k} {p[k]:g} → {v:g}" for k, v in new.items()))
    else:
        c[0].caption("Nessuna modifica. EMELab salva una copia, scrive, rilegge e confronta; poi i motori restano bloccati.")
    if c[1].button("✍️ Scrivi nel Controller", key=f"dish_write_{ax}", type="primary", width="stretch", disabled=not new or bool(d.motion)):
        _st.session_state.pop("dish_no", None)
        r = _say(d.write_params, ax, new)
        if r:
            _after_write(r)


def _after_write(r):
    S = _st.session_state
    if r["bad"]:
        S["dish_no"] = T("il Controller non ha accettato") + ": " + ", ".join(r["bad"])
    else:
        S["dish_done"] = T("Scritto e riletto: tutto uguale. Copia dei valori di prima") + ": " + Path(r["copy"]).name
    for k in [k for k in S if str(k).startswith("dishp_")]:
        del S[k]
    _st.rerun()


def _restore_box(d):
    files = sorted((openems_local.config_dir() / "dish").glob("controller-*.json"), reverse=True)
    if not files:
        st.caption("Nessuna copia salvata.")
        return
    f = st.selectbox("Copia", files, format_func=lambda p: p.stem.replace("controller-", ""), key="dish_restore")
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
        diff = {ax: {k: v for k, v in old[ax].items() if k in d.params[ax] and bus.ALL_REGS[k][2] and abs(float(v) - float(d.params[ax][k])) > 1e-4}
                for ax in ("az", "el")}
    except (OSError, ValueError, KeyError, TypeError):
        st.error("Copia illeggibile.")
        return
    for ax in diff:
        for k, v in diff[ax].items():
            st.markdown(f"{ax.upper()} · {k}: {d.params[ax][k]:g} → **{v:g}**")
    if not any(diff.values()):
        st.caption("Uguale a quello che c'è nel Controller.")
    elif st.button("↩️ Scrivi questi valori", key="dish_restore_go", type="primary"):
        r = None
        for ax in diff:
            if diff[ax]:
                r = _say(d.write_params, ax, diff[ax])
                if not r:
                    return
        _after_write(r)


def _import_box(d):
    st.caption("Prende da DriverDish porta, velocità e offset di puntamento. Encoder e limiti sono già nel Controller.")
    texts = {}
    for n in (DD_DRIVER, DD_APP):
        try:
            texts[n] = (DD_FOLDER / n).read_text(encoding="utf-8-sig")
        except (OSError, ValueError):
            pass
    if not texts:
        for f in st.file_uploader("File .setting della cartella config\\main di DriverDish", type=["setting", "xml"], accept_multiple_files=True, key="dish_imp_f") or []:
            texts[DD_DRIVER if "ESP32" in f.name else DD_APP] = f.getvalue().decode("utf-8-sig", "replace")
    if not texts:
        return
    try:
        c = dish.driverdish_config(texts.get(DD_APP, ""), texts.get(DD_DRIVER, ""))
    except (dish.DishError, ValueError):
        st.error("file di DriverDish non riconosciuto")
        return
    st.markdown(f"**{c.get('port', '—')}** · {c.get('baud', '—')} · offset AZ {num(c.get('off_az', 0.0), 3, True)}° · EL {num(c.get('off_el', 0.0), 3, True)}°")
    if st.button("Usa questi valori", key="dish_imp_go", type="primary", disabled=bool(d.motion)):
        if c.get("port"):
            openems_local.save_settings(dish_port=c["port"], dish_baud=int(c.get("baud") or bus.BAUD))
        _say(d.set_offset, c.get("off_az", 0.0), c.get("off_el", 0.0), done="Valori importati")
        _st.rerun()


# ------------------------------------------------------------------ on every page
def sidebar_stop():
    """The STOP stays at hand in the other tabs too, while the motors are enabled."""
    d = dish._one
    if d is None or not d.open or not (d.armed or d.applying):     # Apply offset locks them for a moment, then goes on
        return
    _st.html(CSS)
    with st.container(key="dish_estop_side"):
        st.button("⛔ STOP", key="dish_estop_b3", on_click=_estop, width="stretch")
    _quick_js()
