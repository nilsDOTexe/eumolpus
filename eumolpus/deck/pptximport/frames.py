"""Graphic frames: tables (with PowerPoint's table styles), charts, SmartArt and embedded objects."""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

from . import text
from .ooxml import A, C, DSP, P, R, attr_bool, attr_int, local, qn
from .shapes import (Env, Placement, Sheet, _box, _f, _open, _transform, _wrap, index_shapes, render_picture,
                     render_tree, xfrm_of)
from .styles import Colors, color_of, css_color, fill_element, fill_ref_paint, paint_of, stroke_of

DGM_REL_DATA = "{%s}dm" % "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TABLE_PARTS = ["wholeTbl", "band1H", "band2H", "band1V", "band2V", "lastCol", "firstCol", "lastRow", "firstRow",
               "seCell", "swCell", "neCell", "nwCell"]


def render_frame(el, sheet: Sheet, env: Env, place: Placement) -> str:
    gd = el.find(A + "graphic/" + A + "graphicData")
    if gd is None:
        return ""
    uri = gd.get("uri") or ""
    if uri.endswith("/table"):
        return render_table(el, gd.find(A + "tbl"), sheet, env, place)
    if uri.endswith("/chart"):
        from .chart import render_chart
        return render_chart(el, gd, sheet, env, place)
    if uri.endswith("/diagram"):
        return render_diagram(el, gd, sheet, env, place)
    pic = el.find(".//" + P + "pic")
    if pic is not None:  # embedded object (Excel, Visio, …): its picture
        return render_picture(pic, sheet, env, place)
    nv = el.find(P + "nvGraphicFramePr/" + P + "cNvPr")
    env.warn(f'"{nv.get("name") if nv is not None else "object"}" ({uri.rsplit("/", 1)[-1]}) can\'t be converted '
             "and is left out")
    return ""


# --- SmartArt ------------------------------------------------------------------------------------------

def render_diagram(el, gd, sheet: Sheet, env: Env, place: Placement) -> str:
    rel_ids = gd.find("{http://schemas.openxmlformats.org/drawingml/2006/diagram}relIds")
    part = env.pkg.part_of(el)
    data_part = env.pkg.target(part, rel_ids.get(DGM_REL_DATA)) if rel_ids is not None else None
    drawing = None
    if data_part and env.pkg.has(data_part):
        ext = env.pkg.xml(data_part).find(".//" + DSP + "dataModelExt")
        if ext is not None:
            drawing = env.pkg.target(part, ext.get("relId"))
    if not drawing or not env.pkg.has(drawing):
        env.warn("a SmartArt graphic has no saved drawing and is left out; open and save the deck in PowerPoint once")
        return ""
    x = el.find(P + "xfrm")
    if x is None:
        return ""
    bx, by, bw, bh = _box(x)
    rect = place.rect(bx, by, bw, bh)
    rot, flip_h, flip_v = _transform(x)
    eff_rot, eff_fh, eff_fv = place.child_transform(rot, flip_h, flip_v)
    tag, ident, wp, hp = _open(env, el, "smartart", rect, place)
    tree = env.pkg.xml(drawing).find(DSP + "spTree")
    if tree is None:
        return tag + "</div>"
    # Honor dsp:spTree/dsp:grpSpPr/a:xfrm if present (scales/offsets diagram shapes into the graphic frame)
    sx, sy, cx, cy = place.sx, place.sy, 0.0, 0.0
    ox, oy = rect[0], rect[1]
    tgp = tree.find(DSP + "grpSpPr")
    txf = tgp.find(A + "xfrm") if tgp is not None else None
    if txf is not None and txf.find(A + "off") is not None:
        tx, ty, tw, th = _box(txf)
        cho, che = txf.find(A + "chOff"), txf.find(A + "chExt")
        cx = float(attr_int(cho, "x", 0) or 0) if cho is not None else tx
        cy = float(attr_int(cho, "y", 0) or 0) if che is not None else ty
        cw = float(attr_int(che, "cx", 0) or 0) if che is not None else tw
        ch = float(attr_int(che, "cy", 0) or 0) if che is not None else th
        ox = rect[0] + tx * place.sx
        oy = rect[1] + ty * place.sy
        if cw and tw:
            sx = (tw * place.sx) / cw
        if ch and th:
            sy = (th * place.sy) / ch
    inner_place = Placement(ox, oy, sx, sy, cx, cy, origin=(rect[0], rect[1]),
                            flip_h=eff_fh, flip_v=eff_fv, gw=rect[2], gh=rect[3],
                            rotated=place.rotated or abs(eff_rot) > 1e-4)
    env.depth += 1
    env.parent_stack.append(ident)
    try:
        index_shapes(tree, sheet, env, inner_place)
        inner = render_tree(tree, sheet, env, inner_place)
    finally:
        env.parent_stack.pop()
        env.depth -= 1
    return tag + _wrap(eff_rot, False, False, inner) + "</div>"


