"""Check a Eumolpus lesson, review its direction and motion craft, preview it and package it.

    python check_lesson.py lesson.html                     # check + review + motion profile: CHECK OK / CHECK FAILED
    python check_lesson.py lesson.html --storyboard        # also: what appears when, with the words being spoken
    python check_lesson.py lesson.html --preview preview   # also: frames of every slide and the layout report
    python check_lesson.py lesson.html --zip lesson.zip    # check, then package the HTML and every file it uses
    python check_lesson.py lesson.html --preview preview --reference deck.pdf
                                                           # also: every slide next to the PowerPoint's own picture

A lesson converted from PowerPoint (pptx_to_lesson.py) must keep the deck's design: the check fails if anything
but data-* attributes, ids and the narration changed (--accept-design takes the change, if the user wanted it).

Uses Eumolpus's own code (the `eumolpus` folder next to this script), so a lesson that passes here passes in
Eumolpus Studio too. The review and the preview time the narration like Kokoro would (within about 10 %),
without a voice. The preview needs Playwright with a browser (Python or Node); without it, it says so and the
check still counts.
"""

from __future__ import annotations

import argparse
import atexit
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from eumolpus.check import check_file, check_source  # noqa: E402
from eumolpus.lesson import CSS_URL_RE, is_local_ref, read_lesson  # noqa: E402


_RUNTIME = None


def runtime_dir() -> Path:
    """Eumolpus's browser runtime in one folder, under its real names. Agent Builder takes only scripts in a
    skill's scripts/ folder and no .css files, so the skill keeps runtime.js and preview.cjs in scripts/runtime and
    the stylesheet in assets/runtime.css.txt."""
    global _RUNTIME
    if _RUNTIME is None:
        out = Path(tempfile.mkdtemp(prefix="eumolpus-runtime-"))
        atexit.register(shutil.rmtree, out, True)
        skill = Path(HERE).parent
        for src, name in ((Path(HERE) / "runtime" / "runtime.js", "runtime.js"),
                          (Path(HERE) / "runtime" / "preview.cjs", "preview.cjs"),
                          (skill / "assets" / "runtime.css.txt", "runtime.css")):
            if src.is_file():
                shutil.copyfile(src, out / name)
        _RUNTIME = out
    return _RUNTIME


def used_files(html: Path) -> list:
    """Local files the lesson references, including those referenced from its CSS files."""
    root = html.parent.resolve()
    found = []
    todo = [(r.url, root) for r in read_lesson(html).resources if is_local_ref(r.url)]
    while todo:
        url, base = todo.pop()
        p = (base / unquote(urlsplit(url).path)).resolve()
        if root not in p.parents or not p.is_file() or p in found:
            continue
        found.append(p)
        if p.suffix.lower() == ".css":
            text = p.read_text(encoding="utf-8", errors="replace")
            todo += [((m.group(2) or m.group(4)).strip(), p.parent) for m in CSS_URL_RE.finditer(text)
                     if is_local_ref((m.group(2) or m.group(4)).strip())]
    return sorted(found)


def _mmss(seconds: float) -> str:
    return f"{int(seconds // 60)}:{int(round(seconds % 60)):02d}"


def converted(source: str) -> bool:
    return re.search(r'<meta\s+name="generator"\s+content="Eumolpus (?:PowerPoint|PDF) import', source, re.I) is not None


def design_check(lesson_path: Path, accept: bool) -> bool:
    """For a lesson converted from PowerPoint or PDF: is its design still intact? Prints the verdict."""
    from design import stamp, verify

    source = lesson_path.read_text(encoding="utf-8")
    changed = verify(source)
    if changed is None:
        return True
    if not changed:
        print("DESIGN KEPT: the slides look exactly like the converted deck.")
        return True
    if accept:
        lesson_path.write_text(stamp(source), encoding="utf-8")
        print(f"DESIGN ACCEPTED: the change to {', '.join(changed)} is now part of the design.")
        return True
    print(f"DESIGN CHANGED on {', '.join(changed)}: a lesson converted from PowerPoint/PDF may only change data-* "
          "attributes, ids and the narration. Undo it (convert again and apply the plan with direct.py). Only if "
          "the user asked for this change, run the check with --accept-design.")
    return False


