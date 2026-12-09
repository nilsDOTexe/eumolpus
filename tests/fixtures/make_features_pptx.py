"""Writes tests/fixtures/features.pptx, the deck the PowerPoint converter's tests use.

    pip install python-pptx pillow && python tests/fixtures/make_features_pptx.py

It isn't needed to run the tests (the .pptx is committed); run it only to change the deck. Everything in it is
made up and drawn here: shapes, text with bullets and numbering, a picture, a group, dashed lines, four charts,
a table, speaker notes and a hidden slide.
"""
import sys
from pptx import Presentation
from pptx.util import Emu, Pt, Inches
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from PIL import Image, ImageDraw

import io, os
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'features.pptx')
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
blank = prs.slide_layouts[6]

# 1: preset shapes, rotation, flips, fills, outlines
s = prs.slides.add_slide(blank)
kinds = [MSO_SHAPE.ROUNDED_RECTANGLE, MSO_SHAPE.OVAL, MSO_SHAPE.RIGHT_ARROW, MSO_SHAPE.CHEVRON, MSO_SHAPE.STAR_5_POINT,
         MSO_SHAPE.HEXAGON, MSO_SHAPE.ISOSCELES_TRIANGLE, MSO_SHAPE.DONUT, MSO_SHAPE.CLOUD, MSO_SHAPE.HEART,
         MSO_SHAPE.LIGHTNING_BOLT, MSO_SHAPE.BLOCK_ARC]
for i, k in enumerate(kinds):
    x, y = Inches(0.5 + (i % 6) * 2.1), Inches(0.6 + (i // 6) * 2.6)
    sh = s.shapes.add_shape(k, x, y, Inches(1.7), Inches(1.4))
    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor(0x20 + i * 15, 0x60, 0xC0 - i * 8)
    sh.line.color.rgb = RGBColor(0x10, 0x10, 0x10); sh.line.width = Pt(2 + i % 3)
    if i % 4 == 1: sh.rotation = 25
    sh.text_frame.text = k.name.split("_")[0].title()
    sh.text_frame.paragraphs[0].runs[0].font.size = Pt(12)
g = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.5), Inches(6), Inches(5), Inches(1))
g.fill.gradient(); g.fill.gradient_angle = 0
g.fill.gradient_stops[0].color.rgb = RGBColor(0xFF, 0x80, 0x00); g.fill.gradient_stops[1].color.rgb = RGBColor(0x00, 0x40, 0xFF)
g.line.fill.background()
c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(6), Inches(6.2), Inches(12), Inches(6.8))
c.line.width = Pt(3); c.line.color.rgb = RGBColor(0xC0, 0, 0)
ln = c.line._get_or_add_ln(); from lxml import etree
ln.append(etree.SubElement(ln, "{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd", type="triangle"))

# 2: text: bullets, numbering, levels, alignments, autofit, anchors
s = prs.slides.add_slide(blank)
tb = s.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(6), Inches(5.5))
tf = tb.text_frame; tf.word_wrap = True
tf.text = "A heading in bold"; tf.paragraphs[0].runs[0].font.bold = True; tf.paragraphs[0].runs[0].font.size = Pt(32)
for i, (t, lvl) in enumerate([("First point with some longer text that wraps onto a second line", 0), ("Sub point", 1),
                              ("Second point", 0), ("Third point, italic and coloured", 0)]):
    p = tf.add_paragraph(); p.text = t; p.level = lvl
    pPr = p._p.get_or_add_pPr(); pPr.set("marL", str(342900 * (lvl + 1))); pPr.set("indent", "-342900")
    bu = etree.SubElement(pPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}buChar", char="•")
    p.runs[0].font.size = Pt(20)
    if i == 3: p.runs[0].font.italic = True; p.runs[0].font.color.rgb = RGBColor(0x00, 0x80, 0x40)
for i in range(3):
    p = tf.add_paragraph(); p.text = f"Numbered item {i + 1}"
    pPr = p._p.get_or_add_pPr(); pPr.set("marL", "457200"); pPr.set("indent", "-457200")
    etree.SubElement(pPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}buAutoNum", type="arabicPeriod")
    p.runs[0].font.size = Pt(20)
for j, (anchor, align) in enumerate([(MSO_ANCHOR.TOP, PP_ALIGN.LEFT), (MSO_ANCHOR.MIDDLE, PP_ALIGN.CENTER),
                                     (MSO_ANCHOR.BOTTOM, PP_ALIGN.RIGHT)]):
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(7), Inches(0.4 + j * 2.3), Inches(5.8), Inches(2))
    r.fill.solid(); r.fill.fore_color.rgb = RGBColor(0xEE, 0xEE, 0xF4); r.line.color.rgb = RGBColor(0x99, 0x99, 0xAA)
    r.text_frame.text = f"Anchored {anchor.name.lower()}, aligned {align.name.lower()}"
    r.text_frame.vertical_anchor = anchor; r.text_frame.paragraphs[0].alignment = align
    r.text_frame.paragraphs[0].runs[0].font.size = Pt(18); r.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0x20, 0x20, 0x20)
