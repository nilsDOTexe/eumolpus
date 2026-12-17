"""Shape outlines as SVG paths: PowerPoint's preset shapes (drawn in presets.py) and the custom geometry a deck
stores itself (<a:custGeom>: guide formulas evaluated for the shape's size, then paths drawn with those guides).
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from . import presets
from .ooxml import A, local

DEG = 60000  # DrawingML angles are in 1/60000 degree


class Preset:
    """A preset shape by name; presets.py draws it."""

    def __init__(self, name: str):
        self.name = name

    @property
    def approximate(self) -> bool:
        return self.name in presets.APPROXIMATE


def preset(name: str) -> Optional[Preset]:
    """The preset shape `name`, or None if the converter can't draw it."""
    return Preset(name) if name in presets.SHAPES or name in presets.APPROXIMATE else None


RECT = Preset("rect")


def _builtins(w: float, h: float) -> Dict[str, float]:
    ss, ls = min(w, h), max(w, h)
    g = {"w": w, "h": h, "l": 0.0, "t": 0.0, "r": w, "b": h, "hc": w / 2, "vc": h / 2, "ss": ss, "ls": ls,
         "cd2": 10800000.0, "cd4": 5400000.0, "cd8": 2700000.0, "3cd4": 16200000.0, "3cd8": 8100000.0,
         "5cd8": 13500000.0, "7cd8": 18900000.0}
    for n in (2, 3, 4, 5, 6, 8, 10, 12, 16, 32):
        g[f"wd{n}"] = w / n
        g[f"hd{n}"] = h / n
        g[f"ssd{n}"] = ss / n
    return g


def _angle(v: float) -> float:
    return math.radians(v / DEG)


def evaluate(fmla: str, g: Dict[str, float]) -> float:
    parts = fmla.split()
    op, args = parts[0], [_value(a, g) for a in parts[1:]]
    a = args + [0.0] * (3 - len(args))
    x, y, z = a[0], a[1], a[2]
    if op == "val":
        return x
    if op == "*/":
        return x * y / z if z else 0.0
    if op == "+-":
        return x + y - z
    if op == "+/":
        return (x + y) / z if z else 0.0
    if op == "?:":
        return y if x > 0 else z
    if op == "abs":
        return abs(x)
    if op == "at2":
        return math.degrees(math.atan2(y, x)) * DEG
    if op == "cat2":
        return x * math.cos(math.atan2(z, y))
    if op == "sat2":
        return x * math.sin(math.atan2(z, y))
    if op == "cos":
        return x * math.cos(_angle(y))
    if op == "sin":
        return x * math.sin(_angle(y))
    if op == "tan":
        return x * math.tan(_angle(y))
    if op == "max":
        return max(x, y)
    if op == "min":
        return min(x, y)
    if op == "mod":
        return math.sqrt(x * x + y * y + z * z)
    if op == "pin":
        return y if x <= y <= z else (x if y < x else z)
    if op == "sqrt":
        return math.sqrt(max(x, 0.0))
    raise ValueError(f"unknown formula {op}")


def _value(token: str, g: Dict[str, float]) -> float:
    if token in g:
        return g[token]
    try:
        return float(token)
    except ValueError:
        return 0.0


def custom_definition(cust) -> dict:
    """A <a:custGeom> element as av/gd guide formulas, paths and a text rectangle."""
    def gds(el):
        return [[gd.get("name"), gd.get("fmla")] for gd in (el.findall(A + "gd") if el is not None else [])]

    paths = []
    plst = cust.find(A + "pathLst")
    for p in (plst.findall(A + "path") if plst is not None else []):
        cmds = []
        for c in p:
            t = local(c.tag)
            pts = [[q.get("x"), q.get("y")] for q in c.findall(A + "pt")]
            if t == "moveTo" and pts:
                cmds.append(["M", *pts[0]])
            elif t == "lnTo" and pts:
                cmds.append(["L", *pts[0]])
            elif t == "cubicBezTo" and len(pts) == 3:
                cmds.append(["C", *pts[0], *pts[1], *pts[2]])
            elif t == "quadBezTo" and len(pts) == 2:
                cmds.append(["Q", *pts[0], *pts[1]])
            elif t == "arcTo":
                cmds.append(["A", c.get("wR"), c.get("hR"), c.get("stAng"), c.get("swAng")])
            elif t == "close":
                cmds.append(["Z"])
        d = {"cmds": cmds}
        for k in ("w", "h"):
            if p.get(k):
                d[k] = int(p.get(k))
        if p.get("fill") and p.get("fill") != "norm":
            d["fill"] = p.get("fill")
        if p.get("stroke") in ("0", "false"):
            d["stroke"] = False
        paths.append(d)
    rect = cust.find(A + "rect")
    out = {"av": gds(cust.find(A + "avLst")), "gd": gds(cust.find(A + "gdLst")), "paths": paths}
    if rect is not None:
        out["tx"] = [rect.get("l"), rect.get("t"), rect.get("r"), rect.get("b")]
    return out


