# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""💾 Backup e ripristino: all EMELab data in one dated archive, in a folder of your choice (a USB stick), and back.
Shown in 🗄️ Database and, folded, in 🧭 Assistente. The work is done by emelab.backup."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import streamlit as _st

from emelab import backup as bk, i18n
from emelab import settings as openems_local

st = i18n.wrap(_st)
_COUNT_LABELS = (("qsos", "QSO"), ("measurements", "misure"), ("setups", "configurazioni"), ("stations", "stazioni EME"))


def _default_dir() -> str:
    docs = Path.home() / "Documents"
    return str((docs if docs.is_dir() else Path.home()) / "EMELab backup")


def _counts_text(c: dict) -> str:
    parts = [f"{c[k]} {i18n.tr(lab)}" for k, lab in _COUNT_LABELS if c.get(k) is not None]
    who = f"{c['callsign']} {c.get('locator') or ''}".strip() if c.get("callsign") else ""
    return (who + " · " if who else "") + ", ".join(parts)


def _when(iso: str) -> str:
    try:
        return f"{datetime.fromisoformat(iso).astimezone():%d/%m/%Y %H:%M}"
    except (TypeError, ValueError):
        return iso or "?"


def _days_since(iso: str) -> int | None:
    try:
        return (datetime.now().astimezone() - datetime.fromisoformat(iso).astimezone()).days
    except (TypeError, ValueError):
        return None


def status_text() -> str:
    """One line for the expander title: when the last backup was made (Italian: the st wrapper translates it)."""
    lb = bk.last_backup()
    au = bk.auto_settings()["last"]
    if au.get("when") and not au.get("error") and (not lb or au["when"] > lb["when"]):
        lb = au
    if not lb:
        return "nessun backup ancora"
    d = _days_since(lb["when"])
    return f"ultimo backup {_when(lb['when'])}" + (f" ({d} giorni fa)" if d and d > 1 else "")


_KEYS = ("bk", "wzbk")        # the two places the panel is drawn (🗄️ Database, 🧭 Assistente)


def _set_dir(p: str):
    ss = _st.session_state
    ss["bk_dir"] = p
    for k in _KEYS:
        ss[f"{k}_dir"] = p
    openems_local.save_settings(backup_dir=p)


def _typed_dir(key: str):
    _set_dir(_st.session_state.get(f"{key}_dir") or "")


def _pick_dir():
    p = bk.pick_folder(_st.session_state.get("bk_dir"), i18n.tr("Cartella per il backup di EMELab"))
    if p:
        _set_dir(p)
    elif p is None:
        _st.session_state["_bk_nodlg"] = True


def _pick_file():
    p = bk.pick_archive(_st.session_state.get("bk_dir"), i18n.tr("Backup di EMELab da ripristinare"))
    if p:
        _st.session_state["bk_file"] = p
        _st.session_state["_bk_select"] = p
    elif p is None:
        _st.session_state["_bk_nodlg"] = True


def _do_backup(D, include_q65: bool, key: str = "bk"):
    ss = _st.session_state
    try:
        out = bk.create(ss["bk_dir"], D.path, include_q65=include_q65)
    except Exception as e:
        ss["_bk_msg"] = ("error", i18n.tr("Backup non riuscito") + f": {e}", key)
        return
    openems_local.save_settings(backup={"when": datetime.now().astimezone().isoformat(timespec="seconds"),
                                        "path": str(out), "bytes": out.stat().st_size}, backup_dir=ss["bk_dir"])
    ss["bk_file"] = ss["_bk_select"] = str(out)
    ss["_bk_msg"] = ("success", i18n.tr("Backup fatto") + f": `{out}` ({bk.human_bytes(out.stat().st_size)})", key)


