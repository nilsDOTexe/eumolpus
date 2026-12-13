"""Deterministic SVG & chart builders plus narration pacing helper for Eumolpus lessons.

Standard library only. Import from your lesson-builder Python script in the code interpreter so
every bar chart, trend line, radial donut gauge and flow diagram has mathematically exact
coordinates, balanced typography, theme CSS variables and idiomatic Eumolpus animation attributes.

    import sys
    sys.path.insert(0, f"{motion_skill}/scripts")
    from svg_helpers import bar_chart, line_chart, donut_gauge, flow_diagram, diagram_graph, estimate_pace
"""

from __future__ import annotations

import html
import math
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _attr(attrs: Dict[str, Optional[object]]) -> str:
    return "".join(f' {k}="{_esc(v)}"' for k, v in attrs.items() if v is not None and v != "")


def bar_chart(
    items: Sequence[Tuple[str, float, str]],
    *,
    step: int = 1,
    highlight: Optional[int] = None,
    highlight_id: Optional[str] = None,
    average: Optional[Tuple[float, str, str]] = None,
    width: int = 1360,
    plot_height: int = 460,
    stagger: float = 0.12,
    ease: str = "spring",
) -> str:
    """Build a crisp proportional bar chart using Eumolpus's grow-up + spring stagger grammar.

    items: sequence of (label, numeric_value, formatted_value), e.g. [("Mon", 46, "46,000"), ...].
    highlight: 0-based index of the standout bar (colored with --accent).
    highlight_id: optional id placed on the highlighted bar (for [flash id] or [mark id]).
    average: optional (numeric_value, label_text, id_for_show) for a dashed benchmark line.
    """
    if not items:
        raise ValueError("bar_chart needs at least one item")
    top = max(max(v for _, v, _ in items), average[0] if average else 0.0, 1e-6)
    n = len(items)
    bar_w = min(156, max(72, int((width / n) * 0.56)))
    bars = []
    vals = []
    labels = []
    for i, (lbl, val, fmt) in enumerate(items):
        pct = max(2.0, min(100.0, (val / top) * 100.0))
        cls = ' class="hi"' if highlight == i else ""
        bid = f' id="{_esc(highlight_id)}"' if (highlight == i and highlight_id) else ""
        bars.append(f'<i{bid}{cls} style="height:{pct:.1f}%;width:{bar_w}px"></i>')
        vals.append(f"<b>{_esc(fmt)}</b>")
        labels.append(f"<span>{_esc(lbl)}</span>")
    avg_html = ""
    if average is not None:
        avg_val, avg_lbl, avg_id = average
        avg_pct = max(4.0, min(96.0, (avg_val / top) * 100.0))
        avg_html = (
            f'\n    <div class="avg" id="{_esc(avg_id)}" style="bottom:{avg_pct:.1f}%" '
            f'data-enter="grow-left" data-duration="0.9"><span>{_esc(avg_lbl)}</span></div>'
        )
    cols = f"grid-template-columns:repeat({n},1fr)"
    val_delay = round(0.45 + stagger * max(0, n - 1) * 0.5, 2)
    return (
        f'<div class="chart" style="width:{width}px">\n'
        f'  <div class="plot" style="height:{plot_height}px">\n'
        f'    <div class="bars" style="{cols}" data-step="{step}" data-each="grow-up" '
        f'data-stagger="{stagger:g}" data-ease="{_esc(ease)}">\n'
        f'      {"".join(bars)}\n'
        f'    </div>{avg_html}\n'
        f'  </div>\n'
        f'  <div class="axis" data-step="{step}" data-enter="grow-right" data-ease="linear" data-duration="0.4"></div>\n'
        f'  <div class="vals" style="{cols}" data-step="{step}" data-each="fade" '
        f'data-stagger="{stagger:g}" data-delay="{val_delay:g}">{"".join(vals)}</div>\n'
        f'  <div class="days" style="{cols}">{"".join(labels)}</div>\n'
        f'</div>'
    )


