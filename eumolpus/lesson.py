"""Read a lesson (one HTML file) and edit it without disturbing the rest of the file.

A lesson is plain HTML. Eumolpus only looks at:

* `<section data-slide>`: one slide each, in document order;
* `<aside data-narration>` inside a slide: what Kokoro speaks;
* `data-*` attributes for timing and animation (docs/FORMAT.md), and element ids for cues.

The parser records the exact source span of every tag it cares about. Edits (move a cue, set
`data-duration`, ...) replace only those spans, so the file stays byte-for-byte as uploaded
everywhere else.

Standard library only: the same file runs in the Copilot skill's checker.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
ANIM_ATTRS = ("data-step", "data-out", "data-enter", "data-exit", "data-duration", "data-delay", "data-each",
              "data-after")
DEFAULT_SIZE = (1920, 1080)
HIDE_RE = re.compile(r"(?<![\w-])display\s*:\s*none", re.I)
INVISIBLE_RE = re.compile(r"(?<![\w-])visibility\s*:\s*hidden", re.I)
SMIL_TAGS = {"animate", "animatetransform", "animatemotion", "set"}  # HTMLParser lower-cases tag names
CSS_URL_RE = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)|@import\s+(['"])([^'"]+)\3""", re.IGNORECASE)


# Tags that start a new block of text: an element's label joins text from different blocks with " · ".
BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "dl", "dt", "dd", "figure", "figcaption",
              "blockquote", "header", "footer", "article", "section", "aside", "table", "tr", "td", "th", "hr", "pre"}


def _short(label: str, limit: int = 40) -> str:
    """At most `limit` characters, cut at a word boundary with an ellipsis."""
    if len(label) <= limit:
        return label
    cut = label[:limit].rsplit(" ", 1)[0].rstrip(" ·,;:")
    return cut + "…"


class LessonError(ValueError):
    pass


@dataclass
class Element:
    key: int  # running number of the element inside all slides; the runtime finds it by this
    tag: str
    attrs: Dict[str, Optional[str]]
    start: int  # span of the start tag in the source
    end: int
    slide: int
    label: str = ""
    parent: Optional[int] = None  # key of the enclosing element on the same slide
    hidden: Optional[str] = None  # why the browser doesn't render it ("display:none", "hidden attribute", ...)
    text: str = ""  # all text inside it
    desc: set = field(default_factory=set)  # tag names of everything inside it
    close: int = -1  # start of the closing tag, or -1 (void/unclosed)

    def attr(self, name: str) -> Optional[str]:
        return self.attrs.get(name)

    @property
    def id(self) -> Optional[str]:
        return self.attrs.get("id") or None

    @property
    def animated(self) -> bool:
        return any(a in self.attrs for a in ANIM_ATTRS)


@dataclass
class Slide:
    index: int
    attrs: Dict[str, Optional[str]]
    start: int  # span of the <section> start tag
    end: int
    close: int = -1  # start of </section>
    close_end: int = -1  # end of </section>
    narration: Optional[Tuple[int, int]] = None  # inner span of <aside data-narration>
    narration_count: int = 0
    elements: List[Element] = field(default_factory=list)
    title: str = ""
    text: str = ""
    hidden_inline: Optional[str] = None  # the section itself is hidden by its own style/hidden attribute
    hidden_by: Optional[str] = None  # an element around the section is hidden

    @property
    def number(self) -> int:
        return self.index + 1

    @property
    def skipped(self) -> bool:
        if "data-skip" not in self.attrs:
            return False
        v = (self.attrs.get("data-skip") or "").strip().lower()
        return v not in ("0", "false", "no")

    def element(self, key: int) -> Optional[Element]:
        return next((e for e in self.elements if e.key == key), None)

    def by_id(self, ident: str) -> Optional[Element]:
        return next((e for e in self.elements if e.id == ident), None)


