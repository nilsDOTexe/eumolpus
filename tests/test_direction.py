"""The director's side of lessons: the pattern library, the guide, the timing estimate and the review."""

import re
from pathlib import Path

import pytest
from conftest import ROOT, lesson_html

from eumolpus.check import EASE_NAMES, EFFECT_NAMES, EMPHASIS_NAMES, MARK_NAMES, TRANSITION_NAMES, check_file
from eumolpus.lesson import parse_lesson, read_lesson
from eumolpus.narration import CUE_KINDS, Cue, parse_narration
from eumolpus.review import estimate, family, review, storyboard
from eumolpus.tts import EstimateEngine

PATTERNS = ROOT / "examples" / "patterns" / "lesson.html"
DIRECTION = ROOT / "docs" / "DIRECTION.md"


@pytest.fixture(scope="module")
def patterns():
    lesson = read_lesson(PATTERNS)
    return lesson, estimate(lesson)


# --- the pattern library ----------------------------------------------------------------------

def test_patterns_pass_the_check_without_a_warning():
    res = check_file(PATTERNS)
    assert res.issues == [], [str(i) for i in res.issues]


def test_patterns_get_no_tips(patterns):
    lesson, tl = patterns
    assert review(lesson, tl) == []


def test_every_pattern_has_a_comment_with_use_motion_adapt():
    src = PATTERNS.read_text(encoding="utf-8")
    blocks = re.findall(r"<!-- PATTERN (\d+) · (.*?)-->\s*<section data-slide", src, re.S)
    assert [int(n) for n, _ in blocks] == list(range(1, 18))
    for n, text in blocks:
        assert "Use for:" in text and "Motion:" in text and "Adapt:" in text, n


def test_patterns_use_every_effect_easing_emphasis_mark_and_cue(patterns):
    """So the agent sees each one directed in context. A new effect fails here until a pattern uses it."""
    lesson, tl = patterns
    attrs = [el.attrs for s in lesson.slides for el in s.elements]
    effects = {a.get(k) for a in attrs for k in ("data-enter", "data-exit", "data-each")} - {None}
    assert set(EFFECT_NAMES) - effects == set()
    eases = {a.get("data-ease") for a in attrs} | {a.get("data-ease-out") for a in attrs}
    assert set(EASE_NAMES) - eases == {"out"}  # the default
    kinds = {it.kind for s in lesson.slides for it in parse_narration(lesson.narration_raw(s)).items
             if isinstance(it, Cue)}
    assert set(CUE_KINDS) - kinds == set()
    emphasis = kinds | {a.get("data-emphasis") for a in attrs}
    assert set(EMPHASIS_NAMES) <= emphasis
    styles = {m["style"] for s in tl["slides"] for m in s["marks"]}
    assert styles == set(MARK_NAMES)
    used = {s.get("transition", {}) and s["transition"]["effect"] for s in tl["slides"]} - {None}
    assert used == {"fade", "dip", "push-left"}  # the calm set DIRECTION.md recommends


def test_direction_explains_every_name_and_attribute():
    text = DIRECTION.read_text(encoding="utf-8")
    for name in (*EFFECT_NAMES, *EASE_NAMES, *EMPHASIS_NAMES, *TRANSITION_NAMES, *MARK_NAMES):
        assert re.search(r"`[^`\n]*\b" + re.escape(name) + r"\b[^`\n]*`", text), name
    for kind in CUE_KINDS:
        assert re.search(r"\[/?" + re.escape(kind) + r"[\] ]", text), kind
    fmt = (ROOT / "docs" / "FORMAT.md").read_text(encoding="utf-8")
    settings = {"data-slide", "data-narration", "data-size", "data-decimal", "data-transition-duration",
                "data-fps", "data-skip"}
    missing = set(re.findall(r"data-[a-z-]+", fmt)) - set(re.findall(r"data-[a-z-]+", text)) - settings
    assert missing == set()


# --- timing estimate ----------------------------------------------------------------------------