# --- tables --------------------------------------------------------------------------------------------

def _table_style(env: Env, style_id: Optional[str]):
    if not style_id:
        return None
    pres = "ppt/presentation.xml"
    part = env.pkg.related(pres, "/tableStyles")
    if not part or not env.pkg.has(part):
        return None
    for st in env.pkg.xml(part).findall(A + "tblStyle"):
        if st.get("styleId") == style_id:
            return st
    return _builtin_style(style_id)


# PowerPoint's own table styles are not saved in a deck that only uses them. "Medium Style 2" in its accent
# variants is PowerPoint's default for new tables; it is written out here the way PowerPoint defines it.
MEDIUM_STYLE_2 = {
    "{073A0DAA-6AF3-43AB-8588-CEC1D06C72B9}": "dk1", "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}": "accent1",
    "{21E4AEA4-8DFA-4A89-87EB-49C32662AFE0}": "accent2", "{F5AB1C69-6EDB-4FF4-983F-18BD219EF322}": "accent3",
    "{00A15C55-8517-42AA-B614-E9B94910E393}": "accent4", "{7DF18680-E054-41AD-8BC1-D1AEF772440D}": "accent5",
    "{93296810-A885-4BE3-A3E7-6D5BEEA58F35}": "accent6",
}


def _builtin_style(style_id: Optional[str]):
    accent = MEDIUM_STYLE_2.get((style_id or "").upper())
    if accent is None:
        return None
    ln = '<a:ln w="{w}" cmpd="sng"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln>'
    edges = "".join(f"<a:{e}>{ln.format(w=12700)}</a:{e}>" for e in ("left", "right", "top", "bottom", "insideH",
                                                                    "insideV"))
    tint = '<a:fill><a:solidFill><a:schemeClr val="{a}"><a:tint val="{t}"/></a:schemeClr></a:solidFill></a:fill>'
    strong_txt = ('<a:tcTxStyle b="on"><a:fontRef idx="minor"><a:prstClr val="black"/></a:fontRef>'
                  '<a:schemeClr val="lt1"/></a:tcTxStyle>')
    strong_fill = f'<a:fill><a:solidFill><a:schemeClr val="{accent}"/></a:solidFill></a:fill>'

    def strong(name, border=""):
        return f"<a:{name}>{strong_txt}<a:tcStyle><a:tcBdr>{border}</a:tcBdr>{strong_fill}</a:tcStyle></a:{name}>"

    xml = (f'<a:tblStyle xmlns:a="{A[1:-1]}" styleId="{style_id}">'
           f'<a:wholeTbl><a:tcTxStyle><a:fontRef idx="minor"><a:prstClr val="black"/></a:fontRef>'
           f'<a:schemeClr val="dk1"/></a:tcTxStyle><a:tcStyle><a:tcBdr>{edges}</a:tcBdr>'
           f'{tint.format(a=accent, t=20000)}</a:tcStyle></a:wholeTbl>'
           f'<a:band1H><a:tcStyle><a:tcBdr/>{tint.format(a=accent, t=40000)}</a:tcStyle></a:band1H>'
           f'<a:band1V><a:tcStyle><a:tcBdr/>{tint.format(a=accent, t=40000)}</a:tcStyle></a:band1V>'
           + strong("lastCol") + strong("firstCol")
           + strong("lastRow", f"<a:top>{ln.format(w=38100)}</a:top>")
           + strong("firstRow", f"<a:bottom>{ln.format(w=38100)}</a:bottom>") + "</a:tblStyle>")
    return ET.fromstring(xml)


def _cell_parts(r: int, c: int, rows: int, cols: int, flags: Dict[str, bool]) -> List[str]:
    """Table style parts that apply to a cell, lowest priority first."""
    parts = ["wholeTbl"]
    first_row, last_row = flags.get("firstRow"), flags.get("lastRow")
    first_col, last_col = flags.get("firstCol"), flags.get("lastCol")
    if flags.get("bandRow"):
        rr = r - (1 if first_row else 0)
        if not ((first_row and r == 0) or (last_row and r == rows - 1)):
            parts.append("band1H" if rr % 2 == 0 else "band2H")
    if flags.get("bandCol"):
        cc = c - (1 if first_col else 0)
        if not ((first_col and c == 0) or (last_col and c == cols - 1)):
            parts.append("band1V" if cc % 2 == 0 else "band2V")
    if last_col and c == cols - 1:
        parts.append("lastCol")
    if first_col and c == 0:
        parts.append("firstCol")
    if last_row and r == rows - 1:
        parts.append("lastRow")
    if first_row and r == 0:
        parts.append("firstRow")
    if last_row and r == rows - 1 and last_col and c == cols - 1:
        parts.append("seCell")
    if last_row and r == rows - 1 and first_col and c == 0:
        parts.append("swCell")
    if first_row and r == 0 and last_col and c == cols - 1:
        parts.append("neCell")
    if first_row and r == 0 and first_col and c == 0:
        parts.append("nwCell")
    return parts


