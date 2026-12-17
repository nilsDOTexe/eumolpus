"""Charts drawn from their data as SVG: column, bar, line, area, scatter, pie and doughnut.

PowerPoint stores no picture of a chart, so it is drawn again: the plot area where PowerPoint saved it, the
series colours, axes, gridlines, labels and legend in the chart's own fonts. Each series is its own <g id> so it
can be animated (bars growing, a line drawing itself).
"""

from __future__ import annotations

import html
import math
from typing import Dict, List, Optional, Tuple

from .ooxml import A, C, P, R, attr_bool, attr_int, local
from .shapes import Env, Placement, Sheet, _box, _f, _open
from .styles import Colors, Paint, clrmap_of, color_of, css_color, fill_element, paint_of, stroke_of
from .text import DEFAULT_SIZE, EMU_PER_PT, merge_rpr

GROUPS = ("barChart", "bar3DChart", "lineChart", "line3DChart", "areaChart", "area3DChart", "pieChart",
          "pie3DChart", "doughnutChart", "ofPieChart", "scatterChart", "radarChart", "bubbleChart")
GRID = (217, 217, 217, 1.0)
TEXT = (89, 89, 89, 1.0)


def _v(el, tag, default=None):
    e = el.find(C + tag) if el is not None else None
    return e.get("val") if e is not None and e.get("val") is not None else default


def _cache(ref) -> List[Optional[str]]:
    if ref is None:
        return []
    cache = None
    for path in ("numRef/" + C + "numCache", "strRef/" + C + "strCache", "numLit", "strLit",
                 "multiLvlStrRef/" + C + "multiLvlStrCache/" + C + "lvl"):
        cache = ref.find(C + path)
        if cache is not None:
            break
    if cache is None:
        return []
    n = attr_int(cache.find(C + "ptCount"), "val", 0) or 0
    pts = cache.findall(C + "pt")
    n = max(n, max((attr_int(p, "idx", 0) or 0) + 1 for p in pts) if pts else 0)
    out: List[Optional[str]] = [None] * n
    for p in pts:
        out[attr_int(p, "idx", 0) or 0] = p.findtext(C + "v")
    return out


def _fmt_code(ref) -> str:
    if ref is None:
        return "General"
    fc = ref.find(".//" + C + "formatCode")
    return fc.text if fc is not None and fc.text else "General"


class Fmt:
    def __init__(self, lang: str):
        self.comma = (lang or "").lower()[:2] in ("de", "fr", "it", "es", "nl", "pt", "da", "sv", "nb", "fi",
                                                   "pl", "cs", "ru", "tr")

    def num(self, v: float, code: str = "General") -> str:
        code = code or "General"
        pct = "%" in code
        if pct:
            v *= 100
        decimals = 0
        if "." in code:
            decimals = len(code.split(".", 1)[1].split("%")[0].split(";")[0].rstrip('"_ ').replace("#", "0"))
            decimals = min(decimals, 6)
        if code == "General":
            s = f"{v:.10g}"
            if "e" in s:
                s = f"{v:.4g}"
            if self.comma:
                s = s.replace(".", ",")
            return s
        thousands = "," in code.split(".")[0]
        s = f"{v:,.{decimals}f}" if thousands else f"{v:.{decimals}f}"
        if self.comma:
            s = s.replace(",", "\0").replace(".", ",").replace("\0", ".")
        return s + ("%" if pct else "")


class Txt:
    def __init__(self, size: float, color: str, stack: str, bold: bool = False):
        self.size, self.color, self.stack, self.bold = size, color, stack, bold

    def attrs(self, anchor: str = "middle", baseline: str = "central") -> str:
        return (f'font-family="{self.stack}" font-size="{_f(self.size)}" fill="{self.color}" text-anchor="{anchor}" '
                f'dominant-baseline="{baseline}"' + (' font-weight="700"' if self.bold else ""))

    def width(self, s: str) -> float:
        return len(s) * self.size * 0.55


def _txt(env: Env, colors: Colors, base: dict, txpr, default_sz: int, default_color=TEXT) -> Txt:
    r = dict(base)
    if txpr is not None:
        for p in txpr.findall(A + "p"):
            ppr = p.find(A + "pPr")
            if ppr is not None:
                r = merge_rpr(r, ppr.find(A + "defRPr"))
            r = merge_rpr(r, p.find(A + "endParaRPr"))
    sz = r.get("sz") or default_sz
    fill = r.get("fill")
    c = color_of(fill, colors) if fill is not None else None
    face = colors.theme.font(r.get("latin")) or colors.theme.minor.get("latin") or "Calibri"
    _, stack = env.fontbook.use(face, bool(r.get("b")), False)
    return Txt(sz / 100 * EMU_PER_PT * env.scale, css_color(c or default_color), stack, bool(r.get("b")))


def _rich(title) -> str:
    if title is None:
        return ""
    rich = title.find(C + "tx/" + C + "rich")
    if rich is not None:
        return " ".join("".join(t.text or "" for t in p.iter(A + "t")) for p in rich.findall(A + "p")).strip()
    ref = title.find(C + "tx/" + C + "strRef")
    if ref is not None:
        vals = _cache(ref)
        return vals[0] or "" if vals else ""
    return ""


