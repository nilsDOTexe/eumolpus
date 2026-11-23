import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from slidesync import powerpoint
from slidesync.build import build
from slidesync.check import check
from slidesync.deck import read_deck
from slidesync.script import Click, Pause, ScriptError, Text, parse_script
from slidesync.subtitles import cues, to_srt
from slidesync.timing import AFTER_PREVIOUS as AFTER
from slidesync.timing import ON_CLICK as CLICK
from slidesync.timing import WITH_PREVIOUS as WITH
from slidesync.timing import Effect, Timing, narrate_slide, schedule
from slidesync.tts import FakeEngine

EX = Path(__file__).parent.parent / "examples"


# --- script -------------------------------------------------------------------------

def test_parse_script_markers_settings_comments():
    s = parse_script(
        "---\nvoice: am_michael\nspeed: 1.1\n---\n<!-- note\nspanning lines -->\n"
        "# Slide 1: Intro\nHello there.\n\n# Slide 2\nA [click] B [pause 1.5] C [pause] [CLICK]\n"
    )
    assert s.settings == {"voice": "am_michael", "speed": "1.1"}
    assert [x.number for x in s.slides] == [1, 2]
    assert s.slides[0].title == "Intro"
    items = s.slides[1].items
    assert [type(i) for i in items] == [Text, Click, Text, Pause, Text, Pause, Click]
    assert items[3].seconds == 1.5 and items[5].seconds == 1.0
    assert s.slides[1].clicks == 2


def test_pronunciation_syntax_passes_through():
    s = parse_script("# Slide 1\nSay [Kokoro](/kˈOkəɹO/) now.\n")
    assert s.slides[0].spoken_text == "Say [Kokoro](/kˈOkəɹO/) now."


@pytest.mark.parametrize(
    "src, msg",
    [
        ("Hello\n# Slide 1\nx", "before the first"),
        ("# Slide 1\nx\n# Slide 1\ny", "already defined"),
        ("# Slide 1\nx [click 2] y", "takes no number"),
        ("# Slide 1\nx [pause one] y", "malformed marker"),
        ("## Intro\n# Slide 1\nx", "unexpected heading"),
        ("---\nvoice: x\n# Slide 1\n", "never closed"),
    ],
)
def test_script_errors(src, msg):
    with pytest.raises(ScriptError, match=msg):
        parse_script(src)


# --- deck + check ---------------------------------------------------------------------

def test_read_sample_deck():
    deck = read_deck(EX / "sample.pptx")
    assert [(s.number, s.clicks, s.auto_effects, s.source) for s in deck] == [
        (1, 0, 0, "none"), (2, 3, 0, "animations"), (3, 1, 1, "animations"), (4, 2, 0, "names")
    ]
    assert deck[3].named_steps == [1, 2]


@pytest.mark.parametrize("name, step", [
    ("click1", 1), ("Click2_brakes", 2), ("click 3 arrow", 3), ("click12", 12),
    ("clicker", None), ("Title 1", None), ("my click1", None),
])
def test_click_step_names(name, step):
    from slidesync.deck import click_step_of

    assert click_step_of(name) == step


def test_named_steps_with_gap_is_an_error():
    from slidesync.deck import SlideInfo

    deck = [SlideInfo(1, False, 0, 0, 0, "t", named_steps=[1, 3])]
    res = check(parse_script("# Slide 1\nA [click] B [click] C"), deck)
    assert "without gaps" in res.errors[0] and res.slide_errors[1]


def test_check_reports_mismatch_and_missing():
    deck = read_deck(EX / "sample.pptx")
    script = parse_script("# Slide 1\nHi.\n# Slide 2\nOne [click] two.\n# Slide 9\nx")
    res = check(script, deck)
    joined = "\n".join(res.errors)
    assert "Slide 2" in joined and "1 [click] marker(s), deck has 3" in joined
    assert "no '# Slide 3' section" in joined
    assert "deck has only 4 slides" in joined


def test_sample_script_matches_sample_deck():
    assert check(parse_script(EX / "sample_script.md"), read_deck(EX / "sample.pptx")).ok


# --- timing ---------------------------------------------------------------------------

