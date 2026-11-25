"""Parse the narration inside `<aside data-narration>` (see docs/FORMAT.md).

    Before you drive, check three things. [click] First, the brakes.
    [click +0.3] Second, the forks. [pause 1] [show tip] And third, the lights.

Every item keeps its position in the raw narration source, so the timeline editor can move a
cue or insert a pause by rewriting exactly that part of the HTML file.

Standard library only: the same file runs in the Copilot skill's checker.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Union


class NarrationError(ValueError):
    def __init__(self, message: str, pos: int = 0):
        super().__init__(message)
        self.pos = pos


Span = Tuple[int, int]


@dataclass
class Text:
    text: str
    src: List[int]  # position in the raw narration of every character of `text`


@dataclass
class Cue:
    kind: str  # click | show | hide | focus | unfocus | mark | unmark
    target: Optional[str]  # element id for show/hide/focus/mark (optional for unmark)
    offset: float  # seconds, added to the time of the word the cue sits before
    span: Span


@dataclass
class Pause:
    seconds: float
    span: Span


@dataclass
class Speed:
    value: Optional[float]  # None ends the passage ([/speed])
    span: Span


@dataclass
class Voice:
    value: Optional[str]  # Kokoro voice id; None ends the passage ([/voice])
    span: Span


Item = Union[Text, Cue, Pause, Speed, Voice]  # not "|": the Copilot sandbox may run Python < 3.10

CUE_KINDS = ("click", "show", "hide", "focus", "unfocus", "mark", "unmark")
TARGETED = ("show", "hide", "focus", "mark")
VOICE_RE = re.compile(r"^[a-z]{2}_[a-z]+$")
DEFAULT_PAUSE = 1.0
SPEED_RANGE = (0.5, 2.0)

NUM = r"[+-]?\d+(?:\.\d+)?"
MARKER_RE = re.compile(r"\[\s*(/?[a-zA-Z]+)([^\[\]]*)\]")
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
TAG_RE = re.compile(r"</?[a-zA-Z][^<>]*>")
ENTITY_RE = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);")
ID_RE = re.compile(r"^[A-Za-z_][\w:.-]*$")


@dataclass
class Narration:
    raw: str
    items: List[Item] = field(default_factory=list)

    @property
    def cues(self) -> List[Cue]:
        return [i for i in self.items if isinstance(i, Cue)]

    @property
    def clicks(self) -> int:
        return sum(1 for i in self.items if isinstance(i, Cue) and i.kind == "click")

    @property
    def spoken_text(self) -> str:
        return " ".join(i.text for i in self.items if isinstance(i, Text)).strip()


def parse_narration(raw: str) -> Narration:
    """Split raw narration (HTML source text) into text, cues, pauses and speed changes."""
    items: List[Item] = []
    buf: List[str] = []
    src: List[int] = []

    def flush() -> None:
        if buf:
            items.append(Text("".join(buf), list(src)))
            buf.clear()
            src.clear()

    def add_space(pos: int, para: bool) -> None:
        if not buf:
            return  # no leading whitespace in a text item
        if buf[-1] == "\n":
            return
        if buf[-1] == " ":
            if para:
                buf[-1] = "\n"
            return
        buf.append("\n" if para else " ")
        src.append(pos)

    i, n = 0, len(raw)
    while i < n:
        c = raw[i]
        if raw.startswith("<!--", i):
            m = COMMENT_RE.match(raw, i)
            if not m:
                raise NarrationError("Comment '<!--' is never closed.", i)
            i = m.end()
            continue
        if c == "<":
            m = TAG_RE.match(raw, i)
            if m:  # markup inside the narration (<em>, <br>) is not spoken
                add_space(i, False)
                i = m.end()
                continue
        if c == "&":
            m = ENTITY_RE.match(raw, i)
            if m:
                for ch in html.unescape(m.group(0)):
                    buf.append(ch)
                    src.append(i)
                i = m.end()
                continue
        if c.isspace():
            j = i
            while j < n and raw[j].isspace():
                j += 1
            add_space(i, raw.count("\n", i, j) >= 2)
            i = j
            continue
        if c == "[":
            m = MARKER_RE.match(raw, i)
            if m and not raw.startswith("(", m.end()):  # "[word](/phonemes/)" goes to Kokoro as is
                item = _marker(m)
                if isinstance(item, Text):
                    pass
                else:
                    flush()
                    items.append(item)
                    i = m.end()
                    continue
        buf.append(c)
        src.append(i)
        i += 1
    flush()
    for it in items:
        if isinstance(it, Text):
            while it.text and it.text[-1] in " \n":
                it.text, it.src = it.text[:-1], it.src[:-1]
    items = [it for it in items if not (isinstance(it, Text) and not it.text)]
    _check_nesting(items, Speed, "speed", "[speed …]")
    _check_nesting(items, Voice, "voice", "[voice …]")
    return Narration(raw, items)


def _marker(m: "re.Match[str]") -> Item:
    word, rest = m.group(1).lower(), m.group(2).strip()
    span = (m.start(), m.end())
    text = m.group(0)
    if word in CUE_KINDS:
        args = rest.split()
        target = None
        if word in TARGETED:
            if not args or not ID_RE.match(args[0]) or re.fullmatch(NUM, args[0]):
                raise NarrationError(f"{text}: [{word} …] needs the id of an element, e.g. [{word} chart].",
                                     m.start())
            target = args.pop(0)
        elif word == "unmark" and args and ID_RE.match(args[0]) and not re.fullmatch(NUM, args[0]):
            target = args.pop(0)
        offset = 0.0
        if args:
            if len(args) > 1 or not re.fullmatch(NUM, args[0]) or args[0][0] not in "+-":
                raise NarrationError(f"{text}: malformed cue. Examples: [click], [click +0.3], [show tip -0.2], "
                                     "[mark tip].",
                                     m.start())
            offset = float(args[0])
        return Cue(word, target, offset, span)
    if word == "pause":
        if not rest:
            return Pause(DEFAULT_PAUSE, span)
        mm = re.fullmatch(r"(\d+(?:\.\d+)?)\s*s?", rest)
        if not mm:
            raise NarrationError(f"{text}: malformed pause. Examples: [pause], [pause 1.5].", m.start())
        return Pause(float(mm.group(1)), span)
    if word == "speed":
        mm = re.fullmatch(r"(\d+(?:\.\d+)?)", rest)
        if not mm or not SPEED_RANGE[0] <= float(mm.group(1)) <= SPEED_RANGE[1]:
            raise NarrationError(f"{text}: speed must be a number from {SPEED_RANGE[0]} to {SPEED_RANGE[1]}, "
                                 "e.g. [speed 0.9].", m.start())
        return Speed(float(mm.group(1)), span)
    if word == "/speed":
        if rest:
            raise NarrationError(f"{text}: [/speed] takes no value.", m.start())
        return Speed(None, span)
    if word == "voice":
        if not VOICE_RE.match(rest):
            raise NarrationError(f"{text}: [voice …] needs a Kokoro voice, e.g. [voice am_michael].", m.start())
        return Voice(rest, span)
    if word == "/voice":
        if rest:
            raise NarrationError(f"{text}: [/voice] takes no value.", m.start())
        return Voice(None, span)
    raise NarrationError(
        f"{text}: unknown cue. Use [click], [show id], [hide id], [focus id], [unfocus], [mark id], [unmark], "
        "[pause n], [speed n]…[/speed] or [voice name]…[/voice]. Pronunciations look like [word](/phonemes/).",
        m.start())


def _check_nesting(items: List[Item], cls, word: str, opener: str) -> None:
    open_at = None
    for it in items:
        if isinstance(it, cls):
            if it.value is not None:
                if open_at is not None:
                    raise NarrationError(f"{opener} opened again before [/{word}].", it.span[0])
                open_at = it
            else:
                if open_at is None:
                    raise NarrationError(f"[/{word}] without a matching {opener}.", it.span[0])
                open_at = None
    if open_at is not None:
        raise NarrationError(f"{opener} is never closed with [/{word}].", open_at.span[0])


def fmt_num(x: float, sign: bool = False) -> str:
    s = (f"{x:+.2f}" if sign else f"{x:.2f}").rstrip("0").rstrip(".")
    return s if s not in ("+", "-", "") else "0"


def format_cue(kind: str, target: Optional[str] = None, offset: float = 0.0) -> str:
    parts = [kind] + ([target] if target else [])
    if abs(offset) >= 0.005:
        parts.append(fmt_num(offset, sign=True))
    return "[" + " ".join(parts) + "]"


def format_pause(seconds: float) -> str:
    return f"[pause {fmt_num(seconds)}]"


def line_col(raw: str, pos: int) -> Tuple[int, int]:
    line = raw.count("\n", 0, pos) + 1
    return line, pos - (raw.rfind("\n", 0, pos) + 1) + 1