def _series_paint(ser, idx: int, colors: Colors, kind: str) -> Tuple[Optional[Paint], Optional[object]]:
    sppr = ser.find(C + "spPr") if ser is not None else None
    fill = paint_of(fill_element(sppr), colors) if sppr is not None and fill_element(sppr) is not None else None
    ln = sppr.find(A + "ln") if sppr is not None else None
    if fill is None:
        fill = Paint("solid", _accent(idx, colors))
    return fill, ln


def _accent(idx: int, colors: Colors):
    name = f"accent{idx % 6 + 1}"
    base = color_of(colors.theme.colors.get(name), colors) or (68, 114, 196, 1.0)
    rnd = idx // 6
    if rnd == 0:
        return base
    k = [0.6, 1.4, 0.8, 1.2][(rnd - 1) % 4]  # darker / lighter rounds, like PowerPoint's colour variations
    if k < 1:
        return (base[0] * k, base[1] * k, base[2] * k, 1.0)
    return tuple(min(255.0, c + (255 - c) * (k - 1)) for c in base[:3]) + (1.0,)


def _nice(lo: float, hi: float, max_ticks: int) -> Tuple[float, float, float]:
    """(min, max, major unit) like Excel picks them: zero-based unless the data sits far from zero, 5 %
    headroom beyond the data, and the smallest 1-2-5 unit that gives at most max_ticks intervals."""
    if lo > 0 and lo < hi * 5 / 6:
        lo = 0.0
    if hi < 0 and hi > lo * 5 / 6:
        hi = 0.0
    if hi == lo:
        hi = lo + (abs(lo) or 1)
    span = hi - lo
    if hi > 0:
        hi += span * 0.05
    if lo < 0:
        lo -= span * 0.05
    span = hi - lo
    mag = 10 ** math.floor(math.log10(span))
    step = mag
    for m in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10):
        step = m * mag
        if math.ceil(hi / step - 1e-9) - math.floor(lo / step + 1e-9) <= max_ticks:
            break
    return math.floor(lo / step + 1e-9) * step, math.ceil(hi / step - 1e-9) * step, step


