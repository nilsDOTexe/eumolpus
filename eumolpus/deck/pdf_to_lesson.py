#!/usr/bin/env python3
"""Convert a PDF slide deck (or folder/zip of slide images) into a Eumolpus Guided Cinema lesson + Direction Pack.

    python pdf_to_lesson.py deck.pdf [--out lesson] [--width 1920]

Writes:
  - lesson/lesson.html          100% faithful rendered PDF slide pages + positioned region overlays
  - lesson/media/               Rendered slide PNGs
  - lesson/conversion.txt       Slide regions, text & cluster summary
  - lesson/deck-brief.json      Structured regions (C0, C1, C2...), reading order & extracted text
  - lesson/starter-plan.json    Pre-seeded Guided Cinema plan ([focus]/[pan]/[mark])
  - lesson/slides-annotated.png Annotated visual map with [C0], [C1], [C2]... overlays
  - lesson/direction-pack.zip   Compact bundle for directing in Copilot
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    from .analyze import build_direction_pack
    from .pdfimport import PdfError, convert_pdf
    from .pptx_to_lesson import deck_map, report
except ImportError:
    from analyze import build_direction_pack  # noqa: E402
    from pdfimport import PdfError, convert_pdf  # noqa: E402
    from pptx_to_lesson import deck_map, report  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pdf", type=Path, help="PDF file (or folder/zip of slide PNG/JPG images)")
    ap.add_argument("--out", type=Path, default=Path("lesson"), help="output folder (default: lesson)")
    ap.add_argument("--width", type=int, default=1920, help="render width in px (default: 1920)")
    a = ap.parse_args(argv)
    if not a.pdf.exists():
        print(f"ERROR: {a.pdf} not found.")
        return 1
    try:
        res = convert_pdf(a.pdf, a.out, width=a.width)
    except PdfError as e:
        print(f"ERROR: {e}")
        return 1

    base_images = {s.number: a.out / "media" / f"pdf-slide-{s.number:02d}.png" for s in res.slides}
    pack = build_direction_pack(
        res, a.out, base_images=base_images, pdf_attached=True, lesson_title=a.pdf.stem
    )
    text = report(res, a.out, brief=pack["brief"])
    (a.out / "conversion.txt").write_text(text, encoding="utf-8")
    (a.out / "deck_map.json").write_text(json.dumps(deck_map(res), ensure_ascii=False, indent=2), encoding="utf-8")
    print(text, end="")
    if pack.get("overview_path"):
        print(f"ANNOTATED MAPS: {pack['overview_path']}")
    print(f"DIRECTION BRIEF: {pack['brief_path']}  |  STARTER PLAN: {pack['starter_path']}")
    print(f"\nNext: direct with direct.py {res.html_path} plan.json --brief {pack['brief_path']} --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
