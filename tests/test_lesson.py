from slidesync.lesson import is_external, is_local_ref, parse_lesson, read_lesson, set_attr

from conftest import EXAMPLE, lesson_html


def test_example_structure():
    L = read_lesson(EXAMPLE / "lesson.html")
    assert L.title == "Forklift safety basics"
    assert len(L.slides) == 5
    assert L.size == (1920, 1080)
    s2 = L.slides[1]
    assert s2.title == "Check three things before you drive"
    steps = [e for e in s2.elements if e.attr("data-step")]
    assert [e.attr("data-step") for e in steps] == ["1", "2", "3"]
    assert steps[0].label.startswith("1 · Brakes · Press the pedal")
    assert "[click]" in L.narration_raw(s2)
    assert L.slides[2].by_id("truck").tag == "svg"
    assert L.setting(s2, "voice") == "af_heart"


def test_spans_point_at_the_source():
    src = lesson_html('<h2>Hi</h2><p data-step="1" class="x">A</p><aside data-narration> Say [click] it. </aside>')
    L = parse_lesson(src)
    s = L.slides[0]
    p = next(e for e in s.elements if e.tag == "p")
    assert src[p.start:p.end] == '<p data-step="1" class="x">'
    assert src[s.start:s.end] == "<section data-slide>"
    assert L.narration_raw(s) == " Say [click] it. "
    assert src[s.close:s.close + 10] == "</section>"


def test_nested_sections_and_void_tags():
    src = lesson_html('<section><img src="a.png"><br/><p>x</p></section><aside data-narration>Hi.</aside>', "<p>y</p>")
    L = parse_lesson(src)
    assert len(L.slides) == 2
    assert L.narration_raw(L.slides[0]) == "Hi."
    assert [r.url for r in L.resources] == ["a.png"]


def test_set_attr_preserves_everything_else():
    assert set_attr('<p class="a" data-step="1">', "data-duration", "0.8") == '<p class="a" data-step="1" data-duration="0.8">'
    assert set_attr('<p data-duration=1 class="a">', "data-duration", "2") == '<p data-duration="2" class="a">'
    assert set_attr('<p class="a" data-duration="1">', "data-duration", None) == '<p class="a">'
    assert set_attr('<img src="a.png" />', "id", "pic") == '<img src="a.png" id="pic" />'
    assert set_attr('<p title="x &amp; y">', "id", 'a"b') == '<p title="x &amp; y" id="a&quot;b">'


def test_resources_and_urls():
    src = lesson_html('<img src="https://x.org/a.png"><div style="background:url(media/b.png)"></div>',
                      head='<style>@font-face{src:url("fonts/f.woff2")}</style><link rel="stylesheet" href="s.css">')
    L = parse_lesson(src)
    urls = sorted(r.url for r in L.resources)
    assert urls == ["fonts/f.woff2", "https://x.org/a.png", "media/b.png", "s.css"]
    assert is_external("https://x.org/a.png") and is_external("//cdn/x.js")
    assert is_local_ref("media/b.png") and not is_local_ref("data:image/png;base64,xx") and not is_local_ref("#x")


def test_labels_separate_blocks_and_cut_at_words():
    from slidesync.lesson import parse_lesson

    les = parse_lesson(lesson_html(
        '<div data-step="1"><h3>Brakes</h3><p>Press the <b>pedal</b> firmly.</p></div>'
        '<h1>Forklift<br>safety</h1>'
        '<p>Three checks, four rules, and one habit that prevents most accidents.</p>'
        '<aside data-narration>Hi [click] there.</aside>'))
    labels = [e.label for e in les.slides[0].elements]
    assert labels[0] == "Brakes · Press the pedal"  # blocks: " · "; inline <b>: a space (labels stop at 24+ chars)
    assert "Forklift safety" in labels                         # <br> doesn't split a heading
    long = next(x for x in labels if x.startswith("Three"))
    assert long.endswith("…") and len(long) <= 41 and not long[:-1].endswith(" ")


def test_template_content_and_slide_problems():
    src = ('<html><body><section data-slide><template><section data-slide>x</section><p id="t">y</p></template>'
           '<div hidden><p id="h">z</p></div></section></body></html>')
    L = parse_lesson(src)
    s = L.slides[0]
    assert len(L.slides) == 1 and L.problems == [("template-slide", src.index("<section", 30))]
    assert s.by_id("t") is None and s.by_id("h").hidden == "hidden attribute"


def test_element_tree_info():
    L = parse_lesson(lesson_html('<div data-step="1"><p id="p">hi <b>there</b></p></div>'))
    d, p, b = L.slides[0].elements
    assert p.parent == d.key and b.parent == p.key and d.parent is None
    assert "b" in d.desc and p.text.strip() == "hi there"
