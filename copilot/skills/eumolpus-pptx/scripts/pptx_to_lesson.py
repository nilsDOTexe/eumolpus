#!/usr/bin/env python3
"""Recreate a PowerPoint deck (.pptx) as a Eumolpus lesson, exactly as it looks.

    python pptx_to_lesson.py deck.pptx [--out lesson] [--fonts FOLDER]

Writes lesson/lesson.html (every slide, shape, picture, table and chart at its exact position, size, colour and
font), lesson/media/ (the pictures) and lesson/conversion.txt (the report printed here: fonts, anything that
couldn't be converted, and per slide the ids of its elements, PowerPoint's own animations and the speaker notes).

The speaker notes become the first draft of each slide's narration. Nothing is animated yet: that is the next
step, and it may only change data-* attributes and the narration (check_lesson.py makes sure of that).
Standard library only; Pillow is used for TIFF pictures if it is there.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pptximport.convert import convert  # noqa: E402
from pptximport.ooxml import PptxError  # noqa: E402


def _conn_text(conn) -> str:
    f_id, f_side, t_id, t_side, arrow_dir = conn
    lhs = f"#{f_id}" + (f" [{f_side}]" if f_side else "") if f_id else "(free)"
    rhs = f"#{t_id}" + (f" [{t_side}]" if t_side else "") if t_id else "(free)"
    return f" — connects {lhs} {arrow_dir} {rhs}"


def report(res, out_dir: Path) -> str:
    lines = [f"CONVERTED {len(res.slides)} slide(s) to {res.html_path} "
             f"({res.media} picture file(s), {res.media_bytes / 1e6:.1f} MB) on a {res.width} × {res.height} stage."]
    if res.hidden:
        lines.append(f"Hidden slides left out (as in a slide show): {', '.join(map(str, res.hidden))}.")
    lines.append("")
    lines.append("FONTS")
    lines += [f"  {f}" for f in res.fonts] or ["  (no text)"]
    if res.warnings:
        lines.append("")
        lines.append("NOT CONVERTED EXACTLY (tell the user)")
        lines += [f"  {w}" for w in res.warnings]
    lines.append("")
    lines.append("SLIDES (element ids, [x,y w×h] stage geometry, connector links, comments & notes; paragraphs, "
                 "table rows and chart series have their own ids)")
    for s in res.slides:
        lines.append(f"Slide {s.number} · {s.title} · layout \"{s.layout}\"")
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
    """Structured JSON summary of slides, element geometry, connector graph, comments, and notes."""
    slides = []
    for s in res.slides:
        elems = []
        edges = []
        for it in s.items:
            if it.background:
                continue
            rec = {"id": it.id, "kind": it.kind, "label": it.label, "depth": it.depth}
            if it.rect is not None:
                rec["rect"] = [round(v, 1) for v in it.rect]
            if it.paragraphs:
                rec["parts"] = it.paragraphs
            if it.connects is not None:
                f_id, f_side, t_id, t_side, arrow_dir = it.connects
                edge = {"id": it.id, "from": f_id, "from_side": f_side, "to": t_id, "to_side": t_side,
                        "arrow": arrow_dir}
                rec["connects"] = edge
                edges.append(edge)
            elems.append(rec)
        slides.append({
            "number": s.number, "title": s.title, "layout": s.layout,
            "elements": elems, "connections": edges,
            "animations": s.animations, "transition": s.transition,
            "comments": s.comments, "notes": s.notes,
        })
    return {"stage": [res.width, res.height], "fonts": res.fonts, "warnings": res.warnings, "slides": slides}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pptx", type=Path)
    ap.add_argument("--out", type=Path, default=Path("lesson"), help="folder for lesson.html and media/ "
                                                                     "(default: lesson)")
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
    text = report(res, a.out)
    (a.out / "conversion.txt").write_text(text, encoding="utf-8")
    (a.out / "deck_map.json").write_text(json.dumps(deck_map(res), ensure_ascii=False, indent=2), encoding="utf-8")
    print(text, end="")
    print(f"\nNext: check it and compare it with the deck: check_lesson.py {res.html_path} --preview preview "
          "--reference <the deck as PDF or slide pictures, if you have them>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
