# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""🎯 Centring on the Sun or the Moon from their noise (inside ☀️ Sun/Moon Noise), asked by Ivan IZ0JNY 10-12-2026.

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


def _why_not(get_status, rad) -> str | None:
    from emelab import dish
    if rad is None or not rad.alive or not rad.frames:
        return "avvia prima il radiometro: SDRconnect aperto, IQ in arrivo"
    if get_status is None or not get_status():
        return "collega il Controller nella scheda 🎯 Tracking"
    if not dish.get().armed:
        return "abilita i motori nella scheda 🎯 Tracking"
    if get_status().get("tracking") is not True:
        return "la parabola non insegue: avvia il tracking"
    return None


def _run(cls, hp, y, get_status, rad):
    """Ivan's press: it approves the movements of this map, mesh or cross and nothing else."""
    J = _jobs()
    J["job"], J["verify"], J["shut"] = cls(hpbw_deg=hp, get_status=get_status, y_db=y, measure=rad.between, is_moving=_is_moving,
                                           transmitting=_transmitting), None, False
    J["job"].start()


def _busy(J) -> bool:
    return any(x is not None and x.state == "in corso" for x in (J["job"], J["verify"]))


def showing() -> bool:
    """True while the map or the cross takes the place of the beam drawing in 🎯 Tracking."""
    J = _jobs()
    return J["job"] is not None and not J.get("shut")


def panel(D, target: str):
    """The same centring, compact, in 🎯 Tracking."""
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
    y = float(_y_default(kind, active.band_ghz(D)))
    on = rad is not None and rad.alive and rad.frames > 0
    c = st.columns([1.9, 1], vertical_alignment="center")
    c[0].markdown(f"**🎯 {i18n.tr('Centra col rumore')} · {i18n.tr(SRC[kind]).split(' ')[-1]}**")
    if not on:
        if c[1].button("📡 " + i18n.tr("Avvia radiometro"), key="rc_rad", width="stretch"):
            cfg = ui_noise.load_cfg()
            sc.radiometer(cfg["host"], int(cfg["port"]), sc.Params.from_dict(cfg["params"]), cfg["source"] == "demo")
    else:
        w = rad.window(5)
        c[1].markdown(f"**{w['db']:.2f} dB**".replace("-", "−") if w else "")
    why = _why_not(get_status, rad)
    b = st.columns(4)
    for col, name, cls, key in ((b[0], i18n.tr("Mappa"), rc.Raster, "rc_raster"), (b[1], "Mesh", rc.Mesh, "rc_mesh"),
                                (b[2], i18n.tr("Croce"), rc.Cross, "rc_cross")):
        k = "raster" if cls is rc.Raster else "mesh" if cls is rc.Mesh else "cross"
        m = rc.duration_s(k, hp, y, openems_local.load_settings().get("rc_move_s_" + k)) / 60
        if col.button(name, key=key, disabled=bool(busy or why), width="stretch", help=f"~{m:.0f} min"):
            _run(cls, hp, y, get_status, rad)
            _st.rerun()
    if busy:
        b[3].button(i18n.tr("Ferma"), key="rc_stop", width="stretch", on_click=job.stop)
    else:
        b[3].button(i18n.tr("Chiudi"), key="rc_shut", width="stretch", disabled=not showing(), on_click=lambda: J.update(shut=True))
    _watch(watch, rad, hp, y, busy)
    if not showing():
        st.caption(why or "ogni pulsante approva solo i suoi movimenti; la correzione parte con «Applica»")
        return
    st.markdown(_state_line(job))
    draw = _heatmap if isinstance(job, rc.Raster) else _cross_table
    with st.container(key="rc_map"):
        draw(job, 310)
        # a click on the picture opens it large; not a dialog: that would cover the STOP
        st.button("🔍", key="rc_open", on_click=lambda: S.update(rc_big=True), help=i18n.tr("clic: ingrandisci"))
    if S.get("rc_big"):
        with st.container(key="rc_big"):
            c = st.columns([5, 1], vertical_alignment="center")
            c[0].markdown(_state_line(job))
            c[1].button("✕ " + i18n.tr("Chiudi"), key="rc_big_x", width="stretch", on_click=lambda: S.update(rc_big=False))
            draw(job, 740, "_big")
    _note_time(job)
    if job.state == "fatta" and job.result:
        _proposal(job, ver, get_status, watch, D if kind == "moon" else None)


