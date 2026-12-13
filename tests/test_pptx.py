"""The Copilot skill's PowerPoint converter: a deck comes out looking like the deck, and only its direction can
change afterwards (design fingerprint, direct.py, the checker's design guard)."""

import datetime
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from pathlib import Path

import pytest
from conftest import ROOT

SCRIPTS = ROOT / "copilot" / "skills" / "eumolpus-pptx" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import design  # noqa: E402
import direct  # noqa: E402
from pptximport import chart, fonts, geometry, text  # noqa: E402
from pptximport.convert import convert  # noqa: E402
from pptximport.ooxml import A, PptxError  # noqa: E402
from pptximport.styles import Colors, Theme, color_of, css_color  # noqa: E402

from eumolpus.check import check_file  # noqa: E402

DECK = ROOT / "tests" / "fixtures" / "features.pptx"
PPTX_ZIP = ROOT / "copilot" / "upload" / "eumolpus-pptx.zip"
VERIFY_ZIP = ROOT / "copilot" / "upload" / "eumolpus-verify.zip"


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    out = tmp_path_factory.mktemp("deck")
    res = convert(DECK, out)
    return res, Path(res.html_path), Path(res.html_path).read_text(encoding="utf-8")


def fresh(converted, tmp_path) -> Path:
    """A copy of the converted lesson to change."""
    _, html, _ = converted
    shutil.copytree(html.parent, tmp_path / "lesson")
    return tmp_path / "lesson" / "lesson.html"


# --- the pieces -----------------------------------------------------------------------------------------------

def test_preset_shapes_and_formulas():
    from pptximport import presets
    assert {"rect", "roundRect", "rightArrow", "chevron", "star5", "cloud", "wedgeRectCallout", "bentConnector3",
            "flowChartDecision", "can"} <= set(presets.SHAPES)
    for name in presets.SHAPES:
        paths, (l, t, r, b) = presets.draw(name, 300, 100, {})
        assert paths and all(d for d, _, _ in paths) and 0 <= l <= r <= 300 and 0 <= t <= b <= 100, name
    assert geometry.preset("noSuchShape") is None and geometry.preset("bentConnector5").approximate
    rr = geometry.outline(geometry.preset("roundRect"), 6350 * 200, 6350 * 100, 1 / 6350, {"adj": "val 50000"})
    assert rr.paths[0][0].startswith("M50 0") and rr.text_rect[0] == pytest.approx(50 * (1 - 0.5 ** 0.5))
    g = {"w": 1000.0, "h": 500.0, "adj": 25000.0}
    assert geometry.evaluate("*/ w adj 100000", g) == 250
    assert geometry.evaluate("+- w h 100", g) == 1400
    assert geometry.evaluate("?: adj w h", g) == 1000
    assert geometry.evaluate("min w h", g) == 500
    assert geometry.evaluate("sin 100 5400000", g) == pytest.approx(100)  # 90° in 60000ths of a degree
    out = geometry.outline(geometry.RECT, 6350 * 200, 6350 * 100, 1 / 6350)
    assert out.paths and out.paths[0][0].startswith("M0 0")
    assert out.text_rect == (0, 0, 200, 100)


def test_colour_transforms():
    c = Colors(Theme(), {})
    el = ET.fromstring(f'<a:srgbClr xmlns:a="{A[1:-1]}" val="4472C4"><a:lumMod val="75000"/></a:srgbClr>')
    assert css_color(color_of(el, c)) == "#2f5597"  # PowerPoint's "Blue, Accent 1, Darker 25%"
    el = ET.fromstring(f'<a:srgbClr xmlns:a="{A[1:-1]}" val="FF0000"><a:alpha val="50000"/></a:srgbClr>')
    assert css_color(color_of(el, c)) == "rgba(255,0,0,0.500)"


def test_axis_scaling_like_excel():
    assert chart._nice(1.8, 5, 10) == (0, 6, 1)  # 5 % headroom past the largest value
    assert chart._nice(15, 82, 10) == (0, 90, 10)
    assert chart._nice(0, 4, 10) == (0, 4.5, 0.5)


def test_date_fields_show_today_in_the_saved_format():
    day = datetime.date(2026, 3, 7)
    assert text.today_like("12.12.23", "de-DE", day) == "07.03.26"
    assert text.today_like("12/24/2023", "en-US", day) == "03/07/2026"
    assert text.today_like("Dezember 2023", "de-DE", day) == "Dezember 2023"


