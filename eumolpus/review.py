"""Director's review of a lesson: a storyboard (what the viewer sees, and when) and tips on pacing and motion.

The checker (check.py) says whether a lesson is *valid*. This module says whether it will make a *good video*:
stretches where nothing on screen changes, steps that come too fast, animations still running when the next
step starts, slides that are busy, static or too long, a lesson made only of bullet lists. Tips are advice,
never errors.

It works on a timeline: the real one after narration, or `estimate(lesson)`, which times the narration like
Kokoro would without a voice (tts.EstimateEngine, within about 10 %). The Copilot skill runs it on the
estimate, so the agent can see the rhythm of a lesson before anyone narrates it.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from .check import Issue
from .lesson import Lesson
from .narration import format_cue

DEAD_AIR = 12.0  # seconds of narration without any change on screen
EMPTY_START = 7.0  # a slide with steps shows only what's there at the start for this long
CROWDED = 1.0  # two [click]s closer than this (seconds)
BUSY_EFFECTS = 3  # more kinds of entrance on one slide than this
MAX_STEPS = 6
MAX_MARKS = 3
MAX_EMPHASIS = 2
LONG_FOCUS = 15.0
LONG_SLIDE = 75.0
MAX_WORDS = 150
STATIC_WORDS = 25
TYPE_CHARS = 60
WORDS_WORDS = 30
# Effects that are one kind of motion in different directions (for "busy").
FAMILIES = {"wipe": "wipe", "slide": "slide", "grow": "grow", "blur": "blur", "words": "words"}


def family(effect: str) -> str:
    return FAMILIES.get(effect.split("-")[0], effect)


def estimate(lesson: Lesson) -> dict:
    """The lesson's timeline with Kokoro-like timing, without a voice (needs numpy)."""
    from .timeline import build
    from .tts import EstimateEngine

    return build(lesson, EstimateEngine()).timeline


# --- what happens on a slide --------------------------------------------------------------------

def _said(s: dict) -> List[dict]:
    return [w for w in s["words"] if not w.get("p")]


def _speech(s: dict):
    said = _said(s)
    if not said:
        return None, None
    return said[0]["start"] - s["start"], said[-1]["end"] - s["start"]


def _quote(s: dict, word: Optional[int], n: int = 6) -> str:
    """The narration as written from word `word` on (up to n words or the end of the sentence), without cues."""
    if word is None:
        return ""
    said = [w for w in s["words"][word:] if not w.get("p")]
    if not said:
        return ""
    last = said[min(n, len(said)) - 1]
    raw = s.get("narration") or ""
    text = raw[said[0]["src"]:last["srcEnd"]] if raw else " ".join(w["text"] for w in said[:n])
    text = re.sub(r"\[[^\]]*\](?!\()", " ", text)  # cues, not [word](/phonemes/)
    text = re.sub(r"\s+", " ", text).strip()
    m = re.search(r"[.!?](\s|$)", text)
    if m:
        return "«" + text[:m.start() + 1] + "»"
    return "«" + text + ("…»" if len(said) > n else "»")


def _quote_at(s: dict, t: float, n: int = 6) -> str:
    """The narration from slide time t on."""
    for i, w in enumerate(s["words"]):
        if not w.get("p") and w["start"] - s["start"] >= t - 0.05:
            return _quote(s, i, n)
    return ""


def _activity(s: dict) -> List[tuple]:
    """(start, end) of every change on screen, slide-relative."""
    t0 = s["start"]
    out = []
    for el in s["elements"]:
        for ev in el["events"]:
            a = ev["start"] - t0
            out.append((a, a + max(ev.get("span", ev["duration"]), 0.3)))
    for m in s.get("marks", []):
        out.append((m["start"] - t0, m["start"] - t0 + m["in"]))
        if m.get("out"):
            out.append((m["end"] - t0, m["end"] - t0 + m["outDuration"]))
    for f in s.get("focus", []):
        out.append((f["start"] - t0, f["start"] - t0 + f["in"]))
        if f.get("out"):
            out.append((f["end"] - t0, f["end"] - t0 + f["outDuration"]))
    for e in s.get("emphasis", []) + s.get("actions", []):
        out.append((e["start"] - t0, e["start"] - t0 + max(e["duration"], 0.3)))
    if s.get("transition"):
        out.append((0.0, s["transition"]["duration"]))
    return sorted(out)


