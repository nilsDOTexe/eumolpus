"""Parse the narration script (script.md).

Format (see docs/FORMAT.md):

    ---
    voice: af_heart
    speed: 1.0
    ---

    # Slide 1: Welcome
    Welcome to this training.

    # Slide 2
    We cover three topics. [click] First, safety. [click] Second, tools. [pause 1.5]
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Union
from pathlib import Path


class ScriptError(ValueError):
    pass


@dataclass
class Text:
    text: str


@dataclass
class Click:
    line: int


@dataclass
class Pause:
    seconds: float


Item = Union[Text, Click, Pause]  # not "|": the Copilot sandbox may run Python < 3.10


@dataclass
class SlideScript:
    number: int
    title: str
    line: int
    items: list[Item] = field(default_factory=list)

    @property
    def clicks(self) -> int:
        return sum(isinstance(i, Click) for i in self.items)

    @property
    def spoken_text(self) -> str:
        return " ".join(i.text for i in self.items if isinstance(i, Text)).strip()


@dataclass
class Script:
    settings: dict[str, str]
    slides: list[SlideScript]

    def slide(self, number: int) -> SlideScript | None:
        return next((s for s in self.slides if s.number == number), None)


HEADER_RE = re.compile(r"^#\s*Slide\s+(\d+)\s*(?:[:\-–—]\s*(.*))?$", re.IGNORECASE)
# [click], [pause], [pause 1.5], [pause 1.5s]. Anything else in brackets (e.g. Kokoro's
# pronunciation syntax [Kokoro](/kˈOkəɹO/)) is passed through to the TTS untouched.
MARKER_RE = re.compile(r"\[(click|pause)(?:\s+(\d+(?:\.\d+)?)\s*s?)?\]", re.IGNORECASE)
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
DEFAULT_PAUSE = 1.0


def parse_script(source: str | Path) -> Script:
    text = Path(source).read_text(encoding="utf-8") if isinstance(source, Path) else source
    # Blank out comments but keep their newlines so line numbers stay right.
    text = COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    lines = text.splitlines()

    settings: dict[str, str] = {}
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
            if ":" in lines[i]:
                k, v = lines[i].split(":", 1)
                settings[k.strip().lower()] = v.strip()
        else:
            raise ScriptError("Front matter starting with '---' on line 1 is never closed.")

    slides: list[SlideScript] = []
    current: SlideScript | None = None
    seen: dict[int, int] = {}
    for idx in range(start, len(lines)):
        lineno = idx + 1
        line = lines[idx].strip()
        if not line:
            if current and current.items and isinstance(current.items[-1], Text):
                current.items[-1].text += "\n"  # paragraph break
            continue
        m = HEADER_RE.match(line)
        if m:
            num = int(m.group(1))
            if num in seen:
                raise ScriptError(f"Line {lineno}: slide {num} already defined on line {seen[num]}.")
            seen[num] = lineno
            current = SlideScript(num, (m.group(2) or "").strip(), lineno)
            slides.append(current)
            continue
        if line.startswith("#"):
            raise ScriptError(
                f"Line {lineno}: unexpected heading {line!r}. Slide headings must look like '# Slide 3' "
                "or '# Slide 3: Title'."
            )
        if current is None:
            raise ScriptError(f"Line {lineno}: text before the first '# Slide N' heading.")
        _parse_line(line, lineno, current)

    if not slides:
        raise ScriptError("No '# Slide N' sections found.")
    for s in slides:
        for it in s.items:
            if isinstance(it, Text):
                it.text = it.text.strip("\n ")
        s.items = [it for it in s.items if not (isinstance(it, Text) and not it.text)]
    return Script(settings, slides)


def _parse_line(line: str, lineno: int, slide: SlideScript) -> None:
    pos = 0
    for m in MARKER_RE.finditer(line):
        _add_text(slide, line[pos : m.start()])
        kind, arg = m.group(1).lower(), m.group(2)
        if kind == "click":
            if arg:
                raise ScriptError(f"Line {lineno}: [click] takes no number.")
            slide.items.append(Click(lineno))
        else:
            slide.items.append(Pause(float(arg) if arg else DEFAULT_PAUSE))
        pos = m.end()
    _add_text(slide, line[pos:] + " ")
    stray = re.search(r"\[(?:clicks?|pause|wait|next)[^\]]*\](?!\()", line, re.IGNORECASE)
    if stray and not MARKER_RE.fullmatch(stray.group(0)):
        raise ScriptError(f"Line {lineno}: malformed marker {stray.group(0)!r}. Use [click] or [pause 1.5].")


def _add_text(slide: SlideScript, chunk: str) -> None:
    chunk = re.sub(r"[ \t]+", " ", chunk)
    if not chunk.strip() and not (slide.items and isinstance(slide.items[-1], Text)):
        return
    if slide.items and isinstance(slide.items[-1], Text):
        slide.items[-1].text += chunk
    else:
        slide.items.append(Text(chunk.lstrip()))
