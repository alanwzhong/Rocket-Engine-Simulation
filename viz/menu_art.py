"""
Small flat illustrations for the home-page cards: one per section, drawn as inline SVG.

Each picture is a self-contained tile with its own background, so it reads the same in the dark and light themes.
No Streamlit imports: app.py places the tiles with art_html(name).
"""
from __future__ import annotations

import base64
import math

W, H = 300, 110

# palette shared by every tile
INK = "#e6edf5"
SKY = "#7dd3fc"
ACCENT = "#0284c7"
FLAME = "#f97316"
FLAME2 = "#fde047"
STEEL = "#94a3b8"
STEEL_DARK = "#475569"
GOLD = "#fbbf24"
GREEN = "#34d399"
PINK = "#f472b6"


def _gear(cx, cy, r, teeth=8, depth=None, hole=None, fill=STEEL, stroke=None):
    """A gear outline (trapezoid teeth) with a centre hole."""
    depth = depth or r * 0.22
    pts = []
    for i in range(teeth):
        a0 = 2 * math.pi * i / teeth
        step = 2 * math.pi / teeth
        for frac, rad in ((0.0, r - depth), (0.15, r), (0.45, r), (0.6, r - depth)):
            a = a0 + frac * step
            pts.append(f"{cx + rad * math.cos(a):.1f},{cy + rad * math.sin(a):.1f}")
    hole = hole or r * 0.35
    st = f' stroke="{stroke}" stroke-width="1.5"' if stroke else ""
    return (f'<polygon points="{" ".join(pts)}" fill="{fill}"{st}/>'
            f'<circle cx="{cx}" cy="{cy}" r="{hole:.1f}" fill="#0b1220" opacity="0.85"/>')


def _stars(pts, r=1.2, color=INK):
    return "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" opacity="0.8"/>' for x, y in pts)


def _tile(bg0, bg1, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            f'<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{bg0}"/><stop offset="1" stop-color="{bg1}"/></linearGradient>'
            f'<linearGradient id="fl" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="{FLAME2}"/><stop offset="1" stop-color="{FLAME}" stop-opacity="0"/>'
            f'</linearGradient></defs>'
            f'<rect width="{W}" height="{H}" rx="12" fill="url(#bg)"/>{body}</svg>')


def _mission():
    """Rocket climbing past a flag on a launch pad, stars above."""
    body = (_stars([(30, 18), (70, 34), (120, 12), (250, 20), (280, 48), (200, 10), (165, 40)])
            + f'<rect x="20" y="96" width="260" height="6" rx="3" fill="{STEEL_DARK}"/>'
            # tower and flag
            + f'<path d="M60 96 L60 40" stroke="{STEEL}" stroke-width="3"/>'
            + f'<path d="M60 40 L88 47 L60 54 Z" fill="{PINK}"/>'
            # flame trail
            + f'<path d="M156 96 Q146 78 170 68 Q160 84 176 76 Q166 92 156 96 Z" fill="{FLAME}" opacity="0.9"/>'
            # rocket, tilted up and right
            + '<g transform="translate(185 52) rotate(40)">'
            + f'<path d="M0 -30 Q10 -18 10 4 L-10 4 Q-10 -18 0 -30 Z" fill="{INK}"/>'
            + f'<circle cx="0" cy="-12" r="4" fill="{ACCENT}" stroke="{STEEL_DARK}" stroke-width="1.5"/>'
            + f'<path d="M-10 -2 L-17 10 L-10 6 Z M10 -2 L17 10 L10 6 Z" fill="{PINK}"/>'
            + f'<path d="M-5 4 L5 4 L3 9 L-3 9 Z" fill="{STEEL_DARK}"/>'
            + f'<path d="M-3 9 Q0 26 3 9 Z" fill="{FLAME2}"/></g>'
            + f'<circle cx="255" cy="30" r="12" fill="{INK}" opacity="0.9"/>'
            + f'<circle cx="251" cy="27" r="2.5" fill="{STEEL}"/><circle cx="259" cy="34" r="1.8" fill="{STEEL}"/>')
    return _tile("#1e1b4b", "#0f172a", body)


