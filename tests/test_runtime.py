"""The runtime in a real browser: effects, draw, marks, camera, transitions (regressions from the audit)."""

import json

import pytest

from slidesync.lesson import parse_lesson
from slidesync.page import RUNTIME_DIR, build_page, csp, new_nonce
from slidesync.timeline import Settings, build
from slidesync.tts import FakeEngine

from conftest import lesson_html

ORIGIN = "http://lesson.slidesync/"


@pytest.fixture
def page(chromium):
    """open(src) -> (page, timeline): the lesson loaded like the renderer loads it."""
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    browser = pw.chromium.launch()

    def open_(src):
        tl = build(parse_lesson(src), FakeEngine(), settings=Settings()).timeline
        nonce = new_nonce()
        html = build_page(parse_lesson(src), tl, "render", nonce)
        W, H = tl["size"]
        pg = browser.new_page(viewport={"width": W, "height": H})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))

        def route(r):
            rel = r.request.url[len(ORIGIN):] if r.request.url.startswith(ORIGIN) else None
            if rel == "":
                return r.fulfill(body=html, content_type="text/html", headers={"Content-Security-Policy": csp(nonce)})
            if rel and rel.startswith("_ss/"):
                return r.fulfill(path=str(RUNTIME_DIR / rel[4:]))
            return r.abort()

        pg.route("**/*", route)
        pg.goto(ORIGIN)
        pg.evaluate("slidesync.ready")
        assert not errors, errors
        return pg, tl

    yield open_
    browser.close()
    pw.stop()


def seek(pg, t):
    return pg.evaluate("t => slidesync.seek(t)", t)


def cue(tl, slide, k):
    return tl["slides"][slide]["cues"][k]["time"]


SVG = '<svg width="800" height="400" viewBox="0 0 800 400">{}</svg>'


