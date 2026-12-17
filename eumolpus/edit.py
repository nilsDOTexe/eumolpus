"""Timeline edits as small commands that rewrite only the touched part of lesson.html.

Every command takes the current source and the timeline that was computed from it (for word and
cue positions) and returns the new source plus a short label for the history. The result is
parsed again before it is accepted, so an edit can never leave a broken file behind.
"""

from __future__ import annotations

import html
import re
from typing import Optional

from .lesson import Lesson, parse_lesson, replace, set_attr
from .narration import NarrationError, Voice, format_cue, format_pause, parse_narration
from .timeline import AMBIENT, EFFECTS, MARKS, MAX_TRANSITION, TRANSITIONS


class EditError(ValueError):
    pass


SLIDE_ATTRS = {"lead-in", "tail", "voice", "speed", "transition", "transition-duration", "skip"}
LESSON_ATTRS = {"voice", "speed", "transition", "transition-duration", "fps"}
ELEMENT_ATTRS = {"duration", "delay", "enter", "exit", "out", "step", "after", "mark", "mark-color", "ambient",
                 "morph-id"}


# Edits that may go together in one "batch" (one undo step, one narration): settings only, so the
# timeline the later ones see is still right after the earlier ones are applied.
BATCHABLE = {"setSlideAttr", "setLessonAttr"}


def apply(source: str, timeline: dict, cmd: dict) -> tuple[str, str]:
    if cmd.get("op") == "batch":
        return _batch(source, timeline, cmd)
    lesson = parse_lesson(source)
    op = cmd.get("op")
    fn = OPS.get(op)
    if fn is None:
        raise EditError(f"Unknown edit {op!r}.")
    try:
        new, label = fn(lesson, timeline, cmd)
    except (TypeError, KeyError, IndexError, AttributeError) as e:  # wrongly typed fields in the command
        raise EditError(f"Invalid {op} command: {type(e).__name__}.") from e
    try:
        check = parse_lesson(new)
        for s in check.slides:
            parse_narration(check.narration_raw(s))
    except (ValueError, NarrationError) as e:
        raise EditError(f"This edit would break the lesson: {e}") from e
    return new, label


def _batch(source: str, timeline: dict, cmd: dict) -> tuple[str, str]:
    """Several setting changes at once, e.g. a slide's voice and speed: Kokoro speaks the slide only once."""
    cmds = cmd.get("commands")
    if not isinstance(cmds, list) or not cmds:
        raise EditError("A batch needs a list of commands.")
    labels = []
    for c in cmds:
        if not isinstance(c, dict) or c.get("op") not in BATCHABLE:
            raise EditError(f"Only {', '.join(sorted(BATCHABLE))} can be batched.")
        source, label = apply(source, timeline, c)
        labels.append(label)
    return source, "; ".join(labels)


# --- helpers ---------------------------------------------------------------------------------

def _slide(lesson: Lesson, timeline: dict, cmd: dict):
    i = cmd.get("slide")
    if not isinstance(i, int) or not 0 <= i < len(lesson.slides) or i >= len(timeline["slides"]):
        raise EditError("Unknown slide.")
    return lesson.slides[i], timeline["slides"][i]


def _set_raw(lesson: Lesson, slide, raw: str) -> str:
    if slide.narration is None:
        indent = _indent(lesson.source, slide.close)
        block = f"  <aside data-narration>{raw}</aside>\n{indent}"
        return replace(lesson.source, slide.close, slide.close, block)
    a, b = slide.narration
    return replace(lesson.source, a, b, raw)


def _indent(source: str, pos: int) -> str:
    line_start = source.rfind("\n", 0, pos) + 1
    m = re.match(r"[ \t]*", source[line_start:pos])
    return m.group(0) if m else ""


def _word_pos(ts: dict, word: Optional[int], raw: str) -> int:
    if word is None:
        return len(raw.rstrip())
    words = ts["words"]
    if not isinstance(word, int) or not 0 <= word < len(words):
        raise EditError("Unknown word.")
    return words[word]["src"]


def _remove(raw: str, a: int, b: int) -> tuple[str, int, int]:
    """Remove raw[a:b] and one adjoining space. Returns the new raw, the removal start and length."""
    if raw[b:b + 1] == " ":
        b += 1
    elif a > 0 and raw[a - 1] == " ":
        a -= 1
    return raw[:a] + raw[b:], a, b - a


