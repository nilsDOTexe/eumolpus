from eumolpus.check import check_file, check_source, timing_issues

from conftest import EXAMPLE, lesson_html


def messages(src, folder=None, level="error"):
    return [i.message for i in check_source(src, folder).issues if i.level == level]


def test_example_is_clean():
    res = check_file(EXAMPLE / "lesson.html")
    assert res.ok, res.issues
    assert not res.warnings, res.warnings


def test_no_slides():
    assert "No slides found" in messages("<html><body><p>hi</p></body></html>")[0]


def test_click_count_must_match_steps():
    err = messages(lesson_html('<p data-step="1">a</p><p data-step="2">b</p><aside data-narration>x [click] y</aside>'))
    assert any("1 [click] cue(s), but the steps go up to 2" in m for m in err)


def test_step_gaps_and_bad_values():
    err = messages(lesson_html('<p data-step="1">a</p><p data-step="3">b</p><p data-step="x">c</p>'
                               '<aside data-narration>[click] [click] [click]</aside>'))
    assert any("missing 2" in m for m in err)
    assert any('data-step="x"' in m for m in err)


def test_cue_targets_effects_and_numbers():
    err = messages(lesson_html('<p id="a" data-enter="spin" data-duration="-1">a</p>'
                               '<aside data-narration>[show b] [focus a]</aside>'))
    assert any('no element with id="b"' in m for m in err)
    assert any("unknown effect" in m for m in err)
    assert any("data-duration" in m for m in err)


def test_settings_validation():
    err = messages(lesson_html("<aside data-narration>x</aside>", attrs=' data-voice="nobody" data-speed="9"'))
    assert any("unknown voice" in m for m in err) and any("0.5 to 2" in m for m in err)


def test_narration_syntax_error_has_slide_and_line():
    res = check_source(lesson_html("<aside data-narration>\nok\n[clik] x</aside>"))
    e = res.errors[0]
    assert e.slide == 1 and e.line == 5 and "unknown cue" in e.message


def test_files_scripts_and_external_urls(tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "ok.png").write_bytes(b"x")
    src = lesson_html('<img src="media/ok.png"><img src="media/missing.png"><img src="https://x/y.png"><img src="../up.png">'
                      '<video src="media/ok.png"></video><aside data-narration>x</aside>', head="<script>alert(1)</script>")
    err = messages(src, tmp_path)
    warn = messages(src, tmp_path, "warning")
    assert any("File not found: media/missing.png" in m for m in err)
    assert any("inside the lesson folder" in m for m in err)
    assert any("won't load" in m for m in warn)
    assert any("<script> is ignored" in m for m in warn)
    assert any("Videos" in m for m in warn)


def test_missing_narration_is_a_warning():
    res = check_source(lesson_html("<h1>x</h1>"))
    assert res.ok and "No <aside data-narration>" in res.warnings[0].message


def test_timing_issues():
    words = [{"text": "w", "start": i * 0.1, "end": i * 0.1 + 0.1, "p": False} for i in range(30)]
    tl = {"slides": [{"number": 1, "words": words, "pauses": [], "duration": 200}]}
    msgs = [i.message for i in timing_issues(tl)]
    assert any("Fast narration" in m for m in msgs) and any("Long slide" in m for m in msgs)


def sl(body, **kw):
    return lesson_html(body + "<aside data-narration>x</aside>", **kw)


def test_constants_match_timeline():
    from eumolpus import check, timeline
    assert set(check.EFFECT_NAMES) == set(timeline.EFFECTS)
    assert set(check.TRANSITION_NAMES) == set(timeline.TRANSITIONS)
    assert set(check.MARK_NAMES) == set(timeline.MARKS)
    assert set(check.EASE_NAMES) == set(timeline.EASES)


