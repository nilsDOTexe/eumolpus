"""Check a lesson before narrating it: structure, cues, animation attributes and files.

Standard library only: the Copilot skill runs this same file before it offers a lesson.
Checks that need the narration (speaking rate) or a browser (content outside the stage) live in
`timing_issues` and in the runtime's layout report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
from urllib.parse import unquote, urlsplit

from .lesson import (ANIM_ATTRS, HIDE_RE, INVISIBLE_RE, Lesson, LessonError, is_external, is_local_ref, parse_lesson,
                     selector_matches)
from .narration import Cue, NarrationError, Pause, Speed, Text, Voice, line_col, parse_narration

SETTINGS = ("data-voice", "data-speed", "data-lead-in", "data-tail", "data-transition", "data-transition-duration",
            "data-decimal")

EFFECT_NAMES = ("fade", "appear", "wipe", "slide-left", "slide-right", "slide-up", "slide-down", "zoom", "pop",
                "draw", "type", "wipe-left", "wipe-right", "wipe-up", "wipe-down", "iris", "blur", "grow-up",
                "grow-down", "grow-left", "grow-right", "grow", "count", "words", "words-highlight", "blur-up",
                "move", "morph", "follow")
EASE_NAMES = ("out", "in-out", "linear", "back", "spring", "snappy", "elastic")
EMPHASIS_NAMES = ("pulse", "shake", "flash")
MORPHABLE = ("path", "polygon", "polyline")
TRANSITION_NAMES = ("none", "fade", "dip", "push-left", "push-right", "push-up", "push-down", "zoom", "wipe", "morph")
AMBIENT_NAMES = ("ken-burns", "zoom-in", "zoom-out", "pan-left", "pan-right", "float")
MARK_NAMES = ("underline", "box", "circle", "highlight")
SVG_GEOMETRY = {"path", "line", "polyline", "polygon", "circle", "ellipse", "rect"}  # what `draw` strokes
NOT_RENDERED_PARENTS = {"defs", "clippath", "mask", "marker", "pattern", "symbol"}  # SVG containers that don't paint
SIZE_RANGE = (320, 3840)  # data-size: each side, even numbers (H.264 needs them)
GREEK_RE = re.compile("[\u0370-\u03ff\u1f00-\u1fff]")
LATEX_RE = re.compile(r"\$\$.+?\$\$|\\\(.+?\\\)|\\\[.+?\\\]|(?<![\w$])\$(?=\S)[^$\n]*[\\^_{}][^$\n]*(?<=\S)\$(?![\w$])", re.S)
WPM_FAST, WPM_SLOW = 200, 110
LONG_SLIDE = 180.0


@dataclass
class Issue:
    level: str  # error | warning
    message: str
    slide: Optional[int] = None  # slide number (1-based)
    line: Optional[int] = None  # line in the HTML file
    key: Optional[int] = None  # element key, if the issue is about one element
    # A safe rewrite of the slide's narration: replace raw[start:end] with text (Studio's "Fix" button)
    fix: Optional[dict] = None

    def __str__(self) -> str:
        where = []
        if self.slide:
            where.append(f"slide {self.slide}")
        if self.line:
            where.append(f"line {self.line}")
        return (f"[{', '.join(where)}] " if where else "") + self.message


@dataclass
class CheckResult:
    issues: List[Issue] = field(default_factory=list)

    @property
    def errors(self) -> List[Issue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.level == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_json(self) -> list:
        return [i.__dict__ for i in self.issues]


def check_source(source: str, folder: Optional[Path] = None) -> CheckResult:
    try:
        lesson = parse_lesson(source)
    except LessonError as e:
        return CheckResult([Issue("error", str(e))])
    return check(lesson, folder)


def check_file(path: Path) -> CheckResult:
    path = Path(path)
    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        return CheckResult([Issue("error", f"Cannot read {path.name}: {e}")])
    return check_source(source, path.parent)


def _number(v: Optional[str], lo: float, hi: float) -> bool:
    try:
        return lo <= float(v) <= hi  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def check(lesson: Lesson, folder: Optional[Path] = None) -> CheckResult:
    res = CheckResult()

    def add(level: str, msg: str, slide=None, pos: Optional[int] = None, key: Optional[int] = None) -> None:
        res.issues.append(Issue(level, msg, slide, lesson.line_of(pos) if pos is not None else None, key))

    if not lesson.slides:
        add("error", "No slides found. Each slide must be a <section data-slide> element.")
        return res

    ids: dict = {}
    for s in lesson.slides:
        for el in s.elements:
            if el.id:
                ids.setdefault(el.id, []).append(s.number)
    for ident, where in ids.items():
        if len(where) > 1:
            if len(set(where)) < len(where):
                dup = sorted({n for n in where if where.count(n) > 1})
                add("error", f"id \"{ident}\" is used twice on slide {_list(dup)}: cues and marks need a unique id "
                             "per slide.", dup[0])
            if len(set(where)) > 1:
                add("warning", f"id \"{ident}\" is used on slides {_list(sorted(set(where)))}. That works (cues "
                               "refer to the element on their own slide), but unique ids are clearer.")

    for name in SETTINGS:
        _check_setting(lesson.html_attrs.get(name), name, None, lesson.html_tag[0] if lesson.html_tag else None,
                       add)
    if "data-size" in lesson.html_attrs:
        _check_size(lesson.html_attrs["data-size"], add)
    if "data-fps" in lesson.html_attrs:
        v = (lesson.html_attrs["data-fps"] or "").strip()
        if v not in ("30", "60"):
            add("warning", f"data-fps=\"{v}\" is not supported; use 30 or 60.", None,
                lesson.html_tag[0] if lesson.html_tag else None)

    for kind, pos in lesson.problems:
        if kind in ("template-slide", "noscript-slide"):
            tag = kind.split("-")[0]
            add("error", f"<section data-slide> inside <{tag}> is never shown. Move it out of the <{tag}>.",
                None, pos)
        else:
            add("error", "<section data-slide> inside another slide: slides can't be nested. Close the first "
                         "</section> before the next slide.", None, pos)
    css_rules = [(sel, body) for sel, body, _ in lesson.css_rules()]
    for s in lesson.slides:
        if s.hidden_by:
            add("error", f"This slide sits inside a hidden element ({s.hidden_by}), so it is never shown. "
                         "Slides must be direct, visible parts of the page.", s.number, s.start)
        elif s.hidden_inline:
            add("warning", f"This slide is hidden by its own {s.hidden_inline}: it would show as a blank frame. "
                           "Don't hide slides; Eumolpus shows one at a time.", s.number, s.start)
        for sel, body in css_rules:
            if (HIDE_RE.search(body) or INVISIBLE_RE.search(body)) and selector_matches(sel, "section", s.attrs, True):
                add("warning", f"The CSS rule \"{sel.strip()[:50]}\" hides slides (display:none / "
                               "visibility:hidden). Slides must stay visible.", s.number, s.start)
                break

    prev_active = None
    for s in lesson.slides:
        n = s.number
        if s.skipped:
            continue
        for name in SETTINGS:
            _check_setting(s.attrs.get(name), name, n, s.start, add)
        if "data-size" in s.attrs:
            add("warning", "data-size only works on <html>; on a slide it is ignored.", n, s.start)
        for pos, tex in _latex_problems(lesson.source, s):
            if _latex_converts():
                add("warning", f"The formula {_short(tex)} can't be converted to MathML and shows literally. Check its "
                               "LaTeX, or write it as <math>.", n, lesson.line_of(pos))
            else:
                add("warning", "LaTeX like $x^2$: Eumolpus converts it to MathML, but this checker can't test the "
                               "formula. Prefer <math> (MathML) or SVG where you can.", n, s.start)
                break
        typeset = next((el for el in s.elements if el.tag.startswith("mjx-") or re.search(
            r"(^|\s)(katex|katex-display|MathJax\w*)(\s|$)", el.attr("class") or "")), None)
        if typeset is not None:  # copied from a web page: the HTML and the hidden MathML both show (x2x2)
            add("warning", f"<{typeset.tag}> is KaTeX/MathJax output copied from a web page; without their CSS and "
                           "scripts it shows garbled or twice. Write the formula as LaTeX ($…$) or <math>.",
                n, typeset.start, typeset.key)
        if s.narration_count > 1:
            add("error", "More than one <aside data-narration> on this slide. Use one per slide.", n, s.start)
        if s.narration is None:
            add("warning", "No <aside data-narration>: the slide shows silently for its lead-in and tail.", n,
                s.start)
            narr = None
        else:
            raw = lesson.narration_raw(s)
            try:
                narr = parse_narration(raw)
            except NarrationError as e:
                line, _ = line_col(lesson.source, s.narration[0] + e.pos)
                res.issues.append(Issue("error", str(e), n, line))
                narr = None
            if narr is not None and not narr.spoken_text and not any(c for c in narr.items):
                add("warning", "The narration is empty: the slide shows silently for its lead-in and tail.", n,
                    s.narration[0])
            if narr is not None:
                from .models import VOICES

                for it in narr.items:
                    if isinstance(it, Voice) and it.value is not None and it.value not in VOICES:
                        add("error", f"[voice {it.value}]: unknown voice. Examples: af_heart, am_michael, bf_emma, "
                                     "bm_george.", n, s.narration[0] + it.span[0])
        clicks = narr.clicks if narr else None

        steps = {}
        by_key = {e.key: e for e in s.elements}
        for el in s.elements:
            for name in ANIM_ATTRS:
                if name in el.attrs and el.attrs[name] is None:
                    add("error", f"<{el.tag}> {name} needs a value, e.g. {name}=\"1\".", n, el.start, el.key)
            v = el.attr("data-step")
            if v is None:
                continue
            if not re.fullmatch(r"\s*\d+\s*", v) or int(v) < 1:
                add("error", f"<{el.tag}> data-step=\"{v}\": must be a whole number from 1.", n, el.start, el.key)
                continue
            steps.setdefault(int(v), []).append(el)
        top = max(steps) if steps else 0
        gaps = [k for k in range(1, top + 1) if k not in steps]
        if gaps:
            add("error", f"data-step numbers must count up from 1 without gaps; missing {_list(gaps)}.", n, s.start)
        if clicks is not None and clicks != top:
            add("error", f"The narration has {clicks} [click] cue(s), but the steps go up to {top}. "
                         "Use one [click] per step.", n, s.narration[0] if s.narration else s.start)
        if narr:  # two clicks with nothing between them fire at the same moment
            k, prev = 0, None
            for it in narr.items:
                if isinstance(it, Cue) and it.kind == "click":
                    k += 1
                    if prev == k - 1 and not it.offset:
                        add("warning", f"[click] [click] with no words or pause between: steps {k - 1} and {k} appear "
                                       "together. Use one step for both, or put words between the clicks.",
                            n, s.narration[0] + it.span[0])
                    prev = k
                elif isinstance(it, (Text, Pause)):
                    prev = None
            _check_passage_breaks(narr, s, n, add)

        targets = set()
        for c in (narr.cues if narr else []):
            if c.target is None:
                continue
            targets.add(c.target)
            el = s.by_id(c.target)
            pos = s.narration[0] + c.span[0] if s.narration else s.start
            if el is None:
                add("error", f"[{c.kind} {c.target}]: no element with id=\"{c.target}\" on this slide.", n, pos)
            elif c.kind == "show" and el.attr("data-step") is not None:
                add("warning", f"#{c.target} has data-step and a [show] cue: it enters at whichever comes first and "
                               "the other one does nothing. Use only one.", n, pos, el.key)
            if c.kind == "read" and el is not None and not el.text.strip():
                add("warning", f"[read {c.target}]: the element has no text to read along.", n, pos, el.key)
            if c.to is not None:
                other = s.by_id(c.to)
                what = f"[{c.kind} {c.target} {'along' if c.kind == 'travel' else 'to'} {c.to}]"
                if other is None:
                    add("error", f"{what}: no element with id=\"{c.to}\" on this slide.", n, pos)
                elif c.kind == "morph" and (el is None or el.tag not in MORPHABLE or other.tag not in MORPHABLE):
                    add("error", f"{what}: morph works from one SVG <path> to another <path> (or <polygon>, "
                                 "<polyline>).", n, pos)
                elif c.kind == "travel" and other.tag not in SVG_GEOMETRY:
                    add("error", f"{what}: the element travels along an SVG shape (<path>, <line>, <circle>, …), "
                                 f"not a <{other.tag}>.", n, pos)
        _check_after_chains(s, narr, n, add)
        if narr is not None:
            _check_focus_targets(s, narr, by_key, css_rules, add)
        for el in s.elements:  # a step on something the page never displays plays to nobody
            if el.attr("data-step") is not None and el.hidden and "details" in el.hidden:
                add("warning", f"<{el.tag}> data-step: the element is {el.hidden}, so its step shows nothing. Open the "
                               "<details> (<details open>) or move the element out.", n, el.start, el.key)
        up_slide = any(re.search(r"text-transform\s*:\s*uppercase", b, re.I) and selector_matches(sel, "section", s.attrs)
                       for sel, b in css_rules) or bool(re.search(r"text-transform\s*:\s*uppercase",
                                                                  s.attrs.get("style") or "", re.I))
        if up_slide and GREEK_RE.search(s.text):
            add("warning", _GREEK_MSG.format(what="This slide"), n, s.start)
        for el in s.elements:
            _check_nesting(el, s, narr, by_key, n, add)
            if not up_slide and GREEK_RE.search(el.text) and _uppercased(el, css_rules) and \
                    not any(_uppercased(by_key[k], css_rules) for k in _ancestors(el, by_key)):
                add("warning", _GREEK_MSG.format(what=f"<{el.tag}>"), n, el.start, el.key)
            for name in ("data-enter", "data-exit", "data-each"):
                v = el.attr(name)
                if v is not None and v.strip().lower() not in EFFECT_NAMES:
                    add("error", f"<{el.tag}> {name}=\"{v}\": unknown effect. Use one of: {', '.join(EFFECT_NAMES)}.",
                        n, el.start, el.key)
            for name, hi in (("data-duration", 60), ("data-delay", 60), ("data-move-duration", 60)):
                v = el.attr(name)
                if v is not None and not _number(v, 0, hi):
                    add("error", f"<{el.tag}> {name}=\"{v}\": must be seconds from 0 to {hi}.", n, el.start, el.key)
            out = el.attr("data-out")
            if out is not None:
                if not re.fullmatch(r"\s*\d+\s*", out) or not 1 <= int(out) <= max(top, 1) or (clicks is not None
                                                                                                and int(out) > clicks):
                    add("error", f"<{el.tag}> data-out=\"{out}\": must be the number of an existing step.", n, el.start,
                        el.key)
                elif el.attr("data-step") and el.attr("data-step").strip().isdigit() and \
                        int(out) <= int(el.attr("data-step")):
                    add("warning", f"<{el.tag}> leaves (data-out={out}) before or when it enters "
                                   f"(data-step={el.attr('data-step')}).", n, el.start, el.key)
            if el.attr("data-exit") is not None and el.attr("data-out") is None and \
                    not (el.id and narr and any(c.kind == "hide" and c.target == el.id for c in narr.cues)):
                add("warning", f"<{el.tag}> has data-exit but never leaves: add data-out=\"n\" or a [hide id] cue.",
                    n, el.start, el.key)
            for name in ("data-ease", "data-ease-out"):
                ease = el.attr(name)
                if ease is not None and ease.strip().lower() not in EASE_NAMES:
                    add("error", f"<{el.tag}> {name}=\"{ease}\": unknown easing. Use one of: {', '.join(EASE_NAMES)}.",
                        n, el.start, el.key)
            _check_extras(s, el, n, add)
            for name, lo, hi in (("data-zoom", 1, 4), ("data-stagger", 0, 5)):
                v = el.attr(name)
                if v is not None and not _number(v, lo, hi):
                    add("error", f"<{el.tag}> {name}=\"{v}\": must be a number from {lo} to {hi}.", n, el.start,
                        el.key)
            mark = el.attr("data-mark")
            if mark is not None and mark.strip().lower() not in MARK_NAMES:
                add("error", f"<{el.tag}> data-mark=\"{mark}\": unknown mark. Use one of: {', '.join(MARK_NAMES)}.",
                    n, el.start, el.key)
            effects = {(el.attr(a) or "").strip().lower() for a in ("data-enter", "data-exit")}
            if "draw" in effects and el.tag not in SVG_GEOMETRY and not el.desc & SVG_GEOMETRY:
                add("warning", f"<{el.tag}> uses the draw effect but contains no SVG shapes (path, line, circle, "
                               "rect, ...); it wipes in instead.", n, el.start, el.key)
            if "type" in effects and not el.text.strip():
                add("warning", f"<{el.tag}> uses the type effect but has no text; it fades in instead.", n, el.start,
                    el.key)
            if effects - {""} and any(by_key[k].tag in NOT_RENDERED_PARENTS for k in _ancestors(el, by_key)):
                add("warning", f"<{el.tag}> sits inside <{next(by_key[k].tag for k in _ancestors(el, by_key) if by_key[k].tag in NOT_RENDERED_PARENTS)}>"
                               ", which isn't drawn itself: its animation has no visible effect.", n, el.start, el.key)
        _check_magic_move(lesson, prev_active, s, narr, add)
        prev_active = s

    for pos in lesson.scripts:
        add("warning", "<script> is ignored: Eumolpus controls time, so scripts don't run in preview or video.",
            None, pos)
    for tag, pos in lesson.media:
        if tag in ("animate", "animatetransform", "animatemotion", "set"):
            add("warning", f"SVG <{tag}> (SMIL) starts when the slide starts and keeps running on the "
                           "slide's clock; begin events like click never fire. Prefer data-enter or CSS @keyframes "
                           "for things that must appear at a cue.",
                None, pos)
            continue
        what = {"video": "Videos", "audio": "Audio elements", "iframe": "Embedded pages",
                "canvas": "Canvas drawings"}.get(tag, f"<{tag}> elements")
        add("warning", f"{what} aren't time-controlled; the video shows them as they look when loaded.",
            None, pos)
    seen = set()
    for r in lesson.resources:
        url = r.url
        if url in seen:
            continue
        seen.add(url)
        if is_external(url):
            add("warning", f"External file {_short(url)} won't load: rendering is offline. Put it in the lesson "
                           "zip and use a relative path.", None, r.pos)
            continue
        if not is_local_ref(url):
            continue
        rel = unquote(urlsplit(url).path)
        if rel.startswith("/") or ".." in Path(rel).parts:
            add("error", f"{_short(url)}: use a path inside the lesson folder (no leading / or ..).", None, r.pos)
            continue
        if rel.lower().endswith(".gif"):
            add("warning", f"{_short(url)}: animated GIFs don't follow the timeline; they may freeze or jump.",
                None, r.pos)
        if folder is not None and rel and not (Path(folder) / rel).is_file():
            add("error", f"File not found: {rel}. Upload it with the lesson (as a zip).", None, r.pos)
    res.issues += speech_issues(lesson)
    return res


_GREEK_MSG = ("{what}: text-transform: uppercase turns Greek letters into capitals (π becomes Π). Put the letter "
              "in a <span style=\"text-transform:none\">, or drop the uppercase style here.")


def _ancestors(el, by_key) -> list:
    out = []
    k = el.parent
    while k is not None and k in by_key:
        out.append(k)
        k = by_key[k].parent
    return out


def _uppercased(el, css_rules) -> bool:
    """The element itself is set to text-transform: uppercase by its inline style or a simple CSS rule."""
    rx = re.compile(r"text-transform\s*:\s*uppercase", re.I)
    return bool(rx.search(el.attr("style") or "")) or any(
        rx.search(body) and selector_matches(sel, el.tag, el.attrs) for sel, body in css_rules)


def _check_size(v, add) -> None:
    m = re.fullmatch(r"\s*(\d+)\s*[x×]\s*(\d+)\s*", v or "")
    if not m:
        add("error", f"data-size=\"{v}\": must be WIDTHxHEIGHT in pixels, e.g. 1920x1080.")
        return
    w, h = int(m.group(1)), int(m.group(2))
    lo, hi = SIZE_RANGE
    if not (lo <= w <= hi and lo <= h <= hi) or w % 2 or h % 2:
        add("error", f"data-size=\"{v}\": each side must be an even number from {lo} to {hi}.")
    elif not 0.25 <= w / h <= 4:
        add("error", f"data-size=\"{v}\": at most 4 times as wide as high (or high as wide); videos this "
                     "extreme can't be encoded.")
    elif abs(w / h - 16 / 9) > 0.01:
        add("warning", f"data-size=\"{v}\" is not 16:9; the video gets black bars on a normal screen.")


def _check_extras(s, el, n, add) -> None:
    """Attributes of the in-place effects, emphasis, stagger, draw and count."""
    def err(msg):
        add("error", f"<{el.tag}> {msg}", n, el.start, el.key)

    effects = {(el.attr(a) or "").strip().lower() for a in ("data-enter", "data-exit")}
    if el.attr("data-each") is not None and not el.attr("data-stagger"):
        add("warning", f'<{el.tag}> data-each only works together with data-stagger.', n, el.start, el.key)
    v = el.attr("data-move")
    if v is not None and not re.fullmatch(r"\s*[+-]?\d+(\.\d+)?\s*,\s*[+-]?\d+(\.\d+)?\s*", v):
        err(f'data-move="{v}": must be two pixel numbers "dx,dy", e.g. data-move="300,-80".')
    if "move" in effects and v is None:
        err('the move effect needs data-move="dx,dy".')
    if "morph" in effects:
        if el.tag == "path" and not el.attr("data-morph"):
            err('the morph effect on a <path> needs data-morph="…" with the path data of the new shape.')
        elif el.tag in ("polygon", "polyline") and not el.attr("data-morph-points"):
            err(f'the morph effect on a <{el.tag}> needs data-morph-points="…".')
        elif el.tag not in ("path", "polygon", "polyline"):
            err("the morph effect works on an SVG <path>, <polygon> or <polyline>.")
    f = el.attr("data-follow")
    if f is not None or "follow" in effects:
        other = s.by_id((f or "").strip().lstrip("#"))
        if other is None:
            err(f'data-follow="{f or ""}": name the id of an SVG shape on this slide, e.g. data-follow="#curve".')
        elif other.tag not in SVG_GEOMETRY:
            err(f'data-follow="{f}": the element follows an SVG shape (<path>, <line>, …), not a <{other.tag}>.')
    for name, allowed in (("data-emphasis", EMPHASIS_NAMES), ("data-stagger-from", ("first", "last", "center")),
                          ("data-draw", ("sequence", "parallel")), ("data-follow-rotate", ("auto", "none")),
                          ("data-ambient", AMBIENT_NAMES)):
        v = el.attr(name)
        if v is not None and v.strip().lower() not in allowed:
            err(f'{name}="{v}": use one of: {", ".join(allowed)}.')
    for name, lo, hi in (("data-draw-order", 0, 999), ("data-draw-delay", 0, 60), ("data-decimals", 0, 6),
                         ("data-stagger-max", 0, 60)):
        v = el.attr(name)
        if v is not None and not _number(v, lo, hi):
            err(f'{name}="{v}": must be a number from {lo} to {hi}.')
    v = el.attr("data-to")
    if v is not None and not re.fullmatch(r"\s*[+-]?\d+(\.\d+)?\s*", v.replace(",", "")):
        err(f'data-to="{v}": must be a number.')


def _check_magic_move(lesson: Lesson, prev_slide, s, narr, add) -> None:
    """Validate data-morph-id uniqueness, pairing across consecutive slides, and incoming visibility."""
    n = s.number
    seen: dict = {}
    for el in s.elements:
        if "data-morph-id" not in el.attrs:
            continue
        mid = (el.attr("data-morph-id") or "").strip()
        if not mid:
            add("warning", f"<{el.tag}> data-morph-id is empty: give it a name shared with the next or previous slide.",
                n, el.start, el.key)
            continue
        if mid in seen:
            add("warning", f'data-morph-id="{mid}" is used twice on slide {n}: only the first element morphs.',
                n, el.start, el.key)
        else:
            seen[mid] = el
    if prev_slide is None:
        return
    prev_ids = {(el.attr("data-morph-id") or "").strip() for el in prev_slide.elements if (el.attr("data-morph-id") or "").strip()}
    tr = (lesson.setting(s, "transition", "none") or "none").strip().lower()
    shared = set(seen) & prev_ids
    if tr == "morph" and not shared:
        add("warning", 'data-transition="morph" has no matching data-morph-id on the previous slide; it will simply fade.',
            n, s.start)
    if shared and tr != "none":
        shows = {c.target for c in (narr.cues if narr else []) if c.kind == "show" and c.target}
        in_place = {"move", "morph", "follow"}
        for mid in sorted(shared):
            el = seen[mid]
            enter = (el.attr("data-enter") or "").strip().lower()
            has_enter = bool(enter and enter not in in_place)
            if el.attr("data-step") is not None or el.attr("data-after") is not None or has_enter or (el.id and el.id in shows):
                add("warning", f'<{el.tag}> data-morph-id="{mid}" is hidden at slide start (data-step, data-enter, data-after or [show]): '
                               "remove those on the incoming morph target so it is visible during the transition.",
                    n, el.start, el.key)


def _after_target(el) -> Optional[str]:
    v = (el.attr("data-after") or "").strip().lstrip("#")
    return v or None


def _after_root(s, el):
    """Walk data-after links safely, returning the root anchor element (or None if broken/cyclic)."""
    seen = {el.key}
    cur = el
    while True:
        tid = _after_target(cur)
        if not tid:
            return cur
        nxt = s.by_id(tid)
        if nxt is None or nxt.key in seen:
            return None
        seen.add(nxt.key)
        cur = nxt


def _check_after_chains(s, narr, n, add) -> None:
    """Validate data-after="id" references: target exists, no self/cycle, no double-trigger, anchor animates."""
    shows = {c.target for c in (narr.cues if narr else []) if c.kind == "show" and c.target}
    reported_cycles = set()
    for el in s.elements:
        tid = _after_target(el)
        if tid is None:
            if "data-after" in el.attrs and el.attrs["data-after"] is not None:
                add("error", f'<{el.tag}> data-after="{el.attrs["data-after"]}": name the id of an element on this slide.',
                    n, el.start, el.key)
            continue
        if el.id and tid == el.id:
            add("error", f'<{el.tag}> data-after="{tid}": an element cannot appear after itself.', n, el.start, el.key)
            continue
        target = s.by_id(tid)
        if target is None:
            add("error", f'<{el.tag}> data-after="{tid}": no element with id="{tid}" on this slide.',
                n, el.start, el.key)
            continue
        if el.attr("data-step") is not None or (el.id and el.id in shows):
            other = "data-step" if el.attr("data-step") is not None else "a [show] cue"
            add("warning", f'<{el.tag}> has both data-after="{tid}" and {other}: use only one to avoid conflicting triggers.',
                n, el.start, el.key)
        # Cycle check
        seen = {el.key}
        cur = target
        cyclic = False
        while cur is not None:
            if cur.key in seen:
                cyclic = True
                break
            seen.add(cur.key)
            nxt_id = _after_target(cur)
            cur = s.by_id(nxt_id) if nxt_id else None
        if cyclic:
            if el.key not in reported_cycles:
                reported_cycles.update(seen)
                add("error", f'<{el.tag}> data-after="{tid}": circular dependency (elements cannot wait on each other).',
                    n, el.start, el.key)
            continue
        has_enter = (
            target.attr("data-step") is not None
            or target.attr("data-enter") is not None
            or target.attr("data-each") is not None
            or _after_target(target) is not None
            or (target.id and target.id in shows)
        )
        if not has_enter:
            add("warning", f'<{el.tag}> data-after="{tid}": #{tid} is already visible from slide start (has no entrance); '
                           "give #{tid} a data-step/data-enter or move this element onto a step.".replace("#{tid}", f"#{tid}"),
                n, el.start, el.key)


def _effective_step(s, el) -> Optional[int]:
    root = _after_root(s, el) if _after_target(el) else el
    if root is None:
        return None
    v = root.attr("data-step")
    return int(v) if v and v.strip().isdigit() else None


def _check_nesting(el, s, narr, by_key, n, add) -> None:
    """A child can't appear before the parent it sits in, after the parent has left, or fight a parent stagger."""
    shows = {c.target for c in (narr.cues if narr else []) if c.kind == "show" and c.target}
    step_num = _effective_step(s, el)
    el_has_trigger = (el.attr("data-step") is not None or _after_target(el) is not None
                      or (el.id and el.id in shows))
    el_enter_only = not el_has_trigger and (el.attr("data-enter") is not None or el.attr("data-each") is not None)
    for k in _ancestors(el, by_key):
        anc = by_key[k]
        a_step_num = _effective_step(s, anc)
        a_out = anc.attr("data-out")
        anc_enters_later = (a_step_num is not None or (anc.id and anc.id in shows) or _after_target(anc) is not None)
        if step_num is not None and a_step_num is not None and step_num < a_step_num:
            add("warning", f"<{el.tag}> data-step={step_num} is earlier than its parent <{anc.tag}> (data-step={a_step_num}): "
                           "it only appears with the parent.", n, el.start, el.key)
            break
        if a_out and a_out.strip().isdigit() and step_num is not None and step_num >= int(a_out):
            add("warning", f"<{el.tag}> data-step={step_num} comes after its parent <{anc.tag}> has left "
                           f"(data-out={a_out}): it never shows.", n, el.start, el.key)
            break
        if el_enter_only and anc_enters_later:
            add("warning", f"<{el.tag}> has data-enter without data-step/data-after inside a stepped parent <{anc.tag}>: "
                           "it animates invisibly at slide start. Remove data-enter here or chain it with data-after.",
                n, el.start, el.key)
            break
        if el_has_trigger and anc.attr("data-stagger") is not None:
            sel = (anc.attr("data-stagger-of") or "").strip().lower()
            is_staggered_child = (el.parent == anc.key and not sel) or (sel and sel == el.tag)
            if is_staggered_child:
                add("warning", f"<{el.tag}> has its own step/cue inside a data-stagger parent <{anc.tag}>: "
                               "both animations compete on the same element. Use either data-stagger or per-child steps.",
                    n, el.start, el.key)
                break


