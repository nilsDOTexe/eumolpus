"""Deterministic deck analyzer: spatial clustering, reading/DAG order, annotated slide maps & Direction Pack.

Removes the geometry, Z-order, orphan-text, and delay-arithmetic guesswork from LLM direction:
  1. Groups overlapping ungrouped shapes (box + icon + heading + body) into visual clusters (C0, C1, C2...).
  2. Orders clusters in true visual reading order or causal connector DAG order (A -> arrow -> B).
  3. Preserves full text of every paragraph (-pN), table row (-rN), and chart series (-sN) + chart type/values.
  4. Renders Pillow annotated slide maps (over Chromium renders, PDF renders, or wireframe schematics)
     so multimodal Copilot sees [C0], [C1], [C2]... badges directly on every slide.
  5. Emits deck-brief.json, starter-plan.json, lesson-skeleton.html, and direction-pack.zip.
"""

from __future__ import annotations

import heapq
import json
import math
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    from .pptximport.convert import Result, SlideReport
    from .pptximport.shapes import Item
except ImportError:
    from pptximport.convert import Result, SlideReport
    from pptximport.shapes import Item


PALETTE = (
    (228, 87, 46),   # C1 terracotta
    (15, 118, 110),  # C2 teal
    (67, 56, 202),   # C3 indigo
    (180, 83, 9),    # C4 amber
    (126, 34, 206),  # C5 purple
    (4, 120, 87),    # C6 emerald
    (190, 24, 93),   # C7 rose
    (3, 105, 161),   # C8 sky
)
TITLE_COLOR = (29, 78, 216)
CONN_COLOR = (217, 119, 6)
KPI_RE = re.compile(
    r"^\s*(?:[\$€£¥+-]\s*\d[\d.,]*|\d[\d.,]*\s*(?:%|k|m|b|x|ms|s|min|hr|hrs|days)|\d+\.\d+|\d{2,}[\d,]*)\s*$",
    re.I,
)


def _area(r: Tuple[float, float, float, float]) -> float:
    return max(0.0, r[2]) * max(0.0, r[3])


