"""Theme colours, fills, outlines and shadows, resolved like PowerPoint does, written as CSS and SVG."""

from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .ooxml import A, attr_bool, attr_int, local

RGBA = Tuple[float, float, float, float]  # 0..255 each, alpha 0..1
COLOR_TAGS = {"srgbClr", "schemeClr", "sysClr", "prstClr", "scrgbClr", "hslClr"}
FILL_TAGS = {"noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"}
CLRMAP_DEFAULT = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
PRESET_COLORS = {
    "black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF", "yellow": "FFFF00",
    "gray": "808080", "grey": "808080", "silver": "C0C0C0", "orange": "FFA500", "purple": "800080",
    "navy": "000080", "teal": "008080", "maroon": "800000", "olive": "808000", "lime": "00FF00", "aqua": "00FFFF",
    "fuchsia": "FF00FF", "darkGray": "A9A9A9", "lightGray": "D3D3D3", "dkGray": "A9A9A9", "ltGray": "D3D3D3",
    "darkBlue": "00008B", "darkRed": "8B0000", "darkGreen": "006400", "cyan": "00FFFF", "magenta": "FF00FF",
    "pink": "FFC0CB", "brown": "A52A2A", "gold": "FFD700", "indigo": "4B0082", "violet": "EE82EE",
}
SYSTEM_COLORS = {"window": "FFFFFF", "windowText": "000000", "btnFace": "F0F0F0", "highlight": "0078D7",
                 "highlightText": "FFFFFF", "grayText": "6D6D6D", "menu": "F0F0F0", "menuText": "000000"}


class Theme:
    def __init__(self, el=None):
        self.colors: Dict[str, object] = {}
        self.major = {"latin": "Calibri Light", "ea": "", "cs": ""}
        self.minor = {"latin": "Calibri", "ea": "", "cs": ""}
        self.fills: List[object] = []
        self.bg_fills: List[object] = []
        self.lines: List[object] = []
        self.effects: List[object] = []
        if el is None:
            return
        te = el.find(A + "themeElements")
        if te is None:
            return
        scheme = te.find(A + "clrScheme")
        for c in (scheme if scheme is not None else []):
            if len(c):
                self.colors[local(c.tag)] = c[0]
        fs = te.find(A + "fontScheme")
        if fs is not None:
            for name, target in (("majorFont", self.major), ("minorFont", self.minor)):
                f = fs.find(A + name)
                if f is not None:
                    for k in ("latin", "ea", "cs"):
                        e = f.find(A + k)
                        if e is not None and e.get("typeface") is not None:
                            target[k] = e.get("typeface")
        fmt = te.find(A + "fmtScheme")
        if fmt is not None:
            def kids(tag):
                e = fmt.find(A + tag)
                return list(e) if e is not None else []
            self.fills = kids("fillStyleLst")
            self.bg_fills = kids("bgFillStyleLst")
            self.lines = kids("lnStyleLst")
            self.effects = kids("effectStyleLst")

    def font(self, typeface: Optional[str]) -> Optional[str]:
        """Resolve +mj-lt / +mn-lt (theme fonts) to a real name."""
        if not typeface:
            return None
        if typeface.startswith("+"):
            which = self.major if typeface.startswith("+mj") else self.minor
            kind = {"lt": "latin", "ea": "ea", "cs": "cs"}.get(typeface[-2:], "latin")
            return which.get(kind) or which.get("latin") or None
        return typeface


def clrmap_of(el, base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    out = dict(base or CLRMAP_DEFAULT)
    if el is not None:
        for k, v in el.attrib.items():
            out[k] = v
    return out


@dataclass
class Colors:
    """What colour references resolve against: the theme, the colour map, and phClr inside style references."""
    theme: Theme
    clrmap: Dict[str, str]
    ph: Optional[RGBA] = None

    def with_ph(self, ph: Optional[RGBA]) -> "Colors":
        return Colors(self.theme, self.clrmap, ph)


def _hex(v: str) -> RGBA:
    v = (v or "000000").strip().lstrip("#")
    if len(v) != 6:
        v = (v + "000000")[:6]
    try:
        return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16), 1.0)
    except ValueError:
        return (0, 0, 0, 1.0)