def line_chart(
    points: Sequence[Tuple[str, float]],
    *,
    svg_id: str = "trend-chart",
    step: int = 1,
    width: int = 1560,
    height: int = 580,
    y_min: Optional[float] = None,
    y_max: Optional[float] = None,
    y_suffix: str = "",
    ticks: int = 4,
    smooth: bool = True,
    peak_index: Optional[int] = None,
    peak_id: str = "trend-peak",
    draw_duration: float = 1.6,
    show_values: bool = True,
) -> str:
    """Build a mathematically scaled animated SVG trend line chart.

    The trend line draws smoothly on `step`, followed by staggered popping nodes.
    If `peak_index` is set (default: maximum value), that node gets `id=peak_id` and accent fill.
    """
    if len(points) < 2:
        raise ValueError("line_chart needs at least two points")
    ys = [v for _, v in points]
    lo = min(ys) if y_min is None else y_min
    hi = max(ys) if y_max is None else y_max
    if hi <= lo:
        hi = lo + 1.0
    pad_l, pad_r, pad_t, pad_b = 110, 64, 62, 86
    pw = width - pad_l - pad_r
    ph = height - pad_t - pad_b
    n = len(points)
    coords = [
        (pad_l + pw * i / (n - 1), pad_t + ph * (1.0 - (v - lo) / (hi - lo)))
        for i, (_, v) in enumerate(points)
    ]
    if peak_index is None:
        peak_index = max(range(n), key=lambda i: ys[i])

    # Gridlines & Y labels
    grid = []
    for k in range(ticks + 1):
        frac = k / ticks
        y = pad_t + ph * (1.0 - frac)
        val = lo + (hi - lo) * frac
        vtxt = f"{val:.0f}{y_suffix}" if abs(val - round(val)) < 1e-6 else f"{val:.1f}{y_suffix}"
        stroke = "var(--ink)" if k == 0 else "var(--line)"
        sw = 4 if k == 0 else 2
        dash = "" if k == 0 else ' stroke-dasharray="8 8"'
        grid.append(f'  <line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{stroke}" stroke-width="{sw}"{dash}/>')
        grid.append(f'  <text x="{pad_l - 20}" y="{y + 10:.1f}" text-anchor="end" font-size="26" fill="var(--muted)">{_esc(vtxt)}</text>')

    # X axis labels
    xlabels = [
        f'  <text x="{cx:.1f}" y="{height - 24}" text-anchor="middle" font-size="28" fill="var(--muted)">{_esc(lbl)}</text>'
        for (lbl, _), (cx, _) in zip(points, coords)
    ]

    # Smooth Catmull-Rom-style cubic path or straight polyline
    if smooth and n >= 3:
        cmds = [f"M {coords[0][0]:.1f} {coords[0][1]:.1f}"]
        for i in range(n - 1):
            p0 = coords[max(0, i - 1)]
            p1 = coords[i]
            p2 = coords[i + 1]
            p3 = coords[min(n - 1, i + 2)]
            c1x = p1[0] + (p2[0] - p0[0]) / 6.0
            c1y = max(pad_t, min(pad_t + ph, p1[1] + (p2[1] - p0[1]) / 6.0))
            c2x = p2[0] - (p3[0] - p1[0]) / 6.0
            c2y = max(pad_t, min(pad_t + ph, p2[1] - (p3[1] - p1[1]) / 6.0))
            cmds.append(f"C {c1x:.1f} {c1y:.1f}, {c2x:.1f} {c2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
        d = " ".join(cmds)
    else:
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in coords)

    # Nodes
    nodes = []
    val_labels = []
    for i, ((_, v), (cx, cy)) in enumerate(zip(points, coords)):
        is_peak = i == peak_index
        fill = "var(--accent)" if is_peak else "var(--card)"
        stroke = "var(--accent)" if is_peak else "var(--ink)"
        r = 16 if is_peak else 12
        nid = f' id="{_esc(peak_id)}"' if is_peak else ""
        nodes.append(f'    <circle{nid} cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="5"/>')
        if show_values:
            vtxt = f"{v:.0f}{y_suffix}" if abs(v - round(v)) < 1e-6 else f"{v:.1f}{y_suffix}"
            ly = max(36.0, cy - 28.0)
            color = "var(--accent)" if is_peak else "var(--ink)"
            val_labels.append(f'    <text x="{cx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="28" font-weight="700" fill="{color}">{_esc(vtxt)}</text>')

    pop_delay = round(draw_duration * 0.72, 2)
    return (
        f'<svg id="{_esc(svg_id)}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" aria-label="trend chart">\n'
        + "\n".join(grid) + "\n"
        + "\n".join(xlabels) + "\n"
        + f'  <path id="{_esc(svg_id)}-line" d="{d}" fill="none" stroke="var(--accent)" stroke-width="8" '
          f'stroke-linecap="round" stroke-linejoin="round" data-step="{step}" data-enter="draw" '
          f'data-duration="{draw_duration:g}" data-ease="out"/>\n'
        + f'  <g data-step="{step}" data-enter="pop" data-delay="{pop_delay:g}" data-stagger="0.08" data-stagger-of="circle">\n'
        + "\n".join(nodes) + "\n  </g>\n"
        + (f'  <g data-step="{step}" data-enter="fade" data-delay="{round(pop_delay + 0.25, 2):g}">\n'
           + "\n".join(val_labels) + "\n  </g>\n" if show_values else "")
        + "</svg>"
    )