def order_check(lesson_path: Path, brief_path: Path | None) -> None:
    """Validate element reveal order (orphan overlays, connector causality) when deck-brief.json is present."""
    import json

    cand = brief_path if brief_path else lesson_path.parent / "deck-brief.json"
    if not cand or not cand.is_file():
        return
    try:
        from direct import validate_order
    except ImportError:
        try:
            from eumolpus.deck.direct import validate_order  # type: ignore
        except ImportError:
            return
    try:
        brief = json.loads(cand.read_text(encoding="utf-8"))
        issues = validate_order(lesson_path.read_text(encoding="utf-8"), brief)
    except Exception:
        return
    if issues:
        for oi in issues:
            print(f"ORDER WARNING  {oi}")
        print(f"ORDER: {len(issues)} ordering issue(s) found — fix before delivering.")
    else:
        print("ORDER OK: no orphan overlays or out-of-order connectors.")


def motion_profile(lesson, tl: dict) -> tuple[str, list[str]]:
    """Summarize visual & animation craft and surface actionable polish opportunities."""
    active_slides = [s for s in lesson.slides if not s.skipped]
    n = len(active_slides)
    tl_slides = [s for s in tl["slides"] if not s.get("skipped")]
    fps = tl.get("fps", 30)

    effects: set[str] = set()
    eases: set[str] = set()
    cues: set[str] = set()
    transitions: set[str] = set()
    ambient_count = 0
    ambient_heavy: list[int] = []
    magic_pairs = 0
    unlinked_morph: list[int] = []
    visual_slides = 0
    has_count = False
    smooth_features: set[str] = set()

    prev_mids: set[str] = set()
    for sl, ts in zip(active_slides, tl_slides):
        if any(el.tag in ("svg", "img", "table", "math") for el in sl.elements):
            visual_slides += 1
        sl_amb = len(ts.get("ambient", []))
        ambient_count += sl_amb
        if sl_amb > 1:
            ambient_heavy.append(sl.number)
        if sl_amb:
            smooth_features.add("data-ambient")
        if ts.get("transition"):
            tr = ts["transition"]["effect"]
            transitions.add(tr)
            if tr == "morph":
                smooth_features.add("morph transition")
        for el in ts.get("elements", []):
            for ev in el.get("events", []):
                eff = ev.get("effect", "")
                if eff:
                    effects.add(eff)
                if eff == "count":
                    has_count = True
                ea = ev.get("ease")
                if ea:
                    eases.add(ea)
                    if ea in ("spring", "elastic"):
                        smooth_features.add(f"{ea} easing")
        for c in ts.get("cues", []):
            kind = c.get("kind")
            if kind and kind != "click":
                cues.add(kind)
                if kind in ("pan", "focus"):
                    smooth_features.add("camera pan/focus")
                if kind == "travel":
                    smooth_features.add("path travel")
        for a in ts.get("actions", []):
            if a.get("kind") == "travel":
                smooth_features.add("path travel")
        mids = {(el.attr("data-morph-id") or "").strip() for el in sl.elements if (el.attr("data-morph-id") or "").strip()}
        shared = mids & prev_mids
        if shared:
            tr = ts["transition"]["effect"] if ts.get("transition") else "none"
            if tr == "morph":
                magic_pairs += 1
            else:
                unlinked_morph.append(sl.number)
        prev_mids = mids

    css_text = re.sub(r"/\*.*?\*/", "", "\n".join(text for _, text in lesson.styles), flags=re.S)
    keyframes = len(re.findall(r"@keyframes\s+[\w-]+", css_text, re.I))

    summary = (
        f"MOTION PROFILE: {n} slide(s) · {fps} fps · visuals on {visual_slides}/{n} slide(s)"
        f" · effects=[{', '.join(sorted(effects)) or 'none'}]"
        f" · cues=[{', '.join(sorted(cues)) or 'none'}]"
        f" · transitions=[{', '.join(sorted(transitions)) or 'none'}]"
        f" · magic-move={magic_pairs} · ambient={ambient_count} · keyframes={keyframes}"
    )

    notes: list[str] = []
    is_pptx = converted(lesson.source)
    if smooth_features and fps < 60:
        notes.append(f'Add data-fps="60" on <html> for smoother {", ".join(sorted(smooth_features))}.')
    if has_count and "tabular-nums" not in lesson.source.lower():
        notes.append("Add font-variant-numeric: tabular-nums on counting numbers so digits don't jitter.")
    if ambient_heavy:
        notes.append(f"Slide(s) {', '.join(map(str, ambient_heavy))} have more than one data-ambient element: keep at most one per slide.")
    if unlinked_morph:
        notes.append(f'Slide(s) {", ".join(map(str, unlinked_morph))} share data-morph-id with the previous slide but do not use data-transition="morph".')
    if not is_pptx and n >= 5:
        generic = {"fade", "appear", "slide-up", "slide-down", "slide-left", "slide-right"}
        if effects and effects <= generic and not (cues & {"move", "morph", "travel", "turn", "scale", "read"}):
            notes.append("All slides use only generic fade/slide effects: mix in semantic motion (count for numbers, "
                         "grow-up + spring for bars, draw for diagrams, words for key rules, morph for changes).")
        if visual_slides == 0:
            notes.append("No inline <svg>, <img>, <table> or <math> visuals across the deck: add clean SVG diagrams, "
                         "icons or charts so viewers see what they hear.")
    return summary, notes