def _investigations():
    """Chart with a magnifying glass over the key point and a question mark."""
    bars = "".join(f'<rect x="{40 + 26 * i}" y="{96 - h}" width="16" height="{h}" rx="2" fill="{c}"/>'
                   for i, (h, c) in enumerate(((30, SKY), (48, SKY), (62, ACCENT), (44, SKY), (26, SKY))))
    body = (f'<path d="M30 14 L30 96 L180 96" fill="none" stroke="{STEEL}" stroke-width="2"/>' + bars
            + f'<polyline points="48,70 74,52 100,36 126,56 152,74" fill="none" stroke="{GOLD}" stroke-width="2.5"/>'
            + f'<circle cx="100" cy="36" r="4" fill="{GOLD}"/>'
            + f'<circle cx="100" cy="36" r="20" fill="{SKY}" fill-opacity="0.15" stroke="{INK}" stroke-width="4"/>'
            + f'<path d="M114 50 L134 70" stroke="{INK}" stroke-width="7" stroke-linecap="round"/>'
            + f'<circle cx="238" cy="54" r="30" fill="{ACCENT}" opacity="0.35"/>'
            + f'<text x="238" y="70" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" '
              f'font-size="46" font-weight="700" fill="{INK}">?</text>')
    return _tile("#0c2a3e", "#0f172a", body)


def _full_engine():
    """Tank → pump (gear) → chamber → nozzle with a flame: the whole flow path."""
    body = (f'<rect x="18" y="22" width="40" height="66" rx="18" fill="{STEEL}"/>'
            + f'<rect x="24" y="50" width="28" height="32" rx="10" fill="{SKY}" opacity="0.8"/>'
            + f'<path d="M58 55 L88 55" stroke="{SKY}" stroke-width="5"/>'
            + _gear(104, 55, 17, teeth=9, fill=GOLD)
            + f'<path d="M121 55 L146 55" stroke="{SKY}" stroke-width="5"/>'
            + f'<rect x="146" y="35" width="44" height="40" rx="8" fill="{INK}"/>'
            + f'<path d="M190 43 L204 52 L204 58 L190 67 Z" fill="{STEEL}"/>'
            + f'<path d="M204 52 L236 32 L236 78 L204 58 Z" fill="{STEEL}"/>'
            + f'<path d="M236 34 Q262 44 290 55 Q262 66 236 76 Z" fill="url(#fl)"/>'
            + f'<path d="M150 40 L186 40" stroke="{ACCENT}" stroke-width="3" opacity="0.7"/>')
    return _tile("#3b1d0b", "#111827", body)


def _explorer():
    """Telescope on a tripod looking at an engine part, with meshing gears."""
    body = (_stars([(24, 16), (60, 10), (110, 22), (150, 12), (92, 40)])
            # tripod
            + f'<path d="M70 62 L52 102 M70 62 L70 102 M70 62 L90 102" stroke="{STEEL}" stroke-width="3" '
              f'stroke-linecap="round"/>'
            # telescope tube, tilted up to the right
            + '<g transform="translate(70 60) rotate(-24)">'
            + f'<rect x="-34" y="-7" width="22" height="14" rx="3" fill="{STEEL}"/>'
            + f'<rect x="-14" y="-10" width="56" height="20" rx="4" fill="{INK}"/>'
            + f'<rect x="40" y="-12" width="10" height="24" rx="2" fill="{ACCENT}"/>'
            + f'<rect x="4" y="-10" width="4" height="20" fill="{STEEL}"/></g>'
            + f'<circle cx="70" cy="62" r="4" fill="{STEEL_DARK}"/>'
            # light cone to the gears
            + f'<path d="M118 36 L196 18 L196 98 L118 48 Z" fill="{SKY}" opacity="0.12"/>'
            + _gear(214, 54, 30, teeth=10, fill=GOLD)
            + _gear(262, 86, 18, teeth=8, fill=STEEL)
            + _gear(266, 30, 14, teeth=7, fill=SKY))
    return _tile("#0b1f3a", "#111827", body)


def _basic():
    """Chamber and nozzle with shock diamonds in the plume."""
    diamonds = "".join(f'<path d="M{x} 55 L{x + 12} 46 L{x + 24} 55 L{x + 12} 64 Z" fill="{FLAME2}" '
                       f'opacity="{op}"/>' for x, op in ((150, 0.95), (180, 0.75), (210, 0.55), (240, 0.35)))
    body = (f'<rect x="20" y="30" width="62" height="50" rx="10" fill="{INK}"/>'
            + f'<path d="M82 36 L104 50 L104 60 L82 74 Z" fill="{STEEL}"/>'
            + f'<path d="M104 50 L146 36 L146 74 L104 60 Z" fill="{STEEL}"/>'
            + f'<path d="M146 38 Q210 44 290 55 Q210 66 146 72 Z" fill="{FLAME}" opacity="0.45"/>'
            + diamonds
            + f'<text x="51" y="60" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" font-size="14" '
              f'font-weight="700" fill="{STEEL_DARK}">p₀ T₀</text>'
            + f'<text x="104" y="96" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" font-size="11" '
              f'fill="{SKY}">M = 1</text>')
    return _tile("#2a1033", "#111827", body)