class Outline:
    """The evaluated shape: SVG paths in px and the text rectangle."""

    def __init__(self, paths: List[Tuple[str, str, bool]], text_rect: Tuple[float, float, float, float]):
        self.paths = paths  # (d, fill mode: norm/none/lighten/darken/…, stroked)
        self.text_rect = text_rect  # left, top, right, bottom in px


def outline(definition, w_emu: float, h_emu: float, scale: float, adjust: Optional[Dict[str, str]] = None) \
        -> Outline:
    """A preset or a custom definition at a size in EMU; coordinates of the result are in px."""
    if isinstance(definition, Preset):
        drawn = presets.draw(definition.name, w_emu * scale, h_emu * scale, adjust) or \
            presets.draw("rect", w_emu * scale, h_emu * scale)
        return Outline(*drawn)  # type: ignore[misc]
    g = _builtins(w_emu, h_emu)
    for name, fmla in definition.get("av", []):
        g[name] = evaluate((adjust or {}).get(name, fmla), g)
    for name, fmla in (adjust or {}).items():  # adjust values without a default
        if name not in g:
            g[name] = evaluate(fmla, g)
    for name, fmla in definition.get("gd", []):
        try:
            g[name] = evaluate(fmla, g)
        except (ValueError, ZeroDivisionError, OverflowError):
            g[name] = 0.0
    paths = []
    for p in definition.get("paths", []):
        pw, ph = p.get("w"), p.get("h")
        sx = (w_emu / pw if pw else 1.0) * scale
        sy = (h_emu / ph if ph else 1.0) * scale
        paths.append((_path(p["cmds"], g, sx, sy), p.get("fill", "norm"), p.get("stroke", True)))
    tx = definition.get("tx")
    if tx:
        rect = tuple(_value(v, g) * scale for v in tx)
    else:
        rect = (0.0, 0.0, w_emu * scale, h_emu * scale)
    return Outline(paths, rect)  # type: ignore[arg-type]


def _num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _path(cmds: list, g: Dict[str, float], sx: float, sy: float) -> str:
    out: List[str] = []
    cx = cy = 0.0  # current point in path units
    start = (0.0, 0.0)
    for c in cmds:
        k = c[0]
        if k in ("M", "L"):
            cx, cy = _value(c[1], g), _value(c[2], g)
            if k == "M":
                start = (cx, cy)
            out.append(f"{k}{_num(cx * sx)} {_num(cy * sy)}")
        elif k == "C":
            pts = [_value(v, g) for v in c[1:]]
            out.append("C" + " ".join(f"{_num(pts[i] * sx)} {_num(pts[i + 1] * sy)}" for i in (0, 2, 4)))
            cx, cy = pts[4], pts[5]
        elif k == "Q":
            pts = [_value(v, g) for v in c[1:]]
            out.append("Q" + " ".join(f"{_num(pts[i] * sx)} {_num(pts[i + 1] * sy)}" for i in (0, 2)))
            cx, cy = pts[2], pts[3]
        elif k == "A":
            wr, hr = _value(c[1], g), _value(c[2], g)
            st, sw = _value(c[3], g), _value(c[4], g)
            seg, (cx, cy) = _arc(cx, cy, wr, hr, st, sw, sx, sy)
            out.append(seg)
        elif k == "Z":
            out.append("Z")
            cx, cy = start
    return "".join(out)


def _param(angle_deg: float, wr: float, hr: float) -> float:
    """DrawingML arc angles are directions from the centre; SVG needs the ellipse's parameter angle."""
    a = math.radians(angle_deg)
    return math.atan2(wr * math.sin(a), hr * math.cos(a))


