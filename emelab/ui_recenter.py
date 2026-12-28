# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🎯 Centring on the Sun or the Moon from their noise (inside 🎯 Tracking), asked by Ivan IZ0JNY 10-12-2026 and 22-12-2026.

Ivan brings the dish near the Sun or the Moon; «🗺️ Mappa ±2°» makes a heat map of the noise with dish
offsets (9 × 9, 0.5° apart) and comes back; the peak is shown on the map and EMELab moves there only when Ivan
presses «Applica»; «✚ Croce» then centres finely; after every correction EMELab measures again and says whether we
are on the source. During the session EMELab watches the centred level and says when a new cross is due.
Every rotor movement is approved by Ivan: each button press approves only the moves it names."""
from __future__ import annotations

import time

import streamlit as _st

from emelab import active, i18n, recenter as rc, sdrconnect as sc
from emelab import settings as openems_local

st = i18n.wrap(_st)
S = _st.session_state
SRC = {"moon": "🌙 Luna", "sun": "☀️ Sole"}
SCALE = [[0, "#ffffff"], [0.06, "#ffffff"], [0.3, "#a5d8ff"], [0.55, "#ffd43b"], [0.78, "#f76707"], [1, "#c92a2a"]]   # white, no grey nor black
SUN_Y_DEFAULT = 12.0           # only until Ivan has measured the Sun in this tab


@_st.cache_resource(show_spinner=False)
def _jobs() -> dict:
    """Running/finished jobs and the drop watch, kept across reruns: {"job", "verify", "watch"}."""
    return {"job": None, "verify": None, "watch": rc.DropWatch()}


def _dd():
    """(function giving the present dish reading, or None when the controller is not connected)."""
    from emelab import dish
    d = dish.get()
    return (lambda: d.last if d.connected else None) if d.open else None


def _is_moving():
    from emelab import dish
    return (dish.get().last or {}).get("moving")


def _transmitting() -> bool:
    try:
        from emelab import ui
        svc = ui._wsjtx_service()
        return bool(svc and svc.status.get("transmitting"))
    except Exception:
        return False


def _hpbw(D) -> float | None:
    from emelab import analysis
    s = active.setup(D)
    try:
        return analysis.hpbw_of(s) if s and s.get("D_m") else None
    except Exception:
        return None


def _y_default(kind: str, f_ghz: float) -> float:
    m = S.get("nz_y_" + kind)
    if m and m.get("y_db"):
        return round(float(m["y_db"]), 2)
    return rc.moon_y_db(f_ghz) if kind == "moon" else SUN_Y_DEFAULT


def _radio_missing(rad) -> str:
    """What the radiometer is waiting for, in plain words."""
    if rad is None or not rad.alive:
        return "avvia prima il radiometro: SDRconnect aperto, IQ in arrivo"
    if not rad.connected:
        if rad.error:
            return "⚠️ Apri SDRconnect. Se è già aperto, accendi il server WebSocket (Preferences → Connections)."
    elif str(rad.props.get("started", "")).lower() == "false":
        return "⚠️ SDRconnect è aperto ma fermo: premi ▶ in SDRconnect."
    elif rad.iq_asks >= 2:
        return "⚠️ SDRconnect non manda i dati IQ: chiudi EMELab e SDRconnect, riapri SDRconnect, premi ▶, riapri EMELab."
    return "radiometro in avvio: aspetto i campioni da SDRconnect…"


def _why_not(get_status, rad) -> str | None:
    from emelab import dish
    if rad is None or not rad.receiving:
        return _radio_missing(rad)
    if get_status is None or not get_status():
        return "collega il Controller nella scheda 🎯 Tracking"
    if not dish.get().armed:
        return "abilita i motori nella scheda 🎯 Tracking"
    if get_status().get("tracking") is not True:
        return "la parabola non insegue: avvia il tracking"
    return None


def _run(cls, hp, y, get_status, rad, kind):
    """Ivan's press: it approves the movements of this map, mesh or cross and nothing else."""
    J = _jobs()
    J["job"], J["verify"], J["shut"] = cls(hpbw_deg=hp, get_status=get_status, y_db=y, measure=rad.between, is_moving=_is_moving,
                                           transmitting=_transmitting), None, False
    J["job"].target = kind
    J["job"].start()


def _busy(J) -> bool:
    return any(x is not None and x.state == "in corso" for x in (J["job"], J["verify"]))