def test_estimate_speaks_like_kokoro():
    """About 2.8 words a second at speed 1 (measured on real Kokoro timelines), slower with [speed]."""
    text = ("Before you drive, check three things. First, the brakes. Press the pedal: it should feel firm. "
            "Second, the forks and chains. Look for cracks, bends and worn links. ") * 3
    syn = EstimateEngine().synthesize(text, "af_heart", 1.0)
    said = [w for w in syn.words if w.text[0].isalnum()]
    rate = len(said) / (said[-1].end - said[0].start)
    assert 2.0 < rate < 3.2  # this text has a pause in almost every line
    slow = EstimateEngine().synthesize(text, "af_heart", 0.8)
    assert slow.words[-1].end == pytest.approx(0.1 + (syn.words[-1].end - 0.1) / 0.8, rel=0.05)


def test_estimate_builds_a_full_timeline(patterns):
    _, tl = patterns
    assert len(tl["slides"]) == 17
    assert 240 < tl["duration"] < 360
    assert all(s["words"] for s in tl["slides"])


# --- storyboard ---------------------------------------------------------------------------------

def test_storyboard_names_what_happens_and_the_words(patterns):
    lesson, tl = patterns
    text = "\n".join(storyboard(tl, lesson))
    assert "Slide 1 · How a parcel finds its way" in text  # the whole <h1>, across its <br>
    assert "[click 1] ▸ <div.bars> (grow-up staggered" in text  # an empty element is named by its class, not the next text
    assert "[turn arm 35] turn #arm 35°" in text and "[move p4 0,-230] move #p4 by 0,-230" in text
    assert "[focus hub dim=0.5] camera focus on #hub" in text
    assert "«Then the parcel is weighed, and…»" in text
    assert "then pulse" in text  # data-emphasis after the card has entered


def _tips(*slides, attrs=' data-transition="fade"'):
    lesson = parse_lesson(lesson_html(*slides, attrs=attrs))
    return [str(t) for t in review(lesson, estimate(lesson))]


WORDS = "This sentence has exactly eight words in it. "


def test_tip_dead_air_and_static_slide():
    title = '<h1 data-enter="fade">Title</h1><aside data-narration>Hello and welcome.</aside>'
    dead = ('<h2>Rules</h2><p data-step="1">One</p><aside data-narration>[click] One. ' + WORDS * 6 + '</aside>')
    static = '<h2>Static</h2><p>Text</p><aside data-narration>' + WORDS * 4 + '</aside>'
    end = '<h2>End</h2><aside data-narration>Bye.</aside>'
    tips = _tips(title, dead, static, end)
    assert any("[slide 2]" in t and "with nothing changing on screen" in t for t in tips)
    assert any("[slide 3]" in t and "Nothing moves on this slide" in t for t in tips)


def test_tip_crowded_steps_and_late_first_step():
    s = ('<p data-step="1">a</p><p data-step="2">b</p><aside data-narration>' + WORDS * 3 +
         '[click] Brakes, [click] forks.</aside>')
    tips = _tips('<h1 data-enter="fade">T</h1><aside data-narration>Hi.</aside>', s)
    assert any("Steps 1 and 2 appear" in t for t in tips)
    assert any("The first change comes" in t for t in tips)


def test_tip_animation_still_running_and_busy_slide():
    s = ('<svg data-step="1" data-enter="draw" data-duration="3"><path d="M0 0 L9 9"/></svg>'
         '<p data-step="2" data-enter="pop">a</p><p data-step="3" data-enter="zoom">b</p>'
         '<p data-step="4" data-enter="iris">c</p><p data-step="5" data-enter="blur">d</p>'
         '<aside data-narration>[click] Look at this. [click] And this one. [click] Then this. [click] And that. '
         '[click] Done now.</aside>')
    tips = _tips('<h1 data-enter="fade">T</h1><aside data-narration>Hi.</aside>', s)
    assert any("is still animating (draw" in t for t in tips)
    assert any("kinds of motion besides fade" in t for t in tips)


