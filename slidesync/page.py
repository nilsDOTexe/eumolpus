"""The page that preview and render load: the lesson plus the runtime, never saved to disk.

Every element inside a slide gets `data-ss-el="<key>"` and every slide `data-ss-slide="<n>"`, so
the runtime finds exactly the elements the timeline talks about. The lesson's own scripts are
blocked by a Content-Security-Policy that only allows SlideSync's runtime (by nonce).
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path

from . import latex
from .lesson import Lesson

RUNTIME_DIR = Path(__file__).with_name("runtime")
RUNTIME_PREFIX = "/_ss/"


def runtime_file(name: str) -> Path | None:
    p = RUNTIME_DIR / name
    return p if name in ("runtime.js", "runtime.css") and p.is_file() else None


def runtime_timeline(timeline: dict) -> dict:
    """Only what the runtime needs (no words, no narration text)."""
    return {
        "size": timeline["size"], "duration": timeline["duration"], "fps": timeline["fps"],
        "slides": [{"index": s["index"], "start": s["start"], "duration": s["duration"], "elements": s["elements"],
                    "focus": s["focus"], "marks": s.get("marks", []),
                    "emphasis": s.get("emphasis", []), "actions": s.get("actions", []), "transition": s.get("transition")}
                   for s in timeline["slides"]],
    }


def new_nonce() -> str:
    return secrets.token_urlsafe(16)


def csp(nonce: str) -> str:
    return (f"script-src 'nonce-{nonce}'; object-src 'none'; base-uri 'self'; "
            "connect-src 'none'; frame-src 'none'; worker-src 'none'")


def build_page(lesson: Lesson, timeline: dict, mode: str, nonce: str) -> str:
    src = lesson.source
    inserts: list[tuple[int, str]] = []
    for s in lesson.slides:
        inserts.append((s.end - (2 if src[s.start:s.end].endswith("/>") else 1), f' data-ss-slide="{s.index}"'))
        for el in s.elements:
            tag = src[el.start:el.end]
            cut = el.end - (2 if tag.endswith("/>") else 1)
            inserts.append((cut, f' data-ss-el="{el.key}"'))
    config = json.dumps({"mode": mode, "timeline": runtime_timeline(timeline)}, ensure_ascii=False)
    config = config.replace("</", "<\\/")
    head = (f'<link rel="stylesheet" href="{RUNTIME_PREFIX}runtime.css">'
            f'<script nonce="{nonce}">window.__SLIDESYNC__={config};</script>'
            f'<script nonce="{nonce}" src="{RUNTIME_PREFIX}runtime.js"></script>')
    if lesson.head_end >= 0:
        inserts.append((lesson.head_end, head))
    elif lesson.body_start >= 0:
        inserts.append((lesson.body_start, head))
    else:
        inserts.append((0, head))
    # LaTeX in slide text becomes MathML (only in this page; the lesson file keeps what the author wrote).
    edits = [(pos, pos, text) for pos, text in inserts]
    edits += latex.replacements(src, [(s.end, s.close) for s in lesson.slides if s.close > s.end])
    # The runtime must run after the slides exist: it waits for DOMContentLoaded.
    out = src
    for a, b, text in sorted(edits, key=lambda x: (x[0], x[1]), reverse=True):
        out = out[:a] + text + out[b:]
    if not out.lstrip()[:15].lower().startswith("<!doctype"):
        out = "<!DOCTYPE html>\n" + out
    return out


LAYOUT_MESSAGES = {
    "outside": "reaches outside the slide",
    "clipped": "is cut off (its content doesn't fit)",
    "small": "is small text ({size} px): hard to read in a video; use at least 24 px, body text 30",
    "edge": "is very close to the slide edge: leave at least 40 px, better 100",
}


def layout_messages(report: list, missing: list) -> list[str]:
    """The runtime's layoutReport() and missingSlides() as readable warnings."""
    out = [f"[slide {n}] This slide is not part of the page the browser shows (e.g. inside <noscript>): "
           "it would be blank." for n in missing]
    for r in report:
        msg = LAYOUT_MESSAGES.get(r["kind"], r["kind"]).format(size=r.get("size"))
        out.append(f"[slide {r['slide'] + 1}] \u201c{r['label']}\u201d {msg}.")
    return out
