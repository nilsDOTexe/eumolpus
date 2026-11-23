"""SubRip (.srt) subtitles built from the TTS word timestamps."""

from __future__ import annotations

from .tts import Word

MAX_CHARS = 84  # roughly two lines of subtitle text


def cues(words: list[Word], offset: float = 0.0) -> list[tuple[float, float, str]]:
    out: list[tuple[float, float, str]] = []
    cur: list[Word] = []

    def emit() -> None:
        if cur:
            text = "".join(w.text + w.ws for w in cur).strip()
            out.append((offset + cur[0].start, offset + cur[-1].end, text))
            cur.clear()

    for w in words:
        if cur and w.text[0].isalnum() and len("".join(x.text + x.ws for x in cur) + w.text) > MAX_CHARS:
            emit()
        cur.append(w)
        if w.text in {".", "!", "?", "…"}:
            emit()
    emit()
    return out


def _ts(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def to_srt(all_cues: list[tuple[float, float, str]]) -> str:
    blocks = []
    for i, (a, b, text) in enumerate(all_cues, 1):
        blocks.append(f"{i}\n{_ts(a)} --> {_ts(max(b, a + 0.5))}\n{_wrap(text)}\n")
    return "\n".join(blocks)


def _wrap(text: str) -> str:
    if len(text) <= MAX_CHARS // 2:
        return text
    mid = len(text) // 2
    cut = min((i for i, c in enumerate(text) if c == " "), key=lambda i: abs(i - mid), default=-1)
    return text if cut < 0 else text[:cut] + "\n" + text[cut + 1 :]
