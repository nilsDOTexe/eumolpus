"""Shapes, pictures, lines and groups as absolutely positioned HTML with SVG outlines."""

from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from . import geometry, presets, text
from .media import Media
from .ooxml import A, DSP, P, R, attr_bool, attr_int, local, resolve_alternate
from .styles import (NONE, Colors, Paint, Stroke, css_background, css_color, fill_element, paint_of, shadow_of,
                     stroke_of, style_paint, svg_gradient, theme_line, unsupported_effects)

MASTER_TYPE = {"ctrTitle": "title", "title": "title", "dt": "dt", "ftr": "ftr", "sldNum": "sldNum", "hdr": "hdr"}
TITLE_TYPES = {"title", "ctrTitle"}
OTHER_TYPES = {"dt", "ftr", "sldNum", "hdr"}


def _f(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# --- sheets (master, layout, slide) and placeholders ------------------------------------------------

class Sheet:
    def __init__(self, pkg, part: str, kind: str, parent: Optional["Sheet"]):
        self.pkg, self.part, self.kind, self.parent = pkg, part, kind, parent
        self.root = pkg.xml(part)
        self.csld = self.root.find(P + "cSld")
        self.tree = self.csld.find(P + "spTree") if self.csld is not None else None
        self.name = self.csld.get("name") if self.csld is not None else ""
        self.placeholders: List[Tuple[str, Optional[int], object]] = []
        self.ph_places: Dict[int, "Placement"] = {}
        if self.tree is not None:
            self._collect(self.tree, Placement())

    def _collect(self, tree, place: "Placement"):
        for el in resolve_alternate(tree):
            k = local(el.tag)
            if k == "grpSp":
                inner, _, _ = _group_placement(el, place)
                self._collect(el, inner)
                continue
            ph = placeholder_of(el)
            if ph is not None:
                self.placeholders.append((ph[0], ph[1], el))
                if not place.is_identity():
                    self.ph_places[id(el)] = place

    def find(self, ph_type: str, idx: Optional[int], by_idx: bool = True):
        if by_idx and idx is not None:
            for t, i, el in self.placeholders:
                if i == idx:
                    return el
        want = MASTER_TYPE.get(ph_type, ph_type) if self.kind == "master" else ph_type
        for t, i, el in self.placeholders:
            have = MASTER_TYPE.get(t, t) if self.kind == "master" else t
            if self.kind == "master":
                if have == want or (want not in MASTER_TYPE.values() and have == "body"):
                    return el
            elif t == ph_type or (ph_type in TITLE_TYPES and t in TITLE_TYPES):
                return el
        if self.kind == "master" and ph_type not in OTHER_TYPES:
            for t, i, el in self.placeholders:
                if t == "body":
                    return el
        return None


def placeholder_of(el) -> Optional[Tuple[str, Optional[int]]]:
    nv = el.find("./*/" + P + "nvPr")
    if nv is None:
        nv = el.find("./*/" + DSP + "nvPr")
    ph = nv.find(P + "ph") if nv is not None else None
    if ph is None:
        return None
    return ph.get("type") or "obj", attr_int(ph, "idx")


def chain_for(el, sheet: Sheet) -> List[object]:
    """The element and the placeholders it inherits from, from the master down to the element itself."""
    ph = placeholder_of(el)
    if ph is None or sheet.kind == "master":
        return [el]
    out = [el]
    layout = sheet if sheet.kind == "layout" else sheet.parent
    if sheet.kind == "slide" and layout is not None:
        lp = layout.find(ph[0], ph[1])
        if lp is not None:
            out.insert(0, lp)
            lph = placeholder_of(lp) or ph
            ph = lph
    master = layout.parent if layout is not None and sheet.kind == "slide" else sheet.parent
    if master is not None:
        mp = master.find(ph[0], ph[1], by_idx=False)
        if mp is not None:
            out.insert(0, mp)
    return out


# --- rendering context --------------------------------------------------------------------------------

@dataclass
class Item:
    """One element of the slide, for the conversion report and spatial analysis."""
    id: str
    kind: str
    label: str
    spid: Optional[str]
    paragraphs: List[str] = field(default_factory=list)
    depth: int = 0
    background: bool = False
    rect: Optional[Tuple[float, float, float, float]] = None  # stage px: x, y, w, h
    connects: Optional[Tuple[Optional[str], Optional[str], Optional[str], Optional[str], str]] = None
    # (from_spid_or_id, from_side, to_spid_or_id, to_side, arrow_dir: "->","<-","<->","--")
    full_text: str = ""
    part_texts: Dict[str, str] = field(default_factory=dict)
    chart_info: Optional[Dict[str, object]] = None
    parent_id: Optional[str] = None
    has_fill: bool = False
    has_stroke: bool = False


@dataclass
class ShapeGeom:
    """Indexed stage geometry of a shape, used to resolve connector stCxn/endCxn glue points."""
    spid: str
    x: float  # stage px
    y: float
    w: float
    h: float
    rot: float
    flip_h: bool
    flip_v: bool
    gname: str
    adj: Dict[str, str]
    in_rotated_group: bool = False


@dataclass
class Env:
    pkg: object
    scale: float
    colors: Colors
    slide_no: int
    media: Media
    fontbook: object
    master_text: Dict[str, text.ListStyle]  # title/body/other: presentation defaults + master txStyles
    warn: Callable[[str], None]
    ids: Callable[[str], str]
    items: List[Item] = field(default_factory=list)
    spid_map: Dict[str, str] = field(default_factory=dict)
    para_map: Dict[str, List[str]] = field(default_factory=dict)
    para_index_map: Dict[str, Dict[int, str]] = field(default_factory=dict)
    shape_geoms: Dict[str, ShapeGeom] = field(default_factory=dict)
    parent_stack: List[str] = field(default_factory=list)
    background: bool = False  # rendering master/layout graphics
    depth: int = 0
    gradient_n: int = 0

    def gid(self) -> str:
        self.gradient_n += 1
        return f"g{self.slide_no}x{self.gradient_n}"


class Placement:
    """Maps a child's EMU rectangle into absolute EMUs (handling group scale and flip without mirroring text)."""

    def __init__(self, ox: float = 0.0, oy: float = 0.0, sx: float = 1.0, sy: float = 1.0,
                 cx: float = 0.0, cy: float = 0.0, origin: Tuple[float, float] = (0.0, 0.0),
                 flip_h: bool = False, flip_v: bool = False, gw: float = 0.0, gh: float = 0.0,
                 rotated: bool = False):
        self.ox, self.oy, self.sx, self.sy, self.cx, self.cy = ox, oy, sx, sy, cx, cy
        self.origin = origin  # absolute EMU of the container's top left
        self.flip_h, self.flip_v = flip_h, flip_v
        self.gw, self.gh = gw, gh  # group outer size in absolute EMUs (for flip mirroring)
        self.rotated = rotated  # True if an ancestor group has a non-zero rotation

    def is_identity(self) -> bool:
        return (self.ox == 0.0 and self.oy == 0.0 and self.sx == 1.0 and self.sy == 1.0
                and self.cx == 0.0 and self.cy == 0.0 and not self.flip_h and not self.flip_v)

    def rect(self, x: float, y: float, w: float, h: float) -> Tuple[float, float, float, float]:
        """Absolute EMU rectangle."""
        ax = self.ox + (x - self.cx) * self.sx
        ay = self.oy + (y - self.cy) * self.sy
        aw = w * self.sx
        ah = h * self.sy
        if self.flip_h and self.gw:
            ax = self.ox + self.gw - (ax - self.ox + aw)
        if self.flip_v and self.gh:
            ay = self.oy + self.gh - (ay - self.oy + ah)
        return (ax, ay, aw, ah)

    def child_transform(self, rot: float, flip_h: bool, flip_v: bool) -> Tuple[float, bool, bool]:
        """Compose group flips into a child's local (rot, flipH, flipV)."""
        r = -rot if (self.flip_h ^ self.flip_v) else rot
        return r, (flip_h ^ self.flip_h), (flip_v ^ self.flip_v)


def _group_placement(el, place: Placement) -> Tuple[Placement, Optional[Tuple[float, float, float, float]], Tuple[float, bool, bool]]:
    """Compute child Placement, outer absolute rect (or None if group has no xfrm), and (rot, flipH, flipV)."""
    gp = el.find(P + "grpSpPr")
    if gp is None:
        gp = el.find(DSP + "grpSpPr")
    x = gp.find(A + "xfrm") if gp is not None else None
    if x is None or x.find(A + "off") is None:
        return place, None, (0.0, False, False)
    bx, by, bw, bh = _box(x)
    rect = place.rect(bx, by, bw, bh)
    rot, flip_h, flip_v = _transform(x)
    eff_rot, eff_fh, eff_fv = place.child_transform(rot, flip_h, flip_v)
    cho, che = x.find(A + "chOff"), x.find(A + "chExt")
    cx = float(attr_int(cho, "x", 0) or 0) if cho is not None else bx
    cy = float(attr_int(cho, "y", 0) or 0) if cho is not None else by
    cw = float(attr_int(che, "cx", 0) or 0) if che is not None else bw
    ch = float(attr_int(che, "cy", 0) or 0) if che is not None else bh
    sx = rect[2] / cw if cw else place.sx
    sy = rect[3] / ch if ch else place.sy
    inner = Placement(rect[0], rect[1], sx, sy, cx, cy, origin=(rect[0], rect[1]),
                      flip_h=eff_fh, flip_v=eff_fv, gw=rect[2], gh=rect[3],
                      rotated=place.rotated or abs(eff_rot) > 1e-4)
    return inner, rect, (eff_rot, eff_fh, eff_fv)


def xfrm_of(chain: List[object]):
    for el in reversed(chain):
        sppr = _sppr(el)
        x = sppr.find(A + "xfrm") if sppr is not None else None
        if x is None and local(el.tag) == "graphicFrame":
            x = el.find(P + "xfrm")
        if x is not None and x.find(A + "off") is not None:
            return x
    return None


def xfrm_resolved(chain: List[object], sheet: Sheet) -> Optional[Tuple[Tuple[float, float, float, float], float, bool, bool, Optional[Placement]]]:
    """Resolve (box_emu, rot, flip_h, flip_v, inherited_ph_place) across placeholder inheritance."""
    box = None
    ph_place = None
    rot: Optional[float] = None
    flip_h: Optional[bool] = None
    flip_v: Optional[bool] = None
    # Collect layout/master placeholder placements along the chain
    place_lookup: Dict[int, Placement] = {}
    cur: Optional[Sheet] = sheet
    while cur is not None:
        place_lookup.update(cur.ph_places)
        cur = cur.parent
    for el in reversed(chain):
        sppr = _sppr(el)
        x = sppr.find(A + "xfrm") if sppr is not None else None
        if x is None and local(el.tag) == "graphicFrame":
            x = el.find(P + "xfrm")
        if x is None:
            continue
        if rot is None and x.get("rot") is not None:
            rot = (attr_int(x, "rot", 0) or 0) / 60000
        if flip_h is None and x.get("flipH") is not None:
            flip_h = bool(attr_bool(x, "flipH", False))
        if flip_v is None and x.get("flipV") is not None:
            flip_v = bool(attr_bool(x, "flipV", False))
        if box is None and x.find(A + "off") is not None:
            box = _box(x)
            if el is not chain[-1] and id(el) in place_lookup:
                ph_place = place_lookup[id(el)]
    if box is None:
        return None
    return box, (rot or 0.0), bool(flip_h), bool(flip_v), ph_place


def _sppr(el):
    for tag in (P + "spPr", DSP + "spPr", P + "grpSpPr"):
        e = el.find(tag)
        if e is not None:
            return e
    return None


def _nv(el):
    for child in el:
        if local(child.tag).startswith("nv"):
            c = child.find(P + "cNvPr")
            if c is None:
                c = child.find(DSP + "cNvPr")
            return c
    return None


def _box(x) -> Tuple[float, float, float, float]:
    off, ext = x.find(A + "off"), x.find(A + "ext")
    return (float(attr_int(off, "x", 0) or 0), float(attr_int(off, "y", 0) or 0),
            float(attr_int(ext, "cx", 0) or 0), float(attr_int(ext, "cy", 0) or 0))


def _transform(x) -> Tuple[float, bool, bool]:
    if x is None:
        return 0.0, False, False
    return (attr_int(x, "rot", 0) or 0) / 60000, bool(attr_bool(x, "flipH", False)), bool(attr_bool(x, "flipV", False))


def _full_text(el, limit: int = 400) -> str:
    texts = []
    total = 0
    for t in el.iter(A + "t"):
        if t.text:
            texts.append(t.text)
            total += len(t.text)
            if total > limit + 40:
                break
    s = re.sub(r"\s+", " ", " ".join(texts)).strip()
    return (s[:limit - 1] + "…") if len(s) > limit else s


def _label(el) -> str:
    s = _full_text(el, 120)
    return s[:57] + "…" if len(s) > 60 else s


def index_shapes(tree, sheet: Sheet, env: Env, place: Placement, skip_placeholders: bool = False) -> None:
    """Pre-index every shape's stage geometry by spid so connectors appearing earlier in Z-order can resolve stCxn/endCxn."""
    for el in resolve_alternate(tree):
        k = local(el.tag)
        if k in ("nvGrpSpPr", "grpSpPr", "extLst"):
            continue
        if skip_placeholders and placeholder_of(el) is not None:
            continue
        nv = _nv(el)
        if nv is not None and attr_bool(nv, "hidden", False):
            continue
        if k == "grpSp":
            inner, _, _ = _group_placement(el, place)
            index_shapes(el, sheet, env, inner, skip_placeholders=skip_placeholders)
        elif k in ("sp", "pic"):
            spid = nv.get("id") if nv is not None else None
            if not spid:
                continue
            chain = chain_for(el, sheet)
            res = xfrm_resolved(chain, sheet)
            if res is None:
                continue
            (bx, by, bw, bh), rot, fh, fv, ph_place = res
            eff_place = ph_place if ph_place is not None else place
            rect = eff_place.rect(bx, by, bw, bh)
            rot, fh, fv = eff_place.child_transform(rot, fh, fv)
            _, adj, gname = _geometry(chain)
            s = env.scale
            env.shape_geoms[spid] = ShapeGeom(
                spid, rect[0] * s, rect[1] * s, rect[2] * s, rect[3] * s,
                rot, fh, fv, gname, adj, in_rotated_group=eff_place.rotated,
            )


def resolve_connections(env: Env) -> None:
    """Replace raw spids in Item.connects with final HTML element ids once all shapes on the slide are rendered."""
    for it in env.items:
        if it.connects is None:
            continue
        f_sp, f_side, t_sp, t_side, arrow_dir = it.connects
        f_id = env.spid_map.get(f_sp, f_sp) if f_sp else None
        t_id = env.spid_map.get(t_sp, t_sp) if t_sp else None
        it.connects = (f_id, f_side, t_id, t_side, arrow_dir)


def _cxn_refs(el) -> Tuple[Optional[Tuple[str, int]], Optional[Tuple[str, int]]]:
    """Read (<a:stCxn>, <a:endCxn>) as (spid, site_idx) pairs from a connector element."""
    st = end = None
    for tag in (P + "nvCxnSpPr", DSP + "nvCxnSpPr"):
        nv = el.find(tag)
        if nv is None:
            continue
        cnv = nv.find(P + "cNvCxnSpPr")
        if cnv is None:
            cnv = nv.find(DSP + "cNvCxnSpPr")
        if cnv is None:
            continue
        s_el, e_el = cnv.find(A + "stCxn"), cnv.find(A + "endCxn")
        if s_el is not None and s_el.get("id"):
            st = (s_el.get("id"), attr_int(s_el, "idx", 0) or 0)
        if e_el is not None and e_el.get("id"):
            end = (e_el.get("id"), attr_int(e_el, "idx", 0) or 0)
        break
    return st, end


def _xform_local_to_stage(lx: float, ly: float, x: float, y: float, w: float, h: float,
                          rot: float, flip_h: bool, flip_v: bool) -> Tuple[float, float]:
    """Map local shape point (lx, ly) into stage px using ECMA-376 order: Flip first, then Rotate around center."""
    dx, dy = lx - w / 2, ly - h / 2
    if flip_h:
        dx = -dx
    if flip_v:
        dy = -dy
    if rot:
        rad = math.radians(rot)
        c, s = math.cos(rad), math.sin(rad)
        dx, dy = dx * c - dy * s, dx * s + dy * c
    return (x + w / 2 + dx, y + h / 2 + dy)


def _site_point_stage(geom: ShapeGeom, idx: int) -> Tuple[float, float, str]:
    """Stage pixel coordinates and world-facing side name of connection site `idx` on `geom`."""
    sites = presets.connection_sites(geom.gname, geom.w, geom.h, geom.adj)
    lx, ly, side = sites[idx % len(sites)]
    sx, sy = _xform_local_to_stage(lx, ly, geom.x, geom.y, geom.w, geom.h, geom.rot, geom.flip_h, geom.flip_v)
    # Determine world-facing side vector from center -> site
    vx, vy = sx - (geom.x + geom.w / 2), sy - (geom.y + geom.h / 2)
    if abs(vx) > 1e-3 or abs(vy) > 1e-3:
        if abs(vx) >= abs(vy):
            side = "right" if vx > 0 else "left"
        else:
            side = "bottom" if vy > 0 else "top"
    return sx, sy, side


def _routed_stage_path(gname: str, p0: Tuple[float, float], s0: Optional[str],
                       p1: Tuple[float, float], s1: Optional[str]) -> str:
    """Fallback stage-space path connecting p0 -> p1 when a connector's saved xfrm is stale or degenerate."""
    x0, y0 = p0
    x1, y1 = p1
    if gname in ("line", "lineInv", "straightConnector1"):
        return presets._polyline([(x0, y0), (x1, y1)])
    is_curved = gname.startswith("curvedConnector")
    horiz_start = s0 in ("left", "right") or (s0 is None and abs(x1 - x0) >= abs(y1 - y0))
    horiz_end = s1 in ("left", "right") or (s1 is None and horiz_start)
    out0 = 24.0
    if is_curved:
        d = max(abs(x1 - x0), abs(y1 - y0)) * 0.45
        c1x = x0 + (d if s0 == "right" else (-d if s0 == "left" else 0.0))
        c1y = y0 + (d if s0 == "bottom" else (-d if s0 == "top" else 0.0))
        c2x = x1 + (d if s1 == "right" else (-d if s1 == "left" else 0.0))
        c2y = y1 + (d if s1 == "bottom" else (-d if s1 == "top" else 0.0))
        return str(presets._D().m(x0, y0).c(c1x, c1y, c2x, c2y, x1, y1))
    # Orthogonal elbow routing respecting port directions
    if horiz_start and horiz_end:
        same_dir = (s0 == s1 and s0 in ("left", "right"))
        if same_dir:
            xm = (max(x0, x1) + out0) if s0 == "right" else (min(x0, x1) - out0)
        else:
            xm = (x0 + x1) / 2
        pts = [(x0, y0), (xm, y0), (xm, y1), (x1, y1)]
    elif (not horiz_start) and (not horiz_end):
        same_dir = (s0 == s1 and s0 in ("top", "bottom"))
        if same_dir:
            ym = (max(y0, y1) + out0) if s0 == "bottom" else (min(y0, y1) - out0)
        else:
            ym = (y0 + y1) / 2
        pts = [(x0, y0), (x0, ym), (x1, ym), (x1, y1)]
    elif horiz_start and not horiz_end:
        pts = [(x0, y0), (x1, y0), (x1, y1)]
    else:
        pts = [(x0, y0), (x0, y1), (x1, y1)]
    return presets._polyline(pts)


# --- the tree ----------------------------------------------------------------------------------------

def render_tree(tree, sheet: Sheet, env: Env, place: Placement, group_paint: Optional[Paint] = None,
                skip_placeholders: bool = False) -> str:
    out = []
    for el in resolve_alternate(tree, env.warn):
        k = local(el.tag)
        if k in ("nvGrpSpPr", "grpSpPr", "extLst"):
            continue
        if skip_placeholders and placeholder_of(el) is not None:
            continue
        nv = _nv(el)
        if nv is not None and attr_bool(nv, "hidden", False):
            continue
        try:
            if k in ("sp", "cxnSp"):
                tx_xfrm = el.find(DSP + "txXfrm") if el.tag.startswith(DSP) else None
                out.append(render_shape(el, sheet, env, place, group_paint, text_xfrm=tx_xfrm))
            elif k == "pic":
                out.append(render_picture(el, sheet, env, place))
            elif k == "grpSp":
                out.append(render_group(el, sheet, env, place, group_paint))
            elif k == "graphicFrame":
                from .frames import render_frame
                out.append(render_frame(el, sheet, env, place))
            elif k == "contentPart":
                env.warn("ink drawing left out")
        except Exception as e:  # one broken shape must not stop the conversion
            name = nv.get("name") if nv is not None else k
            env.warn(f'"{name}" could not be converted ({type(e).__name__}: {e}) and is left out')
    return "".join(x for x in out if x)


def _open(env: Env, el, kind: str, rect_abs, place: Placement, extra_class: str = "", label: str = "") -> \
        Tuple[str, str, float, float]:
    """Opening tag of a shape's outer div; returns (html, id, w px, h px)."""
    nv = _nv(el)
    name = (nv.get("name") if nv is not None else None) or kind
    ident = env.ids(name)
    x, y, w, h = rect_abs
    s = env.scale
    left, top = (x - place.origin[0]) * s, (y - place.origin[1]) * s
    wp, hp = w * s, h * s
    spid = nv.get("id") if nv is not None else None
    full_t = label or _full_text(el)
    item = Item(ident, kind, label or _label(el), spid if not env.background else None, depth=env.depth,
                background=env.background, rect=(x * s, y * s, wp, hp),
                full_text=full_t, parent_id=env.parent_stack[-1] if env.parent_stack else None)
    env.items.append(item)
    if spid and not env.background:
        env.spid_map[spid] = ident
    alt = ""
    if nv is not None and nv.get("descr") and kind == "picture":
        alt = nv.get("descr") or ""
    cls = "pp" + (f" {extra_class}" if extra_class else "")
    tag = (f'<div class="{cls}" id="{ident}" style="left:{_f(left)}px;top:{_f(top)}px;width:{_f(wp)}px;'
           f'height:{_f(hp)}px"' + (f' role="img" aria-label="{html.escape(alt)}"' if alt else "") + ">")
    return tag, ident, wp, hp


def _wrap(rot: float, flip_h: bool, flip_v: bool, inner: str, whole_flip: bool = False) -> str:
    tr = []
    if rot:
        tr.append(f"rotate({_f(rot)}deg)")
    if whole_flip and (flip_h or flip_v):
        tr.append(f"scale({-1 if flip_h else 1},{-1 if flip_v else 1})")
    if not tr:
        return inner
    return f'<div class="pp-r" style="transform:{" ".join(tr)}">{inner}</div>'


def _text_style(el, chain: List[object], env: Env, kind: str) -> text.ListStyle:
    ph = placeholder_of(chain[-1]) if chain else None
    if ph is None:
        base = env.master_text["other"]
    elif ph[0] in TITLE_TYPES:
        base = env.master_text["title"]
    elif ph[0] in OTHER_TYPES:
        base = env.master_text["other"]
    else:
        base = env.master_text["body"]
    style = base
    font_ref = None
    st = el.find(P + "style")
    if st is None:
        st = el.find(DSP + "style")
    if st is not None:
        font_ref = st.find(A + "fontRef")
    if font_ref is not None:
        extra = {}
        idx = font_ref.get("idx")
        if idx == "major":
            extra["latin"] = "+mj-lt"
        elif idx == "minor":
            extra["latin"] = "+mn-lt"
        for c in font_ref:
            extra["fill"] = font_ref  # colour child of the font reference
            break
        style = style.with_run(extra)
    for c in chain:
        tb = c.find(P + "txBody")
        if tb is None:
            tb = c.find(DSP + "txBody")
        if tb is not None:
            style = style.apply(tb.find(A + "lstStyle"))
    return style


def _body_pr(chain: List[object]) -> dict:
    body: dict = {}
    for c in chain:
        tb = c.find(P + "txBody")
        if tb is None:
            tb = c.find(DSP + "txBody")
        if tb is not None:
            body = text.merge_body(body, tb.find(A + "bodyPr"))
    return body


def _geometry(chain: List[object]):
    for c in reversed(chain):
        sppr = _sppr(c)
        if sppr is None:
            continue
        pg = sppr.find(A + "prstGeom")
        if pg is not None:
            name = pg.get("prst") or "rect"
            adj = {gd.get("name"): gd.get("fmla") for gd in pg.findall(A + "avLst/" + A + "gd")}
            definition = geometry.preset(name)
            return definition, adj, name
        cg = sppr.find(A + "custGeom")
        if cg is not None:
            return geometry.custom_definition(cg), {}, "custom"
    return geometry.RECT, {}, "rect"


def _paint(chain: List[object], el, env: Env, group_paint: Optional[Paint]) -> Optional[Paint]:
    for c in reversed(chain):
        f = fill_element(_sppr(c))
        if f is not None:
            return paint_of(f, env.colors, env.media.blip_href(_part_of(env, c)), group_paint)
    st = el.find(P + "style")
    if st is None:
        st = el.find(DSP + "style")
    return style_paint(st, "fillRef", env.colors, env.media.blip_href(_part_of(env, el)))


def _part_of(env: Env, el) -> str:
    return env.media.part_of(el)


def _stroke(chain: List[object], el, env: Env) -> Optional[Stroke]:
    st = el.find(P + "style")
    if st is None:
        st = el.find(DSP + "style")
    style_ln, sub = theme_line(st, env.colors)
    lns = []
    for c in chain:
        sppr = _sppr(c)
        if sppr is not None and sppr.find(A + "ln") is not None:
            lns.append(sppr.find(A + "ln"))
    return stroke_of(lns, sub if style_ln is not None else env.colors, env.scale, style_ln,
                     env.media.blip_href(_part_of(env, el)))


def _effects(chain: List[object], el, env: Env):
    for c in reversed(chain):
        sppr = _sppr(c)
        if sppr is not None and sppr.find(A + "effectLst") is not None:
            return sppr.find(A + "effectLst")
    st = el.find(P + "style")
    if st is not None:
        ref = st.find(A + "effectRef")
        idx = attr_int(ref, "idx", 0) if ref is not None else 0
        if idx and 1 <= idx <= len(env.colors.theme.effects):
            return env.colors.theme.effects[idx - 1].find(A + "effectLst")
    return None


def _adjust(paint: Paint, mode: str) -> Paint:
    if mode in ("norm", "none") or paint.kind != "solid" or paint.color is None:
        return paint
    r, g, b, a = paint.color
    k = {"darken": 0.6, "darkenLess": 0.8}.get(mode)
    if k:
        return Paint("solid", (r * k, g * k, b * k, a))
    k = {"lighten": 0.4, "lightenLess": 0.2}.get(mode, 0)
    return Paint("solid", (r + (255 - r) * k, g + (255 - g) * k, b + (255 - b) * k, a))


MARKER = {  # (path in a 10×10 box pointing right with the tip at x=10, filled)
    "triangle": ("M0 0 L10 5 L0 10 Z", True), "stealth": ("M0 0 L10 5 L0 10 L3 5 Z", True),
    "diamond": ("M0 5 L5 0 L10 5 L5 10 Z", True), "oval": ("M0 5 A5 5 0 1 0 10 5 A5 5 0 1 0 0 5 Z", True),
    "arrow": ("M0 0 L10 5 L0 10", False),
}
MARKER_SIZE = {"sm": 2.0, "med": 3.0, "lg": 5.0}


def svg_outline(outline: geometry.Outline, paint: Optional[Paint], stroke: Optional[Stroke], w: float, h: float,
                env: Env, flip_h: bool, flip_v: bool, shadow=None, extra_class: str = "") -> str:
    defs, parts = [], []
    fill_attr = "none"
    if paint is not None and paint.kind not in ("none",):
        if paint.kind == "solid":
            fill_attr = css_color(paint.color)
        elif paint.kind == "grad":
            gid = env.gid()
            defs.append(svg_gradient(paint, gid, w, h))
            fill_attr = f"url(#{gid})"
        elif paint.kind == "image" and paint.image:
            gid = env.gid()
            l, t, r, b = paint.crop
            sw, sh = max(1e-6, 1 - l - r), max(1e-6, 1 - t - b)
            iw, ih = w / sw, h / sh
            defs.append(f'<pattern id="{gid}" patternUnits="userSpaceOnUse" width="{_f(w)}" height="{_f(h)}">'
                        f'<image href="{html.escape(paint.image)}" x="{_f(-l * iw)}" y="{_f(-t * ih)}" '
                        f'width="{_f(iw)}" height="{_f(ih)}" preserveAspectRatio="none"'
                        + (f' opacity="{paint.opacity:.3f}"' if paint.opacity < 1 else "") + "/></pattern>")
            fill_attr = f"url(#{gid})"
    # Normalize headEnd-only single open connectors so data-enter="draw" animates from tail to arrowhead
    norm_paths = list(outline.paths)
    head_end = stroke.head if stroke is not None else None
    tail_end = stroke.tail if stroke is not None else None
    if stroke is not None and head_end is not None and tail_end is None and len(norm_paths) == 1:
        d0, mode0, stroked0 = norm_paths[0]
        rev = geometry.reverse_path(d0)
        if rev != d0:
            norm_paths[0] = (rev, mode0, stroked0)
            head_end, tail_end = None, head_end
    stroke_attrs = ""
    start_trim = end_trim = 0.0
    if stroke is not None:
        sp = stroke.paint
        if sp.kind == "grad":
            gid = env.gid()
            defs.append(svg_gradient(sp, gid, w, h))
            col = f"url(#{gid})"
        else:
            col = css_color(sp.color)
        stroke_attrs = (f' stroke="{col}" stroke-width="{_f(stroke.width)}" stroke-linecap="{stroke.cap}" '
                        f'stroke-linejoin="{stroke.join}"' + (f' stroke-dasharray="{stroke.dash}"' if stroke.dash else ""))
        for end, which in ((head_end, "start"), (tail_end, "end")):
            if end is None:
                continue
            kind, mw, ml = end
            shape, filled = MARKER.get(kind, MARKER["triangle"])
            mid = env.gid()
            mwid, mlen = MARKER_SIZE.get(mw, 3.0), MARKER_SIZE.get(ml, 3.0)
            mcol = col if not col.startswith("url(") else css_color(sp.stops[-1][1] if sp.stops else None)
            body = (f'<path d="{shape}" fill="{mcol}"/>' if filled else
                    f'<path d="{shape}" fill="none" stroke="{mcol}" stroke-width="{_f(10 / max(mwid, 1) * 0.9)}" '
                    f'stroke-linejoin="miter"/>')
            # refX sits at the tip (10) for triangle/stealth with stroke pulled back so thick lines never poke past tip
            if kind in ("triangle", "stealth"):
                ref_x = 10
                trim = stroke.width * mlen * 0.45
                if which == "start":
                    start_trim = trim
                else:
                    end_trim = trim
            elif kind in ("diamond", "oval"):
                ref_x = 5
            else:
                ref_x = 9
            orient = "auto-start-reverse"
            defs.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="{ref_x}" refY="5" '
                        f'markerUnits="strokeWidth" markerWidth="{_f(mlen)}" markerHeight="{_f(mwid)}" '
                        f'preserveAspectRatio="none" orient="{orient}">{body}</marker>')
            stroke_attrs += f' marker-{which}="url(#{mid})"'
    bx0, by0, bx1, by1 = 0.0, 0.0, max(w, 0.01), max(h, 0.01)
    for d, mode, stroked in norm_paths:
        if not d:
            continue
        f = "none" if mode == "none" or paint is None else fill_attr
        if mode not in ("norm", "none") and paint is not None and paint.kind == "solid":
            f = css_color(_adjust(paint, mode).color)
        s_attr = stroke_attrs if stroked else ""
        if f == "none" and not s_attr:
            continue
        draw_d = geometry.trim_open_path(d, start_trim, end_trim) if (stroked and (start_trim or end_trim)) else d
        pb = geometry.path_bounds(draw_d)
        if pb is not None:
            bx0, by0 = min(bx0, pb[0]), min(by0, pb[1])
            bx1, by1 = max(bx1, pb[2]), max(by1, pb[3])
        parts.append(f'<path d="{draw_d}" fill="{f}"{s_attr}/>')
    if not parts:
        return ""
    # Room around the shape (and any out-of-box bends/tails) for stroke, arrowheads, and shadow
    pad = (stroke.width * 5 + 4) if stroke is not None else (4.0 if shadow is not None else 0.0)
    # Keep padding symmetric around (w/2, h/2) so CSS scale(-1, -1) flips cleanly around the shape's true center
    ex = max(pad, -bx0 + pad, bx1 - max(w, 0.01) + pad)
    ey = max(pad, -by0 + pad, by1 - max(h, 0.01) + pad)
    style = []
    if ex:
        style.append(f"left:{_f(-ex)}px")
    if ey:
        style.append(f"top:{_f(-ey)}px")
    if flip_h or flip_v:
        style.append(f"transform:scale({-1 if flip_h else 1},{-1 if flip_v else 1})")
    if shadow is not None:
        dx, dy, blur, c = shadow
        style.append(f"filter:drop-shadow({_f(dx)}px {_f(dy)}px {_f(blur / 2)}px {css_color(c)})")
    st = f' style="{html.escape(";".join(style))}"' if style else ""
    vw, vh = max(w, 0.01) + 2 * ex, max(h, 0.01) + 2 * ey
    return (f'<svg class="pp-s{(" " + extra_class) if extra_class else ""}" width="{_f(vw)}" '
            f'height="{_f(vh)}" viewBox="{_f(-ex)} {_f(-ey)} {_f(vw)} {_f(vh)}"{st}>'
            + (f"<defs>{''.join(defs)}</defs>" if defs else "") + "".join(parts) + "</svg>")