def test_hidden_and_unrendered_slides():
    err = messages('<html><body><section data-slide>a</section><template><section data-slide>b</section></template>'
                   '<div hidden><section data-slide>c</section></div></body></html>')
    assert any("inside <template>" in m for m in err) and any("hidden element" in m for m in err)
    err = messages('<html><body><section data-slide>a<section data-slide>b</section></section></body></html>')
    assert any("can't be nested" in m for m in err)
    warn = messages(sl("x", head="<style>.slide:not(.on){display:none}</style>").replace("<section data-slide", '<section data-slide class="slide"', 1), level="warning")
    assert any("hides slides" in m for m in warn)
    assert any("own display:none" in m for m in messages(lesson_html("x").replace("data-slide", 'data-slide style="display:none"'), level="warning"))


def test_template_content_is_not_slide_content():
    src = sl('<template><p id="t">x</p></template><p id="k">y</p>')
    from eumolpus.lesson import parse_lesson
    assert [e.tag for e in parse_lesson(src).slides[0].elements] == ["template", "p"]


def test_smil_svg_text_type_and_draw_rules():
    warn = messages(sl('<svg><circle><animate attributeName="cx" dur="2s"/></circle>'
                       '<text data-enter="type">a</text><g data-enter="draw"><path/></g></svg>'
                       '<div data-enter="draw">no</div><svg data-enter="draw"><text>t</text></svg>'), level="warning")
    assert any("SMIL" in m for m in warn) and not any("SVG text" in m for m in warn)  # type works on SVG text
    assert sum("draw effect" in m for m in warn) == 2  # the <g> with a path is fine


def test_nesting_steps():
    w = messages(lesson_html('<div data-step="2"><p data-step="1">a</p></div><aside data-narration>[click] [click]</aside>'),
                 level="warning")
    assert any("earlier than its parent" in m for m in w)
    # Child data-enter inside a stepped parent, and child data-step/data-after inside data-stagger
    w2 = messages(lesson_html(
        '<div data-step="1"><p data-enter="fade">inner</p></div>'
        '<ul id="u" data-step="2" data-stagger="0.1"><li data-step="2">a</li><li data-after="u">b</li></ul>'
        '<aside data-narration>[click] one. [click] two.</aside>'
    ), level="warning")
    assert any("animates invisibly at slide start" in m for m in w2)
    assert any("data-stagger" in m for m in w2)


def test_data_after_validation_and_cue_visibility():
    # Missing target, self-reference, and cycle are errors
    err = messages(lesson_html(
        '<p id="a" data-after="missing">a</p>'
        '<p id="b" data-after="b">b</p>'
        '<p id="c" data-after="d">c</p><p id="d" data-after="c">d</p>'
        '<aside data-narration>Hello.</aside>'
    ), level="error")
    assert any('data-after="missing"' in m for m in err)
    assert any("cannot appear after itself" in m for m in err)
    assert any("circular dependency" in m for m in err)

    # Double trigger (data-step + data-after), static anchor, and [pulse]/[flash] before target appears
    warn = messages(lesson_html(
        '<div id="stat">Static</div>'
        '<div id="x" data-step="1" data-after="stat">x</div>'
        '<div id="y" data-step="2">y</div>'
        '<div id="z" data-after="y">z</div>'
        '<aside data-narration>[click] [pulse y] First. [flash z] [click] Second.</aside>'
    ), level="warning")
    assert any("both" in m and "data-after" in m for m in warn)
    assert any("already visible from slide start" in m for m in warn)
    assert any("[pulse y]" in m for m in warn)
    assert any("[flash z]" in m for m in warn)

    # Magic Move incoming target must not have data-after
    mm_warn = messages(lesson_html(
        '<div data-morph-id="box">A</div><aside data-narration>One.</aside>',
        '<div id="lead" data-enter="fade">L</div><div data-morph-id="box" data-after="lead">A</div>'
        '<aside data-narration>Two.</aside>',
    ).replace("<section data-slide><div id=\"lead\"", '<section data-slide data-transition="morph"><div id="lead"'), level="warning")
    assert any("data-morph-id" in m and "data-after" in m for m in mm_warn)