def _longest_gap(s: dict):
    """The longest stretch of narration with nothing changing on screen: (start, length), slide-relative."""
    a, b = _speech(s)
    if a is None:
        return None
    best = (a, 0.0)
    covered = a
    for x, y in _activity(s):
        if x > covered and min(x, b) - covered > best[1]:
            best = (covered, min(x, b) - covered)
        covered = max(covered, y)
        if covered >= b:
            break
    if b - covered > best[1]:
        best = (covered, b - covered)
    return best


def _cue_name(c: dict, step: Optional[int] = None) -> str:
    if c["kind"] == "click":
        return f"[click {step}]" if step else "[click]"
    try:
        return format_cue(c["kind"], c.get("target"), 0.0, c.get("to"), c.get("opts"))
    except Exception:  # an option this copy can't format: the short form
        return "[" + " ".join(x for x in (c["kind"], c.get("target")) if x) + "]"


def _labels(lesson: Optional[Lesson]) -> Dict[int, str]:
    """A name for every element: its text, or for an element without text of its own (a bar, an icon, a line)
    its id or tag and class, so it isn't named after the text that follows it."""
    out: Dict[int, str] = {}
    for sl in (lesson.slides if lesson else []):
        for el in sl.elements:
            if el.text.strip() and el.tag not in ("svg", "g"):
                out[el.key] = el.label or el.text.strip()[:40]
            elif el.id:
                out[el.key] = "#" + el.id
            else:
                cls = (el.attr("class") or "").split()
                aria = el.attr("aria-label")
                out[el.key] = f"<{el.tag}{'.' + cls[0] if cls else ''}>" + (f" {aria}" if aria else "")
    return out


def _what(s: dict, cue: Optional[int], start: Optional[float] = None, labels: Optional[Dict[int, str]] = None) -> List[str]:
    """What the viewer sees at a cue (or, with cue None, at the slide start)."""
    labels = labels or {}

    def name(key, target) -> str:
        return f"#{target}" if target else labels.get(key, "element")

    out = []
    ev_rows = []
    for el in s["elements"]:
        for ev in el["events"]:
            if ev["cue"] != cue:
                continue
            if cue is None and start is not None and abs(ev["start"] - s["start"] - start) > 1e-6:
                continue
            arrow = "▸" if ev["type"] == "enter" else "◂"
            how = ev["effect"] + (" staggered" if "span" in ev else "")
            secs = ev.get("span", ev["duration"])
            extras = []
            if ev.get("after"):
                extras.append(f"after #{ev['after']}")
            if ev.get("delay"):
                extras.append(f"+{ev['delay']:.2g} s")
            extra = (", " + ", ".join(extras)) if extras else ""
            ev_rows.append((ev["start"], f"{arrow} {_q(labels.get(el['key'], el['label']))} ({how} {secs:.1f} s{extra})"))
    ev_rows.sort(key=lambda r: r[0])
    out.extend(text for _, text in ev_rows)
    for m in s.get("marks", []):
        if m["cue"] == cue:
            out.append(f"mark {m['style']} on {name(m['key'], m['target'])}")
    for f in s.get("focus", []):
        if f["cue"] == cue:
            kind = "pan to" if not f["dim"] else "focus on"
            out.append(f"camera {kind} {name(f['key'], f['target'])} ({f['end'] - f['start']:.1f} s)")
    for e in s.get("emphasis", []):
        if e["cue"] != cue:
            continue
        own = cue is None or s["cues"][cue]["kind"] not in ("pulse", "shake", "flash")  # data-emphasis
        if cue is None and start is not None and abs(e["start"] - s["start"] - start) > 2:
            continue
        out.append(f"{'then ' if own else ''}{e['kind']} {name(e['key'], e['target'])}")
    for a in s.get("actions", []):
        if a["cue"] == cue and cue is not None:
            where = f" along #{a['to']}" if a.get("to") and a["kind"] == "travel" else \
                f" to #{a['to']}" if a.get("to") else f" by {a['dx']:g},{a['dy']:g}" if "dx" in a else \
                f" {a['angle']:g}°" if "angle" in a else f" ×{a['factor']:g}" if "factor" in a else ""
            out.append(f"{a['kind']} {name(a['key'], a['target'])}{where} ({a['duration']:.1f} s)")
    return out


def _q(label: str) -> str:
    return label if label.startswith(("#", "<")) else f"\"{label}\""