def _overlap_area(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[0] + a[2], b[0] + b[2])
    y1 = min(a[1] + a[3], b[1] + b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _union_rect(rects: Sequence[Tuple[float, float, float, float]]) -> Tuple[float, float, float, float]:
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    return (round(x0, 1), round(y0, 1), round(x1 - x0, 1), round(y1 - y0, 1))


def _is_connector(it: Item) -> bool:
    if it.kind == "line" or it.connects is not None:
        return True
    if it.rect is not None and not it.full_text and it.kind == "shape":
        _, _, w, h = it.rect
        if (w > 60 and h <= 10) or (h > 60 and w <= 10):
            return True
    return False


def _default_effect_for(items: Sequence[Item], role: str, slide_source: str) -> Tuple[str, Optional[str]]:
    """Suggest (data-enter, optional data-ease) semantically from element kind & chart type."""
    if slide_source in ("pdf", "pdf-hybrid"):
        return ("fade", None)
    if role == "title":
        return ("blur-up", None)
    kinds = {it.kind for it in items}
    if "chart" in kinds:
        ch = next((it.chart_info for it in items if it.chart_info), None)
        ck = (ch or {}).get("kind", "column")
        if ck == "column":
            return ("grow-up", "spring")
        if ck == "bar":
            return ("grow-right", "spring")
        if ck in ("line", "area"):
            return ("wipe-right", None)
        if ck in ("pie", "doughnut"):
            return ("iris", None)
        return ("zoom", None)
    if len(items) == 1 and items[0].full_text and KPI_RE.match(items[0].full_text):
        return ("count", None)
    if kinds == {"picture"}:
        return ("zoom", None)
    return ("slide-up", None)


def _select_top_items(slide: SlideReport, stage_area: float) -> Tuple[List[Item], List[Item]]:
    """Choose top-level addressable items and connector items for clustering.

    Expands diagram groups/SmartArt (large or containing connectors) into their child nodes,
    while keeping compact visual card groups intact as single addressable units.
    """
    fg = [it for it in slide.items if not it.background and it.rect is not None]
    by_parent: Dict[str, List[Item]] = {}
    for it in fg:
        if it.parent_id:
            by_parent.setdefault(it.parent_id, []).append(it)

    expanded_parents: set[str] = set()
    for it in fg:
        if it.kind not in ("group", "smartart"):
            continue
        kids = by_parent.get(it.id, [])
        if not kids:
            continue
        has_conn = any(_is_connector(k) for k in kids)
        large = _area(it.rect) > stage_area * 0.25 if it.rect else False
        many_text_cards = sum(1 for k in kids if k.full_text) >= 2 and len(kids) >= 2
        if it.kind == "smartart" or has_conn or large or many_text_cards:
            expanded_parents.add(it.id)

    # Recursively expand any nested container inside an expanded parent
    changed = True
    while changed:
        changed = False
        for it in fg:
            if it.parent_id in expanded_parents and it.kind in ("group", "smartart") and it.id not in expanded_parents:
                if by_parent.get(it.id):
                    expanded_parents.add(it.id)
                    changed = True

    def _is_hidden_inside_collapsed(it: Item) -> bool:
        pid = it.parent_id
        by_id = {x.id: x for x in fg}
        while pid:
            if pid not in expanded_parents:
                return True
            p = by_id.get(pid)
            pid = p.parent_id if p else None
        return False

    connectors: List[Item] = []
    candidates: List[Item] = []
    for it in fg:
        if it.id in expanded_parents:
            continue
        if _is_hidden_inside_collapsed(it):
            continue
        if _is_connector(it):
            connectors.append(it)
        else:
            candidates.append(it)
    return candidates, connectors


def _detect_reading_order(clusters: List[dict], stage_w: int, stage_h: int) -> List[dict]:
    """Sort clusters in natural visual reading order (detecting multi-column vs row-band layouts)."""
    if len(clusters) <= 1:
        return clusters

    # Check if layout cleanly splits into 2–3 vertical columns (e.g., comparison cards or multi-column deck)
    xs = sorted((c["rect"][0], c["rect"][0] + c["rect"][2], i) for i, c in enumerate(clusters))
    # Find vertical whitespace gutters with >= 2 items on each side
    gutters = []
    max_r = xs[0][1]
    for k in range(1, len(xs)):
        if xs[k][0] > max_r + 24:
            left_n = k
            right_n = len(xs) - k
            if left_n >= 2 and right_n >= 2:
                gutters.append((max_r + xs[k][0]) / 2.0)
        max_r = max(max_r, xs[k][1])

    # Use column-major only when columns have multiple stacked items vertically (not a single horizontal row!)
    if gutters and len(gutters) <= 2:
        y_spread = max(c["rect"][1] for c in clusters) - min(c["rect"][1] for c in clusters)
        if y_spread > stage_h * 0.22:
            def col_key(c: dict):
                cx = c["rect"][0] + c["rect"][2] / 2.0
                col = sum(1 for g in gutters if cx > g)
                return (col, round(c["rect"][1] / 30.0), c["rect"][0])
            return sorted(clusters, key=col_key)

    # Default: row-band top-to-bottom, left-to-right within each band
    band_h = max(64.0, stage_h * 0.11)
    return sorted(clusters, key=lambda c: (int(c["rect"][1] // band_h), c["rect"][0]))


def analyze_slide(slide: SlideReport, stage_w: int, stage_h: int) -> dict:
    """Cluster shapes into logical visual units and compute reading & causal connector order."""
    stage_area = max(1.0, float(stage_w * stage_h))
    candidates, connectors = _select_top_items(slide, stage_area)

    # Identify slide-wide decorative backdrops (> 70% area with no text) — keep static, don't merge cards into them
    backdrops: List[Item] = []
    active: List[Item] = []
    for it in candidates:
        if it.rect and _area(it.rect) > stage_area * 0.70 and not it.full_text and it.kind in ("shape", "picture"):
            backdrops.append(it)
        else:
            active.append(it)

    # Identify title element (placeholder title or prominent top-most heading)
    title_item: Optional[Item] = None
    titles = [it for it in active if it.kind == "title"]
    if titles:
        title_item = min(titles, key=lambda it: (it.rect[1] if it.rect else 0, it.rect[0] if it.rect else 0))
    else:
        top_texts = [it for it in active if it.rect and it.rect[0] < stage_w * 0.35
                     and it.rect[1] < stage_h * 0.16 and it.rect[2] > stage_w * 0.25
                     and it.rect[3] < stage_h * 0.22 and it.full_text
                     and it.kind == "text" and len(it.paragraphs) <= 2]
        if top_texts:
            title_item = min(top_texts, key=lambda it: (it.rect[1], it.rect[0]))

    rest = [it for it in active if it is not title_item]

    # Spatial containment clustering: merge overlapping text/icons/badges into their visual card container
    # Sort containers largest-first so nested items attach to their immediate card box
    by_area_desc = sorted(rest, key=lambda it: _area(it.rect) if it.rect else 0.0, reverse=True)
    clusters_raw: List[List[Item]] = []
    cluster_rects: List[Tuple[float, float, float, float]] = []
    overlaps: List[Dict[str, str]] = []  # container -> inner item (for orphan-text validation!)

    for it in by_area_desc:
        if it.rect is None:
            continue
        ia = _area(it.rect)
        attached = -1
        best_fit = float("inf")
        for ci, members in enumerate(clusters_raw):
            host = members[0]
            hr = cluster_rects[ci]
            ha = _area(hr)
            # Only merge into card-like containers (filled/stroked shapes or groups), never into another text-only block
            if ha <= ia * 1.05 or ha > stage_area * 0.65:
                continue
            if not (host.has_fill or host.has_stroke or host.kind in ("shape", "group")):
                continue
            if it.kind in ("chart", "table"):
                continue
            ov = _overlap_area(it.rect, hr)
            if ia > 0 and ov / ia >= 0.55 and ha < best_fit:
                best_fit = ha
                attached = ci
        if attached >= 0:
            clusters_raw[attached].append(it)
            cluster_rects[attached] = _union_rect([cluster_rects[attached], it.rect])
            overlaps.append({"container": clusters_raw[attached][0].id, "inner": it.id})
        else:
            clusters_raw.append([it])
            cluster_rects.append(it.rect)

    # Secondary pass: attach small icons/badges (<= 140px) hugging the immediate left/top of a text/card cluster
    merged_flags = [False] * len(clusters_raw)
    for i, members in enumerate(clusters_raw):
        if merged_flags[i] or len(members) != 1:
            continue
        it = members[0]
        if it.rect is None:
            continue
        ix, iy, iw, ih = it.rect
        is_small_icon = (iw <= 140 and ih <= 140 and (it.kind == "picture" or (it.kind == "shape" and len(it.full_text) <= 4)))
        if not is_small_icon:
            continue
        for j, other in enumerate(clusters_raw):
            if i == j or merged_flags[j]:
                continue
            ox, oy, ow, oh = cluster_rects[j]
            if not any(m.full_text for m in other):
                continue
            # Immediately to the left (within 32px) with strong vertical alignment
            v_ov = max(0.0, min(iy + ih, oy + oh) - max(iy, oy))
            near_left = 0 <= (ox - (ix + iw)) <= 32 and v_ov >= min(ih, oh) * 0.45
            # Or centered immediately above (within 24px)
            h_ov = max(0.0, min(ix + iw, ox + ow) - max(ix, ox))
            near_top = 0 <= (oy - (iy + ih)) <= 24 and h_ov >= iw * 0.5
            if near_left or near_top:
                clusters_raw[j].insert(0, it)
                cluster_rects[j] = _union_rect([cluster_rects[j], it.rect])
                merged_flags[i] = True
                break

    # Build intermediate cluster dicts
    raw_dicts: List[dict] = []
    for i, members in enumerate(clusters_raw):
        if merged_flags[i]:
            continue
        rect = _union_rect([m.rect for m in members if m.rect])
        # Sort members visually (background container first, then top-to-bottom text)
        members_sorted = [members[0]] + sorted(members[1:], key=lambda m: (m.rect[1] if m.rect else 0, m.rect[0] if m.rect else 0))
        texts = [m.full_text for m in members_sorted if m.full_text]
        parts: List[Dict[str, str]] = []
        chart_info = None
        for m in members_sorted:
            if m.chart_info and chart_info is None:
                chart_info = m.chart_info
            for pid in m.paragraphs:
                parts.append({"id": pid, "text": m.part_texts.get(pid, "")})
        # Only expose multi-part list when there are >= 2 meaningful parts (bullets, table rows, chart series)
        sub_parts = parts if (len(parts) >= 2 or chart_info is not None) else []
        eff, ease = _default_effect_for(members_sorted, "content", slide.source)
        raw_dicts.append({
            "role": "content",
            "anchor_id": members_sorted[0].id,
            "member_ids": [m.id for m in members_sorted],
            "kinds": sorted({m.kind for m in members_sorted}),
            "rect": list(rect),
            "text": " · ".join(dict.fromkeys(texts))[:360] if texts else (members_sorted[0].label or members_sorted[0].kind),
            "parts": sub_parts,
            "chart": chart_info,
            "suggested_enter": eff,
            "suggested_ease": ease,
        })

    # Reading-order rank first
    ordered = _detect_reading_order(raw_dicts, stage_w, stage_h)

    # Map every element id -> tentative index in `ordered` so we can lift connector edges to cluster DAG
    elem_to_idx: Dict[str, int] = {}
    for idx, c in enumerate(ordered):
        for mid in c["member_ids"]:
            elem_to_idx[mid] = idx
        for p in c["parts"]:
            elem_to_idx[p["id"]] = idx

    # Build directed connector graph between clusters
    adj: Dict[int, List[Tuple[int, Item, str]]] = {i: [] for i in range(len(ordered))}
    indeg: Dict[int, int] = {i: 0 for i in range(len(ordered))}
    raw_edges: List[Tuple[int, int, Item, str, Optional[str], Optional[str]]] = []
    for conn in connectors:
        if conn.connects is None:
            continue
        f_id, f_side, t_id, t_side, arrow_dir = conn.connects
        # Flip causal edge when arrow points exclusively backwards (<-)
        if arrow_dir == "<-":
            f_id, f_side, t_id, t_side = t_id, t_side, f_id, f_side
            arrow_dir = "->"
        fi = elem_to_idx.get(f_id) if f_id else None
        ti = elem_to_idx.get(t_id) if t_id else None
        if fi is not None and ti is not None and fi != ti:
            adj[fi].append((ti, conn, arrow_dir))
            indeg[ti] += 1
            raw_edges.append((fi, ti, conn, arrow_dir, f_side, t_side))

    # Topological sort (Kahn with reading-order priority queue) if connectors form edges
    if raw_edges:
        heap = [i for i in range(len(ordered)) if indeg[i] == 0]
        heapq.heapify(heap)
        topo_idx: List[int] = []
        visited: set[int] = set()
        while len(topo_idx) < len(ordered):
            if not heap:
                # Cycle fallback: pick earliest unvisited by reading order
                nxt = next(i for i in range(len(ordered)) if i not in visited)
                heapq.heappush(heap, nxt)
            u = heapq.heappop(heap)
            if u in visited:
                continue
            visited.add(u)
            topo_idx.append(u)
            for v, _, _ in adj[u]:
                indeg[v] -= 1
                if indeg[v] <= 0 and v not in visited:
                    heapq.heappush(heap, v)
        ordered = [ordered[i] for i in topo_idx]
        old_to_new = {old: new for new, old in enumerate(topo_idx)}
    else:
        old_to_new = {i: i for i in range(len(ordered))}

    # Finalize cluster IDs: C0 for title, C1..Ck for ordered content clusters
    final_clusters: List[dict] = []
    if title_item is not None and title_item.rect is not None:
        eff, ease = _default_effect_for([title_item], "title", slide.source)
        final_clusters.append({
            "id": "C0",
            "role": "title",
            "anchor_id": title_item.id,
            "member_ids": [title_item.id],
            "kinds": [title_item.kind],
            "rect": [round(v, 1) for v in title_item.rect],
            "text": title_item.full_text or title_item.label or slide.title,
            "parts": [],
            "chart": None,
            "suggested_enter": eff,
            "suggested_ease": ease,
        })

    idx_to_cid: Dict[int, str] = {}
    for k, c in enumerate(ordered, 1):
        cid = f"C{k}"
        c["id"] = cid
        idx_to_cid[k - 1] = cid
        final_clusters.append(c)

    # Finalize connector records with resolved cluster IDs
    edge_records: List[dict] = []
    conn_by_id = {c.id: c for c in connectors}
    seen_conns: set[str] = set()
    for fi, ti, conn, arrow_dir, f_side, t_side in raw_edges:
        fc = idx_to_cid[old_to_new[fi]]
        tc = idx_to_cid[old_to_new[ti]]
        f_id, _, t_id, _, _ = conn.connects  # type: ignore[misc]
        edge_records.append({
            "id": conn.id,
            "from_cluster": fc,
            "to_cluster": tc,
            "from_id": f_id,
            "to_id": t_id,
            "from_side": f_side,
            "to_side": t_side,
            "arrow": arrow_dir,
            "rect": [round(v, 1) for v in conn.rect] if conn.rect else None,
        })
        seen_conns.add(conn.id)

    # Include unglued connectors/lines too so Copilot knows they exist
    free_connectors = [
        {"id": c.id, "rect": [round(v, 1) for v in c.rect] if c.rect else None, "label": c.label}
        for c in connectors if c.id not in seen_conns
    ]

    # Build recommended causal reveal sequence (interleaving connectors right before their destination cluster)
    incoming_conns: Dict[str, List[str]] = {}
    for e in edge_records:
        incoming_conns.setdefault(e["to_cluster"], []).append(e["id"])

    recommended_flow: List[dict] = []
    for c in final_clusters:
        if c["role"] == "title":
            continue
        inc = incoming_conns.get(c["id"], [])
        if inc:
            recommended_flow.append({"chain": inc + [c["id"]], "text": c["text"]})
        else:
            recommended_flow.append({"show": [c["id"]], "text": c["text"]})

    return {
        "number": slide.number,
        "title": slide.title,
        "layout": slide.layout,
        "source": slide.source,
        "warnings": list(slide.slide_warnings),
        "clusters": final_clusters,
        "connections": edge_records,
        "free_connectors": free_connectors,
        "overlaps": overlaps,
        "static_backdrops": [b.id for b in backdrops],
        "recommended_flow": recommended_flow,
        "animations": list(slide.animations),
        "anim_steps": list(slide.anim_steps),
        "transition": slide.transition,
        "comments": list(slide.comments),
        "notes": slide.notes,
    }


def build_deck_brief(res: Result, *, fallback_slides: Optional[Sequence[int]] = None,
                     pdf_attached: bool = False) -> dict:
    """Build the complete, LLM-ready deck-brief.json structure."""
    slides = [analyze_slide(s, res.width, res.height) for s in res.slides]
    return {
        "version": 1,
        "source_kind": res.source_kind,
        "pdf_attached": pdf_attached,
        "pdf_fallback_slides": list(fallback_slides or []),
        "stage": [res.width, res.height],
        "theme_colors": dict(res.theme_colors),
        "fonts": list(res.fonts),
        "warnings": list(res.warnings),
        "slides": slides,
    }


def _clean_spoken(text: str) -> str:
    s = (text or "").replace("[", "(").replace("]", ")").replace("|", ", ")
    return re.sub(r"\s+", " ", s).strip()


def _slug_beat(text: str, fallback: str) -> str:
    words = re.findall(r"[a-zA-Z0-9]+", (text or "").lower())[:3]
    s = "_".join(words)[:24].strip("_")
    if not s or s[0].isdigit():
        return fallback
    return s


def build_starter_plan(brief: dict) -> dict:
    """Generate a valid starter plan.json using named [beat:...] cues, cluster IDs, and chains.

    Seeds from PowerPoint's own animation timeline when present; otherwise follows reading / connector
    DAG order with semantic effects. Ready for Copilot to refine narration & motion choreography.
    """
    plan: dict = {
        "lesson": {"data-transition": "fade", "data-fps": "60", "data-voice": "af_heart"},
        "slides": {},
    }
    for sl in brief["slides"]:
        sn = str(sl["number"])
        clusters = sl["clusters"]
        is_pdf = sl.get("source") in ("pdf", "pdf-hybrid")
        title_c = next((c for c in clusters if c["role"] == "title"), None)
        content_cs = [c for c in clusters if c["role"] != "title"]

        spec: dict = {}
        if title_c and not is_pdf:
            spec["start"] = [{"target": title_c["id"], "enter": title_c["suggested_enter"]}]

        beats: Dict[str, dict] = {}
        beat_order: List[Tuple[str, str]] = []  # (beat_name, short_label)

        # Case 1: PowerPoint already has an explicit animation sequence (respect its click/with/after order!)
        anim_steps = sl.get("anim_steps") or []
        if anim_steps and not is_pdf:
            used_names: set[str] = set()
            start_items = []
            for st in anim_steps:
                entr_items = [it for it in st.get("items", []) if it.get("class") == "entr"]
                if not entr_items:
                    continue
                if st.get("trigger") == "start":
                    prev_t = None
                    for it in entr_items:
                        for tid in it.get("targets", []):
                            entry = {"target": tid, "enter": it.get("effect") or "fade"}
                            if it.get("trigger") == "after" and prev_t:
                                entry["after"] = prev_t
                            if it.get("delay"):
                                entry["delay"] = it["delay"]
                            start_items.append(entry)
                            prev_t = tid
                    continue
                bname = f"step_{len(beat_order) + 1}"
                while bname in used_names:
                    bname += "_x"
                used_names.add(bname)
                # Separate simultaneous ("with") vs sequential ("after") items
                has_after = any(it.get("trigger") == "after" for it in entr_items[1:])
                if has_after:
                    chain_ids = [tid for it in entr_items for tid in it.get("targets", [])]
                    beats[bname] = {"chain": chain_ids}
                else:
                    show_ids = [tid for it in entr_items for tid in it.get("targets", [])]
                    eff = entr_items[0].get("effect")
                    bdef: dict = {"show": show_ids}
                    if eff:
                        bdef["enter"] = eff
                    beats[bname] = bdef
                beat_order.append((bname, f"step {len(beat_order) + 1}"))
            if start_items:
                spec["start"] = start_items

        # Case 2: PDF / PDF-hybrid slide -> Guided Cinema ([focus]/[pan]/[mark] on regions)
        elif is_pdf and content_cs:
            cues_text = []
            for idx, c in enumerate(content_cs[:5], 1):
                cid = c["anchor_id"]
                lbl = (c["text"] or f"region {idx}")[:60]
                cues_text.append(f"[focus {cid} 1.5 dim=0.5] {lbl}.")
            if cues_text:
                cues_text.append("[unfocus]")
            notes_raw = _clean_spoken(sl.get("notes") or "")
            spec["narration"] = (notes_raw[:240] + " " if notes_raw else "") + " ".join(cues_text)
            plan["slides"][sn] = spec
            continue

        # Case 3: Static OOXML slide -> generate clean reading / connector-DAG / part beats
        elif content_cs:
            # Expand a single multi-paragraph bullet box, table, or chart into clean sub-beats!
            if len(content_cs) == 1 and content_cs[0]["parts"]:
                c = content_cs[0]
                parts = c["parts"]
                is_table = "table" in c["kinds"]
                # Keep table header row (-r1) visible from start; step remaining rows
                step_parts = parts[1:] if (is_table and len(parts) > 1) else parts
                # Group if > 5 parts to keep <= 5 steps per slide
                max_beats = 5
                chunk = max(1, math.ceil(len(step_parts) / max_beats))
                for bi in range(0, len(step_parts), chunk):
                    grp = step_parts[bi:bi + chunk]
                    bname = _slug_beat(grp[0]["text"], f"part_{len(beat_order) + 1}")
                    while bname in beats:
                        bname = f"{bname}_{len(beat_order) + 1}"
                    bdef = {"show": [p["id"] for p in grp], "enter": c["suggested_enter"]}
                    if c.get("suggested_ease"):
                        bdef["ease"] = c["suggested_ease"]
                    beats[bname] = bdef
                    beat_order.append((bname, grp[0]["text"] or f"item {len(beat_order) + 1}"))
            else:
                # Follow recommended causal flow (grouping if > 5 clusters)
                flow = sl.get("recommended_flow") or [{"show": [c["id"]], "text": c["text"]} for c in content_cs]
                max_beats = 5
                chunk = max(1, math.ceil(len(flow) / max_beats))
                for bi in range(0, len(flow), chunk):
                    grp = flow[bi:bi + chunk]
                    bname = _slug_beat(grp[0].get("text", ""), f"beat_{len(beat_order) + 1}")
                    while bname in beats:
                        bname = f"{bname}_{len(beat_order) + 1}"
                    if len(grp) == 1 and "chain" in grp[0]:
                        beats[bname] = {"chain": grp[0]["chain"]}
                    elif len(grp) == 1:
                        beats[bname] = {"show": grp[0]["show"]}
                    else:
                        # Combine grouped clusters sequentially
                        seq = []
                        for item in grp:
                            seq.extend(item.get("chain") or item.get("show") or [])
                        beats[bname] = {"chain": seq}
                    beat_order.append((bname, grp[0].get("text", "") or f"part {len(beat_order) + 1}"))

        if beats:
            spec["beats"] = beats
            notes_raw = _clean_spoken(sl.get("notes") or "")
            intro = f"{_clean_spoken(sl['title'])}. " if sl.get("title") else ""
            cue_parts = [f"[beat:{bn}] {_clean_spoken(lbl)[:70]}." for bn, lbl in beat_order]
            spec["narration"] = (notes_raw + " " if notes_raw else intro) + " ".join(cue_parts)
        else:
            notes_raw = _clean_spoken(sl.get("notes") or "")
            spec["narration"] = notes_raw or f"{_clean_spoken(sl.get('title') or f'Slide {sn}')}."

        plan["slides"][sn] = spec
    return plan


# --- Annotated Visual Slide Maps (Pillow) -------------------------------------------------------------

def _load_font(size: int):
    from PIL import ImageFont  # type: ignore

    for candidate in (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _draw_wireframe(slide: dict, w: int, h: int, sx: float, sy: float):
    """Crisp fallback schematic when neither Chromium nor PDF renders are available."""
    from PIL import Image, ImageDraw  # type: ignore

    img = Image.new("RGB", (w, h), (248, 250, 252))
    d = ImageDraw.Draw(img)
    font = _load_font(12)
    d.rectangle([0, 0, w - 1, h - 1], outline=(203, 213, 225), width=2)
    # Draw clusters as pale cards with text previews
    for c in slide.get("clusters", []):
        rx, ry, rw, rh = c["rect"]
        x0, y0, x1, y1 = rx * sx, ry * sy, (rx + rw) * sx, (ry + rh) * sy
        fill = (239, 246, 255) if c["role"] == "title" else (255, 255, 255)
        d.rectangle([x0, y0, x1, y1], fill=fill, outline=(148, 163, 184), width=1)
        txt = (c.get("text") or "")[:52]
        if txt and rw * sx > 30:
            d.text((x0 + 6, y0 + 20), txt, fill=(30, 41, 59), font=font)
    # Draw connectors
    for e in slide.get("connections", []):
        r = e.get("rect")
        if r:
            x0, y0, x1, y1 = r[0] * sx, r[1] * sy, (r[0] + r[2]) * sx, (r[1] + r[3]) * sy
            d.line([x0, y0, x1, y1], fill=CONN_COLOR, width=2)
    return img


def render_annotated_maps(
    brief: dict,
    out_dir: Path,
    base_images: Optional[Dict[int, Path]] = None,
    width: int = 960,
) -> Tuple[Optional[Path], List[Path]]:
    """Render annotated per-slide PNGs (maps/slide-NN.png) and overview contact sheet (slides-annotated.png).

    Draws color-coded bounding boxes and [C0], [C1], [C2]... cluster badges directly on top of
    real Chromium/PDF slide renders (or wireframe schematics as fallback).
    """
    try:
        from PIL import Image, ImageDraw  # type: ignore
    except ImportError:
        return None, []

    out_dir = Path(out_dir)
    maps_dir = out_dir / "maps"
    maps_dir.mkdir(parents=True, exist_ok=True)
    stage_w, stage_h = brief["stage"]
    h = max(120, int(round(width * stage_h / max(stage_w, 1))))
    sx, sy = width / max(stage_w, 1), h / max(stage_h, 1)
    base_images = base_images or {}

    badge_font = _load_font(14)
    head_font = _load_font(15)
    per_slide: List[Path] = []
    rendered_imgs: List[Tuple[int, str, object]] = []

    for sl in brief["slides"]:
        num = int(sl["number"])
        base = base_images.get(num)
        if base and Path(base).is_file():
            img = Image.open(base).convert("RGB").resize((width, h))
        else:
            img = _draw_wireframe(sl, width, h, sx, sy)

        # Semi-transparent overlay via RGBA composite for clean readable annotations
        overlay = Image.new("RGBA", (width, h), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)

        # Draw connectors first with arrow badge
        for ci, e in enumerate(sl.get("connections", []), 1):
            r = e.get("rect")
            if not r:
                continue
            x0, y0, x1, y1 = r[0] * sx, r[1] * sy, (r[0] + r[2]) * sx, (r[1] + r[3]) * sy
            od.rectangle([x0 - 3, y0 - 3, x1 + 3, y1 + 3], outline=CONN_COLOR + (220,), width=2)
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            tag = f"{e['from_cluster']}->{e['to_cluster']}"
            tw = len(tag) * 7 + 10
            od.rounded_rectangle([mx - tw / 2, my - 10, mx + tw / 2, my + 10], radius=6, fill=CONN_COLOR + (235,))
            od.text((mx - tw / 2 + 5, my - 7), tag, fill=(255, 255, 255, 255), font=badge_font)

        # Draw clusters with bold outline & top-left badge pill
        c_idx = 0
        for c in sl.get("clusters", []):
            rx, ry, rw, rh = c["rect"]
            x0 = max(1.0, rx * sx)
            y0 = max(1.0, ry * sy)
            x1 = min(width - 2.0, (rx + rw) * sx)
            y1 = min(h - 2.0, (ry + rh) * sy)
            col = TITLE_COLOR if c["role"] == "title" else PALETTE[c_idx % len(PALETTE)]
            if c["role"] != "title":
                c_idx += 1
            od.rectangle([x0, y0, x1, y1], fill=col + (24,), outline=col + (235,), width=3)
            label = c["id"]
            if c.get("parts"):
                label += f" ({len(c['parts'])})"
            bw = max(32, len(label) * 9 + 12)
            bh = 22
            by0 = max(2.0, y0 - 2)
            od.rounded_rectangle([x0, by0, min(width - 2.0, x0 + bw), by0 + bh], radius=6, fill=col + (245,))
            od.text((x0 + 6, by0 + 3), label, fill=(255, 255, 255, 255), font=badge_font)

        out_img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        p = maps_dir / f"slide-{num:02d}.png"
        out_img.save(p, optimize=True)
        per_slide.append(p)
        rendered_imgs.append((num, sl.get("title") or f"Slide {num}", out_img))

    if not rendered_imgs:
        return None, per_slide

    # Build multi-slide contact sheet (2 columns, 640px per tile)
    tw = 640
    th = int(round(h * tw / width))
    bar = 28
    gap = 8
    cols = 1 if len(rendered_imgs) == 1 else 2
    rows = (len(rendered_imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw + (cols - 1) * gap, rows * (th + bar) + (rows - 1) * gap), (100, 116, 139))
    sd = ImageDraw.Draw(sheet)
    for i, (num, title, im) in enumerate(rendered_imgs):
        gx = (i % cols) * (tw + gap)
        gy = (i // cols) * (th + bar + gap)
        sd.rectangle([gx, gy, gx + tw, gy + bar], fill=(15, 23, 42))
        sd.text((gx + 10, gy + 5), f"Slide {num} · {title[:55]}", fill=(255, 255, 255), font=head_font)
        sheet.paste(im.resize((tw, th)), (gx, gy + bar))
    overview = out_dir / "slides-annotated.png"
    sheet.save(overview, optimize=True)
    return overview, per_slide


def make_skeleton_html(lesson_html: str) -> str:
    """Create a lightweight lesson-skeleton.html with identical DOM structure & design fingerprint.

    Keeps the exact HTML tags, IDs, styles, narration, and eumolpus-design fingerprint while keeping
    relative media references intact (external files stay in Studio — Copilot verifies structure,
    order, storyboard, and DESIGN KEPT without uploading 25 MB of media!).
    """
    return lesson_html


def copilot_prompt_for(brief: dict, lesson_title: str) -> str:
    """Ready-to-paste Copilot prompt enforcing the high-reliability 3-input Direction Pack workflow."""
    n = len(brief["slides"])
    is_pdf_only = brief.get("source_kind") == "pdf"
    attach_list = (
        "- My **PDF deck** (`.pdf`)\n"
        "- The **Studio Direction Pack** (`direction-pack.zip` — or `deck-brief.json` + `slides-annotated.png`)"
        if is_pdf_only else
        "- My **PowerPoint deck** (`.pptx`)\n"
        "- My **PowerPoint PDF export** (`.pdf`)\n"
        "- The **Studio Direction Pack** (`direction-pack.zip` — or `deck-brief.json` + `slides-annotated.png`)"
    )
    return (
        f"Direct my {n}-slide deck “{lesson_title}” into a broadcast-grade narrated Eumolpus video.\n\n"
        f"I have attached all required inputs:\n{attach_list}\n\n"
        "Please follow the `eumolpus-pptx` Direction Pack workflow:\n"
        "1. Inspect `slides-annotated.png` (and `maps/slide-NN.png` for dense slides) together with `deck-brief.json`.\n"
        "2. Show me a compact storyboard table listing exact cluster IDs (`C0`, `C1`, `C2`…) and causal chains "
        "in reveal order, and wait for my approval.\n"
        "3. After I approve, build `plan.json` using **named `[beat:…]` cues**, **cluster IDs (`C1`, `C2`…)**, "
        "and **`chain` / `after`** sequences (never anonymous `[click]` counting or manual delay math), "
        "validate it against `lesson-skeleton.html` + `deck-brief.json` using `direct.py --brief deck-brief.json --check` "
        "until `DESIGN KEPT`, `ORDER OK`, and `CHECK OK` print, and give me **`plan.json`** to apply directly in Eumolpus Studio."
    )


def build_direction_pack(
    res: Result,
    pack_dir: Path,
    *,
    base_images: Optional[Dict[int, Path]] = None,
    fallback_slides: Optional[Sequence[int]] = None,
    pdf_attached: bool = False,
    lesson_title: Optional[str] = None,
) -> dict:
    """Write deck-brief.json, starter-plan.json, annotated maps, skeleton HTML, prompt & direction-pack.zip."""
    pack_dir = Path(pack_dir)
    pack_dir.mkdir(parents=True, exist_ok=True)
    brief = build_deck_brief(res, fallback_slides=fallback_slides, pdf_attached=pdf_attached)
    starter = build_starter_plan(brief)

    brief_path = pack_dir / "deck-brief.json"
    starter_path = pack_dir / "starter-plan.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    starter_path.write_text(json.dumps(starter, ensure_ascii=False, indent=2), encoding="utf-8")

    overview, per_slide = render_annotated_maps(brief, pack_dir, base_images=base_images)

    skeleton_path = pack_dir / "lesson-skeleton.html"
    if res.html_path.is_file():
        skeleton_path.write_text(make_skeleton_html(res.html_path.read_text(encoding="utf-8")), encoding="utf-8")

    title = lesson_title or (res.slides[0].title if res.slides else "Presentation")
    prompt = copilot_prompt_for(brief, title)
    prompt_path = pack_dir / "copilot-prompt.txt"
    prompt_path.write_text(prompt, encoding="utf-8")

    zip_path = pack_dir / "direction-pack.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(brief_path, "deck-brief.json")
        z.write(starter_path, "starter-plan.json")
        if skeleton_path.is_file():
            z.write(skeleton_path, "lesson-skeleton.html")
        z.write(prompt_path, "copilot-prompt.txt")
        if overview and overview.is_file():
            z.write(overview, "slides-annotated.png")
        for mp in per_slide:
            if mp.is_file():
                z.write(mp, f"maps/{mp.name}")

    return {
        "brief": brief,
        "starter": starter,
        "brief_path": brief_path,
        "starter_path": starter_path,
        "overview_path": overview,
        "map_paths": per_slide,
        "skeleton_path": skeleton_path,
        "prompt_path": prompt_path,
        "prompt": prompt,
        "zip_path": zip_path,
    }
