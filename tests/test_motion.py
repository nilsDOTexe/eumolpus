"""Slide transitions, highlight marks ([mark id]) and voice passages ([voice x] … [/voice])."""

import pytest

from slidesync.check import MARK_NAMES, TRANSITION_NAMES, check_source
from slidesync.edit import EditError, apply
from slidesync.lesson import parse_lesson
from slidesync.narration import NarrationError, Voice, parse_narration
from slidesync.timeline import MARKS, TRANSITIONS, Settings, build
from slidesync.tts import FakeEngine

from conftest import lesson_html


class VoiceSpy(FakeEngine):
    def __init__(self):
        self.calls = []

    def synthesize(self, text, voice, speed):
        self.calls.append((text, voice))
        return super().synthesize(text, voice, speed)


def timeline(src, engine=None):
    return build(parse_lesson(src), engine or FakeEngine(), settings=Settings()).timeline


def test_names_match_between_checker_and_timeline():
    assert set(TRANSITION_NAMES) == set(TRANSITIONS)
    assert set(MARK_NAMES) == set(MARKS)


# --- voices -------------------------------------------------------------------------------------

def test_voice_passages_are_spoken_by_their_voice():
    src = lesson_html('<aside data-narration>Hello there. [voice am_michael] Hi, I am Michael. [/voice] Back to me.'
                      '</aside>', attrs=' data-voice="af_heart"')
    spy = VoiceSpy()
    s = timeline(src, spy)["slides"][0]
    assert [v for _, v in spy.calls] == ["af_heart", "am_michael", "af_heart"]
    assert "Michael" in spy.calls[1][0]
    (p,) = s["passages"]
    assert p["voice"] == "am_michael"
    first, last = p["words"]
    assert s["words"][first]["text"] == "Hi" and s["words"][last]["text"] == "."
    assert s["words"][last + 1]["text"] == "Back"


def test_voice_markup_errors():
    with pytest.raises(NarrationError):
        parse_narration("[voice] Hi")
    with pytest.raises(NarrationError):
        parse_narration("[voice am_adam] Hi")  # never closed
    with pytest.raises(NarrationError):
        parse_narration("[voice am_adam] Hi [voice bf_emma] there [/voice]")
    assert any(isinstance(i, Voice) for i in parse_narration("[voice am_adam] Hi [/voice]").items)
    res = check_source(lesson_html("<aside data-narration>[voice xx_nobody] Hi [/voice]</aside>"))
    assert any("unknown voice" in str(e) for e in res.errors)


def test_set_and_remove_a_voice_passage():
    src = lesson_html("<aside data-narration>One two three four. Five six.</aside>")
    t = timeline(src)
    words = t["slides"][0]["words"]
    a = next(i for i, w in enumerate(words) if w["text"] == "three")
    b = next(i for i, w in enumerate(words) if w["text"] == "four")
    new, _ = apply(src, t, {"op": "setVoice", "slide": 0, "from": a, "to": b, "voice": "bm_george"})
    assert "One two [voice bm_george] three four. [/voice] Five six." in new
    with pytest.raises(EditError):
        apply(new, timeline(new), {"op": "setVoice", "slide": 0, "from": a, "to": b, "voice": "nope"})
    new2, _ = apply(new, timeline(new), {"op": "setPassageVoice", "slide": 0, "passage": 0, "voice": "bf_emma"})
    assert "[voice bf_emma] three four." in new2
    new3, _ = apply(new2, timeline(new2), {"op": "removePassage", "slide": 0, "passage": 0})
    assert "<aside data-narration>One two three four. Five six.</aside>" in new3


# --- marks --------------------------------------------------------------------------------------