def storyboard(timeline: dict, lesson: Optional[Lesson] = None) -> List[str]:
    """One block per slide: every moment something changes, with the words being spoken."""
    labels = _labels(lesson)
    lines = []
    for s in timeline["slides"]:
        said = _said(s)
        head = f"Slide {s['number']} · {s['title'][:50]} · {s['duration']:.1f} s · {len(said)} words"
        if s.get("transition"):
            head += f" · transition {s['transition']['effect']} {s['transition']['duration']:.1f} s"
        lines.append(head)
        rows = []
        starts = sorted({round(ev["start"] - s["start"], 3) for el in s["elements"] for ev in el["events"]
                         if ev["cue"] is None})
        for t in starts:
            rows.append((t, f"{t:5.1f}  (slide start) " + "; ".join(_what(s, None, t, labels))))
        step = 0
        for i, c in enumerate(s["cues"]):
            if c["kind"] == "click":
                step += 1
            what = _what(s, i, labels=labels)
            t = c["time"] - s["start"]
            label = _cue_name(c, step if c["kind"] == "click" else None)
            text = f"{t:5.1f}  {label} " + ("; ".join(what) if what else "-")
            q = _quote(s, c.get("word"))
            rows.append((t, text + (f"   {q}" if q else "")))
        for p in s["pauses"]:
            t = p["start"] - s["start"]
            rows.append((t, f"{t:5.1f}  [pause {p['seconds']:g}]"))
        a, b = _speech(s)
        if b is not None:
            rows.append((b, f"{b:5.1f}  voice ends"))
        rows.sort(key=lambda r: r[0])
        lines += ["  " + r[1] for r in rows]
        gap = _longest_gap(s)
        if gap and gap[1] >= DEAD_AIR:
            lines.append(f"  !! {gap[1]:.0f} s with nothing changing on screen from {gap[0]:.1f} s")
        lines.append("")
    return lines


# --- tips -----------------------------------------------------------------------------------