def donut_gauge(
    percent: float,
    label: str,
    *,
    gauge_id: str,
    step: Optional[int] = 1,
    color: str = "var(--accent)",
    size: int = 340,
    stroke_width: int = 28,
    value_text: Optional[str] = None,
    duration: float = 1.3,
) -> str:
    """Build a radial SVG donut gauge whose arc draws smoothly while the center number counts up."""
    pct = max(0.0, min(100.0, float(percent)))
    cx = cy = size / 2.0
    r = (size - stroke_width) / 2.0 - 8.0
    # Start at 12 o'clock and sweep clockwise by pct% of 360 degrees
    angle = min(359.6, max(1.0, pct * 3.6))
    rad = math.radians(angle - 90.0)
    x0, y0 = cx, cy - r
    x1, y1 = cx + r * math.cos(rad), cy + r * math.sin(rad)
    large = 1 if angle > 180.0 else 0
    arc_d = f"M {x0:.2f} {y0:.2f} A {r:.2f} {r:.2f} 0 {large} 1 {x1:.2f} {y1:.2f}"
    step_attr = f' data-step="{step}"' if step is not None else ""
    shown = value_text if value_text is not None else f"{pct:.0f}%"
    return (
        f'<div class="gauge-card" id="{_esc(gauge_id)}">\n'
        f'  <div class="gauge-ring" style="width:{size}px;height:{size}px;position:relative">\n'
        f'    <svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" aria-label="{_esc(label)}">\n'
        f'      <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.2f}" fill="none" stroke="var(--line)" stroke-width="{stroke_width}"/>\n'
        f'      <path d="{arc_d}" fill="none" stroke="{_esc(color)}" stroke-width="{stroke_width}" '
        f'stroke-linecap="round"{step_attr} data-enter="draw" data-duration="{duration:g}" data-ease="out"/>\n'
        f'    </svg>\n'
        f'    <div class="gauge-num" id="{_esc(gauge_id)}-num"{step_attr} data-enter="count" '
        f'data-duration="{duration:g}" style="position:absolute;inset:0;display:grid;place-items:center;'
        f'font-size:{int(size * 0.24)}px;font-weight:800;font-variant-numeric:tabular-nums;color:{_esc(color)}">'
        f'{_esc(shown)}</div>\n'
        f'  </div>\n'
        f'  <p class="gauge-lbl" style="font-size:32px;font-weight:700;margin-top:20px;text-align:center">{_esc(label)}</p>\n'
        f'</div>'
    )


