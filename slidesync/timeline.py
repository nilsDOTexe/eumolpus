"""Turn a lesson into narration audio plus one timeline model that preview and render share.

Per slide: Kokoro speaks the narration block by block; each cue fires at the start of the word
it stands before (minus `click_lead`, plus its own offset). Animations are then scheduled from
the cues and the elements' data attributes. All times in the result are absolute seconds.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .lesson import Lesson, Slide
from .narration import Cue, Narration, NarrationError, Pause, Speed, Text, Voice, parse_narration
from .tts import Engine

FPS = 30
VERSION = 3

# Default length (seconds) of every entrance/exit effect.
EFFECTS = {
    "fade": 0.5, "appear": 0.0, "wipe": 0.7, "slide-left": 0.6, "slide-right": 0.6, "slide-up": 0.6,
    "slide-down": 0.6, "zoom": 0.5, "pop": 0.45, "draw": 1.2, "type": 1.5,
}
FOCUS_IN, FOCUS_OUT = 0.8, 0.6

# Slide transitions (how a slide replaces the previous one) and their default length.
TRANSITIONS = {
    "none": 0.0, "fade": 0.6, "dip": 1.0, "push-left": 0.8, "push-right": 0.8, "push-up": 0.8, "push-down": 0.8,
    "zoom": 0.7, "wipe": 0.8,
}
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

def apply_lexicon(text: str, lexicon: dict[str, str]) -> tuple[str, list[int]]:
    """Replace whole words from the lexicon. Returns the new text and, per new character, the
    index of the character in `text` it came from."""
    if not lexicon:
        return text, list(range(len(text)))
    words = sorted(lexicon, key=len, reverse=True)
    rx = re.compile(r"(?<![\w\[])(" + "|".join(re.escape(w) for w in words) + r")(?![\w\]])", re.IGNORECASE)
    lower = {k.lower(): v for k, v in lexicon.items()}
    out: list[str] = []
    cmap: list[int] = []
    pos = 0
    for m in rx.finditer(text):
        out.append(text[pos:m.start()])
        cmap.extend(range(pos, m.start()))
        orig = m.group(0)
        rep = lower[orig.lower()].strip()
        a, b = m.start(), m.end() - 1
        if rep.startswith("/") and rep.endswith("/"):  # phonemes: Kokoro's [word](/ipa/) syntax
            new = f"[{orig}]({rep})"
            out.append(new)
            cmap.append(a)
            cmap.extend(range(a, m.end()))
            cmap.extend([b] * (len(new) - len(orig) - 1))
        else:  # respelling: spoken differently, still mapped onto the original word
            out.append(rep)
            n = max(len(rep) - 1, 1)
            cmap.extend(a + round((b - a) * k / n) for k in range(len(rep)))
        pos = m.end()
    out.append(text[pos:])
    cmap.extend(range(pos, len(text)))
    return "".join(out), cmap


# --- narration -----------------------------------------------------------------------------

def narrate(narr: Narration, engine: Engine, voice: str, speed: float, lexicon: dict[str, str],
            settings: Settings, lead_in: float, tail: float) -> SlideAudio:
    """Speak one slide. Times are seconds from the slide's start."""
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

    def flush() -> None:
        nonlocal t
        text = "".join(block)
        if text.strip():
            spoken, cmap = apply_lexicon(text, lexicon)
            syn = engine.synthesize(spoken, cur_voice, round(speed * cur_speed, 3))
            first = len(words)
            for w in syn.words:
                if not cmap:
                    break
                b0 = cmap[min(w.char, len(cmap) - 1)]
                b1 = cmap[min(w.char + max(len(w.text), 1) - 1, len(cmap) - 1)]
                b0, b1 = min(b0, b1), max(b0, b1)
                words.append({
                    "text": text[b0:b1 + 1], "start": t + w.start, "end": t + w.end,
                    "src": bsrc[b0], "srcEnd": bsrc[b1] + 1, "p": not w.text[:1].isalnum(), "b": b0,
                })
            dur = len(syn.audio) / sr
            for pos, cue in marks:
                anchor = next((k for k in range(first, len(words))
                               if words[k]["b"] >= pos and not words[k]["p"]), None)
                at = words[anchor]["start"] - settings.click_lead if anchor is not None else t + dur
                cues.append(_cue(cue, max(at + cue.offset, 0.0), anchor))
            parts.append(syn.audio.astype(np.float32))
            t += dur
        else:
            for _pos, cue in marks:
                cues.append(_cue(cue, max(t + cue.offset, 0.0), None))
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
    return {"kind": cue.kind, "target": cue.target, "offset": cue.offset, "time": time, "word": anchor,
            "src": list(cue.span)}


# --- animation schedule -------------------------------------------------------------------

def effect_name(v: Optional[str], default: str = "fade") -> str:
    v = (v or "").strip().lower()
    return v if v in EFFECTS else default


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


