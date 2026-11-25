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

from .lesson import Lesson, LessonError, is_external, is_local_ref, parse_lesson
from .narration import NarrationError, Voice, line_col, parse_narration

SETTINGS = ("data-voice", "data-speed", "data-lead-in", "data-tail", "data-transition", "data-transition-duration")

EFFECT_NAMES = ("fade", "appear", "wipe", "slide-left", "slide-right", "slide-up", "slide-down", "zoom", "pop",
                "draw", "type")
TRANSITION_NAMES = ("none", "fade", "dip", "push-left", "push-right", "push-up", "push-down", "zoom", "wipe")
MARK_NAMES = ("underline", "box", "circle", "highlight")
WPM_FAST, WPM_SLOW = 200, 110
LONG_SLIDE = 180.0


@dataclass
class Issue:
    level: str  # error | warning
    message: str
    slide: Optional[int] = None  # slide number (1-based)
    line: Optional[int] = None  # line in the HTML file
    key: Optional[int] = None  # element key, if the issue is about one element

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
            add("warning", f"id \"{ident}\" is used {len(where)} times (slides {', '.join(map(str, where))}). "
                           "Cues refer to the element on their own slide.")

    for name in SETTINGS:
        _check_setting(lesson.html_attrs.get(name), name, None, lesson.html_tag[0] if lesson.html_tag else None,
                       add)
    if lesson.html_attrs.get("data-size") and lesson.size == (1920, 1080) and \
            not re.fullmatch(r"\s*1920\s*[x×]\s*1080\s*", lesson.html_attrs["data-size"] or ""):
        add("warning", f"data-size=\"{lesson.html_attrs['data-size']}\" is not WIDTHxHEIGHT; using 1920x1080.")

    for s in lesson.slides:
        n = s.number
        for name in SETTINGS:
            _check_setting(s.attrs.get(name), name, n, s.start, add)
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
        for el in s.elements:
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
                add("warning", f"#{c.target} has data-step and a [show] cue, so it enters twice.", n, pos, el.key)
        for el in s.elements:
            for name in ("data-enter", "data-exit"):
                v = el.attr(name)
                if v is not None and v.strip().lower() not in EFFECT_NAMES:
                    add("error", f"<{el.tag}> {name}=\"{v}\": unknown effect. Use one of: {', '.join(EFFECT_NAMES)}.",
                        n, el.start, el.key)
            for name, hi in (("data-duration", 60), ("data-delay", 60)):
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
            mark = el.attr("data-mark")
            if mark is not None and mark.strip().lower() not in MARK_NAMES:
                add("error", f"<{el.tag}> data-mark=\"{mark}\": unknown mark. Use one of: {', '.join(MARK_NAMES)}.",
                    n, el.start, el.key)
            if el.attr("data-enter") is not None and el.attr("data-enter").strip().lower() == "draw" and \
                    el.tag != "svg":
                add("warning", f"<{el.tag}> data-enter=\"draw\" works on <svg> elements; this one wipes in instead.",
                    n, el.start, el.key)

    for pos in lesson.scripts:
        add("warning", "<script> is ignored: SlideSync controls time, so scripts don't run in preview or video.",
            None, pos)
    for tag, pos in lesson.media:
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
    return res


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
    elif not _number(v, 0, 30):
        add("error", f"{name}=\"{v}\": must be seconds from 0 to 30.", slide, pos)


def timing_issues(timeline: dict) -> List[Issue]:
    """Checks that need the narration: speaking rate and slide length."""
    out: List[Issue] = []
    for s in timeline["slides"]:
        words = [w for w in s["words"] if not w["p"]]
        if len(words) >= 12:
            span = words[-1]["end"] - words[0]["start"] - sum(p["seconds"] for p in s["pauses"])
            wpm = len(words) / max(span, 1e-6) * 60
            if wpm > WPM_FAST:
                out.append(Issue("warning", f"Fast narration: {wpm:.0f} words per minute (comfortable: up to "
                                            f"{WPM_FAST}). Lower data-speed or add pauses.", s["number"]))
            elif wpm < WPM_SLOW:
                out.append(Issue("warning", f"Slow narration: {wpm:.0f} words per minute.", s["number"]))
        if s["duration"] > LONG_SLIDE:
            out.append(Issue("warning", f"Long slide: {s['duration']:.0f} s. Consider splitting it.", s["number"]))
    return out


def _list(nums) -> str:
    return ", ".join(map(str, nums))


def _short(url: str) -> str:
    return url if len(url) <= 60 else url[:57] + "…"