def test_marks_last_until_unmark_or_slide_end():
    src = lesson_html('<p id="a">Alpha</p><img id="b" src="x.png" data-mark="circle">'
                      '<aside data-narration>Look at [mark a] alpha and [mark b] beta. [unmark] Done. [mark a] Again.'
                      '</aside>')
    s = timeline(src)["slides"][0]
    m1, m2, m3 = s["marks"]
    assert (m1["style"], m2["style"]) == ("underline", "circle")  # text elements underline by default
    unmark = next(c for c in s["cues"] if c["kind"] == "unmark")
    assert m1["out"] and m2["out"] and m1["end"] == m2["end"] == unmark["time"]
    assert not m3["out"] and abs(m3["end"] - (s["start"] + s["duration"])) < 1e-6


def test_mark_ends_when_its_element_leaves():
    src = lesson_html('<p id="a" data-step="1" data-out="2">A</p><p data-step="2">B</p>'
                      '<aside data-narration>[click] One [mark a] here. [click] Two.</aside>')
    s = timeline(src)["slides"][0]
    (m,) = s["marks"]
    second_click = [c for c in s["cues"] if c["kind"] == "click"][1]
    assert m["out"] and m["end"] == second_click["time"]


def test_mark_cues_are_checked_and_editable():
    bad = lesson_html('<p id="a" data-mark="sparkle">A</p><aside data-narration>[mark zz] Hi.</aside>')
    msgs = [str(e) for e in check_source(bad).errors]
    assert any("no element with id=\"zz\"" in m for m in msgs) and any("unknown mark" in m for m in msgs)
    src = lesson_html('<p>Text</p><aside data-narration>Look at this text.</aside>')
    t = timeline(src)
    key = parse_lesson(src).slides[0].elements[0].key
    w = next(i for i, x in enumerate(t["slides"][0]["words"]) if x["text"] == "text")
    new, _ = apply(src, t, {"op": "addCue", "slide": 0, "kind": "mark", "key": key, "word": w})
    assert '<p id="text">' in new and "Look at this [mark text] text." in new
    new2, _ = apply(new, timeline(new), {"op": "setElementAttr", "key": key, "name": "mark", "value": "highlight"})
    assert 'data-mark="highlight"' in new2
    new3, _ = apply(new2, timeline(new2), {"op": "addCue", "slide": 0, "kind": "unmark", "word": None})
    assert new3.count("[unmark]") == 1


# --- transitions --------------------------------------------------------------------------------

def test_transitions_from_the_lesson_and_per_slide():
    src = lesson_html('<aside data-narration>One.</aside>', '<aside data-narration>Two.</aside>',
                      '<aside data-narration>Three.</aside>', attrs=' data-transition="fade"')
    src = src.replace("<section data-slide><aside data-narration>Three",
                      '<section data-slide data-transition="push-left" data-transition-duration="1.2">'
                      '<aside data-narration>Three')
    t = timeline(src)
    assert [s["transition"] for s in t["slides"]] == [
        None, {"effect": "fade", "duration": 0.6}, {"effect": "push-left", "duration": 1.2}]
    # A transition overlaps the start of its slide: it adds no time.
    assert abs(t["slides"][2]["start"] - (t["slides"][0]["duration"] + t["slides"][1]["duration"])) < 1e-3


def test_transition_settings_are_checked_and_editable():
    bad = lesson_html("<aside data-narration>One.</aside>", attrs=' data-transition="spin"')
    assert any("unknown transition" in str(e) for e in check_source(bad).errors)
    src = lesson_html("<aside data-narration>One.</aside>", "<aside data-narration>Two.</aside>")
    t = timeline(src)
    new, _ = apply(src, t, {"op": "setLessonAttr", "name": "transition", "value": "wipe"})
    assert 'data-transition="wipe"' in new
    new2, _ = apply(new, timeline(new), {"op": "setSlideAttr", "slide": 1, "name": "transition", "value": "none"})
    assert timeline(new2)["slides"][1]["transition"] is None
    with pytest.raises(EditError):
        apply(src, t, {"op": "setSlideAttr", "slide": 1, "name": "transition-duration", "value": 9})