def busy() -> bool:
    """True while a map, a mesh, a cross or its correction is at work: the offset is theirs."""
    return _busy(_jobs())


def showing() -> bool:
    """True while the map or the cross takes the place of the beam drawing in 🎯 Tracking."""
    J = _jobs()
    return J["job"] is not None and not J.get("shut")


def panel(D, target: str):
    """The centring box of 🎯 Tracking: map, mesh or cross on the target chosen there, then the correction."""
    with st.container(border=True, key="dish_noise"):
        if target not in SRC:
            st.markdown("**🎯 " + i18n.tr("Centra col rumore") + "**")
            st.caption("Scegli Luna o Sole come bersaglio.")
            return
        hp = _hpbw(D)
        if not hp:
            st.info("Manca il diametro della parabola nella configurazione in uso: serve per il fascio.")
            return
        _panel(D, hp, target)


@(lambda fn: _st.fragment(run_every=1.0)(fn) if hasattr(_st, "fragment") else fn)
def _panel(D, hp, kind):
    from emelab import ui_noise
    J, get_status, rad = _jobs(), _dd(), sc.current()
    job, ver, watch = J["job"], J["verify"], J["watch"]
    busy = _busy(J)
    watch.every_s = 60.0 * int(openems_local.load_settings().get("rc_every_min", 10))
    y = float(_y_default(kind, active.band_ghz(D)))
    on = rad is not None and rad.receiving
    w = rad.window(5) if on else None
    st.markdown(f"**🎯 {i18n.tr('Centra col rumore')} · {i18n.tr(SRC[kind]).split(' ')[-1]}" +
                (f" · {w['db']:.2f} dB".replace("-", "−") if w else "") + "**")
    # each line that comes and goes has a place of its own: otherwise all that follows shifts by one and the browser
    # builds the chart again (gone for half a second, its buttons over the text)
    start, buttons, notes = st.container(), st.container(), st.container()
    if not on:
        if start.button("📡 " + i18n.tr("Avvia radiometro"), key="rc_rad", width="stretch"):
            cfg = ui_noise.load_cfg()
            sc.stop(3.0)                                         # pressed again: a new connection
            rad = sc.radiometer(cfg["host"], int(cfg["port"]), sc.Params.from_dict(cfg["params"]), cfg["source"] == "demo")
            t0 = time.monotonic()                                # the answer of this press is in this page already
            while time.monotonic() - t0 < 2.5 and not (rad.receiving or rad.error):
                time.sleep(0.1)
            ui_noise.fit_to_if(D, rad)
            _st.rerun()
    else:
        ui_noise.fit_to_if(D, rad)
    why = _why_not(get_status, rad)
    b = buttons.columns(4)
    for col, name, cls, key in ((b[0], i18n.tr("Mappa"), rc.Raster, "rc_raster"), (b[1], "Mesh", rc.Mesh, "rc_mesh"),
                                (b[2], i18n.tr("Croce"), rc.Cross, "rc_cross")):
        k = "raster" if cls is rc.Raster else "mesh" if cls is rc.Mesh else "cross"
        m = rc.duration_s(k, hp, y, openems_local.load_settings().get("rc_move_s_" + k)) / 60
        if col.button(name, key=key, disabled=bool(busy or why), width="stretch", help=f"~{m:.0f} min"):
            _run(cls, hp, y, get_status, rad, kind)
            _st.rerun()
    if busy:
        b[3].button(i18n.tr("Ferma"), key="rc_stop", width="stretch", on_click=job.stop)
    else:
        b[3].button(i18n.tr("Chiudi"), key="rc_shut", width="stretch", disabled=not showing(), on_click=lambda: J.update(shut=True))
    with notes:
        watched = not busy and why is None and _watch(watch, rad, hp, y, kind)      # only on the target, tracking
    warned = bool(why and why.startswith("⚠️"))
    if warned:
        with notes:
            st.warning(why)
        why = ""
    if not showing():
        if why == "" or watched:
            return
        st.caption(why or "ogni pulsante approva solo i suoi movimenti; la correzione parte con «Applica»")
        return
    draw = _heatmap if isinstance(job, rc.Raster) else _cross_table
    said = job.state == "fatta" and job.result               # the proposal needs its place below
    short = said and (not said.get("ok") or (ver is not None and ver.state != "fatta"))
    room = (0 if on else 46) + (70 if warned else 0) + (46 if watched else 0)     # the radiometer closed after a map: its button and warning
    high = 0 if said and warned else max(150, (150 if short else 215 if said else 310) - room)
    # the place of the picture stays taken while the browser draws it again: the text below does not jump
    st.markdown(_state_line(job).replace("<", "&lt;") +
                (f"<style>.st-key-rc_map{{min-height:{high}px}}</style>" if high and _drawn(job) else ""), unsafe_allow_html=True)
    with st.container(key="rc_map"):
        if high:                                             # with the result below there is no place: back with the radiometer
            draw(job, high)
            # a click on the picture opens it large; not a dialog: that would cover the STOP
            st.button("🔍", key="rc_open", on_click=lambda: S.update(rc_big=True), help=i18n.tr("premi per ingrandire"))
    large = st.container()                               # same reason: opening it does not rebuild what is below
    if S.get("rc_big"):
        with large.container(key="rc_big"):
            c = st.columns([170, 550], gap="small")
            with c[0]:
                st.button("✕ " + i18n.tr("Chiudi"), key="rc_big_x", width="stretch", on_click=lambda: S.update(rc_big=False))
                st.markdown(_state_line(job))
            with c[1]:
                draw(job, 480, "_big")
    _note_time(job)
    if job.state == "fatta" and job.result:
        with st.container(key="rc_said"):
            _proposal(job, ver, get_status, watch, D if kind == "moon" else None)