def _check_passage_breaks(narr, s, n, add) -> None:
    """[speed]/[voice] (or their end) between two words of one sentence: Kokoro speaks each passage on its own,
    so the sentence breaks there with a change in tone. Once per slide."""
    items = narr.items
    for i, it in enumerate(items):
        if not isinstance(it, (Speed, Voice)):
            continue
        before = next((x.text for x in reversed(items[:i]) if isinstance(x, Text) and x.text.strip()), None)
        after = next((x.text for x in items[i + 1:] if isinstance(x, Text) and x.text.strip()), None)
        if isinstance(items[i - 1] if i else None, Pause):
            continue  # a [pause] right before it already breaks the sentence
        if before and after and not re.search(r"[.!?:;…]\W*$", before.rstrip()):
            tag = ("[speed]" if it.value is not None else "[/speed]") if isinstance(it, Speed) else \
                ("[voice]" if it.value is not None else "[/voice]")
            add("warning", f"{tag} in the middle of a sentence: the voice starts a new passage there, so the sentence "
                           "breaks with a change in tone. Put it at the start or end of a sentence.",
                n, s.narration[0] + it.span[0])
            return


def _check_focus_targets(s, narr, by_key, css_rules, add) -> None:
    """Cues on a target that is hidden, or not on the slide yet / any more when the cue fires."""
    clicks = 0
    items = narr.items
    for i, it in enumerate(items):
        if not isinstance(it, Cue):
            continue
        if it.kind == "click":
            clicks += 1
            continue
        only_hidden = it.kind == "show"  # [show] itself reveals the element
        if it.target is None or (it.kind not in ("focus", "pan", "mark", "move", "morph", "travel", "turn", "scale",
                                                  "read", "pulse", "shake", "flash", "hide") and not only_hidden):
            continue
        el = s.by_id(it.target)
        if el is None:
            continue
        pos = s.narration[0] + it.span[0] if s.narration else s.start
        what = f"[{it.kind} {it.target}]"
        chain = [el] + [by_key[k] for k in _ancestors(el, by_key)]
        reason = el.hidden or next((f"CSS rule {sel.strip()[:40]}" for sel, body in css_rules if HIDE_RE.search(body)
                                    for e in chain if selector_matches(sel, e.tag, e.attrs)), None)
        if reason:
            add("warning", f"{what}: the element is not displayed ({reason}), so the cue points at nothing.",
                s.number, pos, el.key)
            continue
        if only_hidden:
            continue
        # Follow data-after chains on the element and its ancestors to find when it actually becomes visible
        roots = []
        for e in chain:
            r = _after_root(s, e) if _after_target(e) else e
            if r is not None:
                roots.append(r)
        step = max((int(e.attr("data-step")) for e in roots if (e.attr("data-step") or "").strip().isdigit()),
                   default=0)
        out = min((int(e.attr("data-out")) for e in chain if (e.attr("data-out") or "").strip().isdigit()),
                  default=None)
        root_ids = {r.id for r in roots if r.id} | {it.target}
        shown_later = any(isinstance(c, Cue) and c.kind == "show" and c.target in root_ids for c in items[i + 1:])
        shown_before = any(isinstance(c, Cue) and c.kind == "show" and c.target in root_ids for c in items[:i])
        if step > clicks or (shown_later and not shown_before and not step):
            add("warning", f"{what} comes before the element appears (it enters at "
                           f"{'click ' + str(step) if step > clicks else 'its [show] cue'}). Move the cue after it.",
                s.number, pos, el.key)
        elif out is not None and out <= clicks:
            add("warning", f"{what} comes after the element has left (data-out={out}). Move the cue before it.",
                s.number, pos, el.key)


