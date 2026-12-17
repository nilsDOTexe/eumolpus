"""Reading the parts of a .pptx file: XML, relationships, media. Standard library only."""

from __future__ import annotations

import posixpath
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Tuple

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "dgm": "http://schemas.openxmlformats.org/drawingml/2006/diagram",
    "dsp": "http://schemas.microsoft.com/office/drawing/2008/diagram",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "asvg": "http://schemas.microsoft.com/office/drawing/2016/SVG/main",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "p14": "http://schemas.microsoft.com/office/powerpoint/2010/main",
}
A = "{%s}" % NS["a"]
P = "{%s}" % NS["p"]
R = "{%s}" % NS["r"]
C = "{%s}" % NS["c"]
DSP = "{%s}" % NS["dsp"]
MC = "{%s}" % NS["mc"]
REL_IMAGE = "/image"
REL_NOTES = "/notesSlide"
REL_LAYOUT = "/slideLayout"
REL_MASTER = "/slideMaster"
REL_THEME = "/theme"
REL_CHART = "/chart"
REL_DIAGRAM_DRAWING = "/diagramDrawing"
REL_COMMENTS = "/comments"
REL_COMMENT_AUTHORS = "/commentAuthors"
REL_AUTHORS = "/authors"
EMU_PER_PT = 12700


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def qn(name: str) -> str:
    """'a:sp' -> '{namespace}sp'."""
    prefix, _, tag = name.partition(":")
    return "{%s}%s" % (NS[prefix], tag)


def attr_int(el, name: str, default: Optional[int] = None) -> Optional[int]:
    if el is None or el.get(name) is None:
        return default
    try:
        return int(float(el.get(name)))
    except ValueError:
        return default


def attr_bool(el, name: str, default: Optional[bool] = None) -> Optional[bool]:
    if el is None or el.get(name) is None:
        return default
    return el.get(name) in ("1", "true", "on")


class PptxError(Exception):
    pass


class Package:
    def __init__(self, path):
        try:
            self.zip = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as e:
            raise PptxError(f"Not a PowerPoint file (.pptx): {e}") from e
        self.names = set(self.zip.namelist())
        if "ppt/presentation.xml" not in self.names:
            if any(n.startswith("word/") for n in self.names) or any(n.startswith("xl/") for n in self.names):
                raise PptxError("This is a Word or Excel file, not a PowerPoint presentation.")
            raise PptxError("No ppt/presentation.xml: not a PowerPoint presentation (.pptx). Old .ppt files must "
                            "be saved as .pptx first.")
        self._xml: Dict[str, ET.Element] = {}
        self._rels: Dict[str, Dict[str, Tuple[str, str, bool]]] = {}
        self._owner: Dict[int, str] = {}

    def has(self, part: str) -> bool:
        return part in self.names

    def bytes(self, part: str) -> bytes:
        return self.zip.read(part)

    def xml(self, part: str) -> ET.Element:
        if part not in self._xml:
            try:
                self._xml[part] = ET.fromstring(self.zip.read(part))
            except KeyError as e:
                raise PptxError(f"Missing part {part}") from e
            except ET.ParseError as e:
                raise PptxError(f"Broken XML in {part}: {e}") from e
            for el in self._xml[part].iter():
                self._owner[id(el)] = part
        return self._xml[part]

    def part_of(self, el) -> str:
        """The part an element was read from (for its relationships)."""
        return self._owner.get(id(el), "")

    def rels(self, part: str) -> Dict[str, Tuple[str, str, bool]]:
        """rId -> (type, target part or URL, external)."""
        if part not in self._rels:
            folder, name = posixpath.split(part)
            rp = posixpath.join(folder, "_rels", name + ".rels")
            out = {}
            if rp in self.names:
                for rel in ET.fromstring(self.zip.read(rp)):
                    target = rel.get("Target") or ""
                    external = rel.get("TargetMode") == "External"
                    if not external:
                        target = target.lstrip("/") if target.startswith("/") else \
                            posixpath.normpath(posixpath.join(folder, target))
                    out[rel.get("Id")] = (rel.get("Type") or "", target, external)
            self._rels[part] = out
        return self._rels[part]

    def target(self, part: str, rid: Optional[str]) -> Optional[str]:
        if not rid:
            return None
        rel = self.rels(part).get(rid)
        if rel is None or rel[2]:
            return None
        return rel[1]

    def related(self, part: str, type_suffix: str) -> Optional[str]:
        for typ, target, external in self.rels(part).values():
            if typ.endswith(type_suffix) and not external:
                return target
        return None


def resolve_alternate(el, warn=None):
    """Children of el with every mc:AlternateContent replaced by one branch.

    In a shape tree the Fallback is what older PowerPoint versions show: a picture of an equation, a video's
    poster, an effect already applied. It looks exactly right, so it is preferred. Newer chart types (cx:) have
    only a "not available" text box as fallback; they are left out with a warning.
    """
    out = []
    for child in el:
        if child.tag == MC + "AlternateContent":
            choices = child.findall(MC + "Choice")
            fallback = child.find(MC + "Fallback")
            needs = set()
            for c in choices:
                needs |= set((c.get("Requires") or "").split())
            if any(n.startswith("cx") for n in needs):
                if warn:
                    warn("a chart of a newer type (waterfall, treemap, sunburst, funnel, …) can't be converted "
                         "and is left out; replace it with a picture of the chart")
                continue
            chosen = fallback if fallback is not None and len(fallback) else (choices[0] if choices else None)
            if chosen is not None:
                out.extend(resolve_alternate(chosen, warn))
        else:
            out.append(child)
    return out