def _drawn(job) -> bool:
    """There is something to draw already: the first point has been measured."""
    return bool(job.cells if isinstance(job, rc.Raster) else job.points)


def _note_time(job):
    if job.state != "in corso" and len(job.move_times) >= 3 and not getattr(job, "_timed", False):
        mt = sorted(job.move_times)[len(job.move_times) // 2]
        kind = "mesh" if isinstance(job, rc.Mesh) else "raster" if isinstance(job, rc.Raster) else "cross"
        openems_local.save_settings(**{"rc_move_s_" + kind: round(mt, 2)})   # measured: next durations use it
        job._timed = True


def _state_line(job) -> str:
    name = i18n.tr("Mesh stretta") if isinstance(job, rc.Mesh) else \
        i18n.tr("Mappa") if isinstance(job, rc.Raster) else i18n.tr("Croce")
    if job.state == "in corso":
        tx = " · " + i18n.tr("in pausa: stai trasmettendo") if _transmitting() else ""
        return f"⏳ **{name}** · {job.step}{tx}"
    if job.state == "errore":
        return f"❌ **{name}**: {job.error}"
    if job.state == "fermata":
        if job.halted:
            return f"⏹️ **{name}** " + i18n.tr("interrotta dallo STOP: la parabola è rimasta dov'era")
        return f"⏹️ **{name}** " + i18n.tr("fermata, parabola tornata al punto di partenza")
    return f"✅ **{name}** " + i18n.tr("fatta, parabola tornata al punto di partenza")


def _heatmap(job, height=360, big=""):
    import plotly.graph_objects as go
    vals = sorted({a for a, _ in job.grid_points()})
    if not job.cells:
        return
    ax, z = rc.smooth(job.cells, vals[1] - vals[0], rc.width_deg(job.hpbw_deg), span=max(vals))
    fig = go.Figure(go.Heatmap(x=ax, y=ax, z=z, colorscale=SCALE, zsmooth="best", colorbar=dict(title="dB", thickness=12, nticks=3 if height < 200 else 0),
                               hovertemplate="AZ %{x:+.2f}° · EL %{y:+.2f}° · %{z:.2f} dB<extra></extra>"))
    fig.add_trace(go.Scatter(x=[c["az"] for c in job.cells], y=[c["el"] for c in job.cells], mode="markers", hoverinfo="skip",
                             marker=dict(size=2.5, color="rgba(60,70,80,.45)")))      # where it was really measured
    fig.add_trace(go.Scatter(x=[0], y=[0], mode="markers", marker=dict(symbol="cross-thin", size=16, color="#22b8cf",
                                                                        line=dict(width=2, color="#22b8cf")),
                             name=i18n.tr("partenza"), hoverinfo="skip"))
    r = job.result
    if r:
        fig.add_trace(go.Scatter(x=[r["az"]], y=[r["el"]], mode="markers",
                                 marker=dict(symbol="x-thin", size=18, line=dict(width=3, color="#40c057")),
                                 name=i18n.tr("massimo"), hoverinfo="skip"))
    m = max(vals) * 1.05
    tick = 0.5 if max(vals) > 1 else round(max(vals) / 2, 3)
    mesh = isinstance(job, rc.Mesh)
    fig.update_layout(height=height, margin=dict(l=66 if mesh else 50, r=10, t=36, b=36), showlegend=False, plot_bgcolor="#fff",
                      xaxis=dict(title=i18n.tr("Offset AZ dal centro (°)" if mesh else "Offset AZ (°)"), zeroline=False,
                                 dtick=tick if height >= 360 else 2 * tick, tickangle=0,     # few labels where it is narrow
                                 range=[-m, m]),
                      yaxis=dict(title=i18n.tr("Offset EL dal centro (°)" if mesh and height >= 200 else "Offset EL (°)"), zeroline=False,
                                 dtick=2 * tick if height < 200 else tick,      # low while a correction is checked
                                 range=[-m, m]))
    if big:                                              # same scale in AZ and EL
        fig.update_layout(xaxis_constrain="domain", yaxis=dict(scaleanchor="x", constrain="domain"))
    st.plotly_chart(fig, width="stretch", key="rc_heat" + big, theme=None)


def _cross_table(job, height=360, big=""):
    """The cross as it is measured: each point in dB from the mean of the centre readings, the proposed centre."""
    import plotly.graph_objects as go
    if not job.points:
        return
    centres = [v["db"] for k, v in job.points.items() if k.startswith("C")]
    ref = sum(centres) / len(centres)
    pos = {"AZ+": (1, 0), "AZ−": (-1, 0), "EL+": (0, 1), "EL−": (0, -1)}
    xs, ys, zs = [0.0], [0.0], [0.0]
    for k, (sa, se) in pos.items():
        if k in job.points:
            xs.append(sa * rc.step_deg(job.hpbw_deg))
            ys.append(se * rc.step_deg(job.hpbw_deg))
            zs.append(job.points[k]["db"] - ref)
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers+text", text=[f"{z:+z.2f} dB" for z in zs],
                               textposition=["bottom left" if not x and not y else "middle right" if not x else "top center"
                                             for x, y in zip(xs, ys, strict=True)], hoverinfo="skip",      # never on a line or a point
                               textfont=dict(size=12 if height > 200 else 10),
                               marker=dict(size=26 if height > 200 else 16, color=zs, colorscale=SCALE, cmin=min(zs + [-0.5]), cmax=0.05,
                                           line=dict(width=1, color="#495057"))))
    r = job.result
    if r:
        c = r["d_sky"] / r["d_az"] if r.get("d_az") else 1.0
        fig.add_trace(go.Scatter(x=[r["az"] * c], y=[r["el"]], mode="markers", hoverinfo="skip",
                                 marker=dict(symbol="x-thin", size=20, line=dict(width=3, color="#40c057"))))
    m = rc.step_deg(job.hpbw_deg) * 1.6
    fig.update_layout(height=height, margin=dict(l=50, r=10, t=36, b=36), showlegend=False, plot_bgcolor="#fff",
                      xaxis=dict(title=i18n.tr("Offset AZ sul cielo (°)"), range=[-m, m], zeroline=True),
                      yaxis=dict(title=i18n.tr("Offset EL (°)"), range=[-m, m], zeroline=True))
    if big:
        fig.update_layout(xaxis_constrain="domain", yaxis=dict(scaleanchor="x", constrain="domain"))
    st.plotly_chart(fig, width="stretch", key="rc_cross_fig" + big, theme=None)