def box(D, kind: str | None = None):
    """kind: "sun" or "moon" chosen by the ☀️/🌙/⛰️ selector of the tab (None: a radio here)."""
    hp = _hpbw(D)
    f_ghz = active.band_ghz(D)
    with st.container(border=True):
        st.markdown("#### 🎯 " + i18n.tr("Centra Sole e Luna col rumore"))
        if not hp:
            st.info("Manca il diametro della parabola nella configurazione in uso: serve per il fascio.")
            return
        c = st.columns([1.3, 1.1, 1.0, 2.6])
        if kind not in SRC:
            kind = c[0].radio("Sorgente", list(SRC), format_func=lambda k: i18n.tr(SRC[k]), horizontal=True, key="rc_kind")
        else:
            c[0].markdown(f"**{i18n.tr('Sorgente')}**<br>{i18n.tr(SRC[kind])}", unsafe_allow_html=True)
        y = c[1].number_input("Rumore della sorgente (dB)", 0.2, 30.0, _y_default(kind, f_ghz), 0.1, key=f"rc_y_{kind}",
                              help="Y misurato con la parabola sulla sorgente: serve a leggere la croce. Si aggiorna "
                                   "da solo dopo una misura qui sopra.")
        d = rc.step_deg(hp)
        cc = c[2].columns(2)
        cc[0].metric(i18n.tr("Passo della croce"), f"±{d:.3f}°")
        every = int(openems_local.load_settings().get("rc_every_min", 10))
        new = cc[1].selectbox("Controllo ogni", [5, 10], index=[5, 10].index(every) if every in (5, 10) else 1,
                              format_func=lambda m: f"{m} min", key="rc_every")
        if new != every:
            openems_local.save_settings(rc_every_min=int(new))
        _jobs()["watch"].every_s = 60.0 * int(new)
        c[3].caption(i18n.tr("Avvicinati alla sorgente nella scheda 🎯 Tracking. 🗺️ fa una mappa ±2° AZ/EL degli "
                             "offset, ✚ una croce fine; ogni pulsante approva solo i movimenti che fa, e torna sempre "
                             "al punto di partenza. La correzione parte solo con «Applica»."))
        sets = openems_local.load_settings()
        dur = {k: rc.duration_s(k, hp, float(y), sets.get("rc_move_s_" + k)) / 60 for k in ("raster", "mesh", "cross")}
        timed = all(sets.get("rc_move_s_" + k) for k in ("raster", "mesh", "cross"))
        st.caption(f"⏱️ {i18n.tr('Durata stimata')}: 🗺️ ~{dur['raster']:.0f} min · ▦ ~{dur['mesh']:.0f} min · "
                   f"✚ ~{dur['cross']:.1f} min"
                   + ("" if timed else f" · {i18n.tr('rotore a 0,4°/s stimato: dopo il primo giro uso i tempi misurati')}"))
        _live(D, hp, kind, float(y))