def test_fonts_stand_in_with_the_same_widths_and_quote_safely():
    book = fonts.FontBook()
    weight, stack = book.use("Calibri", False, False)
    assert stack == "'Calibri', 'Carlito', sans-serif" and weight == 400
    weight, stack = book.use('TWK "Everett" Medium', False, False)
    assert '"' not in stack and weight == 500 and "'Liberation Sans'" in stack
    assert book.metrics("Arial") == fonts.METRICS["liberation sans"]
    assert "NOT AVAILABLE" in "\n".join(book.report())


def test_rejects_what_isnt_a_pptx(tmp_path):
    bad = tmp_path / "deck.pptx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(PptxError):
        convert(bad, tmp_path / "out")
    old = tmp_path / "deck.ppt"
    old.write_bytes(b"\xd0\xcf\x11\xe0")
    r = subprocess.run([sys.executable, str(SCRIPTS / "pptx_to_lesson.py"), str(old)], capture_output=True, text=True)
    assert r.returncode != 0 and ".pptx" in r.stdout + r.stderr


# --- the converted deck ----------------------------------------------------------------------------------------

def test_converted_deck_passes_the_check(converted):
    res, html, _ = converted
    assert len(res.slides) == 5 and res.hidden == [6]  # the hidden slide is left out, like in a slide show
    out = check_file(html)
    assert out.ok, [str(i) for i in out.issues]
    assert not res.warnings, res.warnings  # the default table style is built in


class _Styles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.styles, self.ids = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "style" in a:
            self.styles.append(a["style"])
        if a.get("id"):
            self.ids.append(a["id"])


def test_every_element_is_placed_and_addressable(converted):
    _, _, source = converted
    p = _Styles()
    p.feed(source)
    assert len(p.ids) == len(set(p.ids)), "ids must be unique"
    ids = set(p.ids)
    for ident in ("s1-rounded-rectangle-1", "s2-textbox-1-p1", "s2-textbox-1-p8", "s4-chart-1-s1", "s4-chart-1-s2",
                  "s5-table-2-r1", "s5-table-2-r4", "s5-title-1"):
        assert ident in ids, ident
    # a font name never ends a style attribute early
    for st in p.styles:
        if "font-family" in st:
            assert re.search(r"font-family:'[^']+'", st), st
    for m in re.finditer(r'<div class="pp" id="[^"]+" style="([^"]*)"', source):
        assert all(k in m.group(1) for k in ("left:", "top:", "width:", "height:")), m.group(0)


def test_notes_become_the_narration_draft_without_cues(converted):
    res, _, source = converted
    asides = re.findall(r"<aside data-narration>(.*?)</aside>", source, re.S)
    assert asides[0].strip() == "Twelve shapes, a gradient and an arrow."
    assert "(click)" in asides[4] and "[click]" not in asides[4]  # brackets in notes would be cues
    assert res.slides[4].notes.startswith("These are speaker notes")


def test_report_names_fonts_and_ids(converted, tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPTS / "pptx_to_lesson.py"), str(DECK), "--out", str(tmp_path / "l")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "Calibri: shown as Carlito" in r.stdout and "#s5-table-2 (table)" in r.stdout
    assert (tmp_path / "l" / "conversion.txt").read_text(encoding="utf-8").startswith("CONVERTED 5 slide(s)")


def tiny_font(family: str, typo_metrics: bool) -> bytes:
    """A font file with just the tables the converter reads: name, head, hhea and OS/2."""
    import struct

    names = [(1, family), (2, "Regular")]
    strings = b"".join(n.encode("utf-16-be") for _, n in names)
    records, off = b"", 0
    for nid, n in names:
        records += struct.pack(">HHHHHH", 3, 1, 0x409, nid, len(n) * 2, off)
        off += len(n) * 2
    tables = {
        b"name": struct.pack(">HHH", 0, len(names), 6 + 12 * len(names)) + records + strings,
        b"head": bytes(18) + struct.pack(">H", 1000) + bytes(34),
        b"hhea": bytes(4) + struct.pack(">hh", 900, -300) + bytes(28),
        b"OS/2": bytes(4) + struct.pack(">H", 400) + bytes(56) + struct.pack(">H", 0x80 if typo_metrics else 0x40)
        + bytes(4) + struct.pack(">hh", 800, -250) + bytes(6),
    }
    head = struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0)
    body, offset = b"", 12 + 16 * len(tables)
    for tag, data in tables.items():
        head += struct.pack(">4sLLL", tag, 0, offset + len(body), len(data))
        body += data
    return head + body


