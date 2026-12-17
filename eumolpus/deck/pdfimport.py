"""PDF slide-deck & document importer plus PPTX+PDF hybrid fallback.

Works with whatever PDF engine is available in the environment:
  PyMuPDF (fitz) -> pypdfium2 -> pdfplumber -> pdftoppm -> mutool -> Ghostscript.

For landscape slide decks (16:9, 4:3 — exported from PowerPoint, Keynote, Canva, Figma, Google Slides):
  - Rasterizes each page at stage resolution (up to 1920px wide) into media/pdf-slide-NN.png.
  - Extracts text blocks and embedded figures into clean, reading-ordered semantic regions
    (<div class="pp pdf-region" id="sN-rK">) for [pan], [focus], and [mark] choreography.

For PPTX + PDF attached together:
  - Rasterizes the PowerPoint PDF export so Studio & Copilot see authentic rendered slides.
  - Optionally replaces degraded OOXML slides (missing fonts, unsupported charts/SmartArt/EMF,
    or high visual diff) with the rendered PDF slide + aligned transparent region overlays
    keeping the exact same element IDs.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    from .design import stamp
    from .pptximport.convert import Result, SlideReport
    from .pptximport.shapes import Item
except ImportError:
    from design import stamp
    from pptximport.convert import Result, SlideReport
    from pptximport.shapes import Item

PDF_GENERATOR = "Eumolpus PDF import 1"
PDF_BASE_CSS = """/* Converted from PDF: each slide renders from its exact page image with positioned region overlays
   for [pan], [focus], and [mark] cues. Change only data-* attributes and narration. */