@dataclass
class Resource:
    url: str
    kind: str  # src, href, css, poster, srcset
    pos: int
    tag: str


@dataclass
class Lesson:
    source: str
    path: Optional[Path] = None
    html_attrs: Dict[str, Optional[str]] = field(default_factory=dict)
    html_tag: Optional[Tuple[int, int]] = None
    head_end: int = -1  # position of </head>, or -1
    body_start: int = -1  # end of the <body> start tag, or -1
    title: str = ""
    slides: List[Slide] = field(default_factory=list)
    scripts: List[int] = field(default_factory=list)  # positions of <script> tags
    resources: List[Resource] = field(default_factory=list)
    media: List[Tuple[str, int]] = field(default_factory=list)  # (tag, pos) of video/audio/iframe/...
    styles: List[Tuple[int, str]] = field(default_factory=list)  # (pos, text) of every <style> block
    problems: List[Tuple[str, int]] = field(default_factory=list)  # ("template-slide" | "nested-slide", pos)

    def css_rules(self) -> List[Tuple[str, str, int]]:
        """(selector, declarations, pos) of the simple rules in the lesson's <style> blocks (best effort)."""
        out = []
        for pos, text in self.styles:
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
                sel = m.group(1).strip()
                if sel and not sel.startswith("@"):
                    out.append((sel, m.group(2), pos))
        return out

    def narration_raw(self, slide: Slide) -> str:
        if slide.narration is None:
            return ""
        a, b = slide.narration
        return self.source[a:b]

    def setting(self, slide: Optional[Slide], name: str, default=None):
        """data-<name> from the slide, else from <html>, else default."""
        for attrs in ([slide.attrs] if slide else []) + [self.html_attrs]:
            v = attrs.get(f"data-{name}")
            if v is not None and v.strip() != "":
                return v.strip()
        return default

    @property
    def size(self) -> Tuple[int, int]:
        v = self.html_attrs.get("data-size")
        if v:
            m = re.fullmatch(r"\s*(\d{3,5})\s*[x×]\s*(\d{3,5})\s*", v)
            if m:
                return int(m.group(1)), int(m.group(2))
        return DEFAULT_SIZE

    @property
    def fps(self) -> int:
        v = (self.html_attrs.get("data-fps") or "").strip()
        return 60 if v == "60" else 30

    def element(self, key: int) -> Optional[Element]:
        for s in self.slides:
            e = s.element(key)
            if e:
                return e
        return None

    def line_of(self, pos: int) -> int:
        return self.source.count("\n", 0, pos) + 1


_COMPOUND = re.compile(r"^([A-Za-z][\w-]*|\*)?((?:[.#][\w-]+|\[[^\]]+\])*)$")


def selector_matches(selector: str, tag: str, attrs: Dict[str, Optional[str]], pseudo_ok: bool = False) -> bool:
    """Does a simple CSS selector (tag, .class, #id, [attr], comma lists) match this element?

    Selectors with combinators match nothing; with `pseudo_ok` a trailing :pseudo-class is ignored
    (`.slide:not(.on)` then counts as `.slide`), otherwise selectors with pseudo-classes match nothing.
    """
    classes = (attrs.get("class") or "").split()
    for part in selector.split(","):
        part = part.strip()
        if ":" in part:
            if not pseudo_ok or "::" in part:
                continue
            part = re.sub(r":[\w-]+(?:\([^)]*\))?", "", part)
        m = _COMPOUND.match(part)
        if not m or not part:
            continue
        if m.group(1) not in (None, "*") and m.group(1).lower() != tag:
            continue
        ok = True
        for q in re.findall(r"[.#][\w-]+|\[[^\]]+\]", m.group(2)):
            if q[0] == ".":
                ok = q[1:] in classes
            elif q[0] == "#":
                ok = attrs.get("id") == q[1:]
            else:
                am = re.fullmatch(r"\[\s*([\w-]+)\s*(?:=\s*[\"']?([^\"'\]]*?)[\"']?\s*)?\]", q)
                ok = bool(am) and am.group(1).lower() in attrs and (am.group(2) is None or
                                                                   attrs.get(am.group(1).lower()) == am.group(2))
            if not ok:
                break
        if ok:
            return True
    return False


