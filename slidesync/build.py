"""`slidesync build`: script + deck -> per-slide narration audio, timeline.json, subtitles."""

from __future__ import annotations

import json
import wave
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import subtitles
from .check import check
from .deck import read_deck
from .script import parse_script
from .timing import Timing, narrate_slide
from .tts import CachedEngine, Engine

TIMELINE = "timeline.json"


class BuildError(Exception):
    pass


def write_wav(path: Path, audio: np.ndarray, sr: int) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def build(deck_path: Path, script_path: Path, out: Path, engine: Engine, timing: Timing, log=print,
          progress=lambda done, total: None) -> dict:
    script = parse_script(script_path)
    deck = read_deck(deck_path)
    res = check(script, deck)
    for w in res.warnings:
        log(f"warning: {w}")
    if not res.ok:
        raise BuildError("\n".join(res.errors))

    (out / "audio").mkdir(parents=True, exist_ok=True)
    cached = CachedEngine(engine, out / ".cache")
    slides, all_audio, all_cues = [], [], []
    start = 0.0
    visible = [i for i in deck if not i.hidden]
    for k, info in enumerate(visible):
        progress(k, len(visible))
        ss = script.slide(info.number)
        sa = narrate_slide(ss, cached, timing)
        rel = f"audio/slide_{info.number:03}.wav"
        write_wav(out / rel, sa.audio, sa.sample_rate)
        all_audio.append(sa.audio)
        all_cues += subtitles.cues(sa.words, offset=start)
        slides.append(
            {
                "number": info.number,
                "title": ss.title or info.title,
                "audio": rel,
                "start": round(start, 3),
                "duration": round(sa.duration, 3),
                "clicks": sa.clicks,
            }
        )
        log(f"slide {info.number:>3}: {sa.duration:6.2f}s  clicks at {', '.join(f'{c:.2f}' for c in sa.clicks) or '-'}")
        start += sa.duration
    progress(len(visible), len(visible))

    write_wav(out / "narration.wav", np.concatenate(all_audio), engine.sample_rate)
    (out / "subtitles.srt").write_text(subtitles.to_srt(all_cues), encoding="utf-8")
    timeline = {
        "version": 1,
        "deck": str(deck_path.resolve()),
        "engine": engine.cache_id,
        "timing": asdict(timing),
        "total_duration": round(start, 3),
        "slides": slides,
    }
    (out / TIMELINE).write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    log(f"tts: {cached.misses} block(s) synthesized, {cached.hits} from cache")
    return timeline
