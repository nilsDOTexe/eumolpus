"""SubRip (.srt) and WebVTT (.vtt) subtitles from the timeline's word timestamps.

By default subtitles show what is written in the narration ("1/3", "x²"); `form="spoken"` shows
what the voice says instead ("one third", "x squared"), with the same cues and timing. Spacing comes
from the narration itself (each word's `sp`: was there a space before it), so "Lee & friends",
"π ≈ 3.14" and "(really!)" look as written. In WebVTT every cue names its speaker (`<v Michael>`)
when the lesson uses more than one voice.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

from . import normalize

MAX_CHARS = 84  # roughly two lines of subtitle text
MAX_SECONDS = 7.0  # a cue longer than this is split at a word
MIN_SECONDS = 0.8  # a cue stays this long if the next one leaves room
PAUSE_SPLIT = 0.6  # a silence this long ends a cue ...
PAUSE_MERGE = 1.5  # ... but a sentence split by a shorter one is joined again if it fits
SENTENCE_END = (".", "!", "?", "…")
OPENERS = set("([{“‘«\"'")
CLOSERS = set(")]}”’»\"'.,;:!?…%")
FORMS = ("written", "spoken")


@dataclass
class _Cue:
    start: float
    end: float
    words: list
    voice: str
    slide: int
    gap_split: bool = False  # ended by a silence inside a sentence ([pause], [speed])

    @property
    def text(self) -> str:
        return _unmark(_join(self.words))


def _has_word(w: dict) -> bool:
    """A spoken word (also "≈" or "1/3"), not punctuation."""
    if "p" in w:
        return not w["p"] or any(c.isalnum() for c in w["text"])
    return any(c.isalnum() for c in w["text"])


def _ends_sentence(w: dict) -> bool:
    t = w["text"].rstrip(")]}”’»\"'")
    return not _has_word(w) and t.endswith(SENTENCE_END)


def _voices(s: dict) -> list[str]:
    """The voice of every word of a slide (passages are [voice] … [/voice])."""
    out = [s.get("voice") or ""] * len(s["words"])
    for p in s.get("passages") or []:
        first, last = (p.get("words") or [None, None])[:2]
        if first is None:
            continue
        last = len(out) - 1 if last is None else last
        for k in range(max(first, 0), min(last + 1, len(out))):
            out[k] = p["voice"]
    return out


def _cues(timeline: dict) -> list[_Cue]:
    out: list[_Cue] = []
    for si, s in enumerate(timeline["slides"]):
        words = s["words"]
        voices = _voices(s)
        cur: list[dict] = []
        state = {"voice": "", "ended": False}

        def emit(gap_split: bool = False) -> None:
            if any(_has_word(x) for x in cur):
                out.append(_Cue(cur[0]["start"], cur[-1]["end"], list(cur), state["voice"], si, gap_split))
            cur.clear()
            state["ended"] = False

        for i, w in enumerate(words):
            if not _has_word(w):
                if not cur:
                    # Punctuation that starts a cue (after a [pause]: ") ." or ". In 2024") joins the previous
                    # cue of this slide, unless that sentence is already complete.
                    prev = out[-1] if out and out[-1].slide == si else None
                    if prev is not None and not _ends_sentence(prev.words[-1]) and not w["text"][:1] in OPENERS:
                        prev.words.append(w)
                        prev.end = max(prev.end, w["end"])
                        continue
                    if w["text"][:1] not in OPENERS:
                        continue  # nothing to show it with
                if cur and cur[-1]["text"] in SENTENCE_END and w["text"] in {".", ",", ";", ":"}:
                    continue  # "right? [pause] [hide s]. In": the stray period is not shown
                cur.append(w)
                state["ended"] = state["ended"] or _ends_sentence(w)
                continue
            if cur and state["ended"]:
                emit()
            if cur and voices[i] != state["voice"]:
                emit()
            starts = w.get("sp", True)  # w starts a written token ("2008" in "1989–2008" does not)
            if cur and (len(_join(cur + [w])) > MAX_CHARS or starts and w["end"] - cur[0]["start"] > MAX_SECONDS):
                # Too long: prefer to break after a comma, unless it is right at the start of the cue; never
                # inside a written token.
                nxt = cur[1:] + [w]
                cut = max((j for j, x in enumerate(cur) if x["text"] in {",", ";", ":", "—"} and j >= len(cur) // 3
                           and nxt[j].get("sp", True)), default=None)
                if cut is None and not starts:
                    cut = max((j - 1 for j in range(1, len(cur)) if cur[j].get("sp", True)), default=None)
                rest = cur[cut + 1:] if cut is not None else []
                del cur[len(cur) - len(rest):]
                emit()
                cur.extend(rest)
            if cur and w["start"] - cur[-1]["end"] > PAUSE_SPLIT:  # a pause splits a cue
                emit(gap_split=True)
            if not cur:
                state["voice"] = voices[i]
            cur.append(w)
        emit()

    # Join what a pause or speed change split inside a sentence ("But" … "why does that work"), if it fits.
    merged: list[_Cue] = []
    for c in out:
        p = merged[-1] if merged else None
        if p is not None and p.gap_split and p.slide == c.slide and p.voice == c.voice \
                and c.start - p.end < PAUSE_MERGE and c.end - p.start <= MAX_SECONDS \
                and len(_join(p.words + c.words)) <= MAX_CHARS:
            p.words += c.words
            p.end, p.gap_split = c.end, c.gap_split
            continue
        merged.append(c)
    # A cue that the next one follows within 0.3 s would only flash: it joins the next one.
    out = []
    for c in merged:
        p = out[-1] if out else None
        if p is not None and c.start - p.start < 0.3 and p.voice == c.voice:
            p.words += c.words
            p.end = max(p.end, c.end)
            continue
        out.append(c)
    # Every cue stays at least MIN_SECONDS if there is room, and never overlaps the next one.
    for i, c in enumerate(out):
        c.end = max(c.end, c.start + MIN_SECONDS)
        if i + 1 < len(out):
            c.end = min(c.end, out[i + 1].start - 0.01)
        c.end = max(c.end, c.start + 0.01)
    return out


def _unmark(text: str) -> str:
    """`[Kokoro](/kˈOkəɹO/)` shows as "Kokoro": the phonemes are for the voice only."""
    return normalize.PRONOUNCED_RE.sub(lambda m: m.group(0)[1:m.group(0).index("](")], text)


def spoken(text: str, decimal: str = ".") -> str:
    """A cue as the voice says it: the math/symbol rules of normalize.py ("1/3" -> "one third"), without
    Kokoro's phoneme markup. Lexicon entries are not applied: they change how a word sounds, not the word."""
    return " ".join(_unmark(normalize.spoken(text, decimal=decimal)).split())