def _arc(x: float, y: float, wr: float, hr: float, st: float, sw: float, sx: float, sy: float):
    if wr <= 0 or hr <= 0 or sw == 0:
        return "", (x, y)
    st_deg, sw_deg = st / DEG, sw / DEG
    t0 = _param(st_deg, wr, hr)
    centre = (x - wr * math.cos(t0), y - hr * math.sin(t0))
    segs = []
    done = 0.0
    px, py = x, y
    while abs(done) < abs(sw_deg) - 1e-9:  # at most 120° per SVG arc (avoids exact-180° ambiguity)
        step = max(-120.0, min(120.0, sw_deg - done))
        t1 = _param(st_deg + done + step, wr, hr)
        ex, ey = centre[0] + wr * math.cos(t1), centre[1] + hr * math.sin(t1)
        sweep = 1 if step > 0 else 0
        segs.append(f"A{_num(wr * sx)} {_num(hr * sy)} 0 0 {sweep} {_num(ex * sx)} {_num(ey * sy)}")
        done += step
        px, py = ex, ey
    return "".join(segs), (px, py)


_CMD_RE = re.compile(r"([MLCQAZ])([^MLCQAZ]*)", re.I)
_NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _parse_svg(d: str) -> List[Tuple[str, List[float]]]:
    """Parse absolute SVG path commands produced by presets.py / geometry.py."""
    out: List[Tuple[str, List[float]]] = []
    for m in _CMD_RE.finditer(d or ""):
        cmd = m.group(1).upper()
        nums = [float(x) for x in _NUM_RE.findall(m.group(2))]
        out.append((cmd, nums))
    return out


def path_bounds(d: str) -> Optional[Tuple[float, float, float, float]]:
    """Conservative (min_x, min_y, max_x, max_y) of an SVG path (uses control points for Beziers)."""
    xs: List[float] = []
    ys: List[float] = []
    cx = cy = 0.0
    for cmd, nums in _parse_svg(d):
        if cmd in ("M", "L") and len(nums) >= 2:
            for i in range(0, len(nums) - 1, 2):
                cx, cy = nums[i], nums[i + 1]
                xs.append(cx)
                ys.append(cy)
        elif cmd == "C" and len(nums) >= 6:
            for i in range(0, len(nums) - 5, 6):
                xs.extend((nums[i], nums[i + 2], nums[i + 4]))
                ys.extend((nums[i + 1], nums[i + 3], nums[i + 5]))
                cx, cy = nums[i + 4], nums[i + 5]
        elif cmd == "Q" and len(nums) >= 4:
            for i in range(0, len(nums) - 3, 4):
                xs.extend((nums[i], nums[i + 2]))
                ys.extend((nums[i + 1], nums[i + 3]))
                cx, cy = nums[i + 2], nums[i + 3]
        elif cmd == "A" and len(nums) >= 7:
            for i in range(0, len(nums) - 6, 7):
                rx, ry, ex, ey = abs(nums[i]), abs(nums[i + 1]), nums[i + 5], nums[i + 6]
                xs.extend((cx, ex, min(cx, ex) - rx * 0.25, max(cx, ex) + rx * 0.25))
                ys.extend((cy, ey, min(cy, ey) - ry * 0.25, max(cy, ey) + ry * 0.25))
                cx, cy = ex, ey
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def path_endpoints(d: str) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """(start, end) coordinates of an open SVG path."""
    cmds = _parse_svg(d)
    if not cmds:
        return None
    start: Optional[Tuple[float, float]] = None
    end: Optional[Tuple[float, float]] = None
    for cmd, nums in cmds:
        if cmd == "M" and len(nums) >= 2:
            if start is None:
                start = (nums[0], nums[1])
            end = (nums[-2], nums[-1])
        elif cmd == "L" and len(nums) >= 2:
            end = (nums[-2], nums[-1])
        elif cmd == "C" and len(nums) >= 6:
            end = (nums[-2], nums[-1])
        elif cmd == "Q" and len(nums) >= 4:
            end = (nums[-2], nums[-1])
        elif cmd == "A" and len(nums) >= 7:
            end = (nums[-2], nums[-1])
    if start is None or end is None:
        return None
    return start, end