def test_click_lands_on_next_word_minus_lead():
    s = parse_script("# Slide 1\nOne two. [click] Three four.\n").slides[0]
    sa = narrate_slide(s, FakeEngine(), Timing(lead_in=1.0, tail=0.5, click_lead=0.1))
    # FakeEngine: 0.2 s lead silence, words 0.3 s, punctuation 0.1 s -> "Three" at 0.2+0.3+0.3+0.1
    assert sa.clicks == [pytest.approx(1.0 + 0.9 - 0.1)]
    assert sa.duration == pytest.approx(1.0 + (0.2 + 1.4 + 0.2) + 0.5)


def test_clicks_around_pauses_and_at_end():
    s = parse_script("# Slide 1\nHello. [pause 2] [click] World. [click]\n").slides[0]
    sa = narrate_slide(s, FakeEngine(), Timing(lead_in=0.5, tail=1.0, click_lead=0.0))
    hello = 0.2 + 0.4 + 0.2  # audio of "Hello."
    assert sa.clicks[0] == pytest.approx(0.5 + hello + 2 + 0.2)  # first word after the pause
    assert sa.clicks[1] == pytest.approx(0.5 + hello + 2 + 0.8)  # end of the last block
    assert sa.clicks[1] <= sa.duration


def test_slide_without_speech():
    s = parse_script("# Slide 1\n[pause 3]\n").slides[0]
    sa = narrate_slide(s, FakeEngine(), Timing(lead_in=0.5, tail=0.5))
    assert sa.duration == pytest.approx(4.0) and sa.clicks == []


def test_schedule_keeps_choreography_within_steps():
    effects = [
        Effect(WITH, 0.0, 1.0),  # auto-start with the slide
        Effect(CLICK, 0.0, 0.5),  # step 1
        Effect(WITH, 0.25, 0.5),  # ...alongside it, 0.25 s later
        Effect(AFTER, 0.5, 1.0),  # ...0.5 s after both finished
        Effect(CLICK, 0.0, 0.5),  # step 2
    ]
    assert schedule(effects, [3.0, 8.0]) == [0.0, 3.0, 3.25, 4.25, 8.0]


def test_schedule_rejects_wrong_click_count():
    with pytest.raises(ValueError):
        schedule([Effect(CLICK, 0, 0.5)], [])


def test_subtitles_split_sentences():
    s = parse_script("# Slide 1\nFirst sentence here. Second one!\n").slides[0]
    sa = narrate_slide(s, FakeEngine(), Timing(lead_in=0.0))
    c = cues(sa.words, offset=10)
    assert [t for _, _, t in c] == ["First sentence here.", "Second one!"]
    assert c[0][0] == pytest.approx(10.2)
    assert to_srt(c).startswith("1\n00:00:10,200 --> ")


def test_build_end_to_end_with_fake_engine(tmp_path):
    tl = build(EX / "sample.pptx", EX / "sample_script.md", tmp_path, FakeEngine(), Timing(), log=lambda *_: None)
    assert [len(s["clicks"]) for s in tl["slides"]] == [0, 3, 1, 2]
    assert (tmp_path / "audio" / "slide_002.wav").exists()
    assert (tmp_path / "narration.wav").exists() and (tmp_path / "subtitles.srt").exists()
    assert [len(s["clicks"]) for s in tl["slides"]][3] == 2
    starts = [s["start"] for s in tl["slides"]]
    assert starts == sorted(starts) and starts[0] == 0
    # second run comes fully from cache
    build(EX / "sample.pptx", EX / "sample_script.md", tmp_path, FakeEngine(), Timing(), log=lambda *_: None)


# --- PowerPoint COM layer, against a fake object model --------------------------------

class FakeEffect:
    def __init__(self, seq, trig, delay, dur, shape="box"):
        self.seq = seq
        self.Timing = SimpleNamespace(TriggerType=trig, TriggerDelayTime=delay, Duration=dur, RepeatCount=1)
        self.Shape = shape if isinstance(shape, SimpleNamespace) else SimpleNamespace(Name=shape)

    def Delete(self):
        self.seq.effects.remove(self)