def _thermal(D, job) -> tuple[float, float] | None:
    """🌡️ AZ/EL axis correction to add after centring on the Moon noise (moon_thermal), for the band in use now."""
    from datetime import datetime, timezone
    from emelab import ui_moon_thermal as umt
    stn = D.station()
    if not stn.get("lat"):
        return None
    t = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    o = umt.offset(t.isoformat(), round(float(stn["lat"]), 4), round(float(stn["lon"]), 4),
                   round(float(stn.get("height_m") or 0.0), 0), float(active.band_ghz(D)), round(job.hpbw_deg, 4))
    return round(o["az_axis"], 3), round(o["el_axis"], 3)


def _proposal(job, ver, get_status, watch, D=None):
    r = job.result
    J = _jobs()
    if ver is not None and ver.state == "fatta":             # corrected: only how it went
        _verdict(job, ver, watch)
        return
    extra = None
    if D is not None and not (isinstance(job, rc.Raster) and not isinstance(job, rc.Mesh)):
        try:
            extra = _thermal(D, job)
        except Exception:                                    # noqa: BLE001
            extra = None
    use = False
    if extra:
        use = st.checkbox(f"🌡️ {i18n.tr('Correggi per la mappa termica')}: AZ {extra[0]:+z.3f}°, EL {extra[1]:+z.3f}°",
                          value=True, key="rc_thermal",
                          help=i18n.tr("Il massimo del rumore lunare non è il centro della Luna quando un lato è più "
                                       "caldo: dopo la correzione e la verifica sul rumore, EMELab sposta ancora di "
                                       "questo valore per puntare il centro del disco (mappa termica qui sotto)."))
    raster = isinstance(job, rc.Raster)
    c = [st.container(), st.container(), st.container()]
    txt = f"{i18n.tr('Correzione proposta')}: **AZ {r['az']:+z.3f}°**, **EL {r['el']:+z.3f}°**"
    if raster and not isinstance(job, rc.Mesh):
        txt += f" · {i18n.tr('la mappa sale di')} {r['rise_db']:.2f} dB"
    elif raster:
        pass
    else:
        txt += f" · {i18n.tr('deriva')} {r['drift_db']:+z.3f} dB"
    c[0].markdown(txt)
    if not r.get("ok"):
        c[0].warning(r.get("why") or (r.get("az_info") or {}).get("why") or (r.get("el_info") or {}).get("why"))
    busy = ver is not None and ver.state == "in corso"
    if c[1].button("✅ " + i18n.tr("Applica la correzione"), key="rc_apply", type="primary",
                   disabled=busy, help=i18n.tr("Manda la correzione alla parabola, poi misura di nuovo il rumore")):
        J["verify"] = rc.Verify(job, extra if use else None)
        J["verify"].start()
    ver = J["verify"]
    if ver is None:
        return
    if ver.state == "in corso":
        c[2].markdown("⏳ " + i18n.tr("correzione mandata, misuro di nuovo…"))
    elif ver.state == "errore":
        c[2].error(ver.error)


