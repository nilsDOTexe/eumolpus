from slidesync.subtitles import cues, to_srt, to_vtt


def w(text, start, p=False):
    return {"text": text, "start": start, "end": start + 0.3, "p": p}


def test_sentences_become_cues_and_punctuation_attaches():
    tl = {"slides": [{"words": [w("Hello", 1), w(",", 1.3, True), w("world", 1.4), w(".", 1.7, True), w("Next", 2.5), w(".", 2.8, True)]}]}
    c = cues(tl)
    assert [x[2] for x in c] == ["Hello, world.", "Next."]
    assert c[0][1] < c[1][0]
    assert to_srt(tl).startswith("1\n00:00:01,000 --> ")
    assert to_vtt(tl).startswith("WEBVTT\n\n00:00:01.000 --> ")


def test_long_sentences_split_after_a_comma():
    words = []
    t = 0.0
    for i, text in enumerate("this is a fairly long sentence , and it keeps going on and on with more words until it is too long".split()):
        words.append(w(text, t, text == ","))
        t += 0.3
    c = cues({"slides": [{"words": words}]})
    assert len(c) == 2 and c[0][2].endswith(",")


def ws(spec, t=0.0, step=0.3):
    """Words from "text|sp" pairs: '_' prefix = no space before, '.' style tokens are punctuation."""
    out = []
    for tok in spec.split():
        sp = not tok.startswith("_")
        text = tok.lstrip("_")
        out.append({"text": text, "start": t, "end": t + step - 0.02, "p": not any(c.isalnum() for c in text) and text not in "≈→", "sp": sp})
        t += step
    return out


def test_spacing_follows_the_written_text():
    # S1: "Lee & friends", "π ≈ 3.14", "(really!)", "\"Monty Hall\"", "problem—from"
    words = ws('Welcome _, Dr. Lee & friends _. Today _: the " _Monty Hall _" problem _— _from here _. '
               'Yes ( _really _! _) _. π ≈ 3.14 _, e ≈ 2.718 _.')
    assert [c[2] for c in cues({"slides": [{"words": words}]})] == [
        "Welcome, Dr. Lee & friends.", 'Today: the "Monty Hall" problem—from here.', "Yes (really!).",
        "π ≈ 3.14, e ≈ 2.718."]


def test_no_overlaps_orphans_or_flashes():
    # S2: a lone ")." after "!" stays with its sentence; a "." after a pause is dropped;
    # "But" [speed] "why" [pause] "does that work" stays one cue.
    words = ws("Yes ( _really _! _) _. Next _.", 0) + ws("right _?", 3) + ws("_. In 2024 _.", 4)
    words += ws("But", 6) + ws("why", 6.6) + ws("does that work at all _?", 7.9)
    c = cues({"slides": [{"words": words}]})
    assert [x[2] for x in c] == ["Yes (really!).", "Next.", "right?", "In 2024.", "But why does that work at all?"]
    for (a, b, _), (a2, _b, _t) in zip(c, c[1:]):
        assert a < b < a2
    # Cues that would overlap or flash: the end is clamped before the next start, the next never starts first.
    tight = [{"text": "One", "start": 0.0, "end": 0.1, "p": False}, {"text": "!", "start": 0.1, "end": 0.15, "p": True},
             {"text": "Two", "start": 0.2, "end": 0.4, "p": False}, {"text": ".", "start": 0.4, "end": 0.5, "p": True}]
    c = cues({"slides": [{"words": tight}]})
    assert len(c) == 1 and c[0][2] == "One! Two."


def test_vtt_names_speakers_and_escapes():
    words = ws("Hello _. Pick a door _.", 0) + ws("Tom & Jerry _< 3 _.", 3)
    tl = {"slides": [{"voice": "af_heart", "words": words,
                      "passages": [{"voice": "am_michael", "words": [2, 5]}]}]}
    vtt = to_vtt(tl)
    assert "<v Heart>Hello." in vtt and "<v Michael>Pick a door." in vtt and "<v Heart>Tom &amp; Jerry&lt; 3." in vtt
    assert "<v" not in to_srt(tl) and "Tom & Jerry< 3." in to_srt(tl)
    single = to_vtt({"slides": [{"voice": "af_heart", "words": ws("Just me _.")}]})
    assert "<v" not in single


def test_long_cues_are_split_and_wrapped_outside_quotes():
    words = ws("one two three four five six seven eight nine ten eleven twelve", 0, 0.8)
    c = cues({"slides": [{"words": words}]})
    assert all(b - a <= 7.5 for a, b, _ in c) and len(c) == 2
    from slidesync.subtitles import _wrap
    text = 'Because "the host knows" where the car is, and that changes all the odds.'
    assert '\n"' not in _wrap(text) and '"\n' not in _wrap(text.replace('"the', '" the'))


def test_a_written_token_is_never_split_across_cues():
    words = ws("aaaa bbbb cccc dddd eeee ffff gggg hhhh iiii jjjj kkkk llll mmmm nnnn oooo, it's #1, ~5 min, 1989 _– _2008 _.")
    c = cues({"slides": [{"words": words}]})
    assert any("1989–2008." in x[2] for x in c), c


# --- spoken subtitles (audit voice S3): what the voice says, same cues and times -----------------
def test_spoken_subtitles_keep_the_cues_and_their_times():
    words = ws("Switching wins 2/3 _, and x² ≈ plan A _. Then P(A|B) _, n/2 and 10^6 doors _.")
    tl = {"slides": [{"voice": "af_heart", "words": words}]}
    written, spoken = cues(tl), cues(tl, "spoken")
    assert [x[2] for x in written] == ["Switching wins 2/3, and x² ≈ plan A.", "Then P(A|B), n/2 and 10^6 doors."]
    assert [x[2] for x in spoken] == ["Switching wins 2 thirds, and x squared approximately plan A.",
                                      "Then P of A given B, n over 2 and 10 to the sixth doors."]
    assert [x[:2] for x in written] == [x[:2] for x in spoken]
    assert "2/3" not in to_srt(tl, "spoken") and "2 thirds" in to_vtt(tl, "spoken")
    assert to_srt(tl) == to_srt(tl, "written")


def test_spoken_subtitles_from_a_real_timeline(tmp_path):
    from conftest import lesson_html
    from slidesync.project import Project
    from slidesync.tts import FakeEngine

    (tmp_path / "lesson.html").write_text(lesson_html(
        "<aside data-narration>Switching wins 1/3 of the time, and x² grows for [Kokoro](/kˈOkəɹO/).</aside>"),
        encoding="utf-8")
    tl = Project(tmp_path).narrate(FakeEngine())
    assert [c[2] for c in cues(tl)] == ["Switching wins 1/3 of the time, and x² grows for Kokoro."]
    assert [c[2] for c in cues(tl, "spoken")] == ["Switching wins one third of the time, and x squared grows for Kokoro."]
    assert [c[:2] for c in cues(tl)] == [c[:2] for c in cues(tl, "spoken")]


def test_unknown_subtitle_form_is_an_error():
    import pytest

    with pytest.raises(ValueError):
        to_srt({"slides": [{"words": ws("Hi _.")}]}, "shouted")
