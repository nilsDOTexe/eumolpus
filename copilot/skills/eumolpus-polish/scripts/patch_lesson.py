#!/usr/bin/env python3
"""Safe surgical editor and Studio-tweak preservation auditor for Eumolpus lessons.

Standard library only. Lets Copilot inspect, extract, replace, insert or delete individual
<section data-slide> blocks without disturbing the rest of the HTML file, and verifies that
manual edits made in Eumolpus Studio survived untouched on unchanged slides.

    python patch_lesson.py inspect lesson.html
    python patch_lesson.py get lesson.html 3
    python patch_lesson.py replace lesson.html 3 new_slide3.html
    python patch_lesson.py insert lesson.html 3 extra_slide.html   # after slide 3 (0 = before slide 1)
    python patch_lesson.py delete lesson.html 4
    python patch_lesson.py audit-preserved orig.html lesson.html --changed 3,4
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Set, Tuple

SECTION_TAG_RE = re.compile(r"<(/?)section\b([^>]*)>", re.I)
COMMENT_OR_RAW_RE = re.compile(r"<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>", re.S | re.I)
NARR_RE = re.compile(r"<aside\b[^>]*\bdata-narration\b[^>]*>(.*?)</aside>", re.S | re.I)
HEADING_RE = re.compile(r"<h[1-3]\b[^>]*>(.*?)</h[1-3]>", re.S | re.I)
TAG_STRIP_RE = re.compile(r"<[^>]+>")
ATTR_PAIR_RE = re.compile(r"\b(data-[a-z0-9-]+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+)))?", re.I)
STUDIO_OFFSET_RE = re.compile(r"\[[a-z]+\b[^\]]*[+-]\d+(?:\.\d+)?\s*\]", re.I)
STUDIO_CUE_RE = re.compile(r"\[(pause|voice|speed|mark|unmark|focus|pan|unfocus|read|pulse|shake|flash|move|turn|scale|travel|morph)\b", re.I)
PHONEME_RE = re.compile(r"\[[^\[\]]+\]\(/[^/\n]+/\)")
STUDIO_ATTRS = (
    "data-duration", "data-delay", "data-after", "data-lead-in", "data-tail", "data-transition",
    "data-transition-duration", "data-mark", "data-mark-color", "data-mark-fit",
    "data-ambient", "data-morph-id", "data-fps", "data-decimal", "data-skip",
)


@dataclass
class SlideSpan:
    number: int  # 1-based
    start: int
    end: int
    html: str


def find_slides(source: str) -> List[SlideSpan]:
    """Locate every top-level <section data-slide>...</section> span in document order."""
    masked = COMMENT_OR_RAW_RE.sub(lambda m: " " * len(m.group(0)), source)
    slides: List[SlideSpan] = []
    depth = 0
    slide_start: Optional[int] = None
    slide_depth = 0
    for m in SECTION_TAG_RE.finditer(masked):
        closing = bool(m.group(1))
        attrs = m.group(2) or ""
        if not closing:
            depth += 1
            if slide_start is None and re.search(r"\bdata-slide(?:\s*=|\s|$)", attrs, re.I):
                slide_start = m.start()
                slide_depth = depth
        else:
            if slide_start is not None and depth == slide_depth:
                slides.append(SlideSpan(len(slides) + 1, slide_start, m.end(), source[slide_start:m.end()]))
                slide_start = None
            depth = max(0, depth - 1)
    if slide_start is not None:
        raise ValueError(f"Unclosed <section data-slide> starting at offset {slide_start}")
    return slides


def _title(slide_html: str) -> str:
    m = HEADING_RE.search(slide_html)
    if not m:
        return "(untitled)"
    txt = re.sub(r"\s+", " ", TAG_STRIP_RE.sub(" ", m.group(1))).strip()
    return txt[:60] or "(untitled)"


def _narration(slide_html: str) -> str:
    m = NARR_RE.search(slide_html)
    return m.group(1) if m else ""


def _word_count(narr: str) -> int:
    clean = re.sub(r"<!--.*?-->", " ", narr, flags=re.S)
    clean = re.sub(r"\[[^\]]*\](?!\()", " ", clean)
    return len(re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?", clean))


def _tweak_signature(chunk: str) -> List[str]:
    """Extract notable Studio tweaks (cue offsets, pauses, voices, marks, timing/motion attrs)."""
    found: List[str] = []
    narr = _narration(chunk)
    offsets = STUDIO_OFFSET_RE.findall(narr)
    if offsets:
        found.append(f"offsets({len(offsets)})")
    pauses = re.findall(r"\[pause\b[^\]]*\]", narr, re.I)
    if pauses:
        found.append(f"pause({len(pauses)})")
    voices = re.findall(r"\[voice\s+[^\]]+\]", narr, re.I)
    if voices:
        found.append(f"voice({len(voices)})")
    speeds = re.findall(r"\[speed\s+[^\]]+\]", narr, re.I)
    if speeds:
        found.append(f"speed({len(speeds)})")
    phonemes = PHONEME_RE.findall(narr)
    if phonemes:
        found.append(f"phonemes({len(phonemes)})")
    attrs = sorted({m.group(1).lower() for m in ATTR_PAIR_RE.finditer(chunk) if m.group(1).lower() in STUDIO_ATTRS})
    found.extend(attrs)
    return found


def cmd_inspect(path: Path) -> int:
    source = path.read_text(encoding="utf-8-sig")
    slides = find_slides(source)
    html_m = re.search(r"<html\b[^>]*>", source, re.I)
    html_attrs = []
    if html_m:
        for m in ATTR_PAIR_RE.finditer(html_m.group(0)):
            val = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else (m.group(4) or ""))
            html_attrs.append(f"{m.group(1)}={val}")
    pptx = bool(re.search(r'<meta\s+name="generator"\s+content="Eumolpus (?:PowerPoint|PDF) import', source, re.I))
    print(f"LESSON: {path} · {len(slides)} slide(s)" + (" · Deck import (keep design!)" if pptx else ""))
    if html_attrs:
        print("HTML:   " + ", ".join(html_attrs))
    for s in slides:
        narr = _narration(s.html)
        words = _word_count(narr)
        clicks = len(re.findall(r"\[click\b[^\]]*\]", narr, re.I))
        effects = sorted({(m.group(2) or m.group(3) or m.group(4) or "").lower()
                          for m in ATTR_PAIR_RE.finditer(s.html)
                          if m.group(1).lower() in ("data-enter", "data-each")})
        cues = sorted({m.group(1).lower() for m in STUDIO_CUE_RE.finditer(narr)})
        tweaks = _tweak_signature(s.html)
        extras = []
        if effects:
            extras.append("fx=" + "/".join(effects))
        if cues:
            extras.append("cues=" + ",".join(cues))
        if "<svg" in s.html.lower():
            extras.append("svg")
        if tweaks:
            extras.append("studio=" + ",".join(tweaks))
        print(f"  Slide {s.number:2d} · {_title(s.html)!r} · {words} words · {clicks} click(s)"
              + (f" · {' | '.join(extras)}" if extras else ""))
    return 0


def _validate_slide_snippet(snippet: str) -> str:
    text = snippet.strip()
    found = find_slides(text)
    if len(found) != 1 or found[0].start != 0 or found[0].end != len(text):
        raise ValueError("Slide file must contain exactly one <section data-slide>...</section> element")
    return text


def cmd_get(path: Path, slide_num: int) -> int:
    source = path.read_text(encoding="utf-8-sig")
    slides = find_slides(source)
    if not 1 <= slide_num <= len(slides):
        print(f"ERROR: slide {slide_num} out of range (lesson has {len(slides)} slide(s))", file=sys.stderr)
        return 1
    print(slides[slide_num - 1].html)
    return 0


def cmd_replace(path: Path, slide_num: int, snippet_path: Path) -> int:
    source = path.read_text(encoding="utf-8-sig")
    slides = find_slides(source)
    if not 1 <= slide_num <= len(slides):
        print(f"ERROR: slide {slide_num} out of range (lesson has {len(slides)} slide(s))", file=sys.stderr)
        return 1
    new_slide = _validate_slide_snippet(snippet_path.read_text(encoding="utf-8-sig"))
    target = slides[slide_num - 1]
    updated = source[:target.start] + new_slide + source[target.end:]
    path.write_text(updated, encoding="utf-8")
    print(f"REPLACED slide {slide_num} in {path} (other {len(slides) - 1} slide(s) untouched)")
    return 0


def cmd_insert(path: Path, after_num: int, snippet_path: Path) -> int:
    source = path.read_text(encoding="utf-8-sig")
    slides = find_slides(source)
    if not 0 <= after_num <= len(slides):
        print(f"ERROR: after_num {after_num} out of range (0..{len(slides)})", file=sys.stderr)
        return 1
    new_slide = _validate_slide_snippet(snippet_path.read_text(encoding="utf-8-sig"))
    if after_num == 0:
        if slides:
            pos = slides[0].start
            updated = source[:pos] + new_slide + "\n\n" + source[pos:]
        else:
            m = re.search(r"</body>", source, re.I)
            pos = m.start() if m else len(source)
            updated = source[:pos] + "\n" + new_slide + "\n" + source[pos:]
    else:
        pos = slides[after_num - 1].end
        updated = source[:pos] + "\n\n" + new_slide + source[pos:]
    path.write_text(updated, encoding="utf-8")
    print(f"INSERTED new slide after slide {after_num} in {path} (now {len(slides) + 1} slide(s))")
    return 0


def cmd_delete(path: Path, slide_num: int) -> int:
    source = path.read_text(encoding="utf-8-sig")
    slides = find_slides(source)
    if not 1 <= slide_num <= len(slides):
        print(f"ERROR: slide {slide_num} out of range (lesson has {len(slides)} slide(s))", file=sys.stderr)
        return 1
    if len(slides) == 1:
        print("ERROR: cannot delete the only slide in a lesson", file=sys.stderr)
        return 1
    target = slides[slide_num - 1]
    start, end = target.start, target.end
    while end < len(source) and source[end] in " \t\r\n":
        end += 1
    updated = source[:start] + source[end:]
    path.write_text(updated, encoding="utf-8")
    print(f"DELETED slide {slide_num} from {path} (now {len(slides) - 1} slide(s))")
    return 0


def _html_studio_attrs(source: str) -> dict:
    m = re.search(r"<html\b[^>]*>", source, re.I)
    if not m:
        return {}
    out = {}
    for a in ATTR_PAIR_RE.finditer(m.group(0)):
        k = a.group(1).lower()
        v = a.group(2) if a.group(2) is not None else (a.group(3) if a.group(3) is not None else (a.group(4) or ""))
        out[k] = v
    return out


def cmd_audit(before_path: Path, after_path: Path, changed_spec: str) -> int:
    before_src = before_path.read_text(encoding="utf-8-sig")
    after_src = after_path.read_text(encoding="utf-8-sig")
    before = find_slides(before_src)
    after = find_slides(after_src)
    changed: Set[int] = set()
    if changed_spec.strip():
        for part in changed_spec.split(","):
            part = part.strip()
            if "-" in part:
                lo, hi = part.split("-", 1)
                changed.update(range(int(lo), int(hi) + 1))
            elif part:
                changed.add(int(part))

    issues: List[str] = []
    # Check <html> level Studio settings weren't accidentally dropped
    b_html, a_html = _html_studio_attrs(before_src), _html_studio_attrs(after_src)
    for k in ("data-voice", "data-speed", "data-transition", "data-transition-duration",
              "data-lead-in", "data-tail", "data-decimal", "data-size", "data-fps"):
        if k in b_html and k not in a_html:
            issues.append(f"<html> lost {k}=\"{b_html[k]}\"")

    # Match unchanged slides: exact match when counts match, or content presence when slides were added/removed
    after_set = {s.html for s in after}
    for s in before:
        if s.number in changed:
            continue
        if len(before) == len(after):
            if after[s.number - 1].html != s.html:
                issues.append(f"Untouched slide {s.number} ({_title(s.html)!r}) was modified")
        elif s.html not in after_set:
            issues.append(f"Untouched slide {s.number} ({_title(s.html)!r}) is no longer byte-identical in the new file")

    if issues:
        for i in issues:
            print(f"PRESERVATION ISSUE: {i}")
        print(f"PRESERVED FAILED: {len(issues)} issue(s). Restore untouched slides from the original file.")
        return 1
    kept = len(before) - len(changed & {s.number for s in before})
    print(f"PRESERVED OK: all {kept} untouched slide(s) and <html> settings kept verbatim.")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="list slides, timing/motion summary and Studio tweaks")
    p_ins.add_argument("lesson", type=Path)

    p_get = sub.add_parser("get", help="print the exact HTML of slide N (1-based)")
    p_get.add_argument("lesson", type=Path)
    p_get.add_argument("slide", type=int)

    p_rep = sub.add_parser("replace", help="replace slide N with the <section data-slide> in snippet file")
    p_rep.add_argument("lesson", type=Path)
    p_rep.add_argument("slide", type=int)
    p_rep.add_argument("snippet", type=Path)

    p_add = sub.add_parser("insert", help="insert a new slide after slide N (0 = before slide 1)")
    p_add.add_argument("lesson", type=Path)
    p_add.add_argument("after", type=int)
    p_add.add_argument("snippet", type=Path)

    p_del = sub.add_parser("delete", help="delete slide N")
    p_del.add_argument("lesson", type=Path)
    p_del.add_argument("slide", type=int)

    p_aud = sub.add_parser("audit-preserved", help="verify untouched slides kept all Studio tweaks verbatim")
    p_aud.add_argument("before", type=Path)
    p_aud.add_argument("after", type=Path)
    p_aud.add_argument("--changed", default="", help="comma-separated 1-based slide numbers/ranges changed on purpose")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "inspect":
            return cmd_inspect(a.lesson)
        if a.cmd == "get":
            return cmd_get(a.lesson, a.slide)
        if a.cmd == "replace":
            return cmd_replace(a.lesson, a.slide, a.snippet)
        if a.cmd == "insert":
            return cmd_insert(a.lesson, a.after, a.snippet)
        if a.cmd == "delete":
            return cmd_delete(a.lesson, a.slide)
        if a.cmd == "audit-preserved":
            return cmd_audit(a.before, a.after, a.changed)
    except (OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