def test_motion_families_count_once():
    """Mirrored directions of one effect (wipe-up/wipe-down, grow-*) are one kind of motion, not several."""
    assert family("wipe-up") == family("wipe") == "wipe" and family("grow-left") == family("grow") == "grow"
    assert family("blur-up") == "blur" and family("words-highlight") == "words" and family("pop") == "pop"


def test_tip_long_type_text_after_voice_and_too_many_marks():
    s = ('<p id="a" data-enter="type">' + "x" * 80 + '</p><p id="b">b</p><p id="c">c</p><p id="d">d</p>'
         '<p id="late" data-enter="fade">late</p>'
         '<aside data-narration>Look [mark a] here, [mark b] here, [mark c] here and [mark d] here. [pause 2] '
         '[show late]</aside>')
    tips = _tips('<h1 data-enter="fade">T</h1><aside data-narration>Hi.</aside>', s)
    assert any("characters: type is for one short line" in t for t in tips)
    assert any("4 marks on one slide" in t for t in tips)
    assert any("after the voice has finished" in t for t in tips)


def test_tip_lesson_level_lists_transitions_and_pointing():
    title = '<h1 data-enter="fade">T</h1><aside data-narration>Hi.</aside>'
    lst = ('<ul><li data-step="1">a</li><li data-step="2">b</li></ul>'
           '<aside data-narration>[click] First point here. [click] Second point here.</aside>')
    end = '<h2>End</h2><aside data-narration>Bye.</aside>'
    tips = _tips(title, lst, lst, lst, lst, lst, end, attrs="")
    assert any("No slide transitions" in t for t in tips)
    assert any("5 of 5 content slides are bullet lists" in t for t in tips)
    assert any("never points at anything" in t for t in tips)
    mixed = [f'<section data-slide data-transition="{t}"><p>x</p><aside data-narration>Hi.</aside>'
             for t in ("fade", "dip", "zoom", "wipe", "push-up")]
    lesson = parse_lesson("<html><body>" + "</section>".join(mixed) + "</section></body></html>")
    assert any("different slide transitions" in str(t) for t in review(lesson, estimate(lesson)))


def test_title_slide_without_motion_gets_a_tip():
    tips = _tips("<h1>T</h1><aside data-narration>Hi.</aside>",
                 '<p data-step="1" data-enter="fade">x</p><aside data-narration>Now [click] this.</aside>')
    assert any("[slide 1]" in t and "title slide doesn't move" in t for t in tips)


def test_cli_review(tmp_path, capsys):
    from eumolpus.cli import main

    assert main(["review", str(PATTERNS), "--estimate", "--storyboard"]) == 0
    out = capsys.readouterr().out
    assert "Slide 17 ·" in out and "0 tip(s) (timing estimated without a voice)" in out


# --- preview --------------------------------------------------------------------------------------

def test_preview_plan_takes_a_frame_after_each_step_settles(patterns):
    from eumolpus.preview import plan

    _, tl = patterns
    shots = plan(tl, ROOT / "unused")
    assert {s.slide for s in shots} == set(range(1, 18))
    assert all(sum(1 for s in shots if s.slide == n) <= 6 for n in range(1, 18))
    for n, slide in enumerate(tl["slides"], 1):
        mine = [s.t for s in shots if s.slide == n]
        assert mine == sorted(mine) and slide["start"] < mine[0] and mine[-1] <= slide["start"] + slide["duration"]


def _preview(tmp_path, driver, monkeypatch):
    from eumolpus.preview import preview

    monkeypatch.setenv("EUMOLPUS_PREVIEW_DRIVER", driver)
    lesson = read_lesson(PATTERNS)
    tl = estimate(lesson)
    return preview(lesson, tl, PATTERNS.parent, tmp_path / "preview", width=480, per_slide=2)