def _check_setting(v, name, slide, pos, add) -> None:
    if v is None:
        return
    if name == "data-voice":
        from .models import VOICES

        if v.strip() not in VOICES:
            add("error", f"{name}=\"{v}\": unknown voice. Examples: af_heart, am_michael, bf_emma.", slide, pos)
    elif name == "data-speed":
        if not _number(v, 0.5, 2.0):
            add("error", f"{name}=\"{v}\": must be a number from 0.5 to 2.", slide, pos)
    elif name == "data-transition":
        if v.strip().lower() not in TRANSITION_NAMES:
            add("error", f"{name}=\"{v}\": unknown transition. Use one of: {', '.join(TRANSITION_NAMES)}.", slide,
                pos)
    elif name == "data-transition-duration":
        if not _number(v, 0, 3):
            add("error", f"{name}=\"{v}\": must be seconds from 0 to 3.", slide, pos)
    elif name == "data-decimal":
        if v.strip() not in (",", "."):
            add("error", f"{name}=\"{v}\": must be \",\" (1,5 means one and a half) or \".\" (the default).", slide, pos)
    elif not _number(v, 0, 30):
        add("error", f"{name}=\"{v}\": must be seconds from 0 to 30.", slide, pos)


def timing_issues(timeline: dict) -> List[Issue]:
    """Checks that need the narration: speaking rate, slide length and animations that start too late."""
    out: List[Issue] = []
    for s in timeline["slides"]:
        words = [w for w in s["words"] if not w["p"]]
        if len(words) >= 12:
            span = words[-1]["end"] - words[0]["start"] - sum(p["seconds"] for p in s["pauses"])
            # Count spoken words, not tokens: "999,999" is nine words, "1/3" two.
            wpm = sum(_spoken_words(w["text"]) for w in words) / max(span, 1e-6) * 60
            if wpm > WPM_FAST:
                out.append(Issue("warning", f"Fast narration: {wpm:.0f} words per minute (comfortable: up to "
                                            f"{WPM_FAST}). Lower data-speed or add pauses.", s["number"]))
            elif wpm < WPM_SLOW:
                out.append(Issue("warning", f"Slow narration: {wpm:.0f} words per minute.", s["number"]))
        if s["duration"] > LONG_SLIDE:
            out.append(Issue("warning", f"Long slide: {s['duration']:.0f} s. Consider splitting it.", s["number"]))
    return out + late_event_issues(timeline)


