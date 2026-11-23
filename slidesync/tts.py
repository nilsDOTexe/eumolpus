"""Text-to-speech engines. Every engine returns audio plus per-word timestamps."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import numpy as np


@dataclass
class Word:
    text: str
    ws: str  # whitespace that follows the token in the source text
    start: float  # seconds from the start of the synthesized audio
    end: float
    char: int  # offset of the token in the input text


@dataclass
class Synthesis:
    audio: np.ndarray  # float32 mono
    words: list[Word]


class Engine(Protocol):
    sample_rate: int
    cache_id: str

    def synthesize(self, text: str) -> Synthesis: ...


class KokoroRuntime:
    """Loads the Kokoro model once (from local files when cached) and shares it across voices."""

    def __init__(self, device: str | None = None):
        self.device = device
        self._model = None
        self._pipelines: dict[str, object] = {}
        self._lock = threading.Lock()

    def pipeline(self, lang_code: str):
        with self._lock:
            if lang_code not in self._pipelines:
                import torch
                from kokoro import KModel, KPipeline

                from .environment import REPO, model_file

                if self._model is None:
                    device = self.device or ("cuda" if torch.cuda.is_available() else "cpu")
                    model = KModel(repo_id=REPO, config=model_file("config.json"),
                                   model=model_file("kokoro-v1_0.pth"))
                    self._model = model.to(device).eval()
                self._pipelines[lang_code] = KPipeline(lang_code=lang_code, repo_id=REPO, model=self._model)
            return self._pipelines[lang_code]

    def voice(self, name: str) -> str:
        from .environment import model_file

        return model_file(f"voices/{name}.pt")


_shared_runtime: KokoroRuntime | None = None


def shared_runtime() -> KokoroRuntime:
    global _shared_runtime
    if _shared_runtime is None:
        _shared_runtime = KokoroRuntime()
    return _shared_runtime


class KokoroEngine:
    """Kokoro-82M via the `kokoro` package (https://github.com/hexgrad/kokoro)."""

    sample_rate = 24000

    def __init__(self, voice: str = "af_heart", speed: float = 1.0, runtime: KokoroRuntime | None = None):
        self.voice = voice
        self.speed = speed
        # Kokoro voice names start with the language code: a=American, b=British English, ...
        self.lang_code = voice[0]
        self.runtime = runtime or shared_runtime()
        self.cache_id = f"kokoro-82m|{voice}|{speed}"

    def synthesize(self, text: str) -> Synthesis:
        chunks: list[np.ndarray] = []
        words: list[Word] = []
        offset = 0.0
        cursor = 0
        pipe = self.runtime.pipeline(self.lang_code)
        voice = self.runtime.voice(self.voice)
        for r in pipe(text, voice=voice, speed=self.speed, split_pattern=r"\n+"):
            if r.audio is None:
                continue
            audio = r.audio.detach().cpu().numpy().astype(np.float32).reshape(-1)
            for tok in r.tokens or []:
                pos = text.find(tok.text, cursor) if tok.text else -1
                if pos < 0 or tok.start_ts is None:
                    continue
                cursor = pos + len(tok.text)
                end = tok.end_ts if tok.end_ts is not None else tok.start_ts
                words.append(Word(tok.text, tok.whitespace or "", offset + tok.start_ts, offset + end, pos))
            chunks.append(audio)
            offset += len(audio) / self.sample_rate
        audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        return Synthesis(audio, words)


class CachedEngine:
    """Caches synthesized blocks on disk so editing one sentence re-renders only that block."""

    def __init__(self, engine: Engine, cache_dir: Path):
        self.engine = engine
        self.sample_rate = engine.sample_rate
        self.cache_id = engine.cache_id
        self.dir = cache_dir
        self.hits = self.misses = 0

    def synthesize(self, text: str) -> Synthesis:
        key = hashlib.sha256(f"{self.cache_id}\n{text}".encode()).hexdigest()[:24]
        npy, meta = self.dir / f"{key}.npy", self.dir / f"{key}.json"
        if npy.exists() and meta.exists():
            self.hits += 1
            words = [Word(**w) for w in json.loads(meta.read_text(encoding="utf-8"))]
            return Synthesis(np.load(npy), words)
        self.misses += 1
        s = self.engine.synthesize(text)
        self.dir.mkdir(parents=True, exist_ok=True)
        np.save(npy, s.audio)
        meta.write_text(json.dumps([asdict(w) for w in s.words]), encoding="utf-8")
        return s


class FakeEngine:
    """Deterministic stand-in for tests: every word lasts 0.3 s, punctuation 0.1 s."""

    sample_rate = 1000
    cache_id = "fake"

    def synthesize(self, text: str) -> Synthesis:
        words, t = [], 0.2
        for m in re.finditer(r"[\w'.-]*\w|[^\w\s]", text):
            d = 0.3 if m.group(0)[0].isalnum() else 0.1
            ws = text[m.end() : m.end() + 1] if text[m.end() : m.end() + 1].isspace() else ""
            words.append(Word(m.group(0), ws, t, t + d, m.start()))
            t += d
        return Synthesis(np.zeros(int(round((t + 0.2) * self.sample_rate)), np.float32), words)
