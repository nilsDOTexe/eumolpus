from slidesync.check import check_file, check_source, timing_issues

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