def reference_images(ref: Path, out_dir: Path) -> list:
    """Pictures of the deck's slides, in order: from a PDF, a folder of images or a zip of images."""
    folder = out_dir / "reference"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    exts = (".png", ".jpg", ".jpeg")

    def natural(p: Path):
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]

    if ref.is_dir():
        return sorted((p for p in ref.iterdir() if p.suffix.lower() in exts), key=natural)
    if ref.suffix.lower() == ".zip":
        with zipfile.ZipFile(ref) as z:
            for i, name in enumerate(sorted((n for n in z.namelist() if n.lower().endswith(exts)),
                                            key=lambda n: natural(Path(n)))):
                target = folder / f"ref-{i + 1:03d}{Path(name).suffix.lower()}"
                target.write_bytes(z.read(name))
        return sorted(folder.iterdir(), key=natural)
    if ref.suffix.lower() == ".pdf":
        return _rasterise(ref, folder)
    raise ValueError("the reference must be a PDF, a folder of slide pictures or a zip of them")


def _rasterise(pdf: Path, folder: Path, width: int = 960) -> list:
    """Each page of a PDF as ref-NNN.png, with whatever this machine has."""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(pdf))
        for i, page in enumerate(doc, 1):
            page.render(scale=width / page.get_size()[0]).to_pil().convert("RGB").save(folder / f"ref-{i:03d}.png")
        return sorted(folder.glob("ref-*.png"))
    except ImportError:
        pass
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(str(pdf))
        for i, page in enumerate(doc, 1):
            page.get_pixmap(matrix=fitz.Matrix(width / page.rect.width, width / page.rect.width)).save(
                str(folder / f"ref-{i:03d}.png"))
        return sorted(folder.glob("ref-*.png"))
    except ImportError:
        pass
    tools = [("pdftoppm", ["pdftoppm", "-png", "-scale-to-x", str(width), "-scale-to-y", "-1", str(pdf),
                           str(folder / "ref")]),
             ("mutool", ["mutool", "draw", "-w", str(width), "-o", str(folder / "ref-%03d.png"), str(pdf)]),
             ("gs", ["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r72",
                     f"-sOutputFile={folder / 'ref-%03d.png'}", str(pdf)])]
    for name, cmd in tools:
        if shutil.which(name):
            subprocess.run(cmd, check=True, capture_output=True, timeout=600)
            files = sorted(folder.glob("ref*.png"), key=lambda p: [int(t) if t.isdigit() else t
                                                                    for t in re.split(r"(\d+)", p.name)])
            if files:
                return files
    raise RuntimeError("no PDF renderer here (pypdfium2, PyMuPDF, pdftoppm, mutool or Ghostscript). Ask the user "
                       "for the slides as pictures instead (PowerPoint: File > Export > PNG)")