def test_focus_mark_targets():
    w = messages(lesson_html('<p id="a" data-step="1">a</p><p id="b" style="display:none">b</p><details><summary>s</summary>'
                             '<p id="c">c</p></details><aside data-narration>[focus a] [click] [mark b] [mark c]</aside>'),
                 level="warning")
    assert any("[focus a]" in m and "before the element appears" in m for m in w)
    assert any("[mark b]" in m and "not displayed" in m for m in w)
    assert any("[mark c]" in m and "closed <details>" in m for m in w)


def test_duplicate_ids_are_errors_and_double_enter_warns():
    src = lesson_html('<p id="a" data-step="1">x</p><p id="a">y</p><aside data-narration>[click] [show a]</aside>')
    assert any("used twice" in m for m in messages(src))
    assert any("data-step and a [show] cue" in m for m in messages(src, level="warning"))


def test_bare_attributes_and_size():
    assert any("needs a value" in m for m in messages(sl("<p data-step>a</p>")))
    for size, ok in (("1280x720", True), ("4000x100", False), ("1921x1081", False), ("99999x99999", False), ("abc", False)):
        assert (not messages(sl("x", attrs=f' data-size="{size}"'))) == ok, size
    assert any("not 16:9" in m for m in messages(sl("x", attrs=' data-size="1000x1000"'), level="warning"))


def test_greek_in_uppercase_and_latex():
    w = messages(sl('<h2 class="k">angle π</h2>', head="<style>.k{text-transform:uppercase}</style>"), level="warning")
    assert any("Greek" in m for m in w)
    assert any("Greek" in m for m in messages(sl('<p style="text-transform: uppercase">α</p>'), level="warning"))
    assert not any("Greek" in m for m in messages(sl("<p>π</p>"), level="warning"))
    from eumolpus import latex
    w = messages(sl("<p>area is $x^2$</p>"), level="warning")
    assert any("LaTeX" in m for m in w) != latex.available()  # converted to MathML when latex2mathml is there
    assert not any("LaTeX" in m or "formula" in m for m in messages(sl("<p>costs $5 or $10</p>"), level="warning"))
    if latex.available():
        assert any("can't be converted" in m for m in messages(sl(r"<p>broken $\frac{a$</p>"), level="warning"))


def test_ease_zoom_values():
    err = messages(sl('<p data-ease="bouncy" data-zoom="9">a</p>'))
    assert any("data-ease" in m for m in err) and any("data-zoom" in m for m in err)


def test_late_events():
    from eumolpus.check import late_event_issues
    tl = {"slides": [{"number": 1, "start": 0, "duration": 3, "elements": [{"events": [{"start": 50}]}], "focus": [], "marks": []}]}
    assert late_event_issues(tl)


def test_back_to_back_clicks_warn():
    src = lesson_html('<p data-step="1">a</p><p data-step="2">b</p><p data-step="3">c</p>'
                      '<aside data-narration>[click] [click] Two at once. [click] [pause 0.5] [click]</aside>')
    w = [m for m in messages(src, level="warning") if "[click] [click]" in m]
    assert len(w) == 1 and "steps 1 and 2" in w[0]


def test_timing_issues_include_late_events():
    tl = {"slides": [{"number": 1, "start": 0, "duration": 3, "words": [], "pauses": [],
                      "elements": [{"events": [{"start": 9}]}], "focus": [], "marks": []}]}
    assert any("after the slide ends" in i.message for i in timing_issues(tl))


def test_linked_cue_targets():
    err = messages(lesson_html('<p id="a">x</p><svg><path id="p" d="M0 0L9 9"/><circle id="c" r="3"/></svg>'
                      '<aside data-narration>[move a to nope] [morph p to c] [travel a along a]</aside>'))
    assert any('no element with id="nope"' in m for m in err)
    assert any("morph works from one SVG <path>" in m for m in err)
    assert any("travels along an SVG shape" in m for m in err)
    assert not messages(lesson_html('<p id="a" data-enter="words">x y</p><svg><path id="p" d="M0 0L9 9"/></svg>'
                           '<aside data-narration>[travel a along p] [pan a]</aside>'))