def render_shape(el, sheet: Sheet, env: Env, place: Placement, group_paint: Optional[Paint] = None,
                 text_xfrm=None) -> str:
    chain = chain_for(el, sheet)
    res = xfrm_resolved(chain, sheet)
    if res is None:
        return ""
    (bx, by, bw, bh), rot, flip_h, flip_v, ph_place = res
    eff_place = ph_place if ph_place is not None else place
    rect = eff_place.rect(bx, by, bw, bh)
    rot, flip_h, flip_v = eff_place.child_transform(rot, flip_h, flip_v)
    tb = el.find(P + "txBody")
    if tb is None:
        tb = el.find(DSP + "txBody")
    has_text = text.body_has_text(tb)
    paint = _paint(chain, el, env, group_paint)
    stroke = _stroke(chain, el, env)
    is_ph = placeholder_of(el) is not None
    if is_ph and not has_text and (paint is None or paint.kind == "none") and stroke is None:
        return ""  # an empty placeholder never shows in a slide show
    if is_ph and not has_text and sheet.kind == "slide" and _sppr(el) is not None and fill_element(_sppr(el)) is None \
            and _sppr(el).find(A + "ln") is None:
        return ""
    definition, adj, gname = _geometry(chain)
    if definition is None:
        env.warn(f'shape "{gname}" is drawn as a rectangle (the converter doesn\'t know its outline)')
        definition = geometry.RECT
    elif isinstance(definition, geometry.Preset) and definition.approximate:
        env.warn(f'connector "{gname}" is drawn with fewer bends (same ends)')
    is_cxn = local(el.tag) == "cxnSp"
    kind = "line" if is_cxn or gname in ("line", "lineInv", "straightConnector1") else \
        ("text" if has_text and (paint is None or paint.kind == "none") and stroke is None else "shape")
    if is_ph:
        t = placeholder_of(el)[0]  # type: ignore[index]
        kind = "title" if t in TITLE_TYPES else ("footer" if t in OTHER_TYPES else "text")
    s = env.scale
    outline = geometry.outline(definition, rect[2], rect[3], s, adj)
    # Validate & enrich connectors that carry PowerPoint stCxn/endCxn connection sites
    connects = None
    if is_cxn:
        st_ref, end_ref = _cxn_refs(el)
        st_geom = env.shape_geoms.get(st_ref[0]) if st_ref else None
        end_geom = env.shape_geoms.get(end_ref[0]) if end_ref else None
        st_pt = _site_point_stage(st_geom, st_ref[1]) if st_geom else None
        end_pt = _site_point_stage(end_geom, end_ref[1]) if end_geom else None
        arrow_dir = "<->" if (stroke and stroke.head and stroke.tail) else (
            "<-" if (stroke and stroke.head) else ("->" if (stroke and stroke.tail) else "--"))
        if st_ref or end_ref:
            connects = (st_ref[0] if st_ref else None, st_pt[2] if st_pt else None,
                        end_ref[0] if end_ref else None, end_pt[2] if end_pt else None, arrow_dir)
        # If both ends are glued to unrotated-group shapes, check whether saved xfrm is stale or degenerate
        if (st_pt and end_pt and not eff_place.rotated and not st_geom.in_rotated_group
                and not end_geom.in_rotated_group and outline.paths):
            eps = geometry.path_endpoints(outline.paths[0][0])
            need_reroute = (rect[2] == 0.0 and rect[3] == 0.0)
            if not need_reroute and eps is not None:
                p0_stage = _xform_local_to_stage(eps[0][0], eps[0][1], rect[0] * s, rect[1] * s,
                                                 rect[2] * s, rect[3] * s, rot, flip_h, flip_v)
                p1_stage = _xform_local_to_stage(eps[1][0], eps[1][1], rect[0] * s, rect[1] * s,
                                                 rect[2] * s, rect[3] * s, rot, flip_h, flip_v)
                d0 = math.hypot(p0_stage[0] - st_pt[0], p0_stage[1] - st_pt[1])
                d1 = math.hypot(p1_stage[0] - end_pt[0], p1_stage[1] - end_pt[1])
                if d0 > 6.0 or d1 > 6.0:
                    need_reroute = True
            if need_reroute:
                x0, y0, s0 = st_pt
                x1, y1, s1 = end_pt
                rx0, ry0 = min(x0, x1), min(y0, y1)
                rw, rh = abs(x1 - x0), abs(y1 - y0)
                rect = (rx0 / s, ry0 / s, rw / s, rh / s)
                rot, flip_h, flip_v = 0.0, False, False
                routed = _routed_stage_path(gname, (x0 - rx0, y0 - ry0), s0, (x1 - rx0, y1 - ry0), s1)
                outline = geometry.Outline([(routed, "none", True)], (0.0, 0.0, rw, rh))
    tag, ident, wp, hp = _open(env, el, kind, rect, eff_place)
    env.items[-1].has_fill = paint is not None and paint.kind != "none"
    env.items[-1].has_stroke = stroke is not None
    if connects is not None:
        env.items[-1].connects = connects
    eff = _effects(chain, el, env)
    for e in unsupported_effects(eff):
        env.warn(f"{e} effect left out")
    sh = shadow_of(eff, env.colors, s)
    svg = svg_outline(outline, paint, stroke, wp, hp, env, flip_h, flip_v, sh)
    inner = svg
    if has_text:
        style = _text_style(el, chain, env, kind)
        body = _body_pr(chain)
        tc = text.TextContext(env.colors, s, env.slide_no, env.fontbook, env.media)
        tr = outline.text_rect
        text_rot_override: Optional[float] = None
        if text_xfrm is not None:
            tx, ty, tw, th = _box(text_xfrm)
            t_rect = eff_place.rect(tx, ty, tw, th)
            tr = ((t_rect[0] - rect[0]) * s, (t_rect[1] - rect[1]) * s,
                  (t_rect[0] - rect[0] + t_rect[2]) * s, (t_rect[1] - rect[1] + t_rect[3]) * s)
            t_rot, _, _ = _transform(text_xfrm)
            if t_rot or rot:
                text_rot_override = t_rot - rot
        paras: List[str] = []
        p_texts: Dict[str, str] = {}
        p_indices: Dict[int, str] = {}
        t_html = text.render_body(tb, style, body, tc, tr, ident, paras,
                                  shape_rot=rot, text_rot_override=text_rot_override,
                                  para_texts=p_texts, para_indices=p_indices)
        inner += t_html
        env.items[-1].paragraphs = paras
        env.items[-1].part_texts = p_texts
        if p_texts and not env.items[-1].full_text:
            env.items[-1].full_text = " ".join(p_texts.values())[:400]
        if not env.background:
            env.para_map[ident] = paras
            env.para_index_map[ident] = p_indices
    return tag + _wrap(rot, False, False, inner) + "</div>"


