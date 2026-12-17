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

SCRIPTS = ROOT / "eumolpus" / "deck"
sys.path.insert(0, str(SCRIPTS))

import analyze  # noqa: E402
import design  # noqa: E402
import direct  # noqa: E402
import pdfimport  # noqa: E402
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
            "bentConnector4", "bentConnector5", "curvedConnector4", "curvedConnector5", "lineInv",
            "flowChartDecision", "can"} <= set(presets.SHAPES)
    for name in presets.SHAPES:
        paths, (l, t, r, b) = presets.draw(name, 300, 100, {})
        assert paths and all(d for d, _, _ in paths) and 0 <= l <= r <= 300 and 0 <= t <= b <= 100, name
    assert geometry.preset("noSuchShape") is None and not geometry.preset("bentConnector5").approximate
    # Exact 4- and 5-segment elbow connectors + zero-length segment deduplication
    b4, _ = presets.draw("bentConnector4", 200, 100, {"adj1": "val 120000", "adj2": "val 40000"})
    assert b4[0][0] == "M0 0L240 0L240 40L200 40L200 100"
    b5, _ = presets.draw("bentConnector5", 200, 100, {"adj1": "val 25000", "adj2": "val 60000", "adj3": "val 75000"})
    assert b5[0][0] == "M0 0L50 0L50 60L150 60L150 100L200 100"
    # Degenerate zero-length bend collapses cleanly so SVG markers keep real tangents
    b3_zero, _ = presets.draw("bentConnector3", 200, 100, {"adj1": "val 100000"})
    assert b3_zero[0][0] == "M0 0L200 0L200 100"
    assert geometry.path_bounds(b4[0][0]) == (0.0, 0.0, 240.0, 100.0)
    assert geometry.reverse_path("M0 0L100 0L100 50") == "M100 50L100 0L0 0"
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
    assert (tmp_path / "l" / "deck_map.json").is_file()


def _mini_pptx(path: Path, slide_xml: str, extra_parts: dict | None = None, slide_rels: str = "") -> Path:
    """Build a minimal valid .pptx archive in pure stdlib for targeted geometry/connector/SmartArt/comment tests."""
    pres = ('<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/>'
            '</p:presentation>')
    pres_rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>'
                 '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/commentAuthors" Target="commentAuthors.xml"/>'
                 '</Relationships>')
    master = ('<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
              'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
              '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
              '<p:grpSpPr/></p:spTree></p:cSld>'
              '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
              'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
              '</p:sldMaster>')
    master_rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                   '</Relationships>')
    layout = ('<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
              'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
              '<p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
              '<p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>')
    layout_rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
                   '</Relationships>')
    s_rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
              + slide_rels + '</Relationships>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ppt/presentation.xml", pres)
        z.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        z.writestr("ppt/slideMasters/slideMaster1.xml", master)
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels)
        z.writestr("ppt/slideLayouts/slideLayout1.xml", layout)
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout_rels)
        z.writestr("ppt/slides/slide1.xml", slide_xml)
        z.writestr("ppt/slides/_rels/slide1.xml.rels", s_rels)
        for k, v in (extra_parts or {}).items():
            z.writestr(k, v)
    return path