def test_font_metrics_like_browsers():
    assert fonts.font_names(tiny_font("Brand Sans", False))[:2] == ("Brand Sans", "Brand Sans")
    assert fonts.font_metrics(tiny_font("Brand Sans", False)) == (0.9, 0.3)  # hhea
    assert fonts.font_metrics(tiny_font("Brand Sans", True)) == (0.8, 0.25)  # USE_TYPO_METRICS: OS/2 typo


def test_font_files_are_embedded(tmp_path):
    (tmp_path / "f").mkdir()
    (tmp_path / "f" / "calibri.ttf").write_bytes(tiny_font("Calibri", True))
    res = convert(DECK, tmp_path / "out", tmp_path / "f")
    html = Path(res.html_path).read_text(encoding="utf-8")
    assert "@font-face" in html and "media/fonts/calibri.ttf" in html
    assert (tmp_path / "out" / "media" / "fonts" / "calibri.ttf").is_file()
    assert res.fonts == ["Calibri: font file included, shown exactly."]
    assert check_file(Path(res.html_path)).ok


# --- keeping the design ----------------------------------------------------------------------------------------

def test_design_fingerprint_ignores_direction_and_catches_design(converted):
    _, _, source = converted
    assert design.verify(source) == []
    directed = source.replace('id="s2-textbox-1-p2"', 'id="s2-textbox-1-p2" data-step="1" data-enter="fade"')
    directed = directed.replace("<aside data-narration>\n", "<aside data-narration>Hello [click] there.\n", 1)
    assert design.verify(directed) == []
    moved = source.replace('id="s1-oval-2" style="left:', 'id="s1-oval-2" style="left:1', 1)
    assert design.verify(moved) == ["slide 1"]
    restyled = source.replace(".pp {", ".pp { color: red;", 1)
    assert design.verify(restyled) and "page" in design.verify(restyled)[0]
    assert design.verify("<html><body></body></html>") is None  # not converted: nothing to keep


def plan_for(tmp_path, plan) -> Path:
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan), encoding="utf-8")
    return p


def test_direct_applies_a_plan_and_keeps_the_design(converted, tmp_path):
    lesson = fresh(converted, tmp_path)
    plan = {"lesson": {"data-transition": "fade"},
            "slides": {"2": {"elements": {"s2-textbox-1-p2": {"data-step": 1, "data-enter": "slide-up"},
                                          "s2-textbox-1-p4": {"data-step": 2}},
                             "wrap": [{"in": "s2-textbox-1-p4", "text": "Second", "id": "s2-second",
                                       "attrs": {"data-mark": "underline"}}],
                             "narration": "Two points. [click] One, [click] two & [mark s2-second] <more>."}}}
    assert direct.main([str(lesson), str(plan_for(tmp_path, plan))]) == 0
    out = lesson.read_text(encoding="utf-8")
    assert design.verify(out) == []
    assert '<html lang="en-US" data-transition="fade"' in out or 'data-transition="fade"' in out.split("<head")[0]
    assert '<span id="s2-second" data-mark="underline">Second</span>' in out
    assert "two &amp; [mark s2-second] &lt;more&gt;." in out
    res = check_file(lesson)
    assert res.ok, [str(i) for i in res.issues]


@pytest.mark.parametrize("plan, message", [
    ({"slides": {"2": {"elements": {"s2-textbox-1-p2": {"style": "color:red"}}}}}, "not a data-* attribute"),
    ({"slides": {"1": {"elements": {"s2-textbox-1-p2": {"data-step": "1"}}}}}, "is on slide 2"),
    ({"slides": {"2": {"elements": {"nope": {"data-step": "1"}}}}}, "no element with id"),
    ({"slides": {"9": {"narration": "x"}}}, "has 5 slide(s)"),
    ({"slides": {"2": {"wrap": [{"in": "s2-textbox-1-p2", "text": "not there", "id": "x1"}]}}}, "in one piece"),
    ({"design": {}}, "unknown key"),
])
def test_direct_refuses_what_would_touch_the_design(converted, plan, message):
    _, _, source = converted
    with pytest.raises(direct.PlanError, match=re.escape(message)):
        direct.apply(source, plan)


def run_skill_checker(tmp_path, *args):
    d = tmp_path / "verify_skill"
    if not d.exists():
        with zipfile.ZipFile(VERIFY_ZIP) as z:
            z.extractall(d)
    r = subprocess.run([sys.executable, "-I", str(d / "scripts" / "check_lesson.py"), *map(str, args)],
                       capture_output=True, text=True, cwd=tmp_path)
    return r.returncode, r.stdout + r.stderr