@(lambda fn: _st.fragment(run_every=1.0)(fn) if hasattr(_st, "fragment") else fn)
def _live(D, hp, kind, y):
    J = _jobs()
    get_status = _dd()
    rad = sc.current()
    job, ver, watch = J["job"], J["verify"], J["watch"]
    busy = (job and job.state == "in corso") or (ver and ver.state == "in corso")
    why = _why_not(get_status, rad)
    _watch(watch, rad, hp, y, busy)

    # the ±2° map is for the first centring only; once on the source (map applied and checked, or a good cross)
    # the small cross is the normal tool (Ivan, 10/12)
    centred = watch.ref_db is not None or bool(J.get("centred"))
    b = st.columns([1.1, 1.1, 1.0, 0.8, 3.2])
    if b[0].button("🗺️ " + i18n.tr("Mappa ±2°"), key="rc_raster", disabled=bool(busy or why), width="stretch",
                   type="secondary" if centred else "primary",
                   help=i18n.tr("9 × 9 punti a 0,5° con gli offset (fino a ±2° solo durante la mappa)")):
        _run(rc.Raster, hp, y, get_status, rad)
    if b[1].button("▦ " + i18n.tr("Mesh stretta"), key="rc_mesh", disabled=bool(busy or why), width="stretch",
                   type="primary" if centred else "secondary",
                   help=i18n.tr("5 × 5 punti attorno al centro, entro ±0,5° di offset: per i controlli ogni 5–10 minuti")):
        _run(rc.Mesh, hp, y, get_status, rad)
    if b[2].button("✚ " + i18n.tr("Croce"), key="rc_cross", disabled=bool(busy or why), width="stretch"):
        _run(rc.Cross, hp, y, get_status, rad)
    if b[3].button("⏹️ " + i18n.tr("Ferma"), key="rc_stop", disabled=not busy, width="stretch"):
        if job:
            job.stop()
    if why and not busy:
        b[4].warning(why)
    elif job:
        b[4].markdown(_state_line(job))
    if not job:
        return
    _note_time(job)
    left, right = st.columns([1.0, 1.6])
    with left:
        if isinstance(job, rc.Raster):
            _heatmap(job)
        else:
            _cross_table(job)
    if job.state == "fatta" and job.result:
        with right:
            _proposal(job, ver, get_status, watch, D if kind == "moon" else None)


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
    fig = go.Figure(go.Heatmap(x=ax, y=ax, z=z, colorscale=SCALE, zsmooth="best", colorbar=dict(title="dB", thickness=12),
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
    fig.update_layout(height=height, margin=dict(l=50, r=10, t=40, b=40), showlegend=False, plot_bgcolor="#fff",
                      xaxis=dict(title=i18n.tr("Offset AZ dal centro (°)" if mesh else "Offset AZ (°)"), dtick=tick, zeroline=False,
                                 range=[-m, m]),
                      yaxis=dict(title=i18n.tr("Offset EL dal centro (°)" if mesh else "Offset EL (°)"), dtick=tick, zeroline=False,
                                 range=[-m, m]))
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
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers+text", text=[f"{z:+.2f} dB" for z in zs],
                               textposition="top center", hoverinfo="skip",
                               marker=dict(size=26, color=zs, colorscale=SCALE, cmin=min(zs + [-0.5]), cmax=0.05,
                                           line=dict(width=1, color="#495057"))))
    r = job.result
    if r:
        c = r["d_sky"] / r["d_az"] if r.get("d_az") else 1.0
        fig.add_trace(go.Scatter(x=[r["az"] * c], y=[r["el"]], mode="markers", hoverinfo="skip",
                                 marker=dict(symbol="x-thin", size=20, line=dict(width=3, color="#40c057"))))
    m = rc.step_deg(job.hpbw_deg) * 1.6
    fig.update_layout(height=height, margin=dict(l=50, r=10, t=40, b=40), showlegend=False, plot_bgcolor="#fff",
                      xaxis=dict(title=i18n.tr("Offset AZ sul cielo (°)"), range=[-m, m], zeroline=True),
                      yaxis=dict(title=i18n.tr("Offset EL (°)"), range=[-m, m], zeroline=True))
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
    extra = None
    if D is not None and not (isinstance(job, rc.Raster) and not isinstance(job, rc.Mesh)):
        try:
            extra = _thermal(D, job)
        except Exception:                                    # noqa: BLE001
            extra = None
    use = False
    if extra:
        use = st.checkbox(f"🌡️ {i18n.tr('Correggi per la mappa termica')}: AZ {extra[0]:+.3f}°, EL {extra[1]:+.3f}°",
                          value=True, key="rc_thermal",
                          help=i18n.tr("Il massimo del rumore lunare non è il centro della Luna quando un lato è più "
                                       "caldo: dopo la correzione e la verifica sul rumore, EMELab sposta ancora di "
                                       "questo valore per puntare il centro del disco (mappa termica qui sotto)."))
    raster = isinstance(job, rc.Raster)
    c = [st.container(), st.container(), st.container()]
    txt = f"{i18n.tr('Correzione proposta')}: **AZ {r['az']:+.3f}°**, **EL {r['el']:+.3f}°**"
    if raster and not isinstance(job, rc.Mesh):
        txt += f" · {i18n.tr('la mappa sale di')} {r['rise_db']:.2f} dB"
    elif raster:
        pass
    else:
        txt += f" · {i18n.tr('deriva')} {r['drift_db']:+.3f} dB"
    txt += " · " + i18n.tr("la correzione parte solo se premi qui sotto")
    c[0].markdown(txt)
    if not r.get("ok"):
        c[0].warning(r.get("why") or (r.get("az_info") or {}).get("why") or (r.get("el_info") or {}).get("why"))
    busy = ver is not None and ver.state == "in corso"
    if c[1].button("✅ " + i18n.tr("Applica la correzione"), key="rc_apply", type="primary",
                   disabled=busy or (ver is not None and ver.state == "fatta"), help=i18n.tr("Manda la correzione alla parabola, poi misura di nuovo il rumore")):
        J["verify"] = rc.Verify(job, extra if use else None)
        J["verify"].start()
    ver = J["verify"]
    if ver is None:
        return
    if ver.state == "in corso":
        c[2].markdown("⏳ " + i18n.tr("correzione mandata, misuro di nuovo…"))
    elif ver.state == "errore":
        c[2].error(ver.error)
    elif ver.verdict:
        (c[2].success if ver.verdict["ok"] else c[2].warning)(ver.verdict["msg"])
        if ver.extra_done:
            c[2].info("🌡️ " + i18n.tr("Poi spostata della correzione termica") +
                      f": AZ {ver.extra[0]:+.3f}°, EL {ver.extra[1]:+.3f}° " + i18n.tr("(centro del disco)"))
        if ver.verdict["ok"] and raster:
            J["centred"] = True
        fine = not raster or isinstance(job, rc.Mesh)
        if ver.verdict["ok"] and fine and watch.ref_t != getattr(ver, "_ref_set", None):
            watch.set_ref(ver.after["db"])
            ver._ref_set = watch.ref_t


def _watch(watch, rad, hp, y, busy):
    """While receiving, compare the level with the one measured after the last good cross."""
    watch.drop_db = rc.drop_for_echo_loss(hp, y)
    now = time.time()
    if rad is not None and rad.alive and not busy and watch.ref_db is not None and not _transmitting():
        if now - S.get("rc_last_feed", 0) >= 20:
            w = rad.window(15)
            if w:
                watch.feed(w["db"])
                S["rc_last_feed"] = now
    why = watch.due(now)
    if why and watch.ref_db is not None:
        st.warning("🎯 " + i18n.tr("È ora di un controllo") + f" (▦ / ✚): {why}")
    elif watch.ref_db is not None:
        mins = (now - watch.ref_t) / 60
        st.caption(f"🎯 {i18n.tr('Centrato')} {mins:.0f} min fa · {i18n.tr('livello')} "
                   f"{(watch.last_db or watch.ref_db) - watch.ref_db:+.2f} dB · {i18n.tr('nuovo controllo sotto')} "
                   f"−{watch.drop_db:.2f} dB {i18n.tr('o dopo')} {watch.every_s / 60:.0f} min")