section[data-slide] { background: #ffffff; position: relative; overflow: hidden; }
.pdf-bg { position: absolute; left: 0; top: 0; width: 100%; height: 100%; object-fit: contain; display: block; pointer-events: none; }
.pp { position: absolute; box-sizing: border-box; }
.pdf-region { background: transparent; pointer-events: auto; }"""


class PdfError(Exception):
    pass


def _natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def rasterize_pdf(pdf_path: Path, out_dir: Path, width: int = 1920) -> List[Path]:
    """Rasterize every page of a PDF (or extract a folder/zip of PNG/JPG slides) as ref-NNN.png."""
    pdf_path = Path(pdf_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    exts = (".png", ".jpg", ".jpeg")

    if pdf_path.is_dir():
        imgs = sorted((p for p in pdf_path.iterdir() if p.suffix.lower() in exts), key=_natural_key)
        out = []
        for i, src in enumerate(imgs, 1):
            dst = out_dir / f"ref-{i:03d}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            out.append(dst)
        return out

    if pdf_path.suffix.lower() == ".zip":
        out = []
        with zipfile.ZipFile(pdf_path) as z:
            names = sorted((n for n in z.namelist() if n.lower().endswith(exts) and not n.startswith("__MACOSX")),
                           key=lambda n: _natural_key(Path(n)))
            for i, name in enumerate(names, 1):
                dst = out_dir / f"ref-{i:03d}{Path(name).suffix.lower()}"
                dst.write_bytes(z.read(name))
                out.append(dst)
        return out

    if not pdf_path.is_file():
        raise PdfError(f"PDF file not found: {pdf_path}")

    # 1. PyMuPDF (fitz) — fastest and highest quality
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(pdf_path))
        out = []
        try:
            for i, page in enumerate(doc, 1):
                scale = width / max(page.rect.width, 1.0)
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                dst = out_dir / f"ref-{i:03d}.png"
                pix.save(str(dst))
                out.append(dst)
        finally:
            doc.close()
        if out:
            return out
    except ImportError:
        pass
    except Exception:
        pass

    # 2. pypdfium2
    try:
        import pypdfium2 as pdfium  # type: ignore

        doc = pdfium.PdfDocument(str(pdf_path))
        out = []
        try:
            for i, page in enumerate(doc, 1):
                pw = max(page.get_size()[0], 1.0)
                img = page.render(scale=width / pw).to_pil().convert("RGB")
                dst = out_dir / f"ref-{i:03d}.png"
                img.save(dst)
                out.append(dst)
        finally:
            doc.close()
        if out:
            return out
    except ImportError:
        pass
    except Exception:
        pass

    # 3. CLI tools: pdftoppm, mutool, Ghostscript
    tools = [
        ("pdftoppm", ["pdftoppm", "-png", "-scale-to-x", str(width), "-scale-to-y", "-1",
                      str(pdf_path), str(out_dir / "ref")]),
        ("mutool", ["mutool", "draw", "-w", str(width), "-o", str(out_dir / "ref-%03d.png"), str(pdf_path)]),
        ("gs", ["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r150",
                f"-sOutputFile={out_dir / 'ref-%03d.png'}", str(pdf_path)]),
    ]
    for name, cmd in tools:
        if shutil.which(name):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if r.returncode == 0:
                files = sorted(out_dir.glob("ref*.png"), key=_natural_key)
                if files:
                    return files
    raise PdfError(
        "No PDF renderer available (install PyMuPDF, pypdfium2, poppler-utils/pdftoppm, mupdf-tools, or Ghostscript)."
    )


def _image_size(path: Path) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as im:
            return im.size
    except Exception:
        # Minimal PNG IHDR reader (stdlib fallback)
        data = path.read_bytes()
        if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
            import struct
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)
        return 1920, 1080


def _extract_pdf_regions(pdf_path: Path, page_count: int, stage_w: int, stage_h: int) -> List[Dict[str, object]]:
    """Extract per-page text blocks and figure bounding boxes mapped into stage coordinates."""
    pages: List[Dict[str, object]] = [{"title": f"Slide {i}", "regions": [], "full_text": ""}
                                      for i in range(1, page_count + 1)]
    if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
        return pages

    # 1. PyMuPDF (fitz): best block-level text + image rects
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(pdf_path))
        try:
            for pi, page in enumerate(doc):
                if pi >= page_count:
                    break
                pw, ph = max(page.rect.width, 1.0), max(page.rect.height, 1.0)
                sx, sy = stage_w / pw, stage_h / ph
                raw_blocks = []
                # Text blocks with font-size detection for title identification
                d = page.get_text("dict")
                for b in d.get("blocks", []):
                    x0, y0, x1, y1 = b.get("bbox", (0, 0, 0, 0))
                    bx, by, bw, bh = x0 * sx, y0 * sy, (x1 - x0) * sx, (y1 - y0) * sy
                    if bw < 16 or bh < 12:
                        continue
                    if b.get("type") == 0:
                        lines_txt = []
                        max_fs = 0.0
                        for ln in b.get("lines", []):
                            parts = []
                            for sp in ln.get("spans", []):
                                t = (sp.get("text") or "").strip()
                                if t:
                                    parts.append(t)
                                    max_fs = max(max_fs, float(sp.get("size", 0)) * sy)
                            if parts:
                                lines_txt.append(" ".join(parts))
                        txt = re.sub(r"\s+", " ", " ".join(lines_txt)).strip()
                        if txt:
                            raw_blocks.append({
                                "kind": "text", "rect": (bx, by, bw, bh), "text": txt,
                                "lines": lines_txt, "font_px": round(max_fs, 1),
                            })
                    elif b.get("type") == 1 and bw * bh >= stage_w * stage_h * 0.015:
                        # Skip full-bleed background images (> 85% of slide area)
                        if bw * bh < stage_w * stage_h * 0.85:
                            raw_blocks.append({
                                "kind": "picture", "rect": (bx, by, bw, bh), "text": "",
                                "lines": [], "font_px": 0.0,
                            })
                pages[pi] = _organize_page_blocks(pi + 1, raw_blocks, stage_w, stage_h)
        finally:
            doc.close()
        return pages
    except ImportError:
        pass
    except Exception:
        pass

    # 2. pdfplumber fallback
    try:
        import pdfplumber  # type: ignore

        with pdfplumber.open(str(pdf_path)) as pdf:
            for pi, page in enumerate(pdf.pages):
                if pi >= page_count:
                    break
                pw, ph = max(float(page.width), 1.0), max(float(page.height), 1.0)
                sx, sy = stage_w / pw, stage_h / ph
                words = page.extract_words(extra_attrs=["size"]) or []
                raw_blocks = _words_to_blocks(words, sx, sy)
                pages[pi] = _organize_page_blocks(pi + 1, raw_blocks, stage_w, stage_h)
        return pages
    except ImportError:
        pass
    except Exception:
        pass

    return pages


def _words_to_blocks(words: List[dict], sx: float, sy: float) -> List[dict]:
    """Group pdfplumber word boxes into coarse reading blocks."""
    if not words:
        return []
    # Sort into lines by top coordinate
    ws = sorted(words, key=lambda w: (round(float(w["top"]) / 8.0), float(w["x0"])))
    lines: List[dict] = []
    for w in ws:
        x0, top, x1, bot = float(w["x0"]) * sx, float(w["top"]) * sy, float(w["x1"]) * sx, float(w["bottom"]) * sy
        fs = float(w.get("size", 14)) * sy
        if lines and abs(top - lines[-1]["y0"]) < max(16.0, lines[-1]["h"] * 0.8) and x0 - lines[-1]["x1"] < 140:
            ln = lines[-1]
            ln["x0"] = min(ln["x0"], x0)
            ln["y0"] = min(ln["y0"], top)
            ln["x1"] = max(ln["x1"], x1)
            ln["y1"] = max(ln["y1"], bot)
            ln["h"] = ln["y1"] - ln["y0"]
            ln["text"] += " " + str(w["text"])
            ln["font_px"] = max(ln["font_px"], fs)
        else:
            lines.append({"x0": x0, "y0": top, "x1": x1, "y1": bot, "h": bot - top,
                          "text": str(w["text"]), "font_px": fs})
    blocks: List[dict] = []
    for ln in lines:
        merged = False
        for b in blocks:
            same_col = not (ln["x1"] < b["x0"] - 40 or ln["x0"] > b["x1"] + 40)
            close_y = 0 <= ln["y0"] - b["y1"] <= max(28.0, b["font_px"] * 1.4)
            similar_fs = abs(ln["font_px"] - b["font_px"]) <= max(8.0, b["font_px"] * 0.35)
            if same_col and close_y and similar_fs:
                b["x0"] = min(b["x0"], ln["x0"])
                b["y1"] = max(b["y1"], ln["y1"])
                b["x1"] = max(b["x1"], ln["x1"])
                b["lines"].append(ln["text"])
                b["text"] = " ".join(b["lines"])
                merged = True
                break
        if not merged:
            blocks.append({
                "kind": "text", "x0": ln["x0"], "y0": ln["y0"], "x1": ln["x1"], "y1": ln["y1"],
                "text": ln["text"], "lines": [ln["text"]], "font_px": ln["font_px"],
            })
    return [
        {"kind": "text", "rect": (b["x0"], b["y0"], b["x1"] - b["x0"], b["y1"] - b["y0"]),
         "text": b["text"], "lines": b["lines"], "font_px": round(b["font_px"], 1)}
        for b in blocks
    ]


def _organize_page_blocks(slide_no: int, raw_blocks: List[dict], stage_w: int, stage_h: int) -> Dict[str, object]:
    """Filter tiny header/footer noise, pick the slide title, and sort regions in clean reading order."""
    # Drop tiny corner page numbers / footers (bottom 6% and < 22px tall and short)
    kept = []
    for b in raw_blocks:
        x, y, w, h = b["rect"]
        txt = str(b.get("text") or "")
        if b["kind"] == "text" and y > stage_h * 0.92 and len(txt) <= 12:
            continue
        kept.append(b)
    if not kept:
        return {"title": f"Slide {slide_no}", "regions": [], "full_text": ""}

    # Pick title: top-third text block with largest font size
    title_block = None
    top_texts = [b for b in kept if b["kind"] == "text" and b["rect"][1] < stage_h * 0.32]
    if top_texts:
        title_block = max(top_texts, key=lambda b: (b.get("font_px", 0.0), -b["rect"][1]))
        title_block["kind"] = "title"

    # Sort in top-to-bottom row bands, left-to-right within each band
    band_h = max(80.0, stage_h * 0.12)
    kept.sort(key=lambda b: (0 if b is title_block else 1, int(b["rect"][1] // band_h), b["rect"][0]))
    title = (str(title_block["text"])[:80] if title_block else "") or f"Slide {slide_no}"
    full_text = "\n".join(str(b["text"]) for b in kept if b.get("text"))
    return {"title": title, "regions": kept, "full_text": full_text}


def _fallback_grid_regions(stage_w: int, stage_h: int) -> List[dict]:
    """When no text-bbox PDF parser is installed, provide clean top/left/right stage regions for [pan]/[focus]."""
    pad_x, pad_y = round(stage_w * 0.05), round(stage_h * 0.06)
    cw, ch = stage_w - 2 * pad_x, stage_h - 2 * pad_y
    return [
        {"kind": "title", "rect": (pad_x, pad_y, cw, round(ch * 0.2)), "text": "Header region", "lines": []},
        {"kind": "region", "rect": (pad_x, pad_y + round(ch * 0.22), round(cw * 0.48), round(ch * 0.74)),
         "text": "Left content region", "lines": []},
        {"kind": "region", "rect": (pad_x + round(cw * 0.52), pad_y + round(ch * 0.22), round(cw * 0.48), round(ch * 0.74)),
         "text": "Right content region", "lines": []},
    ]


def convert_pdf(pdf_path: Path, out_dir: Path, *, width: int = 1920) -> Result:
    """Convert a PDF slide deck into a Eumolpus Guided Cinema lesson (100% faithful page images + region overlays)."""
    pdf_path = Path(pdf_path)
    out_dir = Path(out_dir)
    media_dir = out_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    raw_imgs = rasterize_pdf(pdf_path, media_dir, width=width)
    if not raw_imgs:
        raise PdfError("The PDF produced no pages.")

    iw, ih = _image_size(raw_imgs[0])
    aspect = iw / max(ih, 1)
    is_portrait = aspect < 1.15
    if is_portrait:
        stage_w, stage_h = 1920, 1080
    else:
        stage_h = 1080
        stage_w = max(320, min(3840, int(round(stage_h * aspect / 2.0)) * 2))

    # Rename rasterized files to clean media/pdf-slide-NN.png names
    slide_imgs: List[Path] = []
    media_bytes = 0
    for idx, src in enumerate(raw_imgs, 1):
        dst = media_dir / f"pdf-slide-{idx:02d}{src.suffix.lower()}"
        if src != dst:
            shutil.move(str(src), str(dst))
        slide_imgs.append(dst)
        media_bytes += dst.stat().st_size

    extracted = _extract_pdf_regions(pdf_path, len(slide_imgs), stage_w, stage_h)
    warnings: List[str] = []
    if is_portrait:
        warnings.append(
            "Portrait document PDF detected: pages fit inside 16:9 with side margins. For a training manual/SOP, "
            "prefer rebuilding native 16:9 slides from the extracted text in deck-brief.json."
        )

    result = Result(
        html_path=out_dir / "lesson.html",
        width=stage_w,
        height=stage_h,
        warnings=warnings,
        fonts=["Rendered directly in PDF page images (all original fonts preserved)."],
        media=len(slide_imgs),
        media_bytes=media_bytes,
        source_kind="pdf",
    )

    sections: List[str] = []
    for num, (img_path, pinfo) in enumerate(zip(slide_imgs, extracted), 1):
        rel_img = f"media/{img_path.name}"
        regions = list(pinfo.get("regions") or [])
        if not regions:
            regions = _fallback_grid_regions(stage_w, stage_h)

        items: List[Item] = []
        divs: List[str] = [f'<img class="pdf-bg" id="s{num}-bg" src="{html.escape(rel_img)}" alt="Slide {num}">']
        for ri, reg in enumerate(regions, 1):
            rx, ry, rw, rh = reg["rect"]
            kind = str(reg.get("kind") or "region")
            rid = f"s{num}-{'title' if kind == 'title' else 'r'}{ri}"
            txt = str(reg.get("text") or "").strip()
            label = (txt[:57] + "…") if len(txt) > 60 else (txt or f"Region {ri}")
            items.append(Item(
                id=rid, kind=kind, label=label, spid=None, depth=0, background=False,
                rect=(round(rx, 1), round(ry, 1), round(rw, 1), round(rh, 1)),
                full_text=txt[:400],
            ))
            aria = html.escape(label, quote=True)
            divs.append(
                f'<div class="pp pdf-region" id="{rid}" '
                f'style="left:{rx:.1f}px;top:{ry:.1f}px;width:{rw:.1f}px;height:{rh:.1f}px" '
                f'aria-label="{aria}"></div>'
            )

        title = str(pinfo.get("title") or f"Slide {num}")
        notes = str(pinfo.get("full_text") or "")
        result.slides.append(SlideReport(
            number=num, title=title, layout="PDF Slide", items=items, animations=[], transition=None,
            notes=notes[:1200], comments=[], anim_steps=[], slide_warnings=[], source="pdf",
        ))
        sections.append(
            f'<section data-slide id="s{num}">\n'
            f'<!-- Slide {num} · PDF page {num} -->\n'
            + "\n".join(divs)
            + "\n<aside data-narration></aside>\n</section>"
        )

    size_attr = f' data-size="{stage_w}x{stage_h}"' if (stage_w, stage_h) != (1920, 1080) else ""
    doc_title = pdf_path.stem.replace("_", " ").replace("-", " ").strip() or "PDF Presentation"
    page = (
        f'<!DOCTYPE html>\n<html lang="en"{size_attr}>\n<head>\n<meta charset="utf-8">\n'
        f'<title>{html.escape(doc_title)}</title>\n'
        f'<meta name="generator" content="{PDF_GENERATOR}">\n'
        f'<style>\n{PDF_BASE_CSS}\n</style>\n</head>\n<body>\n'
        + "\n\n".join(sections)
        + "\n</body>\n</html>\n"
    )
    result.html_path.write_text(stamp(page), encoding="utf-8")
    return result


# --- PPTX + PDF Hybrid Upgrade ------------------------------------------------------------------------

_DEGRADED_TOKENS = (
    "left out",
    "could not be converted",
    "drawn as a rectangle",
    "SmartArt",
    "newer type",
    "table style",
    "fewer bends",
)


def hybrid_upgrade_pptx(
    res: Result,
    pdf_path: Path,
    out_dir: Path,
    *,
    auto_fallback: bool = True,
    diff_scores: Optional[Dict[int, float]] = None,
    diff_threshold: float = 0.045,
) -> Tuple[List[Path], List[int]]:
    """Pair a converted PPTX lesson with its PowerPoint PDF export.

    1. Rasterizes every PDF page to out_dir/ref_slides/ref-NNN.png so annotated maps use real
       PowerPoint-rendered visuals (even without Chromium!).
    2. When auto_fallback=True, swaps any degraded slide (unsupported OOXML warnings or visual diff
       above diff_threshold) to the exact PDF page image while preserving transparent overlays with
       every slide element's original ID and rect for [pan]/[focus]/[mark].
    """
    out_dir = Path(out_dir)
    ref_dir = out_dir / "ref_slides"
    ref_imgs = rasterize_pdf(Path(pdf_path), ref_dir, width=res.width)
    fallback_slides: List[int] = []
    if not auto_fallback or not ref_imgs:
        return ref_imgs, fallback_slides

    has_missing_font = any("NOT AVAILABLE" in f for f in res.fonts)
    diff_scores = diff_scores or {}
    to_swap: set[int] = set()
    for s in res.slides:
        if s.number > len(ref_imgs):
            continue
        degraded_warn = any(any(tok in w for tok in _DEGRADED_TOKENS) for w in s.slide_warnings)
        high_diff = diff_scores.get(s.number, 0.0) >= diff_threshold
        if degraded_warn or high_diff or (has_missing_font and diff_scores.get(s.number, 0.0) >= 0.025):
            to_swap.add(s.number)

    if not to_swap:
        return ref_imgs, fallback_slides

    source = res.html_path.read_text(encoding="utf-8")
    # Ensure .pdf-bg and .pdf-region styles exist in <style>
    if ".pdf-bg" not in source and "</style>" in source:
        extra_css = (
            ".pdf-bg { position: absolute; left: 0; top: 0; width: 100%; height: 100%; "
            "object-fit: contain; display: block; pointer-events: none; }\n"
            ".pdf-region { background: transparent; pointer-events: auto; }\n"
        )
        source = source.replace("</style>", extra_css + "</style>", 1)

    media_dir = out_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    sec_re = re.compile(r'(<section\b[^>]*\bdata-slide\b[^>]*\bid="s(\d+)"[^>]*>)(.*?)(</section>)', re.S | re.I)

    by_num = {s.number: s for s in res.slides}

    def _replace_section(m: re.Match) -> str:
        num = int(m.group(2))
        if num not in to_swap or num not in by_num:
            return m.group(0)
        s = by_num[num]
        src_img = ref_imgs[num - 1]
        dst_img = media_dir / f"pdf-fallback-s{num:02d}{src_img.suffix.lower()}"
        shutil.copyfile(src_img, dst_img)
        res.media += 1
        res.media_bytes += dst_img.stat().st_size

        # Preserve existing <aside data-narration> verbatim
        aside_m = re.search(r"<aside\b[^>]*\bdata-narration\b[^>]*>.*?</aside>", m.group(3), re.S | re.I)
        aside = aside_m.group(0) if aside_m else "<aside data-narration></aside>"

        overlays = [f'<img class="pdf-bg" id="s{num}-pdf-bg" src="media/{dst_img.name}" alt="Slide {num}">']
        for it in s.items:
            if it.background or it.rect is None:
                continue
            rx, ry, rw, rh = it.rect
            if rw < 2 and rh < 2:
                continue
            aria = html.escape(it.label or it.id, quote=True)
            overlays.append(
                f'<div class="pp pdf-region" id="{it.id}" '
                f'style="left:{rx:.1f}px;top:{ry:.1f}px;width:{max(rw, 4.0):.1f}px;height:{max(rh, 4.0):.1f}px" '
                f'aria-label="{aria}"></div>'
            )
            # Clear sub-paragraph DOM ids since this slide now uses PDF image + region overlays
            it.paragraphs = []
            it.part_texts = {}
        s.source = "pdf-hybrid"
        fallback_slides.append(num)
        return (
            f"{m.group(1)}\n"
            f"<!-- Slide {num} · PDF hybrid fallback (preserves exact PowerPoint rendering) -->\n"
            + "\n".join(overlays)
            + f"\n{aside}\n{m.group(4)}"
        )

    new_source = sec_re.sub(_replace_section, source)
    res.html_path.write_text(stamp(new_source), encoding="utf-8")
    fallback_slides.sort()
    return ref_imgs, fallback_slides
