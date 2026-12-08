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
    kind: str  # click | show | hide | focus | pan | unfocus | mark | unmark | pulse | shake | flash | move | morph | travel
    target: Optional[str]  # element id for show/hide/focus/mark (optional for unmark)
    offset: float  # seconds, added to the time of the word the cue sits before
    span: Span
    to: Optional[str] = None  # second element: [move a to b], [morph a to b], [travel a along b]
    opts: Optional[dict] = None  # cue options: zoom, dim, color, times, dx/dy, angle, factor, over, rotate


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

CUE_KINDS = ("click", "show", "hide", "focus", "pan", "unfocus", "mark", "unmark", "pulse", "shake", "flash",
             "move", "morph", "travel", "turn", "scale", "read")
TARGETED = ("show", "hide", "focus", "pan", "mark", "pulse", "shake", "flash", "move", "morph", "travel", "turn",
            "scale", "read")
# Options a cue may carry after its id (see _cue_options): [focus id 1.6 dim=0], [flash id #ffd23f], [pulse id x2],
# [move id 400,-120 over 1.2], [turn id 90], [scale id 1.5], [travel id along path rotate].
OPTIONS = {"focus": ("zoom", "dim"), "pan": ("zoom",), "pulse": ("color", "times"), "shake": ("times",),
           "flash": ("color", "times"), "move": ("over",), "morph": ("over",), "travel": ("over", "rotate"),
           "turn": ("over",), "scale": ("over",), "mark": ("color",), "read": ("color",)}
# Cues that act on a second element, with the word in between: [move a to b], [travel a along b].
LINKED = {"move": "to", "morph": "to", "travel": "along"}
VOICE_RE = re.compile(r"^[a-z]{2}_[a-z]+$")
DEFAULT_PAUSE = 1.0
SPEED_RANGE = (0.5, 2.0)
OFFSET_MAX = 10.0  # a cue moves at most this many seconds away from its word (Studio's limit too)
PAUSE_MAX = 30.0  # longest [pause n], like data-lead-in and data-tail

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
        target = to = None
        if word in TARGETED:
            if not args:
                raise NarrationError(f"{text}: [{word} …] needs the id of an element, e.g. [{word} chart].",
                                     m.start())
            if not ID_RE.match(args[0]) or re.fullmatch(NUM, args[0]):
                raise NarrationError(f"{text}: \"{args[0]}\" can't be an id in a cue. Ids start with a letter or _ "
                                     "and contain only letters, digits, _ - : . (no spaces or accents), e.g. "
                                     f"[{word} chart].", m.start())
            target = args.pop(0)
            opts = {}
            if word == "move" and args and re.fullmatch(f"{NUM},{NUM}", args[0]):  # [move id 400,-120]: by pixels
                opts["dx"], opts["dy"] = (float(v) for v in args.pop(0).split(","))
            elif word == "turn":
                if not args or not re.fullmatch(NUM, args[0]):
                    raise NarrationError(f"{text}: [turn …] needs an angle in degrees, e.g. [turn {target} 90].", m.start())
                opts["angle"] = float(args.pop(0))
            elif word == "scale":
                if not args or not re.fullmatch(r"\d+(?:\.\d+)?", args[0]) or not 0.05 <= float(args[0]) <= 20:
                    raise NarrationError(f"{text}: [scale …] needs a factor from 0.05 to 20, e.g. [scale {target} 1.5].",
                                         m.start())
                opts["factor"] = float(args.pop(0))
            elif word in LINKED:
                link = LINKED[word]
                if len(args) < 2 or args[0].lower() != link or not ID_RE.match(args[1]) or re.fullmatch(NUM, args[1]):
                    raise NarrationError(f"{text}: needs a second element, e.g. [{word} {target} {link} other]"
                                         + (f" or [move {target} 200,-50]." if word == "move" else "."), m.start())
                to = args[1]
                args = args[2:]
            args = _cue_options(word, args, opts, text, m.start())
        elif word == "unmark" and args and ID_RE.match(args[0]) and not re.fullmatch(NUM, args[0]):
            target = args.pop(0)
        offset = 0.0
        if args:
            if len(args) > 1 or not re.fullmatch(NUM, args[0]) or args[0][0] not in "+-":
                raise NarrationError(f"{text}: malformed cue. Examples: [click], [click +0.3], [show tip -0.2], "
                                     "[mark tip], [focus tip 1.5].",
                                     m.start())
            offset = float(args[0])
            if abs(offset) > OFFSET_MAX:
                raise NarrationError(f"{text}: a cue can move at most {OFFSET_MAX:g} s from its word "
                                     "(-10 to +10). Move the cue to a later or earlier word instead.", m.start())
        return Cue(word, target, offset, span, to, (opts or None) if word in TARGETED else None)
    if word == "pause":
        if not rest:
            return Pause(DEFAULT_PAUSE, span)
        mm = re.fullmatch(r"(\d+(?:\.\d+)?)\s*s?", rest)
        if not mm:
            raise NarrationError(f"{text}: malformed pause. Examples: [pause], [pause 1.5].", m.start())
        if float(mm.group(1)) > PAUSE_MAX:
            raise NarrationError(f"{text}: a pause is at most {PAUSE_MAX:g} seconds.", m.start())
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
        f"{text}: unknown cue. Use [click], [show id], [hide id], [focus id], [pan id], [unfocus], [mark id], "
        "[unmark], [pulse id], [shake id], [flash id], [move id to id], [morph id to id], [travel id along id], "
        "[turn id 90], [scale id 1.5], [read id], "
        "[pause n], [speed n]…[/speed] or [voice name]…[/voice]. Pronunciations look like [word](/phonemes/).",
        m.start())


