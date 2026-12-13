"""A .pptx deck as a Eumolpus lesson: every slide recreated exactly, ready for animation and narration."""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import fonts, text
from .media import Media
from .ooxml import (A, P, R, REL_AUTHORS, REL_COMMENT_AUTHORS, REL_COMMENTS, REL_LAYOUT, REL_MASTER, REL_NOTES,
                    REL_THEME, NS, Package, PptxError, attr_int, local, resolve_alternate)
from .shapes import Env, Item, Placement, Sheet, background_css, index_shapes, render_tree, resolve_connections
from .styles import Colors, Theme, clrmap_of

GENERATOR = "Eumolpus PowerPoint import 1"
BASE_CSS = """/* Converted from PowerPoint: every element sits exactly where it is in the deck. To direct the video,
   change only data-* attributes and the narration (check_lesson.py checks that the design stays as it is). */
section[data-slide] { background: #ffffff; }
.pp { position: absolute; box-sizing: border-box; }
.pp-r { position: absolute; inset: 0; }
.pp-s { position: absolute; left: 0; top: 0; overflow: visible; }
.pp-t { position: absolute; display: flex; flex-direction: column; box-sizing: border-box; overflow: visible; }
.pp-t p, .pp-tbl p { position: relative; margin: 0; white-space: pre-wrap; overflow-wrap: break-word; }
.pp-t p span, .pp-tbl p span { line-height: 0; }
.pp-tbl { position: absolute; left: 0; top: 0; border-collapse: collapse; table-layout: fixed; }
.pp-tbl td { box-sizing: border-box; overflow: hidden; }
.pp-i img { display: block; }"""

ENTRANCE = {1: "appear", 2: "fly in", 3: "blinds", 4: "box", 5: "checkerboard", 6: "circle", 9: "dissolve",
            10: "fade", 12: "peek in", 14: "random bars", 16: "split", 17: "stretch", 18: "strips", 21: "wheel",
            22: "wipe", 23: "zoom", 26: "bounce", 31: "grow & turn", 42: "float in", 47: "float down", 53: "zoom"}
DIRECTION = {1: "from top", 2: "from right", 4: "from bottom", 8: "from left", 3: "from top right",
             6: "from bottom right", 9: "from top left", 12: "from bottom left"}
SUGGEST = {"appear": "appear", "fade": "fade", "dissolve": "fade", "zoom": "zoom", "grow & turn": "zoom",
           "bounce": "pop", "float in": "slide-up", "float down": "slide-down", "split": "iris", "wheel": "iris",
           "circle": "iris", "box": "iris", "wipe from bottom": "wipe-up", "wipe from top": "wipe-down",
           "wipe from left": "wipe-right", "wipe from right": "wipe-left", "fly in from bottom": "slide-up",
           "fly in from top": "slide-down", "fly in from left": "slide-right", "fly in from right": "slide-left"}


@dataclass
class SlideReport:
    number: int
    title: str
    layout: str
    items: List[Item]
    animations: List[str]
    transition: Optional[str]
    notes: str
    comments: List[str] = field(default_factory=list)


@dataclass
class Result:
    html_path: Path
    width: int
    height: int
    slides: List[SlideReport] = field(default_factory=list)
    hidden: List[int] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    fonts: List[str] = field(default_factory=list)
    media: int = 0
    media_bytes: int = 0


class Ids:
    def __init__(self):
        self.used: set = set()
        self.prefix = "s1"

    def __call__(self, name: str) -> str:
        base = f"{self.prefix}-{slug(name)}"
        ident, n = base, 2
        while ident in self.used:
            ident = f"{base}-{n}"
            n += 1
        self.used.add(ident)
        return ident


def slug(name: str) -> str:
    s = name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s or "shape")[:32].strip("-")


def _list_style(el) -> text.ListStyle:
    return text.ListStyle().apply(el)


