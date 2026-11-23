"""Read a .pptx (read-only) and report each slide's animation click steps.

Uses only the standard library so `slidesync check` works anywhere, without PowerPoint.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


# Shapes named "click1", "click2_brakes", "Click 3 arrow" ... appear on that click when the
# slide has no animations of its own (slidesync adds the animations). See docs/FORMAT.md.
CLICK_NAME_RE = re.compile(r"^\s*click\s*(\d+)(?!\d)", re.IGNORECASE)


def click_step_of(name: str) -> int | None:
    m = CLICK_NAME_RE.match(name or "")
    return int(m.group(1)) if m else None


@dataclass
class SlideInfo:
    number: int  # 1-based position in the deck, as PowerPoint shows it
    hidden: bool
    anim_clicks: int  # "On Click" animation steps already in the slide's main sequence
    auto_effects: int  # effects that start by themselves before the first click
    triggers: int  # interactive (click-on-shape) trigger sequences, unsupported
    title: str
    named_steps: list[int] = field(default_factory=list)  # distinct N of shapes named clickN

    @property
    def source(self) -> str:
        """Where the click steps come from: 'animations', 'names' or 'none'."""
        if self.anim_clicks:
            return "animations"
        return "names" if self.named_steps else "none"

    @property
    def clicks(self) -> int:
        return self.anim_clicks if self.anim_clicks else len(self.named_steps)


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, str]:
    d, f = posixpath.split(part)
    rels_path = posixpath.join(d, "_rels", f + ".rels")
    if rels_path not in z.namelist():
        return {}
    root = ET.fromstring(z.read(rels_path))
    return {
        r.get("Id"): posixpath.normpath(posixpath.join(d, r.get("Target")))
        for r in root.iter(f"{{{REL_NS}}}Relationship")
    }


def read_deck(path: str | Path) -> list[SlideInfo]:
    with zipfile.ZipFile(path) as z:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        rels = _rels(z, "ppt/presentation.xml")
        lst = pres.find("p:sldIdLst", NS)
        ids = [] if lst is None else lst.findall("p:sldId", NS)
        slides = []
        for n, sld in enumerate(ids, 1):
            part = rels[sld.get(f"{{{NS['r']}}}id")]
            slides.append(_slide_info(n, ET.fromstring(z.read(part))))
        return slides


def _slide_info(number: int, root: ET.Element) -> SlideInfo:
    clicks = auto = triggers = 0
    for ctn in root.iter(f"{{{NS['p']}}}cTn"):
        nt = ctn.get("nodeType")
        if nt == "interactiveSeq":
            triggers += 1
        elif nt == "mainSeq":
            seen_click = False
            for eff in ctn.iter(f"{{{NS['p']}}}cTn"):
                t = eff.get("nodeType")
                if t == "clickEffect":
                    clicks += 1
                    seen_click = True
                elif t in ("withEffect", "afterEffect") and not seen_click:
                    auto += 1
    texts = [t.text for t in root.iter(f"{{{NS['a']}}}t") if t.text and t.text.strip()]
    steps: set[int] = set()
    tree = root.find("p:cSld/p:spTree", NS)
    for shape in [] if tree is None else list(tree):
        nv = shape.find("*/p:cNvPr", NS)  # nvSpPr / nvPicPr / nvGrpSpPr / ... -> cNvPr
        n = click_step_of(nv.get("name", "")) if nv is not None else None
        if n is not None:
            steps.add(n)
    return SlideInfo(
        number=number,
        hidden=root.get("show") == "0",
        anim_clicks=clicks,
        auto_effects=auto,
        triggers=triggers,
        title=(texts[0].strip()[:60] if texts else ""),
        named_steps=sorted(steps),
    )
