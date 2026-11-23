"""Turn a slide's script into audio + exact click times, and schedule animation effects."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .script import Click, Pause, SlideScript, Text
from .tts import Engine, Word


@dataclass
class Timing:
    lead_in: float = 0.6  # silence before the narration starts on each slide
    tail: float = 1.0  # silence after the narration before the slide advances
    click_lead: float = 0.2  # start each animation this much before its word is spoken


@dataclass
class SlideAudio:
    number: int
    audio: np.ndarray
    sample_rate: int
    clicks: list[float]  # seconds from slide start
    words: list[Word] = field(default_factory=list)  # times from slide start

    @property
    def duration(self) -> float:
        return len(self.audio) / self.sample_rate


def narrate_slide(slide: SlideScript, engine: Engine, timing: Timing) -> SlideAudio:
    sr = engine.sample_rate
    parts: list[np.ndarray] = [np.zeros(int(round(timing.lead_in * sr)), np.float32)]
    t = timing.lead_in
    clicks: list[float] = []
    words: list[Word] = []

    block, marks = "", []  # text of the current block and char offsets of its [click]s

    def flush() -> None:
        nonlocal block, marks, t
        if block.strip():
            syn = engine.synthesize(block)
            for pos in marks:
                nxt = next((w for w in syn.words if w.char >= pos and w.text[0].isalnum()), None)
                at = nxt.start - timing.click_lead if nxt else len(syn.audio) / sr
                clicks.append(t + max(at, 0.0))
            words.extend(Word(w.text, w.ws, t + w.start, t + w.end, w.char) for w in syn.words)
            parts.append(syn.audio)
            t += len(syn.audio) / sr
        else:
            clicks.extend(t for _ in marks)
        block, marks = "", []

    for item in slide.items:
        if isinstance(item, Text):
            block += (" " if block and not block.endswith((" ", "\n")) else "") + item.text
        elif isinstance(item, Click):
            marks.append(len(block))
        elif isinstance(item, Pause):
            flush()
            parts.append(np.zeros(int(round(item.seconds * sr)), np.float32))
            t += item.seconds
    flush()
    parts.append(np.zeros(int(round(timing.tail * sr)), np.float32))

    # A click never fires before the previous one (click_lead could otherwise reorder them).
    for i in range(1, len(clicks)):
        clicks[i] = max(clicks[i], clicks[i - 1])
    return SlideAudio(slide.number, np.concatenate(parts), sr, [round(c, 3) for c in clicks], words)


# --- Animation scheduling -------------------------------------------------------------

ON_CLICK, WITH_PREVIOUS, AFTER_PREVIOUS = "click", "with", "after"


@dataclass
class Effect:
    trigger: str  # ON_CLICK | WITH_PREVIOUS | AFTER_PREVIOUS
    delay: float
    duration: float
    repeat: float = 1.0


def schedule(effects: list[Effect], click_times: list[float]) -> list[float]:
    """Absolute start time (seconds from slide start) of every effect in a main sequence.

    PowerPoint semantics: an On-Click effect starts a new step at its click time;
    With-Previous effects start with the current sub-group; After-Previous starts a new
    sub-group when everything in the previous sub-group has finished. Each effect's own
    delay is added on top. The result lets every effect be re-set to "With Previous"
    with an absolute delay, which keeps the deck's own choreography inside each step.
    """
    n_clicks = sum(e.trigger == ON_CLICK for e in effects)
    if n_clicks != len(click_times):
        raise ValueError(f"{n_clicks} On-Click steps but {len(click_times)} click times")
    starts: list[float] = []
    k = 0
    group_start = group_end = 0.0
    for e in effects:
        length = e.duration * (e.repeat if 0 < e.repeat < 1000 else 1)
        if e.trigger == ON_CLICK:
            group_start = click_times[k]
            k += 1
        elif e.trigger == AFTER_PREVIOUS:
            group_start = group_end
        start = group_start + e.delay
        group_end = max(group_end, start + length) if e.trigger == WITH_PREVIOUS else start + length
        starts.append(round(start, 3))
    return starts