def _spoken_words(text: str) -> int:
    try:
        from .normalize import spoken_words
    except ImportError:  # an older copy of the checker without normalize.py
        return 1
    return max(1, spoken_words(text))


def speech_issues(lesson: Lesson) -> List[Issue]:
    """Narration Kokoro can't say well even after the math rules (normalize.py), with a suggested fix:
    a decimal comma, a date with slashes, '|', unknown symbols, emoji, ..."""
    try:
        from .normalize import find_issues
    except ImportError:  # an older copy of the checker without normalize.py
        return []
    out: List[Issue] = []
    for s in lesson.slides:
        if s.narration is None:
            continue
        try:
            narr = parse_narration(lesson.narration_raw(s))
        except NarrationError:
            continue  # reported by check()
        seen = set()
        for it in narr.items:
            if not hasattr(it, "src"):
                continue
            dec = "," if lesson.setting(s, "decimal", ".") == "," else "."
            for a, b, msg in find_issues(it.text, dec):
                if msg not in seen:
                    seen.add(msg)
                    fix = None
                    try:
                        from .normalize import fix_for
                        new = fix_for(it.text[a:b])
                    except ImportError:
                        new = None
                    if new is not None:
                        fix = {"start": it.src[a], "end": it.src[b - 1] + 1, "text": new}
                    out.append(Issue("warning", f"Narration: {msg}", s.number,
                                     lesson.line_of(s.narration[0] + it.src[a]), fix=fix))
    return out