def _cue_options(kind: str, args: List[str], opts: dict, text: str, pos: int) -> List[str]:
    """Reads the options of a cue into opts; returns what is left (the offset, if any)."""
    allowed = OPTIONS.get(kind, ())
    rest: List[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        low = a.lower()
        if "zoom" in allowed and re.fullmatch(r"\d+(?:\.\d+)?", a):
            if not 1 <= float(a) <= 4:
                raise NarrationError(f"{text}: the zoom must be from 1 to 4.", pos)
            opts["zoom"] = float(a)
        elif "dim" in allowed and re.fullmatch(r"dim=(\d+(?:\.\d+)?)", low):
            v = float(low[4:])
            if not 0 <= v <= 1:
                raise NarrationError(f"{text}: dim must be from 0 (no dimming) to 1.", pos)
            opts["dim"] = v
        elif "color" in allowed and re.fullmatch(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})", a):
            opts["color"] = a
        elif "times" in allowed and re.fullmatch(r"x[1-5]", low):
            opts["times"] = int(low[1:])
        elif "over" in allowed and low == "over" and i + 1 < len(args) and re.fullmatch(r"\d+(?:\.\d+)?", args[i + 1]):
            if not 0 <= float(args[i + 1]) <= 60:
                raise NarrationError(f"{text}: 'over' takes seconds from 0 to 60.", pos)
            opts["over"] = float(args[i + 1])
            i += 1
        elif "rotate" in allowed and low == "rotate":
            opts["rotate"] = True
        elif re.fullmatch(NUM, a) and a[0] in "+-":
            rest.append(a)
        else:
            hint = {"focus": "[focus id 1.5 dim=0]", "pan": "[pan id 1.5]", "pulse": "[pulse id x2 #e5484d]",
                    "flash": "[flash id #ffd23f]", "move": "[move id to other over 1.2]",
                    "travel": "[travel id along path rotate]"}.get(kind, f"[{kind} id]")
            raise NarrationError(f"{text}: unknown option '{a}'. Example: {hint}.", pos)
        i += 1
    return rest


def _format_options(opts: Optional[dict]) -> List[str]:
    if not opts:
        return []
    out: List[str] = []
    if "dx" in opts:
        out.append(f"{fmt_num(opts['dx'])},{fmt_num(opts['dy'])}")
    for k in ("angle", "factor", "zoom"):
        if k in opts:
            out.append(fmt_num(opts[k]))
    if "dim" in opts:
        out.append(f"dim={fmt_num(opts['dim'])}")
    if "color" in opts:
        out.append(opts["color"])
    if "times" in opts:
        out.append(f"x{opts['times']}")
    if "over" in opts:
        out += ["over", fmt_num(opts["over"])]
    if opts.get("rotate"):
        out.append("rotate")
    return out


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


def format_cue(kind: str, target: Optional[str] = None, offset: float = 0.0, to: Optional[str] = None,
               opts: Optional[dict] = None) -> str:
    parts = [kind] + ([target] if target else []) + ([LINKED[kind], to] if to and kind in LINKED else [])
    parts += _format_options(opts)
    if abs(offset) >= 0.005:
        parts.append(fmt_num(offset, sign=True))
    return "[" + " ".join(parts) + "]"


def format_pause(seconds: float) -> str:
    return f"[pause {fmt_num(seconds)}]"


def line_col(raw: str, pos: int) -> Tuple[int, int]:
    line = raw.count("\n", 0, pos) + 1
    return line, pos - (raw.rfind("\n", 0, pos) + 1) + 1
