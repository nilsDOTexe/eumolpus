"""Turn a lesson into narration audio plus one timeline model that preview and render share.

Per slide: Kokoro speaks the narration block by block; each cue fires at the start of the word
it stands before (minus `click_lead`, plus its own offset). Animations are then scheduled from
the cues and the elements' data attributes. All times in the result are absolute seconds.
"""

from __future__ import annotations

import functools
import math
import re
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .lesson import Lesson, Slide
from .narration import SPEED_RANGE, Cue, Narration, NarrationError, Pause, Speed, Text, Voice, parse_narration
from . import normalize as _normalize
from .tts import Engine

FPS = 30
VERSION = 9  # 9: data-after chaining. 8: slide "fallbacks". 7: cue options, in-place effects, [turn]/[scale]/[read], data-emphasis, elastic

# Default length (seconds) of every entrance/exit effect.
EFFECTS = {
    "fade": 0.5, "appear": 0.0, "wipe": 0.7, "slide-left": 0.6, "slide-right": 0.6, "slide-up": 0.6,
    "slide-down": 0.6, "zoom": 0.5, "pop": 0.5, "draw": 1.2, "type": 1.5,
    # Directional wipes, an iris, a blur, bars that grow from an edge, numbers that count up.
    "wipe-left": 0.7, "wipe-right": 0.7, "wipe-up": 0.7, "wipe-down": 0.7, "iris": 0.8, "blur": 0.7,
    "grow-up": 0.7, "grow-down": 0.7, "grow-left": 0.7, "grow-right": 0.7, "grow": 0.6, "count": 1.4,
    "words": 1.5,  # word by word; without data-duration its length follows the number of words
    "words-highlight": 1.5,  # like words, the newest word lit in the mark colour
    "blur-up": 0.7,
    # In place: the element stays visible and changes at its step (data-move="dx,dy", data-morph="d",
    # data-follow="#path"); data-exit with the same name undoes it at data-out.
    "move": 0.8, "morph": 1.0, "follow": 1.6,
}
IN_PLACE = ("move", "morph", "follow")
EXIT_FACTOR = 0.65  # exits are shorter than entrances by default: leaving should not hold up the slide
STAGGER_MAX = 1.5  # the children of a data-stagger group start within this many seconds
TYPE_CPS = 28.0  # `type` without data-duration: characters per second (0.5 to 6 s)
WORDS_PS = 4.0  # `words` without data-duration: words per second (0.5 to 6 s)
# Cues that move or reshape an element: [move a to b], [morph a to b], [travel a along b] (default seconds;
# data-move-duration on the element overrides it).
ACTIONS = {"move": 0.8, "morph": 1.0, "travel": 1.6, "turn": 0.8, "scale": 0.6, "read": 0.0}
EASES = ("out", "in-out", "linear", "back", "spring", "snappy", "elastic")
DRAW_PER_SHAPE = 0.5  # `draw` without data-duration: at least 1.2 s, and 0.5 s per stroked shape
# Emphasis cues: [pulse id], [shake id], [flash id] (default length in seconds).
EMPHASIS = {"pulse": 0.6, "shake": 0.5, "flash": 0.7}
FOCUS_ZOOM = 2.0  # default upper limit of the [focus] zoom; data-zoom on the element overrides it (1 to 4)
FOCUS_IN, FOCUS_OUT = 0.8, 0.6

# Slide transitions (how a slide replaces the previous one) and their default length.
TRANSITIONS = {
    "none": 0.0, "fade": 0.6, "dip": 1.0, "push-left": 0.8, "push-right": 0.8, "push-up": 0.8, "push-down": 0.8,
    "zoom": 0.7, "wipe": 0.8, "morph": 0.8,
}
AMBIENT = ("ken-burns", "zoom-in", "zoom-out", "pan-left", "pan-right", "float")
MAX_TRANSITION = 3.0

# Highlight marks ([mark id]): how long drawing them takes, and how long they take to fade.
MARKS = {"underline": 0.5, "box": 0.7, "circle": 0.8, "highlight": 0.45}
MARK_OUT = 0.3
TEXT_TAGS = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "span", "a", "strong", "em", "b", "i", "u", "label",
             "code", "td", "th", "dt", "dd", "blockquote", "q", "small", "mark", "figcaption", "caption", "text",
             "tspan"}


@dataclass
class Settings:
    voice: str = "af_heart"
    speed: float = 1.0
    lead_in: float = 0.6  # silence before a slide's narration
    tail: float = 1.0  # silence after it
    click_lead: float = 0.2  # cues fire this much before their word
    fps: int = FPS


@dataclass
class SlideAudio:
    audio: np.ndarray
    duration: float
    words: list = field(default_factory=list)
    cues: list = field(default_factory=list)
    pauses: list = field(default_factory=list)
    passages: list = field(default_factory=list)