def render_chart(el, gd, sheet: Sheet, env: Env, place: Placement) -> str:
    chart_ref = gd.find(C + "chart")
    part = env.pkg.part_of(el)
    cpart = env.pkg.target(part, chart_ref.get(R + "id") if chart_ref is not None else None)
    x = el.find(P + "xfrm")
    if not cpart or not env.pkg.has(cpart) or x is None:
        env.warn("a chart without data is left out")
        return ""
    bx, by, bw, bh = _box(x)
    rect = place.rect(bx, by, bw, bh)
    tag, ident, W, H = _open(env, el, "chart", rect, place)
    cs = env.pkg.xml(cpart)
    colors = env.colors
    ovr = cs.find(C + "clrMapOvr")
    if ovr is not None:
        colors = Colors(colors.theme, clrmap_of(ovr, colors.clrmap))
    lang = _v(cs, "lang", "en-US") or "en-US"
    fmt = Fmt(lang)
    chart = cs.find(C + "chart")
    base_txt = _txt(env, colors, {}, cs.find(C + "txPr"), 1000)
    base_r: dict = {}
    if cs.find(C + "txPr") is not None:
        for p in cs.find(C + "txPr").findall(A + "p"):
            ppr = p.find(A + "pPr")
            if ppr is not None:
                base_r = merge_rpr(base_r, ppr.find(A + "defRPr"))
    s = env.scale
    pad = 0.1 * 914400 * s
    svg: List[str] = []
    area_sppr = cs.find(C + "spPr")
    if area_sppr is not None:
        p = paint_of(fill_element(area_sppr), colors) if fill_element(area_sppr) is not None else None
        st = stroke_of([area_sppr.find(A + "ln")], colors, s) if area_sppr.find(A + "ln") is not None else None
        if (p and p.kind == "solid") or st:
            svg.append(f'<rect x="0" y="0" width="{_f(W)}" height="{_f(H)}" '
                       f'fill="{css_color(p.color) if p and p.kind == "solid" else "none"}"'
                       + (f' stroke="{css_color(st.paint.color)}" stroke-width="{_f(st.width)}"' if st else "")
                       + "/>")
    top, bottom, left, right = pad, H - pad, pad, W - pad
    plot = chart.find(C + "plotArea") if chart is not None else None
    if plot is None:
        env.warn("a chart without a plot area is left out")
        return ""
    groups = [g for g in plot if local(g.tag) in GROUPS]
    if not groups:
        env.warn("a chart of an unsupported type is left out")
        return ""
    # title
    title = chart.find(C + "title")
    auto_deleted = attr_bool(chart.find(C + "autoTitleDeleted"), "val", False)
    all_ser = [ser for g in groups for ser in g.findall(C + "ser")]
    title_text = _rich(title) if title is not None else ""
    # without a title of its own, a chart with one series shows that series' name, unless that was deleted
    if not title_text and len(all_ser) == 1 and (title is not None or not auto_deleted):
        names = _cache(all_ser[0].find(C + "tx"))
        title_text = names[0] if names and names[0] else ""
    if title_text:
        tsrc = None
        if title is not None:
            tsrc = title.find(C + "txPr") if title.find(C + "txPr") is not None else title.find(C + "tx/" + C + "rich")
        # a title PowerPoint makes up is bold and a little larger than the chart's text
        tbase = dict(base_r, b=base_r.get("b", True))
        if base_r.get("sz"):
            tbase["sz"] = round(base_r["sz"] * 1.2)
        tt = _txt(env, colors, tbase, tsrc, 1400)
        svg.append(f'<text x="{_f(W / 2)}" y="{_f(top + tt.size * 0.6)}" {tt.attrs()}>{html.escape(title_text)}</text>')
        top += tt.size * 1.4
    # legend
    legend = chart.find(C + "legend")
    first_kind = local(groups[0].tag)
    pie_like = first_kind in ("pieChart", "pie3DChart", "doughnutChart", "ofPieChart")
    entries: List[Tuple[str, str]] = []
    if legend is not None:
        if pie_like and all_ser:
            ser = all_ser[0]
            cats = _cache(ser.find(C + "cat"))
            vals = _cache(ser.find(C + "val"))
            for i in range(max(len(cats), len(vals))):
                entries.append((cats[i] if i < len(cats) and cats[i] else str(i + 1), _point_color(ser, i, colors, True)))
        else:
            for i, ser in enumerate(all_ser):
                name = (_cache(ser.find(C + "tx")) or [None])[0] or f"Series {i + 1}"
                fill, ln = _series_paint(ser, attr_int(ser.find(C + "idx"), "val", i) or i, colors, "")
                col = css_color(fill.color) if fill and fill.kind == "solid" else "#888"
                if local(groups[0].tag) in ("lineChart", "scatterChart") and ln is not None:
                    st = stroke_of([ln], colors, s)
                    col = css_color(st.paint.color) if st else col
                entries.append((name, col))
        deleted = {attr_int(le.find(C + "idx"), "val", -1) for le in legend.findall(C + "legendEntry")
                   if attr_bool(le.find(C + "delete"), "val", False)}
        entries = [e for i, e in enumerate(entries) if i not in deleted]
    lt = _txt(env, colors, base_r, legend.find(C + "txPr") if legend is not None else None, 900)
    if entries:
        pos = _v(legend, "legendPos", "r")
        overlay = attr_bool(legend.find(C + "overlay"), "val", False)
        box = lt.size * 0.7
        gap = lt.size * 0.5
        lg = [f'<g id="{ident}-legend">']
        if pos in ("r", "l", "tr"):
            wmax = max(lt.width(t) for t, _ in entries) + box + gap
            lh = lt.size * 1.5
            total = lh * len(entries)
            x0 = right - wmax if pos != "l" else left
            y0 = (top + bottom) / 2 - total / 2 if pos != "tr" else top
            for i, (t, col) in enumerate(entries):
                yy = y0 + i * lh + lh / 2
                lg.append(f'<rect x="{_f(x0)}" y="{_f(yy - box / 2)}" width="{_f(box)}" height="{_f(box)}" fill="{col}"/>')
                lg.append(f'<text x="{_f(x0 + box + gap)}" y="{_f(yy)}" {lt.attrs("start")}>{html.escape(t)}</text>')
            if overlay:
                pass  # the legend lies over the plot, which keeps the whole frame
            elif pos == "l":
                left += wmax + pad
            else:
                right -= wmax + pad
        else:
            widths = [lt.width(t) + box + gap * 3 for t, _ in entries]
            total = sum(widths)
            xx = (left + right) / 2 - total / 2
            yy = bottom - lt.size * 0.7 if pos == "b" else top + lt.size * 0.7
            for (t, col), w in zip(entries, widths):
                lg.append(f'<rect x="{_f(xx)}" y="{_f(yy - box / 2)}" width="{_f(box)}" height="{_f(box)}" fill="{col}"/>')
                lg.append(f'<text x="{_f(xx + box + gap)}" y="{_f(yy)}" {lt.attrs("start")}>{html.escape(t)}</text>')
                xx += w
            if overlay:
                pass
            elif pos == "b":
                bottom -= lt.size * 1.8
            else:
                top += lt.size * 1.8
        lg.append("</g>")
        svg += lg
    # plot area: where PowerPoint saved it, if it did
    ml = plot.find(C + "layout/" + C + "manualLayout")
    inner_given = False
    if ml is not None and _v(ml, "xMode", "factor") == "edge" and _v(ml, "yMode", "factor") == "edge":
        try:
            fx, fy = float(_v(ml, "x", "0")), float(_v(ml, "y", "0"))
            fw, fh = float(_v(ml, "w", "1")), float(_v(ml, "h", "1"))
            left, top, right, bottom = fx * W, fy * H, (fx + fw) * W, (fy + fh) * H
            inner_given = _v(ml, "layoutTarget", "outer") == "inner"
        except ValueError:
            pass
    series_html: List[str] = []
    ser_ids: List[str] = []
    meta_series: List[Dict[str, object]] = []
    meta_cats: List[str] = []
    if pie_like:
        chart_kind = "doughnut" if first_kind == "doughnutChart" else "pie"
        _pie(groups[0], left, top, right, bottom, colors, env, fmt, base_r, ident, series_html, ser_ids,
             meta_cats, meta_series)
    else:
        horizontal = _v(groups[0], "barDir", "col") == "bar" and first_kind in ("barChart", "bar3DChart")
        chart_kind = ("bar" if horizontal else "column") if first_kind in ("barChart", "bar3DChart") else (
            "line" if first_kind in ("lineChart", "line3DChart") else
            "area" if first_kind in ("areaChart", "area3DChart") else
            "scatter" if first_kind == "scatterChart" else "radar")
        _xy(groups, plot, left, top, right, bottom, inner_given, colors, env, fmt, base_r, ident, svg, series_html,
            ser_ids, meta_cats, meta_series)
    item = env.items[-1]
    item.paragraphs = ser_ids
    item.chart_info = {
        "kind": chart_kind,
        "title": title_text,
        "categories": meta_cats[:24],
        "series": meta_series,
    }
    part_texts: Dict[str, str] = {}
    for ms in meta_series:
        sid = str(ms["id"])
        sname = str(ms.get("name") or sid)
        vals = ms.get("values") or []
        vpreview = ", ".join(str(v) for v in vals[:8]) + ("…" if len(vals) > 8 else "")
        part_texts[sid] = f"{sname} ({chart_kind}: {vpreview})" if vpreview else f"{sname} ({chart_kind})"
    item.part_texts = part_texts
    if not item.label:
        item.label = f"{title_text} ({chart_kind} chart)" if title_text else f"{chart_kind} chart"
    item.full_text = (f"{title_text} · " if title_text else "") + f"{chart_kind} chart: " + "; ".join(part_texts.values())
    item.full_text = item.full_text[:400]
    if not env.background:
        env.para_map[ident] = ser_ids
    body = "".join(svg + series_html)
    return (tag + f'<svg class="pp-s" width="{_f(W)}" height="{_f(H)}" viewBox="0 0 {_f(W)} {_f(H)}">{body}</svg>'
            + "</div>")