def render_picture(el, sheet: Sheet, env: Env, place: Placement) -> str:
    chain = chain_for(el, sheet)
    res = xfrm_resolved(chain, sheet)
    if res is None:
        return ""
    (bx, by, bw, bh), rot, flip_h, flip_v, ph_place = res
    eff_place = ph_place if ph_place is not None else place
    rect = eff_place.rect(bx, by, bw, bh)
    rot, flip_h, flip_v = eff_place.child_transform(rot, flip_h, flip_v)
    blip_fill = el.find(P + "blipFill")
    if blip_fill is None:
        blip_fill = el.find(DSP + "blipFill")
    href = None
    blip = blip_fill.find(A + "blip") if blip_fill is not None else None
    part = env.media.part_of(el)
    if blip is not None:
        href = env.media.blip_href(part)(blip)
    nv = _nv(el)
    name = nv.get("name") if nv is not None else "picture"
    if href is None:
        env.warn(f'picture "{name}" has a format browsers can\'t show (or is missing) and is left out')
    tag, ident, wp, hp = _open(env, el, "picture", rect, eff_place, label=(nv.get("descr") or name) if nv is not None
                               else "picture")
    if nv is not None and el.find(".//" + A + "videoFile") is not None:
        env.warn(f'video "{name}" is shown as its still picture (videos don\'t play in Eumolpus)')
    definition, adj, gname = _geometry(chain)
    outline = geometry.outline(definition or geometry.RECT, rect[2], rect[3], env.scale, adj)
    stroke = _stroke(chain, el, env)
    eff = _effects(chain, el, env)
    sh = shadow_of(eff, env.colors, env.scale)
    inner = ""
    if href:
        l = t = r = b = 0.0
        src = blip_fill.find(A + "srcRect") if blip_fill is not None else None
        if src is not None:
            l, t, r, b = ((attr_int(src, k, 0) or 0) / 100000 for k in ("l", "t", "r", "b"))
        stretch = blip_fill.find(A + "stretch/" + A + "fillRect") if blip_fill is not None else None
        fl = ft = fr = fb = 0.0
        if stretch is not None:
            fl, ft, fr, fb = ((attr_int(stretch, k, 0) or 0) / 100000 for k in ("l", "t", "r", "b"))
        sw, shh = max(1e-6, 1 - l - r), max(1e-6, 1 - t - b)
        aw, ah = wp * (1 - fl - fr), hp * (1 - ft - fb)
        iw, ih = aw / sw, ah / shh
        il, it = wp * fl - l * iw, hp * ft - t * ih
        opacity, filters = (1.0, [])
        if blip is not None:
            from .styles import blip_effects
            opacity, filters = blip_effects(blip)
        css = ["position:absolute", "inset:0", "overflow:hidden"]
        if gname not in ("rect",) and outline.paths and outline.paths[0][0]:
            css.append(f"clip-path:path('{outline.paths[0][0]}')")
        if opacity < 1:
            css.append(f"opacity:{opacity:.3f}")
        if filters:
            css.append(f"filter:{' '.join(filters)}")
        if flip_h or flip_v:
            css.append(f"transform:scale({-1 if flip_h else 1},{-1 if flip_v else 1})")
        alt = html.escape((nv.get("descr") if nv is not None else "") or "")
        img = (f'<img src="{html.escape(href)}" alt="{alt}" style="position:absolute;left:{_f(il)}px;top:{_f(it)}px;'
               f'width:{_f(iw)}px;height:{_f(ih)}px;max-width:none">')
        wrapper = f'<div class="pp-i" style="{html.escape(";".join(css))}">{img}</div>'
        if sh is not None:
            dx, dy, blur, c = sh
            wrapper = (f'<div class="pp-i" style="position:absolute;inset:0;filter:drop-shadow({_f(dx)}px {_f(dy)}px '
                       f'{_f(blur / 2)}px {css_color(c)})">{wrapper}</div>')
        inner += wrapper
    if stroke is not None:
        inner += svg_outline(outline, None, stroke, wp, hp, env, False, False)
    return tag + _wrap(rot, False, False, inner) + "</div>"