def _verdict(job, ver, watch):
    """After the correction: how the noise is now, in place of the proposal."""
    if not ver.verdict:
        return
    (st.success if ver.verdict["ok"] else st.warning)(ver.verdict["msg"])
    if ver.extra_done:
        st.info("🌡️ " + i18n.tr("Poi spostata della correzione termica") +
                f": AZ {ver.extra[0]:+z.3f}°, EL {ver.extra[1]:+z.3f}° " + i18n.tr("(centro del disco)"))
    raster = isinstance(job, rc.Raster)
    if ver.verdict["ok"] and raster:
        _jobs()["centred"] = True
    fine = not raster or isinstance(job, rc.Mesh)
    if ver.verdict["ok"] and fine and not getattr(ver, "_ref_set", False):
        watch.set_ref(ver.after["db"])
        watch.target = getattr(job, "target", None)
        ver._ref_set = True


def _watch(watch, rad, hp, y, kind) -> bool:
    """While receiving, compare the level with the one measured after the last good mesh or cross on this target.
    True when it wrote something."""
    if watch.ref_db is None or watch.target != kind:
        return False
    watch.drop_db = rc.drop_for_echo_loss(hp, y)
    now = time.time()
    if rad is not None and rad.alive and not _transmitting() and now - watch.fed_t >= 20:
        w = rad.window(15)
        if w:
            watch.feed(w["db"])
            watch.fed_t = now
    why = watch.due(now)
    if why:
        st.warning("🎯 " + i18n.tr("È ora di un controllo") + f" (Mesh / {i18n.tr('Croce')}): {why}")
    else:
        mins = (now - watch.ref_t) / 60
        last = watch.ref_db if watch.last_db is None else watch.last_db
        st.caption("🎯 " + rc._t("Centrato {a} min fa · livello {b} dB · nuovo controllo sotto {c} dB o dopo {d} min", a=f"{mins:.0f}",
                                 b=f"{last - watch.ref_db:+z.2f}".replace("-", "−"), c=f"−{watch.drop_db:.2f}", d=f"{watch.every_s / 60:.0f}"))
    return True