def direct(lesson_path: Path, storyboard_too: bool, preview_dir, reference=None) -> None:
    """The director's review (tips), motion profile, optionally the storyboard, preview and reference comparison.
    Never fails the check."""
    try:
        from eumolpus.review import estimate, review, storyboard
    except ImportError as e:  # numpy missing
        print(f"REVIEW UNAVAILABLE: {e}")
        return
    lesson = read_lesson(lesson_path)
    try:
        tl = estimate(lesson)
    except Exception as e:  # a review bug must not look like a broken lesson
        print(f"REVIEW UNAVAILABLE: could not time the lesson ({e})")
        return
    print(f"about {_mmss(tl['duration'])} long (estimated)")
    tips = review(lesson, tl)
    for i in tips:
        print(f"TIP      {i}")
    print(f"REVIEW: {len(tips)} tip(s). Fix them, or keep one only for a good reason." if tips else "REVIEW OK: no tips.")
    summary, craft = motion_profile(lesson, tl)
    print(summary)
    for note in craft:
        print(f"CRAFT    {note}")
    if storyboard_too:
        print("\nSTORYBOARD (seconds from the slide start, estimated; «» = the words at that moment)\n")
        print("\n".join(storyboard(tl, lesson)))
    if preview_dir:
        from eumolpus.preview import PreviewUnavailable, preview

        try:
            r = preview(lesson, tl, lesson_path.parent, Path(preview_dir), runtime_dir=runtime_dir())
        except PreviewUnavailable as e:
            print(f"PREVIEW UNAVAILABLE: {e}. Skip the preview; the check and the review still count.")
            return
        except Exception as e:
            print(f"PREVIEW UNAVAILABLE: {e}")
            return
        for w in r.errors:
            print(f"ERROR    The slide runtime failed in the browser: {w}")
        if converted(lesson.source):  # a converted deck looks like the PowerPoint on purpose
            if r.layout:
                kinds = {}
                for w in r.layout:
                    k = next((k for k in ("small text", "cut off", "outside the slide", "slide edge") if k in w),
                             "other")
                    kinds[k] = kinds.get(k, 0) + 1
                print(f"NOTE     {len(r.layout)} layout remark(s) come from the PowerPoint's own design ("
                      + ", ".join(f"{k}: {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1]))
                      + "). They stay as they are: the lesson keeps the deck's look.")
        else:
            for w in r.layout:
                print(f"WARNING  {w}")
        if r.sheets:
            print(f"PREVIEW: {Path(preview_dir) / 'overview.png'} (every slide as it ends) and one sheet per slide "
                  f"({r.sheets[0].name} …) with a frame after every step. Look at them.")
        else:
            print(f"PREVIEW: {len(r.shots)} frame(s) in {preview_dir} (no Pillow for contact sheets).")
        if not r.layout and not r.errors:
            print("LAYOUT OK: nothing outside the slide, cut off, too small or at the edge.")
        if reference:
            compare_reference(lesson, tl, lesson_path, Path(reference), Path(preview_dir))


def compare_reference(lesson, tl, lesson_path: Path, reference: Path, out_dir: Path) -> None:
    from eumolpus.preview import PreviewUnavailable, compare

    try:
        refs = reference_images(reference, out_dir)
    except Exception as e:
        print(f"COMPARE UNAVAILABLE: {e}")
        return
    if not refs:
        print(f"COMPARE UNAVAILABLE: no slide pictures in {reference}")
        return
    n = len(tl["slides"])
    if len(refs) != n:
        print(f"NOTE     The reference has {len(refs)} picture(s), the lesson {n} slide(s): compared the first "
              f"{min(n, len(refs))} in order. Hidden slides are left out of both normally; check the order.")
    try:
        matches = compare(lesson, tl, lesson_path.parent, refs[:n], out_dir, runtime_dir=runtime_dir())
    except PreviewUnavailable as e:
        print(f"COMPARE UNAVAILABLE: {e}")
        return
    except Exception as e:
        print(f"COMPARE UNAVAILABLE: {e}")
        return
    off = [m for m in matches if m.differs > 0.02]
    for m in matches:
        if m.differs > 0.02:
            print(f"DIFFERS  [slide {m.slide}] {m.differs * 100:.1f} % of the slide looks different from the "
                  f"reference: look at {m.sheet}")
    print(f"COMPARE: {out_dir / 'compare.png'} and one compare-NN.png per slide (reference | lesson | "
          "differences in red), each slide as it ends. " +
          (f"{len(off)} slide(s) differ; look at them and say why (a font, a chart, an effect) or fix it."
           if off else "Every slide matches its reference."))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("lesson", type=Path)
    ap.add_argument("--zip", type=Path, help="write a zip with the lesson and its files (only if the check passes)")
    ap.add_argument("--storyboard", action="store_true", help="print what appears when, with the words spoken")
    ap.add_argument("--preview", metavar="DIR", help="write an overview and a contact sheet per slide to DIR")
    ap.add_argument("--reference", type=Path, metavar="PDF|DIR|ZIP",
                    help="with --preview: put every slide next to this picture of the deck (a PDF export of the "
                         "PowerPoint, or its slides as PNG files)")
    ap.add_argument("--brief", type=Path, help="deck-brief.json for order validation (auto-detected if next to HTML)")
    ap.add_argument("--skeleton", action="store_true",
                    help="check a Direction Pack lesson-skeleton.html without requiring local media files on disk")
    ap.add_argument("--accept-design", action="store_true",
                    help="a converted deck's design was changed on purpose: take it as the new design")
    ap.add_argument("--no-review", action="store_true", help="only the check")
    a = ap.parse_args(argv)
    if not a.lesson.is_file():
        print(f"ERROR: {a.lesson} not found")
        return 1
    is_skeleton = a.skeleton or a.lesson.name == "lesson-skeleton.html"
    try:
        if is_skeleton:
            res = check_source(a.lesson.read_text(encoding="utf-8-sig"), folder=None)
        else:
            res = check_file(a.lesson)
    except Exception as e:  # a checker bug must not look like a crash to the agent
        print(f"ERROR: could not check {a.lesson.name}: {e}")
        print("CHECK FAILED: 1 error(s). Fix them and run the check again.")
        return 1
    for i in res.issues:
        print(f"{i.level.upper():8} {i}")
    if not res.ok:  # unreadable or unparsable files end here with a clean message, never a traceback
        print(f"CHECK FAILED: {len(res.errors)} error(s). Fix them and run the check again.")
        return 1
    lesson = read_lesson(a.lesson)
    steps = sum(1 for s in lesson.slides for e in s.elements if e.attr("data-step"))
    afters = sum(1 for s in lesson.slides for e in s.elements if e.attr("data-after"))
    print(f"{len(lesson.slides)} slide(s), {steps} element(s) with data-step"
          + (f", {afters} chained with data-after" if afters else ""))
    if not design_check(a.lesson, a.accept_design):
        print("CHECK FAILED: the design of the converted PowerPoint changed.")
        return 1
    order_check(a.lesson, a.brief)
    print("CHECK OK")
    if a.reference and not a.preview:
        print("NOTE     --reference needs --preview DIR (the comparison is written there).")
    if not a.no_review:
        direct(a.lesson, a.storyboard, a.preview, a.reference)
    if a.zip:
        root = a.lesson.parent.resolve()
        files = used_files(a.lesson)
        with zipfile.ZipFile(a.zip, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(a.lesson, "lesson.html")
            for f in files:
                z.write(f, f.relative_to(root).as_posix())
        print(f"wrote {a.zip} (lesson.html + {len(files)} file(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
