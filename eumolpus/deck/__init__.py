"""Shared PowerPoint (.pptx) & PDF (.pdf) import, spatial clustering, annotated slide maps & beat direction engine.

Used identically by Eumolpus Studio (local server/CLI) and packaged into the Copilot `eumolpus-pptx` skill.
"""

from .analyze import build_deck_brief, build_direction_pack, build_starter_plan, render_annotated_maps
from .design import stamp, stamped, verify
from .direct import PlanError, apply, validate_order
from .pdfimport import PdfError, convert_pdf, hybrid_upgrade_pptx, rasterize_pdf
from .pptximport.convert import Result, SlideReport, convert as convert_pptx
from .pptximport.ooxml import PptxError

__all__ = [
    "PdfError",
    "PlanError",
    "PptxError",
    "Result",
    "SlideReport",
    "apply",
    "build_deck_brief",
    "build_direction_pack",
    "build_starter_plan",
    "convert_pdf",
    "convert_pptx",
    "hybrid_upgrade_pptx",
    "rasterize_pdf",
    "render_annotated_maps",
    "stamp",
    "stamped",
    "validate_order",
    "verify",
]
