"""SubRip (.srt) and WebVTT (.vtt) subtitles from the timeline's word timestamps."""

from __future__ import annotations

MAX_CHARS = 84  # roughly two lines of subtitle text


def cues(timeline: dict) -> list[tuple[float, float, str]]:
    out: list[tuple[float, float, str]] = []
    for s in timeline["slides"]:
        cur: list[dict] = []

        def emit() -> None:
            if cur:
                text = _join(cur)
                if text:
                    out.append((cur[0]["start"], cur[-1]["end"], text))
                cur.clear()

        for w in s["words"]:
            if cur and not w["p"] and len(_join(cur + [w])) > MAX_CHARS:
                # Prefer to break after a comma, unless it is right at the start of the cue.
                cut = max((j for j, x in enumerate(cur) if x["text"] in {",", ";", ":", "—"} and j >= len(cur) // 3),
                          default=None)
                rest = cur[cut + 1:] if cut is not None else []
                del cur[len(cur) - len(rest):]
                emit()
                cur.extend(rest)
            if cur and w["start"] - cur[-1]["end"] > 0.6 and not w["p"]:  # a pause splits a cue
                emit()
            cur.append(w)
            if w["text"] in {".", "!", "?", "…"}:
                emit()
        emit()
    # A cue never overlaps the next one.
    fixed = []
    for i, (a, b, text) in enumerate(out):
        b = max(b, a + 0.8)
        if i + 1 < len(out):
            b = min(b, out[i + 1][0] - 0.01)
        fixed.append((a, max(b, a + 0.2), text))
    return fixed


def _join(words: list[dict]) -> str:
    text = ""
    for w in words:
        t = " ".join(w["text"].split())
        if text and not w["p"]:
            text += " "
        elif text and w["p"] and t in ("(", "“", '"') :
            text += " "
        text += t
    return text.strip()


def _ts(t: float, sep: str) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def to_srt(timeline: dict) -> str:
    return "\n".join(f"{i}\n{_ts(a, ',')} --> {_ts(b, ',')}\n{_wrap(text)}\n"
                     for i, (a, b, text) in enumerate(cues(timeline), 1))


def to_vtt(timeline: dict) -> str:
    body = "\n".join(f"{_ts(a, '.')} --> {_ts(b, '.')}\n{_wrap(text)}\n" for a, b, text in cues(timeline))
    return "WEBVTT\n\n" + body


def _wrap(text: str) -> str:
    if len(text) <= MAX_CHARS // 2:
        return text
    mid = len(text) // 2
    cut = min((i for i, c in enumerate(text) if c == " "), key=lambda i: abs(i - mid), default=-1)
    return text if cut < 0 else text[:cut] + "\n" + text[cut + 1:]