t2 = s.shapes.add_textbox(Inches(0.5), Inches(6.2), Inches(6), Inches(0.9))
t2.text_frame.text = "Underlined, struck and spaced text"; rr = t2.text_frame.paragraphs[0].runs[0]
rr.font.size = Pt(22); rr.font.underline = True; rr._r.get_or_add_rPr().set("spc", "300")

# 3: group, rotated picture with crop, line styles
s = prs.slides.add_slide(blank)
img = Image.new("RGB", (400, 300), "white"); d = ImageDraw.Draw(img)
for k in range(0, 400, 40): d.rectangle([k, 0, k + 20, 300], fill=(30, 120 + k // 4, 200))
d.ellipse([120, 70, 280, 230], fill=(250, 200, 0)); png = io.BytesIO(); img.save(png, "PNG")
pic = s.shapes.add_picture(io.BytesIO(png.getvalue()), Inches(0.5), Inches(0.5), Inches(5), Inches(3.75))
pic.crop_left = 0.1; pic.crop_right = 0.1
pic2 = s.shapes.add_picture(io.BytesIO(png.getvalue()), Inches(6.5), Inches(0.8), Inches(3), Inches(2.25)); pic2.rotation = -12
grp = s.shapes.add_group_shape()
for k in range(3):
    e = grp.shapes.add_shape(MSO_SHAPE.OVAL, Inches(1 + k * 1.5), Inches(5), Inches(1.2), Inches(1.2))
    e.fill.solid(); e.fill.fore_color.rgb = RGBColor(0xE0, 0x40 + k * 50, 0x40)
    e.text_frame.text = str(k + 1)
for k, dash in enumerate(["dash", "sysDot", "lgDashDot"]):
    cn = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(7), Inches(4.5 + k * 0.8), Inches(12.5), Inches(4.5 + k * 0.8))
    cn.line.width = Pt(4); cn.line.color.rgb = RGBColor(0x30, 0x30, 0x30)
    lnx = cn.line._get_or_add_ln(); etree.SubElement(lnx, "{http://schemas.openxmlformats.org/drawingml/2006/main}prstDash", val=dash)

# 4: charts
s = prs.slides.add_slide(blank)
cd = CategoryChartData(); cd.categories = ["North", "South", "East", "West"]
cd.add_series("2024", (12.5, 18.2, 9.1, 14.0)); cd.add_series("2025", (15.1, 16.0, 11.4, 19.8))
ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.3), Inches(0.3), Inches(6.3), Inches(3.4), cd).chart
ch.has_legend = True; ch.legend.position = XL_LEGEND_POSITION.BOTTOM; ch.legend.include_in_layout = False
cd2 = CategoryChartData(); cd2.categories = ["A", "B", "C"]; cd2.add_series("Share", (55, 30, 15))
ch2 = s.shapes.add_chart(XL_CHART_TYPE.PIE, Inches(6.8), Inches(0.3), Inches(6.2), Inches(3.4), cd2).chart
ch2.has_legend = True; ch2.plots[0].has_data_labels = True
cd3 = CategoryChartData(); cd3.categories = ["Jan", "Feb", "Mar", "Apr", "May"]; cd3.add_series("Visits", (120, 135, 128, 160, 190))
ch3 = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(0.3), Inches(3.9), Inches(6.3), Inches(3.4), cd3).chart
cd4 = CategoryChartData(); cd4.categories = ["Q1", "Q2", "Q3"]; cd4.add_series("Done", (3, 5, 2)); cd4.add_series("Open", (2, 1, 4))
ch4 = s.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, Inches(6.8), Inches(3.9), Inches(6.2), Inches(3.4), cd4).chart
ch4.has_legend = True

# 5: table and a title placeholder layout
s = prs.slides.add_slide(prs.slide_layouts[5])
s.shapes.title.text = "A table on a title layout"
tbl = s.shapes.add_table(4, 3, Inches(1), Inches(1.8), Inches(11), Inches(3)).table
for r in range(4):
    for c2 in range(3):
        tbl.cell(r, c2).text = f"R{r + 1}C{c2 + 1}" if r else f"Header {c2 + 1}"
s.notes_slide.notes_text_frame.text = "These are speaker notes. [click] They become the narration draft."
prs.slides[0].notes_slide.notes_text_frame.text = "Twelve shapes, a gradient and an arrow."
# 6: hidden: left out of the lesson, like in a slide show
s = prs.slides.add_slide(prs.slide_layouts[1])
s.shapes.title.text = "Hidden slide"
s.placeholders[1].text = "Not in the video"
s._element.set("show", "0")
prs.save(out)
print("ok", out)