def test_connectors_smartart_flipped_groups_and_comments(tmp_path):
    """Verify exact connector routing, stCxn/endCxn snapping & topology, SmartArt scaling+cxnSp, flipped groups,
    upright/flipV text, and PowerPoint review comments."""
    # Scale: 1080 / 6858000 -> 6350 EMU = 1 px
    E = 6350
    slide = f'''<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
        xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
        xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram">
      <p:cSld><p:spTree>
        <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
        <p:grpSpPr/>
        <!-- Connector placed BEFORE boxes in Z-order: stale xfrm (0x0 at wrong spot), glued Box A right -> Box B left -->
        <p:cxnSp>
          <p:nvCxnSpPr>
            <p:cNvPr id="10" name="Stale Elbow"/>
            <p:cNvCxnSpPr><a:stCxn id="2" idx="3"/><a:endCxn id="3" idx="1"/></p:cNvCxnSpPr>
            <p:nvPr/>
          </p:nvCxnSpPr>
          <p:spPr>
            <a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></a:xfrm>
            <a:prstGeom prst="bentConnector3"/>
            <a:ln w="25400"><a:solidFill><a:srgbClr val="112233"/></a:solidFill><a:tailEnd type="triangle"/></a:ln>
          </p:spPr>
        </p:cxnSp>
        <!-- Head-only connector (should reverse path so draw animates tail -> arrowhead) + out-of-box bend -->
        <p:cxnSp>
          <p:nvCxnSpPr>
            <p:cNvPr id="11" name="Loop Back"/>
            <p:cNvCxnSpPr><a:stCxn id="2" idx="2"/><a:endCxn id="3" idx="2"/></p:cNvCxnSpPr>
            <p:nvPr/>
          </p:nvCxnSpPr>
          <p:spPr>
            <a:xfrm><a:off x="{200*E}" y="{200*E}"/><a:ext cx="{300*E}" cy="0"/></a:xfrm>
            <a:prstGeom prst="bentConnector4"><a:avLst><a:gd name="adj1" fmla="val 120000"/><a:gd name="adj2" fmla="val 50000"/></a:avLst></a:prstGeom>
            <a:ln w="19050"><a:solidFill><a:srgbClr val="CC0000"/></a:solidFill><a:headEnd type="triangle"/></a:ln>
          </p:spPr>
        </p:cxnSp>
        <!-- lineInv connector -->
        <p:cxnSp>
          <p:nvCxnSpPr><p:cNvPr id="12" name="Diag Line"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>
          <p:spPr>
            <a:xfrm><a:off x="{100*E}" y="{300*E}"/><a:ext cx="{100*E}" cy="{50*E}"/></a:xfrm>
            <a:prstGeom prst="lineInv"/>
            <a:ln w="12700"><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln>
          </p:spPr>
        </p:cxnSp>
        <!-- Box A at (100, 100, 200x100) -->
        <p:sp>
          <p:nvSpPr><p:cNvPr id="2" name="Box A"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{100*E}" y="{100*E}"/><a:ext cx="{200*E}" cy="{100*E}"/></a:xfrm>
            <a:prstGeom prst="roundRect"/><a:solidFill><a:srgbClr val="E8F0FE"/></a:solidFill></p:spPr>
          <p:txBody><a:bodyPr/><a:p><a:r><a:t>Start</a:t></a:r></a:p></p:txBody>
        </p:sp>
        <!-- Box B at (400, 100, 200x100), flipped vertically with text (text must stay upright, not 180deg!) -->
        <p:sp>
          <p:nvSpPr><p:cNvPr id="3" name="Box B"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm flipV="1"><a:off x="{400*E}" y="{100*E}"/><a:ext cx="{200*E}" cy="{100*E}"/></a:xfrm>
            <a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="FCE8E6"/></a:solidFill></p:spPr>
          <p:txBody><a:bodyPr upright="1"/><a:p><a:r><a:t>Finish</a:t></a:r></a:p></p:txBody>
        </p:sp>
        <!-- Flipped group (flipH=1): child at left=20 in 400w group must mirror to left=280 without CSS scale(-1) on text -->
        <p:grpSp>
          <p:nvGrpSpPr><p:cNvPr id="20" name="Flipped Group"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
          <p:grpSpPr><a:xfrm flipH="1"><a:off x="{100*E}" y="{400*E}"/><a:ext cx="{400*E}" cy="{120*E}"/>
            <a:chOff x="0" y="0"/><a:chExt cx="{400*E}" cy="{120*E}"/></a:xfrm></p:grpSpPr>
          <p:sp>
            <p:nvSpPr><p:cNvPr id="21" name="Inner Card"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
            <p:spPr><a:xfrm><a:off x="{20*E}" y="{10*E}"/><a:ext cx="{100*E}" cy="{80*E}"/></a:xfrm>
              <a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="DDFFDD"/></a:solidFill></p:spPr>
            <p:txBody><a:bodyPr/><a:p><a:r><a:t>Readable</a:t></a:r></a:p></p:txBody>
          </p:sp>
        </p:grpSp>
        <!-- SmartArt frame -->
        <p:graphicFrame>
          <p:nvGraphicFramePr><p:cNvPr id="30" name="Process SmartArt"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>
          <p:xfrm><a:off x="{700*E}" y="{100*E}"/><a:ext cx="{600*E}" cy="{300*E}"/></p:xfrm>
          <a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram">
            <dgm:relIds r:dm="rId2"/>
          </a:graphicData></a:graphic>
        </p:graphicFrame>
      </p:spTree></p:cSld>
    </p:sld>'''
    dgm_data = ('<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
                'xmlns:dsp="http://schemas.microsoft.com/office/drawing/2008/diagram">'
                '<dgm:extLst><dgm:ext><dsp:dataModelExt relId="rId3"/></dgm:ext></dgm:extLst></dgm:dataModel>')
    dgm_draw = f'''<dsp:drawing xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
        xmlns:dsp="http://schemas.microsoft.com/office/drawing/2008/diagram">
      <dsp:spTree>
        <dsp:nvGrpSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvGrpSpPr/></dsp:nvGrpSpPr>
        <dsp:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{600*E}" cy="{300*E}"/>
          <a:chOff x="0" y="0"/><a:chExt cx="{300*E}" cy="{150*E}"/></a:xfrm></dsp:grpSpPr>
        <dsp:sp>
          <dsp:nvSpPr><dsp:cNvPr id="31" name="SA Node 1"/><dsp:cNvSpPr/></dsp:nvSpPr>
          <dsp:spPr><a:xfrm><a:off x="{10*E}" y="{25*E}"/><a:ext cx="{100*E}" cy="{100*E}"/></a:xfrm>
            <a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="EEEEEE"/></a:solidFill></dsp:spPr>
          <dsp:txBody><a:bodyPr/><a:p><a:r><a:t>One</a:t></a:r></a:p></dsp:txBody>
        </dsp:sp>
        <dsp:cxnSp>
          <dsp:nvCxnSpPr><dsp:cNvPr id="32" name="SA Link"/><dsp:cNvCxnSpPr><a:stCxn id="31" idx="3"/><a:endCxn id="33" idx="1"/></dsp:cNvCxnSpPr></dsp:nvCxnSpPr>
          <dsp:spPr><a:xfrm><a:off x="{110*E}" y="{75*E}"/><a:ext cx="{80*E}" cy="0"/></a:xfrm>
            <a:prstGeom prst="straightConnector1"/>
            <a:ln w="19050"><a:solidFill><a:srgbClr val="333333"/></a:solidFill><a:tailEnd type="triangle"/></a:ln>
          </dsp:spPr>
        </dsp:cxnSp>
        <dsp:sp>
          <dsp:nvSpPr><dsp:cNvPr id="33" name="SA Node 2"/><dsp:cNvSpPr/></dsp:nvSpPr>
          <dsp:spPr><a:xfrm><a:off x="{190*E}" y="{25*E}"/><a:ext cx="{100*E}" cy="{100*E}"/></a:xfrm>
            <a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="EEEEEE"/></a:solidFill></dsp:spPr>
          <dsp:txBody><a:bodyPr/><a:p><a:r><a:t>Two</a:t></a:r></a:p></dsp:txBody>
        </dsp:sp>
      </dsp:spTree>
    </dsp:drawing>'''
    authors = ('<p:cmAuthorLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
               '<p:cmAuthor id="1" name="Alex Reviewer" initials="AR"/></p:cmAuthorLst>')
    comments = ('<p:cmLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                '<p:cm authorId="1" idx="1"><p:text>Animate Box A before Box B!</p:text></p:cm></p:cmLst>')
    s_rels = (
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/diagramData" Target="../diagrams/data1.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.microsoft.com/office/2007/relationships/diagramDrawing" Target="../diagrams/drawing1.xml"/>'
        '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="../comments/comment1.xml"/>'
    )
    deck = _mini_pptx(tmp_path / "diag.pptx", slide, {
        "ppt/diagrams/data1.xml": dgm_data,
        "ppt/diagrams/drawing1.xml": dgm_draw,
        "ppt/commentAuthors.xml": authors,
        "ppt/comments/comment1.xml": comments,
    }, slide_rels=s_rels)

    out_dir = tmp_path / "out"
    r = subprocess.run([sys.executable, str(SCRIPTS / "pptx_to_lesson.py"), str(deck), "--out", str(out_dir)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    html_src = (out_dir / "lesson.html").read_text(encoding="utf-8")
    conv_txt = (out_dir / "conversion.txt").read_text(encoding="utf-8")
    dmap = json.loads((out_dir / "deck_map.json").read_text(encoding="utf-8"))

    # 1. Stale 0x0 connector snapped to exact Box A right (300,150) -> Box B left (400,150)
    assert 'id="s1-stale-elbow" style="left:300px;top:150px;width:100px;height:0px"' in html_src
    # 2. Connector topology & comments appear in conversion.txt and deck_map.json
    assert "connects #s1-box-a [right] -> #s1-box-b [left]" in conv_txt
    assert "Comment: Alex Reviewer: Animate Box A before Box B!" in conv_txt
    assert dmap["slides"][0]["comments"] == ["Alex Reviewer: Animate Box A before Box B!"]
    assert any(c["from"] == "s1-box-a" and c["to"] == "s1-box-b" for c in dmap["slides"][0]["connections"])
    # 3. headEnd-only connector reversed path so marker-end is used (draws tail -> arrowhead)
    m_loop = re.search(r'id="s1-loop-back".*?</div>', html_src, re.S)
    assert m_loop and 'marker-end="url(#' in m_loop.group(0) and 'marker-start=' not in m_loop.group(0)
    # 4. lineInv rendered as diagonal line (not rectangle!)
    assert 'id="s1-diag-line"' in html_src and 'M0 50L100 0' in html_src
    # 5. flipV shape keeps text upright (no rotate(180deg))
    assert "rotate(180deg)" not in html_src
    # 6. Flipped group mirrored child card to left:280px without CSS scale(-1,1) mirroring the group's text
    assert 'id="s1-inner-card" style="left:280px;top:10px;width:100px;height:80px"' in html_src
    m_grp = re.search(r'<div class="pp" id="s1-flipped-group"[^>]*>(.*?)<div class="pp" id="s1-inner-card"', html_src, re.S)
    assert m_grp and "scale(-1" not in m_grp.group(1)
    # 7. SmartArt applied 2x grpSpPr scaling (10*2=20px, 100*2=200px) AND rendered <dsp:cxnSp> connector!
    assert 'id="s1-sa-node-1" style="left:20px;top:50px;width:200px;height:200px"' in html_src
    assert 'id="s1-sa-link"' in html_src and "connects #s1-sa-node-1 [right] -> #s1-sa-node-2 [left]" in conv_txt
    assert check_file(out_dir / "lesson.html").ok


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


# --- upgraded animations, clustering, DAG ordering, Named Beats, ORDER OK & PDF hybrid -----------------------

def test_pptx_animations_with_after_empty_para_and_chart_series(tmp_path):
    """_animations() preserves click/with/after triggers, empty-paragraph pRg indices, and oleChartEl builds."""
    E = 6350
    slide = f'''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <p:cSld><p:spTree>
        <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
        <p:grpSpPr/>
        <p:sp>
          <p:nvSpPr><p:cNvPr id="10" name="Card"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{100*E}" y="{100*E}"/><a:ext cx="{400*E}" cy="{200*E}"/></a:xfrm>
            <a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="DCE6F1"/></a:solidFill></p:spPr>
          <p:txBody><a:bodyPr/>
            <a:p><a:r><a:t>First bullet</a:t></a:r></a:p>
            <a:p><a:endParaRPr/></a:p>
            <a:p><a:r><a:t>Second bullet after blank line</a:t></a:r></a:p>
          </p:txBody>
        </p:sp>
        <p:sp>
          <p:nvSpPr><p:cNvPr id="11" name="Note"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{600*E}" y="{100*E}"/><a:ext cx="{300*E}" cy="{120*E}"/></a:xfrm>
            <a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="E2EFDA"/></a:solidFill></p:spPr>
          <p:txBody><a:bodyPr/><a:p><a:r><a:t>Follows automatically</a:t></a:r></a:p></p:txBody>
        </p:sp>
      </p:spTree></p:cSld>
      <p:timing><p:tnLst><p:par><p:cTn id="1" nodeType="tmRoot"><p:childTnLst>
        <p:seq><p:cTn id="2" nodeType="mainSeq"><p:childTnLst>
          <p:par><p:cTn id="3"><p:childTnLst>
            <p:par><p:cTn id="4"><p:childTnLst>
              <p:par><p:cTn id="5" presetID="10" presetClass="entr" nodeType="clickEffect">
                <p:childTnLst><p:set><p:cBhvr><p:tgtEl><p:spTgt spid="10">
                  <p:txEl><p:pRg st="2" end="2"/></p:txEl>
                </p:spTgt></p:tgtEl></p:cBhvr></p:set></p:childTnLst>
              </p:cTn></p:par>
              <p:par><p:cTn id="6" presetID="2" presetClass="entr" nodeType="afterEffect">
                <p:stCondLst><p:cond delay="400"/></p:stCondLst>
                <p:childTnLst><p:set><p:cBhvr><p:tgtEl><p:spTgt spid="11"/></p:tgtEl></p:cBhvr></p:set></p:childTnLst>
              </p:cTn></p:par>
            </p:childTnLst></p:cTn></p:par>
          </p:childTnLst></p:cTn></p:par>
        </p:childTnLst></p:cTn></p:seq>
      </p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>
    </p:sld>'''
    deck = _mini_pptx(tmp_path / "anims.pptx", slide)
    res = convert(deck, tmp_path / "out")
    sl = res.slides[0]
    assert len(sl.anim_steps) == 1
    items = sl.anim_steps[0]["items"]
    assert len(items) == 2
    # pRg st=2 maps to the 3rd OOXML paragraph (after empty paragraph at index 1) -> -p2 (not shifted!)
    assert items[0]["targets"] == ["s1-card-p2"] and items[0]["trigger"] == "click"
    assert items[1]["targets"] == ["s1-note"] and items[1]["trigger"] == "after" and items[1]["delay"] == pytest.approx(0.4)


def test_clustering_dag_order_named_beats_chains_and_order_validation(tmp_path):
    """Spatial clustering merges ungrouped cards, DAG sorts right-to-left connectors, and validate_order catches bugs."""
    E = 6350
    # Deliberately place Card A on the RIGHT and Card B on the LEFT connected A -> B so connector DAG overrides X-order!
    # Inside Card A, place an ungrouped icon + text box visually inside Card A's rectangle.
    slide = f'''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <p:cSld><p:spTree>
        <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
        <p:grpSpPr/>
        <p:sp>
          <p:nvSpPr><p:cNvPr id="2" name="Slide Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{80*E}" y="{40*E}"/><a:ext cx="{800*E}" cy="{90*E}"/></a:xfrm><a:prstGeom prst="rect"/></p:spPr>
          <p:txBody><a:bodyPr/><a:p><a:r><a:t>Causal Flow</a:t></a:r></a:p></p:txBody>
        </p:sp>
        <p:sp>
          <p:nvSpPr><p:cNvPr id="10" name="Card A Bg"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{1100*E}" y="{300*E}"/><a:ext cx="{500*E}" cy="{320*E}"/></a:xfrm>
            <a:prstGeom prst="roundRect"/><a:solidFill><a:srgbClr val="DCE6F1"/></a:solidFill></p:spPr>
        </p:sp>
        <p:sp>
          <p:nvSpPr><p:cNvPr id="11" name="Card A Label"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{1140*E}" y="{340*E}"/><a:ext cx="{420*E}" cy="{180*E}"/></a:xfrm><a:prstGeom prst="rect"/></p:spPr>
          <p:txBody><a:bodyPr/><a:p><a:r><a:t>Step One Source</a:t></a:r></a:p></p:txBody>
        </p:sp>
        <p:sp>
          <p:nvSpPr><p:cNvPr id="20" name="Card B"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{200*E}" y="{300*E}"/><a:ext cx="{500*E}" cy="{320*E}"/></a:xfrm>
            <a:prstGeom prst="roundRect"/><a:solidFill><a:srgbClr val="E2EFDA"/></a:solidFill></p:spPr>
          <p:txBody><a:bodyPr/><a:p><a:r><a:t>Step Two Target</a:t></a:r></a:p></p:txBody>
        </p:sp>
        <p:cxnSp>
          <p:nvCxnSpPr><p:cNvPr id="30" name="Flow Arrow"/><p:cNvCxnSpPr><a:stCxn id="10" idx="1"/><a:endCxn id="20" idx="3"/></p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr>
          <p:spPr><a:xfrm><a:off x="{700*E}" y="{460*E}"/><a:ext cx="{400*E}" cy="0"/></a:xfrm>
            <a:prstGeom prst="straightConnector1"/>
            <a:ln w="25400"><a:solidFill><a:srgbClr val="2F5597"/></a:solidFill><a:tailEnd type="triangle"/></a:ln>
          </p:spPr>
        </p:cxnSp>
      </p:spTree></p:cSld>
    </p:sld>'''
    deck = _mini_pptx(tmp_path / "causal.pptx", slide)
    out_dir = tmp_path / "out"
    res = convert(deck, out_dir)
    pack = analyze.build_direction_pack(res, tmp_path / "pack")
    brief = pack["brief"]
    s1 = brief["slides"][0]

    # Card A Bg and Card A Label must be grouped into the SAME cluster
    card_a_cluster = next(c for c in s1["clusters"] if "s1-card-a-bg" in c["member_ids"])
    assert "s1-card-a-label" in card_a_cluster["member_ids"]
    card_b_cluster = next(c for c in s1["clusters"] if "s1-card-b" in c["member_ids"])
    # Connector DAG puts Card A BEFORE Card B even though Card A is on the right!
    order_ids = [c["id"] for c in s1["clusters"]]
    assert order_ids.index(card_a_cluster["id"]) < order_ids.index(card_b_cluster["id"])
    assert any(card_b_cluster["id"] in step.get("chain", []) and "s1-flow-arrow" in step.get("chain", [])
               for step in s1["recommended_flow"])
    assert (tmp_path / "pack" / "direction-pack.zip").is_file()
    assert (tmp_path / "pack" / "lesson-skeleton.html").is_file()
    assert (tmp_path / "pack" / "slides-annotated.png").is_file()

    # Good Named-Beat + Cluster + Chain plan (canonical dict style) passes DESIGN KEPT, ORDER OK, and CHECK OK
    good_plan = {
        "lesson": {"data-fps": "60", "data-transition": "fade"},
        "slides": {
            "1": {
                "beats": {
                    "src": {"show": [card_a_cluster["id"]], "enter": "slide-up"},
                    "flow": {"chain": ["s1-flow-arrow", card_b_cluster["id"]], "enter": "slide-up"},
                },
                "narration": f"Look at the flow. [beat:src] Source starts first, [mark {card_a_cluster['id']}] clearly. [beat:flow] Then it connects to target.",
            }
        },
    }
    html_src = res.html_path.read_text(encoding="utf-8")
    directed, _ = direct.apply(html_src, good_plan, brief=brief)
    assert design.verify(directed) == []
    assert direct.validate_order(directed, brief) == []
    assert 'data-after="s1-flow-arrow"' in directed
    assert 'id="s1-flow-arrow"' in directed and 'data-enter="draw"' in directed
    assert f"[mark {card_a_cluster['anchor_id']}]" in directed
    assert "[beat:" not in directed
    out_html = out_dir / "directed.html"
    out_html.write_text(directed, encoding="utf-8")
    assert check_file(out_html).ok

    # Also verify list-style beats normalization works identically
    list_plan = {
        "slides": {
            "1": {
                "beats": [
                    {"id": "src", "show": [card_a_cluster["id"]], "enter": "slide-up"},
                    {"id": "flow", "chain": ["s1-flow-arrow", card_b_cluster["id"]], "enter": "slide-up"},
                ],
                "narration": "Flow. [beat:src] Source. [beat:flow] Target.",
            }
        }
    }
    list_directed, _ = direct.apply(html_src, list_plan, brief=brief)
    assert design.verify(list_directed) == [] and direct.validate_order(list_directed, brief) == []

    # Bad plan: orphan floating text (label on step 1, background rect on step 2) + connector before source!
    bad_plan = {
        "slides": {
            "1": {
                "elements": {
                    "s1-card-a-label": {"data-step": 1, "data-enter": "fade"},
                    "s1-flow-arrow": {"data-step": 1, "data-enter": "grow-right"},
                    "s1-card-a-bg": {"data-step": 2, "data-enter": "fade"},
                    "s1-card-b": {"data-step": 2, "data-enter": "fade"},
                },
                "narration": "[click] First. [click] Second.",
            }
        }
    }
    bad_html, _ = direct.apply(html_src, bad_plan, brief=brief)
    issues = direct.validate_order(bad_html, brief)
    assert any("s1-card-a-label" in i and "s1-card-a-bg" in i for i in issues), issues
    assert any("s1-flow-arrow" in i and "before its source" in i for i in issues), issues
    assert any("s1-flow-arrow" in i and "draw" in i for i in issues), issues


def test_pdf_guided_cinema_and_hybrid_fallback(tmp_path):
    """PDF Guided Cinema builds valid lessons from slide PNG zips, and hybrid fallback upgrades degraded slides."""
    pytest.importorskip("PIL")
    from PIL import Image

    # Build a 2-page PNG zip acting as a rendered PDF reference
    ref_zip = tmp_path / "slides.zip"
    with zipfile.ZipFile(ref_zip, "w") as z:
        for i, col in enumerate(("#eef4fb", "#fdf3e7"), 1):
            p = tmp_path / f"slide-{i:02d}.png"
            Image.new("RGB", (960, 540), col).save(p)
            z.write(p, f"slide-{i:02d}.png")

    pdf_out = tmp_path / "pdf_lesson"
    pdf_res = pdfimport.convert_pdf(ref_zip, pdf_out)
    assert len(pdf_res.slides) == 2 and pdf_res.source_kind == "pdf"
    pdf_html = pdf_res.html_path.read_text(encoding="utf-8")
    assert design.verify(pdf_html) == []
    assert check_file(pdf_res.html_path).ok

    # Hybrid fallback: create a 1-slide PPTX with a degradation warning (e.g., EMF) and upgrade via ref image
    E = 6350
    slide = f'''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <p:cSld><p:spTree>
        <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
        <p:grpSpPr/>
        <p:sp>
          <p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
          <p:spPr><a:xfrm><a:off x="{80*E}" y="{40*E}"/><a:ext cx="{600*E}" cy="{90*E}"/></a:xfrm><a:prstGeom prst="rect"/></p:spPr>
          <p:txBody><a:bodyPr/><a:p><a:r><a:t>SmartArt Slide</a:t></a:r></a:p></p:txBody>
        </p:sp>
      </p:spTree></p:cSld>
    </p:sld>'''
    deck = _mini_pptx(tmp_path / "degraded.pptx", slide)
    hyb_out = tmp_path / "hyb"
    hyb_res = convert(deck, hyb_out)
    hyb_res.slides[0].slide_warnings.append("a SmartArt diagram had no saved drawing.")
    one_zip = tmp_path / "one.zip"
    with zipfile.ZipFile(one_zip, "w") as z:
        z.write(tmp_path / "slide-01.png", "slide-01.png")
    ref_imgs, fallbacks = pdfimport.hybrid_upgrade_pptx(hyb_res, one_zip, hyb_out, auto_fallback=True)
    assert len(ref_imgs) == 1 and fallbacks == [1]
    assert hyb_res.slides[0].source == "pdf-hybrid"
    upgraded_html = hyb_res.html_path.read_text(encoding="utf-8")
    assert "pdf-fallback-s01.png" in upgraded_html
    assert design.verify(upgraded_html) == []
    assert check_file(hyb_res.html_path).ok
