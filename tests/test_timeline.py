from slidesync.lesson import parse_lesson
from slidesync.timeline import Settings, apply_lexicon, build
from slidesync.tts import FakeEngine

from conftest import lesson_html


def narrated(src, **kw):
    return build(parse_lesson(src), FakeEngine(), settings=Settings(**kw))


def test_cues_fire_before_their_word():
    src = lesson_html('<p data-step="1">A</p><p data-step="2" data-delay="0.2">B</p>'
                      '<aside data-narration>Check this. [click] First thing. [click +0.5] Second.</aside>')
    tl = narrated(src).timeline
    s = tl["slides"][0]
    first = next(w for w in s["words"] if w["text"] == "First")
    second = next(w for w in s["words"] if w["text"] == "Second")
    c1, c2 = s["cues"]
    assert c1["word"] == s["words"].index(first)
    assert abs(c1["time"] - (first["start"] - 0.2)) < 1e-6
    assert abs(c2["time"] - (second["start"] - 0.2 + 0.5)) < 1e-6
    ev1 = s["elements"][0]["events"][0]
    ev2 = s["elements"][1]["events"][0]
    assert ev1["start"] == c1["time"] and ev1["effect"] == "fade"
    assert abs(ev2["start"] - (c2["time"] + 0.2)) < 1e-6


def test_slide_lengths_are_whole_frames_and_add_up():
    src = lesson_html('<aside data-narration>One two three.</aside>', '<aside data-narration>Four. [pause 1.25] Five.</aside>')
    res = narrated(src)
    tl = res.timeline
    for s in tl["slides"]:
        assert abs(s["duration"] * 30 - round(s["duration"] * 30)) < 0.01  # stored rounded to 0.1 ms
    assert tl["slides"][1]["start"] == tl["slides"][0]["duration"]
    assert abs(sum(len(a) for a in res.audio) / res.sample_rate - tl["duration"]) < 1e-3
    p = tl["slides"][1]["pauses"][0]
    assert p["seconds"] == 1.25 and abs(p["end"] - p["start"] - 1.25) < 1e-6


def test_lead_in_tail_and_settings_from_attributes():
    src = lesson_html('<aside data-narration>Hello there.</aside>').replace(
        "<section data-slide>", '<section data-slide data-lead-in="2" data-tail="0">')
    s = narrated(src).timeline["slides"][0]
    assert s["leadIn"] == 2 and s["tail"] == 0
    assert abs(s["words"][0]["start"] - 2.2) < 1e-6


def test_show_hide_out_and_focus():
    src = lesson_html('<p id="a" data-enter="pop">A</p><p data-step="1" data-out="2">B</p><svg id="d"></svg>'
                      '<aside data-narration>Go. [show a] Then [click] this [click] that [hide a] and [focus d] look. [unfocus] Done.</aside>')
    s = narrated(src).timeline["slides"][0]
    els = {e["label"] if e["id"] is None else e["id"]: e for e in s["elements"]}
    assert [ev["type"] for ev in els["a"]["events"]] == ["enter", "exit"]
    assert els["a"]["events"][0]["effect"] == "pop"
    assert [ev["type"] for ev in els["B"]["events"]] == ["enter", "exit"]
    f = s["focus"][0]
    assert f["target"] == "d" and f["out"] is True and f["end"] > f["start"]


def test_entering_at_slide_start():
    src = lesson_html('<h1 data-enter="slide-up" data-delay="0.3">T</h1><aside data-narration>Hi.</aside>')
    ev = narrated(src).timeline["slides"][0]["elements"][0]["events"][0]
    assert ev["start"] == 0.3 and ev["cue"] is None


def test_speed_passage_is_spoken_slower():
    fast = narrated(lesson_html('<aside data-narration>One two three four.</aside>')).timeline
    slow = narrated(lesson_html('<aside data-narration>[speed 0.5] One two three four. [/speed]</aside>')).timeline
    assert slow["slides"][0]["duration"] > fast["slides"][0]["duration"] + 1


def test_narration_errors_keep_the_slide_silent():
    s = narrated(lesson_html('<aside data-narration>Bad [cue] here.</aside>')).timeline["slides"][0]
    assert s["error"] and s["words"] == []


def test_lexicon_maps_back_to_the_original_word():
    text, cmap = apply_lexicon("Use SQL now.", {"SQL": "sequel"})
    assert text == "Use sequel now."
    assert cmap[text.index("sequel")] == 4 and cmap[text.index("sequel") + 5] == 6
    text, cmap = apply_lexicon("Meet Kokoro.", {"kokoro": "/kˈOkəɹO/"})
    assert text == "Meet [Kokoro](/kˈOkəɹO/)."
    tl = build(parse_lesson(lesson_html('<p data-step="1">x</p><aside data-narration>We use SQL [click] daily.</aside>')),
               FakeEngine(), {"SQL": "sequel"}).timeline
    words = [w["text"] for w in tl["slides"][0]["words"]]
    assert "SQL" in words and "sequel" not in words