def _num(v, default: float, lo: float = 0.0, hi: float = 600.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return min(max(x, lo), hi) if math.isfinite(x) else default


# --- lexicon --------------------------------------------------------------------------------

@functools.lru_cache(maxsize=128)
def _compiled_lexicon_pattern(words: tuple[str, ...]):
    alt = "|".join(f"(?-i:{re.escape(w)})" if len(w) == 1 else re.escape(w) for w in words)
    return re.compile(r"(?<![\w\[])(" + alt + r")(?![\w\]])", re.IGNORECASE)


def lexicon_pattern(lexicon: dict[str, str]):
    """Whole-word matches of the lexicon's entries. Entries match any case ("kokoro" fits "Kokoro"),
    except one-letter entries: "A = ay" must not change every article "a"."""
    if not lexicon:
        return None
    words = tuple(sorted(lexicon, key=len, reverse=True))
    return _compiled_lexicon_pattern(words)


def speech(text: str, lexicon: dict[str, str], normalize: bool = True, decimal: str = ".",
           _rx=None, _lower=None):
    """What Kokoro is given for `text`: lexicon entries first, then the math/symbol rules (normalize.py)
    on the rest. Returns the spoken text, per spoken character the index of the written character it
    stands for, and the replaced spans `(new_start, new_end, old_start, old_end)`: every Kokoro token
    inside a span belongs to the whole written token ("one third" -> "1/3")."""
    reps: list[tuple[int, int, str]] = []
    rx = lexicon_pattern(lexicon) if _rx is None else _rx
    if rx is not None:
        lower = {k.lower(): v for k, v in lexicon.items()} if _lower is None else _lower
        for m in rx.finditer(text):
            orig = m.group(0)
            rep = (lexicon.get(orig) or lower[orig.lower()]).strip()
            if rep == orig:
                continue  # identity ("keep as Kokoro says it"): don't block normalize.py on symbols like 1/3
            # phonemes use Kokoro's [word](/ipa/) syntax; anything else is a respelling
            reps.append((m.start(), m.end(), f"[{orig}]({rep})" if rep.startswith("/") and rep.endswith("/") else rep))
    if normalize:
        reps += _normalize.replacements(text, skip=[(a, b) for a, b, _ in reps], decimal=decimal)
    out: list[str] = []
    cmap: list[int] = []
    spans: list[tuple[int, int, int, int]] = []
    pos = 0
    for a, b, new in sorted(reps):
        out.append(text[pos:a])
        cmap.extend(range(pos, a))
        n0 = len(cmap)
        out.append(new)
        cmap.extend(a + min(k, b - a - 1) for k in range(len(new)))
        spans.append((n0, len(cmap), a, b))
        pos = b
    out.append(text[pos:])
    cmap.extend(range(pos, len(text)))
    return "".join(out), cmap, spans


def apply_lexicon(text: str, lexicon: dict[str, str], normalize: bool = True, decimal: str = ".") -> tuple[str, list[int]]:
    """The text Kokoro speaks (lexicon entries and math rules applied) and, per new character, the
    index of the character in `text` it came from."""
    spoken, cmap, _ = speech(text, lexicon, normalize, decimal=decimal)
    return spoken, cmap


# Silence Kokoro leaves around a passage is cut to this (seconds), so [pause 0.5] lasts about 0.5 s and a
# [speed] or [voice] change inside a sentence leaves no hole.
KEEP_BEFORE, KEEP_AFTER = 0.05, 0.12


def trim_silence(audio: np.ndarray, words, sr: int) -> tuple[np.ndarray, float]:
    """Cut the leading and trailing silence of one passage. Returns the audio and the seconds cut at the
    start (subtract from every word time). Never cuts sound: Kokoro's word times are coarse, so the
    audible part (10 ms envelope above 2 % of its peak) is kept too."""
    said = [w for w in words if w.text[:1].isalnum()] or list(words)
    if not said or len(audio) < sr // 10:
        return audio, 0.0
    first, last = min(w.start for w in said), max(w.end for w in said)
    k = max(1, sr // 100)
    c = np.cumsum(np.abs(audio.astype(np.float64)))
    env = (c[k:] - c[:-k]) / k
    loud = np.flatnonzero(env > 0.02 * env.max()) if len(env) and env.max() > 0 else np.zeros(0, int)
    start, end = first, last
    if loud.size:  # Kokoro's word ends run late (up to 0.3 s): the end of the sound decides
        start, end = min(start, loud[0] / sr), (loud[-1] + k) / sr
    a = max(0, int((start - KEEP_BEFORE) * sr))
    b = min(len(audio), int(round((end + KEEP_AFTER) * sr)))
    if b <= a:
        return audio, 0.0
    return audio[a:b], a / sr


# --- narration -----------------------------------------------------------------------------

def narrate(narr: Narration, engine: Engine, voice: str, speed: float, lexicon: dict[str, str],
            settings: Settings, lead_in: float, tail: float, decimal: str = ".",
            _lex_rx=None, _lex_lower=None) -> SlideAudio:
    """Speak one slide. Times are seconds from the slide's start. decimal: "," if the lesson writes 1,5."""
    sr = engine.sample_rate
    parts: list[np.ndarray] = [np.zeros(int(round(lead_in * sr)), np.float32)]
    t = lead_in
    words: list[dict] = []
    cues: list[dict] = []
    pauses: list[dict] = []
    block: list[str] = []
    bsrc: list[int] = []
    marks: list[tuple[int, Cue]] = []
    passages: list[dict] = []
    cur_speed = 1.0
    cur_voice = voice
    lex_rx = lexicon_pattern(lexicon) if (_lex_rx is None and lexicon) else _lex_rx
    lex_lower = ({k.lower(): v for k, v in lexicon.items()} if (_lex_lower is None and lexicon) else _lex_lower)

    def flush() -> None:
        nonlocal t
        text = "".join(block)
        if text.strip():
            spoken, cmap, spans = speech(text, lexicon, decimal=decimal, _rx=lex_rx, _lower=lex_lower)
            owner = [-1] * len(spoken)  # spoken character -> replaced span it belongs to
            for i, (na, nb, _oa, _ob) in enumerate(spans):
                owner[na:nb] = [i] * (nb - na)
            # data-speed times [speed]: limited like each of them (Kokoro garbles speech outside 0.5 to 2).
            rate = min(max(speed * cur_speed, SPEED_RANGE[0]), SPEED_RANGE[1])
            syn = engine.synthesize(spoken, cur_voice, round(rate, 3))
            audio, cut = trim_silence(syn.audio, syn.words, sr)
            dur = len(audio) / sr
            first = len(words)
            for w in syn.words:
                if not cmap:
                    break
                c0 = min(w.char, len(cmap) - 1)
                c1 = min(w.char + max(len(w.text), 1) - 1, len(cmap) - 1)
                b0, b1 = sorted((cmap[c0], cmap[c1]))
                for i in {owner[c] for c in range(c0, c1 + 1)} - {-1}:  # a token of a replacement: its whole source
                    b0, b1 = min(b0, spans[i][2]), max(b1, spans[i][3] - 1)
                start = t + min(max(w.start - cut, 0.0), dur)
                end = t + min(max(w.end - cut, 0.0), dur)
                punct = not w.text[:1].isalnum()
                prev = words[-1] if len(words) > first else None
                if prev is not None and b0 <= prev["e"]:  # same written token ("1/3" said "one third"): one word
                    prev["e"] = max(prev["e"], b1)
                    prev.update(text=text[prev["b"]:prev["e"] + 1], end=max(prev["end"], end),
                                srcEnd=bsrc[prev["e"]] + 1, p=prev["p"] and punct)
                    continue
                # Spacing for subtitles, from the written text (dropped asterisks and the "[" of a
                # [word](/phonemes/) don't count).
                if prev is not None or b0 > 0:
                    gap = re.sub(r"[*\[]", "", text[prev["e"] + 1 if prev is not None else 0:b0])
                    sp = gap[-1:].isspace() if gap else False
                else:
                    gap = narr.raw[words[-1]["srcEnd"]:bsrc[0]] if words else " "
                    sp = any(c.isspace() or c == "<" for c in gap)
                words.append({
                    "text": text[b0:b1 + 1], "start": start, "end": end,
                    "src": bsrc[b0], "srcEnd": bsrc[b1] + 1, "p": punct, "sp": sp, "b": b0, "e": b1,
                })
            for pos, cue in marks:
                anchor = next((k for k in range(first, len(words))
                               if words[k]["b"] >= pos and not words[k]["p"]), None)
                at = words[anchor]["start"] - settings.click_lead if anchor is not None else t + dur
                cues.append(_cue(cue, max(at + cue.offset, 0.0), anchor))
                if at + cue.offset < -0.05:  # pulled before the slide starts: it fires at the start instead
                    cues[-1]["early"] = round(at + cue.offset, 3)
            parts.append(audio.astype(np.float32))
            t += dur
        else:
            for _pos, cue in marks:
                cues.append(_cue(cue, max(t + cue.offset, 0.0), None))
                if t + cue.offset < -0.05:
                    cues[-1]["early"] = round(t + cue.offset, 3)
        block.clear()
        bsrc.clear()
        marks.clear()

    for it in narr.items:
        if isinstance(it, Text):
            if block and block[-1] not in " \n" and it.text[:1] not in " \n":
                block.append(" ")
                bsrc.append(it.src[0])
            block.extend(it.text)
            bsrc.extend(it.src)
        elif isinstance(it, Cue):
            marks.append((len(block), it))
        elif isinstance(it, Pause):
            flush()
            pauses.append({"start": t, "end": t + it.seconds, "seconds": it.seconds, "src": list(it.span),
                           "word": len(words)})
            parts.append(np.zeros(int(round(it.seconds * sr)), np.float32))
            t += it.seconds
        elif isinstance(it, Speed):
            flush()
            cur_speed = it.value if it.value is not None else 1.0
        elif isinstance(it, Voice):
            flush()
            if it.value is not None:
                passages.append({"voice": it.value, "start": t, "end": t, "word": len(words), "src": [it.span[0], -1]})
            elif passages and passages[-1]["src"][1] < 0:
                passages[-1].update({"end": t, "src": [passages[-1]["src"][0], it.span[1]]})
            cur_voice = it.value or voice
    flush()
    for p in passages:
        if p["src"][1] < 0:  # never closed (the check report says so): runs to the end
            p["end"] = t
        p["words"] = [p.pop("word"), len(words)] if p["src"][1] < 0 else [p.pop("word"), None]
    _passage_words(passages, words)
    for w in words:
        w.pop("b", None)
        w.pop("e", None)

    # Clicks never fire before the previous click (click_lead could otherwise reorder them).
    last = 0.0
    for c in cues:
        if c["kind"] == "click":
            c["time"] = last = max(c["time"], last)
    end = t + tail
    frames = max(1, math.ceil(end * settings.fps - 1e-6))
    duration = frames / settings.fps  # whole frames: every slide renders as its own segment
    audio = np.concatenate(parts)
    total = int(round(duration * sr))
    audio = np.pad(audio, (0, max(0, total - len(audio))))[:total]
    return SlideAudio(audio, duration, words, cues, pauses, passages)


def _passage_words(passages: list[dict], words: list[dict]) -> None:
    """First and last word index (inclusive) of every [voice] passage."""
    for p in passages:
        first = p["words"][0]
        inside = [k for k in range(first, len(words)) if words[k]["start"] < p["end"] - 1e-6]
        p["words"] = [first, inside[-1] if inside else first - 1]


def _cue(cue: Cue, time: float, anchor: Optional[int]) -> dict:
    d = {"kind": cue.kind, "target": cue.target, "offset": cue.offset, "time": time, "word": anchor,
         "src": list(cue.span)}
    if cue.to:
        d["to"] = cue.to
    if cue.opts:
        d["opts"] = dict(cue.opts)
    return d


# --- animation schedule -------------------------------------------------------------------

def effect_name(v: Optional[str], default: str = "fade") -> str:
    v = (v or "").strip().lower()
    return v if v in EFFECTS else default


def decimal_of(lesson: Lesson, slide: Slide) -> str:
    """data-decimal="," (on <html> or a slide): numbers are written 1,5 and 1.000 (German, French, ...)."""
    return "," if lesson.setting(slide, "decimal", ".") == "," else "."


def fallbacks(slide: Slide) -> list[dict]:
    """Unknown effect and mark names on the slide's elements, with what the timeline plays instead. The checker
    reports them as errors; they are also kept in the timeline so no consumer gets the substitute silently."""
    out = []
    for el in slide.elements:
        for attr in ("data-enter", "data-exit") + (("data-each",) if el.attr("data-stagger") else ()):
            v = el.attr(attr)
            if v is not None and v.strip() and effect_name(v, "") != v.strip().lower():
                out.append({"key": el.key, "attr": attr, "value": v, "used": "fade"})
        v = el.attr("data-mark")
        if v is not None and v.strip() and v.strip().lower() not in MARKS:
            out.append({"key": el.key, "attr": "data-mark", "value": v, "used": mark_style(el)})
    return out


def mark_style(el) -> str:
    v = (el.attr("data-mark") or "").strip().lower()
    if v in MARKS:
        return v
    return "underline" if el.tag in TEXT_TAGS else "box"


def transition_of(lesson: Lesson, slide: Slide, slide_duration: float) -> Optional[dict]:
    """How this slide replaces the previous one, or None for a cut (and always for the first slide)."""
    if slide.index == 0:
        return None
    effect = (lesson.setting(slide, "transition", "none") or "none").strip().lower()
    if effect not in TRANSITIONS or effect == "none":
        return None
    dur = _num(lesson.setting(slide, "transition-duration", TRANSITIONS[effect]), TRANSITIONS[effect], 0.0,
               MAX_TRANSITION)
    dur = min(dur, slide_duration)
    return {"effect": effect, "duration": round(dur, 4)} if dur > 0 else None


def _text_length(source: str, el) -> int:
    """Characters of visible text inside an element (for the default length of `type`)."""
    if not source or el.end <= 0:
        return len(el.label or "")
    depth, pos, n = 1, el.end, 0
    tag_re = re.compile(r"<(/?)([a-zA-Z][\w:-]*)[^>]*?(/?)>|<!--.*?-->", re.S)
    while depth and pos < len(source):
        m = tag_re.search(source, pos)
        text = source[pos:m.start() if m else len(source)]
        n += len(re.sub(r"\s+", " ", re.sub(r"&[#\w]+;", "x", text)).strip())
        if not m:
            break
        if m.group(2) and m.group(2).lower() == el.tag:
            depth += -1 if m.group(1) else (0 if m.group(3) else 1)
        pos = m.end()
    return n


def transition_lead(transition: Optional[dict]) -> float:
    """How long a slide's own start-of-slide entrances wait so the transition doesn't hide them: until the
    transition is done, or for a dip until the black is gone (the new slide is fully visible)."""
    if not transition:
        return 0.0
    return transition["duration"] * (0.5 if transition["effect"] == "dip" else 1.0)


def schedule(slide: Slide, cues: list[dict], slide_end: float, transition: Optional[dict] = None,
             source: str = "", words: Optional[list[dict]] = None) -> tuple[list, list, list, list, list]:
    """Animation events per element, camera focus ranges, marks and emphasis cues. Times relative to the slide."""
    clicks = [i for i, c in enumerate(cues) if c["kind"] == "click"]
    targets = {c["target"] for c in cues if c["target"]}
    lead = transition_lead(transition)
    out: list[dict] = []
    own_actions: list[dict] = []  # from data-move / data-morph / data-follow
    own_emphasis: list[dict] = []  # from data-emphasis
    pending_after: list[tuple] = []  # elements with data-after="id" resolved after their anchor
    enter_end_by_id: dict[str, tuple[float, Optional[int]]] = {}  # id -> (finish_time, cue_index)

    def _stagger_span(el, duration: float) -> Optional[float]:
        gap = _num(el.attr("data-stagger"), 0.0, 0.0, 5.0)
        n = _stagger_count(slide, el) if gap > 0 else 0
        if n <= 1:
            return None
        centre = (el.attr("data-stagger-from") or "").strip().lower() == "center"
        slots = (n + 1) // 2 if centre else n
        most = _num(el.attr("data-stagger-max"), STAGGER_MAX, 0.0, 60.0)
        gap = min(gap, most / (slots - 1)) if slots > 1 else gap
        return round(duration + gap * (slots - 1), 3)

    def _finalize_element(el, enter: str, exit_: str, ease: str, ease_out: str, step: Optional[int],
                          events: list[dict]) -> Optional[tuple[float, Optional[int]]]:
        if not events:
            return None
        events.sort(key=lambda e: e["start"])
        kept, inside = [], False
        for ev in events:
            if (ev["type"] == "enter") == inside and kept:
                continue
            kept.append(ev)
            inside = ev["type"] == "enter"
        for ev in kept:
            e = ease_out if ev["type"] == "exit" and ease_out in EASES else ease
            if e in EASES:
                ev["ease"] = e
        visible = []
        first_action_end: Optional[tuple[float, Optional[int]]] = None
        for ev in kept:
            if ev["effect"] not in IN_PLACE:
                visible.append(ev)
                continue
            a = _in_place_action(slide, el, ev)
            if a:
                own_actions.append(a)
                if ev["type"] == "enter" and first_action_end is None:
                    first_action_end = (round(a["start"] + a["duration"], 4), a["cue"])
        kept = visible
        emph = (el.attr("data-emphasis") or "").strip().lower()
        if not kept:
            if el.id and first_action_end is not None:
                enter_end_by_id[el.id] = first_action_end
            return first_action_end
        for ev in kept:
            span = _stagger_span(el, ev["duration"])
            if span is not None:
                ev["span"] = span
        if emph in EMPHASIS:
            for ev in kept:
                if ev["type"] == "enter":
                    own_emphasis.append({"key": el.key, "target": el.id, "kind": emph, "cue": ev["cue"],
                                         "start": round(ev["start"] + ev.get("span", ev["duration"]), 4),
                                         "duration": EMPHASIS[emph], "times": 1,
                                         "color": (el.attr("data-mark-color") or "").strip() or None})
        first_enter = next((ev for ev in kept if ev["type"] == "enter"), None)
        finish = (round(first_enter["start"] + first_enter.get("span", first_enter["duration"]), 4),
                  first_enter["cue"]) if first_enter else first_action_end
        if el.id and finish is not None:
            enter_end_by_id[el.id] = finish
        out.append({
            "key": el.key, "tag": el.tag, "id": el.id, "label": el.label or (el.id or el.tag), "step": step,
            "enter": enter, "exit": exit_, "events": kept,
        })
        return finish

    for el in slide.elements:
        if not (el.animated or (el.id and el.id in targets)):
            continue
        # data-each="slide-up" on a data-stagger parent: the children's effect (the same as its data-enter).
        enter = effect_name(el.attr("data-enter") or (el.attr("data-each") if el.attr("data-stagger") else None))
        exit_ = effect_name(el.attr("data-exit"))
        dur_attr = el.attr("data-duration")
        delay = _num(el.attr("data-delay"), 0.0, 0.0, 60.0)
        ease = (el.attr("data-ease") or "").strip().lower()
        ease_out = (el.attr("data-ease-out") or "").strip().lower()
        events: list[dict] = []

        def dur(effect: str, kind: str = "enter", _dur_attr=dur_attr, _el=el) -> float:
            if _dur_attr is not None:
                return _num(_dur_attr, EFFECTS[effect], 0.0, 60.0)
            if effect == "type":
                return round(min(max(_text_length(source, _el) / TYPE_CPS, 0.5), 6.0), 3)
            if effect in ("words", "words-highlight"):
                return round(min(max(len(_el.text.split()) / WORDS_PS + 0.3, 0.5), 6.0), 3)
            if effect == "draw" and kind == "enter":
                return round(max(EFFECTS["draw"], DRAW_PER_SHAPE * _shape_count(slide, _el)), 3)
            return round(EFFECTS[effect] * (EXIT_FACTOR if kind == "exit" else 1.0), 3)

        step = _int(el.attr("data-step"))
        if step is not None and 1 <= step <= len(clicks):
            ci = clicks[step - 1]
            events.append({"type": "enter", "effect": enter, "start": cues[ci]["time"] + delay,
                           "duration": dur(enter), "cue": ci, "delay": delay})
        for i, c in enumerate(cues):
            if el.id and c["target"] == el.id and c["kind"] in ("show", "hide"):
                kind = "enter" if c["kind"] == "show" else "exit"
                eff = enter if kind == "enter" else exit_
                d = delay if kind == "enter" else 0.0
                events.append({"type": kind, "effect": eff, "start": c["time"] + d, "duration": dur(eff, kind),
                               "cue": i, "delay": d})
        out_step = _int(el.attr("data-out"))
        if out_step is not None and 1 <= out_step <= len(clicks):
            ci = clicks[out_step - 1]
            events.append({"type": "exit", "effect": exit_, "start": cues[ci]["time"], "duration": dur(exit_, "exit"),
                           "cue": ci, "delay": 0.0})
        after_raw = (el.attr("data-after") or "").strip().lstrip("#")
        if after_raw and not any(e["type"] == "enter" for e in events):
            pending_after.append((el, after_raw, enter, exit_, delay, ease, ease_out, step, dur(enter), events))
            continue
        if not any(e["type"] == "enter" for e in events) and (el.attr("data-enter") or el.attr("data-each")) is not None \
                and step is None:
            # Enters when the slide starts: after the slide's transition, so the viewer sees it.
            events.append({"type": "enter", "effect": enter, "start": lead + delay, "duration": dur(enter),
                           "cue": None, "delay": delay})
        _finalize_element(el, enter, exit_, ease, ease_out, step, events)

    # Resolve data-after chains topologically so B enters right after A finishes (+ B's data-delay).
    if pending_after:
        pending_ids = {item[0].id for item in pending_after if item[0].id}
        remaining = list(pending_after)
        while remaining:
            progressed = False
            nxt_remaining = []
            for item in remaining:
                el, after_id, enter, exit_, delay, ease, ease_out, step, enter_dur, events = item
                if after_id in enter_end_by_id:
                    base_t, base_cue = enter_end_by_id[after_id]
                    events.append({"type": "enter", "effect": enter, "start": round(base_t + delay, 4),
                                   "duration": enter_dur, "cue": base_cue, "delay": delay, "after": after_id})
                    _finalize_element(el, enter, exit_, ease, ease_out, step, events)
                    progressed = True
                elif after_id not in pending_ids:
                    # Target is static (visible from slide start) or missing (checker reports missing id)
                    events.append({"type": "enter", "effect": enter, "start": round(lead + delay, 4),
                                   "duration": enter_dur, "cue": None, "delay": delay, "after": after_id})
                    _finalize_element(el, enter, exit_, ease, ease_out, step, events)
                    progressed = True
                else:
                    nxt_remaining.append(item)
            if not progressed:
                # Cycle in data-after (checker reports an error): break safely at slide start
                for el, after_id, enter, exit_, delay, ease, ease_out, step, enter_dur, events in nxt_remaining:
                    events.append({"type": "enter", "effect": enter, "start": round(lead + delay, 4),
                                   "duration": enter_dur, "cue": None, "delay": delay, "after": after_id})
                    _finalize_element(el, enter, exit_, ease, ease_out, step, events)
                break
            remaining = nxt_remaining
        # Keep document order (by element key) for predictable Studio/storyboard ordering
        out.sort(key=lambda e: e["key"])

    focus: list[dict] = []
    for i, c in enumerate(cues):
        if c["kind"] not in ("focus", "pan"):
            continue
        el = slide.by_id(c["target"])
        if el is None:
            continue
        opts = c.get("opts") or {}
        nxt = next((d for d in cues[i + 1:] if d["kind"] in ("focus", "pan", "unfocus")), None)
        end = nxt["time"] if nxt else slide_end
        # A focus followed directly by another one (or a [pan]) hands the camera over (it pans), instead of
        # zooming out. [pan] is a camera move without dimming the rest of the slide.
        chained = nxt is not None and nxt["kind"] in ("focus", "pan") and slide.by_id(nxt["target"]) is not None
        zoom = opts.get("zoom") or _num(el.attr("data-zoom"), FOCUS_ZOOM, 1.0, 4.0)
        dim = 0.0 if c["kind"] == "pan" else float(opts.get("dim", 1.0))
        focus.append({"key": el.key, "target": c["target"], "start": c["time"], "end": max(end, c["time"]),
                      "cue": i, "out": nxt is not None and not chained, "chained": chained, "zoom": zoom,
                      "exact": "zoom" in opts, "in": FOCUS_IN, "outDuration": FOCUS_OUT, "dim": dim})

    emphasis: list[dict] = list(own_emphasis)
    for i, c in enumerate(cues):
        if c["kind"] not in EMPHASIS:
            continue
        el = slide.by_id(c["target"])
        if el is None:
            continue
        opts = c.get("opts") or {}
        times = int(opts.get("times", 1))
        emphasis.append({"key": el.key, "target": c["target"], "kind": c["kind"], "start": c["time"],
                         "duration": round(EMPHASIS[c["kind"]] * times, 3), "times": times, "cue": i,
                         "color": opts.get("color") or (el.attr("data-mark-color") or "").strip() or None})
    emphasis.sort(key=lambda e: e["start"])

    marks: list[dict] = []
    for i, c in enumerate(cues):
        if c["kind"] != "mark":
            continue
        el = slide.by_id(c["target"])
        if el is None:
            continue
        # Until [unmark id] / [unmark], or until the element leaves, or the slide ends.
        nxt = next((d for d in cues[i + 1:] if d["kind"] == "unmark" and d["target"] in (None, c["target"])
                    or d["kind"] == "mark" and d["target"] == c["target"]), None)
        end, closed = (nxt["time"], True) if nxt else (slide_end, False)
        anim = next((e for e in out if e["key"] == el.key), None)
        leave = next((ev["start"] for ev in (anim["events"] if anim else [])
                      if ev["type"] == "exit" and ev["start"] > c["time"]), None)
        if leave is not None and leave < end:
            end, closed = leave, True
        style = mark_style(el)
        marks.append({"key": el.key, "target": c["target"], "style": style,
                      "color": (c.get("opts") or {}).get("color") or (el.attr("data-mark-color") or "").strip() or None,
                      "start": c["time"], "end": max(end, c["time"]), "cue": i, "out": closed,
                      "in": MARKS[style], "outDuration": MARK_OUT,
                      "fit": (el.attr("data-mark-fit") or "").strip().lower() or None, "text": el.tag in TEXT_TAGS})

    actions: list[dict] = list(own_actions)
    for i, c in enumerate(cues):
        if c["kind"] not in ACTIONS:
            continue
        el = slide.by_id(c["target"])
        if el is None:
            continue
        opts = c.get("opts") or {}
        other = slide.by_id(c.get("to") or "") if c.get("to") else None
        if c["kind"] in ("morph", "travel") and other is None or c["kind"] == "move" and other is None and "dx" not in opts:
            continue
        a_ease = (el.attr("data-ease") or "").strip().lower()
        a = {"key": el.key, "target": c["target"], "kind": c["kind"], "start": c["time"], "cue": i,
             "ease": a_ease if a_ease in EASES else "in-out",
             "duration": opts.get("over", _num(el.attr("data-move-duration"), ACTIONS[c["kind"]], 0.0, 60.0))}
        if other is not None:
            a.update(to=c["to"], toKey=other.key)
        for k in ("dx", "dy", "angle", "factor", "rotate"):
            if k in opts:
                a[k] = opts[k]
        if c["kind"] == "read":
            a["words"] = _read_along(el, words or [], c["time"])
            a["duration"] = round(a["words"][-1]["end"] - c["time"], 3) if a["words"] else 0.0
            a["color"] = opts.get("color") or (el.attr("data-mark-color") or "").strip() or None
        actions.append(a)
    actions.sort(key=lambda a: a["start"])
    return out, focus, marks, emphasis, actions


def _in_place_action(slide: Slide, el, ev: dict) -> Optional[dict]:
    """data-move / data-morph / data-follow at an enter (do it) or exit (undo it) event."""
    back = ev["type"] == "exit"
    a = {"key": el.key, "target": el.id, "start": ev["start"], "cue": ev["cue"], "duration": ev["duration"],
         "ease": ev.get("ease", "in-out")}
    if ev["effect"] == "move":
        m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*", el.attr("data-move") or "")
        if not m:
            return None
        a.update(kind="move", dx=0.0 if back else float(m.group(1)), dy=0.0 if back else float(m.group(2)))
    elif ev["effect"] == "morph":
        d, pts = el.attr("data-morph"), el.attr("data-morph-points")
        if not (d or pts):
            return None
        a.update(kind="morph", d=None if back else d, points=None if back else pts, original=back)
    else:
        other = slide.by_id((el.attr("data-follow") or "").strip().lstrip("#"))
        if other is None:
            return None
        a.update(kind="travel", to=other.id, toKey=other.key, reverse=back,
                 rotate=(el.attr("data-follow-rotate") or "").strip().lower() == "auto")
    return a


def _norm_word(w: str) -> str:
    return re.sub(r"[^\w]+", "", w.lower())


def _read_along(el, words: list[dict], start: float) -> list[dict]:
    """[read id]: each word of the element lights up while the voice says it. Element words are matched to the
    narration words from the cue on, in order; a word the voice says differently (a number, a symbol) gets
    the time between its neighbours."""
    mine = el.text.split()
    spoken = [w for w in words if not w.get("p") and w["start"] >= start - 0.3]
    out: list[dict] = []
    j = 0
    for i, w in enumerate(mine):
        key = _norm_word(w)
        hit = next((k for k in range(j, min(j + 6, len(spoken))) if key and _norm_word(spoken[k]["text"]) == key), None)
        if hit is not None:
            out.append({"i": i, "start": spoken[hit]["start"], "end": spoken[hit]["end"]})
            j = hit + 1
        else:
            out.append({"i": i, "start": None, "end": None})
    # Fill words without a match between their neighbours.
    known = [k for k, o in enumerate(out) if o["start"] is not None]
    if not known:
        return []
    for k, o in enumerate(out):
        if o["start"] is not None:
            continue
        prev = max((x for x in known if x < k), default=None)
        nxt = min((x for x in known if x > k), default=None)
        t0 = out[prev]["end"] if prev is not None else out[nxt]["start"]
        t1 = out[nxt]["start"] if nxt is not None else t0 + 0.3
        span_n = (nxt if nxt is not None else len(out)) - (prev if prev is not None else -1) - 1
        pos = k - (prev if prev is not None else -1) - 1
        step = max(t1 - t0, 0.05) / max(span_n, 1)
        o["start"], o["end"] = round(t0 + pos * step, 4), round(t0 + (pos + 1) * step, 4)
    return out


def _shape_count(slide: Slide, el) -> int:
    """Stroked SVG shapes in an element (for the default length of `draw`)."""
    shapes = {"path", "line", "polyline", "polygon", "circle", "ellipse", "rect"}
    inside, n = {el.key}, 1 if el.tag in shapes else 0
    for e in slide.elements:
        if e.parent in inside:
            inside.add(e.key)
            n += e.tag in shapes
    return n


def _stagger_count(slide: Slide, el) -> int:
    """How many parts a data-stagger element brings in: its direct children, or its descendants with the tag
    named in data-stagger-of (the runtime also understands other selectors; those count as the children)."""
    kids = [e for e in slide.elements if e.parent == el.key]
    sel = (el.attr("data-stagger-of") or "").strip().lower()
    if re.fullmatch(r"[a-z][\w-]*", sel):
        inside, found = {el.key}, []
        for e in slide.elements:  # document order: parents come before their children
            if e.parent in inside:
                inside.add(e.key)
                if e.tag == sel:
                    found.append(e)
        return len(found)
    return len([k for k in kids if k.tag not in ("defs", "title", "desc", "style", "script")])


def _int(v: Optional[str]) -> Optional[int]:
    try:
        return int(str(v).strip()) if v is not None else None
    except ValueError:
        return None


# --- whole lesson ---------------------------------------------------------------------------

@dataclass
class Narrated:
    timeline: dict
    audio: list[np.ndarray]  # per slide
    sample_rate: int


def build(lesson: Lesson, engine: Engine, lexicon: dict[str, str] | None = None, settings: Settings | None = None,
          progress=lambda done, total: None) -> Narrated:
    settings = settings or Settings()
    lexicon = lexicon or {}
    lex_rx = lexicon_pattern(lexicon)
    lex_lower = {k.lower(): v for k, v in lexicon.items()} if lexicon else None
    slides, audio = [], []
    t = 0.0
    W, H = lesson.size
    fps = lesson.fps if lesson.html_attrs.get("data-fps") else settings.fps
    seen_active = False
    for k, slide in enumerate(lesson.slides):
        progress(k, len(lesson.slides))
        raw = lesson.narration_raw(slide)
        voice = lesson.setting(slide, "voice", settings.voice)
        speed = _num(lesson.setting(slide, "speed", settings.speed), settings.speed, 0.5, 2.0)
        lead_in = _num(lesson.setting(slide, "lead-in", settings.lead_in), settings.lead_in, 0.0, 30.0)
        tail = _num(lesson.setting(slide, "tail", settings.tail), settings.tail, 0.0, 30.0)
        decimal = decimal_of(lesson, slide)
        if slide.skipped:
            slides.append({
                "index": slide.index, "number": slide.number, "title": slide.title or f"Slide {slide.number}",
                "start": round(t, 4), "duration": 0.0, "leadIn": lead_in, "tail": tail, "skipped": True,
                "voice": voice, "speed": speed, "narration": raw, "hasNarration": slide.narration is not None, "error": None,
                "words": [], "cues": [], "pauses": [], "passages": [],
                "elements": [], "focus": [], "marks": [], "emphasis": [], "actions": [], "ambient": [],
                "transition": None, "fallbacks": [], "decimal": decimal,
            })
            audio.append(np.zeros(0, np.float32))
            continue
        error = None
        try:
            narr = parse_narration(raw)
        except NarrationError as e:  # the check report shows it; the slide stays silent meanwhile
            narr, error = Narration(raw, []), str(e)
        sa = narrate(narr, engine, voice, speed, lexicon, settings, lead_in, tail, decimal,
                     _lex_rx=lex_rx, _lex_lower=lex_lower)
        transition = transition_of(lesson, slide, sa.duration) if seen_active else None
        seen_active = True
        elements, focus, marks, emphasis, actions = schedule(slide, sa.cues, sa.duration, transition, lesson.source,
                                                             sa.words)
        ambient = []
        for el in slide.elements:
            amb = (el.attr("data-ambient") or "").strip().lower()
            if amb in AMBIENT:
                ambient.append({"key": el.key, "kind": amb})
        shift(sa.words, t, ("start", "end"))
        shift(sa.cues, t, ("time",))
        shift(sa.pauses, t, ("start", "end"))
        shift(sa.passages, t, ("start", "end"))
        shift(marks, t, ("start", "end"))
        for el in elements:
            shift(el["events"], t, ("start",))
        shift(focus, t, ("start", "end"))
        shift(emphasis, t, ("start",))
        shift(actions, t, ("start",))
        for a in actions:
            for w in a.get("words", []):
                w["start"], w["end"] = round(w["start"] + t, 4), round(w["end"] + t, 4)
        slides.append({
            "index": slide.index, "number": slide.number, "title": slide.title or f"Slide {slide.number}",
            "start": round(t, 4), "duration": round(sa.duration, 4), "leadIn": lead_in, "tail": tail, "skipped": False,
            "voice": voice, "speed": speed, "narration": raw, "hasNarration": slide.narration is not None, "error": error,
            "words": sa.words, "cues": sa.cues, "pauses": sa.pauses, "passages": sa.passages,
            "elements": elements, "focus": focus, "marks": marks, "emphasis": emphasis, "actions": actions,
            "ambient": ambient, "transition": transition, "fallbacks": fallbacks(slide), "decimal": decimal,
        })
        audio.append(sa.audio)
        t += sa.duration
    progress(len(lesson.slides), len(lesson.slides))
    timeline = {
        "version": VERSION, "size": [W, H], "fps": fps, "duration": round(t, 4),
        "clickLead": settings.click_lead, "title": lesson.title, "slides": slides,
    }
    return Narrated(timeline, audio, engine.sample_rate)


def shift(items: list[dict], dt: float, keys: tuple[str, ...]) -> None:
    for it in items:
        for k in keys:
            it[k] = round(it[k] + dt, 4)