def _to_lin(c: float) -> float:
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _from_lin(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return 255.0 * (c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)


def color_of(el, ctx: Colors, depth: int = 0) -> Optional[RGBA]:
    """A colour element (srgbClr, schemeClr, …) with its transforms, or a fill/parent that contains one."""
    if el is None or depth > 8:
        return None
    tag = local(el.tag)
    if tag not in COLOR_TAGS:
        for child in el:
            if local(child.tag) in COLOR_TAGS:
                return color_of(child, ctx, depth)
        return None
    base: Optional[RGBA]
    if tag == "srgbClr":
        base = _hex(el.get("val"))
    elif tag == "sysClr":
        base = _hex(el.get("lastClr") or SYSTEM_COLORS.get(el.get("val") or "", "000000"))
    elif tag == "prstClr":
        base = _hex(PRESET_COLORS.get(el.get("val") or "", "000000"))
    elif tag == "scrgbClr":
        base = tuple(_from_lin((attr_int(el, k, 0) or 0) / 100000) for k in ("r", "g", "b")) + (1.0,)  # type: ignore
    elif tag == "hslClr":
        h = (attr_int(el, "hue", 0) or 0) / 21600000
        s = (attr_int(el, "sat", 0) or 0) / 100000
        lum = (attr_int(el, "lum", 0) or 0) / 100000
        r, g, b = colorsys.hls_to_rgb(h, lum, s)
        base = (r * 255, g * 255, b * 255, 1.0)
    else:  # schemeClr
        val = el.get("val") or "tx1"
        if val == "phClr":
            base = ctx.ph or (0, 0, 0, 1.0)
        else:
            name = ctx.clrmap.get(val, val)
            ref = ctx.theme.colors.get(name)
            base = color_of(ref, ctx, depth + 1) if ref is not None else (0, 0, 0, 1.0)
    if base is None:
        return None
    return _transform(base, el)


def _transform(c: RGBA, el) -> RGBA:
    r, g, b, a = c
    for t in el:
        k = local(t.tag)
        v = (attr_int(t, "val", 0) or 0) / 100000
        if k == "alpha":
            a = v
        elif k == "alphaMod":
            a *= v
        elif k == "alphaOff":
            a += v
        elif k in ("lumMod", "lumOff", "satMod", "satOff", "sat", "lum", "hue", "hueMod", "hueOff"):
            h, lum, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            if k == "lumMod":
                lum *= v
            elif k == "lumOff":
                lum += v
            elif k == "lum":
                lum = v
            elif k == "satMod":
                s *= v
            elif k == "satOff":
                s += v
            elif k == "sat":
                s = v
            elif k == "hue":
                h = (attr_int(t, "val", 0) or 0) / 21600000
            elif k == "hueMod":
                h = (h * v) % 1.0
            elif k == "hueOff":
                h = (h + (attr_int(t, "val", 0) or 0) / 21600000) % 1.0
            lum, s = max(0.0, min(1.0, lum)), max(0.0, min(1.0, s))
            rr, gg, bb = colorsys.hls_to_rgb(h, lum, s)
            r, g, b = rr * 255, gg * 255, bb * 255
        elif k == "shade":
            r, g, b = (_from_lin(_to_lin(x) * v) for x in (r, g, b))
        elif k == "tint":
            r, g, b = (_from_lin(1 - (1 - _to_lin(x)) * v) for x in (r, g, b))
        elif k == "inv":
            r, g, b = 255 - r, 255 - g, 255 - b
        elif k == "comp":
            h, lum, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            rr, gg, bb = colorsys.hls_to_rgb((h + 0.5) % 1.0, lum, s)
            r, g, b = rr * 255, gg * 255, bb * 255
        elif k == "gray":
            y = 0.299 * r + 0.587 * g + 0.114 * b
            r = g = b = y
        elif k in ("red", "green", "blue", "redMod", "greenMod", "blueMod", "redOff", "greenOff", "blueOff"):
            ch = {"r": 0, "g": 1, "b": 2}[k[0]]
            vals = [r, g, b]
            lin = _to_lin(vals[ch])
            lin = v if k in ("red", "green", "blue") else (lin * v if k.endswith("Mod") else lin + v)
            vals[ch] = _from_lin(lin)
            r, g, b = vals
    return (max(0.0, min(255.0, r)), max(0.0, min(255.0, g)), max(0.0, min(255.0, b)), max(0.0, min(1.0, a)))


def css_color(c: Optional[RGBA]) -> str:
    if c is None:
        return "transparent"
    r, g, b, a = (round(c[0]), round(c[1]), round(c[2]), c[3])
    if a >= 0.999:
        return f"#{r:02x}{g:02x}{b:02x}"
    return f"rgba({r},{g},{b},{a:.3f})".replace(".000)", ")")


# --- fills ---------------------------------------------------------------------------------------

@dataclass
class Paint:
    kind: str  # none, solid, grad, image, pattern
    color: Optional[RGBA] = None
    stops: List[Tuple[float, RGBA]] = field(default_factory=list)
    angle: float = 0.0  # DrawingML degrees, clockwise from →
    scaled: bool = False
    path: Optional[str] = None  # circle / rect / shape for path gradients
    focus: Tuple[float, float] = (0.5, 0.5)
    image: Optional[str] = None  # href in the lesson (media/…)
    crop: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # l t r b fractions
    tile: Optional[dict] = None
    opacity: float = 1.0
    filters: List[str] = field(default_factory=list)


NONE = Paint("none")


def fill_element(sppr):
    """The fill child of an spPr-like element, or None if it says nothing about fill."""
    if sppr is None:
        return None
    for child in sppr:
        if local(child.tag) in FILL_TAGS:
            return child
    return None


def paint_of(fill, colors: Colors, image_href=None, group_paint: Optional[Paint] = None) -> Optional[Paint]:
    """A fill element (solidFill, gradFill, …) as a Paint. image_href(rId) maps a blip to media/…"""
    if fill is None:
        return None
    k = local(fill.tag)
    if k == "noFill":
        return NONE
    if k == "grpFill":
        return group_paint or NONE
    if k == "solidFill":
        c = color_of(fill, colors)
        return Paint("solid", c) if c is not None else NONE
    if k == "gradFill":
        stops = []
        gs = fill.find(A + "gsLst")
        for s in (gs if gs is not None else []):
            c = color_of(s, colors)
            if c is not None:
                stops.append(((attr_int(s, "pos", 0) or 0) / 100000, c))
        stops.sort(key=lambda s: s[0])
        if not stops:
            return NONE
        p = Paint("grad", stops[0][1], stops)
        lin = fill.find(A + "lin")
        path = fill.find(A + "path")
        if lin is not None:
            p.angle = (attr_int(lin, "ang", 0) or 0) / 60000
            p.scaled = bool(attr_bool(lin, "scaled", False))
        elif path is not None:
            p.path = path.get("path") or "circle"
            ftr = path.find(A + "fillToRect")
            if ftr is not None:
                l, t = (attr_int(ftr, "l", 0) or 0) / 100000, (attr_int(ftr, "t", 0) or 0) / 100000
                r, b = (attr_int(ftr, "r", 0) or 0) / 100000, (attr_int(ftr, "b", 0) or 0) / 100000
                p.focus = ((l + 1 - r) / 2, (t + 1 - b) / 2)
        else:
            p.angle = 90.0
        return p
    if k == "pattFill":
        fg = color_of(fill.find(A + "fgClr"), colors) or (0, 0, 0, 1.0)
        bg = color_of(fill.find(A + "bgClr"), colors) or (255, 255, 255, 1.0)
        prst = fill.get("prst") or "pct50"
        share = int(prst[3:]) / 100 if prst.startswith("pct") and prst[3:].isdigit() else 0.5
        mixed = tuple(fg[i] * share + bg[i] * (1 - share) for i in range(4))
        return Paint("solid", mixed)  # type: ignore[arg-type]
    if k == "blipFill":
        blip = fill.find(A + "blip")
        href = image_href(blip) if (image_href and blip is not None) else None
        if not href:
            return NONE
        p = Paint("image", image=href)
        src = fill.find(A + "srcRect")
        if src is not None:
            p.crop = tuple((attr_int(src, k2, 0) or 0) / 100000 for k2 in ("l", "t", "r", "b"))  # type: ignore
        tile = fill.find(A + "tile")
        if tile is not None:
            p.tile = {"sx": (attr_int(tile, "sx", 100000) or 100000) / 100000,
                      "sy": (attr_int(tile, "sy", 100000) or 100000) / 100000,
                      "tx": attr_int(tile, "tx", 0) or 0, "ty": attr_int(tile, "ty", 0) or 0}
        if blip is not None:
            p.opacity, p.filters = blip_effects(blip)
        return p
    return None


def blip_effects(blip) -> Tuple[float, List[str]]:
    opacity, filters = 1.0, []
    for e in blip:
        k = local(e.tag)
        if k == "alphaModFix":
            opacity = (attr_int(e, "amt", 100000) or 100000) / 100000
        elif k == "grayscl":
            filters.append("grayscale(1)")
        elif k == "lum":
            bright = (attr_int(e, "bright", 0) or 0) / 100000
            contrast = (attr_int(e, "contrast", 0) or 0) / 100000
            if bright:
                filters.append(f"brightness({1 + bright:.2f})")
            if contrast:
                filters.append(f"contrast({1 + contrast:.2f})")
        elif k == "biLevel":
            filters.append("grayscale(1) contrast(100)")
    return opacity, filters


def style_paint(style, kind: str, colors: Colors, image_href=None) -> Optional[Paint]:
    """fillRef from a shape's <p:style>, resolved through the theme's format scheme."""
    if style is None:
        return None
    ref = style.find(A + kind)
    if ref is None or kind != "fillRef":
        return None
    return fill_ref_paint(ref, colors, image_href)


def fill_ref_paint(ref, colors: Colors, image_href=None) -> Paint:
    """An <a:fillRef idx="…"> with its colour as phClr."""
    idx = attr_int(ref, "idx", 0) or 0
    ph = color_of(ref, colors)
    if idx == 0:
        return NONE
    lst = colors.theme.bg_fills if idx >= 1001 else colors.theme.fills
    i = (idx - 1001) if idx >= 1001 else (idx - 1)
    if 0 <= i < len(lst):
        return paint_of(lst[i], colors.with_ph(ph), image_href) or NONE
    return Paint("solid", ph) if ph else NONE


def css_background(p: Optional[Paint], w: float, h: float) -> str:
    """CSS background declarations for a box of w × h px."""
    if p is None or p.kind == "none":
        return ""
    if p.kind == "solid":
        return f"background:{css_color(p.color)}"
    if p.kind == "grad":
        return f"background:{css_gradient(p, w, h)}"
    if p.kind == "image":
        if p.tile:
            return f"background:url('{p.image}') repeat;background-size:auto"
        l, t, r, b = p.crop
        if any(p.crop):
            sw, sh = 1 - l - r, 1 - t - b
            if sw > 0 and sh > 0:
                return (f"background:url('{p.image}') no-repeat;background-size:{100 / sw:.3f}% {100 / sh:.3f}%;"
                        f"background-position:{_crop_pos(l, r)}% {_crop_pos(t, b)}%")
        return f"background:url('{p.image}') no-repeat;background-size:100% 100%"
    return ""


def _crop_pos(a: float, b: float) -> str:
    """background-position percentage that shows the part between crop a (start) and b (end)."""
    rest = a + b
    return f"{(a / rest * 100) if abs(rest) > 1e-9 else 0:.3f}"


def css_gradient(p: Paint, w: float, h: float) -> str:
    stops = ",".join(f"{css_color(c)} {pos * 100:.2f}%" for pos, c in p.stops)
    if p.path:
        fx, fy = p.focus
        shape = "circle" if p.path == "circle" else "ellipse"
        return f"radial-gradient({shape} farthest-corner at {fx * 100:.1f}% {fy * 100:.1f}%,{stops})"
    return f"linear-gradient({_css_angle(p, w, h):.2f}deg,{stops})"


def _css_angle(p: Paint, w: float, h: float) -> float:
    ang = p.angle
    if p.scaled and w > 0 and h > 0:
        rad = math.radians(ang)
        ang = math.degrees(math.atan2(h * math.sin(rad), w * math.cos(rad)))
    return ang + 90.0


def svg_gradient(p: Paint, gid: str, w: float, h: float) -> str:
    """An SVG gradient element (user space of a w × h box)."""
    stops = "".join(f'<stop offset="{pos:.4f}" stop-color="{css_color((c[0], c[1], c[2], 1))}"'
                    + (f' stop-opacity="{c[3]:.3f}"' if c[3] < 0.999 else "") + "/>" for pos, c in p.stops)
    if p.path:
        fx, fy = p.focus[0] * w, p.focus[1] * h
        r = max(math.hypot(fx - x, fy - y) for x in (0, w) for y in (0, h)) or 1
        return (f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{fx:.2f}" cy="{fy:.2f}" '
                f'r="{r:.2f}">{stops}</radialGradient>')
    rad = math.radians(_css_angle(p, w, h) - 90.0)
    dx, dy = math.cos(rad), math.sin(rad)
    half = (abs(w * dx) + abs(h * dy)) / 2
    cx, cy = w / 2, h / 2
    return (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{cx - dx * half:.2f}" '
            f'y1="{cy - dy * half:.2f}" x2="{cx + dx * half:.2f}" y2="{cy + dy * half:.2f}">{stops}</linearGradient>')


# --- outlines ------------------------------------------------------------------------------------

@dataclass
class Stroke:
    width: float  # px
    paint: Paint
    dash: Optional[str] = None  # SVG dasharray
    cap: str = "butt"
    join: str = "round"
    head: Optional[Tuple[str, str, str]] = None  # type, w, len
    tail: Optional[Tuple[str, str, str]] = None


DASHES = {  # multiples of the line width
    "dash": (4, 3), "dot": (1, 3), "lgDash": (8, 3), "dashDot": (4, 3, 1, 3), "lgDashDot": (8, 3, 1, 3),
    "lgDashDotDot": (8, 3, 1, 3, 1, 3), "sysDash": (3, 1), "sysDot": (1, 1), "sysDashDot": (3, 1, 1, 1),
    "sysDashDotDot": (3, 1, 1, 1, 1, 1),
}


def stroke_of(lns: List[object], colors: Colors, scale: float, style_ln=None, image_href=None) -> Optional[Stroke]:
    """Merge a:ln elements (theme line style first, then from the master down to the shape)."""
    width, paint, dash, cap, join, head, tail = 9525.0, None, None, "butt", "round", None, None
    seen = False
    for ln in ([style_ln] if style_ln is not None else []) + [x for x in lns if x is not None]:
        seen = True
        if ln.get("w") is not None:
            width = float(attr_int(ln, "w", 9525) or 0)
        f = fill_element(ln)
        if f is not None:
            paint = paint_of(f, colors, image_href)
        pd = ln.find(A + "prstDash")
        if pd is not None:
            dash = pd.get("val")
        if ln.get("cap"):
            cap = {"rnd": "round", "sq": "square", "flat": "butt"}.get(ln.get("cap"), "butt")
        for k, v in (("round", "round"), ("bevel", "bevel"), ("miter", "miter")):
            if ln.find(A + k) is not None:
                join = v
        he, te = ln.find(A + "headEnd"), ln.find(A + "tailEnd")
        if he is not None:
            head = (he.get("type") or "none", he.get("w") or "med", he.get("len") or "med")
        if te is not None:
            tail = (te.get("type") or "none", te.get("w") or "med", te.get("len") or "med")
    if not seen or paint is None or paint.kind == "none":
        return None
    px = max(width * scale, 0.75 if width > 0 else 0)
    if px <= 0:
        return None
    da = None
    if dash and dash != "solid" and dash in DASHES:
        da = " ".join(f"{v * px:.2f}" for v in DASHES[dash])
    return Stroke(px, paint, da, cap, join, head if head and head[0] != "none" else None,
                  tail if tail and tail[0] != "none" else None)


def theme_line(style, colors: Colors):
    """(a:ln element of the theme for lnRef, phClr colours)."""
    if style is None:
        return None, colors
    ref = style.find(A + "lnRef")
    if ref is None:
        return None, colors
    idx = attr_int(ref, "idx", 0) or 0
    sub = colors.with_ph(color_of(ref, colors))
    if 1 <= idx <= len(colors.theme.lines):
        return colors.theme.lines[idx - 1], sub
    return None, sub


# --- effects -------------------------------------------------------------------------------------

def shadow_of(effect_lst, colors: Colors, scale: float) -> Optional[Tuple[float, float, float, RGBA]]:
    """(dx, dy, blur, colour) in px from an a:effectLst with an outer shadow."""
    if effect_lst is None:
        return None
    sh = effect_lst.find(A + "outerShdw")
    if sh is None:
        return None
    dist = (attr_int(sh, "dist", 0) or 0) * scale
    ang = math.radians((attr_int(sh, "dir", 0) or 0) / 60000)
    blur = (attr_int(sh, "blurRad", 0) or 0) * scale
    c = color_of(sh, colors) or (0, 0, 0, 0.35)
    return (dist * math.cos(ang), dist * math.sin(ang), blur, c)


def unsupported_effects(effect_lst) -> List[str]:
    if effect_lst is None:
        return []
    return [local(e.tag) for e in effect_lst if local(e.tag) in ("glow", "softEdge", "reflection", "innerShdw",
                                                                 "prstShdw", "blur")]
