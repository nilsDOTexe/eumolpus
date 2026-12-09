"""The design fingerprint of a lesson converted from PowerPoint.

A converted lesson must keep the deck's look exactly: only data-* attributes (animations, timing), ids and the
narration may change. The fingerprint covers everything else, per slide, and sits in the lesson as
<meta name="slidesync-design" content="v1 page:… 1:… 2:…">.
"""

from __future__ import annotations

import hashlib
import re
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

META = "slidesync-design"
TEXT = "\x01"  # marks text tokens
META_RE = re.compile(r'[ \t]*<meta\s+name="slidesync-design"\s+content="[^"]*"\s*/?>\r?\n?', re.I)


class _Tokens(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: Dict[str, List[str]] = {"page": []}
        self.order: List[str] = []
        self.slide: Optional[str] = None
        self.section_depth = 0
        self.slide_depth = 0
        self.skip_depth = 0  # inside <aside data-narration>
        self.aside_depth = 0
        self.spans: List[bool] = []  # per open <span>: was it left out (only id/data-* attributes)?

    def _out(self) -> List[str]:
        return self.parts[self.slide] if self.slide else self.parts["page"]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip_depth:
            if tag == "aside":
                self.aside_depth += 1
            return
        if tag == "meta" and (a.get("name") or "").lower() == META:
            return
        if tag == "aside" and "data-narration" in a:
            self.skip_depth = 1
            self.aside_depth = 1
            return
        if tag == "section":
            self.section_depth += 1
            if "data-slide" in a and self.slide is None:
                self.slide = str(len(self.order) + 1)
                self.order.append(self.slide)
                self.parts[self.slide] = []
                self.slide_depth = self.section_depth
        kept = sorted((k, v or "") for k, v in attrs if k != "id" and not k.startswith("data-"))
        if tag == "span":
            self.spans.append(not kept)
            if not kept:
                return
        self._out().append("<" + tag + "".join(f" {k}={v!r}" for k, v in kept) + ">")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == "span" and not self.skip_depth:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.skip_depth:
            if tag == "aside":
                self.aside_depth -= 1
                if self.aside_depth == 0:
                    self.skip_depth = 0
            return
        if tag == "span" and self.spans:
            if self.spans.pop():
                return
        self._out().append(f"</{tag}>")
        if tag == "section":
            if self.slide is not None and self.section_depth == self.slide_depth:
                self.slide = None
            self.section_depth = max(0, self.section_depth - 1)

    def handle_data(self, data):
        if self.skip_depth:
            return
        out = self._out()
        if out and out[-1].startswith(TEXT):  # text split by a data-only span is still the same text
            out[-1] += data
        else:
            out.append(TEXT + data)


def fingerprints(source: str) -> Tuple[str, List[str]]:
    t = _Tokens()
    t.feed(source)
    t.close()

    def digest(parts: List[str]) -> str:
        norm = []
        for p in parts:
            if p.startswith(TEXT):
                p = " ".join(p[1:].split())
                if not p:
                    continue
            norm.append(p)
        return hashlib.sha256("\x00".join(norm).encode("utf-8")).hexdigest()[:12]

    return digest(t.parts["page"]), [digest(t.parts[s]) for s in t.order]


def stamp(source: str) -> str:
    """The lesson with a fresh fingerprint of its current design."""
    source = META_RE.sub("", source)
    page, slides = fingerprints(source)
    content = "v1 page:" + page + "".join(f" {i}:{h}" for i, h in enumerate(slides, 1))
    tag = f'<meta name="{META}" content="{content}">\n'
    m = re.search(r'<meta\s+name="generator"[^>]*>\r?\n?', source, re.I) or re.search(r"<head[^>]*>\r?\n?", source, re.I)
    if m is None:
        return tag + source
    return source[:m.end()] + tag + source[m.end():]


def stamped(source: str) -> Optional[Dict[str, str]]:
    m = re.search(r'<meta\s+name="slidesync-design"\s+content="([^"]*)"', source, re.I)
    if not m:
        return None
    out = {}
    for part in m.group(1).split()[1:]:
        k, _, v = part.partition(":")
        out[k] = v
    return out


def verify(source: str) -> Optional[List[str]]:
    """None if the lesson has no design fingerprint; else what changed ([] if nothing)."""
    saved = stamped(source)
    if saved is None:
        return None
    page, slides = fingerprints(source)
    changed = []
    count = len([k for k in saved if k != "page"])
    if count != len(slides):
        changed.append(f"the number of slides ({count} in the conversion, {len(slides)} now)")
    if saved.get("page") != page:
        changed.append("the page itself (<head>, <style> or something outside the slides)")
    for i, h in enumerate(slides, 1):
        if str(i) in saved and saved[str(i)] != h:
            changed.append(f"slide {i}")
    return changed