def late_event_issues(timeline: dict) -> List[Issue]:
    """Elements, focus and marks that would start after their slide has ended (they never show), and cues
    shifted to before the slide's start (they fire at the start instead)."""
    out: List[Issue] = []
    for s in timeline["slides"]:
        end = s.get("start", 0) + s["duration"] - 0.05
        late = [e for el in s.get("elements", []) for e in el["events"] if e["start"] >= end]
        late += [f for f in s.get("focus", []) if f["start"] >= end] + [m for m in s.get("marks", []) if m["start"] >= end]
        late += [a for a in s.get("actions", []) + s.get("emphasis", []) if a["start"] >= end]
        if late:
            out.append(Issue("warning", f"{len(late)} animation(s) would start after the slide ends and never show. "
                                        "Check data-delay and cue offsets.", s["number"]))
        for c in s.get("cues", []):
            if c.get("early") is not None:
                out.append(Issue("warning", f"[{c['kind']}{' ' + c['target'] if c.get('target') else ''}] is shifted to "
                                            f"{-c['early']:.1f} s before the slide starts, so it fires at the start "
                                            "instead. Use a smaller offset or move the cue.", s["number"]))
    return out


def _latex_problems(source: str, s) -> list:
    try:
        from . import latex
    except ImportError:  # an older copy of the checker without latex.py
        return [(s.start, m.group(0)) for m in LATEX_RE.finditer(s.text)][:1]
    return latex.problems(source, [(s.end, s.close)] if s.close > s.end else [])


def _latex_converts() -> bool:
    try:
        from . import latex
    except ImportError:
        return False
    return latex.available()


def _list(nums) -> str:
    return ", ".join(map(str, nums))


def _short(url: str) -> str:
    return url if len(url) <= 60 else url[:57] + "…"