def render_group(el, sheet: Sheet, env: Env, place: Placement, group_paint: Optional[Paint] = None) -> str:
    gp = el.find(P + "grpSpPr")
    if gp is None:
        gp = el.find(DSP + "grpSpPr")
    inner_place, rect, (eff_rot, _, _) = _group_placement(el, place)
    if rect is None:
        return render_tree(el, sheet, env, place, group_paint)
    paint = paint_of(fill_element(gp), env.colors, env.media.blip_href(env.media.part_of(el)), group_paint) \
        if gp is not None else None
    tag, ident, wp, hp = _open(env, el, "group", rect, place)
    env.depth += 1
    env.parent_stack.append(ident)
    try:
        inner = render_tree(el, sheet, env, inner_place, paint if paint is not None else group_paint)
    finally:
        env.parent_stack.pop()
        env.depth -= 1
    # Group flips are already propagated through inner_place so child text stays readable (never mirrored)
    return tag + _wrap(eff_rot, False, False, inner, whole_flip=False) + "</div>"


def background_css(sheets: List[Sheet], env: Env, w: float, h: float) -> str:
    """CSS for the slide background: the slide's own, else its layout's, else the master's."""
    for sh in sheets:
        bg = sh.csld.find(P + "bg") if sh.csld is not None else None
        if bg is None:
            continue
        pr, ref = bg.find(P + "bgPr"), bg.find(P + "bgRef")
        href = env.media.blip_href(sh.part)
        if pr is not None:
            paint = paint_of(fill_element(pr), env.colors, href)
        elif ref is not None:
            from .styles import color_of
            idx = attr_int(ref, "idx", 0) or 0
            sub = env.colors.with_ph(color_of(ref, env.colors))
            lst = env.colors.theme.bg_fills if idx >= 1001 else env.colors.theme.fills
            i = idx - 1001 if idx >= 1001 else idx - 1
            paint = paint_of(lst[i], sub, href) if 0 <= i < len(lst) else Paint("solid", sub.ph)
        else:
            paint = None
        if paint is not None:
            return css_background(paint, w, h) or "background:#ffffff"
    return "background:#ffffff"
