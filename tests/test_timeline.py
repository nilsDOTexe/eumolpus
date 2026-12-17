import pytest
from eumolpus.lesson import parse_lesson
import numpy as np

from eumolpus.timeline import Settings, apply_lexicon, build, speech, trim_silence
from eumolpus.tts import Synthesis, Word
from eumolpus.tts import FakeEngine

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
    # Kokoro's (here: the fake voice's) leading silence is trimmed to 0.05 s before the first word.
    assert abs(s["words"][0]["start"] - 2.05) < 1e-6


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


def words_of(narration, lexicon=None):
    tl = build(parse_lesson(lesson_html(f"<aside data-narration>{narration}</aside>")), FakeEngine(), lexicon).timeline
    return tl["slides"][0]["words"]


def test_replacements_become_one_word_per_written_token():
    # V5: lexicon respellings and phonemes map onto exactly the word they replace, never onto fragments.
    lex = {"1/3": "one third", "x²": "x squared", "P(A|B)": "P of A given B", "10^6": "ten to the sixth",
           "SQL": "/sˈikwəl/"}
    ws = words_of("The chance is 1/3 and x² given P(A|B), or 66.7% and 10^6 in SQL.", lex)
    texts = [w["text"] for w in ws]
    assert texts == ["The", "chance", "is", "1/3", "and", "x²", "given", "P(A|B)", ",", "or", "66.7", "%", "and",
                     "10^6", "in", "SQL", "."]
    for a, b in zip(ws, ws[1:]):
        assert a["srcEnd"] <= b["src"] and a["end"] <= b["start"] + 1e-9
    # The math rules (normalize.py) do the same without a lexicon.
    ws = words_of("Odds 1/3, x² and P(A|B). Then f(x) = 2×3 and 1989–2008 is #1, *really*.")
    assert [w["text"] for w in ws if not w["p"]] == ["Odds", "1/3", "x²", "and", "P(A|B)", "Then", "f(x)", "=", "2", "×",
                                                     "3", "and", "1989", "–", "2008", "is", "#1", "really"]


def test_spoken_text_says_the_math():
    spoken, cmap, spans = speech("It is 1/3 of x².", {})
    assert spoken == "It is one third of x squared."
    assert [(spoken[a:b], (c, d)) for a, b, c, d in spans] == [("one third", (6, 9)), ("x squared", (13, 15))]
    assert len(cmap) == len(spoken) and all(6 <= cmap[k] < 9 for k in range(spans[0][0], spans[0][1]))


def test_data_after_chains_and_stagger_anchor():
    src = lesson_html(
        '<div id="a" data-step="1" data-enter="slide-up" data-duration="0.6">A</div>'
        '<svg id="conn" data-after="a" data-delay="0.1" data-enter="draw" data-duration="0.5"><path d="M0 0L10 0"/></svg>'
        '<div id="b" data-after="conn" data-enter="slide-up" data-duration="0.4">B</div>'
        '<ul id="grp" data-step="2" data-stagger="0.2" data-duration="0.5"><li>1</li><li>2</li><li>3</li></ul>'
        '<p id="after-grp" data-after="grp" data-enter="fade">After list</p>'
        '<h1 id="hero" data-enter="fade" data-duration="0.4">Title</h1>'
        '<p id="sub" data-after="hero" data-delay="0.1" data-enter="fade">Sub</p>'
        '<aside data-narration>Intro words here. [click] First step flow now. [click] List items arrive.</aside>'
    )
    tl = narrated(src).timeline
    s = tl["slides"][0]
    els = {e["id"]: e for e in s["elements"] if e["id"]}
    ea = els["a"]["events"][0]
    ec = els["conn"]["events"][0]
    eb = els["b"]["events"][0]
    assert ec["start"] == pytest.approx(ea["start"] + ea["duration"] + 0.1, abs=1e-4)
    assert eb["start"] == pytest.approx(ec["start"] + ec["duration"], abs=1e-4)
    assert ec["cue"] == ea["cue"] and eb["cue"] == ea["cue"]
    # Chaining after a data-stagger group waits for the whole stagger span, not just 1 child's duration
    eg = els["grp"]["events"][0]
    eag = els["after-grp"]["events"][0]
    assert eg["span"] > eg["duration"]
    assert eag["start"] == pytest.approx(eg["start"] + eg["span"], abs=1e-4)
    # Chaining after a slide-start element works with cue=None
    eh = els["hero"]["events"][0]
    es = els["sub"]["events"][0]
    assert es["cue"] is None and es["start"] == pytest.approx(eh["start"] + eh["duration"] + 0.1, abs=1e-4)
    # Lexicon entries win over the rules; one-letter entries only match their own case.
    assert speech("Take 1/3 now.", {"1/3": "a third"})[0] == "Take a third now."
    assert speech("A cat and a dog, plan A.", {"A": "ay"})[0] == "ay cat and a dog, plan ay."
    assert apply_lexicon("Meet KOKORO.", {"kokoro": "/kˈOkəɹO/"})[0] == "Meet [KOKORO](/kˈOkəɹO/)."