class _Open:
    """An open (not yet closed) element on the parser's stack."""
    __slots__ = ("tag", "el", "hidden", "closed_details")

    def __init__(self, tag, el, hidden, closed_details):
        self.tag, self.el, self.hidden, self.closed_details = tag, el, hidden, closed_details


class _Parser(HTMLParser):
    def __init__(self, source: str):
        super().__init__(convert_charrefs=True)
        self.src = source
        self.lines = [0]
        for m in re.finditer("\n", source):
            self.lines.append(m.end())
        self.lesson = Lesson(source)
        self.section_depth = 0
        self.slide: Optional[Slide] = None
        self.slide_depth = 0
        self.aside_depth = 0
        self.narr_depth = 0  # aside depth of the open narration, 0 = none
        self.key = 0
        self.in_title = False
        self.heading = 0  # depth of an open h1-h3 while the slide has no title yet
        self.pending: List[Element] = []  # elements still waiting for a text label
        self.block_break = False  # a block started or ended since the last text: labels join parts with " · "
        self.in_style = False
        self.style_buf: List[str] = []
        self.style_pos = 0
        self.stack: List[_Open] = []
        self.template_depth = 0  # inside <template> or <noscript>: the browser doesn't render any of it
        self.skip_tag = "template"
        self.last_el: Optional[Element] = None
        self.anc_hidden: Optional[str] = None
        self.own_hidden: Optional[str] = None

    def pos(self) -> int:
        line, col = self.getpos()
        return self.lines[line - 1] + col

    # --- tags -----------------------------------------------------------------------------
    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, void=True)

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, void=tag in VOID)

    def _start(self, tag: str, attrs, void: bool) -> None:
        a = {k.lower(): v for k, v in attrs}
        if self.template_depth:  # content of <template> is not part of the page
            if tag == self.skip_tag and not void:
                self.template_depth += 1
            elif tag == "section" and "data-slide" in a:
                self.lesson.problems.append((f"{self.skip_tag}-slide", self.pos()))
            return
        top = self.stack[-1] if self.stack else None
        self.anc_hidden = top.hidden if top else None
        self.own_hidden = None
        style = a.get("style") or ""
        if "hidden" in a:
            self.own_hidden = "hidden attribute"
        elif HIDE_RE.search(style):
            self.own_hidden = "display:none"
        elif INVISIBLE_RE.search(style):
            self.own_hidden = "visibility:hidden"
        hidden = self.own_hidden or self.anc_hidden
        if top and top.closed_details and tag != "summary":
            hidden = hidden or "inside a closed <details>"
        self.last_el = None
        self._start_inner(tag, attrs, void)
        if void:
            return
        if tag in ("template", "noscript"):  # with scripts on, <noscript> content is never built either
            self.template_depth, self.skip_tag = 1, tag
        self.stack.append(_Open(tag, self.last_el, hidden, tag == "details" and "open" not in a))

    def _start_inner(self, tag: str, attrs, void: bool) -> None:
        if tag in BLOCK_TAGS:
            self.block_break = True
        start = self.pos()
        text = self.get_starttag_text() or ""
        end = start + len(text)
        a = {k.lower(): v for k, v in attrs}
        L = self.lesson
        if tag == "html" and L.html_tag is None:
            L.html_attrs, L.html_tag = a, (start, end)
        elif tag == "body" and L.body_start < 0:
            L.body_start = end
        elif tag == "title":
            self.in_title = True
        elif tag == "style":
            self.in_style = True
            self.style_buf, self.style_pos = [], start
        elif tag == "script":
            L.scripts.append(start)
        if tag in ("video", "audio", "iframe", "object", "embed", "canvas"):
            L.media.append((tag, start))
        elif tag in SMIL_TAGS:
            L.media.append((tag, start))
        self._resources(tag, a, start)

        if tag == "section" and not void:
            self.section_depth += 1
            if self.slide is None and "data-slide" in a:
                self.slide = Slide(len(L.slides), a, start, end)
                self.slide.hidden_inline, self.slide.hidden_by = self.own_hidden, self.anc_hidden
                self.slide_depth = self.section_depth
                L.slides.append(self.slide)
                return
            if self.slide is not None and "data-slide" in a:
                L.problems.append(("nested-slide", start))
        if tag == "aside" and not void:
            self.aside_depth += 1
            if self.slide is not None and "data-narration" in a and not self.narr_depth:
                self.slide.narration_count += 1
                if self.slide.narration is None:
                    self.slide.narration = (end, end)
                self.narr_depth = self.aside_depth
                return
        if self.slide is not None and not self.narr_depth:
            el = Element(self.key, tag, a, start, end, self.slide.index)
            self.key += 1
            self.last_el = el
            for o in reversed(self.stack):  # enclosing elements of this slide
                if o.el is not None:
                    if el.parent is None:
                        el.parent = o.el.key
                    o.el.desc.add(tag)
            top = self.stack[-1] if self.stack else None
            el.hidden = self.own_hidden or self.anc_hidden or \
                ("inside a closed <details>" if top and top.closed_details and tag != "summary" else None)
            self.slide.elements.append(el)
            if tag == "img":
                el.label = a.get("alt") or a.get("id") or Path(a.get("src") or "image").name
            elif tag in ("svg", "video", "canvas", "iframe"):
                el.label = a.get("aria-label") or a.get("id") or tag
            else:
                self.pending.append(el)
            if tag in ("h1", "h2", "h3") and not self.slide.title:
                self.heading = 1

    def handle_endtag(self, tag):
        if self.template_depth:
            if tag == self.skip_tag:
                self.template_depth -= 1
                if self.template_depth == 0:
                    self._pop(tag)
            return
        self._pop(tag)
        if tag in BLOCK_TAGS:
            self.block_break = True
        L = self.lesson
        if tag == "title":
            self.in_title = False
        elif tag == "style":
            self.in_style = False
            L.styles.append((self.style_pos, "".join(self.style_buf)))
        elif tag == "head" and L.head_end < 0:
            L.head_end = self.pos()
        elif tag in ("h1", "h2", "h3"):
            self.heading = 0
        if tag not in ("aside", "section"):
            for i in range(len(self.pending) - 1, -1, -1):  # the element closes: no more label text
                if self.pending[i].tag == tag:
                    if self.pending[i].label:
                        del self.pending[i]
                    break
        elif tag == "aside" and self.aside_depth:
            if self.narr_depth and self.aside_depth == self.narr_depth:
                if self.slide is not None and self.slide.narration and self.slide.narration_count == 1:
                    self.slide.narration = (self.slide.narration[0], self.pos())
                self.narr_depth = 0
            self.aside_depth -= 1
        elif tag == "section" and self.section_depth:
            if self.slide is not None and self.section_depth == self.slide_depth:
                self.slide.close = self.pos()
                gt = self.src.find(">", self.slide.close)
                self.slide.close_end = gt + 1 if gt >= 0 else len(self.src)
                self.slide = None
                self.pending.clear()
            self.section_depth -= 1

    def _pop(self, tag: str) -> None:
        pos = self.pos()
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i].tag == tag:
                if self.stack[i].el is not None:
                    self.stack[i].el.close = pos
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.in_title:
            self.lesson.title += data
        if self.in_style:
            self.style_buf.append(data)
            for m in CSS_URL_RE.finditer(data):
                url = m.group(2) or m.group(4)
                self.lesson.resources.append(Resource(url.strip(), "css", self.pos(), "style"))
            return
        if self.slide is None or self.narr_depth:
            return
        text = " ".join(data.split())
        if not text:
            return
        self.slide.text += " " + text
        for o in self.stack:
            if o.el is not None:
                o.el.text += " " + text
        if self.heading and (self.heading == 2 or not self.slide.title):  # the whole first heading, also across <br>
            self.slide.title = (self.slide.title + " " + text).strip()[:80]
            self.heading = 2
        sep = " · " if self.block_break else " "
        self.block_break = False
        for el in self.pending:  # labels collect text until they are long enough to recognize
            el.label = _short(el.label + sep + text if el.label else text)
        self.pending = [el for el in self.pending if len(el.label) < 24]

    def _resources(self, tag: str, a: Dict[str, Optional[str]], pos: int) -> None:
        res = self.lesson.resources
        for name in ("src", "poster", "data"):
            if a.get(name):
                res.append(Resource(a[name].strip(), name, pos, tag))
        if a.get("href") and (tag == "link" or tag in ("image", "use")):
            rel = (a.get("rel") or "").lower()
            if tag != "link" or any(r in rel for r in ("stylesheet", "icon", "preload")):
                res.append(Resource(a["href"].strip(), "href", pos, tag))
        if a.get("xlink:href") and tag in ("image", "use"):
            res.append(Resource(a["xlink:href"].strip(), "href", pos, tag))
        if a.get("srcset"):
            for part in a["srcset"].split(","):
                if part.strip():
                    res.append(Resource(part.split()[0], "srcset", pos, tag))
        if a.get("style"):
            for m in CSS_URL_RE.finditer(a["style"]):
                res.append(Resource((m.group(2) or m.group(4)).strip(), "css", pos, tag))