def flow_diagram(
    nodes: Sequence[Tuple[str, str, str]],
    *,
    svg_id: str = "flow-svg",
    width: int = 1600,
    height: int = 340,
    step_start: Optional[int] = 1,
    highlight_index: Optional[int] = None,
) -> str:
    """Build an evenly-spaced horizontal SVG node-and-arrow flow diagram with automatic IDs.

    nodes: sequence of (id, title, subtitle), 2 to 5 items.
    If step_start is an int, nodes step sequentially (step_start, step_start+1, ...), with each
    connecting arrow growing right before its target node pops in.
    """
    n = len(nodes)
    if not 2 <= n <= 5:
        raise ValueError("flow_diagram supports 2 to 5 nodes")
    arrow_w = 72
    pad_x = 24
    box_w = (width - 2 * pad_x - (n - 1) * arrow_w) / n
    box_h = 220
    top_y = (height - box_h) / 2.0
    mid_y = height / 2.0
    parts = [
        f'<svg id="{_esc(svg_id)}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" aria-label="process flow">',
    ]
    for i, (nid, title, sub) in enumerate(nodes):
        x = pad_x + i * (box_w + arrow_w)
        step = step_start + i if step_start is not None else None
        is_hi = highlight_index == i
        fill = "var(--accent-soft)" if is_hi else "var(--card)"
        stroke = "var(--accent)" if is_hi else "var(--ink)"
        if i > 0:
            ax0 = x - arrow_w + 10
            ax1 = x - 12
            a_attrs = _attr({
                "id": f"{nid}-arrow",
                "data-step": step,
                "data-enter": "grow-right",
                "data-duration": "0.45",
            })
            parts.append(
                f'  <g{a_attrs}>\n'
                f'    <line x1="{ax0:.1f}" y1="{mid_y:.1f}" x2="{ax1 - 12:.1f}" y2="{mid_y:.1f}" '
                f'stroke="var(--muted)" stroke-width="6" stroke-linecap="round"/>\n'
                f'    <path d="M {ax1 - 22:.1f} {mid_y - 14:.1f} L {ax1:.1f} {mid_y:.1f} L {ax1 - 22:.1f} {mid_y + 14:.1f}" '
                f'fill="none" stroke="var(--muted)" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>\n'
                f'  </g>'
            )
        n_attrs = _attr({
            "id": nid,
            "data-step": step,
            "data-enter": "slide-up",
            "data-delay": "0.18" if (step is not None and i > 0) else None,
            "data-emphasis": "pulse" if is_hi else None,
        })
        cx = x + box_w / 2.0
        parts.append(
            f'  <g{n_attrs}>\n'
            f'    <rect x="{x:.1f}" y="{top_y:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" rx="24" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="5"/>\n'
            f'    <text x="{cx:.1f}" y="{top_y + 92:.1f}" text-anchor="middle" font-size="36" '
            f'font-weight="700" fill="var(--ink)">{_esc(title)}</text>\n'
            f'    <text x="{cx:.1f}" y="{top_y + 148:.1f}" text-anchor="middle" font-size="26" '
            f'fill="var(--muted)">{_esc(sub)}</text>\n'
            f'  </g>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _wrap_svg_lines(text: str, max_chars: int, max_lines: int = 3) -> List[str]:
    """Word-wrap label text cleanly for SVG <tspan> lines."""
    words = str(text or "").split()
    if not words:
        return []
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
            if len(lines) == max_lines - 1:
                break
    remaining = words[len(" ".join(lines + [cur]).split()):]
    if remaining:
        cur = (cur + " " + " ".join(remaining))[: max(4, max_chars - 1)].rstrip() + "…"
    lines.append(cur)
    return lines[:max_lines]


def _rounded_polyline(pts: Sequence[Tuple[float, float]], radius: float = 12.0) -> str:
    """SVG path for an orthogonal/polyline route with subtle rounded corners (deduplicates zero segments)."""
    clean: List[Tuple[float, float]] = []
    for x, y in pts:
        if not clean or math.hypot(x - clean[-1][0], y - clean[-1][1]) > 0.5:
            clean.append((x, y))
    if len(clean) < 2:
        x, y = clean[0] if clean else (0.0, 0.0)
        return f"M {x:.1f} {y:.1f} L {x:.1f} {y:.1f}"
    if len(clean) == 2 or radius <= 0:
        return "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in clean)
    cmds = [f"M {clean[0][0]:.1f} {clean[0][1]:.1f}"]
    for i in range(1, len(clean) - 1):
        px, py = clean[i - 1]
        cx, cy = clean[i]
        nx, ny = clean[i + 1]
        v1x, v1y = cx - px, cy - py
        v2x, v2y = nx - cx, ny - cy
        l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
        r = min(radius, l1 * 0.45, l2 * 0.45)
        if r < 1.0:
            cmds.append(f"L {cx:.1f} {cy:.1f}")
            continue
        ax, ay = cx - v1x / l1 * r, cy - v1y / l1 * r
        bx, by = cx + v2x / l2 * r, cy + v2y / l2 * r
        cmds.append(f"L {ax:.1f} {ay:.1f} Q {cx:.1f} {cy:.1f} {bx:.1f} {by:.1f}")
    cmds.append(f"L {clean[-1][0]:.1f} {clean[-1][1]:.1f}")
    return " ".join(cmds)


def diagram_graph(
    nodes: Sequence[Dict[str, object]],
    edges: Sequence[Dict[str, object]],
    *,
    svg_id: str = "diagram-svg",
    width: int = 1680,
    height: int = 680,
    pad: int = 48,
    col_gap: int = 110,
    row_gap: int = 96,
    box_w: Optional[float] = None,
    box_h: Optional[float] = None,
) -> str:
    """Build a mathematically exact 2D animated SVG box-and-connector diagram (grid, branching, loops, diamonds).

    Every box is placed on an aligned (col, row) grid and every connector attaches precisely to box border ports,
    spreading multiple connections on the same side and routing cleanly around intermediate boxes.

    Node keys: id, title, subtitle (opt), col (default 0), row (default 0), col_span (1), row_span (1),
               shape ("rect"|"pill"|"diamond"|"cylinder"), tone ("card"|"accent"|"second"|"muted"),
               highlight (bool), step (int), enter ("slide-up"|"pop"|...), delay (float).
    Edge keys: from, to, id (opt), label (opt), from_side/to_side ("top"|"right"|"bottom"|"left"),
               route ("elbow"|"straight"|"curved"), dashed (bool), arrow ("end"|"start"|"both"|"none"),
               highlight (bool), step (int), enter ("draw"), duration (float), delay (float).
    """
    if not nodes:
        raise ValueError("diagram_graph needs at least one node")
    cols_max = max(float(n.get("col", 0)) + float(n.get("col_span", 1)) for n in nodes)
    rows_max = max(float(n.get("row", 0)) + float(n.get("row_span", 1)) for n in nodes)
    n_cols = max(1.0, cols_max)
    n_rows = max(1.0, rows_max)

    # Leave extra vertical margin if any same-row feedback/skip edge needs a gutter above/below
    extra_top = 36.0 if edges else 0.0
    extra_bot = 36.0 if edges else 0.0
    avail_w = max(200.0, width - 2 * pad)
    avail_h = max(160.0, height - 2 * pad - extra_top - extra_bot)
    cell_w = box_w if box_w is not None else min(340.0, max(160.0, (avail_w - col_gap * max(0.0, n_cols - 1)) / n_cols))
    cell_h = box_h if box_h is not None else min(176.0, max(96.0, (avail_h - row_gap * max(0.0, n_rows - 1)) / n_rows))
    grid_w = n_cols * cell_w + max(0.0, n_cols - 1) * col_gap
    grid_h = n_rows * cell_h + max(0.0, n_rows - 1) * row_gap
    ox = (width - grid_w) / 2.0
    oy = extra_top + (height - extra_top - extra_bot - grid_h) / 2.0

    boxes: Dict[str, Dict[str, float]] = {}
    node_map: Dict[str, Dict[str, object]] = {}
    for n in nodes:
        nid = str(n["id"])
        c = float(n.get("col", 0))
        r = float(n.get("row", 0))
        cs = max(1.0, float(n.get("col_span", 1)))
        rs = max(1.0, float(n.get("row_span", 1)))
        x = ox + c * (cell_w + col_gap)
        y = oy + r * (cell_h + row_gap)
        w = cs * cell_w + (cs - 1.0) * col_gap
        h = rs * cell_h + (rs - 1.0) * row_gap
        boxes[nid] = {"x": x, "y": y, "w": w, "h": h, "cx": x + w / 2.0, "cy": y + h / 2.0, "col": c, "row": r}
        node_map[nid] = n

    def _auto_sides(a: Dict[str, float], b: Dict[str, float]) -> Tuple[str, str]:
        dx, dy = b["cx"] - a["cx"], b["cy"] - a["cy"]
        if abs(dy) < 1.0:
            # Same row: check if any box lies strictly between a and b horizontally
            lo, hi = min(a["cx"], b["cx"]), max(a["cx"], b["cx"])
            blocked = any(
                abs(other["cy"] - a["cy"]) < cell_h * 0.6 and lo + 1.0 < other["cx"] < hi - 1.0
                for other in boxes.values()
            )
            if blocked:
                return ("bottom", "bottom") if dx < 0 else ("top", "top")
            return ("right", "left") if dx >= 0 else ("left", "right")
        if abs(dx) < 1.0:
            lo, hi = min(a["cy"], b["cy"]), max(a["cy"], b["cy"])
            blocked = any(
                abs(other["cx"] - a["cx"]) < cell_w * 0.6 and lo + 1.0 < other["cy"] < hi - 1.0
                for other in boxes.values()
            )
            if blocked:
                return ("right", "right") if dy > 0 else ("left", "left")
            return ("bottom", "top") if dy >= 0 else ("top", "bottom")
        if abs(dx) >= abs(dy):
            return ("right", "left") if dx > 0 else ("left", "right")
        return ("bottom", "top") if dy > 0 else ("top", "bottom")

    # Resolve sides first and count how many edges share each (node_id, side) port so we can spread them cleanly
    resolved_edges = []
    port_usage: Dict[Tuple[str, str], List[int]] = {}
    for idx, e in enumerate(edges):
        fid, tid = str(e["from"]), str(e["to"])
        if fid not in boxes or tid not in boxes:
            raise ValueError(f"diagram_graph edge {fid} -> {tid} references an unknown node id")
        s_auto, t_auto = _auto_sides(boxes[fid], boxes[tid])
        fs = str(e.get("from_side") or s_auto)
        ts = str(e.get("to_side") or t_auto)
        resolved_edges.append((idx, e, fid, tid, fs, ts))
        port_usage.setdefault((fid, fs), []).append(idx)
        port_usage.setdefault((tid, ts), []).append(idx)

    def _port(nid: str, side: str, edge_idx: int) -> Tuple[float, float]:
        b = boxes[nid]
        shape = str(node_map[nid].get("shape", "rect"))
        users = port_usage.get((nid, side), [edge_idx])
        slot = users.index(edge_idx) if edge_idx in users else 0
        # Spread multiple edges on the same edge across 0.30..0.70 (diamonds always anchor at vertices)
        frac = 0.5 if (len(users) <= 1 or shape == "diamond") else (0.30 + 0.40 * slot / (len(users) - 1))
        if side == "top":
            return (b["x"] + b["w"] * frac, b["y"])
        if side == "bottom":
            return (b["x"] + b["w"] * frac, b["y"] + b["h"])
        if side == "left":
            return (b["x"], b["y"] + b["h"] * frac)
        return (b["x"] + b["w"], b["y"] + b["h"] * frac)

    def _vec(side: str) -> Tuple[float, float]:
        return {"top": (0.0, -1.0), "bottom": (0.0, 1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0)}.get(side, (1.0, 0.0))

    # Build marker defs (one muted, one accent)
    defs = [
        f'  <marker id="{_esc(svg_id)}-arr" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="14" markerHeight="14" '
        f'orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M 0 1 L 10 5 L 0 9 z" fill="var(--muted)"/></marker>',
        f'  <marker id="{_esc(svg_id)}-arr-hi" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="14" markerHeight="14" '
        f'orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M 0 1 L 10 5 L 0 9 z" fill="var(--accent)"/></marker>',
    ]

    edge_parts: List[str] = []
    for idx, e, fid, tid, fs, ts in resolved_edges:
        p0 = _port(fid, fs, idx)
        p1 = _port(tid, ts, idx)
        vx0, vy0 = _vec(fs)
        vx1, vy1 = _vec(ts)
        route = str(e.get("route", "elbow"))
        arrow = str(e.get("arrow", "end"))
        hi = bool(e.get("highlight", False))
        stroke = str(e.get("color") or ("var(--accent)" if hi else "var(--muted)"))
        arr_ref = f"url(#{_esc(svg_id)}-arr{'-hi' if hi else ''})"
        # Pull endpoint back by 2 px so arrowhead tip kisses the box border cleanly
        tip_pull = 2.0
        q0 = (p0[0] + vx0 * tip_pull, p0[1] + vy0 * tip_pull)
        q1 = (p1[0] + vx1 * tip_pull, p1[1] + vy1 * tip_pull)
        out_stub = min(44.0, max(24.0, min(col_gap, row_gap) * 0.42))

        if route == "straight":
            d = f"M {q0[0]:.1f} {q0[1]:.1f} L {q1[0]:.1f} {q1[1]:.1f}"
            lbl_pt = ((q0[0] + q1[0]) / 2.0, (q0[1] + q1[1]) / 2.0)
        elif route == "curved":
            dist = max(48.0, math.hypot(q1[0] - q0[0], q1[1] - q0[1]) * 0.42)
            c1 = (q0[0] + vx0 * dist, q0[1] + vy0 * dist)
            c2 = (q1[0] + vx1 * dist, q1[1] + vy1 * dist)
            d = f"M {q0[0]:.1f} {q0[1]:.1f} C {c1[0]:.1f} {c1[1]:.1f}, {c2[0]:.1f} {c2[1]:.1f}, {q1[0]:.1f} {q1[1]:.1f}"
            lbl_pt = (
                0.125 * q0[0] + 0.375 * c1[0] + 0.375 * c2[0] + 0.125 * q1[0],
                0.125 * q0[1] + 0.375 * c1[1] + 0.375 * c2[1] + 0.125 * q1[1],
            )
        else:  # orthogonal elbow routing
            h0 = fs in ("left", "right")
            h1 = ts in ("left", "right")
            if h0 and h1:
                if fs == ts:
                    xm = (max(q0[0], q1[0]) + out_stub) if fs == "right" else (min(q0[0], q1[0]) - out_stub)
                    pts = [q0, (xm, q0[1]), (xm, q1[1]), q1]
                elif (fs == "right" and q1[0] >= q0[0]) or (fs == "left" and q1[0] <= q0[0]):
                    xm = (q0[0] + q1[0]) / 2.0
                    pts = [q0, (xm, q0[1]), (xm, q1[1]), q1]
                else:
                    # Detour via open vertical lane
                    ym = min(boxes[fid]["y"], boxes[tid]["y"]) - out_stub if q0[1] <= height / 2 else (
                        max(boxes[fid]["y"] + boxes[fid]["h"], boxes[tid]["y"] + boxes[tid]["h"]) + out_stub)
                    pts = [q0, (q0[0] + vx0 * out_stub, q0[1]), (q0[0] + vx0 * out_stub, ym),
                           (q1[0] + vx1 * out_stub, ym), (q1[0] + vx1 * out_stub, q1[1]), q1]
            elif (not h0) and (not h1):
                if fs == ts:
                    ym = (max(q0[1], q1[1]) + out_stub) if fs == "bottom" else (min(q0[1], q1[1]) - out_stub)
                    pts = [q0, (q0[0], ym), (q1[0], ym), q1]
                elif (fs == "bottom" and q1[1] >= q0[1]) or (fs == "top" and q1[1] <= q0[1]):
                    ym = (q0[1] + q1[1]) / 2.0
                    pts = [q0, (q0[0], ym), (q1[0], ym), q1]
                else:
                    xm = max(boxes[fid]["x"] + boxes[fid]["w"], boxes[tid]["x"] + boxes[tid]["w"]) + out_stub
                    pts = [q0, (q0[0], q0[1] + vy0 * out_stub), (xm, q0[1] + vy0 * out_stub),
                           (xm, q1[1] + vy1 * out_stub), (q1[0], q1[1] + vy1 * out_stub), q1]
            elif h0 and not h1:
                if (fs == "right" and q1[0] >= q0[0]) or (fs == "left" and q1[0] <= q0[0]):
                    pts = [q0, (q1[0], q0[1]), q1]
                else:
                    pts = [q0, (q0[0] + vx0 * out_stub, q0[1]), (q0[0] + vx0 * out_stub, (q0[1] + q1[1]) / 2.0),
                           (q1[0], (q0[1] + q1[1]) / 2.0), q1]
            else:
                if (fs == "bottom" and q1[1] >= q0[1]) or (fs == "top" and q1[1] <= q0[1]):
                    pts = [q0, (q0[0], q1[1]), q1]
                else:
                    pts = [q0, (q0[0], q0[1] + vy0 * out_stub), ((q0[0] + q1[0]) / 2.0, q0[1] + vy0 * out_stub),
                           ((q0[0] + q1[0]) / 2.0, q1[1]), q1]
            d = _rounded_polyline(pts)
            # Label midpoint on the longest interior (or overall) segment
            segs = list(zip(pts, pts[1:]))
            best = max(segs, key=lambda ab: math.hypot(ab[1][0] - ab[0][0], ab[1][1] - ab[0][1]))
            lbl_pt = ((best[0][0] + best[1][0]) / 2.0, (best[0][1] + best[1][1]) / 2.0)

        eid = str(e.get("id") or f"{fid}-to-{tid}")
        e_attrs = _attr({
            "id": eid,
            "data-step": e.get("step"),
            "data-enter": e.get("enter", "draw" if e.get("step") is not None else None),
            "data-duration": e.get("duration", 0.55 if e.get("step") is not None else None),
            "data-delay": e.get("delay"),
        })
        dash = ' stroke-dasharray="10 8"' if e.get("dashed") else ""
        m_start = f' marker-start="{arr_ref}"' if arrow in ("start", "both") else ""
        m_end = f' marker-end="{arr_ref}"' if arrow in ("end", "both") else ""
        lbl_svg = ""
        if e.get("label"):
            ltxt = str(e["label"])
            lw = max(72.0, len(ltxt) * 14.0 + 28.0)
            lh = 36.0
            lx, ly = lbl_pt
            lbl_svg = (
                f'\n    <rect x="{lx - lw / 2:.1f}" y="{ly - lh / 2:.1f}" width="{lw:.1f}" height="{lh:.1f}" '
                f'rx="18" fill="var(--bg, #fff)" stroke="{_esc(stroke)}" stroke-width="2"/>'
                f'\n    <text x="{lx:.1f}" y="{ly + 8:.1f}" text-anchor="middle" font-size="22" font-weight="600" '
                f'fill="var(--ink)">{_esc(ltxt)}</text>'
            )
        edge_parts.append(
            f'  <g{e_attrs}>\n'
            f'    <path d="{d}" fill="none" stroke="{_esc(stroke)}" stroke-width="4.5" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash}{m_start}{m_end}/>{lbl_svg}\n'
            f'  </g>'
        )

    node_parts: List[str] = []
    for n in nodes:
        nid = str(n["id"])
        b = boxes[nid]
        x, y, w, h, cx, cy = b["x"], b["y"], b["w"], b["h"], b["cx"], b["cy"]
        shape = str(n.get("shape", "rect"))
        hi = bool(n.get("highlight", False))
        tone = str(n.get("tone") or ("accent" if hi else "card"))
        fill = {"accent": "var(--accent-soft)", "second": "var(--second-soft, var(--card))",
                "muted": "var(--bg, var(--card))"}.get(tone, "var(--card)")
        stroke = {"accent": "var(--accent)", "second": "var(--second, var(--ink))",
                  "muted": "var(--line)"}.get(tone, "var(--ink)")
        if shape == "pill":
            outline = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h / 2:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="4.5"/>'
        elif shape == "diamond":
            pts = f"{cx:.1f},{y:.1f} {x + w:.1f},{cy:.1f} {cx:.1f},{y + h:.1f} {x:.1f},{cy:.1f}"
            outline = f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="4.5" stroke-linejoin="round"/>'
        elif shape == "cylinder":
            ry = min(22.0, h * 0.18)
            body = (f"M {x:.1f} {y + ry:.1f} L {x:.1f} {y + h - ry:.1f} "
                    f"A {w / 2:.1f} {ry:.1f} 0 0 0 {x + w:.1f} {y + h - ry:.1f} "
                    f"L {x + w:.1f} {y + ry:.1f} Z")
            outline = (f'<path d="{body}" fill="{fill}" stroke="{stroke}" stroke-width="4.5"/>\n'
                       f'    <ellipse cx="{cx:.1f}" cy="{y + ry:.1f}" rx="{w / 2:.1f}" ry="{ry:.1f}" '
                       f'fill="{fill}" stroke="{stroke}" stroke-width="4.5"/>')
        else:
            outline = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="22" fill="{fill}" stroke="{stroke}" stroke-width="4.5"/>'

        title_sz = 30 if w >= 240 else 25
        sub_sz = 22 if w >= 240 else 19
        inner_w = w * (0.58 if shape == "diamond" else 0.84)
        t_lines = _wrap_svg_lines(str(n.get("title", "")), max(8, int(inner_w / (title_sz * 0.56))), max_lines=2)
        s_lines = _wrap_svg_lines(str(n.get("subtitle", "")), max(10, int(inner_w / (sub_sz * 0.54))), max_lines=2) if n.get("subtitle") else []
        total_h = len(t_lines) * (title_sz * 1.2) + len(s_lines) * (sub_sz * 1.25) + (8.0 if (t_lines and s_lines) else 0.0)
        ty = cy - total_h / 2.0 + title_sz * 0.85 + (8.0 if shape == "cylinder" else 0.0)
        texts: List[str] = []
        for ln in t_lines:
            texts.append(f'    <text x="{cx:.1f}" y="{ty:.1f}" text-anchor="middle" font-size="{title_sz}" '
                         f'font-weight="700" fill="var(--ink)">{_esc(ln)}</text>')
            ty += title_sz * 1.2
        if s_lines:
            ty += 4.0
            for ln in s_lines:
                texts.append(f'    <text x="{cx:.1f}" y="{ty:.1f}" text-anchor="middle" font-size="{sub_sz}" '
                             f'fill="var(--muted)">{_esc(ln)}</text>')
                ty += sub_sz * 1.25

        default_enter = "pop" if shape == "diamond" else "slide-up"
        n_attrs = _attr({
            "id": nid,
            "data-step": n.get("step"),
            "data-enter": n.get("enter", default_enter if n.get("step") is not None else None),
            "data-delay": n.get("delay"),
            "data-emphasis": "pulse" if hi else None,
        })
        node_parts.append(f'  <g{n_attrs}>\n    {outline}\n' + "\n".join(texts) + "\n  </g>")

    return (
        f'<svg id="{_esc(svg_id)}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" aria-label="diagram">\n'
        f'  <defs>\n' + "\n".join(defs) + "\n  </defs>\n"
        + "\n".join(edge_parts) + ("\n" if edge_parts else "")
        + "\n".join(node_parts) + "\n</svg>"
    )


_TOKEN_RE = re.compile(r"\[[^\]]+\](?!\()|\S+")


def estimate_pace(narration: str, speed: float = 1.0, wps: float = 2.8) -> Dict[str, object]:
    """Quick pre-check of a slide's narration rhythm (words, duration, cue times and gaps).

    Helps verify 2–5 s click spacing and <= 12 s max gap while drafting slides in Python.
    """
    t = 0.0
    cur_speed = 1.0
    words = 0
    cues: List[Tuple[float, str]] = []
    for m in _TOKEN_RE.finditer(narration):
        tok = m.group(0)
        if tok.startswith("[") and tok.endswith("]"):
            inner = tok[1:-1].strip()
            low = inner.lower()
            if low.startswith("pause"):
                parts = inner.split()
                t += float(parts[1]) if len(parts) > 1 else 1.0
            elif low.startswith("speed "):
                cur_speed = float(inner.split()[1])
            elif low == "/speed":
                cur_speed = 1.0
            elif low.startswith("voice") or low == "/voice":
                continue
            else:
                cues.append((round(max(0.0, t - 0.2), 2), tok))
        else:
            words += 1
            rate = max(0.5, min(2.0, speed * cur_speed)) * wps
            t += 1.0 / rate
            if tok[-1:] in ".!?":
                t += 0.25
            elif tok[-1:] in ",;:":
                t += 0.12
    clicks = [ct for ct, c in cues if c.lower().startswith("[click")]
    click_gaps = [round(b - a, 2) for a, b in zip(clicks, clicks[1:])]
    all_t = [0.0] + [ct for ct, _ in cues] + [round(t, 2)]
    max_gap = round(max((b - a for a, b in zip(all_t, all_t[1:])), default=0.0), 2)
    return {
        "words": words,
        "speech_seconds": round(t, 2),
        "cues": cues,
        "click_gaps": click_gaps,
        "max_gap": max_gap,
    }