def convert(pptx: Path, out_dir: Path, fonts_dir: Optional[Path] = None) -> Result:
    pkg = Package(pptx)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pres = pkg.xml("ppt/presentation.xml")
    sz = pres.find(P + "sldSz")
    cx, cy = attr_int(sz, "cx", 12192000) or 12192000, attr_int(sz, "cy", 6858000) or 6858000
    scale = 1080 / cy
    width = max(320, min(3840, int(round(cx * scale / 2)) * 2))
    height = 1080
    warnings: List[str] = []
    seen_warnings: Dict[str, List[int]] = {}
    current = {"slide": 0}

    def warn(msg: str) -> None:
        seen_warnings.setdefault(msg, [])
        if current["slide"] and current["slide"] not in seen_warnings[msg]:
            seen_warnings[msg].append(current["slide"])

    media = Media(pkg, out_dir, warn)
    book = fonts.FontBook()
    if fonts_dir:
        for fam in fonts.add_font_dir(book, Path(fonts_dir), out_dir / "media" / "fonts"):
            pass
    _embedded_fonts(pkg, pres, book, out_dir, warn)
    base_text = _list_style(pres.find(P + "defaultTextStyle"))
    comment_authors = _comment_authors(pkg)
    ids = Ids()
    sheets: Dict[str, Sheet] = {}

    def sheet(part: str, kind: str, parent: Optional[Sheet]) -> Sheet:
        if part not in sheets:
            sheets[part] = Sheet(pkg, part, kind, parent)
        return sheets[part]

    result = Result(out_dir / "lesson.html", width, height)
    sections: List[str] = []
    slide_parts = []
    for sid in pres.findall(P + "sldIdLst/" + P + "sldId"):
        part = pkg.target("ppt/presentation.xml", sid.get(R + "id"))
        if part and pkg.has(part):
            slide_parts.append(part)
    if not slide_parts:
        raise PptxError("The presentation has no slides.")
    number = 0
    for original, part in enumerate(slide_parts, 1):
        root = pkg.xml(part)
        if root.get("show") == "0":
            result.hidden.append(original)
            continue
        number += 1
        current["slide"] = number
        ids.prefix = f"s{number}"
        layout_part = pkg.related(part, REL_LAYOUT)
        master_part = pkg.related(layout_part, REL_MASTER) if layout_part else None
        if not layout_part or not master_part:
            raise PptxError(f"Slide {original} has no layout or master.")
        master = sheet(master_part, "master", None)
        layout = sheet(layout_part, "layout", master)
        slide = Sheet(pkg, part, "slide", layout)
        theme_part = pkg.related(master_part, REL_THEME)
        theme = Theme(pkg.xml(theme_part) if theme_part and pkg.has(theme_part) else None)
        cmap = clrmap_of(master.root.find(P + "clrMap"))
        for sh in (layout, slide):
            ov = sh.root.find(P + "clrMapOvr/" + A + "overrideClrMapping")
            if ov is not None:
                cmap = clrmap_of(ov)
        colors = Colors(theme, cmap)
        tx = master.root.find(P + "txStyles")
        master_text = {
            "title": base_text.apply(tx.find(P + "titleStyle") if tx is not None else None),
            "body": base_text.apply(tx.find(P + "bodyStyle") if tx is not None else None),
            "other": base_text.apply(tx.find(P + "otherStyle") if tx is not None else None),
        }
        env = Env(pkg, scale, colors, number, media, book, master_text, warn, ids)
        bg = background_css([slide, layout, master], env, width, height)
        body = []
        show_master = slide.root.get("showMasterSp") != "0"
        if show_master and layout.root.get("showMasterSp") != "0" and master.tree is not None:
            env.background = True
            body.append(render_tree(master.tree, master, env, Placement(), skip_placeholders=True))
        if show_master and layout.tree is not None:
            env.background = True
            body.append(render_tree(layout.tree, layout, env, Placement(), skip_placeholders=True))
        env.background = False
        if slide.tree is not None:
            index_shapes(slide.tree, slide, env, Placement())
            body.append(render_tree(slide.tree, slide, env, Placement()))
            resolve_connections(env)
        notes = _notes(pkg, part)
        comments = _comments(pkg, part, comment_authors)
        title = _title(slide) or f"Slide {number}"
        anims = _animations(root, env.spid_map, env.para_map)
        trans = _transition(root)
        result.slides.append(SlideReport(number, title, layout.name or "", env.items, anims, trans, notes, comments))
        narration = html.escape(notes.replace("[", "(").replace("]", ")"), quote=False)
        sections.append(
            f'<section data-slide id="s{number}" style="{html.escape(bg)}">\n'
            f'<!-- Slide {number}{f" (slide {original} in the deck)" if original != number else ""} · layout '
            f'"{html.escape(layout.name or "")}" -->\n'
            + "\n".join(b for b in body if b) +
            f"\n<aside data-narration>{narration}</aside>\n</section>")
    for msg, where in seen_warnings.items():
        result.warnings.append(f"slide{'s' if len(where) > 1 else ''} {_ranges(where)}: {msg}" if where else msg)
    result.fonts = book.report()
    result.media, result.media_bytes = media.count, media.bytes
    doc_title = _doc_title(pkg) or (result.slides[0].title if result.slides else pptx.stem)
    lang = _lang(pkg, slide_parts[0])
    size_attr = f' data-size="{width}x{height}"' if (width, height) != (1920, 1080) else ""
    font_css = book.css()
    page = (f'<!DOCTYPE html>\n<html lang="{lang}"{size_attr}>\n<head>\n<meta charset="utf-8">\n'
            f"<title>{html.escape(doc_title)}</title>\n"
            f'<meta name="generator" content="{GENERATOR}">\n'
            f"<style>\n{(font_css + chr(10)) if font_css else ''}{BASE_CSS}\n</style>\n</head>\n<body>\n"
            + "\n\n".join(sections) + "\n</body>\n</html>\n")
    from design import stamp  # the skill's scripts folder is on the path
    result.html_path.write_text(stamp(page), encoding="utf-8")
    return result


