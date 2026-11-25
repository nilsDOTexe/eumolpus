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
