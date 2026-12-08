"""Audit items that were fixed without a test of their own, and the last gaps closed after the item-by-item
review of .audit/findings (format, main, anim, voice, studio)."""

import io
import zipfile

import pytest

from slidesync.check import check_source, timing_issues
from slidesync.lesson import parse_lesson
from slidesync.narration import NarrationError, parse_narration
from slidesync.normalize import find_issues, fix_for, spoken
from slidesync.timeline import Settings, build
from slidesync.tts import FakeEngine

from conftest import lesson_html
from test_runtime import SVG, cue, page, seek  # noqa: F401  (page is a fixture)


def msgs(src, level=None):
    return [i.message for i in check_source(src).issues if level is None or i.level == level]


def tl_of(src):
    return build(parse_lesson(src), FakeEngine(), settings=Settings()).timeline


def at(pg, js, t):
    return pg.evaluate(f"(t => {{ slidesync.seek(t); {js} }})", t)


# --- format.md ------------------------------------------------------------------------------------
def test_slide_inside_noscript_is_an_error_and_not_a_slide():  # F2
    src = lesson_html("<h1>a</h1><aside data-narration>A.</aside>").replace(
        "</body>", "<noscript><section data-slide><h1>b</h1></section></noscript></body>")
    assert len(parse_lesson(src).slides) == 1
    assert any("inside <noscript>" in m for m in msgs(src, "error"))


def test_missing_slide_elements_are_reported(tmp_path, chromium):  # F2 (c)
    """A slide in the timeline that the browser never built is named, by layout_issues and so by render."""
    from slidesync.project import Project
    from slidesync.render import layout_issues
    f = tmp_path / "m" / "lesson.html"
    f.parent.mkdir()
    f.write_text(lesson_html("<h1>a</h1><aside data-narration>A.</aside>"))
    p = Project(f.parent)
    tl = tl_of(f.read_text())
    assert not [w for w in layout_issues(p, tl) if "not part of the page" in w]
    ghost = dict(tl["slides"][0], index=1, number=2)  # slide 2: no such <section> in the page
    tl["slides"].append(ghost)
    assert any(w.startswith("[slide 2]") and "not part of the page" in w for w in layout_issues(p, tl))


def test_stage_aspect_and_video_width_limits(tmp_path, monkeypatch):  # F10
    assert any("at most 4 times" in m for m in msgs(lesson_html("<h1>a</h1>", attrs=' data-size="3840x640"'), "error"))
    assert not [m for m in msgs(lesson_html("<h1>a</h1>", attrs=' data-size="3840x960"'), "error")]
    from slidesync.project import Project
    from slidesync.render import RenderError, RenderOptions, render
    f = tmp_path / "wide" / "lesson.html"
    f.parent.mkdir()
    f.write_text(lesson_html("<h1>a</h1><aside data-narration>A.</aside>", attrs=' data-size="3840x960"'))
    with pytest.raises(RenderError, match="8640 px wide"):  # 2160 x 4 = 8640 > 8192: refused before any frame
        render(Project(f.parent), FakeEngine(), tmp_path / "out", RenderOptions(height=2160))


def test_layout_report_small_text_and_edges(page):  # F7, F15.8
    pg, tl = page(lesson_html('<p id="s" style="font-size:14px;position:absolute;left:300px;top:300px">tiny</p>'
                              '<p id="e" style="font-size:40px;position:absolute;left:8px;top:500px;margin:0">edge</p>'
                              '<p id="ok" style="font-size:40px;position:absolute;left:300px;top:700px;margin:0">fine</p>'
                              '<aside data-narration>A sentence long enough.</aside>'))
    kinds = {r["label"]: r["kind"] for r in pg.evaluate("slidesync.layoutReport()")}
    assert kinds.get("tiny") == "small" and kinds.get("edge") == "edge" and "fine" not in kinds