def _point_color(ser, i: int, colors: Colors, vary: bool) -> str:
    for dpt in ser.findall(C + "dPt"):
        if attr_int(dpt.find(C + "idx"), "val", -1) == i:
            sppr = dpt.find(C + "spPr")
            p = paint_of(fill_element(sppr), colors) if sppr is not None and fill_element(sppr) is not None else None
            if p is not None and p.kind == "solid":
                return css_color(p.color)
    if vary:
        return css_color(_accent(i, colors))
    fill, _ = _series_paint(ser, attr_int(ser.find(C + "idx"), "val", 0) or 0, colors, "")
    return css_color(fill.color) if fill and fill.kind == "solid" else "#888"


def _labels_on(group, ser) -> Tuple[bool, bool, bool, Optional[object]]:
    """(value, percent, category) labels for a series, and the dLbls element that decided it."""
    for d in (ser.find(C + "dLbls"), group.find(C + "dLbls")):
        if d is None:
            continue
        if attr_bool(d.find(C + "delete"), "val", False):
            return False, False, False, d
        return (bool(attr_bool(d.find(C + "showVal"), "val", False)),
                bool(attr_bool(d.find(C + "showPercent"), "val", False)),
                bool(attr_bool(d.find(C + "showCatName"), "val", False)), d)
    return False, False, False, None