def _sweep():
    """A family of curves fanning out, with a slider underneath."""
    curves = "".join(f'<path d="M30 84 Q120 {84 - k} 270 {70 - k}" fill="none" stroke="{c}" stroke-width="2.5"/>'
                     for k, c in ((10, STEEL), (26, SKY), (42, ACCENT), (58, GOLD)))
    body = (f'<path d="M30 10 L30 86 L274 86" fill="none" stroke="{STEEL_DARK}" stroke-width="2"/>' + curves
            + f'<rect x="60" y="96" width="180" height="4" rx="2" fill="{STEEL_DARK}"/>'
            + f'<rect x="60" y="96" width="120" height="4" rx="2" fill="{GOLD}"/>'
            + f'<circle cx="180" cy="98" r="7" fill="{INK}" stroke="{GOLD}" stroke-width="2.5"/>')
    return _tile("#0d2b26", "#111827", body)


def _comparison():
    """Two runs overlaid, with arrows between them."""
    body = (f'<path d="M30 10 L30 92 L274 92" fill="none" stroke="{STEEL_DARK}" stroke-width="2"/>'
            + f'<path d="M30 80 C90 20 150 30 270 40" fill="none" stroke="{SKY}" stroke-width="3"/>'
            + f'<path d="M30 84 C100 60 170 58 270 66" fill="none" stroke="{PINK}" stroke-width="3" '
              f'stroke-dasharray="7 5"/>'
            + f'<path d="M200 40 L200 58" stroke="{INK}" stroke-width="2"/>'
            + f'<path d="M195 45 L200 38 L205 45 M195 53 L200 60 L205 53" fill="none" stroke="{INK}" '
              f'stroke-width="2"/>'
            + f'<rect x="50" y="16" width="12" height="4" fill="{SKY}"/><rect x="50" y="26" width="12" height="4" '
              f'fill="{PINK}"/>'
            + f'<rect x="66" y="16" width="34" height="4" rx="2" fill="{STEEL}"/>'
            + f'<rect x="66" y="26" width="26" height="4" rx="2" fill="{STEEL}"/>')
    return _tile("#2b1730", "#111827", body)


def _achievements():
    """A medal on a ribbon with sparkles."""
    def sparkle(x, y, s):
        return (f'<path d="M{x} {y - s} L{x + s * 0.25} {y - s * 0.25} L{x + s} {y} L{x + s * 0.25} {y + s * 0.25} '
                f'L{x} {y + s} L{x - s * 0.25} {y + s * 0.25} L{x - s} {y} L{x - s * 0.25} {y - s * 0.25} Z" '
                f'fill="{FLAME2}"/>')
    body = (f'<path d="M132 8 L150 50 L168 8 L156 8 L150 22 L144 8 Z" fill="{ACCENT}"/>'
            + f'<path d="M132 8 L144 8 L150 22 L156 8 L168 8" fill="none" stroke="{SKY}" stroke-width="2"/>'
            + f'<circle cx="150" cy="68" r="28" fill="{GOLD}"/>'
            + f'<circle cx="150" cy="68" r="20" fill="none" stroke="#b45309" stroke-width="2.5"/>'
            + f'<path d="M150 54 L154 64 L165 64 L156 71 L160 82 L150 75 L140 82 L144 71 L135 64 L146 64 Z" '
              f'fill="#fff7d6"/>'
            + sparkle(90, 40, 9) + sparkle(212, 30, 11) + sparkle(222, 84, 7) + sparkle(78, 86, 6))
    return _tile("#3a2a06", "#111827", body)


ART = {
    "Mission Mode": _mission,
    "Investigations Lab": _investigations,
    "Free Play · Full Engine Lab": _full_engine,
    "Engine Explorer": _explorer,
    "Free Play · Basic Lab": _basic,
    "Sweep Mode": _sweep,
    "Comparison Mode": _comparison,
    "Achievements": _achievements,
}


def art_svg(page: str) -> str:
    """The SVG for a home-page card, by the page it opens ("" if it has none)."""
    fn = ART.get(page)
    return fn() if fn else ""


def art_html(page: str, alt: str = "") -> str:
    """An <img> tag holding the card's picture as a data URI (survives Markdown sanitising)."""
    svg = art_svg(page)
    if not svg:
        return ""
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return (f'<img src="data:image/svg+xml;base64,{b64}" alt="{alt}" '
            f'style="width:100%;height:auto;border-radius:12px;display:block;margin-bottom:0.4rem">')