def schedule(slide: Slide, cues: list[dict], slide_end: float) -> tuple[list[dict], list[dict]]:
    """Animation events per element, and camera focus ranges. Times relative to the slide."""
    clicks = [i for i, c in enumerate(cues) if c["kind"] == "click"]
    targets = {c["target"] for c in cues if c["target"]}
    out: list[dict] = []
    for el in slide.elements:
        if not (el.animated or (el.id and el.id in targets)):
            continue
        enter = effect_name(el.attr("data-enter"))
        exit_ = effect_name(el.attr("data-exit"))
        dur_attr = el.attr("data-duration")
        delay = _num(el.attr("data-delay"), 0.0, 0.0, 60.0)
        events: list[dict] = []

        def dur(effect: str) -> float:
            return _num(dur_attr, EFFECTS[effect], 0.0, 60.0) if dur_attr is not None else EFFECTS[effect]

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
                events.append({"type": kind, "effect": eff, "start": c["time"] + d, "duration": dur(eff),
                               "cue": i, "delay": d})
        out_step = _int(el.attr("data-out"))
        if out_step is not None and 1 <= out_step <= len(clicks):
            ci = clicks[out_step - 1]
            events.append({"type": "exit", "effect": exit_, "start": cues[ci]["time"], "duration": dur(exit_),
                           "cue": ci, "delay": 0.0})
        if not any(e["type"] == "enter" for e in events) and el.attr("data-enter") is not None \
                and step is None:
            events.append({"type": "enter", "effect": enter, "start": delay, "duration": dur(enter), "cue": None,
                           "delay": delay})
        if not events:
            continue
        events.sort(key=lambda e: e["start"])
        out.append({
            "key": el.key, "tag": el.tag, "id": el.id, "label": el.label or (el.id or el.tag), "step": step,
            "enter": enter, "exit": exit_, "events": events,
        })

    focus: list[dict] = []
    for i, c in enumerate(cues):
        if c["kind"] != "focus":
            continue
        el = slide.by_id(c["target"])
        if el is None:
            continue
        nxt = next((d for d in cues[i + 1:] if d["kind"] in ("focus", "unfocus")), None)
        end = nxt["time"] if nxt else slide_end
        focus.append({"key": el.key, "target": c["target"], "start": c["time"], "end": max(end, c["time"]),
                      "cue": i, "out": nxt is not None, "in": FOCUS_IN, "outDuration": FOCUS_OUT})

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
                      "color": (el.attr("data-mark-color") or "").strip() or None,
                      "start": c["time"], "end": max(end, c["time"]), "cue": i, "out": closed,
                      "in": MARKS[style], "outDuration": MARK_OUT})
    return out, focus, marks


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
    slides, audio = [], []
    t = 0.0
    W, H = lesson.size
    for k, slide in enumerate(lesson.slides):
        progress(k, len(lesson.slides))
        raw = lesson.narration_raw(slide)
        error = None
        try:
            narr = parse_narration(raw)
        except NarrationError as e:  # the check report shows it; the slide stays silent meanwhile
            narr, error = Narration(raw, []), str(e)
        voice = lesson.setting(slide, "voice", settings.voice)
        speed = _num(lesson.setting(slide, "speed", settings.speed), settings.speed, 0.5, 2.0)
        lead_in = _num(lesson.setting(slide, "lead-in", settings.lead_in), settings.lead_in, 0.0, 30.0)
        tail = _num(lesson.setting(slide, "tail", settings.tail), settings.tail, 0.0, 30.0)
        sa = narrate(narr, engine, voice, speed, lexicon, settings, lead_in, tail)
        elements, focus, marks = schedule(slide, sa.cues, sa.duration)
        shift(sa.words, t, ("start", "end"))
        shift(sa.cues, t, ("time",))
        shift(sa.pauses, t, ("start", "end"))
        shift(sa.passages, t, ("start", "end"))
        shift(marks, t, ("start", "end"))
        for el in elements:
            shift(el["events"], t, ("start",))
        shift(focus, t, ("start", "end"))
        slides.append({
            "index": slide.index, "number": slide.number, "title": slide.title or f"Slide {slide.number}",
            "start": round(t, 4), "duration": round(sa.duration, 4), "leadIn": lead_in, "tail": tail,
            "voice": voice, "speed": speed, "narration": raw, "hasNarration": slide.narration is not None, "error": error,
            "words": sa.words, "cues": sa.cues, "pauses": sa.pauses, "passages": sa.passages,
            "elements": elements, "focus": focus, "marks": marks,
            "transition": transition_of(lesson, slide, sa.duration),
        })
        audio.append(sa.audio)
        t += sa.duration
    progress(len(lesson.slides), len(lesson.slides))
    timeline = {
        "version": VERSION, "size": [W, H], "fps": settings.fps, "duration": round(t, 4),
        "clickLead": settings.click_lead, "title": lesson.title, "slides": slides,
    }
    return Narrated(timeline, audio, engine.sample_rate)


def shift(items: list[dict], dt: float, keys: tuple[str, ...]) -> None:
    for it in items:
        for k in keys:
            it[k] = round(it[k] + dt, 4)
