"""Audit item 10 with the real voice: Kokoro's own leading/trailing silence is trimmed, so [pause n] lasts n seconds
(plus a small pad) instead of 0.9-1.4 s for [pause 0.5]. Skipped where the Kokoro model isn't installed."""

import os

import pytest

pytest.importorskip("kokoro")

from slidesync.lesson import parse_lesson
from slidesync.timeline import Settings, build
from slidesync.tts import KokoroEngine

from conftest import lesson_html


@pytest.fixture(scope="module")
def kokoro():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    try:
        e = KokoroEngine()
        e.synthesize("Hello.", "af_heart", 1.0)
    except Exception as ex:  # noqa: BLE001  model files not downloaded
        pytest.skip(f"Kokoro model not available: {ex}")
    return e


@pytest.mark.parametrize("n", [0.3, 0.5, 1.0])
def test_real_pause_lasts_its_length(kokoro, n):
    src = lesson_html(f"<h1>x</h1><aside data-narration>The first part ends here. [pause {n}] Then the second part "
                      "begins. And the [speed 0.8] middle of [/speed] this sentence has no hole.</aside>")
    s = build(parse_lesson(src), kokoro, settings=Settings()).timeline["slides"][0]
    p = s["pauses"][0]
    before = max(w["end"] for w in s["words"] if w["end"] <= p["start"] + 0.01)
    after = min(w["start"] for w in s["words"] if w["start"] >= p["end"] - 0.01)
    assert n <= after - before <= n + 0.15
    i = next(k for k, w in enumerate(s["words"]) if w["text"] == "middle")
    words = s["words"][i - 1:i + 3]  # the middle of this
    assert [w["text"] for w in words] == ["the", "middle", "of", "this"]
    gaps = [b["start"] - a["end"] for a, b in zip(words, words[1:])]
    assert max(gaps) < 0.3, gaps  # a mid-sentence [speed] leaves no audible hole (was 0.7 s)
