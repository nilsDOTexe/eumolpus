"""A lesson folder: lesson.html, its media, and SlideSync's state in `.slidesync/`.

    forklift-safety/
      lesson.html
      media/...
      lexicon.txt          optional project pronunciations
      .slidesync/          caches and state, never edited by hand
        tts/               synthesized blocks (re-used after edits)
        timeline.json      the timeline model (see timeline.py)
        narration.wav      the whole narration, for preview and render
        peaks.json         waveform for the timeline
        segments/          rendered slide segments (incremental render)
        history/           saved versions
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import wave
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .lesson import Lesson, parse_lesson
from .timeline import VERSION, Narrated, Settings, build
from .tts import CachedEngine, Engine, SpeechRate, Synthesis

STATE = ".slidesync"
PEAKS_PER_SECOND = 50


def read_lexicon(path: Path) -> dict[str, str]:
    """`word = /phonemes/` or `word = respelling`, one per line; # starts a comment.

    In the word, a backslash escapes "=", "#" and itself: `E\\=mc² = E equals m c squared`, `\\#1 = number one`.
    Any other backslash is an ordinary character.
    """
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("#"):
            continue
        entry = _split_entry(line)
        if entry and entry[0] and entry[1]:
            out[entry[0]] = entry[1]
    return out


def _split_entry(line: str) -> Optional[tuple[str, str]]:
    """Word and pronunciation of one line: split at the first "=" that is not escaped."""
    key: list[str] = []
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and line[i + 1:i + 2] in ("\\", "=", "#"):
            key.append(line[i + 1])
            i += 2
            continue
        if c == "=":
            return "".join(key).strip(), line[i + 1:].strip()
        key.append(c)
        i += 1
    return None


def write_lexicon(path: Path, entries: dict[str, str]) -> None:
    lines = ["# SlideSync pronunciations: word = /phonemes/ (Kokoro) or word = respelling"]
    lines += [f"{_esc(k)} = {v}" for k, v in sorted(entries.items(), key=lambda kv: kv[0].lower())]
    atomic_write(path, "\n".join(lines) + "\n")


def _esc(key: str) -> str:
    """The word as written in lexicon.txt: "=" always escaped, "#" at the start (else the line is a comment),
    and a backslash only where `_split_entry` would otherwise read it as an escape."""
    out = []
    for i, c in enumerate(key):
        nxt = key[i + 1:i + 2]
        if c == "=" or (c == "#" and i == 0) or (c == "\\" and nxt in ("\\", "=", "#")):
            out.append("\\")
        out.append(c)
    return "".join(out)


def atomic_write(path: Path, data, mode: str = "w") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    if isinstance(data, str):
        tmp.write_text(data, encoding="utf-8")
    else:
        tmp.write_bytes(data)
    tmp.replace(path)


def write_wav(path: Path, audio: np.ndarray, sr: int) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    tmp.replace(path)


def peaks(audio: np.ndarray, sr: int, per_second: int = PEAKS_PER_SECOND) -> list[int]:
    step = max(1, sr // per_second)
    n = len(audio) // step
    if n == 0:
        return []
    a = np.abs(audio[: n * step]).reshape(n, step).max(axis=1)
    top = max(float(a.max()), 1e-6)
    return [int(x) for x in np.round(a / top * 100)]


@dataclass
class NarrateStatus:
    """Progress of one narration: how many passages Kokoro has to speak, and roughly how long that takes.

    Passages already in the cache are not counted: they only have to be loaded, which takes no time.
    """

    total: int  # passages in the lesson
    passages: int  # passages to speak (changed or new)
    chars: int  # characters in them
    slides: list[int] = field(default_factory=list)  # slide numbers with something to speak
    spoken: int = 0
    chars_done: int = 0
    slide: Optional[int] = None  # slide being spoken now
    eta: Optional[float] = None  # seconds left; None while there is nothing to go by
    done: bool = False

    @property
    def fraction(self) -> float:
        return 1.0 if self.done or not self.chars else min(self.chars_done / self.chars, 1.0)

    @property
    def message(self) -> str:
        if self.done:
            return "Narration updated"
        if not self.passages:
            return "Nothing new to speak, updating the timeline"
        where = f" (slide {self.slide})" if self.slide else ""
        if self.passages == 1:
            return f"Speaking 1 changed passage{where}"
        new = "passage" if self.passages == self.total else "changed passage"
        return f"Speaking {new} {min(self.spoken + 1, self.passages)} of {self.passages}{where}"


Progress = Callable[[NarrateStatus], None]


class _Probe:
    """Engine stand-in for a dry run: notes every passage that is not cached yet, speaks nothing."""

    def __init__(self, ce: CachedEngine):
        self.ce = ce
        self.sample_rate, self.cache_id = ce.sample_rate, ce.cache_id
        self.slide = 0
        self.todo: dict[str, tuple[int, int]] = {}  # cache key -> (slide number, characters)
        self.total = 0

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        self.total += 1
        k = self.ce.key(text, voice, speed)
        if k not in self.todo and not self.ce.cached(text, voice, speed):
            self.todo[k] = (self.slide, len(text))
        return Synthesis(np.zeros(0, np.float32), [])


class _Tracked:
    """Engine wrapper that reports progress and measures Kokoro's speed for the passages in the plan."""

    def __init__(self, ce: CachedEngine, todo: dict[str, tuple[int, int]], status: NarrateStatus,
                 rate: SpeechRate, progress: Progress):
        self.ce, self.todo, self.status, self.rate, self.progress = ce, dict(todo), status, rate, progress
        self.sample_rate, self.cache_id = ce.sample_rate, ce.cache_id
        self.busy = 0.0  # seconds spent speaking in this run

    def eta(self) -> Optional[float]:
        st = self.status
        left = st.chars - st.chars_done
        if st.chars_done:  # this run's own speed, once there is one
            return left * self.busy / st.chars_done
        r = self.rate.seconds_per_char
        return left * r if r else None

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        k = self.ce.key(text, voice, speed)
        planned = self.todo.pop(k, None)
        if planned is None:
            return self.ce.synthesize(text, voice, speed)
        st = self.status
        st.slide, st.eta = planned[0], self.eta()
        self.progress(st)
        t0 = time.monotonic()
        s = self.ce.synthesize(text, voice, speed)
        dt = time.monotonic() - t0
        self.busy += dt
        self.rate.record(len(text), dt)
        st.spoken += 1
        st.chars_done += planned[1]
        st.eta = self.eta()
        self.progress(st)
        return s


