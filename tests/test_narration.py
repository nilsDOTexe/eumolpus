import pytest

from slidesync.narration import NarrationError, Speed, format_cue, format_pause, parse_narration


def test_text_cues_and_pauses_keep_their_source_positions():
    raw = "\n    Check three things. [click] First, the brakes.\n    [pause 1.5] [show tip +0.3] Done."
    n = parse_narration(raw)
    kinds = [type(i).__name__ for i in n.items]
    assert kinds == ["Text", "Cue", "Text", "Pause", "Cue", "Text"]
    click = n.items[1]
    assert raw[click.span[0]:click.span[1]] == "[click]"
    show = n.items[4]
    assert (show.kind, show.target, show.offset) == ("show", "tip", 0.3)
    first = n.items[2]
    assert first.text == "First, the brakes."
    assert raw[first.src[0]] == "F"
    assert n.items[3].seconds == 1.5
    assert n.clicks == 1


def test_whitespace_collapses_and_blank_lines_become_paragraphs():
    n = parse_narration("One  two\n   three.\n\n   Four.")
    assert n.items[0].text == "One two three.\nFour."


def test_comments_tags_and_entities():
    n = parse_narration("Fish <!-- not spoken --> &amp; chips<br>today.")
    assert n.items[0].text == "Fish & chips today."
    t = n.items[0]
    assert t.src[t.text.index("&")] == n.raw.index("&amp;")


def test_kokoro_pronunciation_passes_through():
    n = parse_narration("Meet [Kokoro](/kˈOkəɹO/) today.")
    assert n.items == [n.items[0]] and "[Kokoro](/kˈOkəɹO/)" in n.items[0].text


def test_speed_passages():
    n = parse_narration("Normal [speed 0.8] slow part [/speed] normal again.")
    speeds = [i for i in n.items if isinstance(i, Speed)]
    assert [s.value for s in speeds] == [0.8, None]


@pytest.mark.parametrize("raw", [
    "[click 2]", "[show]", "[pause x]", "[wait]", "[speed 5] x [/speed]", "[speed 0.9] never closed",
    "[/speed]", "[focus 3]",
])
def test_malformed_cues_are_errors(raw):
    with pytest.raises(NarrationError):
        parse_narration(raw)


def test_formatting():
    assert format_cue("click") == "[click]"
    assert format_cue("click", None, 0.35) == "[click +0.35]"
    assert format_cue("show", "tip", -0.5) == "[show tip -0.5]"
    assert format_pause(1.0) == "[pause 1]"
    assert format_pause(0.5) == "[pause 0.5]"
    assert format_pause(1.25) == "[pause 1.25]"


def test_emphasis_cues_need_a_target_and_take_offsets():
    n = parse_narration("Look [pulse chart] here, [shake warn +0.3] there [flash tip -0.2] now.")
    assert [(c.kind, c.target, c.offset) for c in n.cues] == [
        ("pulse", "chart", 0.0), ("shake", "warn", 0.3), ("flash", "tip", -0.2)]
    for raw in ("[pulse]", "[shake 0.3]", "[flash +0.3]"):
        with pytest.raises(NarrationError):
            parse_narration(raw)
    with pytest.raises(NarrationError, match=r"\[pulse id\]"):
        parse_narration("[wobble x]")


def test_linked_cues_and_pan():
    from slidesync.narration import format_cue
    cues = parse_narration("a [move x to y] b [travel x along road +0.2] c [morph p to q] [pan x]").cues
    assert [(c.kind, c.target, c.to, c.offset) for c in cues] == [
        ("move", "x", "y", 0.0), ("travel", "x", "road", 0.2), ("morph", "p", "q", 0.0), ("pan", "x", None, 0.0)]
    assert format_cue("travel", "x", 0.2, "road") == "[travel x along road +0.2]"
    for bad in ("[move x]", "[move x along y]", "[travel x to y]", "[morph p to 3]"):
        with pytest.raises(NarrationError):
            parse_narration(bad)


def test_cue_options_round_trip_and_errors():
    from slidesync.narration import format_cue
    for t in ("[focus a 1.6 dim=0]", "[flash a #ffd23f x2 +0.2]", "[move a 400,-120 over 1.2]", "[turn a -90]",
              "[scale a 1.5]", "[travel c along r over 2 rotate]", "[pan a 1.5]", "[read q]", "[mark a #e5484d]"):
        c = parse_narration(t).cues[0]
        assert format_cue(c.kind, c.target, c.offset, c.to, c.opts) == t
    for bad in ("[focus a 9]", "[focus a dim=2]", "[turn a]", "[scale a 0]", "[pulse a x9]", "[show a #fff]",
                "[move a over]", "[travel a along b spin]"):
        with pytest.raises(NarrationError):
            parse_narration(bad)


def test_pause_and_offset_limits():
    assert parse_narration("a [pause 30] b").items[1].seconds == 30
    assert parse_narration("a [click -10] b").cues[0].offset == -10
    for bad in ("a [pause 31] b", "a [click +10.5] b", "a [show x -12] b"):
        with pytest.raises(NarrationError):
            parse_narration(bad)