def _num(v) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def _pie(group, left, top, right, bottom, colors: Colors, env: Env, fmt: Fmt, base_r: dict, ident: str,
         out: List[str], ids: List[str], meta_cats: Optional[List[str]] = None,
         meta_series: Optional[List[Dict[str, object]]] = None) -> None:
    sers = group.findall(C + "ser")
    if not sers:
        return
    ser = sers[0]
    vals = [_num(v) or 0.0 for v in _cache(ser.find(C + "val"))]
    cats = _cache(ser.find(C + "cat"))
    if meta_cats is not None:
        meta_cats.extend((c or str(i + 1)) for i, c in enumerate(cats))
    total = sum(v for v in vals if v > 0) or 1.0
    cx, cy = (left + right) / 2, (top + bottom) / 2
    r = max(1.0, min(right - left, bottom - top) / 2)
    doughnut = local(group.tag) == "doughnutChart"
    hole = (attr_int(group.find(C + "holeSize"), "val", 50) or 50) / 100 if doughnut else 0.0
    ang = (attr_int(group.find(C + "firstSliceAng"), "val", 0) or 0) - 90.0
    vary = attr_bool(group.find(C + "varyColors"), "val", True)
    show_val, show_pct, show_cat, dl = _labels_on(group, ser)
    lt = _txt(env, colors, base_r, dl.find(C + "txPr") if dl is not None else None, 900)
    sid = f"{ident}-s1"
    ids.append(sid)
    if meta_series is not None:
        sname = (_cache(ser.find(C + "tx")) or [None])[0] or "Slices"
        pairs = [f"{cats[i] if i < len(cats) and cats[i] else i + 1}={vals[i]:g}" for i in range(len(vals)) if vals[i] > 0]
        meta_series.append({"id": sid, "name": sname, "values": pairs})
    parts = [f'<g id="{sid}">']
    sppr = ser.find(C + "spPr")
    edge = stroke_of([sppr.find(A + "ln")], colors, env.scale) if sppr is not None and sppr.find(A + "ln") is not None \
        else None
    for i, v in enumerate(vals):
        if v <= 0:
            continue
        sweep = v / total * 360
        a0, a1 = math.radians(ang), math.radians(ang + sweep)
        large = 1 if sweep > 180 else 0
        col = _point_color(ser, i, colors, bool(vary))
        x0, y0, x1, y1 = cx + r * math.cos(a0), cy + r * math.sin(a0), cx + r * math.cos(a1), cy + r * math.sin(a1)
        if sweep >= 359.99:
            d = (f"M{_f(cx - r)} {_f(cy)}A{_f(r)} {_f(r)} 0 1 1 {_f(cx + r)} {_f(cy)}A{_f(r)} {_f(r)} 0 1 1 "
                 f"{_f(cx - r)} {_f(cy)}Z")
            if hole:
                hr = r * hole
                d += (f"M{_f(cx - hr)} {_f(cy)}A{_f(hr)} {_f(hr)} 0 1 0 {_f(cx + hr)} {_f(cy)}A{_f(hr)} {_f(hr)} 0 1 0 "
                      f"{_f(cx - hr)} {_f(cy)}Z")
        elif hole:
            hr = r * hole
            d = (f"M{_f(x0)} {_f(y0)}A{_f(r)} {_f(r)} 0 {large} 1 {_f(x1)} {_f(y1)}"
                 f"L{_f(cx + hr * math.cos(a1))} {_f(cy + hr * math.sin(a1))}"
                 f"A{_f(hr)} {_f(hr)} 0 {large} 0 {_f(cx + hr * math.cos(a0))} {_f(cy + hr * math.sin(a0))}Z")
        else:
            d = f"M{_f(cx)} {_f(cy)}L{_f(x0)} {_f(y0)}A{_f(r)} {_f(r)} 0 {large} 1 {_f(x1)} {_f(y1)}Z"
        stroke = (f' stroke="{css_color(edge.paint.color)}" stroke-width="{_f(edge.width)}"' if edge else
                  ' stroke="#ffffff" stroke-width="1"')
        label = ""
        if show_val or show_pct or show_cat:
            mid = math.radians(ang + sweep / 2)
            rr = r * ((1 + hole) / 2 if hole else 0.65)
            bits = []
            if show_cat and i < len(cats) and cats[i]:
                bits.append(cats[i])
            if show_val:
                bits.append(fmt.num(v, _fmt_code(ser.find(C + "val"))))
            if show_pct:
                bits.append(fmt.num(v / total, "0%"))
            label = (f'<text x="{_f(cx + rr * math.cos(mid))}" y="{_f(cy + rr * math.sin(mid))}" '
                     f'{lt.attrs()}>{html.escape(" ".join(bits))}</text>')
        parts.append(f'<g><path d="{d}" fill="{col}"{stroke}/>{label}</g>')
        ang += sweep
    parts.append("</g>")
    out += parts


