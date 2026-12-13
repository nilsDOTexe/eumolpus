"""Deterministic SVG & chart builders plus narration pacing helper for Eumolpus lessons.

Standard library only. Import from your lesson-builder Python script in the code interpreter so
every bar chart, trend line, radial donut gauge and flow diagram has mathematically exact
coordinates, balanced typography, theme CSS variables and idiomatic Eumolpus animation attributes.

    import sys
    sys.path.insert(0, f"{motion_skill}/scripts")
    from svg_helpers import bar_chart, line_chart, donut_gauge, flow_diagram, estimate_pace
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