class FakeSeq:
    def __init__(self, specs=()):
        self.effects = [FakeEffect(self, *s) for s in specs]

    @property
    def Count(self):
        return len(self.effects)

    def Item(self, i):
        return self.effects[i - 1]

    def AddEffect(self, shape, effect_id, level, trigger, index):
        e = FakeEffect(self, trigger, 0, 0, shape)
        e.effect_id = effect_id
        self.effects.insert(len(self.effects) if index == -1 else index - 1, e)
        return e


def fake_slide(specs, shape_names=()):
    seq = FakeSeq(specs)
    shapes = [SimpleNamespace(Name=n) for n in shape_names]
    interactive = FakeSeq()
    added = []

    def add_media(path, *args):
        shp = SimpleNamespace(Name="Audio 1", path=path)
        added.append(shp)
        interactive.effects.append(FakeEffect(interactive, 1, 0, 0, shp))  # default click-to-play
        return shp

    return SimpleNamespace(
        TimeLine=SimpleNamespace(
            MainSequence=seq,
            InteractiveSequences=SimpleNamespace(Count=1, Item=lambda i: interactive),
        ),
        Shapes=SimpleNamespace(AddMediaObject2=add_media, Count=len(shapes), Item=lambda i: shapes[i - 1]),
        SlideShowTransition=SimpleNamespace(EntryEffect=1, Duration=0.75, AdvanceOnClick=-1,
                                           AdvanceOnTime=0, AdvanceTime=0),
        added=added,
        interactive=interactive,
    )


def test_apply_slide_flattens_and_embeds_audio(tmp_path):
    slide = fake_slide([(1, 0, 0.5), (2, 0.25, 0.5), (3, 0, 1.0), (1, 0, 0.5)])
    entry = {"number": 2, "audio": "audio/slide_002.wav", "duration": 12.0, "clicks": [3.0, 8.0]}
    powerpoint._apply_slide(slide, entry, tmp_path)

    effects = slide.TimeLine.MainSequence.effects
    play, rest = effects[0], effects[1:]
    assert play.effect_id == powerpoint.msoAnimEffectMediaPlay and play.Shape.Name == powerpoint.NARRATION_NAME
    assert all(e.Timing.TriggerType == 2 for e in effects)
    assert [e.Timing.TriggerDelayTime for e in rest] == [3.0, 3.25, 3.75, 8.0]
    assert slide.interactive.effects == []  # default click-to-play trigger removed
    tr = slide.SlideShowTransition
    assert (tr.AdvanceOnClick, tr.AdvanceOnTime, tr.AdvanceTime) == (0, -1, 12.75)


def test_apply_slide_refuses_stale_timeline(tmp_path):
    slide = fake_slide([(1, 0, 0.5)])
    with pytest.raises(powerpoint.RenderError, match="Re-run"):
        powerpoint._apply_slide(slide, {"number": 1, "audio": "a.wav", "duration": 3, "clicks": []}, tmp_path)


def test_apply_slide_animates_named_shapes(tmp_path):
    slide = fake_slide([], ["Title 1", "click2_form", "click1_supervisor", "click2_note"])
    entry = {"number": 4, "audio": "a.wav", "duration": 9.0, "clicks": [2.0, 5.0]}
    added = powerpoint._apply_slide(slide, entry, tmp_path, powerpoint.EFFECTS["fade"])
    assert added == 3
    effects = slide.TimeLine.MainSequence.effects[1:]  # [0] is the narration
    assert [(e.Shape.Name, e.Timing.TriggerDelayTime) for e in effects] == [
        ("click1_supervisor", 2.0), ("click2_form", 5.0), ("click2_note", 5.0)
    ]
    assert all(e.effect_id == 10 for e in effects)


def test_named_shapes_ignored_when_slide_has_animations(tmp_path):
    slide = fake_slide([(1, 0, 0.5)], ["click1_x"])
    entry = {"number": 1, "audio": "a.wav", "duration": 5.0, "clicks": [1.0]}
    assert powerpoint._apply_slide(slide, entry, tmp_path) == 0


def test_environment_status_off_windows():
    from slidesync.environment import powerpoint_status

    st = powerpoint_status()
    if sys.platform != "win32":
        assert not st.ok and "Windows" in st.detail