class Project:
    def __init__(self, folder: Path, html_name: str = "lesson.html", global_lexicon: Optional[Path] = None,
                 settings: Optional[Settings] = None, speech_rate: Optional[SpeechRate] = None):
        self.folder = Path(folder)
        self.html_name = html_name
        self.global_lexicon = global_lexicon
        self.settings = settings or Settings()
        self.speech_rate = speech_rate or SpeechRate(self.folder / STATE / "speech-rate.json")
        self.lock = threading.RLock()

    @classmethod
    def for_file(cls, html: Path, **kw) -> "Project":
        html = Path(html).resolve()
        return cls(html.parent, html.name, **kw)

    # --- files ----------------------------------------------------------------------------
    @property
    def html(self) -> Path:
        return self.folder / self.html_name

    @property
    def state(self) -> Path:
        return self.folder / STATE

    def source(self) -> str:
        return self.html.read_text(encoding="utf-8-sig")

    def lesson(self, source: Optional[str] = None) -> Lesson:
        return parse_lesson(self.source() if source is None else source, self.html)

    def save_source(self, source: str) -> None:
        atomic_write(self.html, source)

    def lexicon(self) -> dict[str, str]:
        lex = read_lexicon(self.global_lexicon) if self.global_lexicon else {}
        lex.update(read_lexicon(self.folder / "lexicon.txt"))
        return lex

    # --- narration ----------------------------------------------------------------------------
    def inputs_hash(self, source: str, engine: Engine) -> str:
        h = hashlib.sha256()
        for part in (str(VERSION), engine.cache_id, json.dumps(asdict(self.settings), sort_keys=True),
                     json.dumps(self.lexicon(), sort_keys=True), source):
            h.update(part.encode("utf-8"))
            h.update(b"\0")
        return h.hexdigest()[:32]

    def cached_timeline(self, engine: Engine) -> Optional[dict]:
        p = self.state / "timeline.json"
        if not p.is_file() or not (self.state / "narration.wav").is_file():
            return None
        try:
            tl = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            return None
        return tl if tl.get("inputs") == self.inputs_hash(self.source(), engine) else None

    def narrate(self, engine: Engine, progress: Progress = lambda status: None) -> dict:
        """Speak the lesson (cached per passage) and write timeline.json, narration.wav and peaks.json.

        A dry run first finds the passages that are not cached, so `progress` can say exactly what
        Kokoro has to speak and how long that should take.
        """
        with self.lock:
            source = self.source()
            cached = self.cached_timeline(engine)
            if cached:
                return cached
            lesson = self.lesson(source)
            lexicon = self.lexicon()
            ce = CachedEngine(engine, self.state / "tts")
            probe = _Probe(ce)
            build(lesson, probe, lexicon, self.settings, lambda d, n: setattr(probe, "slide", d + 1))
            status = NarrateStatus(total=probe.total, passages=len(probe.todo),
                                   chars=sum(c for _s, c in probe.todo.values()),
                                   slides=sorted({s for s, _c in probe.todo.values()}))
            tracked = _Tracked(ce, probe.todo, status, self.speech_rate, progress)
            status.eta = tracked.eta()
            progress(status)
            res: Narrated = build(lesson, tracked, lexicon, self.settings)
            audio = np.concatenate(res.audio) if res.audio else np.zeros(0, np.float32)
            res.timeline["inputs"] = self.inputs_hash(source, engine)
            res.timeline["sampleRate"] = res.sample_rate
            res.timeline["synthesized"] = ce.misses
            write_wav(self.state / "narration.wav", audio, res.sample_rate)
            atomic_write(self.state / "peaks.json", json.dumps({"perSecond": PEAKS_PER_SECOND,
                                                                "peaks": peaks(audio, res.sample_rate)}))
            atomic_write(self.state / "timeline.json", json.dumps(res.timeline, ensure_ascii=False))
            status.done, status.eta = True, 0.0
            progress(status)
            return res.timeline

    def narration_wav(self) -> Path:
        return self.state / "narration.wav"