def parse_lesson(source: str, path: Optional[Path] = None) -> Lesson:
    p = _Parser(source)
    p.feed(source)
    p.close()
    lesson = p.lesson
    lesson.path = path
    lesson.title = " ".join(lesson.title.split())
    for s in lesson.slides:
        if s.close < 0:
            raise LessonError(f"Slide {s.number} (line {lesson.line_of(s.start)}): <section data-slide> "
                              "is never closed with </section>.")
    return lesson


def read_lesson(path: Path) -> Lesson:
    path = Path(path)
    try:
        source = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        raise LessonError(f"{path.name} is not UTF-8 text.") from e
    return parse_lesson(source, path)


def is_external(url: str) -> bool:
    return bool(re.match(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:)?//", url)) and not url.startswith("file:")


def is_local_ref(url: str) -> bool:
    """A relative file reference (not external, not data:, not a fragment)."""
    u = url.strip()
    return bool(u) and not is_external(u) and not re.match(r"^(?:data|blob|about|javascript|mailto):", u, re.I) \
        and not u.startswith("#")


# --- editing -------------------------------------------------------------------------------

ATTR_RE = r"""(\s+)({name})(\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?(?=[\s/>])"""


def set_attr(tag_text: str, name: str, value: Optional[str]) -> str:
    """Set (or with None remove) one attribute in a start tag, leaving everything else as is."""
    rx = re.compile(ATTR_RE.format(name=re.escape(name)), re.IGNORECASE)
    m = rx.search(tag_text)
    new = f' {name}="{html.escape(value, quote=True)}"' if value is not None else ""
    if value == "" and name in ("data-slide", "data-narration"):
        new = f" {name}"
    if m:
        return tag_text[: m.start()] + new + tag_text[m.end():]
    if value is None:
        return tag_text
    cut = len(tag_text) - (2 if tag_text.endswith("/>") else 1)
    while cut > 0 and tag_text[cut - 1].isspace():
        cut -= 1
    return tag_text[:cut] + new + tag_text[cut:]


def replace(source: str, start: int, end: int, new: str) -> str:
    return source[:start] + new + source[end:]