def test_latex_becomes_mathml_in_the_page():
    import pytest
    from eumolpus import latex
    if not latex.available():
        pytest.skip("latex2mathml not installed")
    from eumolpus.lesson import parse_lesson
    from eumolpus.page import build_page
    src = sl(r'<p id="f">Sum $\sum_{n=1}^{\infty} \frac{1}{n^2}$ costs $5 or $10</p><code>$a^b$</code>')
    lesson = parse_lesson(src)
    page = build_page(lesson, {"size": [1920, 1080], "duration": 1, "fps": 30, "slides": []}, "render", "n")
    assert page.count("<math") == 1 and "<mfrac>" in page and "costs $5 or $10" in page and ">$a^b$</code>" in page
    assert 'data-ss-el=' in page and lesson.source == src  # keys still stamped, the file is unchanged


def test_extra_attributes():
    err = messages(lesson_html('<div data-enter="move" data-move="x">a</div><p data-enter="morph">b</p>'
                               '<svg><circle id="c" r="3"/><rect data-enter="follow" data-follow="#nope"/></svg>'
                               '<p data-emphasis="wiggle" data-stagger-from="side" data-draw="zigzag" data-decimals="9" '
                               'data-to="abc" data-ease-out="boing">c</p><aside data-narration>x</aside>'))
    for frag in ('data-move="x"', "morph effect works on", 'data-follow="#nope"', "data-emphasis", "data-stagger-from",
                 'data-draw="zigzag"', "data-decimals", 'data-to="abc"', "data-ease-out"):
        assert any(frag in m for m in err), frag
    assert not messages(lesson_html('<div data-step="1" data-enter="move" data-move="10,-5" data-ease="elastic">a</div>'
                                    '<svg><path id="p" d="M0 0L9 9"/><polygon data-step="1" data-enter="morph" '
                                    'data-morph-points="0,0 9,9 0,9" points="0,0 9,0 9,9"/><circle data-step="1" '
                                    'data-enter="follow" data-follow="#p" data-follow-rotate="auto" r="2"/></svg>'
                                    '<aside data-narration>[click] [turn p 45] [scale p 2]</aside>'))


def test_ambient_and_magic_move_validation():
    bad_amb = messages(lesson_html('<div data-ambient="drift">x</div><aside data-narration>Hi.</aside>'))
    assert any('data-ambient="drift"' in m for m in bad_amb)
    ok_amb = messages(lesson_html('<div data-ambient="ken-burns">x</div><aside data-narration>Hi.</aside>'))
    assert not ok_amb

    # Magic Move: duplicate data-morph-id, unmatched morph transition, and hidden incoming target
    dup = messages(lesson_html('<div data-morph-id="a">1</div><div data-morph-id="a">2</div><aside data-narration>Hi.</aside>'),
                   level="warning")
    assert any('data-morph-id="a" is used twice' in m for m in dup)

    unmatched = messages(
        '<!DOCTYPE html><html><body>'
        '<section data-slide><div data-morph-id="a">1</div><aside data-narration>One.</aside></section>'
        '<section data-slide data-transition="morph"><div data-morph-id="b">2</div><aside data-narration>Two.</aside></section>'
        '</body></html>',
        level="warning",
    )
    assert any('no matching data-morph-id' in m for m in unmatched)

    hidden_in = messages(
        '<!DOCTYPE html><html><body>'
        '<section data-slide><div data-morph-id="card">1</div><aside data-narration>One.</aside></section>'
        '<section data-slide data-transition="morph"><div data-morph-id="card" data-step="1">2</div>'
        '<aside data-narration>[click] Two.</aside></section>'
        '</body></html>',
        level="warning",
    )
    assert any('hidden at slide start' in m for m in hidden_in)

    clean = check_source(
        '<!DOCTYPE html><html><body>'
        '<section data-slide><div data-morph-id="card">1</div><aside data-narration>One.</aside></section>'
        '<section data-slide data-transition="morph"><div data-morph-id="card">2</div><aside data-narration>Two.</aside></section>'
        '</body></html>'
    )
    assert clean.issues == []