def _do_restore(D, path: str, key: str = "bk"):
    ss = _st.session_state
    keep = {"backup": openems_local.load_settings().get("backup"), "backup_dir": ss.get("bk_dir")}
    try:
        r = bk.restore(path, D.path)
    except Exception as e:
        ss["_bk_msg"] = ("error", i18n.tr("Ripristino non riuscito, i dati attuali non sono stati toccati") + f": {e}", key)
        return
    openems_local.save_settings(**{k: v for k, v in keep.items() if v})      # the restored settings are older
    try:
        _st.cache_data.clear()
    except Exception:
        pass
    for k in list(ss.keys()):          # every tab reads again the restored settings and data; the open tab stays open
        if k not in ("main_tab", "menu_tabs", "lang"):
            del ss[k]
    for k in _KEYS:
        ss[f"{k}_ok"] = False          # the confirmation is never left ticked (the browser would keep it)
        ss[f"{k}_sel"] = str(path)      # the list shows the backup just restored, not the safety copy on top
    msg = (i18n.tr("Dati ripristinati da") + f" `{Path(path).name}`. " + i18n.tr("Copia di sicurezza dei dati di prima")
           + f": `{r['safety']}`")
    if r.get("failed"):
        msg += "\n\n" + i18n.tr("Non ripristinati perché aperti da un altro programma") + ": " + ", ".join(r["failed"]) + \
               ". " + i18n.tr("Chiudi EMELab e riaprilo, poi ripeti il ripristino.")
    ss["_bk_msg"] = ("success" if not r.get("failed") else "warning", msg, None)


def _auto_toggle(key: str, field: str):
    openems_local.save_settings(**{field: bool(_st.session_state.get(f"{key}_{field}"))})
    for k in _KEYS:
        if k != key:
            _st.session_state.pop(f"{k}_{field}", None)


def auto_text(a: dict | None = None) -> str:
    """The last automatic backup in one line (Italian; translated by the st wrapper)."""
    a = a or bk.auto_settings()
    last = a["last"]
    if not a["on"]:
        return i18n.tr("Backup automatico spento")
    if not last.get("when"):
        return i18n.tr("Nessun backup automatico ancora: il primo alla fine della prossima sessione EME")
    why = {"fine sessione": i18n.tr("fine sessione"), "settimanale": i18n.tr("settimanale")}.get(last.get("reason"), "")
    if last.get("error"):
        return f"❌ {i18n.tr('Ultimo backup automatico non riuscito')} {_when(last['when'])}: {last['error']}"
    t = f"{i18n.tr('Ultimo backup automatico')}: {_when(last['when'])} ({why}), {bk.human_bytes(last.get('bytes') or 0)}"
    if last.get("copy"):
        t += f" · {i18n.tr('copia in')} `{Path(last['copy']).parent}`"
    if last.get("copy_error"):
        t += f" · ⚠️ {i18n.tr('copia non riuscita')}: {last['copy_error']}"
    return t


def _auto_box(key: str):
    a = bk.auto_settings()
    st.markdown("##### 🔁 " + i18n.tr("Backup automatico"))
    st.caption("EMELab fa da sé un backup alla fine di ogni sessione EME e, se non ci sono sessioni, una volta alla "
               "settimana all'avvio. Senza i file WAV di Q65 Lab; tiene gli ultimi 5 in %APPDATA%\\EMELab\\backups\\auto.")
    if f"{key}_auto_backup_on" not in _st.session_state:
        _st.session_state[f"{key}_auto_backup_on"] = a["on"]
    if f"{key}_auto_backup_copy" not in _st.session_state:
        _st.session_state[f"{key}_auto_backup_copy"] = a["copy"]
    c = st.columns(2)
    c[0].checkbox("Backup automatico acceso", key=f"{key}_auto_backup_on", on_change=_auto_toggle,
                  args=(key, "auto_backup_on"))
    c[1].checkbox("Copia anche nella cartella di destinazione", key=f"{key}_auto_backup_copy", on_change=_auto_toggle,
                  args=(key, "auto_backup_copy"), disabled=not a["on"],
                  help="la cartella scritta qui sopra, per esempio la chiavetta USB: se non è collegata, la copia "
                       "resta solo sul PC")
    st.caption(auto_text(a))