def test_preview_renders_every_slide_without_a_layout_problem(tmp_path, chromium, monkeypatch):
    pytest.importorskip("PIL")
    res = _preview(tmp_path, "python", monkeypatch)
    assert res.driver == "python" and res.layout == [] and res.errors == []
    assert [p.name for p in res.sheets] == [f"slide-{n:02d}.png" for n in range(1, 18)]
    assert res.overview.exists() and not list((tmp_path / "preview").glob("frame-*"))  # single frames removed
    from PIL import Image

    with Image.open(res.overview) as im:
        assert im.width > 1000 and len(im.convert("L").resize((64, 64)).getcolors(4096)) > 20  # not blank


def test_preview_node_driver_gives_the_same_frames(tmp_path, chromium, monkeypatch):
    """Copilot's sandbox may only have Playwright for Node. Uses the Node package bundled with Python's Playwright."""
    import shutil

    import playwright

    node = shutil.which("node")
    package = Path(playwright.__file__).parent / "driver" / "package"
    if not node or not (package / "index.js").exists():
        pytest.skip("Node.js or Playwright's bundled Node package is missing")
    mods = tmp_path / "node_modules"
    mods.mkdir()
    (mods / "playwright-core").symlink_to(package)
    monkeypatch.chdir(tmp_path)  # the driver looks in ./node_modules
    res = _preview(tmp_path / "node", "node", monkeypatch)
    assert res.driver == "node" and res.layout == [] and res.errors == []
    assert len(res.sheets) == 17


def test_preview_reports_layout_problems(tmp_path, chromium, monkeypatch):
    pytest.importorskip("PIL")
    from eumolpus.preview import preview

    monkeypatch.setenv("EUMOLPUS_PREVIEW_DRIVER", "python")
    html = lesson_html('<h1 style="position:absolute; left:1700px; top:40px; white-space:nowrap">'
                       'A title that runs off the slide</h1><aside data-narration>Hi.</aside>')
    (tmp_path / "l.html").write_text(html)
    lesson = read_lesson(tmp_path / "l.html")
    res = preview(lesson, estimate(lesson), tmp_path, tmp_path / "p", width=320, per_slide=1)
    assert any("A title that runs off the slide" in m for m in res.layout), res.layout


def test_preview_unavailable_without_a_browser(tmp_path, monkeypatch):
    from eumolpus import preview as pv

    def nope(job, runtime_dir):
        raise pv.PreviewUnavailable("no browser")

    monkeypatch.setattr(pv, "_python", nope)
    monkeypatch.setattr(pv, "_node", nope)
    monkeypatch.delenv("EUMOLPUS_PREVIEW_DRIVER", raising=False)
    lesson = read_lesson(PATTERNS)
    with pytest.raises(pv.PreviewUnavailable, match="python: no browser; node: no browser"):
        pv.preview(lesson, estimate(lesson), PATTERNS.parent, tmp_path / "p")


def test_lesson_title_joins_a_heading_across_br():
    lesson = parse_lesson(lesson_html("<h1>Safe<br>lifting</h1><h2>Not this</h2>", "<h2>Second</h2><h3>No</h3>"))
    assert [s.title for s in lesson.slides] == ["Safe lifting", "Second"]


def test_review_catches_delayed_or_chained_overlap_and_storyboard_shows_after():
    s = (
        '<div id="box1" data-step="1" data-enter="slide-up" data-duration="0.6">One</div>'
        '<div id="box2" data-after="box1" data-delay="1.8" data-enter="slide-up" data-duration="0.6">Two</div>'
        '<div id="box3" data-step="2" data-enter="slide-up">Three</div>'
        '<aside data-narration>[click] One two three four five. [click] Next point arrives.</aside>'
    )
    lesson = parse_lesson(lesson_html('<h1 data-enter="fade">T</h1><aside data-narration>Hi.</aside>', s))
    tl = estimate(lesson)
    tips = [str(t) for t in review(lesson, tl)]
    assert any("still animating" in t and "Two" in t for t in tips), tips
    sb = "\n".join(storyboard(tl, lesson))
    assert "after #box1" in sb
    assert sb.index("One") < sb.index("Two")