def _text(c: _Cue, form: str, timeline: dict) -> str:
    if form not in FORMS:
        raise ValueError(f"subtitles must be one of {', '.join(FORMS)}")
    text = c.text
    if form != "spoken" or not text:
        return text
    slides = timeline.get("slides", [])
    return spoken(text, slides[c.slide].get("decimal", ".") if 0 <= c.slide < len(slides) else ".")


def cues(timeline: dict, form: str = "written") -> list[tuple[float, float, str]]:
    """(start, end, text) per cue. The cues and their times are found on the written text, so both forms
    have exactly the same timing."""
    return [(c.start, c.end, _text(c, form, timeline)) for c in _cues(timeline) if c.text]


def _space(prev: dict, w: dict) -> bool:
    if "sp" in w:  # from the narration's own whitespace
        return bool(w["sp"])
    # Older timelines: words get a space, punctuation sticks to the left, nothing follows an opening bracket.
    if prev["text"][-1:] in OPENERS - {'"', "'"}:
        return False
    return _has_word(w) or w["text"][:1] in OPENERS


def _join(words: list[dict]) -> str:
    text = ""
    for i, w in enumerate(words):
        t = " ".join(w["text"].split())
        if text and i and _space(words[i - 1], w):
            text += " "
        text += t
    return text.strip()


def _ts(t: float, sep: str) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def to_srt(timeline: dict, form: str = "written") -> str:
    return "\n".join(f"{i}\n{_ts(a, ',')} --> {_ts(b, ',')}\n{_wrap(text)}\n"
                     for i, (a, b, text) in enumerate(cues(timeline, form), 1))


def speaker(voice: str) -> str:
    """Display name of a Kokoro voice: "am_michael" -> "Michael"."""
    from .models import VOICES

    name = VOICES.get(voice, "").split(" · ")[0].strip()
    return name or voice.partition("_")[2].capitalize() or voice


def to_vtt(timeline: dict, form: str = "written") -> str:
    cs = [c for c in _cues(timeline) if c.text]
    named = len({c.voice for c in cs}) > 1

    def body(c: _Cue) -> str:
        text = html.escape(_wrap(_text(c, form, timeline)), quote=False)
        return f"<v {html.escape(speaker(c.voice), quote=False)}>{text}" if named else text

    return "WEBVTT\n\n" + "\n".join(f"{_ts(c.start, '.')} --> {_ts(c.end, '.')}\n{body(c)}\n" for c in cs)


def _wrap(text: str) -> str:
    """Two lines, broken at the space nearest the middle that is not next to a quote or bracket."""
    if len(text) <= MAX_CHARS // 2:
        return text
    mid = len(text) // 2
    ok = [i for i, c in enumerate(text) if c == " " and 0 < i < len(text) - 1
          and text[i + 1] not in CLOSERS and text[i - 1] not in OPENERS]
    cut = min(ok, key=lambda i: abs(i - mid), default=-1)
    return text if cut < 0 else text[:cut] + "\n" + text[cut + 1:]