def panel(D, key: str = "bk"):
    """The backup and restore panel (key: prefix of the widget keys, so that it can be drawn in two tabs)."""
    ss = _st.session_state
    if "bk_dir" not in ss:
        ss["bk_dir"] = openems_local.load_settings().get("backup_dir") or _default_dir()
    if f"{key}_dir" not in ss:
        ss[f"{key}_dir"] = ss["bk_dir"]
    m = ss.get("_bk_msg")
    if m and m[2] in (key, None):          # shown where the button was pressed (after a restore: wherever)
        ss.pop("_bk_msg")
        getattr(st, m[0])(m[1], icon={"success": "✅", "warning": "⚠️", "error": "❌"}[m[0]])
    if ss.pop("_bk_nodlg", False):
        st.info("Su questo PC non si può aprire la finestra di scelta: scrivi il percorso nella casella.")
    c = st.columns(2, gap="large")
    with c[0]:
        st.markdown("##### 💾 " + i18n.tr("Fai un backup"))
        st.caption("Un solo archivio .zip con la data nel nome, con tutti i tuoi dati di EMELab. Mettilo su una chiavetta "
                   "USB o su un altro disco: se il PC si rompe, con il ripristino ritrovi tutto com'era.")
        q65 = st.checkbox("Includi i file WAV di Q65 Lab", value=True, key=f"{key}_q65")
        rows = bk.summary(D.path, include_q65=q65)
        for r in rows:
            st.markdown(f"- {i18n.tr(r['label'])}: {r['files']} {'files' if i18n.get_lang() == 'en' and r['files'] != 1 else 'file'}, {bk.human_bytes(r['bytes'])}")
        st.caption("Restano fuori solo le cache che EMELab ricrea da sé (mappe del terreno, profilo della finestra, server.log).")
        st.text_input("Cartella di destinazione", key=f"{key}_dir", on_change=_typed_dir, args=(key,))
        b = st.columns([1, 1, 1, 1])
        b[0].button("📂 Scegli cartella…", key=f"{key}_pick", on_click=_pick_dir, width="stretch")
        for i, d in enumerate(bk.removable_drives()[:3]):
            b[1 + i].button(f"🔌 {d} (USB)", key=f"{key}_usb{i}", on_click=_set_dir, args=(str(Path(d) / "EMELab backup"),),
                            width="stretch", help="chiavetta USB o scheda di memoria collegata adesso")
        st.button("💾 Fai il backup adesso", key=f"{key}_go", type="primary", on_click=_do_backup, args=(D, q65, key),
                  disabled=not ss.get("bk_dir"))
        st.caption(status_text()[:1].upper() + status_text()[1:])
        _auto_box(key)
    with c[1]:
        st.markdown("##### ♻️ " + i18n.tr("Ripristina da un backup"))
        st.caption("Rimette i dati di un backup al posto di quelli attuali. Prima EMELab fa da sé una copia di sicurezza dei "
                   "dati di adesso (in %APPDATA%\\EMELab\\backups, tiene le ultime 5): se sbagli backup, puoi tornare indietro.")
        found = bk.list_archives(ss.get("bk_dir"), bk.safety_dir(), bk.auto_dir(),
                                 *[Path(d) / "EMELab backup" for d in bk.removable_drives()])
        f = ss.get("bk_file")
        if f and all(str(a["path"]) != f for a in found):
            found = [a for a in bk.list_archives(Path(f).parent) if str(a["path"]) == f] + found
        st.button("📂 Scegli un file di backup…", key=f"{key}_pickf", on_click=_pick_file)
        if not found:
            st.info("Nessun backup trovato nella cartella scelta: scegli il file .zip con il pulsante qui sopra.")
            return
        paths = [str(a["path"]) for a in found]
        by = {str(a["path"]): a for a in found}
        want = ss.get("_bk_select")
        if want in paths and ss.get(f"_bk_applied_{key}") != want:      # a file just chosen or a backup just made
            ss[f"{key}_sel"] = want
            ss[f"_bk_applied_{key}"] = want
        if ss.get(f"{key}_sel") not in paths:
            ss.pop(f"{key}_sel", None)
        sel = st.selectbox("Backup da ripristinare", paths, key=f"{key}_sel",
                           format_func=lambda p: ("🛟 " if by[p]["safety"] else "🔁 " if by[p].get("auto") else "💾 ") + f"{_when(by[p]['created'])} · "
                           + by[p]["name"] + f" · {bk.human_bytes(by[p]['bytes'])}")
        a = by[sel]
        st.markdown(f"**{i18n.tr('Nel backup')}:** {_counts_text(a['counts']) or '?'} · EMELab {a['version']}")
        try:
            st.markdown(f"**{i18n.tr('Adesso')}:** {_counts_text(bk.db_counts(D.path))}")
        except Exception:
            pass
        if a["safety"]:
            st.caption("🛟 " + i18n.tr("Copia di sicurezza fatta da EMELab prima di un ripristino."))
        elif a.get("auto"):
            st.caption("🔁 " + i18n.tr("Backup automatico fatto da EMELab."))
        ok = st.checkbox("Ho capito: i dati attuali saranno sostituiti da quelli del backup", key=f"{key}_ok")
        st.button("♻️ Ripristina questo backup", key=f"{key}_rst", type="primary", disabled=not ok,
                  on_click=_do_restore, args=(D, sel, key))
