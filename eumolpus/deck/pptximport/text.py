"""Text bodies: PowerPoint's style inheritance down to every run, written as positioned HTML paragraphs."""

from __future__ import annotations

import datetime
import html
import re
from typing import Dict, List, Optional, Tuple

from . import fonts
from .ooxml import A, attr_bool, attr_int, local
from .styles import Colors, color_of, css_color, css_gradient, paint_of, shadow_of

LEVELS = 9
DEFAULT_SIZE = 1800  # 18 pt
EMU_PER_PT = 12700
DEFAULT_INSETS = (91440, 45720, 91440, 45720)  # left, top, right, bottom

# Bullet characters from symbol fonts, as the Unicode character they show.
WINGDINGS = {0xA7: "▪", 0xA8: "◻", 0x6C: "●", 0x6E: "■", 0x71: "❑", 0x75: "◆", 0x76: "❖", 0xD8: "➢",
             0xFC: "✓", 0xFB: "✗", 0xE0: "→", 0xE8: "➔", 0xF0: "⇨", 0x9F: "•", 0xA1: "○", 0x77: "⬥",
             0x6F: "□", 0x70: "◼", 0xAE: "◈", 0xDF: "⇦", 0x4A: "☺", 0x4C: "☹", 0x3E: "✆", 0x2A: "✉"}
SYMBOL = {0xB7: "•", 0xA8: "♦", 0xAA: "♠", 0xA9: "♥", 0xA7: "♣", 0xAE: "→", 0xDE: "⇒", 0xD6: "√", 0x2D: "−"}


def _symbol_char(ch: str, font: Optional[str]) -> Tuple[str, bool]:
    """(character to show, whether it was mapped away from a symbol font)."""
    if not ch:
        return "•", True
    code = ord(ch[0])
    if 0xF000 <= code <= 0xF0FF:
        code -= 0xF000
    f = (font or "").lower()
    if f.startswith("wingdings"):
        return WINGDINGS.get(code, "•"), True
    if f == "symbol":
        return SYMBOL.get(code, chr(code) if code >= 0x20 else "•"), True
    if 0xF000 <= ord(ch[0]) <= 0xF0FF:
        return "•", True
    return ch, False


# --- style merging ------------------------------------------------------------------------------

def merge_rpr(base: dict, rpr) -> dict:
    if rpr is None:
        return base
    out = dict(base)
    for k in ("sz", "kern", "spc", "baseline"):
        v = attr_int(rpr, k)
        if v is not None:
            out[k] = v
    for k in ("b", "i"):
        v = attr_bool(rpr, k)
        if v is not None:
            out[k] = v
    for k in ("u", "strike", "cap", "lang"):
        if rpr.get(k) is not None:
            out[k] = rpr.get(k)
    for child in rpr:
        k = local(child.tag)
        if k in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill"):
            out["fill"] = child
        elif k in ("latin", "ea", "cs", "sym"):
            if child.get("typeface") is not None:
                out[k] = child.get("typeface")
        elif k == "highlight":
            out["highlight"] = child
        elif k == "effectLst":
            out["effect"] = child
        elif k == "ln":
            out["ln"] = child
        elif k == "hlinkClick":
            out["hlink"] = True
    return out