def _insert(raw: str, pos: int, token: str) -> str:
    if pos >= len(raw.rstrip()):
        pos = len(raw.rstrip())
        sep = "" if pos == 0 or raw[pos - 1:pos].isspace() else " "
        return raw[:pos] + sep + token + raw[pos:]
    after = "" if raw[pos:pos + 1].isspace() else " "
    return raw[:pos] + token + after + raw[pos:]


def _cue(ts: dict, cmd: dict) -> dict:
    i = cmd.get("cue")
    if not isinstance(i, int) or not 0 <= i < len(ts["cues"]):
        raise EditError("Unknown cue.")
    return ts["cues"][i]


def _float(cmd: dict, key: str, lo: float, hi: float) -> float:
    try:
        v = float(cmd.get(key))
    except (TypeError, ValueError):
        raise EditError(f"{key} must be a number.") from None
    if not lo <= v <= hi:
        raise EditError(f"{key} must be from {lo} to {hi}.")
    return round(v, 2)


def _tag(lesson: Lesson, start: int, end: int, name: str, value: Optional[str]) -> str:
    return replace(lesson.source, start, end, set_attr(lesson.source[start:end], name, value))


# --- commands -------------------------------------------------------------------------------

def set_narration(lesson, timeline, cmd):
    slide, _ = _slide(lesson, timeline, cmd)
    raw = cmd.get("text")
    if not isinstance(raw, str):
        raise EditError("text is missing.")
    if re.search(r"</aside", raw, re.IGNORECASE):
        raise EditError("The narration can't contain </aside>.")
    try:
        parse_narration(raw)
    except NarrationError as e:
        raise EditError(str(e)) from e
    return _set_raw(lesson, slide, raw), f"Edit narration, slide {slide.number}"