def test_words_know_whether_a_space_precedes_them():
    ws = words_of("Welcome, Dr. Lee &amp; friends. Yes [click] (really!). Say&nbsp;it [pause 0.5] now.")
    assert [(w["text"], w["sp"]) for w in ws] == [
        ("Welcome", True), (",", False), ("Dr", True), (".", False), ("Lee", True), ("&", True), ("friends", True), (".", False),
        ("Yes", True), ("(", True), ("really", False), ("!", False), (")", False), (".", False), ("Say", True),
        ("it", True), ("now", True), (".", False)]


def test_silence_around_passages_is_trimmed():
    sr = 1000
    audio = np.zeros(2000, np.float32)
    audio[400:1200] = 0.5  # sound from 0.4 s to 1.2 s; the word times run late, like Kokoro's
    words = [Word("Hi", " ", 0.45, 1.0, 0), Word("there", "", 1.0, 1.5, 3), Word(".", "", 1.5, 1.9, 8)]
    out, cut = trim_silence(audio, words, sr)
    assert abs(cut - 0.35) < 0.015  # 0.05 s before the sound starts (earlier than the first word)
    assert abs(len(out) / sr - (1.21 + 0.12 - 0.35)) < 0.01  # 0.12 s after the sound ends
    # [pause 0.5] lasts the pause plus only the kept 0.17 s; a mid-sentence [speed] leaves no hole.
    ws = words_of("Why [pause 0.5] not? But [speed 0.8] why [/speed] now?")
    gap = lambda a, b: next(w for w in ws if w["text"] == b)["start"] - next(w for w in ws if w["text"] == a)["end"]
    assert gap("Why", "not") < 0.5 + 0.35
    assert gap("But", "why") < 0.35


def test_combined_speed_is_limited_to_kokoros_range():
    seen = []

    class Spy(FakeEngine):
        def synthesize(self, text, voice, speed):
            seen.append(speed)
            return super().synthesize(text, voice, speed)

    src = lesson_html('<aside data-narration>A b. [speed 2] C d. [/speed] [speed 0.5] E f. [/speed]</aside>',
                      attrs=' data-speed="2"')
    build(parse_lesson(src), Spy(), settings=Settings())
    assert max(seen) == 2.0 and min(seen) >= 0.5


def test_data_each_is_the_childrens_effect():
    tl = narrated(lesson_html('<ul data-step="1" data-each="slide-up" data-stagger="0.1"><li>a</li><li>b</li></ul>'
                              '<aside data-narration>See [click] this.</aside>')).timeline
    ev = tl["slides"][0]["elements"][0]["events"][0]
    assert ev["effect"] == "slide-up" and ev["span"] == pytest.approx(ev["duration"] + 0.1)


def test_type_duration_scales_with_text_length():
    long = "x" * 84  # 84 characters at 28 per second: 3 s
    tl = narrated(lesson_html(f'<p data-step="1" data-enter="type">Hi</p><p data-step="1" data-enter="type">{long}</p>'
                              f'<p data-step="1" data-enter="type">{"y" * 400}</p>'
                              '<p data-step="1" data-enter="type" data-duration="1">z</p>'
                              '<aside data-narration>See [click] this.</aside>')).timeline
    d = [el["events"][0]["duration"] for el in tl["slides"][0]["elements"]]
    assert d == [0.5, 3.0, 6.0, 1.0]  # short text at least 0.5 s, long text at most 6 s, data-duration wins


def test_unknown_names_are_recorded_not_silently_replaced():
    tl = narrated(lesson_html('<p data-step="1" data-enter="spin" data-exit="Fade" data-mark="zigzag">a</p>'
                              '<ul data-step="1" data-stagger="0.1" data-each="wobble"><li>b</li></ul>'
                              '<aside data-narration>See [click] this.</aside>')).timeline
    fb = tl["slides"][0]["fallbacks"]
    assert [(f["attr"], f["value"], f["used"]) for f in fb] == [
        ("data-enter", "spin", "fade"), ("data-mark", "zigzag", "underline"), ("data-each", "wobble", "fade")]
    assert narrated(lesson_html('<p data-step="1" data-enter="pop">a</p><aside data-narration>See [click] this.</aside>')
                    ).timeline["slides"][0]["fallbacks"] == []
