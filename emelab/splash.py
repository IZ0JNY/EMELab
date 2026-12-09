# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Startup screen of the EMELab window, shown while the app server starts (same style as FeedLab PRO).

The hero picture (emelab/data/splash_hero.jpg) is a Blender render of a 2.4 m prime-focus EME dish on
an az/el pole mount, seen from behind against the Moon it is pointing at (tools/splash). It is embedded as base64 because the native
window loads this page from a string, not from a file.
"""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

from . import __version__

HERO = Path(__file__).resolve().parent / "data" / "splash_hero.jpg"
STATUS = "avvio in corso…"          # desktop.py swaps this text for the error message if the server fails


@lru_cache(maxsize=1)
def _hero_uri() -> str:
    try:
        return "data:image/jpeg;base64," + base64.b64encode(HERO.read_bytes()).decode("ascii")
    except OSError:
        return ""


PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;overflow:hidden;background:#070709;color:#e8e6df;
  font-family:"Segoe UI Variable Display","Segoe UI",Inter,Arial,sans-serif;-webkit-font-smoothing:antialiased}
.hero{position:fixed;left:0;right:0;top:0;height:72vh;background:#070709 url("@HERO@") center top/cover no-repeat;
  -webkit-mask-image:linear-gradient(90deg,transparent 0,#000 14%,#000 86%,transparent 100%);
  mask-image:linear-gradient(90deg,transparent 0,#000 14%,#000 86%,transparent 100%)}
.glow{position:fixed;left:0;right:0;bottom:0;height:46vh;
  background:radial-gradient(ellipse 50% 70% at 50% 100%,rgba(212,160,60,.07),transparent 70%)}
.box{position:fixed;left:0;right:0;bottom:4.2vh;text-align:center}
h1{margin:0;font-size:clamp(40px,6.4vh,74px);font-weight:300;letter-spacing:.02em;line-height:1.05}
h1 b{font-weight:700;background:linear-gradient(180deg,#f7dc8f 0%,#e2b04a 55%,#b9822a 100%);
  -webkit-background-clip:text;background-clip:text;color:transparent}
.sub{margin-top:1.1vh;font-size:clamp(14px,1.9vh,21px);color:#d9cfb8;letter-spacing:.02em}
.tags{display:flex;justify-content:center;gap:3.2vw;margin-top:3.0vh}
.tag{min-width:150px}
.tag .k{color:#e8b64f;font-weight:700;letter-spacing:.16em;font-size:clamp(12px,1.55vh,16px)}
.tag .v{color:#9a968c;font-size:clamp(10px,1.2vh,13px);margin-top:.35vh;letter-spacing:.04em}
.tag:not(:last-child){border-right:1px solid rgba(232,182,79,.18);padding-right:3.2vw}
.status{margin-top:3.4vh;font-size:clamp(12px,1.5vh,15px);color:#b9b4a8;letter-spacing:.03em}
.bar{position:relative;width:180px;height:2px;margin:1.1vh auto 0;overflow:hidden;
  background:linear-gradient(90deg,transparent,rgba(232,182,79,.25),transparent)}
.bar i{position:absolute;top:0;left:-40%;width:40%;height:100%;
  background:linear-gradient(90deg,transparent,#f0c25c,transparent);animation:run 1.6s ease-in-out infinite}
@keyframes run{to{left:100%}}
.foot{margin-top:2.6vh;font-size:clamp(10px,1.15vh,12px);color:#6f6b63;letter-spacing:.06em}
.foot span{color:#a08a5a}
.ver{position:fixed;right:18px;top:14px;font-size:12px;color:#7d7769;letter-spacing:.08em}
</style></head><body>
<div class="hero"></div><div class="glow"></div>
<div class="ver">v@VER@</div>
<div class="box">
  <h1>EME<b>Lab</b></h1>
  <div class="sub">@SUB@</div>
  <div class="tags">
    <div class="tag"><div class="k">@K1@</div><div class="v">@V1@</div></div>
    <div class="tag"><div class="k">@K2@</div><div class="v">@V2@</div></div>
    <div class="tag"><div class="k">@K3@</div><div class="v">@V3@</div></div>
  </div>
  <div class="status">@STATUS@</div>
  <div class="bar"><i></i></div>
  <div class="foot">@FOOT@ <span>Ivan De Cesaris, IZ0JNY</span></div>
</div>
</body></html>"""

TEXTS = {
    "@SUB@": "Laboratorio EME a microonde · 10–134 GHz",
    "@V1@": "Luna · finestre · Dpol",
    "@V2@": "Sun/Moon noise · eco · catena",
    "@V3@": "Live · Q65 · CW · tracking",
    "@FOOT@": "Software progettato da",
}


# single words kept out of the i18n catalogue: there they would also translate "misura" inside sentences
KEYS = {"it": ("PIANIFICA", "MISURA", "OPERA"), "en": ("PLAN", "MEASURE", "OPERATE")}


def html(tr=lambda s: s, lang: str = "it") -> str:
    """The startup page; tr translates each text (i18n.tr in the app), lang picks the three keywords."""
    page = PAGE.replace("@HERO@", _hero_uri()).replace("@VER@", __version__)
    for key, word in zip(("@K1@", "@K2@", "@K3@"), KEYS.get(lang, KEYS["en"])):
        page = page.replace(key, word)
    for key, text in TEXTS.items():
        page = page.replace(key, tr(text))
    return page.replace("@STATUS@", tr(STATUS))
