"""Outlines of PowerPoint's built-in ("preset") shapes, drawn by SlideSync's own code.

A .pptx names a preset shape (`<a:prstGeom prst="chevron">` plus its adjust handles) but doesn't store its outline,
so the converter draws it here. This covers the shapes decks use most: rectangles with rounded or cut corners,
ellipses, triangles and polygons, block arrows, chevrons, stars, flowchart symbols, callouts, brackets and
connectors. Rarer shapes are drawn as rectangles and named in the conversion report.

Each function gets the shape's size in px and its adjust values (as fractions: PowerPoint's 1/100000 units divided
out, angles in degrees) and returns its paths and the rectangle its text goes in.
"""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Tuple

Path = Tuple[str, str, bool]  # SVG path data, fill mode (norm/none/lighten/darken/…), stroked
Rect = Tuple[float, float, float, float]  # left, top, right, bottom
Shape = Tuple[List[Path], Rect]


def _n(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class _D:
    """A small SVG path builder."""

    def __init__(self) -> None:
        self.parts: List[str] = []

    def m(self, x: float, y: float) -> "_D":
        self.parts.append(f"M{_n(x)} {_n(y)}")
        return self

    def l(self, x: float, y: float) -> "_D":
        self.parts.append(f"L{_n(x)} {_n(y)}")
        return self

    def c(self, x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> "_D":
        self.parts.append(f"C{_n(x1)} {_n(y1)} {_n(x2)} {_n(y2)} {_n(x)} {_n(y)}")
        return self

    def q(self, x1: float, y1: float, x: float, y: float) -> "_D":
        self.parts.append(f"Q{_n(x1)} {_n(y1)} {_n(x)} {_n(y)}")
        return self

    def a(self, rx: float, ry: float, x: float, y: float, large: bool = False, clockwise: bool = True) -> "_D":
        if rx <= 0 or ry <= 0:
            return self.l(x, y)
        self.parts.append(f"A{_n(rx)} {_n(ry)} 0 {int(large)} {int(clockwise)} {_n(x)} {_n(y)}")
        return self

    def z(self) -> "_D":
        self.parts.append("Z")
        return self

    def __str__(self) -> str:
        return "".join(self.parts)


def _poly(pts, close: bool = True) -> str:
    d = _D().m(*pts[0])
    for p in pts[1:]:
        d.l(*p)
    return str(d.z() if close else d)


def _ellipse(cx: float, cy: float, rx: float, ry: float, clockwise: bool = True) -> str:
    return str(_D().m(cx - rx, cy).a(rx, ry, cx + rx, cy, clockwise=clockwise)
               .a(rx, ry, cx - rx, cy, clockwise=clockwise).z())


def _on_ellipse(cx: float, cy: float, rx: float, ry: float, deg: float) -> Tuple[float, float]:
    """The point of the ellipse in the direction `deg` (clockwise from 3 o'clock, as PowerPoint measures)."""
    a = math.radians(deg)
    t = math.atan2(rx * math.sin(a), ry * math.cos(a))
    return cx + rx * math.cos(t), cy + ry * math.sin(t)


def _sweep(start: float, end: float) -> float:
    return (end - start) % 360 or 360.0


# --- rectangles with rounded or cut corners -------------------------------------------------------------------------

def _corners(w: float, h: float, spec) -> str:
    """A rectangle; spec = per corner (top-left, top-right, bottom-right, bottom-left): ("r"|"s", size)."""
    lim = min(w, h) / 2
    tl, tr, br, bl = [(k, _clamp(s, 0, lim)) for k, s in spec]
    d = _D().m(tl[1], 0)

    def corner(c, x, y):  # from where the corner starts to (x, y): an arc ("r") or a straight cut ("s")
        if c[1] > 0 and c[0] == "r":
            d.a(c[1], c[1], x, y)
        else:
            d.l(x, y)

    # clockwise from the top-left corner's end
    d.l(w - tr[1], 0)
    corner(tr, w, tr[1])
    d.l(w, h - br[1])
    corner(br, w - br[1], h)
    d.l(bl[1], h)
    corner(bl, 0, h - bl[1])
    d.l(0, tl[1])
    corner(tl, tl[1], 0)
    return str(d.z())


def _rounded_text(w: float, h: float, r: float) -> Rect:
    i = r * (1 - math.sqrt(0.5))
    return (i, i, w - i, h - i)


def rect(w, h, a) -> Shape:
    return [(_poly([(0, 0), (w, 0), (w, h), (0, h)]), "norm", True)], (0, 0, w, h)


def _corner_shape(kinds: str, keys: Tuple[str, ...], defaults: Tuple[float, ...], order: Tuple[int, int, int, int]):
    """A rectangle whose corners (tl, tr, br, bl) take adjust value number order[i] (-1: square)."""
    def draw(w, h, a) -> Shape:
        ss = min(w, h)
        sizes = [a.get(k, dv) * ss for k, dv in zip(keys, defaults)]
        spec = [(kinds[i], sizes[o] if o >= 0 else 0.0) for i, o in enumerate(order)]
        biggest = max([s for k, s in spec if k == "r"] + [0.0])
        return [(_corners(w, h, spec), "norm", True)], _rounded_text(w, h, min(biggest, ss / 2))
    return draw


def round_rect(w, h, a) -> Shape:
    r = _clamp(a.get("adj", 0.16667), 0, 0.5) * min(w, h)
    return [(_corners(w, h, [("r", r)] * 4), "norm", True)], _rounded_text(w, h, r)


# --- ellipses, polygons --------------------------------------------------------------------------------------------

def ellipse(w, h, a) -> Shape:
    i = 1 - math.sqrt(0.5)
    return [(_ellipse(w / 2, h / 2, w / 2, h / 2), "norm", True)], (w * i / 2, h * i / 2, w - w * i / 2, h - h * i / 2)


def triangle(w, h, a) -> Shape:
    x = _clamp(a.get("adj", 0.5), 0, 1) * w
    return [(_poly([(x, 0), (w, h), (0, h)]), "norm", True)], (x / 2, h / 2, x / 2 + w / 2, h)


def rt_triangle(w, h, a) -> Shape:
    return [(_poly([(0, 0), (w, h), (0, h)]), "norm", True)], (0, h / 2, w / 2, h)


def diamond(w, h, a) -> Shape:
    pts = [(w / 2, 0), (w, h / 2), (w / 2, h), (0, h / 2)]
    return [(_poly(pts), "norm", True)], (w / 4, h / 4, 3 * w / 4, 3 * h / 4)


def _slanted(kind: str, default: float, by_width: bool = False):
    def draw(w, h, a) -> Shape:
        f = a.get("adj", default)
        x = _clamp(f * (w if by_width else min(w, h)), 0, w / 2 if kind != "para" else w)
        if kind == "para":
            pts = [(x, 0), (w, 0), (w - x, h), (0, h)]
        elif kind == "trap":
            pts = [(x, 0), (w - x, 0), (w, h), (0, h)]
        else:  # hexagon
            pts = [(x, 0), (w - x, 0), (w, h / 2), (w - x, h), (x, h), (0, h / 2)]
        return [(_poly(pts), "norm", True)], (min(x, w / 2), 0, max(w - x, w / 2), h)
    return draw


def pentagon(w, h, a) -> Shape:
    pts = [(w / 2 + w / 2 * math.cos(math.radians(-90 + 72 * i)) / math.cos(math.radians(18)),
            h * (1 + math.sin(math.radians(-90 + 72 * i))) / (1 + math.sin(math.radians(54)))) for i in range(5)]
    return [(_poly(pts), "norm", True)], (pts[3][0], pts[1][1], pts[2][0], h)


def octagon(w, h, a) -> Shape:
    c = _clamp(a.get("adj", 0.29289), 0, 0.5) * min(w, h)
    pts = [(c, 0), (w - c, 0), (w, c), (w, h - c), (w - c, h), (c, h), (0, h - c), (0, c)]
    return [(_poly(pts), "norm", True)], (c / 2, c / 2, w - c / 2, h - c / 2)


def plus(w, h, a) -> Shape:
    c = _clamp(a.get("adj", 0.25), 0, 0.5) * min(w, h)
    pts = [(c, 0), (w - c, 0), (w - c, c), (w, c), (w, h - c), (w - c, h - c), (w - c, h), (c, h), (c, h - c),
           (0, h - c), (0, c), (c, c)]
    return [(_poly(pts), "norm", True)], (0, c, w, h - c)


def home_plate(w, h, a) -> Shape:
    x = w - _clamp(a.get("adj", 0.5) * min(w, h), 0, w)
    return [(_poly([(0, 0), (x, 0), (w, h / 2), (x, h), (0, h)]), "norm", True)], (0, 0, (x + w) / 2, h)


def chevron(w, h, a) -> Shape:
    d = _clamp(a.get("adj", 0.5) * min(w, h), 0, w / 2)
    return [(_poly([(0, 0), (w - d, 0), (w, h / 2), (w - d, h), (0, h), (d, h / 2)]), "norm", True)], (d, 0, w - d, h)


def star(points: int, default: float):
    def draw(w, h, a) -> Shape:
        inner = _clamp(a.get("adj", default) * 2, 0, 1)
        pts = []
        for i in range(points * 2):
            ang = math.radians(-90 + 180 * i / points)
            r = 1 if i % 2 == 0 else inner
            pts.append((w / 2 + w / 2 * r * math.cos(ang), h / 2 + h / 2 * r * math.sin(ang)))
        k = inner * math.sqrt(0.5)
        return [(_poly(pts), "norm", True)], (w / 2 * (1 - k), h / 2 * (1 - k), w / 2 * (1 + k), h / 2 * (1 + k))
    return draw


def donut(w, h, a) -> Shape:
    t = _clamp(a.get("adj", 0.25) * min(w, h), 0, min(w, h) / 2)
    d = _ellipse(w / 2, h / 2, w / 2, h / 2) + _ellipse(w / 2, h / 2, w / 2 - t, h / 2 - t, clockwise=False)
    return [(d, "norm", True)], ellipse(w, h, a)[1]


def frame(w, h, a) -> Shape:
    t = _clamp(a.get("adj1", 0.125) * min(w, h), 0, min(w, h) / 2)
    d = _poly([(0, 0), (w, 0), (w, h), (0, h)]) + _poly([(t, t), (t, h - t), (w - t, h - t), (w - t, t)])
    return [(d, "norm", True)], (t, t, w - t, h - t)


def heart(w, h, a) -> Shape:
    d = (_D().m(w / 2, h * 0.25).c(w * 0.5, 0, 0, 0, 0, h * 0.3).c(0, h * 0.6, w * 0.4, h * 0.75, w / 2, h)
         .c(w * 0.6, h * 0.75, w, h * 0.6, w, h * 0.3).c(w, 0, w * 0.5, 0, w / 2, h * 0.25).z())
    return [(str(d), "norm", True)], (w * 0.15, h * 0.15, w * 0.85, h * 0.7)


def cloud(w, h, a) -> Shape:
    bumps = 10
    pts = [(w / 2 + w * 0.42 * math.cos(math.radians(-90 + 360 * i / bumps + (8 if i % 2 else 0))),
            h / 2 + h * 0.40 * math.sin(math.radians(-90 + 360 * i / bumps + (8 if i % 2 else 0))))
           for i in range(bumps)]
    d = _D().m(*pts[0])
    for i in range(bumps):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % bumps]
        r = math.hypot(x1 - x0, y1 - y0) * 0.6
        d.a(r, r, x1, y1)
    return [(str(d.z()), "norm", True)], (w * 0.17, h * 0.2, w * 0.83, h * 0.8)


def can(w, h, a, ry: Optional[float] = None) -> Shape:
    if ry is None:
        ry = _clamp(a.get("adj", 0.25) * min(w, h), 0, h) / 2
    body = str(_D().m(0, ry).l(0, h - ry).a(w / 2, ry, w, h - ry, clockwise=False).l(w, ry)
               .a(w / 2, ry, 0, ry, clockwise=False).z())
    return [(body, "norm", True), (_ellipse(w / 2, ry, w / 2, ry), "lighten", True)], (0, ry * 2, w, h - ry)


def cube(w, h, a) -> Shape:
    d = _clamp(a.get("adj", 0.25) * min(w, h), 0, min(w, h))
    front = _poly([(0, d), (w - d, d), (w - d, h), (0, h)])
    top = _poly([(0, d), (d, 0), (w, 0), (w - d, d)])
    side = _poly([(w - d, d), (w, 0), (w, h - d), (w - d, h)])
    return [(front, "norm", True), (top, "lightenLess", True), (side, "darken", True)], (0, d, w - d, h)


def folded_corner(w, h, a) -> Shape:
    d = _clamp(a.get("adj", 0.16667) * min(w, h), 0, min(w, h))
    page = _poly([(0, 0), (w, 0), (w, h - d), (w - d, h), (0, h)])
    fold = _poly([(w, h - d), (w - d, h), (w - d * 0.8, h - d * 0.8)])
    return [(page, "norm", True), (fold, "darkenLess", True)], (0, 0, w, h - d)


# --- arrows ---------------------------------------------------------------------------------------------------------

def _arrow(direction: str, both: bool = False):
    """A block arrow: adj1 the shaft's thickness (share of the cross size), adj2 the head's length (share of the
    shorter side)."""
    def draw(w, h, a) -> Shape:
        horizontal = direction in ("right", "left")
        length, cross = (w, h) if horizontal else (h, w)
        t = _clamp(a.get("adj1", 0.5), 0, 1) * cross / 2
        head = _clamp(a.get("adj2", 0.5) * min(w, h), 0, length / (2 if both else 1))
        mid = cross / 2
        neck = length - head
        tip = [(neck, mid - t), (neck, 0), (length, mid), (neck, cross), (neck, mid + t)]
        if both:
            pts = [(head, mid + t), (head, cross), (0, mid), (head, 0), (head, mid - t)] + tip
        else:
            pts = [(0, mid + t), (0, mid - t)] + tip
        inner = head * (1 - t / mid) if mid else 0
        text = ((head - inner) if both else 0, mid - t, length - head + inner, mid + t)

        def put(u, v):
            if direction == "right":
                return u, v
            if direction == "left":
                return length - u, v
            if direction == "down":
                return v, u
            return v, length - u

        mapped = [put(u, v) for u, v in pts]
        (x0, y0), (x1, y1) = put(text[0], text[1]), put(text[2], text[3])
        return [(_poly(mapped), "norm", True)], (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    return draw


# --- arcs, pies, brackets, lines -----------------------------------------------------------------------------------

def _pie_parts(w, h, start, end):
    cx, cy, rx, ry = w / 2, h / 2, w / 2, h / 2
    sw = _sweep(start, end)
    p0, p1 = _on_ellipse(cx, cy, rx, ry, start), _on_ellipse(cx, cy, rx, ry, end)
    if sw >= 359.99:
        return _ellipse(cx, cy, rx, ry), _ellipse(cx, cy, rx, ry)
    arc = _D().m(*p0).a(rx, ry, *p1, large=sw > 180)
    wedge = str(_D().m(cx, cy).l(*p0).a(rx, ry, *p1, large=sw > 180).z())
    return wedge, str(arc)


def pie(w, h, a) -> Shape:
    wedge, _ = _pie_parts(w, h, a.get("adj1", 0.0), a.get("adj2", 270.0))
    return [(wedge, "norm", True)], ellipse(w, h, a)[1]


def arc(w, h, a) -> Shape:
    wedge, line = _pie_parts(w, h, a.get("adj1", 270.0), a.get("adj2", 0.0))
    return [(wedge, "norm", False), (line, "none", True)], ellipse(w, h, a)[1]


def block_arc(w, h, a) -> Shape:
    start, end = a.get("adj1", 180.0), a.get("adj2", 0.0)
    t = _clamp(a.get("adj3", 0.25), 0, 0.5) * min(w, h)
    cx, cy, rx, ry = w / 2, h / 2, w / 2, h / 2
    ix, iy = max(rx - t, 0.01), max(ry - t, 0.01)
    sw = _sweep(start, end)
    d = (_D().m(*_on_ellipse(cx, cy, rx, ry, start)).a(rx, ry, *_on_ellipse(cx, cy, rx, ry, end), large=sw > 180)
         .l(*_on_ellipse(cx, cy, ix, iy, end))
         .a(ix, iy, *_on_ellipse(cx, cy, ix, iy, start), large=sw > 180, clockwise=False).z())
    return [(str(d), "norm", True)], (0, 0, w, h)


LIGHTNING = [(0.38, 0), (0.6, 0.3), (0.52, 0.34), (0.78, 0.6), (0.7, 0.64), (1, 1), (0.42, 0.72), (0.51, 0.67),
             (0.18, 0.48), (0.28, 0.43), (0, 0.18)]


def lightning_bolt(w, h, a) -> Shape:
    return [(_poly([(x * w, y * h) for x, y in LIGHTNING]), "norm", True)], (w * 0.3, h * 0.35, w * 0.7, h * 0.65)


def _bracket(right: bool, brace: bool):
    def draw(w, h, a) -> Shape:
        def x(v: float) -> float:  # a right bracket is the left one mirrored
            return w - v if right else v

        r = _clamp(a.get("adj1" if brace else "adj", 0.08333) * min(w, h), 0, h / (4 if brace else 2))
        if brace:
            mid = _clamp(a.get("adj2", 0.5), 0, 1) * h
            r = min(r, mid / 2, (h - mid) / 2)
            d = (_D().m(x(w), 0).q(x(w / 2), 0, x(w / 2), r).l(x(w / 2), mid - r).q(x(w / 2), mid, x(0), mid)
                 .q(x(w / 2), mid, x(w / 2), mid + r).l(x(w / 2), h - r).q(x(w / 2), h, x(w), h))
        else:
            d = _D().m(x(w), 0).q(x(0), 0, x(0), r).l(x(0), h - r).q(x(0), h, x(w), h)
        return [(str(d), "none", True)], (0, 0, w, h)
    return draw


def line(w, h, a) -> Shape:
    return [(str(_D().m(0, 0).l(w, h)), "none", True)], (0, 0, w, h)


def bent_connector(w, h, a) -> Shape:
    x = a.get("adj1", 0.5) * w
    return [(str(_D().m(0, 0).l(x, 0).l(x, h).l(w, h)), "none", True)], (0, 0, w, h)


def bent_connector2(w, h, a) -> Shape:
    return [(str(_D().m(0, 0).l(w, 0).l(w, h)), "none", True)], (0, 0, w, h)


def curved_connector(w, h, a) -> Shape:
    x = a.get("adj1", 0.5) * w
    return [(str(_D().m(0, 0).c(x, 0, x, h, w, h)), "none", True)], (0, 0, w, h)


def curved_connector2(w, h, a) -> Shape:
    return [(str(_D().m(0, 0).c(w * 0.55, 0, w, h * 0.45, w, h)), "none", True)], (0, 0, w, h)


# --- flowchart --------------------------------------------------------------------------------------------------------

def fc_terminator(w, h, a) -> Shape:
    rx, ry = min(w * 0.16, w / 2), h / 2
    d = _D().m(rx, 0).l(w - rx, 0).a(rx, ry, w - rx, h).l(rx, h).a(rx, ry, rx, 0).z()
    return [(str(d), "norm", True)], (rx * 0.3, h * 0.15, w - rx * 0.3, h * 0.85)


def fc_document(w, h, a) -> Shape:
    d = _D().m(0, 0).l(w, 0).l(w, h * 0.8).c(w * 0.6, h * 0.62, w * 0.35, h * 1.08, 0, h * 0.9).z()
    return [(str(d), "norm", True)], (0, 0, w, h * 0.8)


def fc_predefined(w, h, a) -> Shape:
    x = w / 8
    inner = str(_D().m(x, 0).l(x, h).m(w - x, 0).l(w - x, h))
    return [(_poly([(0, 0), (w, 0), (w, h), (0, h)]), "norm", True), (inner, "none", True)], (x, 0, w - x, h)


def fc_manual_input(w, h, a) -> Shape:
    return [(_poly([(0, h / 5), (w, 0), (w, h), (0, h)]), "norm", True)], (0, h / 5, w, h)


def fc_offpage(w, h, a) -> Shape:
    return [(_poly([(0, 0), (w, 0), (w, h * 0.8), (w / 2, h), (0, h * 0.8)]), "norm", True)], (0, 0, w, h * 0.8)


def fc_delay(w, h, a) -> Shape:
    d = _D().m(0, 0).l(w / 2, 0).a(w / 2, h / 2, w / 2, h).l(0, h).z()
    return [(str(d), "norm", True)], (0, h * 0.15, w * 0.85, h * 0.85)


def fc_manual_operation(w, h, a) -> Shape:
    return [(_poly([(0, 0), (w, 0), (w * 0.8, h), (w * 0.2, h)]), "norm", True)], (w * 0.2, 0, w * 0.8, h)


def fc_merge(w, h, a) -> Shape:
    return [(_poly([(0, 0), (w, 0), (w / 2, h)]), "norm", True)], (w / 4, 0, w * 3 / 4, h / 2)


def fc_extract(w, h, a) -> Shape:
    return [(_poly([(w / 2, 0), (w, h), (0, h)]), "norm", True)], (w / 4, h / 2, w * 3 / 4, h)


# --- callouts ---------------------------------------------------------------------------------------------------------

def _callout(kind: str):
    """A speech bubble: a rectangle, rounded rectangle or ellipse with a wedge to the tip at (adj1, adj2), measured
    from the centre as a share of the width and height."""
    def draw(w, h, a) -> Shape:
        tx, ty = w / 2 + a.get("adj1", -0.20833) * w, h / 2 + a.get("adj2", 0.625) * h
        if kind == "ellipse":
            ang = math.degrees(math.atan2((ty - h / 2) / max(h, 1e-6), (tx - w / 2) / max(w, 1e-6)))
            if 0 <= tx <= w and 0 <= ty <= h and ((tx - w / 2) / w) ** 2 + ((ty - h / 2) / h) ** 2 <= 0.25:
                return ellipse(w, h, a)
            p0 = _on_ellipse(w / 2, h / 2, w / 2, h / 2, ang + 12)
            p1 = _on_ellipse(w / 2, h / 2, w / 2, h / 2, ang - 12)
            d = _D().m(*p0).a(w / 2, h / 2, *p1, large=True).l(tx, ty).z()
            return [(str(d), "norm", True)], ellipse(w, h, a)[1]
        r = _clamp(a.get("adj3", 0.16667), 0, 0.5) * min(w, h) if kind == "round" else 0.0
        if 0 <= tx <= w and 0 <= ty <= h:  # the tip inside: no wedge
            return [(_corners(w, h, [("r", r)] * 4), "norm", True)], _rounded_text(w, h, r)
        dx, dy = (tx - w / 2) / w, (ty - h / 2) / h
        side = ("right" if dx > 0 else "left") if abs(dx) > abs(dy) else ("bottom" if dy > 0 else "top")
        along_len = w if side in ("top", "bottom") else h
        along = tx if side in ("top", "bottom") else ty
        half = along_len / 12
        c = _clamp(along, r + half, along_len - r - half) if along_len > 2 * (r + half) else along_len / 2
        b0, b1 = c - half, c + half
        d = _D().m(r, 0)
        if side == "top":
            d.l(b0, 0).l(tx, ty).l(b1, 0)
        d.l(w - r, 0).a(r, r, w, r)
        if side == "right":
            d.l(w, b0).l(tx, ty).l(w, b1)
        d.l(w, h - r).a(r, r, w - r, h)
        if side == "bottom":
            d.l(b1, h).l(tx, ty).l(b0, h)
        d.l(r, h).a(r, r, 0, h - r)
        if side == "left":
            d.l(0, b1).l(tx, ty).l(0, b0)
        d.l(0, r).a(r, r, r, 0).z()
        return [(str(d), "norm", True)], _rounded_text(w, h, r)
    return draw


# --- the table ------------------------------------------------------------------------------------------------------

SHAPES: Dict[str, Callable[..., Shape]] = {
    "rect": rect,
    "flowChartProcess": rect,
    "roundRect": round_rect,
    "flowChartAlternateProcess": lambda w, h, a: round_rect(w, h, {"adj": 1 / 6}),
    "round1Rect": _corner_shape("rrrr", ("adj",), (0.16667,), (-1, 0, -1, -1)),
    "round2SameRect": _corner_shape("rrrr", ("adj1", "adj2"), (0.16667, 0.0), (0, 0, 1, 1)),
    "round2DiagRect": _corner_shape("rrrr", ("adj1", "adj2"), (0.16667, 0.0), (0, 1, 0, 1)),
    "snip1Rect": _corner_shape("ssss", ("adj",), (0.16667,), (-1, 0, -1, -1)),
    "snip2SameRect": _corner_shape("ssss", ("adj1", "adj2"), (0.16667, 0.0), (0, 0, 1, 1)),
    "snip2DiagRect": _corner_shape("ssss", ("adj1", "adj2"), (0.0, 0.16667), (0, 1, 0, 1)),
    "snipRoundRect": _corner_shape("rsss", ("adj1", "adj2"), (0.16667, 0.16667), (0, 1, -1, -1)),
    "ellipse": ellipse,
    "flowChartConnector": ellipse,
    "triangle": triangle,
    "flowChartExtract": fc_extract,
    "flowChartMerge": fc_merge,
    "rtTriangle": rt_triangle,
    "diamond": diamond,
    "flowChartDecision": diamond,
    "parallelogram": _slanted("para", 0.25),
    "flowChartInputOutput": lambda w, h, a: _slanted("para", 0.2, by_width=True)(w, h, {}),
    "trapezoid": _slanted("trap", 0.25),
    "hexagon": _slanted("hex", 0.25),
    "flowChartPreparation": lambda w, h, a: _slanted("hex", 0.2, by_width=True)(w, h, {}),
    "pentagon": pentagon,
    "octagon": octagon,
    "plus": plus,
    "homePlate": home_plate,
    "chevron": chevron,
    "rightArrow": _arrow("right"),
    "leftArrow": _arrow("left"),
    "upArrow": _arrow("up"),
    "downArrow": _arrow("down"),
    "leftRightArrow": _arrow("right", both=True),
    "upDownArrow": _arrow("down", both=True),
    "donut": donut,
    "frame": frame,
    "heart": heart,
    "cloud": cloud,
    "can": can,
    "flowChartMagneticDisk": lambda w, h, a: can(w, h, a, ry=h / 6),
    "cube": cube,
    "foldedCorner": folded_corner,
    "pie": pie,
    "arc": arc,
    "blockArc": block_arc,
    "lightningBolt": lightning_bolt,
    "leftBracket": _bracket(False, False),
    "rightBracket": _bracket(True, False),
    "leftBrace": _bracket(False, True),
    "rightBrace": _bracket(True, True),
    "line": line,
    "straightConnector1": line,
    "bentConnector2": bent_connector2,
    "bentConnector3": bent_connector,
    "curvedConnector2": curved_connector2,
    "curvedConnector3": curved_connector,
    "flowChartTerminator": fc_terminator,
    "flowChartDocument": fc_document,
    "flowChartPredefinedProcess": fc_predefined,
    "flowChartManualInput": fc_manual_input,
    "flowChartManualOperation": fc_manual_operation,
    "flowChartOffpageConnector": fc_offpage,
    "flowChartDelay": fc_delay,
    "wedgeRectCallout": _callout("rect"),
    "wedgeRoundRectCallout": _callout("round"),
    "wedgeEllipseCallout": _callout("ellipse"),
}
for _n_points, _default in ((4, 0.125), (5, 0.19098), (6, 0.28868), (7, 0.34601), (8, 0.375), (10, 0.42533),
                            (12, 0.375), (16, 0.375), (24, 0.375), (32, 0.375)):
    SHAPES[f"star{_n_points}"] = star(_n_points, _default)

# Connectors with more bends than drawn here: the same ends, a simpler route (named in the report).
APPROXIMATE = {"bentConnector4": "bentConnector3", "bentConnector5": "bentConnector3",
               "curvedConnector4": "curvedConnector3", "curvedConnector5": "curvedConnector3"}

ANGLES = {"pie", "arc", "blockArc"}  # their adj1 and adj2 are angles, not shares


def adjust_values(name: str, adjust: Optional[Dict[str, str]]) -> Dict[str, float]:
    """PowerPoint's adjust values ("val 25000") as shares (0.25), or degrees for angles."""
    out: Dict[str, float] = {}
    for k, fmla in (adjust or {}).items():
        try:
            v = float(str(fmla).split()[-1])
        except (ValueError, IndexError):
            continue
        out[k] = v / 60000 if name in ANGLES and k in ("adj1", "adj2") else v / 100000
    return out


def draw(name: str, w: float, h: float, adjust: Optional[Dict[str, str]] = None) -> Optional[Shape]:
    """The paths and text rectangle of the preset `name` at w × h px, or None if it isn't drawn here."""
    fn = SHAPES.get(APPROXIMATE.get(name, name))
    if fn is None:
        return None
    return fn(max(w, 0.0), max(h, 0.0), adjust_values(name, adjust))
