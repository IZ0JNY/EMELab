# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""The AZ and EL dials of 🎯 Tracking: two round scales of the same size with the dish drawn inside, from above for the
azimuth and from the side for the elevation (SVG in an image: st.html drops inline SVG). Only the dish and its limits
are on the dial; the target is in the numbers below."""
from __future__ import annotations

import base64
import math

W, H, CX, CY, R, RW = 400, 372, 200, 186, 160, 6      # one unit = about one pixel of the page; R = scale, RW = ring
INK, SOFT, FINE, RING, OK, LIMIT, BLUE = "#31333f", "#8a8f98", "#b3bac3", "#e6e9ee", "#3fae68", "#23824a", "#1f77b4"
FONT = "'Source Sans 3','Source Sans Pro','Segoe UI',Helvetica,Arial,sans-serif"


def dial(val: float | None, lim: tuple[float, float] | None, el: bool = False, west: str = "W", up: float = 0.0) -> str:
    """up: azimuth drawn at the top, for who does not sit looking north. Only the drawing turns; the texts stay upright."""
    turn = up + 90                                    # the drawing has 0° on the right, the compass at the top

    def p(a, q):
        t = math.radians(-a) if el else math.radians(a - turn)
        return CX + q * math.cos(t), CY + q * math.sin(t)

    def arc(a0, a1, q, col, w):
        if a1 - a0 >= 359.9:
            return f'<circle cx="{CX}" cy="{CY}" r="{q}" fill="none" stroke="{col}" stroke-width="{w}"/>'
        (x0, y0), (x1, y1) = p(a0, q), p(a1, q)
        return (f'<path d="M{x0:.2f} {y0:.2f}A{q} {q} 0 {int(a1 - a0 > 180)} {0 if el else 1} {x1:.2f} {y1:.2f}" fill="none" '
                f'stroke="{col}" stroke-width="{w}"/>')

    def ray(a, q0, q1, col, w):
        (x0, y0), (x1, y1) = p(a, q0), p(a, q1)
        return f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{col}" stroke-width="{w}"/>'

    q = R + 6 + RW / 2                                # the ring around the scale: green where the dish may go
    s = [arc(0, 360, q, RING, RW)]
    if lim and lim[1] > lim[0]:
        s.append(arc(lim[0], lim[1], q, OK, RW))
        if lim[1] - lim[0] < 359.9:
            s += [ray(a, R + 2, R + 10 + RW, LIMIT, 2) for a in lim]
    fine, mid, big = (1, 5, 10) if el else (2, 10, 30)
    for a in range(0, 91 if el else 360, fine):
        n, w, c = (13, 1.6, INK) if a % big == 0 else (9, 1, SOFT) if a % mid == 0 else (5, .8, FINE)
        s.append(ray(a, R, R - n, c, w))
    names = {} if el else {0: "N", 90: "E", 180: "S", 270: west}
    for a in range(0, 91 if el else 360, big):
        main = a % 30 == 0 if el else a in names
        size = (14 if el else 17) if main else 12
        x, y = p(a, R - 28)
        s.append(f'<text x="{x:.1f}" y="{y + size * .35:.1f}" font-size="{size}" text-anchor="middle" fill="{INK if main else SOFT}" '
                 f'font-weight="{600 if main else 400}">{names.get(a, a)}</text>')
    s.append(_mount(el))
    if val is not None:
        s.append(f'<g transform="translate({CX} {CY}) rotate({-val if el else val - turn:.3f})">{_dish()}</g>')
    s.append(f'<circle cx="{CX}" cy="{CY}" r="5" fill="#fff" stroke="{BLUE if val is not None else SOFT}" stroke-width="2.4"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">'
           f'{"".join(s)}</svg>')
    return f'<img class="dial" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'


def _mount(el: bool) -> str:
    """What does not turn: the mast from the side, its top from above."""
    if not el:
        return f'<circle cx="{CX}" cy="{CY}" r="24" fill="#f1f3f6" stroke="#c4cad2" stroke-width="1.5"/>'
    g = CY + 90
    return (f'<path d="M{CX - 5} {CY}V{g - 6}H{CX + 5}V{CY}Z" fill="#c4cad2"/>'
            f'<path d="M{CX - 30} {g}L{CX - 22} {g - 8}H{CX + 22}L{CX + 30} {g}Z" fill="#c4cad2"/>'
            f'<line x1="{CX - 70}" y1="{g + .5}" x2="{CX + 70}" y2="{g + .5}" stroke="{FINE}" stroke-width="1.5"/>')


def _dish() -> str:
    """The dish looking to the right, its beam and the index on the ring, which never covers a number."""
    f, d = 44, 57                                     # focus and half of the diameter: y² = 4 f x
    pts = [(y * y / (4 * f), y) for y in (d * i / 19 for i in range(-19, 20))]
    rim = pts[-1][0]
    front = "L".join(f"{x:.2f} {y:.2f}" for x, y in pts)
    back = "L".join(f"{x - 5.5 + 3.5 * abs(y) / d:.2f} {y:.2f}" for x, y in reversed(pts))
    return (f'<path d="M-26 -7H4V7H-26Z" fill="#8fb9d9"/><g transform="translate(8 0)">'
            f'<path d="M{rim:.2f} {-d}L{f} -3M{rim:.2f} {d}L{f} 3" stroke="{BLUE}" stroke-width="1.6"/>'
            f'<path d="M{front}L{back}Z" fill="{BLUE}"/><rect x="{f - 3}" y="-5" width="10" height="10" rx="2" fill="{BLUE}"/></g>'
            f'<path d="M66 0H{R - 42}" stroke="{BLUE}" stroke-width="1.4" stroke-dasharray="5 4"/>'
            f'<path d="M{R - 14} 0H{R + 4}" stroke="{BLUE}" stroke-width="1.8"/>'
            f'<rect x="{R + 2}" y="-4.5" width="{RW + 8}" height="9" rx="3" fill="{BLUE}" stroke="#fff" stroke-width="1.6"/>')