def _xy(groups, plot, left, top, right, bottom, inner_given: bool, colors: Colors, env: Env, fmt: Fmt, base_r: dict,
        ident: str, svg: List[str], out: List[str], ids: List[str],
        meta_cats: Optional[List[str]] = None, meta_series: Optional[List[Dict[str, object]]] = None) -> None:
    s = env.scale
    axes = {attr_int(ax.find(C + "axId"), "val", 0): ax for ax in plot if local(ax.tag) in ("catAx", "valAx", "dateAx",
                                                                                             "serAx")}
    g0 = groups[0]
    ax_ids = [attr_int(a, "val", 0) for a in g0.findall(C + "axId")]
    cat_ax = axes.get(ax_ids[0]) if ax_ids else None
    val_ax = axes.get(ax_ids[1]) if len(ax_ids) > 1 else None
    horizontal = _v(g0, "barDir", "col") == "bar" and local(g0.tag) in ("barChart", "bar3DChart")
    scatter = local(g0.tag) == "scatterChart"
    all_ser = [(g, ser) for g in groups for ser in g.findall(C + "ser")]
    cats: List[Optional[str]] = []
    cat_fmt = "General"
    for _, ser in all_ser:
        ref = ser.find(C + ("xVal" if scatter else "cat"))
        c = _cache(ref)
        if len(c) > len(cats):
            cats, cat_fmt = c, _fmt_code(ref)
    n_cat = max([len(cats)] + [len(_cache(ser.find(C + ("yVal" if scatter else "val")))) for _, ser in all_ser]) or 1
    if not cats:
        cats = [str(i + 1) for i in range(n_cat)]
    if meta_cats is not None:
        meta_cats.extend((c or str(i + 1)) for i, c in enumerate(cats))
    # value range
    lo, hi = math.inf, -math.inf
    for g, ser in all_ser:
        vals = [_num(v) for v in _cache(ser.find(C + ("yVal" if scatter else "val")))]
        grouping = _v(g, "grouping", "clustered")
        if grouping in ("stacked", "percentStacked"):
            continue
        for v in vals:
            if v is not None:
                lo, hi = min(lo, v), max(hi, v)
    for g in groups:
        grouping = _v(g, "grouping", "clustered")
        if grouping in ("stacked", "percentStacked"):
            sers = g.findall(C + "ser")
            series_vals = [[_num(v) or 0.0 for v in _cache(ser.find(C + "val"))] for ser in sers]
            for i in range(n_cat):
                pos = sum(v[i] for v in series_vals if i < len(v) and v[i] > 0)
                neg = sum(v[i] for v in series_vals if i < len(v) and v[i] < 0)
                if grouping == "percentStacked":
                    pos, neg = (1.0 if pos else 0.0), (-1.0 if neg else 0.0)
                lo, hi = min(lo, neg, 0), max(hi, pos)
    if lo == math.inf:
        lo, hi = 0.0, 1.0
    vt = _txt(env, colors, base_r, val_ax.find(C + "txPr") if val_ax is not None else None, 900)
    ct = _txt(env, colors, base_r, cat_ax.find(C + "txPr") if cat_ax is not None else None, 900)
    val_deleted = val_ax is None or attr_bool(val_ax.find(C + "delete"), "val", False)
    cat_deleted = cat_ax is None or attr_bool(cat_ax.find(C + "delete"), "val", False)
    span_px = (right - left) if horizontal else (bottom - top)
    max_ticks = int(max(5, min(10, span_px / max(1.0, vt.size * 2.6))))
    vmin, vmax, unit = _nice(lo, hi, max_ticks)
    scaling = val_ax.find(C + "scaling") if val_ax is not None else None
    if scaling is not None:
        if _v(scaling, "max") is not None:
            vmax = float(_v(scaling, "max"))
        if _v(scaling, "min") is not None:
            vmin = float(_v(scaling, "min"))
    if val_ax is not None and _v(val_ax, "majorUnit") is not None:
        unit = float(_v(val_ax, "majorUnit")) or unit
    if vmax <= vmin:
        vmax = vmin + 1
    val_code = _fmt_code(val_ax.find(C + "numFmt") if val_ax is not None else None)
    if val_ax is not None and val_ax.find(C + "numFmt") is not None:
        val_code = val_ax.find(C + "numFmt").get("formatCode") or "General"
    if val_code == "General":
        val_code = _fmt_code(all_ser[0][1].find(C + "val")) if all_ser else "General"
    ticks = []
    t = vmin
    while t <= vmax + unit * 1e-6 and len(ticks) < 50:
        ticks.append(t)
        t += unit
    tick_labels = [fmt.num(v, val_code) for v in ticks]
    if not inner_given:  # make room for axis labels
        if horizontal:
            if not cat_deleted:
                left += max((ct.width(c or "") for c in cats), default=0) + ct.size * 0.6
            if not val_deleted:
                bottom -= vt.size * 1.6
        else:
            if not val_deleted:
                left += max((vt.width(x) for x in tick_labels), default=0) + vt.size * 0.6
            if not cat_deleted:
                bottom -= ct.size * 1.6
    pw, ph = max(1.0, right - left), max(1.0, bottom - top)

    def vpos(v: float) -> float:
        f = (v - vmin) / (vmax - vmin)
        return left + f * pw if horizontal else bottom - f * ph

    # gridlines and axes
    grid = val_ax.find(C + "majorGridlines") if val_ax is not None else None
    plot_g = [f'<g id="{ident}-axes">']
    if grid is not None:
        sp = grid.find(C + "spPr")
        st = stroke_of([sp.find(A + "ln")], colors, s) if sp is not None and sp.find(A + "ln") is not None else None
        col = css_color(st.paint.color) if st else css_color(GRID)
        wid = st.width if st else max(1.0, 9525 * s)
        for v in ticks:
            p = vpos(v)
            if horizontal:
                plot_g.append(f'<line x1="{_f(p)}" y1="{_f(top)}" x2="{_f(p)}" y2="{_f(bottom)}" stroke="{col}" '
                              f'stroke-width="{_f(wid)}"/>')
            else:
                plot_g.append(f'<line x1="{_f(left)}" y1="{_f(p)}" x2="{_f(right)}" y2="{_f(p)}" stroke="{col}" '
                              f'stroke-width="{_f(wid)}"/>')
    if not val_deleted and _v(val_ax, "tickLblPos", "nextTo") != "none":
        for v, lab in zip(ticks, tick_labels):
            p = vpos(v)
            if horizontal:
                plot_g.append(f'<text x="{_f(p)}" y="{_f(bottom + vt.size * 0.9)}" {vt.attrs()}>{html.escape(lab)}</text>')
            else:
                plot_g.append(f'<text x="{_f(left - vt.size * 0.4)}" y="{_f(p)}" {vt.attrs("end")}>'
                              f'{html.escape(lab)}</text>')
    # category axis line
    if cat_ax is not None and not cat_deleted:
        sp = cat_ax.find(C + "spPr")
        st = stroke_of([sp.find(A + "ln")], colors, s) if sp is not None and sp.find(A + "ln") is not None else None
        if st is not None or sp is None:
            col = css_color(st.paint.color) if st else css_color(GRID)
            wid = st.width if st else max(1.0, 9525 * s)
            base = vpos(max(vmin, min(0.0, vmax)))
            if horizontal:
                plot_g.append(f'<line x1="{_f(base)}" y1="{_f(top)}" x2="{_f(base)}" y2="{_f(bottom)}" stroke="{col}" '
                              f'stroke-width="{_f(wid)}"/>')
            else:
                plot_g.append(f'<line x1="{_f(left)}" y1="{_f(base)}" x2="{_f(right)}" y2="{_f(base)}" stroke="{col}" '
                              f'stroke-width="{_f(wid)}"/>')
    cat_w = (ph if horizontal else pw) / n_cat
    if cat_ax is not None and not cat_deleted and _v(cat_ax, "tickLblPos", "nextTo") != "none":
        for i in range(n_cat):
            lab = cats[i] if i < len(cats) and cats[i] is not None else ""
            num = _num(lab)
            if num is not None and cat_fmt != "General":
                lab = fmt.num(num, cat_fmt)
            if horizontal:
                y = bottom - (i + 0.5) * cat_w
                plot_g.append(f'<text x="{_f(left - ct.size * 0.4)}" y="{_f(y)}" {ct.attrs("end")}>{html.escape(lab)}</text>')
            else:
                xx = left + (i + 0.5) * cat_w
                plot_g.append(f'<text x="{_f(xx)}" y="{_f(bottom + ct.size * 0.9)}" {ct.attrs()}>{html.escape(lab)}</text>')
    plot_g.append("</g>")
    svg += plot_g
    # series
    zero = vpos(max(vmin, min(0.0, vmax)))
    k = 0
    for g in groups:
        kind = local(g.tag)
        sers = g.findall(C + "ser")
        grouping = _v(g, "grouping", "clustered" if kind.startswith("bar") else "standard")
        if kind in ("barChart", "bar3DChart"):
            gap = (attr_int(g.find(C + "gapWidth"), "val", 150) or 0) / 100
            overlap = (attr_int(g.find(C + "overlap"), "val", 100 if grouping in ("stacked", "percentStacked") else 0)
                       or 0) / 100
            n = len(sers)
            # gap width and overlap are fractions of one bar's width
            bar_w = cat_w / (n - (n - 1) * overlap + gap) if n else cat_w / (1 + gap)
            group_w = bar_w * (n - (n - 1) * overlap) if n else bar_w
            stack_pos = [0.0] * n_cat
            stack_neg = [0.0] * n_cat
            totals = [sum(abs(_num(v) or 0) for v in col) for col in
                      zip(*[_cache(ser.find(C + "val")) + [None] * n_cat for ser in sers])] if sers else []
            for j, ser in enumerate(sers):
                k += 1
                sid = f"{ident}-s{k}"
                ids.append(sid)
                idx = attr_int(ser.find(C + "idx"), "val", j) or 0
                fill, ln = _series_paint(ser, idx, colors, kind)
                vals = [_num(v) for v in _cache(ser.find(C + "val"))]
                if meta_series is not None:
                    sname = (_cache(ser.find(C + "tx")) or [None])[0] or f"Series {k}"
                    meta_series.append({"id": sid, "name": sname,
                                        "values": [round(v, 4) if v is not None else None for v in vals]})
                show_val, _, _, dl = _labels_on(g, ser)
                lt = _txt(env, colors, base_r, dl.find(C + "txPr") if dl is not None else None, 900)
                st = stroke_of([ln], colors, s) if ln is not None else None
                rects, labels = [], []
                for i in range(n_cat):
                    v = vals[i] if i < len(vals) else None
                    if v is None:
                        continue
                    if grouping == "percentStacked":
                        v = v / totals[i] if i < len(totals) and totals[i] else 0.0
                    if grouping in ("stacked", "percentStacked"):
                        base_v = stack_pos[i] if v >= 0 else stack_neg[i]
                        end_v = base_v + v
                        if v >= 0:
                            stack_pos[i] = end_v
                        else:
                            stack_neg[i] = end_v
                        off = 0.0
                    else:
                        base_v, end_v = 0.0, v
                        off = j * bar_w * (1 - overlap)
                    p0, p1 = vpos(max(vmin, min(vmax, base_v))), vpos(max(vmin, min(vmax, end_v)))
                    c0 = (i * cat_w) + (cat_w - group_w) / 2 + off
                    col = _point_color(ser, i, colors, bool(attr_bool(g.find(C + "varyColors"), "val", False)
                                                            and len(sers) == 1))
                    if fill is not None and fill.kind == "solid" and not any(
                            attr_int(d.find(C + "idx"), "val", -1) == i for d in ser.findall(C + "dPt")):
                        col = css_color(fill.color) if not (attr_bool(g.find(C + "varyColors"), "val", False)
                                                            and len(sers) == 1) else col
                    stroke = f' stroke="{css_color(st.paint.color)}" stroke-width="{_f(st.width)}"' if st else ""
                    if horizontal:
                        y0 = bottom - c0 - bar_w
                        rects.append(f'<rect x="{_f(min(p0, p1))}" y="{_f(y0)}" width="{_f(abs(p1 - p0))}" '
                                     f'height="{_f(bar_w)}" fill="{col}"{stroke}/>')
                        lx, ly = max(p0, p1) + lt.size * 0.3, y0 + bar_w / 2
                        anchor = "start"
                    else:
                        x0 = left + c0
                        rects.append(f'<rect x="{_f(x0)}" y="{_f(min(p0, p1))}" width="{_f(bar_w)}" '
                                     f'height="{_f(abs(p1 - p0))}" fill="{col}"{stroke}/>')
                        lx, ly = x0 + bar_w / 2, min(p0, p1) - lt.size * 0.6
                        anchor = "middle"
                    if show_val:
                        labels.append(f'<text x="{_f(lx)}" y="{_f(ly)}" {lt.attrs(anchor)}>'
                                      f'{html.escape(fmt.num(vals[i] or 0, _fmt_code(ser.find(C + "val"))))}</text>')
                lab_g = f'<g id="{sid}-labels">' + "".join(labels) + "</g>" if labels else ""
                out.append(f'<g id="{sid}">' + "".join(rects) + lab_g + "</g>")
        elif kind in ("lineChart", "line3DChart", "areaChart", "area3DChart", "scatterChart", "radarChart"):
            stack = [0.0] * n_cat
            markers_on = attr_bool(g.find(C + "marker"), "val", True)
            for j, ser in enumerate(sers):
                k += 1
                sid = f"{ident}-s{k}"
                ids.append(sid)
                idx = attr_int(ser.find(C + "idx"), "val", j) or 0
                fill, ln = _series_paint(ser, idx, colors, kind)
                st = stroke_of([ln], colors, s) if ln is not None else None
                col = css_color(st.paint.color) if st else css_color(fill.color if fill else None)
                wid = st.width if st else 28575 * s
                vals = [_num(v) for v in _cache(ser.find(C + ("yVal" if scatter else "val")))]
                if meta_series is not None:
                    sname = (_cache(ser.find(C + "tx")) or [None])[0] or f"Series {k}"
                    meta_series.append({"id": sid, "name": sname,
                                        "values": [round(v, 4) if v is not None else None for v in vals]})
                xs = [_num(v) for v in _cache(ser.find(C + "xVal"))] if scatter else []
                pts = []
                for i, v in enumerate(vals):
                    if v is None:
                        continue
                    if grouping in ("stacked", "percentStacked") and kind.startswith("area"):
                        stack[i] += v
                        v = stack[i]
                    if scatter and xs:
                        xmin, xmax = min(x for x in xs if x is not None), max(x for x in xs if x is not None)
                        fx = ((xs[i] or 0) - xmin) / ((xmax - xmin) or 1)
                        xx = left + fx * pw
                    else:
                        xx = left + (i + 0.5) * cat_w
                    pts.append((xx, vpos(max(vmin, min(vmax, v)))))
                if not pts:
                    continue
                d = "M" + "L".join(f"{_f(px)} {_f(py)}" for px, py in pts)
                parts = [f'<g id="{sid}">']
                if kind.startswith("area"):
                    area_col = css_color(fill.color) if fill and fill.kind == "solid" else col
                    parts.append(f'<path d="{d}L{_f(pts[-1][0])} {_f(zero)}L{_f(pts[0][0])} {_f(zero)}Z" '
                                 f'fill="{area_col}"/>')
                elif st is not None or ln is None:
                    cap = st.cap if st else "round"
                    parts.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{_f(wid)}" '
                                 f'stroke-linecap="{cap}" stroke-linejoin="round"/>')
                mk = ser.find(C + "marker")
                sym = _v(mk, "symbol", "auto" if markers_on and kind != "areaChart" else "none")
                if sym != "none" and kind.startswith(("line", "scatter")):
                    size = (attr_int(mk.find(C + "size") if mk is not None else None, "val", 5) or 5) * EMU_PER_PT * s
                    mcol = col
                    if mk is not None and mk.find(C + "spPr") is not None:
                        mp = paint_of(fill_element(mk.find(C + "spPr")), colors)
                        if mp is not None and mp.kind == "solid":
                            mcol = css_color(mp.color)
                    for px, py in pts:
                        parts.append(f'<circle cx="{_f(px)}" cy="{_f(py)}" r="{_f(size / 2)}" fill="{mcol}"/>')
                show_val, _, _, dl = _labels_on(g, ser)
                if show_val:
                    lt = _txt(env, colors, base_r, dl.find(C + "txPr") if dl is not None else None, 900)
                    lab = [f'<text x="{_f(px)}" y="{_f(py - lt.size)}" {lt.attrs()}>'
                           f'{html.escape(fmt.num(v or 0, _fmt_code(ser.find(C + "val"))))}</text>'
                           for (px, py), v in zip(pts, [v for v in vals if v is not None])]
                    parts.append(f'<g id="{sid}-labels">' + "".join(lab) + "</g>")
                parts.append("</g>")
                out += parts