def merge_ppr(base: dict, ppr) -> dict:
    if ppr is None:
        return base
    out = dict(base)
    for k in ("marL", "marR", "indent", "defTabSz"):
        v = attr_int(ppr, k)
        if v is not None:
            out[k] = v
    for k in ("algn", "fontAlgn"):
        if ppr.get(k) is not None:
            out[k] = ppr.get(k)
    if ppr.get("rtl") is not None:
        out["rtl"] = attr_bool(ppr, "rtl")
    for child in ppr:
        k = local(child.tag)
        if k in ("lnSpc", "spcBef", "spcAft"):
            pct, pts = child.find(A + "spcPct"), child.find(A + "spcPts")
            if pct is not None:
                out[k] = ("pct", attr_int(pct, "val", 100000) or 0)
            elif pts is not None:
                out[k] = ("pts", attr_int(pts, "val", 0) or 0)
        elif k in ("buNone", "buChar", "buAutoNum", "buBlip"):
            if k == "buChar":
                out["bu"] = ("char", child.get("char") or "•")
            elif k == "buAutoNum":
                out["bu"] = ("auto", child.get("type") or "arabicPeriod", attr_int(child, "startAt", 1) or 1)
            elif k == "buBlip":
                out["bu"] = ("blip", child.find(A + "blip"))
            else:
                out["bu"] = ("none",)
        elif k == "buFont":
            out["buFont"] = child.get("typeface")
        elif k == "buFontTx":
            out["buFont"] = None
        elif k == "buClr":
            out["buClr"] = child
        elif k == "buClrTx":
            out["buClr"] = None
        elif k == "buSzPct":
            out["buSz"] = ("pct", attr_int(child, "val", 100000) or 100000)
        elif k == "buSzPts":
            out["buSz"] = ("pts", attr_int(child, "val", 0) or 0)
        elif k == "buSzTx":
            out["buSz"] = None
        elif k == "defRPr":
            out["r"] = merge_rpr(out.get("r", {}), child)
    return out


class ListStyle:
    """Nine paragraph levels, each a merged pPr dict (with its default run properties under "r")."""

    def __init__(self, levels: Optional[List[dict]] = None):
        self.levels = levels or [{"r": {}} for _ in range(LEVELS)]

    def apply(self, lst) -> "ListStyle":
        if lst is None:
            return self
        levels = [dict(lv) for lv in self.levels]
        d = lst.find(A + "defPPr")
        if d is not None:
            levels = [merge_ppr(lv, d) for lv in levels]
        for i in range(LEVELS):
            e = lst.find(A + f"lvl{i + 1}pPr")
            if e is not None:
                levels[i] = merge_ppr(levels[i], e)
        return ListStyle(levels)

    def with_run(self, extra: dict) -> "ListStyle":
        if not extra:
            return self
        return ListStyle([dict(lv, r={**lv.get("r", {}), **extra}) for lv in self.levels])


def merge_body(base: dict, body) -> dict:
    """Merged a:bodyPr attributes and autofit."""
    if body is None:
        return base
    out = dict(base)
    for k, v in body.attrib.items():
        out[k] = v
    for child in body:
        k = local(child.tag)
        if k == "normAutofit":
            out["autofit"] = ("norm", (attr_int(child, "fontScale", 100000) or 100000) / 100000,
                              (attr_int(child, "lnSpcReduction", 0) or 0) / 100000)
        elif k == "spAutoFit":
            out["autofit"] = ("sp", 1.0, 0.0)
        elif k == "noAutofit":
            out["autofit"] = ("none", 1.0, 0.0)
    return out


# --- rendering ------------------------------------------------------------------------------------

class TextContext:
    def __init__(self, colors: Colors, scale: float, slide_no: int, fontbook: "fonts.FontBook", media=None):
        self.media = media  # for picture bullets
        self.colors = colors
        self.scale = scale
        self.slide_no = slide_no
        self.fontbook = fontbook


def _px(emu: float, scale: float) -> float:
    return emu * scale


