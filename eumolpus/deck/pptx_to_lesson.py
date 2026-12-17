#!/usr/bin/env python3
"""Recreate a PowerPoint deck (.pptx) as a Eumolpus lesson with spatial clusters, reading/DAG order & Direction Pack.

    python pptx_to_lesson.py deck.pptx [--pdf deck.pdf] [--out lesson] [--fonts FOLDER]

Writes:
  - lesson/lesson.html          Exact slides (plus automatic PDF fallback for degraded slides if --pdf is given)
  - lesson/media/               Extracted pictures & fonts
  - lesson/conversion.txt       Full human/LLM report: fonts, clusters, full paragraph/row/series texts, connections, animations
  - lesson/deck-brief.json      Structured clusters, chart data, theme palette, reading/connector DAG order
  - lesson/deck_map.json        Backwards-compatible slide/element/connection JSON map
  - lesson/starter-plan.json    Pre-seeded valid beat-plan (from PowerPoint animations or reading/DAG order)
  - lesson/slides-annotated.png Annotated visual overview with [C0], [C1], [C2]... badges (when Pillow is available)
  - lesson/direction-pack.zip   Compact bundle for directing in Copilot
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    from .analyze import build_direction_pack
    from .pdfimport import PdfError, hybrid_upgrade_pptx
    from .pptximport.convert import convert
    from .pptximport.ooxml import PptxError
except ImportError:
    from analyze import build_direction_pack  # noqa: E402
    from pdfimport import PdfError, hybrid_upgrade_pptx  # noqa: E402
    from pptximport.convert import convert  # noqa: E402
    from pptximport.ooxml import PptxError  # noqa: E402


def _conn_text(conn) -> str:
    f_id, f_side, t_id, t_side, arrow_dir = conn
    lhs = f"#{f_id}" + (f" [{f_side}]" if f_side else "") if f_id else "(free)"
    rhs = f"#{t_id}" + (f" [{t_side}]" if t_side else "") if t_id else "(free)"
    return f" — connects {lhs} {arrow_dir} {rhs}"


def report(res, out_dir: Path, brief: Optional[dict] = None) -> str:
    lines = [f"CONVERTED {len(res.slides)} slide(s) to {res.html_path} "
             f"({res.media} picture file(s), {res.media_bytes / 1e6:.1f} MB) on a {res.width} × {res.height} stage."]
    if res.hidden:
        lines.append(f"Hidden slides left out (as in a slide show): {', '.join(map(str, res.hidden))}.")
    if res.theme_colors:
        pal = ", ".join(f"{k}={v}" for k, v in res.theme_colors.items())
        lines.append(f"Theme palette: {pal}")
    lines.append("")
    lines.append("FONTS")
    lines += [f"  {f}" for f in res.fonts] or ["  (no text)"]
    if res.warnings:
        lines.append("")
        lines.append("NOT CONVERTED EXACTLY (tell the user)")
        lines += [f"  {w}" for w in res.warnings]
    lines.append("")
    lines.append("SLIDES (visual clusters C0..Ck in reading/flow order, full text per paragraph/row/series, "
                 "connector topology, PowerPoint animations, comments & notes)")

    brief_by_num = {int(s["number"]): s for s in (brief.get("slides", []) if brief else [])}
    for s in res.slides:
        bsl = brief_by_num.get(s.number)
        src_note = f" · [{s.source}]" if s.source != "pptx" else ""
        lines.append(f"Slide {s.number} · {s.title} · layout \"{s.layout}\"{src_note}")
        if bsl and bsl.get("clusters"):
            lines.append("  CLUSTERS (ordered — use C0, C1, C2… in plan.json beats/chains):")
            for c in bsl["clusters"]:
                members = ", ".join("#" + m for m in c["member_ids"])
                eff = c["suggested_enter"] + (f"/{c['suggested_ease']}" if c.get("suggested_ease") else "")
                lines.append(f"    {c['id']} ({c['role']}, ≈ {eff}) [{members}]: \"{c['text'][:140]}\"")
                for part in c.get("parts", []):
                    ptxt = (part.get("text") or "")[:120]
                    lines.append(f"      #{part['id']}: \"{ptxt}\"")
            if bsl.get("connections"):
                flow_s = ", ".join(f"{e['from_cluster']} --(#{e['id']})--> {e['to_cluster']}" for e in bsl["connections"])
                lines.append(f"  CONNECTOR GRAPH: {flow_s}")
        for it in s.items:
            if it.background:
                continue
            indent = "  " * (it.depth + 1)
            label = f' "{it.label}"' if it.label else ""
            geom = ""
            if it.rect is not None:
                rx, ry, rw, rh = it.rect
                geom = f" [{int(round(rx))},{int(round(ry))} {int(round(rw))}×{int(round(rh))}]"
            extra = ""
            if it.paragraphs:
                what = {"table": "rows", "chart": "series"}.get(it.kind, "paragraphs")
                first, last = it.paragraphs[0], it.paragraphs[-1]
                extra = f" — {what}: #{first}" + (f" … #{last}" if len(it.paragraphs) > 1 else "")
            if it.connects is not None:
                extra += _conn_text(it.connects)
            lines.append(f"{indent}#{it.id} ({it.kind}){geom}{label}{extra}")
            if it.part_texts and len(it.paragraphs) > 1:
                for pid in it.paragraphs:
                    if pid in it.part_texts:
                        lines.append(f"{indent}  #{pid}: \"{it.part_texts[pid][:120]}\"")
        bg = [it.id for it in s.items if it.background]
        if bg:
            lines.append(f"  background from the layout/master: {len(bg)} element(s), e.g. #{bg[0]}")
        if s.transition:
            lines.append(f"  PowerPoint transition: {s.transition}")
        for a in s.animations:
            lines.append(f"  PowerPoint animation: {a}")
        for cm in s.comments:
            lines.append(f"  Comment: {cm}")
        if s.notes:
            note = " ".join(s.notes.split())
            lines.append(f"  Notes: {note[:400]}{'…' if len(note) > 400 else ''}")
    return "\n".join(lines) + "\n"


def deck_map(res) -> dict:
    """Structured JSON summary of slides, element geometry, part texts, chart data, connector graph, comments & notes."""
    slides = []
    for s in res.slides:
        elems = []
        edges = []
        for it in s.items:
            if it.background:
                continue
            rec = {"id": it.id, "kind": it.kind, "label": it.label, "full_text": it.full_text, "depth": it.depth}
            if it.rect is not None:
                rec["rect"] = [round(v, 1) for v in it.rect]
            if it.paragraphs:
                rec["parts"] = it.paragraphs
            if it.part_texts:
                rec["part_texts"] = it.part_texts
            if it.chart_info:
                rec["chart"] = it.chart_info
            if it.connects is not None:
                f_id, f_side, t_id, t_side, arrow_dir = it.connects
                edge = {"id": it.id, "from": f_id, "from_side": f_side, "to": t_id, "to_side": t_side,
                        "arrow": arrow_dir}
                rec["connects"] = edge
                edges.append(edge)
            elems.append(rec)
        slides.append({
            "number": s.number, "title": s.title, "layout": s.layout, "source": s.source,
            "elements": elems, "connections": edges,
            "animations": s.animations, "anim_steps": s.anim_steps, "transition": s.transition,
            "comments": s.comments, "notes": s.notes,
        })
    return {
        "stage": [res.width, res.height], "theme_colors": res.theme_colors,
        "fonts": res.fonts, "warnings": res.warnings, "slides": slides,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pptx", type=Path)
    ap.add_argument("--pdf", type=Path, help="PowerPoint PDF export (enables exact slide renders & hybrid fallback)")
    ap.add_argument("--no-fallback", action="store_true", help="keep OOXML on all slides even if --pdf is given")
    ap.add_argument("--out", type=Path, default=Path("lesson"), help="output folder (default: lesson)")
    ap.add_argument("--fonts", type=Path, help="folder with the deck's font files (.ttf/.otf/.woff) to include")
    a = ap.parse_args(argv)
    if not a.pptx.is_file():
        print(f"ERROR: {a.pptx} not found.")
        return 1
    if a.pptx.suffix.lower() in (".ppt", ".pps", ".key", ".odp"):
        print(f"ERROR: {a.pptx.name} isn't a .pptx file. Ask the user to save it as .pptx (PowerPoint: File → Save "
              "As → PowerPoint Presentation) and attach that.")
        return 1
    try:
        res = convert(a.pptx, a.out, a.fonts)
    except PptxError as e:
        print(f"ERROR: {e}")
        return 1

    base_images: Dict[int, Path] = {}
    fallback_slides = []
    pdf_attached = False
    if a.pdf and a.pdf.exists():
        try:
            ref_imgs, fallback_slides = hybrid_upgrade_pptx(
                res, a.pdf, a.out, auto_fallback=not a.no_fallback
            )
            base_images = {i: p for i, p in enumerate(ref_imgs, 1)}
            pdf_attached = True
        except PdfError as e:
            print(f"NOTE: PDF hybrid skipped ({e})")

    pack = build_direction_pack(
        res, a.out, base_images=base_images, fallback_slides=fallback_slides, pdf_attached=pdf_attached,
        lesson_title=a.pptx.stem,
    )
    text = report(res, a.out, brief=pack["brief"])
    (a.out / "conversion.txt").write_text(text, encoding="utf-8")
    (a.out / "deck_map.json").write_text(json.dumps(deck_map(res), ensure_ascii=False, indent=2), encoding="utf-8")
    print(text, end="")
    if fallback_slides:
        print(f"\nPDF HYBRID FALLBACK applied on slide(s): {', '.join(map(str, fallback_slides))}")
    if pack.get("overview_path"):
        print(f"ANNOTATED MAPS: {pack['overview_path']} (open this to see [C0], [C1], [C2]… cluster boxes!)")
    print(f"DIRECTION BRIEF: {pack['brief_path']}  |  STARTER PLAN: {pack['starter_path']}")
    print(f"\nNext: direct using named beats & clusters: direct.py {res.html_path} plan.json --brief {pack['brief_path']} --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
