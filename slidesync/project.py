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
from dataclasses import asdict
from pathlib import Path
from typing import Optional

import numpy as np

from .lesson import Lesson, parse_lesson
from .timeline import VERSION, Narrated, Settings, build
from .tts import CachedEngine, Engine

STATE = ".slidesync"
PEAKS_PER_SECOND = 50


def read_lexicon(path: Path) -> dict[str, str]:
    """`word = /phonemes/` or `word = respelling`, one per line; # starts a comment."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        k, v = (p.strip() for p in line.split("=", 1))
        if k and v:
            out[k] = v
    return out


def write_lexicon(path: Path, entries: dict[str, str]) -> None:
    lines = ["# SlideSync pronunciations: word = /phonemes/ (Kokoro) or word = respelling"]
    lines += [f"{k} = {v}" for k, v in sorted(entries.items(), key=lambda kv: kv[0].lower())]
    atomic_write(path, "\n".join(lines) + "\n")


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


class Project:
    def __init__(self, folder: Path, html_name: str = "lesson.html", global_lexicon: Optional[Path] = None,
                 settings: Optional[Settings] = None):
        self.folder = Path(folder)
        self.html_name = html_name
        self.global_lexicon = global_lexicon
        self.settings = settings or Settings()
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

    def narrate(self, engine: Engine, progress=lambda done, total: None) -> dict:
        """Speak the lesson (cached per block) and write timeline.json, narration.wav and peaks.json."""
        with self.lock:
            source = self.source()
            cached = self.cached_timeline(engine)
            if cached:
                return cached
            lesson = self.lesson(source)
            ce = CachedEngine(engine, self.state / "tts")
            res: Narrated = build(lesson, ce, self.lexicon(), self.settings, progress)
            audio = np.concatenate(res.audio) if res.audio else np.zeros(0, np.float32)
            res.timeline["inputs"] = self.inputs_hash(source, engine)
            res.timeline["sampleRate"] = res.sample_rate
            res.timeline["synthesized"] = ce.misses
            write_wav(self.state / "narration.wav", audio, res.sample_rate)
            atomic_write(self.state / "peaks.json", json.dumps({"perSecond": PEAKS_PER_SECOND,
                                                                "peaks": peaks(audio, res.sample_rate)}))
            atomic_write(self.state / "timeline.json", json.dumps(res.timeline, ensure_ascii=False))
            return res.timeline

    def narration_wav(self) -> Path:
        return self.state / "narration.wav"