def _ranges(nums: List[int]) -> str:
    nums = sorted(set(nums))
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}–{nums[j]}")
        i = j + 1
    return ", ".join(out)


def _doc_title(pkg: Package) -> str:
    if not pkg.has("docProps/core.xml"):
        return ""
    t = pkg.xml("docProps/core.xml").find("{%s}title" % NS["dc"])
    return (t.text or "").strip() if t is not None else ""


def _lang(pkg: Package, part: str) -> str:
    for r in pkg.xml(part).iter(A + "rPr"):
        if r.get("lang"):
            return r.get("lang")
    return "en"


def _title(slide: Sheet) -> str:
    for t, _, el in slide.placeholders:
        if t in ("title", "ctrTitle"):
            texts = [x.text or "" for x in el.iter(A + "t")]
            s = re.sub(r"\s+", " ", " ".join(texts)).strip()
            if s:
                return s[:80]
    return ""


def _notes(pkg: Package, part: str) -> str:
    notes = pkg.related(part, REL_NOTES)
    if not notes or not pkg.has(notes):
        return ""
    root = pkg.xml(notes)
    out = []
    for sp in root.iter(P + "sp"):
        ph = sp.find(P + "nvSpPr/" + P + "nvPr/" + P + "ph")
        if ph is None or ph.get("type") != "body":
            continue
        for para in text.plain_text(sp.find(P + "txBody")):
            if para.strip():
                out.append(para.strip())
    return "\n".join(out)


def _comment_authors(pkg: Package) -> Dict[str, str]:
    """Author id -> display name from both classic commentAuthors.xml and modern authors.xml."""
    authors: Dict[str, str] = {}
    for suffix in (REL_COMMENT_AUTHORS, REL_AUTHORS):
        part = pkg.related("ppt/presentation.xml", suffix)
        if not part or not pkg.has(part):
            continue
        for el in pkg.xml(part).iter():
            if local(el.tag) in ("cmAuthor", "author"):
                aid = el.get("id")
                name = el.get("name") or el.get("initials") or ""
                if aid and name:
                    authors[aid] = name
    return authors


def _comments(pkg: Package, part: str, authors: Dict[str, str]) -> List[str]:
    """Extract classic and modern threaded PowerPoint review comments for a slide."""
    out: List[str] = []
    seen_parts: List[str] = []
    for typ, target, external in pkg.rels(part).values():
        if not external and (typ.endswith(REL_COMMENTS) or "/comments" in typ.lower()) and pkg.has(target):
            if target not in seen_parts:
                seen_parts.append(target)
    for cpart in seen_parts:
        root = pkg.xml(cpart)
        for el in root.iter():
            if local(el.tag) != "cm":
                continue
            status = (el.get("status") or "").lower()
            if status in ("resolved", "closed"):
                continue
            aid = el.get("authorId") or ""
            author = authors.get(aid, f"Author {aid}" if aid else "Reviewer")
            # Classic comments use <p:text>; modern comments use <p188:txBody> with <a:t>
            txt = ""
            for child in el:
                if local(child.tag) == "text" and child.text:
                    txt = child.text.strip()
                    break
                if local(child.tag) == "txBody":
                    lines = [ln.strip() for ln in text.plain_text(child) if ln.strip()]
                    txt = " ".join(lines)
                    break
            if txt:
                out.append(f"{author}: {re.sub(r'\\s+', ' ', txt)}")
    return out