def review(lesson: Lesson, timeline: dict) -> List[Issue]:
    tips: List[Issue] = []

    def tip(msg: str, slide: Optional[int] = None) -> None:
        tips.append(Issue("tip", msg, slide))

    by_key: Dict[int, object] = {el.key: el for sl in lesson.slides for el in sl.elements}
    labels = _labels(lesson)

    def lab(el: dict) -> str:
        return _q(labels.get(el["key"], el["label"]))
    slides = timeline["slides"]
    n_slides = len(slides)
    for s in slides:
        n = s["number"]
        t0 = s["start"]
        said = _said(s)
        a, b = _speech(s)
        clicks = [c for c in s["cues"] if c["kind"] == "click"]
        events = [ev for el in s["elements"] for ev in el["events"]]
        moving = events or s.get("marks") or s.get("focus") or s.get("emphasis") or s.get("actions")

        if s["index"] == 0 and not events:
            tip("The title slide doesn't move: give the title an entrance (data-enter=\"blur-up\" or \"slide-up\") and "
                "the line under it a small data-delay.", n)
        elif not moving and len(said) >= STATIC_WORDS and s["index"] not in (0, n_slides - 1):
            tip(f"Nothing moves on this slide for {s['duration']:.0f} s. Reveal its parts on [click]s as the voice "
                "names them, or point at them with [mark].", n)

        gap = _longest_gap(s)
        if gap and gap[1] >= DEAD_AIR and moving:
            q = _quote_at(s, gap[0])
            tip(f"{gap[1]:.0f} s with nothing changing on screen" + (f", from {q}" if q else "") +
                ". Reveal the next point there, or [mark] / [focus] what the voice is talking about.", n)
        if clicks and a is not None and s["index"] > 0:
            first = s["cues"][0]["time"] - t0  # the first change the narration triggers
            if first - a >= EMPTY_START and not (gap and gap[1] >= DEAD_AIR and gap[0] <= a + 0.5):
                tip(f"The first change comes {first - a:.0f} s after the voice starts; until then only the slide's "
                    "opening is visible. Shorten the intro sentence or bring the first point in earlier.", n)

        for i in range(1, len(clicks)):
            d = clicks[i]["time"] - clicks[i - 1]["time"]
            if d < CROWDED:
                tip(f"Steps {i} and {i + 1} appear {d:.1f} s apart: too fast to take in. Say a little more between "
                    "them, or bring them in together with data-stagger on their parent.", n)
                break

        for el in s["elements"]:
            for ev in el["events"]:
                if ev["type"] != "enter" or ev["cue"] is None:
                    continue
                c = s["cues"][ev["cue"]]
                if c["kind"] != "click":
                    continue
                nxt = next((d for d in clicks if d["time"] > c["time"] + 1e-6), None)
                end = ev["start"] + ev.get("span", ev["duration"])
                delayed_or_chained = bool(ev.get("after")) or (ev["start"] - c["time"] > 0.05)
                if nxt and (ev.get("span", ev["duration"]) >= 1.0 or delayed_or_chained) and nxt["time"] < end - 0.3:
                    tip(f"{lab(el)} is still animating ({ev['effect']}, ends {end - c['time']:.1f} s after its step) when the "
                        f"next step starts {nxt['time'] - c['time']:.1f} s later. Shorten it with data-duration/data-delay or "
                        "say more before the next [click].", n)

        kinds = sorted({family(ev["effect"]) for ev in events
                        if ev["type"] == "enter" and ev["effect"] not in ("appear", "fade")})
        if len(kinds) > BUSY_EFFECTS:
            tip(f"{len(kinds)} kinds of motion besides fade on one slide ({', '.join(kinds)}): it looks busy. Use one "
                "kind for the content and at most one accent.", n)

        if len(clicks) > MAX_STEPS:
            tip(f"{len(clicks)} steps on one slide: split it, or group points (data-stagger) so the slide has at most "
                f"{MAX_STEPS} steps.", n)
        if s["duration"] > LONG_SLIDE or len(said) > MAX_WORDS:
            tip(f"Long slide ({s['duration']:.0f} s, {len(said)} words): viewers lose the thread. Split it into two "
                "slides.", n)
        if len(s.get("marks", [])) > MAX_MARKS:
            tip(f"{len(s['marks'])} marks on one slide: keep [mark] for the two or three things the voice points "
                "back to.", n)
        if len([e for e in s.get("emphasis", []) if e.get("cue") is not None]) > MAX_EMPHASIS:
            tip("More than two [pulse]/[shake]/[flash] on one slide: emphasis only works when it is rare.", n)
        for f in s.get("focus", []):
            if f["dim"] and f["end"] - f["start"] > LONG_FOCUS:
                tip(f"The camera stays on #{f['target']} for {f['end'] - f['start']:.0f} s. Add [unfocus] when the "
                    "voice moves on.", n)

        for el in s["elements"]:
            src = by_key.get(el["key"])
            text = getattr(src, "text", "") or ""
            for ev in el["events"]:
                if ev["type"] != "enter":
                    continue
                if ev["effect"] == "type" and len(text) > TYPE_CHARS:
                    tip(f"{lab(el)} types {len(text)} characters: type is for one short line. Use words, "
                        "fade or slide-up for longer text.", n)
                if ev["effect"] in ("words", "words-highlight") and len(text.split()) > WORDS_WORDS:
                    tip(f"{lab(el)} reveals {len(text.split())} words one by one: keep words for one key "
                        "sentence.", n)
                if b is not None and ev["start"] - t0 > b + 0.4:
                    tip(f"{lab(el)} appears {ev['start'] - t0 - b:.1f} s after the voice has finished. Move its "
                        "cue before the last words.", n)

    # The lesson as a whole.
    kinds = sorted({s["transition"]["effect"] for s in slides if s.get("transition")})
    if n_slides >= 3 and not kinds:
        tip("No slide transitions: set one calm transition for the lesson, <html data-transition=\"fade\">, and "
            "data-transition=\"dip\" on slides that start a chapter.")
    elif len(kinds) > 3:
        tip(f"{len(kinds)} different slide transitions ({', '.join(kinds)}): use one for the lesson, dip for new "
            "chapters, and push only for slides that belong together.")
    content = [sl for sl in lesson.slides if 0 < sl.index < len(lesson.slides) - 1]
    if len(content) >= 4:
        lists = [sl for sl in content if _is_list(sl)]
        if len(lists) >= 0.6 * len(content):
            tip(f"{len(lists)} of {len(content)} content slides are bullet lists. Turn some into cards, a diagram, a "
                "big number, a chart or a comparison (DIRECTION.md, \"Content to treatment\").")
    if n_slides >= 5:
        cam = [s for s in slides if s.get("focus")]
        if len(cam) > n_slides / 2:
            tip(f"The camera moves on {len(cam)} of {n_slides} slides: keep [focus]/[pan] for the few details "
                "worth a close-up.")
    if n_slides >= 6 and not any(s.get("marks") or s.get("focus") or
                                 [e for e in s.get("emphasis", []) if e.get("cue") is not None] for s in slides):
        tip("The lesson never points at anything already on screen. When the voice refers back to something "
            "(\"this number\", \"the second rule\"), add [mark id] there.")
    return tips


def _is_list(slide) -> bool:
    """A slide whose stepped content is a bullet list: list items on [click]s, or a staggered list."""
    items = [el for el in slide.elements if el.tag == "li" and el.attr("data-step")]
    return len(items) >= 2 or any(el.tag in ("ul", "ol") and el.attr("data-stagger") for el in slide.elements)
