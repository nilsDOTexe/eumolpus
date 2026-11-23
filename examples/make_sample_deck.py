"""Create examples/sample.pptx: a small deck with On-Click fade animations for testing.

    python examples/make_sample_deck.py        (needs: pip install python-pptx)
"""

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.util import Pt, Emu

P = "http://schemas.openxmlformats.org/presentationml/2006/main"


def fade(ids, spid, node_type, delay=0, dur=500):
    a, b = next(ids), next(ids)
    return f"""
<p:par><p:cTn id="{a}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" grpId="0" nodeType="{node_type}">
  <p:stCondLst><p:cond delay="{delay}"/></p:stCondLst><p:childTnLst>
  <p:set><p:cBhvr><p:cTn id="{b}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>
    <p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>
    <p:to><p:strVal val="visible"/></p:to></p:set>
  <p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{next(ids)}" dur="{dur}"/>
    <p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:animEffect>
</p:childTnLst></p:cTn></p:par>"""


def timing_xml(steps):
    """steps: list of (auto: bool, subgroups) where subgroups is a list of lists of spids.
    First subgroup's first effect is the step leader (click, or with/after if auto);
    later subgroups are After-Previous; extra effects in a subgroup are With-Previous."""
    ids = iter(range(3, 10_000))
    groups, spids = [], []
    for auto, subgroups in steps:
        inner = []
        for gi, sub in enumerate(subgroups):
            effs = []
            for ei, spid in enumerate(sub):
                spids.append(spid)
                if gi == 0 and ei == 0:
                    nt = "afterEffect" if auto else "clickEffect"
                else:
                    nt = "afterEffect" if ei == 0 else "withEffect"
                effs.append(fade(ids, spid, nt))
            inner.append(
                f'<p:par><p:cTn id="{next(ids)}" fill="hold"><p:stCondLst><p:cond delay="{"0" if gi == 0 else "500"}"/>'
                f'</p:stCondLst><p:childTnLst>{"".join(effs)}</p:childTnLst></p:cTn></p:par>'
            )
        start = '<p:cond delay="0"><p:tn/></p:cond>' if auto else '<p:cond delay="indefinite"/>'
        groups.append(
            f'<p:par><p:cTn id="{next(ids)}" fill="hold"><p:stCondLst>{start}</p:stCondLst>'
            f'<p:childTnLst>{"".join(inner)}</p:childTnLst></p:cTn></p:par>'
        )
    bld = "".join(f'<p:bldP spid="{s}" grpId="0"/>' for s in dict.fromkeys(spids))
    return f"""<p:timing xmlns:p="{P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>
<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>{"".join(groups)}</p:childTnLst></p:cTn>
<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>
<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>
</p:childTnLst></p:cTn></p:par></p:tnLst><p:bldLst>{bld}</p:bldLst></p:timing>"""


def box(slide, text, top, size=28, name=None):
    tb = slide.shapes.add_textbox(Emu(800_000), Emu(top), Emu(10_500_000), Emu(700_000))
    tb.text_frame.text = text
    tb.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
    if name:
        tb.name = name
    return tb.shape_id


def main(out=Path(__file__).with_name("sample.pptx")):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12_192_000), Emu(6_858_000)
    blank = prs.slide_layouts[6]

    s1 = prs.slides.add_slide(blank)
    box(s1, "Forklift Safety Basics", 2_500_000, 48)

    s2 = prs.slides.add_slide(blank)
    box(s2, "Three things to check", 600_000, 40)
    a = box(s2, "1. Brakes", 1_900_000, name="point1")
    b = box(s2, "2. Forks and chains", 2_800_000, name="point2")
    c = box(s2, "3. Warning lights", 3_700_000, name="point3")
    c2 = box(s2, "(and the horn)", 4_400_000, 20, name="point3b")
    # click 1 -> brakes; click 2 -> forks; click 3 -> lights, then "(and the horn)" after it
    s2.element.append(etree.fromstring(timing_xml([(False, [[a]]), (False, [[b]]), (False, [[c], [c2]])])))

    s3 = prs.slides.add_slide(blank)
    t = box(s3, "Before every shift", 600_000, 40)
    d = box(s3, "Walk around the truck", 2_000_000, name="walk")
    # title fades in by itself, one click for the bullet
    s3.element.append(etree.fromstring(timing_xml([(True, [[t]]), (False, [[d]])])))

    # Slide 4: no animations at all, just shapes named click1/click2 (the way the Copilot agent
    # builds decks). slidesync adds a fade-in for each when it renders.
    s4 = prs.slides.add_slide(blank)
    box(s4, "Report every incident", 600_000, 40)
    box(s4, "Tell your supervisor the same day", 2_000_000, name="click1_supervisor")
    box(s4, "Fill in the incident form", 2_900_000, name="click2_form")
    box(s4, "(it takes five minutes)", 3_600_000, 20, name="click2_note")

    prs.save(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