def reverse_path(d: str) -> str:
    """Reverse an open M/L/C/Q/A path (used so headEnd-only connectors draw from tail to arrowhead)."""
    cmds = _parse_svg(d)
    if not cmds or any(c == "Z" for c, _ in cmds):
        return d
    segs: List[Tuple[str, Tuple[float, float], Tuple]] = []
    cx = cy = 0.0
    m_count = 0
    for cmd, nums in cmds:
        if cmd == "M" and len(nums) >= 2:
            m_count += 1
            if m_count > 1:
                return d  # multi-subpath: leave untouched
            cx, cy = nums[0], nums[1]
            for i in range(2, len(nums) - 1, 2):
                nx, ny = nums[i], nums[i + 1]
                segs.append(("L", (cx, cy), (nx, ny)))
                cx, cy = nx, ny
        elif cmd == "L" and len(nums) >= 2:
            for i in range(0, len(nums) - 1, 2):
                nx, ny = nums[i], nums[i + 1]
                segs.append(("L", (cx, cy), (nx, ny)))
                cx, cy = nx, ny
        elif cmd == "C" and len(nums) >= 6:
            for i in range(0, len(nums) - 5, 6):
                nx, ny = nums[i + 4], nums[i + 5]
                segs.append(("C", (cx, cy), (nums[i], nums[i + 1], nums[i + 2], nums[i + 3], nx, ny)))
                cx, cy = nx, ny
        elif cmd == "Q" and len(nums) >= 4:
            for i in range(0, len(nums) - 3, 4):
                nx, ny = nums[i + 2], nums[i + 3]
                segs.append(("Q", (cx, cy), (nums[i], nums[i + 1], nx, ny)))
                cx, cy = nx, ny
        elif cmd == "A" and len(nums) >= 7:
            for i in range(0, len(nums) - 6, 7):
                nx, ny = nums[i + 5], nums[i + 6]
                segs.append(("A", (cx, cy), (nums[i], nums[i + 1], nums[i + 2], nums[i + 3], nums[i + 4], nx, ny)))
                cx, cy = nx, ny
    if not segs:
        return d
    out = [f"M{_num(cx)} {_num(cy)}"]
    for kind, (sx, sy), args in reversed(segs):
        if kind == "L":
            out.append(f"L{_num(sx)} {_num(sy)}")
        elif kind == "C":
            out.append(f"C{_num(args[2])} {_num(args[3])} {_num(args[0])} {_num(args[1])} {_num(sx)} {_num(sy)}")
        elif kind == "Q":
            out.append(f"Q{_num(args[0])} {_num(args[1])} {_num(sx)} {_num(sy)}")
        elif kind == "A":
            sweep = 0 if int(round(args[4])) else 1
            out.append(f"A{_num(args[0])} {_num(args[1])} {_num(args[2])} {int(round(args[3]))} {sweep} "
                       f"{_num(sx)} {_num(sy)}")
    return "".join(out)


def trim_open_path(d: str, start_trim: float, end_trim: float) -> str:
    """Shorten the first/last straight segments of an open polyline slightly so arrowheads sit flush on the tip."""
    if start_trim <= 0 and end_trim <= 0:
        return d
    cmds = _parse_svg(d)
    if not cmds or any(c not in ("M", "L") for c, _ in cmds):
        return d
    pts: List[Tuple[float, float]] = []
    for cmd, nums in cmds:
        if cmd == "M" and pts:
            return d
        for i in range(0, len(nums) - 1, 2):
            pts.append((nums[i], nums[i + 1]))
    if len(pts) < 2:
        return d
    if start_trim > 0:
        dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        seg = math.hypot(dx, dy)
        if seg > start_trim * 1.5:
            pts[0] = (pts[0][0] + dx / seg * start_trim, pts[0][1] + dy / seg * start_trim)
    if end_trim > 0:
        dx, dy = pts[-2][0] - pts[-1][0], pts[-2][1] - pts[-1][1]
        seg = math.hypot(dx, dy)
        if seg > end_trim * 1.5:
            pts[-1] = (pts[-1][0] + dx / seg * end_trim, pts[-1][1] + dy / seg * end_trim)
    out = [f"M{_num(pts[0][0])} {_num(pts[0][1])}"]
    for x, y in pts[1:]:
        out.append(f"L{_num(x)} {_num(y)}")
    return "".join(out)