def test_layout_check_from_the_cli(tmp_path, capsys, monkeypatch, chromium):  # F7
    from slidesync import cli
    monkeypatch.setenv("SLIDESYNC_FAKE_TTS", "1")
    f = tmp_path / "l" / "lesson.html"
    f.parent.mkdir()
    f.write_text(lesson_html('<p style="font-size:12px">small print here</p><aside data-narration>Hello there.</aside>'))
    assert cli.main(["check", "--layout", str(f)]) == 0
    out = capsys.readouterr().out
    assert "small text (12 px)" in out and "CHECK OK" in out


def test_show_and_steps_inside_closed_details_warn():  # F12
    w = msgs(lesson_html('<details><summary>s</summary><p id="c" data-step="1">c</p><p id="d">d</p></details>'
                         '<aside data-narration>A [click] b [show d] c.</aside>'), "warning")
    assert any("[show d]" in m and "not displayed" in m for m in w)
    assert any("data-step" in m and "closed <details>" in m for m in w)


def test_bad_cue_id_names_the_rules():  # F11
    with pytest.raises(NarrationError, match="start with a letter"):
        parse_narration("Look [show 1a] here.")
    with pytest.raises(NarrationError, match="needs the id"):
        parse_narration("Look [show] here.")


def test_cue_pulled_before_the_slide_start_warns():  # F6
    tl = tl_of(lesson_html('<p id="a">a</p><aside data-narration>[show a -9] Hello there.</aside>'))
    assert tl["slides"][0]["cues"][0]["time"] == 0 and tl["slides"][0]["cues"][0]["early"] < 0
    assert any("before the slide starts" in i.message for i in timing_issues(tl))


def test_katex_markup_warns():  # F13
    w = msgs(lesson_html('<span class="katex"><span class="katex-mathml">x2</span>x2</span>'
                         '<aside data-narration>x.</aside>'), "warning")
    assert any("KaTeX/MathJax" in m for m in w)


def test_parent_out_before_child_step_warns():  # F5 (second half)
    w = msgs(lesson_html('<div data-step="1" data-out="2"><p data-step="3">c</p></div><p data-step="2">x</p>'
                         '<aside data-narration>a [click] b [click] c [click] d.</aside>'), "warning")
    assert any("after its parent" in m and "never shows" in m for m in w)


def test_focus_after_the_element_left_warns():  # F8
    w = msgs(lesson_html('<p id="a" data-step="1" data-out="2">a</p><p data-step="2">b</p>'
                         '<aside data-narration>a [click] b [click] c [focus a] d.</aside>'), "warning")
    assert any("after the element has left" in m for m in w)


def test_tiny_focus_target_does_not_zoom(page):  # F8 runtime
    pg, tl = page(lesson_html('<span id="z" style="display:inline-block;width:1px;height:1px"></span><p>t</p>'
                              '<aside data-narration>Look [focus z] at this for a moment please now.</aside>'))
    tr = at(pg, "return getComputedStyle(document.querySelector('[data-ss-slide]').firstElementChild || document.body).transform;",
            cue(tl, 0, 0) + 1.2)
    assert tr in ("none", "matrix(1, 0, 0, 1, 0, 0)")


def test_second_enter_of_step_and_show_is_dropped():  # F9
    tl = tl_of(lesson_html('<p id="a" data-step="1">a</p><aside data-narration>x [click] y [show a] z.</aside>'))
    events = tl["slides"][0]["elements"][0]["events"]
    assert [e["type"] for e in events] == ["enter"]


def test_unmark_unknown_id_is_an_error():  # F15.7
    assert any("no element" in m for m in msgs(lesson_html('<p id="a">a</p><aside data-narration>x [unmark zz] y.</aside>'), "error"))


def test_focus_spotlight_covers_the_children(page):  # M5
    pg, tl = page(lesson_html('<span id="f" style="font-size:40px">1 <span style="display:inline-block;height:160px;'
                              'vertical-align:middle;width:40px;background:#000"></span></span>'
                              '<aside data-narration>Look [focus f] at this fraction for a moment please.</aside>'))
    t = cue(tl, 0, 0) + 1.5
    dim = at(pg, "const d = document.querySelector('.ss-dim'); return [parseFloat(d.style.top), parseFloat(d.style.height)];", t)
    assert dim[1] >= 160  # the bright area is at least as tall as the tallest child (not just the text line)