def _f(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def body_has_text(txbody) -> bool:
    if txbody is None:
        return False
    for p in txbody.findall(A + "p"):
        for r in p:
            if local(r.tag) in ("r", "fld") and (r.findtext(A + "t") or "").strip():
                return True
    return False


def plain_text(txbody) -> List[str]:
    out = []
    for p in (txbody.findall(A + "p") if txbody is not None else []):
        parts = []
        for r in p:
            k = local(r.tag)
            if k in ("r", "fld"):
                parts.append(r.findtext(A + "t") or "")
            elif k == "br":
                parts.append(" ")
        out.append("".join(parts))
    return out


def _roman(n: int) -> str:
    vals = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
            (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


def _alpha(n: int) -> str:
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s


def autonum(kind: str, n: int) -> str:
    if kind.startswith("arabic"):
        core = str(n)
    elif kind.startswith("alphaLc"):
        core = _alpha(n)
    elif kind.startswith("alphaUc"):
        core = _alpha(n).upper()
    elif kind.startswith("romanLc"):
        core = _roman(n)
    elif kind.startswith("romanUc"):
        core = _roman(n).upper()
    elif kind.startswith("circleNum"):
        core = chr(0x2460 + n - 1) if 1 <= n <= 20 else str(n)
        return core
    else:
        core = str(n)
    if kind.endswith("ParenBoth"):
        return f"({core})"
    if kind.endswith("ParenR"):
        return f"{core})"
    if kind.endswith("Period"):
        return f"{core}."
    if kind.endswith("Minus"):
        return f"- {core} -"
    return core


def run_css(r: dict, tc: TextContext, font_scale: float, hlink_default: bool = False) -> Dict[str, str]:
    """CSS declarations for merged run properties."""
    d: Dict[str, str] = {}
    size_pt = (r.get("sz") or DEFAULT_SIZE) / 100 * font_scale
    size = size_pt * EMU_PER_PT * tc.scale
    face = tc.colors.theme.font(r.get("latin")) or tc.colors.theme.minor.get("latin") or "Calibri"
    weight, stack = tc.fontbook.use(face, bool(r.get("b")), bool(r.get("i")))
    base = r.get("baseline") or 0
    if base:
        d["vertical-align"] = f"{_f(size * base / 100000)}px"
        size *= 2 / 3
    d["font-family"] = stack
    d["font-size"] = f"{_f(size)}px"
    d["font-weight"] = "700" if r.get("b") else str(weight)
    d["font-style"] = "italic" if r.get("i") else "normal"
    fill = r.get("fill")
    if hlink_default and r.get("hlink"):
        hl = tc.colors.theme.colors.get(tc.colors.clrmap.get("hlink", "hlink"))
        d["color"] = css_color(color_of(hl, tc.colors) if hl is not None else (5, 99, 193, 1.0))
    elif fill is not None:
        if local(fill.tag) == "gradFill":
            p = paint_of(fill, tc.colors)
            if p is not None and p.kind == "grad":
                d["background"] = css_gradient(p, 100, 100)
                d["-webkit-background-clip"] = "text"
                d["background-clip"] = "text"
                d["color"] = "transparent"
        elif local(fill.tag) == "noFill":
            d["color"] = "transparent"
        else:
            c = color_of(fill, tc.colors)
            d["color"] = css_color(c)
    else:
        d["color"] = css_color(color_of(tc.colors.theme.colors.get(tc.colors.clrmap.get("tx1", "dk1")), tc.colors)
                               or (0, 0, 0, 1.0))
    deco = []
    u = r.get("u")
    if u and u != "none" or (r.get("hlink") and hlink_default):
        deco.append("underline")
    s = r.get("strike")
    if s and s != "noStrike":
        deco.append("line-through")
    d["text-decoration"] = " ".join(deco) if deco else "none"
    if u in ("dbl",) or s == "dblStrike":
        d["text-decoration-style"] = "double"
    elif u and ("dot" in u.lower()):
        d["text-decoration-style"] = "dotted"
    elif u and ("dash" in u.lower()):
        d["text-decoration-style"] = "dashed"
    elif u and "wavy" in u.lower():
        d["text-decoration-style"] = "wavy"
    spc = r.get("spc") or 0
    d["letter-spacing"] = f"{_f(spc / 100 * EMU_PER_PT * tc.scale)}px" if spc else "normal"
    cap = r.get("cap")
    d["text-transform"] = "uppercase" if cap == "all" else "none"
    d["font-variant-caps"] = "small-caps" if cap == "small" else "normal"
    kern = r.get("kern")
    d["font-kerning"] = "normal" if kern is not None and kern > 0 and size_pt * 100 >= kern else "none"
    hl = r.get("highlight")
    if hl is not None:
        c = color_of(hl, tc.colors)
        if c:
            d["background-color"] = css_color(c)
    sh = shadow_of(r.get("effect"), tc.colors, tc.scale)
    if sh:
        d["text-shadow"] = f"{_f(sh[0])}px {_f(sh[1])}px {_f(sh[2])}px {css_color(sh[3])}"
    ln = r.get("ln")
    if ln is not None and ln.get("w") is not None:
        lf = color_of(ln.find(A + "solidFill"), tc.colors)
        if lf is not None:
            d["-webkit-text-stroke"] = f"{_f(max(0.5, (attr_int(ln, 'w', 0) or 0) * tc.scale))}px {css_color(lf)}"
    return d


def _style(d: Dict[str, str]) -> str:
    return html.escape(";".join(f"{k}:{v}" for k, v in d.items()))


def _diff(d: Dict[str, str], base: Dict[str, str]) -> Dict[str, str]:
    return {k: v for k, v in d.items() if base.get(k) != v}


def render_body(txbody, style: ListStyle, body: dict, tc: TextContext,
                rect: Optional[Tuple[float, float, float, float]], pid: str, para_ids: List[str],
                shape_rot: float = 0.0, text_rot_override: Optional[float] = None,
                para_texts: Optional[Dict[str, str]] = None,
                para_indices: Optional[Dict[int, str]] = None) -> str:
    """HTML for a text body inside a box (left, top, right, bottom px, relative to the shape).

    Without a box (rect None) only the paragraphs are returned, for a table cell that places them itself.
    """
    flow = rect is None
    rect = rect or (0.0, 0.0, 0.0, 0.0)
    l_in, t_in, r_in, b_in = (attr_int_dict(body, k, d) for k, d in zip(("lIns", "tIns", "rIns", "bIns"),
                                                                       DEFAULT_INSETS))
    s = tc.scale
    left, top, right, bottom = rect
    w, h = max(0.0, right - left), max(0.0, bottom - top)
    anchor = body.get("anchor") or "t"
    anchor_ctr = body.get("anchorCtr") in ("1", "true")
    wrap = body.get("wrap") != "none"
    autofit = body.get("autofit") or ("none", 1.0, 0.0)
    font_scale, ln_reduce = (autofit[1], autofit[2]) if autofit[0] == "norm" else (1.0, 0.0)
    vert = body.get("vert") or "horz"
    box_w, box_h = (h, w) if vert in ("vert", "vert270", "eaVert", "wordArtVert") else (w, h)
    css = {
        "left": f"{_f(left + (w - box_w) / 2)}px", "top": f"{_f(top + (h - box_h) / 2)}px",
        "width": f"{_f(box_w)}px", "height": f"{_f(box_h)}px",
        "padding": f"{_f(t_in * s)}px {_f(r_in * s)}px {_f(b_in * s)}px {_f(l_in * s)}px",
        "justify-content": {"ctr": "center", "b": "flex-end", "just": "center", "dist": "space-between"}.get(
            anchor, "flex-start"),
    }
    if anchor_ctr:
        css["align-items"] = "center"
    rot_deg = 0.0
    if vert in ("vert", "eaVert", "wordArtVert"):
        rot_deg += 90.0
    elif vert == "vert270":
        rot_deg += 270.0
    if body.get("rot") is not None:
        rot_deg += attr_int_dict(body, "rot", 0) / 60000.0
    if body.get("upright") in ("1", "true") and shape_rot:
        rot_deg -= shape_rot
    if text_rot_override is not None:
        rot_deg += text_rot_override
    if abs(rot_deg % 360.0) > 1e-3:
        css["transform"] = f"rotate({_f(rot_deg)}deg)"
    cols = attr_int_dict(body, "numCol", 1)
    if cols and cols > 1:
        css["display"] = "block"
        css["column-count"] = str(cols)
        css["column-gap"] = f"{_f(attr_int_dict(body, 'spcCol', 0) * s)}px"
    out: List[str] = []
    counters: Dict[int, int] = {}
    paragraphs = txbody.findall(A + "p")
    for n, p in enumerate(paragraphs):
        ppr = p.find(A + "pPr")
        lvl = min(LEVELS - 1, max(0, attr_int(ppr, "lvl", 0) or 0)) if ppr is not None else 0
        para = merge_ppr(style.levels[lvl], ppr)
        base_r = para.get("r", {})
        runs = []
        for r in p:
            k = local(r.tag)
            if k == "r":
                runs.append(("r", merge_rpr(base_r, r.find(A + "rPr")), r.findtext(A + "t") or "", r.find(A + "rPr")))
            elif k == "fld":
                ftype = r.get("type") or ""
                text = r.findtext(A + "t") or ""
                if ftype == "slidenum":
                    text = str(tc.slide_no)
                elif ftype.startswith("datetime"):
                    rpr = r.find(A + "rPr")
                    text = today_like(text, rpr.get("lang") if rpr is not None else None)
                runs.append(("r", merge_rpr(base_r, r.find(A + "rPr")), text, r.find(A + "rPr")))
            elif k == "br":
                runs.append(("br", merge_rpr(base_r, r.find(A + "rPr")), "", None))
        end = merge_rpr(base_r, p.find(A + "endParaRPr"))
        text_runs = [x for x in runs if x[0] == "r" and x[2]]
        sizes = [(x[1].get("sz") or DEFAULT_SIZE) for x in text_runs] or [end.get("sz") or DEFAULT_SIZE]
        size_px = max(sizes) / 100 * font_scale * EMU_PER_PT * s
        first = text_runs[0][1] if text_runs else end
        # the paragraph carries its first run's font at the line's largest size: that sets each line's box,
        # and runs (line-height 0) can't stretch it, like in PowerPoint
        pcss_runs = run_css(first, tc, font_scale)
        pcss_runs["font-size"] = f"{_f(size_px)}px"
        face = tc.colors.theme.font(first.get("latin")) or tc.colors.theme.minor.get("latin") or "Calibri"
        natural = fonts.LINE * size_px
        lns = para.get("lnSpc", ("pct", 100000))
        if lns[0] == "pct":
            pct = max(0.0, lns[1] / 100000 - ln_reduce)
            line = pct * natural
        else:
            line = lns[1] / 100 * EMU_PER_PT * s
        # PowerPoint puts more (or less) space above the text, the descent stays; CSS centres the glyphs
        asc, desc = tc.fontbook.metrics(face)
        shift = (line - natural * desc / (asc + desc)) - ((line - (asc + desc) * size_px) / 2 + asc * size_px)
        pcss: Dict[str, str] = {}
        algn = para.get("algn") or "l"
        pcss["text-align"] = {"ctr": "center", "r": "right", "just": "justify", "dist": "justify",
                              "justLow": "justify", "thaiDist": "justify"}.get(algn, "left")
        if algn == "dist":
            pcss["text-align-last"] = "justify"
        mar_l, indent = para.get("marL", 0) * s, para.get("indent", 0) * s
        if mar_l:
            pcss["margin-left"] = f"{_f(mar_l)}px"
        if para.get("marR"):
            pcss["margin-right"] = f"{_f(para['marR'] * s)}px"
        if indent:
            pcss["text-indent"] = f"{_f(indent)}px"
        pcss["line-height"] = f"{_f(line)}px"
        if abs(shift) >= 0.05:
            pcss["top"] = f"{_f(shift)}px"
        for key, prop in (("spcBef", "margin-top"), ("spcAft", "margin-bottom")):
            if (key == "spcBef" and n == 0) or (key == "spcAft" and n == len(paragraphs) - 1):
                continue  # not at the edges of a text box: it would move anchored text off its place
            v = para.get(key)
            if v:
                px = v[1] / 100 * EMU_PER_PT * s if v[0] == "pts" else v[1] / 100000 * natural
                if px:
                    pcss[prop] = f"{_f(px * (1 - ln_reduce) if v[0] == 'pct' else px)}px"
        if not wrap:
            pcss["white-space"] = "pre"
            pcss["align-self"] = {"ctr": "center", "r": "flex-end"}.get(algn, "flex-start")
        tab = para.get("defTabSz") or 914400
        pcss["tab-size"] = f"{_f(tab * s)}px"
        pcss.update(pcss_runs)
        # bullet / number
        bullet = ""
        bu = para.get("bu", ("none",))
        if text_runs and bu[0] != "none":
            if bu[0] == "auto":
                for k in [k for k in counters if k > lvl]:
                    del counters[k]
                counters[lvl] = counters.get(lvl, bu[2] - 1) + 1
                label = autonum(bu[1], counters[lvl])
                bu_font = para.get("buFont")
            elif bu[0] == "blip":
                counters.pop(lvl, None)
                bu_font, label = None, "•"
            else:
                counters.pop(lvl, None)
                bu_font = para.get("buFont")
                label, mapped = _symbol_char(bu[1], tc.colors.theme.font(bu_font))
                if mapped:
                    bu_font = None
            bcss: Dict[str, str] = {"display": "inline-block", "text-indent": "0", "text-decoration": "none"}
            if indent < 0:
                bcss["min-width"] = f"{_f(-indent)}px"
            else:
                bcss["padding-right"] = f"{_f(size_px * 0.3)}px"
            fr = first
            bsz = para.get("buSz")
            bsize = (fr.get("sz") or DEFAULT_SIZE) / 100 * font_scale * EMU_PER_PT * s
            if bsz and bsz[0] == "pct":
                bsize *= bsz[1] / 100000
            elif bsz and bsz[0] == "pts":
                bsize = bsz[1] / 100 * EMU_PER_PT * s
            bcss["font-size"] = f"{_f(bsize)}px"
            if bu_font:
                face_b = tc.colors.theme.font(bu_font) or face
                _, stack = tc.fontbook.use(face_b, False, False)
                bcss["font-family"] = stack
                bcss["font-weight"] = "400"
                bcss["font-style"] = "normal"
            bc = para.get("buClr")
            if bc is not None:
                c = color_of(bc, tc.colors)
                if c:
                    bcss["color"] = css_color(c)
            else:
                rc = run_css(fr, tc, font_scale)
                if rc.get("color") != pcss.get("color"):
                    bcss["color"] = rc["color"]
            inner = html.escape(label)
            if bu[0] == "blip":
                href = None
                if tc.media is not None and bu[1] is not None:
                    href = tc.media.blip_href(tc.media.part_of(bu[1]))(bu[1])
                if href:  # a picture bullet is about as high as a capital letter, standing just above the baseline
                    inner = (f'<img src="{html.escape(href)}" alt="" style="height:{_f(bsize * 0.68)}px;width:auto;'
                             f'vertical-align:{_f(bsize * 0.09)}px">')
            bullet = f'<span class="pp-bu" style="{_style(bcss)}">{inner}</span>'
        else:
            if not text_runs:
                pass
            elif bu[0] == "none":
                counters.pop(lvl, None)
        body_html = []
        for kind, r, txt, _raw in runs:
            if kind == "br":
                body_html.append("<br>")
                continue
            if not txt:
                continue
            d = _diff(run_css(r, tc, font_scale, hlink_default=True), pcss)
            esc = html.escape(txt, quote=False)
            body_html.append(f'<span style="{_style(d)}">{esc}</span>' if d else esc)
        if not text_runs:
            body_html = ["<br>"]
        elif runs and runs[-1][0] == "br":
            body_html.append("<br>")
        ident = ""
        if text_runs:
            ident = f"{pid}-p{len(para_ids) + 1}"
            para_ids.append(ident)
            if para_texts is not None:
                p_plain = re.sub(r"\s+", " ", "".join(t for k, _, t, _ in runs if k == "r")).strip()
                para_texts[ident] = p_plain
            if para_indices is not None:
                para_indices[n] = ident
        attrs = f' id="{ident}"' if ident else ""
        out.append(f'<p{attrs} style="{_style(pcss)}">{bullet}{"".join(body_html)}</p>')
    if flow:
        return "".join(out)
    return f'<div class="pp-t" style="{_style(css)}">{"".join(out)}</div>'


DATE_RE = re.compile(r"^(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})$")


def today_like(saved: str, lang: Optional[str], today: Optional[datetime.date] = None) -> str:
    """A date field the way PowerPoint shows it: today's date, in the format of the date saved with it."""
    m = DATE_RE.match(saved.strip())
    if not m:
        return saved
    d = today or datetime.date.today()
    first, sep, second, year = m.groups()
    month_first = (lang or "").lower() in ("en-us", "en-ph", "en-bz", "es-us", "fil-ph") or (
        sep == "/" and int(second) > 12)
    a, b = (d.month, d.day) if month_first else (d.day, d.month)
    y = f"{d.year:04d}" if len(year) == 4 else f"{d.year % 100:02d}"
    return f"{a:0{len(first)}d}{sep}{b:0{len(second)}d}{sep}{y}"


def attr_int_dict(body: dict, key: str, default: int) -> int:
    v = body.get(key)
    if v is None:
        return default
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default