def move_cue(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    cue = _cue(ts, cmd)
    raw = lesson.narration_raw(slide)
    offset = cue["offset"] if cmd.get("offset") is None else _float(cmd, "offset", -10, 10)
    target = _word_pos(ts, cmd.get("word"), raw)
    a, b = cue["src"]
    raw2, ra, rlen = _remove(raw, a, b)
    if target >= ra + rlen:
        target -= rlen
    elif target > ra:
        target = ra
    raw2 = _insert(raw2, target, format_cue(cue["kind"], cue["target"], offset, cue.get("to"), cue.get("opts")))
    what = "click" if cue["kind"] == "click" else f"{cue['kind']} {cue['target']}"
    return _set_raw(lesson, slide, raw2), f"Move {what} cue, slide {slide.number}"


def set_cue_offset(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    cue = _cue(ts, cmd)
    raw = lesson.narration_raw(slide)
    a, b = cue["src"]
    token = format_cue(cue["kind"], cue["target"], _float(cmd, "offset", -10, 10), cue.get("to"), cue.get("opts"))
    return _set_raw(lesson, slide, raw[:a] + token + raw[b:]), f"Shift cue, slide {slide.number}"


def remove_cue(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    cue = _cue(ts, cmd)
    if cue["kind"] == "click":
        raise EditError("A [click] belongs to a step; remove the step's elements or edit the narration instead.")
    raw, _, _ = _remove(lesson.narration_raw(slide), *cue["src"])
    return _set_raw(lesson, slide, raw), f"Remove {cue['kind']} cue, slide {slide.number}"


def add_cue(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    kind = cmd.get("kind")
    if kind not in ("show", "hide", "focus", "unfocus", "mark", "unmark"):
        raise EditError("kind must be show, hide, focus, unfocus, mark or unmark.")
    source = lesson.source
    target = None
    if kind != "unfocus" and not (kind == "unmark" and cmd.get("key") is None):
        el = slide.element(cmd.get("key")) if isinstance(cmd.get("key"), int) else None
        if el is None:
            raise EditError("Unknown element.")
        if kind == "show" and el.attr("data-step") is not None:
            raise EditError(f"This element already enters at step {el.attr('data-step')}; drag that cue instead.")
        target = el.id
        if not target:
            target = _new_id(lesson, el.label or el.tag)
            source = replace(source, el.start, el.end, set_attr(source[el.start:el.end], "id", target))
            lesson = parse_lesson(source)
            slide = lesson.slides[slide.index]
    raw = lesson.narration_raw(slide)
    offset = 0.0 if cmd.get("offset") is None else _float(cmd, "offset", -10, 10)
    raw = _insert(raw, _word_pos(ts, cmd.get("word"), raw), format_cue(kind, target, offset))
    lesson.source = source
    return _set_raw(lesson, slide, raw), f"Add {kind} cue, slide {slide.number}"


def _new_id(lesson: Lesson, label: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:24] or "element"
    if not base[0].isalpha():
        base = "el-" + base
    taken = {e.id for s in lesson.slides for e in s.elements if e.id}
    ident, k = base, 2
    while ident in taken:
        ident, k = f"{base}-{k}", k + 1
    return ident


def insert_pause(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    raw = lesson.narration_raw(slide)
    seconds = _float(cmd, "seconds", 0.05, 30)
    raw = _insert(raw, _word_pos(ts, cmd.get("word"), raw), format_pause(seconds))
    return _set_raw(lesson, slide, raw), f"Insert pause, slide {slide.number}"


def _pause(ts: dict, cmd: dict) -> dict:
    i = cmd.get("pause")
    if not isinstance(i, int) or not 0 <= i < len(ts["pauses"]):
        raise EditError("Unknown pause.")
    return ts["pauses"][i]


def set_pause(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    p = _pause(ts, cmd)
    raw = lesson.narration_raw(slide)
    a, b = p["src"]
    raw = raw[:a] + format_pause(_float(cmd, "seconds", 0.05, 30)) + raw[b:]
    return _set_raw(lesson, slide, raw), f"Change pause, slide {slide.number}"


def remove_pause(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    p = _pause(ts, cmd)
    raw, _, _ = _remove(lesson.narration_raw(slide), *p["src"])
    return _set_raw(lesson, slide, raw), f"Remove pause, slide {slide.number}"


def set_speed(lesson, timeline, cmd):
    slide, ts = _slide(lesson, timeline, cmd)
    raw = lesson.narration_raw(slide)
    w1, w2 = cmd.get("from"), cmd.get("to")
    words = ts["words"]
    if not all(isinstance(w, int) and 0 <= w < len(words) for w in (w1, w2)) or w1 > w2:
        raise EditError("Select the words to change.")
    a, b = words[w1]["src"], words[w2]["srcEnd"]
    if re.search(r"\[\s*/?speed", raw[a:b], re.IGNORECASE):
        raise EditError("The selection already contains a speed change.")
    speed = _float(cmd, "speed", 0.5, 2.0)
    raw = raw[:a] + f"[speed {speed:g}] " + raw[a:b] + " [/speed]" + raw[b:]
    return _set_raw(lesson, slide, raw), f"Change speed, slide {slide.number}"


def _voice_name(cmd: dict) -> str:
    from .models import VOICES

    v = cmd.get("voice")
    if v not in VOICES:
        raise EditError(f"Unknown voice {v!r}.")
    return v


def _voice_markers(raw: str) -> list:
    return [it for it in parse_narration(raw).items if isinstance(it, Voice)]


def set_voice(lesson, timeline, cmd):
    """Speak the selected words with another voice: [voice x] … [/voice]."""
    slide, ts = _slide(lesson, timeline, cmd)
    raw = lesson.narration_raw(slide)
    w1, w2 = cmd.get("from"), cmd.get("to")
    words = ts["words"]
    if not all(isinstance(w, int) and 0 <= w < len(words) for w in (w1, w2)) or w1 > w2:
        raise EditError("Select the words to change.")
    a, b = words[w1]["src"], words[w2]["srcEnd"]
    while b < len(raw) and raw[b] in ".,;:!?…\"'”’)":  # keep the sentence's punctuation inside
        b += 1
    for m in _voice_markers(raw):
        if a <= m.span[0] < b:
            raise EditError("The selection already contains a voice change.")
    opened = None
    for m in _voice_markers(raw):
        if m.span[0] < a:
            opened = m if m.value is not None else None
    if opened is not None:
        raise EditError("These words are already spoken by another voice. Change that passage instead.")
    voice = _voice_name(cmd)
    raw = raw[:a] + f"[voice {voice}] " + raw[a:b] + " [/voice]" + raw[b:]
    return _set_raw(lesson, slide, raw), f"Change voice, slide {slide.number}"


def _passage(raw: str, cmd: dict):
    markers = _voice_markers(raw)
    k = cmd.get("passage")
    opens = [i for i, m in enumerate(markers) if m.value is not None]
    if not isinstance(k, int) or not 0 <= k < len(opens):
        raise EditError("Unknown voice passage.")
    i = opens[k]
    close = markers[i + 1] if i + 1 < len(markers) and markers[i + 1].value is None else None
    return markers[i], close


def set_passage_voice(lesson, timeline, cmd):
    slide, _ = _slide(lesson, timeline, cmd)
    raw = lesson.narration_raw(slide)
    opener, _close = _passage(raw, cmd)
    a, b = opener.span
    raw = raw[:a] + f"[voice {_voice_name(cmd)}]" + raw[b:]
    return _set_raw(lesson, slide, raw), f"Change voice, slide {slide.number}"


def remove_passage(lesson, timeline, cmd):
    slide, _ = _slide(lesson, timeline, cmd)
    raw = lesson.narration_raw(slide)
    opener, close = _passage(raw, cmd)
    if close is not None:
        raw, _, _ = _remove(raw, *close.span)
    raw, _, _ = _remove(raw, *opener.span)
    return _set_raw(lesson, slide, raw), f"Back to the slide's voice, slide {slide.number}"


def set_slide_attr(lesson, timeline, cmd):
    slide, _ = _slide(lesson, timeline, cmd)
    name = cmd.get("name")
    if name not in SLIDE_ATTRS:
        raise EditError(f"name must be one of {', '.join(sorted(SLIDE_ATTRS))}.")
    value = _value(cmd, name)
    return _tag(lesson, slide.start, slide.end, f"data-{name}", value), f"Set {name}, slide {slide.number}"


def set_lesson_attr(lesson, timeline, cmd):
    name = cmd.get("name")
    if name not in LESSON_ATTRS:
        raise EditError(f"name must be one of {', '.join(sorted(LESSON_ATTRS))}.")
    if lesson.html_tag is None:
        raise EditError("The lesson has no <html> tag to store the setting on.")
    a, b = lesson.html_tag
    return _tag(lesson, a, b, f"data-{name}", _value(cmd, name)), f"Set lesson {name}"


def set_element_attr(lesson, timeline, cmd):
    key = cmd.get("key")
    el = lesson.element(key) if isinstance(key, int) else None
    if el is None:
        raise EditError("Unknown element.")
    name = cmd.get("name")
    if name not in ELEMENT_ATTRS:
        raise EditError(f"name must be one of {', '.join(sorted(ELEMENT_ATTRS))}.")
    value = _value(cmd, name)
    return _tag(lesson, el.start, el.end, f"data-{name}", value), f"Set {name} of {el.label or el.tag}"


def _value(cmd: dict, name: str) -> Optional[str]:
    v = cmd.get("value")
    if v is None or v == "":
        return None
    if name in ("duration", "delay"):
        return f"{_float(cmd, 'value', 0, 60):g}"
    if name in ("lead-in", "tail"):
        return f"{_float(cmd, 'value', 0, 30):g}"
    if name == "speed":
        return f"{_float(cmd, 'value', 0.5, 2):g}"
    if name == "transition-duration":
        return f"{_float(cmd, 'value', 0, MAX_TRANSITION):g}"
    if name == "transition":
        if v not in TRANSITIONS:
            raise EditError(f"Unknown transition {v!r}.")
        return v
    if name == "mark":
        if v not in MARKS:
            raise EditError(f"Unknown mark {v!r}.")
        return v
    if name == "mark-color":
        if not re.fullmatch(r"#[0-9a-fA-F]{3,8}|[a-zA-Z]+|rgba?\([\d\s.,%]+\)", str(v)):
            raise EditError("Use a CSS colour such as #e5484d.")
        return str(v)
    if name in ("out", "step"):
        if not str(v).isdigit() or int(v) < 1:
            raise EditError(f"{name} must be a step number.")
        return str(int(v))
    if name in ("enter", "exit"):
        if v not in EFFECTS:
            raise EditError(f"Unknown effect {v!r}.")
        return v
    if name == "voice":
        from .models import VOICES

        if v not in VOICES:
            raise EditError(f"Unknown voice {v!r}.")
        return v
    if name == "fps":
        if str(v) not in ("30", "60"):
            raise EditError("fps must be 30 or 60.")
        return str(v)
    if name == "skip":
        return "true" if str(v).lower() not in ("0", "false", "no") else None
    if name == "ambient":
        if v not in AMBIENT:
            raise EditError(f"Unknown ambient motion {v!r}.")
        return v
    if name == "after":
        v = str(v).strip().lstrip("#")
        if not re.fullmatch(r"[A-Za-z_][\w:.-]{0,80}", v):
            raise EditError("after must be the id of another element on this slide.")
        return v
    if name == "morph-id":
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", str(v)):
            raise EditError("morph-id must use letters, digits, - or _.")
        return str(v)
    return str(v)


def set_element_text(lesson, timeline, cmd):
    """Inline text typo fix for a simple leaf element (no nested child tags)."""
    key = cmd.get("key")
    el = lesson.element(key) if isinstance(key, int) else None
    if el is None:
        raise EditError("Unknown element.")
    if el.close < el.end or el.desc:
        raise EditError("Only simple text elements without nested tags can be edited inline.")
    text = cmd.get("text")
    if not isinstance(text, str):
        raise EditError("text is missing.")
    escaped = html.escape(text, quote=False)
    return replace(lesson.source, el.end, el.close, escaped), f"Edit text of {el.label or el.tag}"


def _slide_span(source: str, slide) -> tuple[int, int]:
    """Full character span of a <section data-slide>…</section> block, including leading indentation."""
    a = slide.start
    b = slide.close_end if slide.close_end > slide.close else len(source)
    return a, b


def move_slide(lesson, timeline, cmd):
    """Reorder a slide from index `from` to index `to`."""
    n = len(lesson.slides)
    src_i, dst_i = cmd.get("from"), cmd.get("to")
    if not (isinstance(src_i, int) and isinstance(dst_i, int) and 0 <= src_i < n and 0 <= dst_i < n):
        raise EditError("Invalid slide index.")
    if src_i == dst_i:
        return lesson.source, f"Move slide {src_i + 1}"
    spans = [_slide_span(lesson.source, s) for s in lesson.slides]
    blocks = [lesson.source[a:b] for a, b in spans]
    order = list(range(n))
    order.insert(dst_i, order.pop(src_i))
    out = [lesson.source[:spans[0][0]]]
    for k, idx in enumerate(order):
        out.append(blocks[idx])
        if k + 1 < n:
            out.append(lesson.source[spans[k][1]:spans[k + 1][0]])
    out.append(lesson.source[spans[-1][1]:])
    return "".join(out), f"Move slide {src_i + 1} to position {dst_i + 1}"


def duplicate_slide(lesson, timeline, cmd):
    """Duplicate a slide right after it, renaming any duplicate element ids inside the copy."""
    slide, _ = _slide(lesson, timeline, cmd)
    a, b = _slide_span(lesson.source, slide)
    block = lesson.source[a:b]
    taken = {e.id for s in lesson.slides for e in s.elements if e.id}
    renames: dict[str, str] = {}
    for el in slide.elements:
        if el.id and el.id not in renames:
            base = el.id
            k = 2
            while f"{base}-{k}" in taken:
                k += 1
            new_id = f"{base}-{k}"
            taken.add(new_id)
            renames[el.id] = new_id
    for old_id, new_id in renames.items():
        block = re.sub(r'(\bid\s*=\s*["\'])' + re.escape(old_id) + r'(["\'])', rf"\g<1>{new_id}\g<2>", block)
        block = re.sub(
            r'(\[(?:show|hide|focus|pan|mark|unmark|pulse|shake|flash|move|morph|travel|turn|scale|read)\s+)'
            + re.escape(old_id) + r'(?=[\s\]])',
            rf"\g<1>{new_id}",
            block,
        )
    indent = _indent(lesson.source, a)
    sep = "\n\n" + indent
    return replace(lesson.source, b, b, sep + block), f"Duplicate slide {slide.number}"


def delete_slide(lesson, timeline, cmd):
    """Remove a slide (refuses if it is the only slide in the lesson)."""
    if len(lesson.slides) <= 1:
        raise EditError("Cannot delete the only slide in the lesson.")
    slide, _ = _slide(lesson, timeline, cmd)
    a, b = _slide_span(lesson.source, slide)
    # Trim leading spaces on the slide's line and one trailing newline so the HTML stays tidy.
    line_start = lesson.source.rfind("\n", 0, a) + 1
    if lesson.source[line_start:a].strip() == "":
        a = line_start
    if lesson.source[b:b + 2] == "\r\n":
        b += 2
    elif lesson.source[b:b + 1] == "\n":
        b += 1
    return replace(lesson.source, a, b, ""), f"Delete slide {slide.number}"


OPS = {
    "setNarration": set_narration,
    "moveCue": move_cue,
    "setCueOffset": set_cue_offset,
    "removeCue": remove_cue,
    "addCue": add_cue,
    "insertPause": insert_pause,
    "setPause": set_pause,
    "removePause": remove_pause,
    "setSpeed": set_speed,
    "setVoice": set_voice,
    "setPassageVoice": set_passage_voice,
    "removePassage": remove_passage,
    "setSlideAttr": set_slide_attr,
    "setLessonAttr": set_lesson_attr,
    "setElementAttr": set_element_attr,
    "setElementText": set_element_text,
    "moveSlide": move_slide,
    "duplicateSlide": duplicate_slide,
    "deleteSlide": delete_slide,
}
