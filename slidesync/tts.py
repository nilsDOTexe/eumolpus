"""Kokoro text-to-speech. Every call returns audio plus per-word timestamps."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

SAMPLE_RATE = 24000


@dataclass
class Word:
    text: str
    ws: str  # whitespace that follows the token in the input text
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

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis: ...


class KokoroEngine:
    """Kokoro-82M via the `kokoro` package (https://github.com/hexgrad/kokoro), CPU only.

    The model is loaded once and shared by all voices. Calls are serialized: PyTorch already
    uses every core for one sentence, and the pipelines are not thread-safe.
    """

    sample_rate = SAMPLE_RATE
    cache_id = "kokoro-82m-v1.0"

    def __init__(self):
        self._model = None
        self._pipelines: dict[str, object] = {}
        self._voices: dict[str, object] = {}
        self.lock = threading.RLock()

    def _pipeline(self, lang_code: str):
        if lang_code not in self._pipelines:
            import warnings

            warnings.filterwarnings("ignore", category=UserWarning, module=r"torch\..*")
            warnings.filterwarnings("ignore", category=FutureWarning, module=r"torch\..*")
            from kokoro import KModel, KPipeline

            from .models import REPO, model_file

            if self._model is None:
                model = KModel(repo_id=REPO, config=model_file("config.json"), model=model_file("kokoro-v1_0.pth"))
                self._model = model.to("cpu").eval()
            self._pipelines[lang_code] = KPipeline(lang_code=lang_code, repo_id=REPO, model=self._model)
        return self._pipelines[lang_code]

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        from .models import model_file

        with self.lock:
            # Voice names start with the language code: a = American, b = British English.
            pipe = self._pipeline(voice[0])
            chunks: list[np.ndarray] = []
            words: list[Word] = []
            offset, cursor = 0.0, 0
            for r in pipe(text, voice=model_file(f"voices/{voice}.pt"), speed=speed, split_pattern=r"\n+"):
                if r.audio is None:
                    continue
                audio = r.audio.detach().cpu().numpy().astype(np.float32).reshape(-1)
                for tok in r.tokens or []:
                    if not tok.text or tok.start_ts is None:
                        continue
                    end = tok.end_ts if tok.end_ts is not None else tok.start_ts
                    pos = text.find(tok.text, cursor)
                    if pos < 0:
                        # misaki joins "[A](/ˈA/)." into one token "A.": find the word inside its markup and
                        # the punctuation after it.
                        core = tok.text.rstrip(".,;:!?…\"'”’)")
                        m = re.compile(r"\[" + re.escape(core) + r"\]\(/[^)]*/\)").search(text, cursor) if core else None
                        if m is None:
                            continue
                        words.append(Word(core, "", offset + tok.start_ts, offset + end, m.start() + 1))
                        cursor = m.end()
                        rest = tok.text[len(core):]
                        if rest and text.startswith(rest, cursor):
                            words.append(Word(rest, tok.whitespace or "", offset + end, offset + end, cursor))
                            cursor += len(rest)
                        continue
                    cursor = pos + len(tok.text)
                    words.append(Word(tok.text, tok.whitespace or "", offset + tok.start_ts, offset + end, pos))
                chunks.append(audio)
                offset += len(audio) / self.sample_rate
        audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        return Synthesis(audio, words)


class CachedEngine:
    """Caches synthesized passages on disk: after an edit, only passages whose text changed are spoken again.

    A passage is the narration between two [pause] or [speed] markers. It is spoken in one piece (not
    sentence by sentence) so the intonation flows across sentences.
    """

    def __init__(self, engine: Engine, cache_dir: Path):
        self.engine = engine
        self.sample_rate = engine.sample_rate
        self.cache_id = engine.cache_id
        self.dir = Path(cache_dir)
        self.hits = self.misses = 0

    def key(self, text: str, voice: str, speed: float) -> str:
        return hashlib.sha256(f"{self.cache_id}\n{voice}\n{speed:.3f}\n{text}".encode()).hexdigest()[:24]

    def cached(self, text: str, voice: str, speed: float) -> bool:
        return (self.dir / f"{self.key(text, voice, speed)}.npy").exists()

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        k = self.key(text, voice, speed)
        npy, meta = self.dir / f"{k}.npy", self.dir / f"{k}.json"
        if npy.exists() and meta.exists():
            try:
                words = [Word(**w) for w in json.loads(meta.read_text(encoding="utf-8"))]
                self.hits += 1
                return Synthesis(np.load(npy), words)
            except (ValueError, OSError):
                pass  # damaged entry: synthesize again
        self.misses += 1
        s = self.engine.synthesize(text, voice, speed)
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = npy.with_suffix(".tmp.npy")
        np.save(tmp, s.audio)
        tmp.replace(npy)
        meta.write_text(json.dumps([asdict(w) for w in s.words]), encoding="utf-8")
        return s


class SpeechRate:
    """How many seconds Kokoro needs per character on this computer, for time estimates.

    A running average over the passages spoken so far, kept in a small JSON file so the first
    estimate after a restart is already a good one.
    """

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._rate: float | None = None
        if self.path and self.path.is_file():
            try:
                v = float(json.loads(self.path.read_text(encoding="utf-8"))["secondsPerChar"])
                self._rate = v if v > 0 else None
            except (ValueError, KeyError, TypeError, OSError):
                pass

    @property
    def seconds_per_char(self) -> float | None:
        return self._rate

    def record(self, chars: int, seconds: float) -> None:
        if chars < 1 or seconds <= 0:
            return
        r = seconds / chars
        with self._lock:
            self._rate = r if self._rate is None else 0.7 * self._rate + 0.3 * r
            if self.path:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = self.path.with_suffix(".tmp")
                    tmp.write_text(json.dumps({"secondsPerChar": self._rate}), encoding="utf-8")
                    tmp.replace(self.path)
                except OSError:
                    pass  # an estimate is not worth failing a narration for


class FakeEngine:
    """Deterministic stand-in for tests and UI development (SLIDESYNC_FAKE_TTS=1).

    Every word lasts 0.33 s (divided by speed), punctuation 0.1 s; the audio is a quiet tone per
    word so waveforms have something to show.
    """

    sample_rate = 8000
    cache_id = "fake-1"

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        words, t, spans = [], 0.2, []
        for m in re.finditer(r"[\w'’.-]*\w|[^\w\s]", text):
            d = (0.33 if m.group(0)[0].isalnum() else 0.1) / speed
            ws = text[m.end(): m.end() + 1] if text[m.end(): m.end() + 1].isspace() else ""
            words.append(Word(m.group(0), ws, t, t + d, m.start()))
            if m.group(0)[0].isalnum():
                spans.append((t, t + d * 0.85))
            t += d
        audio = np.zeros(int(round((t + 0.2) * self.sample_rate)), np.float32)
        for a, b in spans:
            i, j = int(a * self.sample_rate), int(b * self.sample_rate)
            n = np.arange(j - i)
            audio[i:j] = 0.2 * np.sin(2 * np.pi * 220 * n / self.sample_rate) * np.hanning(j - i)
        return Synthesis(audio, words)


class EstimateEngine:
    """Kokoro-like word timing without a voice: for the Copilot skill's review and preview, where Kokoro
    isn't available. Fitted to real Kokoro timelines (af_heart, speed 1): a word takes about
    0.047 s + 0.053 s per letter, a comma adds 0.3 s, the end of a sentence 0.57 s. A whole slide comes out
    within about 10 % of the real narration. The audio is silence."""

    sample_rate = 1000  # the audio is only a length here
    cache_id = "estimate-1"
    WORD, LETTER, COMMA, STOP = 0.047, 0.053, 0.30, 0.57

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        words, t = [], 0.1
        speed = speed or 1.0
        for m in re.finditer(r"[\w'’.-]*\w|[^\w\s]", text):
            tok = m.group(0)
            ws = text[m.end(): m.end() + 1] if text[m.end(): m.end() + 1].isspace() else ""
            if tok[0].isalnum() or tok[0] == "_":
                d = (self.WORD + self.LETTER * len(re.sub(r"\W", "", tok))) / speed
                words.append(Word(tok, ws, t, t + d * 0.9, m.start()))
            else:
                d = (self.COMMA if tok in ",;:" else self.STOP if tok in ".!?" else 0.0) / speed
                words.append(Word(tok, ws, t, t, m.start()))
            t += d
        return Synthesis(np.zeros(int(round((t + 0.1) * self.sample_rate)), np.float32), words)
