# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The EME operating session: pop-ups and alarm toasts only while Ivan is on the air (asked by Ivan, Nov 2026).

Ivan got the ⚠️ WSJT-X pop-up (preset, Ref Spec, GPSDO, BktTimeSync…), the 🚨 DriverDish alarm and the
«🚨 Watchdog» toasts while he was doing other things in EMELab. Now they start only after «▶ Inizia sessione EME»
(🔴 Live tab or sidebar) and stop with «■ Termina sessione». Outside a session the same checks are still made and
shown quietly: one line in the sidebar and the watchdog box of the Live tab; nothing pops up.

The session is kept in settings.json (start time in UTC), so a reload of the page or a restart of EMELab does not
end it; a session forgotten on ends by itself after MAX_H hours. The per-alert «never again» choices
(wsjtx_popup_closed) and the instant «Chiudi» of dismiss.py stay as they were."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from emelab import settings as openems_local

MAX_H = 12.0
KEY = "eme_session_utc"


def _parse(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def started(sets: dict | None = None, now: datetime | None = None) -> datetime | None:
    """Start of the session in progress (UTC), or None. A session older than MAX_H hours counts as ended."""
    sets = openems_local.load_settings() if sets is None else sets
    t = _parse(sets.get(KEY)) if sets.get(KEY) else None
    now = now or datetime.now(timezone.utc)
    if t is None or now - t > timedelta(hours=MAX_H) or t - now > timedelta(minutes=5):
        return None
    return t


def active(sets: dict | None = None, now: datetime | None = None) -> bool:
    return started(sets, now) is not None


def start(now: datetime | None = None) -> datetime:
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    openems_local.save_settings(**{KEY: now.isoformat()})
    _fresh_start()
    return now


def stop():
    openems_local.save_settings(**{KEY: None})


def _fresh_start():
    """At the start every problem already present pops up once: forget the alerts closed in the previous session
    (not the «never again» ones) and the watchdog states, so the checks already red raise their toast."""
    try:
        import streamlit as _st
        S = _st.session_state
        for k in ("wj_popup_done", "wj_popup_gone", "wj_alert_keys", "ea_acked", "ea_gone", "ea_alert_keys", "wd_prev"):
            S.pop(k, None)
    except Exception:
        pass


def elapsed(t: datetime, now: datetime | None = None) -> str:
    """«1 h 05 min» / «12 min» since t."""
    m = int(max(0, ((now or datetime.now(timezone.utc)) - t).total_seconds()) // 60)
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def quiet_items(svc, sets: dict) -> list[str]:
    """What would pop up now, for the passive line outside a session (short texts, not translated)."""
    out = []
    try:
        from emelab import ui_wsjtx_panel
        out += [a["msg"] for a in ui_wsjtx_panel.alerts(svc, sets)]
    except Exception:
        pass
    try:
        import streamlit as _st
        out += [c["label"] for c in _st.session_state.get("ea_problems") or []]
    except Exception:
        pass
    return out


# ------------------------------------------------------------------ the buttons (Streamlit)
def _on_start():
    start()


def _on_stop():
    t0 = started()
    stop()
    try:                                             # 0.1.30: the report of the session just ended
        from emelab import session_report
        rid = session_report.at_stop(t0)
        if rid:
            import streamlit as _st
            _st.session_state["_session_report_new"] = rid
            _st.session_state["_session_report_toast"] = True
    except Exception:
        pass
    try:                                             # 0.1.30: automatic backup at the end of every EME session
        from emelab import backup
        backup.start_auto("fine sessione")
    except Exception:
        pass


def button(st, key: str, container=None, full_width: bool = False):
    """«▶ Inizia sessione EME» or «■ Termina sessione» (the state is read again at every run)."""
    c = container or st
    kw = {"width": "stretch"} if full_width else {}
    try:
        if active():
            return c.button("■ Termina sessione", key=key + "_stop", on_click=_on_stop,
                            help="fine dell'attività EME: gli avvisi tornano silenziosi (solo la riga nella barra laterale)", **kw)
        return c.button("▶ Inizia sessione EME", key=key + "_start", type="primary", on_click=_on_start,
                        help="da adesso EMELab apre i pop-up e gli allarmi (WSJT-X, DriverDish, GPSDO, orologio, telecamera)", **kw)
    except TypeError:                                # Streamlit without width=
        return button(st, key, container, False) if full_width else None


def sidebar(st, svc):
    """State in the sidebar: session in progress (with Termina) or alerts paused (with the count and Inizia)."""
    import html as _html

    from emelab import i18n
    sets = openems_local.load_settings()
    if st.session_state.pop("_session_report_toast", False):
        st.toast(i18n.tr("📝 Rapporto della sessione salvato: lo trovi nella scheda 📡 Log QSO"))
    t = started(sets)
    if t is not None:
        st.success(i18n.tr("🟢 Sessione EME in corso") + f" · {i18n.tr('dalle')} {t:%H:%M} UTC ({elapsed(t)})")
    else:
        items = quiet_items(svc, sets)
        msg = i18n.tr("🔕 Avvisi in pausa: nessuna sessione EME")
        if items:
            shown = " · ".join(_html.escape(i18n.tr(m)) for m in items[:4]) + (" …" if len(items) > 4 else "")
            st.markdown(f"<div style='font-size:13px;border:1px solid #d29922;border-radius:6px;padding:4px 8px'>"
                        f"{msg}<br><b>{len(items)} {i18n.tr('da controllare')}:</b> {shown}</div>",
                        unsafe_allow_html=True)
        else:
            st.caption(msg)
    button(st, "ses_sb", full_width=True)