def _ref_line(env: Env, ln_holder, colors: Colors):
    """A border from a table style: <a:ln> or <a:lnRef>."""
    if ln_holder is None:
        return None
    ln = ln_holder.find(A + "ln")
    if ln is not None:
        return stroke_of([ln], colors, env.scale)
    ref = ln_holder.find(A + "lnRef")
    if ref is not None:
        idx = attr_int(ref, "idx", 0) or 0
        sub = colors.with_ph(color_of(ref, colors))
        if 1 <= idx <= len(colors.theme.lines):
            return stroke_of([], sub, env.scale, colors.theme.lines[idx - 1])
    return None


def _css_border(stroke) -> str:
    if stroke is None:
        return "none"
    style = "dashed" if stroke.dash else "solid"
    return f"{_f(stroke.width)}px {style} {css_color(stroke.paint.color)}"


def render_table(el, tbl, sheet: Sheet, env: Env, place: Placement) -> str:
    x = el.find(P + "xfrm")
    if x is None or tbl is None:
        return ""
    bx, by, bw, bh = _box(x)
    rect = place.rect(bx, by, bw, bh)
    tag, ident, wp, hp = _open(env, el, "table", rect, place)
    s = env.scale
    tpr = tbl.find(A + "tblPr")
    flags = {k: bool(attr_bool(tpr, k, False)) for k in ("firstRow", "lastRow", "firstCol", "lastCol", "bandRow",
                                                          "bandCol")} if tpr is not None else {}
    style_id = tpr.findtext(A + "tableStyleId") if tpr is not None else None
    if style_id is None and tpr is not None and tpr.find(A + "tableStyle") is not None:
        st = tpr.find(A + "tableStyle")
    else:
        st = _table_style(env, style_id)
    if style_id and st is None:
        env.warn("a table uses a built-in table style that isn't saved in the deck; its colours may differ")
    cols = [float(attr_int(g, "w", 0) or 0) * s for g in tbl.findall(A + "tblGrid/" + A + "gridCol")]
    rows = tbl.findall(A + "tr")
    n_rows, n_cols = len(rows), len(cols)
    tbl_fill = None
    if tpr is not None and fill_element(tpr) is not None:
        tbl_fill = paint_of(fill_element(tpr), env.colors)
    html_rows = []
    row_ids = []
    row_texts: Dict[str, str] = {}
    for ri, tr in enumerate(rows):
        h = float(attr_int(tr, "h", 0) or 0) * s
        rid = f"{ident}-r{ri + 1}"
        row_ids.append(rid)
        cells = []
        cell_plain: List[str] = []
        ci = 0
        for tc in tr.findall(A + "tc"):
            if attr_bool(tc, "hMerge", False) or attr_bool(tc, "vMerge", False):
                ci += 1
                continue
            span = attr_int(tc, "gridSpan", 1) or 1
            rspan = attr_int(tc, "rowSpan", 1) or 1
            parts = _cell_parts(ri, ci, n_rows, n_cols, flags) if st is not None else []
            fill = None
            run_extra: Dict = {}
            borders: Dict[str, object] = {}
            for name in parts:
                part = st.find(A + name) if st is not None else None
                if part is None:
                    continue
                tcs = part.find(A + "tcStyle")
                if tcs is not None:
                    f = tcs.find(A + "fill")
                    if f is not None and fill_element(f) is not None:
                        fill = paint_of(fill_element(f), env.colors)
                    fr = tcs.find(A + "fillRef")
                    if fr is not None:
                        fill = fill_ref_paint(fr, env.colors)
                    bdr = tcs.find(A + "tcBdr")
                    if bdr is not None:
                        for side in ("left", "right", "top", "bottom", "insideH", "insideV"):
                            e = bdr.find(A + side)
                            if e is not None:
                                borders[(name, side)] = _ref_line(env, e, env.colors)
                tts = part.find(A + "tcTxStyle")
                if tts is not None:
                    if tts.get("b") is not None:
                        run_extra["b"] = tts.get("b") == "on"
                    if tts.get("i") is not None:
                        run_extra["i"] = tts.get("i") == "on"
                    fref = tts.find(A + "fontRef")
                    if fref is not None and fref.get("idx") in ("major", "minor"):
                        run_extra["latin"] = "+mj-lt" if fref.get("idx") == "major" else "+mn-lt"
                    if fref is not None and len(fref):
                        run_extra["fill"] = fref  # the font's colour, unless the style names one itself
                    for child in tts:
                        if local(child.tag) in ("schemeClr", "srgbClr", "sysClr", "prstClr", "scrgbClr", "hslClr"):
                            run_extra["fill"] = tts
            # borders: style parts in order; edges inside a part's region use its insideH/insideV
            edge = {}
            within = {"left": ci > 0, "right": ci + span < n_cols, "top": ri > 0, "bottom": ri + rspan < n_rows}
            for name in parts:
                for side in ("left", "right", "top", "bottom"):
                    horizontal = side in ("left", "right")
                    if name == "wholeTbl":
                        inner = within[side]
                    elif name in ("firstRow", "lastRow", "band1H", "band2H"):
                        inner = horizontal and within[side]
                    elif name in ("firstCol", "lastCol", "band1V", "band2V"):
                        inner = not horizontal and within[side]
                    else:
                        inner = False
                    key = (name, ("insideV" if horizontal else "insideH") if inner else side)
                    if key in borders:
                        edge[side] = borders[key]
            tcpr = tc.find(A + "tcPr")
            if tcpr is not None:
                f = fill_element(tcpr)
                if f is not None:
                    fill = paint_of(f, env.colors)
                for tagname, side in (("lnL", "left"), ("lnR", "right"), ("lnT", "top"), ("lnB", "bottom")):
                    ln = tcpr.find(A + tagname)
                    if ln is not None:
                        edge[side] = stroke_of([ln], env.colors, s)
            pad = [attr_int(tcpr, k, d) for k, d in (("marT", 45720), ("marR", 91440), ("marB", 45720),
                                                      ("marL", 91440))] if tcpr is not None else \
                [45720, 91440, 45720, 91440]
            anchor = (tcpr.get("anchor") if tcpr is not None else None) or "t"
            # PowerPoint draws cell borders on the cell edges, over the cell; a collapsed CSS border takes half
            # its width out of each cell, so that comes off the padding to keep rows as high as in the deck
            half = [(edge[k].width / 2 if edge.get(k) is not None else 0.0) for k in ("top", "right", "bottom", "left")]
            css = [f"padding:{' '.join(_f(max(0.0, (p or 0) * s - hb)) + 'px' for p, hb in zip(pad, half))}",
                   f"vertical-align:{ {'ctr': 'middle', 'b': 'bottom'}.get(anchor, 'top') }"]
            paint = fill or tbl_fill
            if paint is not None and paint.kind == "solid":
                css.append(f"background:{css_color(paint.color)}")
            for side in ("left", "right", "top", "bottom"):
                if side in edge:
                    css.append(f"border-{side}:{_css_border(edge[side])}")
            style = env.master_text["other"].with_run(run_extra) if run_extra else env.master_text["other"]
            tb = tc.find(A + "txBody")
            if tb is not None:
                style = style.apply(tb.find(A + "lstStyle"))
                tc_ctx = text.TextContext(env.colors, s, env.slide_no, env.fontbook, env.media)
                paras: List[str] = []
                content = text.render_body(tb, style, text.merge_body({}, tb.find(A + "bodyPr")), tc_ctx, None,
                                           f"{rid}-c{ci + 1}", paras)
                c_txt = " ".join(ln.strip() for ln in text.plain_text(tb) if ln.strip())
                if c_txt:
                    cell_plain.append(c_txt)
            else:
                content = ""
            attrs = (f' colspan="{span}"' if span > 1 else "") + (f' rowspan="{rspan}"' if rspan > 1 else "")
            cells.append(f'<td{attrs} style="{html.escape(";".join(css))}">{content}</td>')
            ci += span
        if cell_plain:
            row_texts[rid] = " | ".join(cell_plain)[:240]
        html_rows.append(f'<tr id="{rid}" style="height:{_f(h)}px">{"".join(cells)}</tr>')
    colgroup = "".join(f'<col style="width:{_f(w)}px">' for w in cols)
    env.items[-1].paragraphs = row_ids
    env.items[-1].part_texts = row_texts
    if row_texts:
        env.items[-1].full_text = "; ".join(row_texts.values())[:400]
    if not env.background:
        env.para_map[ident] = row_ids
    table = (f'<table class="pp-tbl" style="width:{_f(sum(cols))}px"><colgroup>{colgroup}</colgroup>'
             f'<tbody>{"".join(html_rows)}</tbody></table>')
    return tag + table + "</div>"