def _embedded_fonts(pkg: Package, pres, book: fonts.FontBook, out_dir: Path, warn) -> None:
    for ef in pres.findall(P + "embeddedFontLst/" + P + "embeddedFont"):
        face = ef.find(P + "font")
        family = face.get("typeface") if face is not None else None
        if not family:
            continue
        for style, weight, italic in (("regular", 400, False), ("bold", 700, False), ("italic", 400, True),
                                      ("boldItalic", 700, True)):
            e = ef.find(P + style)
            if e is None:
                continue
            target = pkg.target("ppt/presentation.xml", e.get(R + "id"))
            if not target or not pkg.has(target):
                continue
            data = fonts.eot_to_sfnt(pkg.bytes(target))
            if data is None:
                warn(f'the embedded font "{family}" is compressed in a way that can\'t be read here; supply the font '
                     "file itself")
                continue
            folder = out_dir / "media" / "fonts"
            folder.mkdir(parents=True, exist_ok=True)
            name = f"{fonts.safe_name(family)}-{style}.ttf"
            (folder / name).write_bytes(data)
            book.files.append(fonts.FontFile(family, weight, italic, f"media/fonts/{name}"))


# --- PowerPoint's own animations and transitions, for the report --------------------------------------------

def _animations(root, spid_map: Dict[str, str], para_map: Dict[str, List[str]]) -> List[str]:
    timing = root.find(P + "timing")
    if timing is None:
        return []
    main = None
    for ctn in timing.iter(P + "cTn"):
        if ctn.get("nodeType") == "mainSeq":
            main = ctn
            break
    if main is None:
        return []
    out = []
    groups = main.find(P + "childTnLst")
    click = 0
    for gi, par in enumerate(groups.findall(P + "par") if groups is not None else []):
        effects = [c for c in par.iter(P + "cTn") if c.get("presetClass")]
        if not effects:
            continue
        first = effects[0].get("nodeType")
        if gi == 0 and first in ("withEffect", "afterEffect"):
            when = "at the slide start"
        else:
            click += 1
            when = f"click {click}"
        parts = []
        for e in effects:
            cls = e.get("presetClass")
            pid = attr_int(e, "presetID", 0) or 0
            sub = attr_int(e, "presetSubtype", 0) or 0
            tgt = e.find(".//" + P + "spTgt")
            if tgt is None:
                continue
            ident = spid_map.get(tgt.get("spid") or "", f"shape {tgt.get('spid')}")
            rng = tgt.find(P + "txEl/" + P + "pRg")
            if rng is not None and ident in para_map:
                st, en = attr_int(rng, "st", 0) or 0, attr_int(rng, "end", 0) or 0
                paras = para_map[ident]
                sel = [p for i, p in enumerate(paras) if st <= i <= en] or [ident]
                target = ", ".join("#" + p for p in sel)
            else:
                target = "#" + ident
            if cls == "entr":
                name = ENTRANCE.get(pid, f"entrance effect {pid}")
                if name in ("fly in", "wipe") and sub in DIRECTION:
                    name = f"{name} {DIRECTION[sub]}"
                hint = SUGGEST.get(name)
                parts.append(f"{name} {target}" + (f" (≈ {hint})" if hint else ""))
            elif cls == "exit":
                parts.append(f"exit {target}")
            elif cls == "emph":
                parts.append(f"emphasis {target}")
            elif cls == "path":
                parts.append(f"motion path {target}")
        if parts:
            out.append(f"{when}: " + "; ".join(parts))
    return out


def _transition(root) -> Optional[str]:
    for el in resolve_alternate(root):
        if local(el.tag) != "transition":
            continue
        for child in resolve_alternate(el):
            k = local(child.tag)
            if k in ("sndAc", "extLst"):
                continue
            d = child.get("dir")
            return k + (f" ({d})" if d else "")
        return "none"
    return None