def test_checker_guards_the_design(converted, tmp_path):
    lesson = fresh(converted, tmp_path)
    code, out = run_skill_checker(tmp_path, lesson, "--no-review")
    assert code == 0 and "DESIGN KEPT" in out, out
    lesson.write_text(lesson.read_text(encoding="utf-8").replace("Header 1", "Kopf 1"), encoding="utf-8")
    code, out = run_skill_checker(tmp_path, lesson, "--no-review", "--zip", tmp_path / "l.zip")
    assert code == 1 and "DESIGN CHANGED on slide 5" in out and not (tmp_path / "l.zip").exists(), out
    code, out = run_skill_checker(tmp_path, lesson, "--no-review", "--accept-design")
    assert code == 0 and "DESIGN ACCEPTED" in out, out
    code, out = run_skill_checker(tmp_path, lesson, "--no-review", "--zip", tmp_path / "l.zip")
    assert code == 0 and "DESIGN KEPT" in out
    names = zipfile.ZipFile(tmp_path / "l.zip").namelist()
    assert "lesson.html" in names and any(n.startswith("media/") for n in names)


def test_skill_ships_the_converter():
    with zipfile.ZipFile(PPTX_ZIP) as z:
        names = set(z.namelist())
        skill = z.read("SKILL.md").decode("utf-8")
    for n in ("scripts/pptx_to_lesson.py", "scripts/design.py", "scripts/direct.py", "scripts/pptximport/convert.py",
              "scripts/pptximport/presets.py", "scripts/pptximport/__init__.py", "references/pptx-directing.md"):
        assert n in names, n
    assert not [n for n in names if n.startswith("scripts/") and not n.endswith((".py", ".js", ".cjs"))], \
        "Agent Builder takes only scripts in scripts/"
    assert "DESIGN KEPT" in skill and "pptx_to_lesson.py" in skill and "direct.py" in skill
    instructions = (ROOT / "copilot" / "agent-instructions.txt").read_text(encoding="utf-8")
    assert "eumolpus-pptx" in instructions and "direct.py" in instructions and "DESIGN KEPT" in instructions


def test_direct_wrap_supports_occurrence():
    src = ('<!DOCTYPE html><html><body><section data-slide>'
           '<p id="s1-p1">Step 1 leads to Step 1 repeat.</p>'
           '<aside data-narration>Hi.</aside></section></body></html>')
    out, _ = direct.apply(src, {"slides": {"1": {"wrap": [
        {"in": "s1-p1", "text": "Step 1", "id": "s1-second", "occurrence": 2, "attrs": {"data-mark": "circle"}}
    ]}}})
    assert 'Step 1 leads to <span id="s1-second" data-mark="circle">Step 1</span> repeat.' in out


def test_skill_converts_without_third_party_packages(tmp_path):
    """Copilot's sandbox may lack python-pptx and lxml: the converter needs the standard library only."""
    d = tmp_path / "pptx_skill"
    with zipfile.ZipFile(PPTX_ZIP) as z:
        z.extractall(d)
    r = subprocess.run([sys.executable, "-I", "-S", str(d / "scripts" / "pptx_to_lesson.py"), str(DECK), "--out",
                        str(tmp_path / "l")], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "l" / "lesson.html").is_file()


# --- comparing with the deck -------------------------------------------------------------------------------------

def test_compare_puts_each_slide_next_to_its_reference(converted, tmp_path, chromium):
    pytest.importorskip("PIL")
    from PIL import Image

    from eumolpus.lesson import read_lesson
    from eumolpus.preview import compare, preview
    from eumolpus.review import estimate

    _, html, _ = converted
    lesson = read_lesson(html)
    tl = estimate(lesson)
    shots = preview(lesson, tl, html.parent, tmp_path / "pv", per_slide=1, keep_frames=True)
    ends = {s.slide: s.path for s in shots.shots}  # one shot per slide: its end
    refs = [ends[n] for n in sorted(ends)]
    wrong = tmp_path / "wrong.png"
    Image.new("RGB", Image.open(refs[0]).size, "#ff00ff").save(wrong)
    refs[1] = wrong
    matches = compare(lesson, tl, html.parent, refs, tmp_path / "cmp")
    assert [m.slide for m in matches] == [1, 2, 3, 4, 5]
    assert matches[0].differs < 0.01 and matches[1].differs > 0.5
    assert (tmp_path / "cmp" / "compare.png").is_file() and matches[0].sheet.is_file()