# --- anim.md --------------------------------------------------------------------------------------
def test_box_mark_ring_is_not_dimmed_under_focus(page):  # A12
    pg, tl = page(lesson_html('<p id="b" style="display:inline-block;font-size:40px;margin:300px">boxed</p>'
                              '<aside data-narration>Look [focus b] at [mark b] this word for a moment please now.</aside>'))
    s = tl["slides"][0]
    t = s["marks"][0]["start"] + 1.0
    pad = at(pg, "return parseFloat(document.querySelector('.ss-dim').style.left);", t)  # the dim hole uses a fixed 22 px pad in slide pixels (ring: 14 px + 2.5 px stroke)
    box = pg.evaluate("() => { const r = document.getElementById('b'); return r.offsetLeft; }")
    assert box - pad >= 17


def test_pop_overshoots_and_settles(page):  # A16b
    pg, tl = page(lesson_html('<p id="p" data-step="1" data-enter="pop" style="display:inline-block">Pop</p>'
                              '<aside data-narration>Look at [click] this word for a moment please.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    w = lambda f: at(pg, "return document.getElementById('p').getBoundingClientRect().width;", ev["start"] + ev["duration"] * f)
    end = w(1.05)
    assert max(w(f) for f in (0.5, 0.6, 0.7, 0.8)) > end * 1.01 and abs(w(1.2) - end) < 0.5


def test_exits_are_shorter_and_accelerate(page):  # A16c
    pg, tl = page(lesson_html('<p id="p" data-step="1" data-out="2" data-enter="fade">a</p><p data-step="2">b</p>'
                              '<aside data-narration>Look [click] at this [click] and that for a while please.</aside>'))
    enter, exit_ = tl["slides"][0]["elements"][0]["events"]
    assert exit_["duration"] == pytest.approx(enter["duration"] * 0.65, abs=0.01)
    op = lambda f: at(pg, "return +getComputedStyle(document.getElementById('p')).opacity;", exit_["start"] + exit_["duration"] * f)
    assert op(0.25) > 0.75  # slow start: still mostly there a quarter of the way in


def test_lesson_css_animation_starts_after_the_transition(page):  # A8 runtime side
    head = "<style>@keyframes mv{from{transform:translateX(0)}to{transform:translateX(500px)}} #m{animation:mv 1s linear both}</style>"
    pg, tl = page(lesson_html("<p>one</p><aside data-narration>First slide here.</aside>",
                              '<p id="m" style="display:inline-block">m</p><aside data-narration>Second slide here.</aside>',
                              head=head, attrs=' data-transition="fade" data-transition-duration="1"'))
    s2 = tl["slides"][1]
    x = lambda t: at(pg, "return new DOMMatrix(getComputedStyle(document.getElementById('m')).transform).m41;", t)
    assert x(s2["start"] + 0.5) == pytest.approx(0, abs=2)  # still waiting under the transition
    assert x(s2["start"] + 1.25) == pytest.approx(125, abs=15)


def test_focus_follows_a_moving_element(page):  # A3 (focus)
    head = "<style>@keyframes mv{from{transform:translateX(0)}to{transform:translateX(600px)}} #m{animation:mv 6s linear both;display:inline-block}</style>"
    pg, tl = page(lesson_html('<p id="m" style="margin-left:700px">moving</p><aside data-narration>Look at this [focus m] one as it moves along the line slowly.</aside>',
                              head=head))
    f = tl["slides"][0]["focus"][0]
    cx = lambda t: at(pg, "const r = document.getElementById('m').getBoundingClientRect(); return r.left + r.width / 2;", t)
    a, b = cx(f["start"] + 1.0), cx(f["start"] + 2.5)
    # In 1.5 s it moves 150 slide px, 300 px on screen at 2x; the camera follows, so on screen it barely moves.
    assert abs(b - a) < 60, (a, b)


def test_draw_keeps_dashes_while_drawing_and_labels_fade_on_exit(page):  # A4, A5, A6
    pg, tl = page(lesson_html(SVG.format('<g id="g" data-step="1" data-out="2" data-enter="draw" data-exit="draw">'
                                         '<line id="l" x1="10" y1="10" x2="700" y2="10" stroke="#000" stroke-width="4" stroke-dasharray="20 10"/>'
                                         '<rect id="r" x="10" y="100" width="200" height="100" fill="#f00" stroke="none"/>'
                                         '<text id="t" x="10" y="300">label</text></g>') + '<p data-step="2">x</p>'
                              '<aside data-narration>Look [click] at the drawing for a while now [click] and then the rest.</aside>'))
    enter, exit_ = tl["slides"][0]["elements"][0]["events"]
    mid = enter["start"] + enter["duration"] * 0.5
    # A4: the dash pattern is still there halfway (drawn through a clip, not by rewriting the dasharray)
    assert at(pg, "return getComputedStyle(document.getElementById('l')).strokeDasharray;", mid).replace("px", "").replace(",", " ").split()[:2] == ["20", "10"]
    # A6: a fill-only shape fades in over the whole draw (partly visible halfway, not invisible for 60 %)
    fo = at(pg, "const s = getComputedStyle(document.getElementById('r')); return +s.fillOpacity * +s.opacity;", mid)
    assert 0 < fo < 1, fo
    # A5: the label fades out on exit (partly visible halfway through the exit)
    lab = [at(pg, "return +getComputedStyle(document.getElementById('t')).opacity;", exit_["start"] + exit_["duration"] * f)
           for f in (0.0, 0.2, 0.6)]
    assert lab[0] == 1 and 0 < lab[1] < 1 and lab[2] == 0, lab


def test_defs_and_empty_type_warn():  # A10, A2
    w = msgs(lesson_html(SVG.format('<defs><path id="p" d="M0 0L9 9" data-enter="fade"/></defs>'
                                    '<text id="t" data-enter="type"></text>') + '<aside data-narration>x.</aside>'), "warning")
    assert any("<defs>" in m for m in w) and any("type" in m and "text" in m for m in w)


@pytest.mark.parametrize("ease", ["spring", "elastic", "back"])
def test_overshooting_eases(page, ease):  # P1
    pg, tl = page(lesson_html(f'<p id="p" data-step="1" data-enter="slide-left" data-ease="{ease}" data-duration="1" '
                              'style="display:inline-block">a</p><aside data-narration>Look at [click] this word for a moment please.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    x = lambda f: at(pg, "return new DOMMatrix(getComputedStyle(document.getElementById('p')).transform).m41;", ev["start"] + f)
    path = [x(f / 20) for f in range(1, 20)]
    assert min(path) < -1 and abs(x(1.05)) < 0.5  # passes its place (moves past 0 to the left), then settles


def test_stagger_of_picks_the_descendants(page):  # P2 data-stagger-of
    pg, tl = page(lesson_html('<div id="d" data-step="1" data-stagger="0.4" data-stagger-of="li"><ul><li id="a">a</li><li id="b">b</li></ul></div>'
                              '<aside data-narration>Look at [click] these words for a moment please now.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    op = lambda i, t: at(pg, f"return +getComputedStyle(document.getElementById('{i}')).opacity;", t)
    t = ev["start"] + 0.3
    assert op("a", t) > 0.3 and op("b", t) == 0


def test_long_stagger_fits_in_1_5_seconds(page):  # P2 cap
    items = "".join(f"<li>{i}</li>" for i in range(30))
    tl = tl_of(lesson_html(f'<ul data-step="1" data-stagger="0.2">{items}</ul><aside data-narration>See [click] this.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    assert ev["span"] == pytest.approx(ev["duration"] + 1.5, abs=0.01)  # 29 gaps of 0.2 s would be 5.8 s
    tl2 = tl_of(lesson_html(f'<ul data-step="1" data-stagger="0.2" data-stagger-max="10">{items}</ul><aside data-narration>See [click] this.</aside>'))
    assert tl2["slides"][0]["elements"][0]["events"][0]["span"] == pytest.approx(ev["duration"] + 5.8, abs=0.01)
    pg, tl = page(lesson_html(f'<ul data-step="1" data-stagger="0.2">{items.replace("<li>29", "<li id=z>29")}</ul>'
                              '<aside data-narration>See [click] this for a moment please.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    assert at(pg, "return +getComputedStyle(document.getElementById('z')).opacity;", ev["start"] + ev["span"] + 0.05) == 1


def test_words_highlight_colours_the_newest_word(page):  # P11
    pg, tl = page(lesson_html('<p id="p" data-step="1" data-enter="words-highlight">one two three four five six</p>'
                              '<aside data-narration>Look at [click] these words for a moment please.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    cols = at(pg, "return Array.from(document.querySelectorAll('#p ss-w')).map(w => getComputedStyle(w).color + '|' + getComputedStyle(w).backgroundColor + '|' + getComputedStyle(w).opacity);",
              ev["start"] + ev["duration"] * 0.5)
    shown = [c for c in cols if not c.endswith("|0")]
    assert 0 < len(shown) < len(cols) and len({c.rsplit("|", 1)[0] for c in shown}) > 1  # the newest one looks different


def test_flash_tints_the_element(page):  # P3
    pg, tl = page(lesson_html('<p id="p" style="display:inline-block">Hi</p>'
                              '<aside data-narration>Look at [flash p] this word for a moment please.</aside>'))
    t = cue(tl, 0, 0)
    look = lambda t: at(pg, "const s = getComputedStyle(document.getElementById('p')); return [s.backgroundColor, s.boxShadow, s.filter, s.color].join('|');", t)
    assert look(t + 0.3) != look(t - 0.1) and look(t + 2) == look(t - 0.1)


def test_count_exit_counts_down(page):  # P5
    pg, tl = page(lesson_html('<p id="c" data-step="1" data-out="2" data-enter="count" data-exit="count">$1,250 k</p><p data-step="2">x</p>'
                              '<aside data-narration>Look [click] at the number for a while now [click] and then the rest.</aside>'))
    enter, exit_ = tl["slides"][0]["elements"][0]["events"]
    txt = lambda t: at(pg, "return document.getElementById('c').textContent;", t)
    assert txt(enter["start"] + enter["duration"] + 0.1) == "$1,250 k"
    mid = txt(exit_["start"] + exit_["duration"] * 0.5)
    assert mid.startswith("$") and mid.endswith(" k") and 0 < int(mid[1:-2].replace(",", "")) < 1250


def test_svg_wipe_has_a_soft_edge(page):  # A16e
    pg, tl = page(lesson_html(SVG.format('<rect id="r" x="0" y="0" width="800" height="200" fill="#000" data-step="1" data-enter="wipe"/>')
                              + '<aside data-narration>Look at [click] this shape for a moment please.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    t = ev["start"] + ev["duration"] * 0.5
    assert at(pg, "return document.getElementById('r').getAttribute('mask');", t).startswith("url(#ss-wipe-")
    pg.evaluate("t => slidesync.seek(t)", t)
    shot = pg.screenshot(clip={"x": 0, "y": 50, "width": 800, "height": 1})
    from PIL import Image
    row = list(Image.open(io.BytesIO(shot)).convert("L").tobytes())
    greys = [v for v in row if 20 < v < 235]
    assert len(greys) >= 20  # a soft gradient edge, not a hard cut (that would have no greys)
    assert at(pg, "return document.getElementById('r').getAttribute('mask');", ev["start"] + ev["duration"] + 0.05) is None


# --- voice.md -------------------------------------------------------------------------------------
def test_spaced_fraction_and_decimal_comma():  # V1/V4, N1
    assert spoken("1 / 3 of it") == "one third of it"
    assert spoken("1,5 kg") == "1,5 kg" and spoken("1,5 kg", decimal=",") == "1 point 5 kg"
    assert spoken("1.000 Euro", decimal=",") == "1000 Euro"
    assert find_issues("1,5 kg") and not find_issues("1,5 kg", ",")
    tl = tl_of(lesson_html("<h1>x</h1><aside data-narration>It weighs 1,5 kg.</aside>", attrs=' data-decimal=","'))
    assert tl["slides"][0]["decimal"] == ","
    from slidesync.subtitles import cues
    assert "1 point 5" in cues(tl, "spoken")[0][2] and "1,5" in cues(tl, "written")[0][2]
    assert not [m for m in msgs(lesson_html("<h1>x</h1><aside data-narration>It weighs 1,5 kg.</aside>",
                                            attrs=' data-decimal=","'), "warning") if "1,5" in m]
    assert any("data-decimal" in m for m in msgs(lesson_html("<h1>x</h1>", attrs=' data-decimal=";"'), "error"))


def test_speed_in_mid_sentence_warns():  # T1 (checker warning)
    w = msgs(lesson_html("<h1>x</h1><aside data-narration>And the [speed 0.8] middle [/speed] of it.</aside>"), "warning")
    assert any("middle of a sentence" in m for m in w)
    w = msgs(lesson_html("<h1>x</h1><aside data-narration>Done. [speed 0.8] Slow one. [/speed] Back.</aside>"), "warning")
    assert not any("middle of a sentence" in m for m in w)


def test_speech_issues_carry_a_fix():  # C1
    res = check_source(lesson_html("<h1>x</h1><aside data-narration>It weighs 1,5 kg and lasts 3-5 days.</aside>"))
    fixes = [i.fix for i in res.issues if i.fix]
    assert {f["text"] for f in fixes} == {"1.5", "3 to 5"}
    raw = parse_lesson(lesson_html("<h1>x</h1><aside data-narration>It weighs 1,5 kg and lasts 3-5 days.</aside>"))
    s = raw.slides[0]
    narr = raw.narration_raw(s)
    for f in fixes:
        assert narr[f["start"]:f["end"]] in ("1,5", "3-5")
    assert fix_for("1,5") == "1.5" and fix_for("3/2/2020") is None


def test_words_tab_lists_single_letter_variables():  # W1
    from slidesync.terms import find_terms
    found = {(t.text, t.kind) for t in find_terms(parse_lesson(lesson_html(
        "<h1>x</h1><aside data-narration>Let x be the count and B the event. I think a is fine.</aside>")))}
    assert ("x", "symbol") in found and ("B", "symbol") in found
    assert not any(t in ("a", "I") for t, _ in found)


# --- studio.md ------------------------------------------------------------------------------------
def test_large_zip_entries_go_to_disk_not_memory():  # S8
    from slidesync.server.library import Blob, read_upload
    big = bytes(range(256)) * (40 * 1024)  # 10 MB
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("lesson.html", lesson_html("<h1>a</h1>"))
        z.writestr("media/big.bin", big)
    buf.seek(0)
    pkg = read_upload("l.zip", buf)  # a file object, like Starlette's spooled upload
    blob = pkg.files["media/big.bin"]
    assert isinstance(blob, Blob) and blob.size == len(big) and blob.f._rolled  # spilled to a temporary file
    assert blob == big


def test_layout_report_catches_a_css_loop_swinging_off_stage(page):  # F7 (CSS animations at their extremes)
    head = ("<style>@keyframes swing{0%{transform:translateX(0)}50%{transform:translateX(1700px)}100%{transform:translateX(0)}}"
            "#w{animation:swing 2s linear;display:inline-block;margin-left:200px} p{font-size:40px}</style>")
    pg, tl = page(lesson_html('<p id="w">swinging</p><p id="still" style="margin-left:200px">still</p>'
                              '<aside data-narration>A sentence long enough for the whole swing to play out here.</aside>', head=head))
    rep = pg.evaluate("slidesync.layoutReport()")
    assert [r["label"] for r in rep if r["kind"] == "outside"] == ["swinging"]  # at its end it is back in place