def test_draw_keeps_dashes_fill_opacity_and_shows_labels_last(page):
    pg, tl = page(lesson_html(
        SVG.format('<g data-step="1" data-enter="draw" data-duration="1">'
                   '<line id="ln" x1="10" y1="10" x2="700" y2="10" stroke="red" stroke-width="4" stroke-dasharray="16 10"/>'
                   '<circle id="c" cx="200" cy="200" r="80" fill="red" fill-opacity="0.3"/>'
                   '<text id="lb" x="400" y="300">label</text></g>')
        + '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    t = cue(tl, 0, 0)
    seek(pg, t + 0.1)
    assert float(pg.evaluate("getComputedStyle(document.getElementById('lb')).opacity")) < 0.05
    seek(pg, t + 2)
    st = pg.evaluate("""() => { const l = getComputedStyle(document.getElementById('ln'));
        const c = getComputedStyle(document.getElementById('c'));
        return [l.strokeDasharray, c.fillOpacity, getComputedStyle(document.getElementById('lb')).opacity]; }""")
    assert st[0].replace(",", "").split() == ["16px", "10px"]
    assert abs(float(st[1]) - 0.3) < 1e-6
    assert st[2] == "1"


def _center(pg, ident):
    return pg.evaluate(f"""() => {{ const r = document.getElementById('{ident}').getBoundingClientRect();
        return [r.left + r.width / 2, r.top + r.height / 2]; }}""")


@pytest.mark.parametrize("effect", ["pop", "zoom", "grow"])
def test_scale_effects_on_svg_children_grow_in_place(page, effect):
    pg, tl = page(lesson_html(
        SVG.format(f'<circle id="dot" cx="600" cy="300" r="20" fill="gold" data-step="1" data-enter="{effect}"/>')
        + '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    t = cue(tl, 0, 0)
    seek(pg, t + 3)
    end = _center(pg, "dot")
    for dt in (0.05, 0.12, 0.25):
        seek(pg, t + dt)
        x, y = _center(pg, "dot")
        assert abs(x - end[0]) < 2 and abs(y - end[1]) < 2, (dt, (x, y), end)


def test_grow_up_keeps_the_baseline(page):
    pg, tl = page(lesson_html(
        SVG.format('<rect id="bar" x="100" y="100" width="50" height="200" data-step="1" data-enter="grow-up"/>')
        + '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    t = cue(tl, 0, 0)
    seek(pg, t + 3)
    full = pg.evaluate("document.getElementById('bar').getBoundingClientRect().toJSON()")
    seek(pg, t + 0.2)
    half = pg.evaluate("document.getElementById('bar').getBoundingClientRect().toJSON()")
    assert abs(half["bottom"] - full["bottom"]) < 1 and half["height"] < full["height"] * 0.95


def test_type_on_svg_text_stays_visible(page):
    pg, tl = page(lesson_html(
        SVG.format('<text id="tx" x="50" y="100" data-step="1" data-enter="type">c²</text>')
        + '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    seek(pg, cue(tl, 0, 0) + 3)
    assert pg.evaluate("document.getElementById('tx').getBBox().width") > 5


def test_count_up(page):
    pg, tl = page(lesson_html('<p id="n" data-step="1" data-enter="count">Total: 1,250.5 people</p>'
                              '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    t = cue(tl, 0, 0)
    seek(pg, t + 0.3)
    mid = pg.evaluate("document.getElementById('n').textContent")
    assert mid.startswith("Total: ") and mid.endswith(" people") and mid != "Total: 1,250.5 people"
    assert 0 < float(mid.split()[1].replace(",", "")) < 1250.5
    seek(pg, t + 3)
    assert pg.evaluate("document.getElementById('n').textContent") == "Total: 1,250.5 people"


def test_stagger_children_one_after_another(page):
    pg, tl = page(lesson_html('<ul data-step="1" data-enter="fade" data-stagger="0.4"><li id="a">A</li><li id="b">B</li>'
                              '<li id="c">C</li></ul><aside data-narration>Look [click] here and wait a bit longer.</aside>'))
    t = cue(tl, 0, 0)
    seek(pg, t + 0.5)
    op = pg.evaluate("['a','b','c'].map(i => +getComputedStyle(document.getElementById(i)).opacity)")
    assert op[0] == 1 and 0 < op[1] < 1 and op[2] == 0


def test_underline_mark_on_a_fraction_is_one_line(page):
    frac = ('<span style="display:inline-flex;flex-direction:column;vertical-align:middle"><span>1</span>'
            '<span>4</span></span>')
    pg, tl = page(lesson_html(f'<p id="eq" style="font-size:60px">1 + {frac} + {frac}</p>'
                              '<aside data-narration>Look [mark eq] here and wait a bit longer please.</aside>'))
    seek(pg, cue(tl, 0, 0) + 2)
    assert pg.evaluate("document.querySelectorAll('.ss-layer:not(.ss-off) .ss-marks path').length") == 1


def test_mark_follows_an_element_moved_by_css(page):
    head = ("<style>@keyframes mv { to { transform: translateX(500px); } }"
            " #m { width: 100px; height: 100px; animation: mv 1s forwards; }</style>")
    pg, tl = page(lesson_html('<div id="m" data-mark="box"></div>'
                              '<aside data-narration>Wait a little while and then [mark m] look here please.</aside>',
                              head=head))
    seek(pg, cue(tl, 0, 0) + 1.5)
    el = pg.evaluate("document.getElementById('m').getBoundingClientRect().toJSON()")
    mk = pg.evaluate("""() => { const b = document.querySelector('.ss-layer:not(.ss-off) .ss-marks g[opacity="1"]').getBBox();
        return {x: b.x, width: b.width}; }""")
    assert abs((mk["x"] + mk["width"] / 2) - (el["x"] + el["width"] / 2)) < 3


def test_two_focuses_in_a_row_pan_without_a_jump(page):
    pg, tl = page(lesson_html('<p id="a" style="position:absolute;left:100px;top:100px">Alpha</p>'
                              '<p id="b" style="position:absolute;left:1400px;top:800px">Beta</p>'
                              '<aside data-narration>Now [focus a] this one and [focus b] that one, then [unfocus] '
                              'all of it again for a while.</aside>'))
    t0, t1, t2 = cue(tl, 0, 0), cue(tl, 0, 1), cue(tl, 0, 2)
    tf = "() => getComputedStyle(document.querySelector('[data-ss-slide]')).transform"
    mats = []
    t = t0
    while t < t2:
        seek(pg, t)
        m = pg.evaluate(tf)
        mats.append([float(v) for v in m[7:-1].split(",")] if m.startswith("matrix(") else [1, 0, 0, 1, 0, 0])
        t += 1 / 30
    # no frame-to-frame jump of the camera bigger than a fifth of the stage
    jumps = [max(abs(a[4] - b[4]), abs(a[5] - b[5])) for a, b in zip(mats, mats[1:])]
    assert max(jumps) < 1920 / 5, jumps
    # from when the first focus is in until the unfocus: zoomed all the time, also while it pans to b
    zoomed = [m for m, tt in zip(mats, [t0 + i / 30 for i in range(len(mats))]) if tt > t0 + 0.85]
    assert zoomed and all(abs(m[0] - 1) > 0.05 for m in zoomed)


def test_focus_zoom_defaults_to_2x_and_data_zoom(page):
    pg, tl = page(lesson_html('<span id="a" style="font-size:20px">x</span><span id="b" data-zoom="3">y</span>'
                              '<aside data-narration>Now [focus a] this one and wait. Then [focus b] another one.</aside>'))
    tf = "() => new DOMMatrix(getComputedStyle(document.querySelector('[data-ss-slide]')).transform).a"
    seek(pg, cue(tl, 0, 1) - 0.05)
    assert abs(pg.evaluate(tf) - 2) < 1e-3
    seek(pg, tl["duration"] - 0.05)
    assert abs(pg.evaluate(tf) - 3) < 1e-3


def test_slide_in_template_does_not_shift_later_slides(page):
    src = lesson_html('<p>One</p><aside data-narration>First.</aside>',
                      '<p id="three">Three</p><aside data-narration>Third.</aside>').replace(
        "</section>\n<section", '</section>\n<template><section data-slide><p>Hidden</p></section></template>\n<section', 1)
    pg, tl = page(src)
    last = tl["slides"][-1]
    seek(pg, last["start"] + 0.1)
    vis = pg.evaluate("""() => Array.from(document.querySelectorAll('[data-ss-slide]'))
        .filter(s => !s.classList.contains('ss-off')).map(s => s.textContent.trim())""")
    assert vis == ["Three\nThird."] or vis == ["Three Third."] or vis[0].startswith("Three")


def test_slide_hidden_by_lesson_css_is_shown(page):
    pg, tl = page(lesson_html('<p>Visible</p><aside data-narration>Hi.</aside>',
                              head="<style>section[data-slide] { display: none; }</style>"))
    seek(pg, 0.2)
    assert pg.evaluate("getComputedStyle(document.querySelector('[data-ss-slide]')).display") != "none"


def test_smil_is_deterministic(page):
    pg, tl = page(lesson_html(SVG.format('<circle id="c" cx="10" cy="10" r="5">'
                                         '<animate attributeName="cx" from="10" to="410" dur="4s" fill="freeze"/></circle>')
                              + '<aside data-narration>A long sentence to give the slide some time to run.</aside>'))
    vals = []
    for _ in range(3):
        seek(pg, 0.1)
        seek(pg, 1.0)
        vals.append(pg.evaluate("document.getElementById('c').cx.animVal.value"))
    assert len(set(vals)) == 1 and 100 < vals[0] < 120


def test_entrance_waits_for_the_transition(page):
    src = lesson_html('<p>One</p><aside data-narration>First.</aside>',
                      '<h2 id="t" data-enter="fade">Title</h2><aside data-narration>Second slide.</aside>',
                      attrs=' data-transition="fade" data-transition-duration="1"')
    pg, tl = page(src)
    s = tl["slides"][1]
    ev = s["elements"][0]["events"][0]
    assert abs(ev["start"] - (s["start"] + 1.0)) < 1e-3


def test_outgoing_slide_keeps_its_css_loop_running(page):
    head = "<style>@keyframes spin { to { transform: rotate(360deg); } } #sp { width: 50px; height: 50px; animation: spin 2s linear infinite; }</style>"
    src = lesson_html('<div id="sp"></div><aside data-narration>First.</aside>',
                      '<p>Two</p><aside data-narration>Second slide.</aside>',
                      attrs=' data-transition="fade" data-transition-duration="1.5"', head=head)
    pg, tl = page(src)
    s = tl["slides"][1]["start"]
    mats = []
    for dt in (0.1, 0.5, 0.9):
        seek(pg, s + dt)
        mats.append(pg.evaluate("getComputedStyle(document.getElementById('sp')).transform"))
    assert len(set(mats)) == 3


def test_emphasis_pulse(page):
    pg, tl = page(lesson_html('<p id="p" style="display:inline-block">Hi</p>'
                              '<aside data-narration>Look at [pulse p] this word for a moment please.</aside>'))
    t = cue(tl, 0, 0)
    w0 = pg.evaluate("(seek => { slidesync.seek(seek); return document.getElementById('p').getBoundingClientRect().width; })", t - 0.1)
    w1 = pg.evaluate("(seek => { slidesync.seek(seek); return document.getElementById('p').getBoundingClientRect().width; })", t + 0.27)
    w2 = pg.evaluate("(seek => { slidesync.seek(seek); return document.getElementById('p').getBoundingClientRect().width; })", t + 1)
    assert w1 > w0 * 1.08 and abs(w2 - w0) < 0.5


def test_layout_report_ignores_entrances_and_restores_time(page):
    pg, tl = page(lesson_html('<p id="e" data-enter="slide-left" style="position:absolute;right:10px">Edge</p>'
                              '<p id="out" style="position:absolute;left:1900px">Out</p>'
                              '<aside data-narration>A sentence long enough for the entrance.</aside>'))
    seek(pg, 0.05)
    key = seek(pg, 0.05)
    rep = pg.evaluate("slidesync.layoutReport()")
    assert [r["label"] for r in rep if r["kind"] == "outside"] == ["Out"]  # "Edge" is only close to the edge
    assert seek(pg, 0.05) == key


def test_draw_respects_pathlength_and_hides_markers_until_drawn(page):
    pg, tl = page(lesson_html(
        SVG.format('<defs><marker id="ar" markerWidth="10" markerHeight="10" refX="5" refY="5"><path d="M0 0 L10 5 L0 10z"/>'
                   '</marker></defs><line id="ln" x1="10" y1="50" x2="310" y2="50" stroke="black" stroke-width="4" '
                   'pathLength="100" marker-end="url(#ar)" data-step="1" data-enter="draw" data-duration="2"/>')
        + '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    t = cue(tl, 0, 0)
    seek(pg, t + 1)
    st = pg.evaluate("(() => { const s = getComputedStyle(document.getElementById('ln')); return [s.strokeDasharray, s.strokeDashoffset, s.markerEnd]; })()")
    assert st[0].replace(",", "").split() == ["100px", "100px"] and 20 < float(st[1][:-2]) < 80 and st[2] == "none"
    assert pg.evaluate("getComputedStyle(document.querySelector('marker path')).strokeDasharray") == "none"
    seek(pg, t + 3)
    assert pg.evaluate("getComputedStyle(document.getElementById('ln')).markerEnd").startswith("url(")


def test_typed_characters_are_not_spans(page):
    pg, tl = page(lesson_html('<h1 id="h" data-step="1" data-enter="type">Hello <span>world</span></h1>'
                              '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    seek(pg, cue(tl, 0, 0) + 0.2)
    assert pg.evaluate("document.querySelectorAll('#h span').length") == 1
    assert pg.evaluate("document.querySelectorAll('#h ss-ch').length") == 10


def test_box_mark_on_text_hugs_the_text(page):
    pg, tl = page(lesson_html('<p id="p" data-mark="box" style="width:900px;font-size:40px">Short line</p>'
                              '<p id="q" data-mark="box" data-mark-fit="block" style="width:900px;font-size:40px">Short</p>'
                              '<aside data-narration>Look [mark p] here and [mark q] there for a while please.</aside>'))
    seek(pg, tl["duration"] - 0.05)
    ws = pg.evaluate("Array.from(document.querySelectorAll('.ss-layer:not(.ss-off) .ss-marks g')).map(g => g.getBBox().width)")
    assert ws[0] < 400 and ws[1] > 900


def test_slide_on_rotated_group_moves_along_the_stage_axis(page):
    pg, tl = page(lesson_html(
        SVG.format('<g id="g" transform="translate(300,100) rotate(30)" data-step="1" data-enter="slide-up">'
                   '<rect width="80" height="40"/></g>')
        + '<aside data-narration>Look [click] here and wait a bit longer please.</aside>'))
    t = cue(tl, 0, 0)
    seek(pg, t + 3)
    x1, y1 = _center(pg, "g")
    seek(pg, t + 0.1)
    x0, y0 = _center(pg, "g")
    assert abs(x0 - x1) < 1.5 and y0 - y1 > 5


# --- presets 7, 9, 11, 12, 13: [move], [morph], words, [travel], [pan] ---------------------------

def center(pg, sel):
    return pg.evaluate("""s => { const r = document.querySelector(s).getBoundingClientRect();
        return [r.left + r.width / 2, r.top + r.height / 2]; }""", sel)


def test_move_glides_to_the_other_element_and_stays(page):
    pg, tl = page(lesson_html(
        '<div id="a" style="position:absolute;left:100px;top:100px;width:50px;height:50px;background:red"></div>'
        '<div id="b" style="position:absolute;left:900px;top:500px;width:120px;height:120px"></div>'
        '<aside data-narration>Here [move a to b] it goes, and it stays there for a while.</aside>'))
    act = tl["slides"][0]["actions"][0]
    assert act["kind"] == "move" and act["to"] == "b"
    seek(pg, act["start"] - 0.05)
    assert center(pg, "#a") == pytest.approx([125, 125], abs=0.5)
    seek(pg, act["start"] + act["duration"] / 2)
    mid = center(pg, "#a")
    assert 200 < mid[0] < 900 and 150 < mid[1] < 540
    seek(pg, tl["duration"] - 0.05)
    assert center(pg, "#a") == pytest.approx(center(pg, "#b"), abs=0.5)
    seek(pg, 0)  # back before the cue: at its own place again
    assert center(pg, "#a") == pytest.approx([125, 125], abs=0.5)


def test_travel_follows_the_path(page):
    pg, tl = page(lesson_html(
        SVG.format('<path id="road" d="M 100 100 L 700 100" stroke="#ccc" fill="none"/><circle id="c" cx="50" cy="300" r="10"/>')
        + '<aside data-narration>Now [travel c along road] the dot rides along the road to the end.</aside>'))
    act = tl["slides"][0]["actions"][0]
    seek(pg, act["start"] + act["duration"] / 2)  # in-out easing: halfway in time is halfway along
    road = pg.evaluate("() => document.querySelector('#road').getBoundingClientRect().toJSON()")
    x, y = center(pg, "#c")
    assert x == pytest.approx(road["left"] + road["width"] / 2, abs=1) and y == pytest.approx(road["top"], abs=1)
    seek(pg, tl["duration"] - 0.05)
    assert center(pg, "#c")[0] == pytest.approx(road["left"] + road["width"], abs=1)


def test_morph_reshapes_a_path_and_restores_it(page):
    sq, star = "M 100 100 L 300 100 L 300 300 L 100 300 Z", "M 200 80 L 260 320 L 80 170 L 320 170 L 140 320 Z"
    pg, tl = page(lesson_html(
        SVG.format(f'<path id="p" d="{sq}"/><defs><path id="q" d="{star}"/></defs>')
        + '<aside data-narration>A square [morph p to q] becomes a star, slowly and smoothly.</aside>'))
    act = tl["slides"][0]["actions"][0]
    d = "() => document.querySelector('#p').getAttribute('d')"
    seek(pg, act["start"] + act["duration"] / 2)
    mid = pg.evaluate(d)
    assert mid not in (sq, star) and mid.startswith("M") and mid.endswith("Z")
    seek(pg, tl["duration"] - 0.05)
    assert pg.evaluate(d) == star
    seek(pg, 0)
    assert pg.evaluate(d) == sq


def test_words_reveal_one_word_after_another(page):
    pg, tl = page(lesson_html('<p id="w" data-step="1" data-enter="words">one two three four five six</p>'
                              '<aside data-narration>Look [click] at the words appearing one by one now.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    assert ev["effect"] == "words" and 0.5 <= ev["duration"] <= 6
    op = "() => Array.from(document.querySelectorAll('#w ss-w')).map(w => getComputedStyle(w).opacity)"
    seek(pg, ev["start"] + ev["duration"] * 0.45)
    ops = [float(o) for o in pg.evaluate(op)]
    assert len(ops) == 6 and ops[0] == 1 and ops[-1] == 0 and ops == sorted(ops, reverse=True)
    seek(pg, ev["start"] + ev["duration"] + 0.01)
    assert all(float(o) == 1 for o in pg.evaluate(op))
    assert pg.evaluate("() => document.querySelector('#w').textContent") == "one two three four five six"


def test_pan_moves_the_camera_without_dimming_and_hands_over_to_focus(page):
    pg, tl = page(lesson_html('<p id="a" style="width:300px">left</p><p id="b" style="width:300px;margin-left:900px">right</p>'
                              '<aside data-narration>First [pan a] the left one, and then [focus b] the right one here.</aside>'))
    f = tl["slides"][0]["focus"]
    assert [x["dim"] for x in f] == [0, 1] and f[0]["chained"]
    tf = "() => new DOMMatrix(getComputedStyle(document.querySelector('[data-ss-slide]')).transform).a"
    dim = "() => +getComputedStyle(document.querySelector('.ss-dim')).opacity"
    seek(pg, cue(tl, 0, 1) - 0.05)
    assert pg.evaluate(tf) > 1.5 and pg.evaluate(dim) == 0
    seek(pg, tl["duration"] - 0.05)
    assert pg.evaluate(dim) == pytest.approx(1)


def test_stagger_span_is_in_the_timeline(page):
    pg, tl = page(lesson_html('<ul data-step="1" data-stagger="0.2"><li>a</li><li>b</li><li>c</li></ul>'
                              '<aside data-narration>Watch [click] the list come in one item after another.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    assert ev["span"] == pytest.approx(ev["duration"] + 0.4)


# --- the rest of the suggested presets: cue options, in-place effects, read-along, ... -----------

def rect(pg, sel):
    return pg.evaluate("s => document.querySelector(s).getBoundingClientRect().toJSON()", sel)


def test_relative_move_turn_and_scale(page):
    pg, tl = page(lesson_html(
        '<div id="a" style="position:absolute;left:100px;top:100px;width:200px;height:50px;background:red"></div>'
        '<aside data-narration>Go [move a 300,-50 over 0.5] now, then [turn a 90] turn, and then [scale a 2] grow it big.</aside>'))
    acts = tl["slides"][0]["actions"]
    assert [a["kind"] for a in acts] == ["move", "turn", "scale"] and acts[0]["duration"] == 0.5
    seek(pg, acts[1]["start"] - 0.01)
    assert center(pg, "#a") == pytest.approx([500, 75], abs=0.5)
    seek(pg, acts[2]["start"] - 0.01)  # turned a quarter: now tall and narrow, around the same centre
    r = rect(pg, "#a")
    assert r["width"] == pytest.approx(50, abs=1) and r["height"] == pytest.approx(200, abs=1)
    assert center(pg, "#a") == pytest.approx([500, 75], abs=0.5)
    seek(pg, tl["duration"] - 0.05)
    assert rect(pg, "#a")["height"] == pytest.approx(400, abs=1)


def test_in_place_move_morph_and_follow_with_undo(page):
    pg, tl = page(lesson_html(
        '<div id="m" style="position:absolute;left:100px;top:100px;width:40px;height:40px" data-step="1" data-enter="move" '
        'data-move="200,0" data-out="2" data-exit="move"></div>'
        + SVG.format('<polygon id="pg" points="10,10 110,10 110,110 10,110" data-step="1" data-enter="morph" '
                     'data-morph-points="60,0 120,110 0,110" data-out="2" data-exit="morph"/>'
                     '<path id="cv" d="M 200 300 L 600 300" fill="none"/>'
                     '<rect id="d" x="190" y="290" width="20" height="20" data-step="1" data-enter="follow" data-follow="#cv" '
                     'data-follow-rotate="auto"/>')
        + '<p data-step="2">x</p><aside data-narration>Watch [click] them change in place, and then [click] go back slowly now.</aside>'))
    s = tl["slides"][0]
    assert {a["kind"] for a in s["actions"]} == {"move", "morph", "travel"}
    assert all(e["events"] == [] or all(ev["effect"] not in ("move", "morph", "follow") for ev in e["events"]) for e in s["elements"])
    pts = "() => document.querySelector('#pg').getAttribute('points')"
    seek(pg, 0.05)  # visible from the start, unchanged
    assert pg.evaluate("() => getComputedStyle(document.querySelector('#m')).opacity") == "1"
    assert pg.evaluate(pts) == "10,10 110,10 110,110 10,110"
    seek(pg, cue(tl, 0, 1) - 0.05)
    assert center(pg, "#m")[0] == pytest.approx(320, abs=0.5)
    assert len(pg.evaluate(pts).split()) > 50  # resampled triangle
    assert center(pg, "#d")[0] == pytest.approx(rect(pg, "svg")["left"] + 600, abs=1)
    seek(pg, tl["duration"] - 0.05)  # undone at data-out
    assert center(pg, "#m")[0] == pytest.approx(120, abs=0.5)
    assert pg.evaluate(pts) == "10,10 110,10 110,110 10,110"


def test_stagger_from_center_and_group_from(page):
    pg, tl = page(lesson_html('<div id="g" data-step="1" data-enter="grow-up" data-from="0.2" data-stagger="0.3" '
                              'data-stagger-from="center" style="display:flex;align-items:flex-end;height:100px">'
                              + "".join(f'<i style="display:block;width:20px;height:100px"></i>' for _ in range(5))
                              + '</div><aside data-narration>Now [click] the bars grow from the middle out, slowly.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    ops = "() => Array.from(document.querySelectorAll('#g i')).map(i => +getComputedStyle(i).opacity)"
    seek(pg, ev["start"] - 0.05)  # before its step: hidden, although it starts at 20 %
    assert pg.evaluate(ops) == [0, 0, 0, 0, 0]
    seek(pg, ev["start"] + 0.31)
    hs = pg.evaluate("() => Array.from(document.querySelectorAll('#g i')).map(i => i.getBoundingClientRect().height)")
    assert hs[2] > hs[1] > 20 and hs[1] == pytest.approx(hs[3])  # middle first, then both neighbours together
    assert pg.evaluate(ops) == [0, 1, 1, 1, 0]
    assert ev["span"] == pytest.approx(ev["duration"] + 0.6)  # three slots: middle, neighbours, ends
    seek(pg, ev["start"] + 0.62)
    assert pg.evaluate(ops) == [1] * 5


def test_count_to_and_decimals_and_emphasis_after_entering(page):
    pg, tl = page(lesson_html('<p id="n" data-step="1" data-enter="count" data-to="2.5" data-decimals="2" '
                              'data-emphasis="pulse">0</p><aside data-narration>See [click] it count and then pulse at the end.</aside>'))
    s = tl["slides"][0]
    ev = s["elements"][0]["events"][0]
    assert s["emphasis"][0]["kind"] == "pulse" and s["emphasis"][0]["start"] == pytest.approx(ev["start"] + ev["duration"])
    seek(pg, ev["start"] + ev["duration"] + 0.01)
    assert pg.evaluate("() => document.querySelector('#n').textContent") == "2.50"


def test_cue_options_focus_zoom_dim_flash_color_and_times(page):
    pg, tl = page(lesson_html('<p id="a" style="width:600px">wide text here</p>'
                              '<aside data-narration>Look [flash a #00ff00 x2] here and then [focus a 1.5 dim=0.5] at it closely.</aside>'))
    s = tl["slides"][0]
    assert s["emphasis"][0]["color"] == "#00ff00" and s["emphasis"][0]["times"] == 2
    assert s["focus"][0]["zoom"] == 1.5 and s["focus"][0]["exact"] and s["focus"][0]["dim"] == 0.5
    seek(pg, tl["duration"] - 0.05)
    tf = "() => new DOMMatrix(getComputedStyle(document.querySelector('[data-ss-slide]')).transform).a"
    assert pg.evaluate(tf) == pytest.approx(1.5, abs=1e-3)
    assert pg.evaluate("() => +getComputedStyle(document.querySelector('.ss-dim')).opacity") == pytest.approx(0.5)


def test_read_along_lights_the_spoken_word(page):
    pg, tl = page(lesson_html('<p id="q">one two three four</p>'
                              '<aside data-narration>[read q] one two three four, and some more words after.</aside>'))
    a = tl["slides"][0]["actions"][0]
    assert [w["i"] for w in a["words"]] == [0, 1, 2, 3]
    w2 = a["words"][2]
    seek(pg, (w2["start"] + w2["end"]) / 2)
    lit = pg.evaluate("() => Array.from(document.querySelectorAll('#q ss-w')).map(w => w.style.backgroundColor !== '')")
    assert lit == [False, False, True, False]
    seek(pg, tl["duration"] - 0.05)
    assert not any(pg.evaluate("() => Array.from(document.querySelectorAll('#q ss-w')).map(w => w.style.backgroundColor !== '')"))


def test_camera_eases_out_during_the_next_transition(page):
    src = lesson_html('<span id="a">zoomed</span><aside data-narration>Stay [focus a] on this until the slide ends.</aside>',
                      '<p>next</p><aside data-narration>Next slide.</aside>', attrs=' data-transition="fade"')
    pg, tl = page(src)
    nxt = tl["slides"][1]
    tf = "() => new DOMMatrix(getComputedStyle(document.querySelectorAll('[data-ss-slide]')[0]).transform).a"
    seek(pg, nxt["start"] - 0.05)
    assert pg.evaluate(tf) > 1.5
    seek(pg, nxt["start"] + nxt["transition"]["duration"] * 0.45)
    assert pg.evaluate(tf) == pytest.approx(1, abs=0.02)


def test_draw_order_and_delay(page):
    pg, tl = page(lesson_html(SVG.format(
        '<g data-step="1" data-enter="draw" data-draw="sequence" data-duration="2">'
        '<line id="l1" x1="0" y1="10" x2="400" y2="10" stroke="red" stroke-width="4" data-draw-order="2"/>'
        '<line id="l2" x1="0" y1="50" x2="400" y2="50" stroke="red" stroke-width="4" data-draw-order="1" data-draw-delay="0.5"/></g>')
        + '<aside data-narration>Watch [click] the lines being drawn in their own order.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    off = "s => +getComputedStyle(document.querySelector(s)).strokeDashoffset.replace('px','')"
    seek(pg, ev["start"] + 0.3)  # waiting: nothing drawn yet
    assert pg.evaluate(off, "#l2") == pytest.approx(400, abs=1) and pg.evaluate(off, "#l1") == pytest.approx(400, abs=1)
    seek(pg, ev["start"] + 1.0)  # l2 (order 1) is being drawn, l1 not yet
    assert 0 < pg.evaluate(off, "#l2") < 400 and pg.evaluate(off, "#l1") == pytest.approx(400, abs=1)


def test_unknown_effect_previews_as_a_fade(page):
    """While the author fixes data-enter="spin" (a check error that blocks rendering), the preview fades it in."""
    pg, tl = page(lesson_html('<p id="p" data-step="1" data-enter="spin">Hi</p>'
                              '<aside data-narration>Look at [click] this word for a moment please.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    assert ev["effect"] == "fade"
    t = cue(tl, 0, 0)
    op = "(t => { slidesync.seek(t); return +getComputedStyle(document.getElementById('p')).opacity; })"
    assert pg.evaluate(op, t - 0.1) == 0
    assert 0 < pg.evaluate(op, ev["start"] + ev["duration"] / 2) < 1
    assert pg.evaluate(op, ev["start"] + ev["duration"] + 0.05) == 1


STYLE = ("(t => { slidesync.seek(t); const s = getComputedStyle(document.getElementById('p'));"
         " return [s.opacity, s.clipPath, s.filter, s.webkitMaskPosition || s.maskPosition].join(' | '); })")


@pytest.mark.parametrize("effect", ["wipe-left", "wipe-right", "wipe-up", "wipe-down", "iris", "blur", "blur-up"])
def test_reveal_presets_play_from_hidden_to_shown(page, effect):
    pg, tl = page(lesson_html(f'<p id="p" data-step="1" data-enter="{effect}" style="display:inline-block">Hello there</p>'
                              '<aside data-narration>Look at [click] this word for a moment please.</aside>'))
    ev = tl["slides"][0]["elements"][0]["events"][0]
    assert ev["effect"] == effect
    before, mid, after = (pg.evaluate(STYLE, t) for t in (ev["start"] - 0.05, ev["start"] + ev["duration"] / 2,
                                                          ev["start"] + ev["duration"] + 0.05))
    assert len({before, mid, after}) == 3, (before, mid, after)  # it changes, and is still changing halfway
    op, clip, blur, mask = after.split(" | ")
    assert op == "1" and blur in ("none", "blur(0px)")  # fully shown, nothing left blurred
    assert clip in ("none", "circle(75% at 50% 50%)")  # the iris circle ends larger than the element's corners
    if effect.startswith("wipe"):  # the visible half of the mask covers the whole element at the end
        assert mask.replace("0px", "0%") == {"wipe-right": "0% 0%", "wipe-left": "100% 0%", "wipe-up": "0% 100%", "wipe-down": "0% 0%"}[effect]


def test_eases_change_the_curve_not_the_end(page):
    def halfway(ease):
        pg, tl = page(lesson_html(f'<p id="p" data-step="1" data-enter="fade" data-ease="{ease}" data-duration="1">a</p>'
                                  '<aside data-narration>Look at [click] this word for a moment please.</aside>'))
        ev = tl["slides"][0]["elements"][0]["events"][0]
        op = "(t => { slidesync.seek(t); return +getComputedStyle(document.getElementById('p')).opacity; })"
        return pg.evaluate(op, ev["start"] + 0.25), pg.evaluate(op, ev["start"] + 1.05)
    q = {e: halfway(e) for e in ("linear", "smooth", "snappy")}
    assert q["linear"][0] == pytest.approx(0.25, abs=0.03)
    assert q["snappy"][0] > q["smooth"][0] > q["linear"][0]  # snappy gets there fastest
    assert all(v[1] == 1 for v in q.values())


def test_shake_moves_and_returns(page):
    pg, tl = page(lesson_html('<p id="p" style="display:inline-block">Hi</p>'
                              '<aside data-narration>Look at [shake p] this word for a moment please.</aside>'))
    t = cue(tl, 0, 0)
    x = "(t => { slidesync.seek(t); return document.getElementById('p').getBoundingClientRect().x; })"
    x0 = pg.evaluate(x, t - 0.1)
    moved = [abs(pg.evaluate(x, t + d) - x0) for d in (0.1, 0.2, 0.3, 0.4)]
    assert max(moved) > 2 and abs(pg.evaluate(x, t + 2) - x0) < 0.5
