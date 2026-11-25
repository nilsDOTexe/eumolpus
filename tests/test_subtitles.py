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
