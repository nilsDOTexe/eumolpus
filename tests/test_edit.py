import pytest

from slidesync.edit import EditError, apply
from slidesync.lesson import parse_lesson
from slidesync.timeline import build
from slidesync.tts import FakeEngine

from conftest import lesson_html

SRC = lesson_html(
    '<h2>T</h2><p data-step="1" class="a">A</p><p data-step="2">B</p><p id="tip">Tip</p><img src="x.png" alt="pic">'
    '<aside data-narration>\n    Look here. [click] First point now. [click] Second point.\n  </aside>',
    '<h2>Two</h2>',
)


def tl(src):
    return build(parse_lesson(src), FakeEngine()).timeline


def word(t, slide, text):
    return next(i for i, w in enumerate(t["slides"][slide]["words"]) if w["text"] == text)


def narration(src, slide=0):
    L = parse_lesson(src)
    return L.narration_raw(L.slides[slide])


def test_move_cue_to_another_word_and_keep_the_rest():
    t = tl(SRC)
    new, label = apply(SRC, t, {"op": "moveCue", "slide": 0, "cue": 0, "word": word(t, 0, "now")})
    assert narration(new) == "\n    Look here. First point [click] now. [click] Second point.\n  "
    assert new.replace(narration(new), "") == SRC.replace(narration(SRC), "")
    assert "Move click cue" in label


def test_move_cue_with_offset_and_to_the_end():
    t = tl(SRC)
    new, _ = apply(SRC, t, {"op": "moveCue", "slide": 0, "cue": 1, "word": None, "offset": 0.3})
    assert narration(new).endswith("Second point. [click +0.3]\n  ")


def test_cue_offset_and_remove():
    t = tl(SRC)
    new, _ = apply(SRC, t, {"op": "setCueOffset", "slide": 0, "cue": 0, "offset": -0.25})
    assert "[click -0.25] First" in new
    with pytest.raises(EditError):
        apply(SRC, t, {"op": "removeCue", "slide": 0, "cue": 0})


def test_pauses():
    t = tl(SRC)
    new, _ = apply(SRC, t, {"op": "insertPause", "slide": 0, "word": word(t, 0, "Second"), "seconds": 0.5})
    assert "[click] [pause 0.5] Second point." in new
    t2 = tl(new)
    new2, _ = apply(new, t2, {"op": "setPause", "slide": 0, "pause": 0, "seconds": 1.2})
    assert "[pause 1.2] Second" in new2
    new3, _ = apply(new2, tl(new2), {"op": "removePause", "slide": 0, "pause": 0})
    assert narration(new3) == narration(SRC)


def test_add_show_cue_gives_the_element_an_id():
    t = tl(SRC)
    L = parse_lesson(SRC)
    img = next(e for e in L.slides[0].elements if e.tag == "img")
    new, _ = apply(SRC, t, {"op": "addCue", "slide": 0, "kind": "show", "key": img.key, "word": word(t, 0, "Second")})
    assert '<img src="x.png" alt="pic" id="pic">' in new
    assert "[show pic] Second" in new
    tip = parse_lesson(SRC).slides[0].by_id("tip")
    new2, _ = apply(SRC, t, {"op": "addCue", "slide": 0, "kind": "focus", "key": tip.key, "word": None})
    assert narration(new2).rstrip().endswith("Second point. [focus tip]")
    step_el = next(e for e in L.slides[0].elements if e.attr("data-step") == "1")
    with pytest.raises(EditError):
        apply(SRC, t, {"op": "addCue", "slide": 0, "kind": "show", "key": step_el.key, "word": 0})


def test_attributes():
    t = tl(SRC)
    L = parse_lesson(SRC)
    a = next(e for e in L.slides[0].elements if e.attr("data-step") == "1")
    new, _ = apply(SRC, t, {"op": "setElementAttr", "key": a.key, "name": "duration", "value": 1.25})
    assert '<p data-step="1" class="a" data-duration="1.25">' in new
    new, _ = apply(SRC, t, {"op": "setElementAttr", "key": a.key, "name": "enter", "value": "pop"})
    assert 'data-enter="pop"' in new
    with pytest.raises(EditError):
        apply(SRC, t, {"op": "setElementAttr", "key": a.key, "name": "enter", "value": "spin"})
    new, _ = apply(SRC, t, {"op": "setSlideAttr", "slide": 1, "name": "tail", "value": 2})
    assert '<section data-slide data-tail="2">' in new
    new, _ = apply(SRC, t, {"op": "setLessonAttr", "name": "voice", "value": "bm_george"})
    assert '<html data-voice="bm_george">' in new


def test_set_narration_adds_an_aside_when_missing():
    t = tl(SRC)
    new, _ = apply(SRC, t, {"op": "setNarration", "slide": 1, "text": "Hello [pause] there."})
    assert narration(new, 1) == "Hello [pause] there."
    with pytest.raises(EditError):
        apply(SRC, t, {"op": "setNarration", "slide": 0, "text": "sneaky </aside> end"})
    with pytest.raises(EditError):
        apply(SRC, t, {"op": "setNarration", "slide": 0, "text": "x [wrong] y"})


def test_speed_passage():
    t = tl(SRC)
    new, _ = apply(SRC, t, {"op": "setSpeed", "slide": 0, "from": word(t, 0, "First"), "to": word(t, 0, "now"), "speed": 0.8})
    assert "[speed 0.8] First point now [/speed]." in new


def test_unknown_things_are_rejected():
    t = tl(SRC)
    for cmd in ({"op": "explode"}, {"op": "moveCue", "slide": 7, "cue": 0, "word": 0},
                {"op": "moveCue", "slide": 0, "cue": 9, "word": 0}, {"op": "insertPause", "slide": 0, "word": 0, "seconds": 99}):
        with pytest.raises(EditError):
            apply(SRC, t, cmd)


def test_batch_sets_voice_and_speed_in_one_step():
    t = build(parse_lesson(SRC), FakeEngine()).timeline
    new, label = apply(SRC, t, {"op": "batch", "commands": [
        {"op": "setSlideAttr", "slide": 1, "name": "voice", "value": "am_adam"},
        {"op": "setSlideAttr", "slide": 1, "name": "speed", "value": 1.2}]})
    assert 'data-voice="am_adam"' in new and 'data-speed="1.2"' in new
    assert label == "Set voice, slide 2; Set speed, slide 2"
    with pytest.raises(EditError):
        apply(SRC, t, {"op": "batch", "commands": [{"op": "setNarration", "slide": 0, "text": "x"}]})
