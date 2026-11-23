#!/usr/bin/env python3
"""Build a SlideSync deck (.pptx) and its narration script (.md) from one slide plan (JSON).

Both files come from the same plan, so every [click] in the script has exactly one click step
(a shape named clickN_...) in the deck. The result is checked with SlideSync's own checker
before the script exits. Works with any PowerPoint template (.pptx or .potx): it picks the
layouts by their placeholders, not by their names, and uses the template's text styles.

Usage:
    python build_training.py plan.json [--template T.pptx] [--out DIR]
    python build_training.py --check-template [--template T.pptx]   # what the builder will use
    python build_training.py --test-deck [--template T.pptx] [--out DIR]  # sample deck to look at
    python build_training.py --list-templates                        # templates in the skill
    python build_training.py --example                               # print an example plan

Exit codes: 0 = OK, 1 = the built files fail the check, 2 = the plan or template has errors.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import struct
import sys
import unicodedata
import zipfile
import zlib
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
TEMPLATE_DIRS = (SKILL_ROOT / "templates", SKILL_ROOT)  # the company template(s) go into templates/
TEMPLATE_EXT = (".pptx", ".potx", ".ppsx", ".pptm", ".potm")
sys.path.insert(0, str(HERE))

from pptx import Presentation  # noqa: E402
from pptx.enum.shapes import PP_PLACEHOLDER  # noqa: E402
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE  # noqa: E402
from pptx.oxml.ns import qn  # noqa: E402
from pptx.oxml.xmlchemy import OxmlElement  # noqa: E402
from pptx.util import Emu, Pt  # noqa: E402

from slidesync.check import check  # noqa: E402
from slidesync.deck import read_deck  # noqa: E402
from slidesync.script import parse_script  # noqa: E402

TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
BODY_TYPES = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
PICTURE_TYPES = {PP_PLACEHOLDER.PICTURE}
LATENT_TYPES = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER}
OTHER_CONTENT = {PP_PLACEHOLDER.CHART, PP_PLACEHOLDER.TABLE, PP_PLACEHOLDER.MEDIA_CLIP,
                 PP_PLACEHOLDER.ORG_CHART, PP_PLACEHOLDER.BITMAP, PP_PLACEHOLDER.VERTICAL_BODY,
                 PP_PLACEHOLDER.VERTICAL_OBJECT, PP_PLACEHOLDER.VERTICAL_TITLE}
ROLES = ("title", "content", "picture")
BIG = 0.15  # a text placeholder covering >= 15% of the slide is a content area
CONTENT_WORDS = ("bullet", "content", "text", "list", "inhalt", "aufzähl", "contenu", "contenido",
                 "conteúdo", "contenuto", "inhoud", "treść")
TITLE_WORDS = ("title slide", "titelfolie", "titel", "title", "cover", "titre", "portada", "titolo")
SPECIAL_WORDS = ("table of", "agenda", "toc", "verzeichnis", "sommaire", "closing", "thank", "danke",
                 "schluss", "end", "section", "kapitel", "trenner", "divider", "quote", "zitat")
ALLOWED_BRACKETS = re.compile(r"\[pause(?:\s+\d+(?:\.\d+)?\s*s?)?\]|\[[^\]\[]+\]\(/[^)]*/\)", re.I)
WORDS_PER_MINUTE = 140
CHAR_WIDTH = 0.53  # average character width in em, on the safe side for common body fonts
TITLE_CHAR_WIDTH = 0.52
MAIN_CT = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
SECTIONS_EXT = "{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"

PLAN_KEYS = {"title", "file_name", "voice", "speed", "template", "layouts", "footer", "slide_numbers",
             "slides"}
SLIDE_KEYS = {"type", "title", "subtitle", "say", "points", "end", "layout", "image"}
POINT_KEYS = {"text", "detail", "say"}

EXAMPLE_PLAN = {
    "title": "Forklift safety basics",
    "file_name": "forklift_safety",
    "voice": "af_heart",
    "slides": [
        {
            "type": "title",
            "title": "Forklift safety basics",
            "subtitle": "Daily checks for drivers",
            "say": "Welcome to forklift safety basics. In three minutes you will know what to check "
                   "before every shift.",
        },
        {
            "title": "Three checks before you drive",
            "say": "Before you drive, check three things.",
            "points": [
                {"text": "Brakes", "say": "First, the brakes. Press the pedal. It must feel firm."},
                {"text": "Forks and chains", "detail": "No cracks, no bent tips",
                 "say": "Second, the forks and chains. Look for cracks and bent tips."},
                {"text": "Warning lights", "say": "And third, the warning lights. [pause 1] "
                                                  "All of them must work."},
            ],
            "end": "If one check fails, do not drive. Tell your supervisor.",
        },
        {
            "title": "Summary",
            "points": [
                {"text": "Check before every shift", "say": "Check your forklift before every shift."},
                {"text": "Report problems at once", "say": "And report every problem at once."},
            ],
            "end": "Thank you for watching.",
        },
    ],
}

TEST_PLAN = {
    "title": "Template test",
    "footer": "Footer text",
    "slide_numbers": True,
    "slides": [
        {"type": "title", "title": "Title of the training video", "subtitle": "Subtitle: audience and date",
         "say": "Title slide."},
        {"title": "Content slide with three points", "subtitle": "An optional subtitle",
         "say": "Three points.",
         "points": [{"text": "The first point appears", "say": "One."},
                    {"text": "A second point with a detail line", "detail": "The detail is smaller",
                     "say": "Two."},
                    {"text": "And a third point", "say": "Three."}]},
        {"title": "Five points use a smaller size",
         "points": [{"text": f"Point {n} of five", "say": str(n)} for n in range(1, 6)]},
        {"title": "Picture slide", "image": "<test picture>",
         "points": [{"text": "Text next to the picture", "say": "One."},
                    {"text": "Second point", "say": "Two."}]},
        {"title": "Summary", "points": [{"text": "Check every slide of this test deck", "say": "One."},
                                        {"text": "Adjust the template if needed", "say": "Two."}]},
    ],
}


class PlanError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


# =========================================================================== plan checks

def validate_plan(plan: dict) -> list[str]:
    """Return warnings; raise PlanError listing every problem."""
    errs: list[str] = []
    warns: list[str] = []
    if not isinstance(plan, dict):
        raise PlanError(["The plan must be a JSON object with 'title' and 'slides'."])
    if set(plan) - PLAN_KEYS:
        errs.append(f"Unknown top-level field(s) {sorted(set(plan) - PLAN_KEYS)}. Allowed: {sorted(PLAN_KEYS)}.")
    if not str(plan.get("title", "")).strip():
        errs.append("The plan needs a 'title'.")
    layouts = plan.get("layouts", {})
    if not isinstance(layouts, dict) or set(layouts) - set(ROLES):
        errs.append("'layouts' must be an object with any of the keys 'title', 'content', 'picture' "
                    "and layout names as values.")
    if "slide_numbers" in plan and not isinstance(plan["slide_numbers"], bool):
        errs.append("'slide_numbers' must be true or false.")
    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        raise PlanError(errs + ["The plan needs a non-empty 'slides' list."])
    for n, s in enumerate(slides, 1):
        where = f"Slide {n}"
        if not isinstance(s, dict):
            errs.append(f"{where}: must be an object.")
            continue
        if set(s) - SLIDE_KEYS:
            errs.append(f"{where}: unknown field(s) {sorted(set(s) - SLIDE_KEYS)}. Allowed: {sorted(SLIDE_KEYS)}.")
        if not str(s.get("title", "")).strip():
            errs.append(f"{where}: needs a 'title'.")
        if s.get("type", "content") not in ("title", "content"):
            errs.append(f"{where}: 'type' must be 'title' or 'content'.")
        points = s.get("points", [])
        if not isinstance(points, list):
            errs.append(f"{where}: 'points' must be a list.")
            points = []
        if s.get("type") == "title" and points:
            errs.append(f"{where}: a title slide has no points. Use type 'content'.")
        if len(points) > 6:
            errs.append(f"{where}: {len(points)} points. Use at most 6; split the slide.")
        for k, p in enumerate(points, 1):
            pw = f"{where}, point {k}"
            if not isinstance(p, dict):
                errs.append(f"{pw}: must be an object like {{\"text\": \"...\", \"say\": \"...\"}}.")
                continue
            if set(p) - POINT_KEYS:
                errs.append(f"{pw}: unknown field(s) {sorted(set(p) - POINT_KEYS)}.")
            text = str(p.get("text", "")).strip()
            if not text:
                errs.append(f"{pw}: needs 'text' (what appears on the slide).")
            elif len(text.split()) > 12:
                errs.append(f"{pw}: 'text' has {len(text.split())} words. Keep it under 10.")
            if not str(p.get("say", "")).strip():
                errs.append(f"{pw}: needs 'say' (the narration spoken when it appears).")
        spoken = [("say", s.get("say", "")), ("end", s.get("end", ""))]
        spoken += [(f"point {k} say", p.get("say", "")) for k, p in enumerate(points, 1) if isinstance(p, dict)]
        words = 0
        for field, text in spoken:
            if text is None:
                continue
            if not isinstance(text, str):
                errs.append(f"{where}, {field}: must be text.")
                continue
            errs += [f"{where}, {field}: {m}" for m in spoken_problems(text)]
            words += len(ALLOWED_BRACKETS.sub(" ", text).split())
        if words == 0:
            warns.append(f"{where}: no narration. It shows only for about 1.6 seconds.")
        elif words > 180:
            warns.append(f"{where}: {words} words of narration (over a minute). Consider splitting it.")
        if s.get("image") and not isinstance(s.get("image"), str):
            errs.append(f"{where}: 'image' must be a file path.")
    if errs:
        raise PlanError(errs)
    return warns


def spoken_problems(text: str) -> list[str]:
    probs = []
    if re.search(r"\[\s*click", text, re.I):
        probs.append("contains [click]. Leave it out: the builder puts [click] before each point's 'say'.")
    rest = ALLOWED_BRACKETS.sub("", re.sub(r"\[\s*click[^\]]*\]", "", text, flags=re.I))
    if "[" in rest or "]" in rest:
        probs.append("square brackets are only allowed for [pause N]. Remove the others.")
    for line in text.splitlines():
        if re.match(r"\s*(#|[-*•]\s|\d+[.)]\s)", line):
            probs.append(f"line {line.strip()[:30]!r} looks like a heading or bullet. Write plain sentences.")
    if "**" in text or "__" in text or "`" in text:
        probs.append("contains Markdown formatting. Write plain sentences.")
    return probs


# =========================================================================== templates

def skill_templates() -> list[Path]:
    seen, found = set(), []
    for folder in TEMPLATE_DIRS:
        if folder.is_dir():
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() in TEMPLATE_EXT and p.name not in seen and not p.name.startswith("~$"):
                    seen.add(p.name)
                    found.append(p)
    return found


def resolve_template(arg: str | None, wanted: str | None) -> Path | None:
    """--template wins; else the plan's "template" among the skill's templates; else the only one there."""
    if arg:
        p = Path(arg)
        if not p.exists():
            raise PlanError([f"Template {arg!r} not found."])
        return p
    found = skill_templates()
    names = ", ".join(repr(p.stem) for p in found) or "none"
    if wanted:
        w = wanted.strip().lower()
        exact = [p for p in found if w in (p.stem.lower(), p.name.lower())]
        part = [p for p in found if w in p.name.lower()]
        if exact or part:
            return (exact or sorted(part, key=lambda p: len(p.name)))[0]
        raise PlanError([f"The skill has no template named {wanted!r}. Templates in the skill: {names}."])
    if len(found) > 1:
        raise PlanError([f"The skill holds several templates: {names}. Ask the user which one to use and put "
                         "its name into the plan as \"template\"."])
    return found[0] if found else None


def as_pptx(path: Path) -> bytes:
    """The file's bytes, as a .pptx: a .potx (template) or .ppsx (show) differs only in one content type."""
    data = path.read_bytes()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            ct = z.read("[Content_Types].xml").decode("utf-8")
            override = re.search(r'<Override[^>]*PartName="/ppt/presentation\.xml"[^>]*/>', ct)
            if not override or MAIN_CT in override.group(0):
                return data
            fixed = re.sub(r'ContentType="[^"]*"', f'ContentType="{MAIN_CT}"', override.group(0))
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
                for item in z.infolist():
                    body = z.read(item.filename)
                    if item.filename == "[Content_Types].xml":
                        body = ct.replace(override.group(0), fixed).encode("utf-8")
                    out.writestr(item, body)
            return buf.getvalue()
    except (zipfile.BadZipFile, KeyError) as e:
        raise PlanError([f"{path.name} is not a PowerPoint file that can be opened ({e}). "
                         "Save it from PowerPoint as .pptx."])


def open_template(path: Path | None):
    """Open a template (.pptx, .potx, ...) and remove its example slides; keep masters and layouts."""
    if path is None:
        prs = Presentation()
        prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)  # 16:9
        return prs
    try:
        prs = Presentation(io.BytesIO(as_pptx(path)))
    except (KeyError, ValueError) as e:
        raise PlanError([f"{path.name} is not a PowerPoint file that can be opened ({e}). "
                         "Save it from PowerPoint as .pptx."])
    for rId, rel in list(prs.part.rels.items()):  # macros don't belong in a .pptx
        if rel.reltype.endswith("/vbaProject"):
            prs.part.drop_rel(rId)
    sld_ids = prs.slides._sldIdLst
    for sld in list(sld_ids):
        prs.part.drop_rel(sld.rId)
        sld_ids.remove(sld)
    root = prs.part._element
    for el in root.findall(qn("p:custShowLst")):  # custom shows and sections list the old slides
        root.remove(el)
    ext_lst = root.find(qn("p:extLst"))
    if ext_lst is not None:
        for ext in ext_lst.findall(qn("p:ext")):
            if ext.get("uri") == SECTIONS_EXT:
                ext_lst.remove(ext)
    return prs


def all_layouts(prs) -> list:
    return [lay for master in prs.slide_masters for lay in master.slide_layouts]


def _area(prs, ph) -> float:
    return ((ph.width or 0) * (ph.height or 0)) / (prs.slide_width * prs.slide_height)


def _vertical(ph) -> bool:
    return ph.placeholder_format.type in OTHER_CONTENT or ph._element.ph_orient == "vert"


def _kind(prs, layout) -> dict:
    info = {"title": False, "center_title": False, "subtitle": False, "big_body": 0, "pictures": 0,
            "other": 0, "footer": False, "slide_number": False}
    for ph in layout.placeholders:
        t = ph.placeholder_format.type
        if _vertical(ph):
            info["other"] += 1  # vertical text (East Asian layouts) is no place for points
        elif t == PP_PLACEHOLDER.TITLE:
            info["title"] = True
        elif t == PP_PLACEHOLDER.CENTER_TITLE:
            info["center_title"] = True
        elif t == PP_PLACEHOLDER.SUBTITLE:
            info["subtitle"] = True
        elif t in BODY_TYPES and _area(prs, ph) >= BIG:
            info["big_body"] += 1
        elif t in PICTURE_TYPES:
            info["pictures"] += 1
        elif t in OTHER_CONTENT:
            info["other"] += 1
        elif t == PP_PLACEHOLDER.FOOTER:
            info["footer"] = True
        elif t == PP_PLACEHOLDER.SLIDE_NUMBER:
            info["slide_number"] = True
    return info


def find_layout(prs, name: str):
    lays = all_layouts(prs)
    want = name.strip().lower()
    exact = [lay for lay in lays if lay.name.strip().lower() == want]
    if exact:
        return exact[0]
    part = [lay for lay in lays if want in lay.name.lower()]
    if part:  # "closing" -> "Closing" rather than "Closing with two names"
        return min(part, key=lambda lay: len(lay.name.strip()))
    names = ", ".join(repr(lay.name.strip()) for lay in lays)
    raise PlanError([f"No layout named {name!r}. Layouts: {names}"])


def pick_layouts(prs, wanted: dict | None = None) -> dict:
    """Layouts for 'title', 'content' and 'picture' slides (picture may be None).

    Order: the plan's "layouts", then layouts named "SlideSync title/content/picture" in the
    template, then by placeholders: title + subtitle; title + one large text area; title + one
    large text area + one picture area.
    """
    lays = all_layouts(prs)
    kinds = [(lay, _kind(prs, lay)) for lay in lays]
    picks: dict = {}
    for role in ROLES:
        if wanted and wanted.get(role):
            picks[role] = find_layout(prs, wanted[role])
            continue
        tagged = [lay for lay in lays if re.search(rf"slide\s*sync[\s_-]*{role}", lay.name, re.I)]
        if tagged:
            picks[role] = tagged[0]

    def first(pred, prefer=()):
        cands = [lay for lay, k in kinds if pred(k)]
        if prefer:  # layouts with special purposes go last
            cands.sort(key=lambda lay: any(w in lay.name.lower() for w in SPECIAL_WORDS))
        for word in prefer:
            for lay in cands:
                if word in lay.name.lower():
                    return lay
        return cands[0] if cands else None

    def titled(k):
        return k["title"] or k["center_title"]

    def title_only():
        """A layout with just a title near the top: the points go below it."""
        def title_top(lay):
            t = next(p for p in lay.placeholders if p.placeholder_format.type in TITLE_TYPES)
            return t.top or 0

        cands = [lay for lay, k in kinds if titled(k) and not k["big_body"] and not k["pictures"]
                 and not k["other"] and title_top(lay) < prs.slide_height * 0.3]
        cands.sort(key=lambda lay: (any(w in lay.name.lower() for w in SPECIAL_WORDS),
                                    sum(p.placeholder_format.type not in LATENT_TYPES for p in lay.placeholders)))
        return cands[0] if cands else None

    def plain_title(k):
        return titled(k) and not k["big_body"] and not k["pictures"] and not k["other"]

    if "title" not in picks:
        named = [lay for lay, k in kinds if plain_title(k)
                 and any(w in lay.name.lower() for w in TITLE_WORDS)
                 and not any(w in lay.name.lower() for w in ("section", "ending", "closing", "end "))]
        picks["title"] = (first(lambda k: k["center_title"] and k["subtitle"] and not k["big_body"])
                          or first(lambda k: titled(k) and k["subtitle"] and not k["big_body"])
                          or (named[0] if named else None)
                          or first(lambda k: k["center_title"] and not k["big_body"] and not k["pictures"]))
    if "content" not in picks:
        picks["content"] = (first(lambda k: titled(k) and k["big_body"] == 1 and not k["pictures"]
                                  and not k["other"], CONTENT_WORDS)
                            or title_only()
                            or first(lambda k: not any(v for key, v in k.items()
                                                       if key not in ("footer", "slide_number")))
                            or lays[0])
    if "picture" not in picks:
        picks["picture"] = first(lambda k: titled(k) and k["big_body"] == 1 and k["pictures"] == 1
                                 and not k["other"])
    picks["title"] = picks["title"] or picks["content"]
    return picks


def template_report(prs, template: Path | None, wanted: dict | None = None) -> str:
    picks = pick_layouts(prs, wanted)
    W, H = prs.slide_width, prs.slide_height
    lines = [f"Template: {template.name if template else 'none (plain 16:9 deck)'}",
             f"Slide size: {W / 914400:.2f} x {H / 914400:.2f} in"
             + ("" if abs(W / H - 16 / 9) < 0.02 else " (not 16:9: the video will have black bars)"),
             "", "Layouts:"]
    for lay in all_layouts(prs):
        k = _kind(prs, lay)
        parts = [n.replace("_", " ") for n in ("title", "center_title", "subtitle") if k[n]]
        if k["big_body"]:
            parts.append(f"{k['big_body']} large text area(s)")
        if k["pictures"]:
            parts.append(f"{k['pictures']} picture area(s)")
        if k["other"]:
            parts.append("chart/table area")
        role = [r for r in ROLES if picks.get(r) is lay]
        lines.append(f"  {lay.name.strip()!r}: {', '.join(parts) or 'no title or text area'}"
                     + (f"   <- used for {'/'.join(role)} slides" if role else ""))
    lines += ["", "Notes:"]
    ck = _kind(prs, picks["content"])
    if not (ck["big_body"] == 1 and (ck["title"] or ck["center_title"])):
        lines.append("  - No layout with a title and one large text area. Points are placed below the title on "
                     f"{picks['content'].name.strip()!r}. Add a 'Title and Content' layout for best results.")
    tk = _kind(prs, picks["title"])
    if picks["title"] is picks["content"] or not tk["subtitle"]:
        lines.append("  - No title slide layout with a title and a subtitle. The first slide uses "
                     f"{picks['title'].name.strip()!r}.")
    if picks["picture"] is None:
        lines.append("  - No layout with a title, a text area and a picture area: pictures are placed to the "
                     "right of the points.")
    has_footer = any(_kind(prs, picks[r])["footer"] for r in ("content",))
    has_number = any(_kind(prs, picks[r])["slide_number"] for r in ("content",))
    lines.append(f"  - Footer placeholder: {'yes' if has_footer else 'no'}; slide number placeholder: "
                 f"{'yes' if has_number else 'no'} (used when the plan sets \"footer\" / \"slide_numbers\").")
    style = text_style(picks["content"], "body")
    bullet = style.find(qn("a:buChar")) is not None or style.find(qn("a:buAutoNum")) is not None
    lines.append(f"  - Points use the template's body text style ({'with' if bullet else 'without'} bullets).")
    room = points_capacity(prs, picks["content"], style)
    lines.append(f"  - Room for about {room} one-line points per content slide."
                 + (" Plan at most that many points per slide." if room < 5 else ""))
    return "\n".join(lines)


def points_capacity(prs, layout, style) -> int:
    """How many one-line points fit on a content slide of this layout (at 20 pt or more)."""
    W, H = prs.slide_width, prs.slide_height
    bodies = [p for p in layout.placeholders if p.placeholder_format.type in BODY_TYPES and _area(prs, p) >= BIG]
    if bodies:
        b = max(bodies, key=lambda p: _area(prs, p))
        top, height, width = b.top, b.height, b.width
    else:
        t = next((p for p in layout.placeholders if p.placeholder_format.type in TITLE_TYPES), None)
        top = (t.top + t.height if t is not None else int(H * 0.22)) + int(H * 0.05)
        height, width = 0, int(W * 0.9)
    height = max(height, _bottom_limit(prs, layout, top) - top)
    m = _style_metrics(style)
    one = _point_height({"text": "x"}, 20, width, m) + int(20 * 0.5 * 12700)
    return max(0, min(6, int((height + int(20 * 0.5 * 12700)) / one)))


# =========================================================================== text styles

PPR_ORDER = ["lnSpc", "spcBef", "spcAft", ("buClrTx", "buClr"), ("buSzTx", "buSzPct", "buSzPts"),
             ("buFontTx", "buFont"), ("buNone", "buAutoNum", "buChar", "buBlip"), "tabLst", "defRPr", "extLst"]
RPR_ORDER = ["ln", ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"),
             ("effectLst", "effectDag"), "highlight", ("uLnTx", "uLn"), ("uFillTx", "uFill"),
             "latin", "ea", "cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst"]


def _group(order: list, tag) -> int:
    local = tag.split("}")[-1] if isinstance(tag, str) else ""
    for i, g in enumerate(order):
        if local == g or (isinstance(g, tuple) and local in g):
            return i
    return len(order)


def _merge(base, over, order: list) -> None:
    """Apply the properties in `over` on top of `base` (both a:lvl1pPr or both a:defRPr)."""
    for k, v in over.attrib.items():
        base.set(k, v)
    for child in over:
        if not isinstance(child.tag, str):
            continue
        if child.tag == qn("a:defRPr"):
            existing = base.find(qn("a:defRPr"))
            if existing is None:
                base.append(deepcopy(child))
            else:
                _merge(existing, child, RPR_ORDER)
            continue
        g = _group(order, child.tag)
        for old in [c for c in base if _group(order, c.tag) == g]:
            base.remove(old)
        base.append(deepcopy(child))
    kids = sorted(list(base), key=lambda c: _group(order, c.tag))
    for c in list(base):
        base.remove(c)
    for c in kids:
        base.append(c)


def _lvl1(el):
    return None if el is None else el.find(".//" + qn("a:lstStyle") + "/" + qn("a:lvl1pPr"))


def text_style(layout, kind: str, layout_ph=None):
    """The template's level-1 paragraph style for body text or titles, as one a:lvl1pPr element.

    Follows PowerPoint's inheritance: master text style, master placeholder, layout placeholder.
    """
    master = layout.slide_master
    types = BODY_TYPES if kind == "body" else TITLE_TYPES
    tx = master._element.find(qn("p:txStyles"))
    base = None if tx is None else tx.find(qn("p:bodyStyle" if kind == "body" else "p:titleStyle"))
    lvl = None if base is None else base.find(qn("a:lvl1pPr"))
    style = deepcopy(lvl) if lvl is not None else OxmlElement("a:lvl1pPr")
    master_ph = next((p for p in master.placeholders if p.placeholder_format.type in types), None)
    if layout_ph is None:
        layout_ph = next((p for p in layout.placeholders if p.placeholder_format.type in types), None)
    for src in (master_ph, layout_ph):
        over = _lvl1(src._element) if src is not None else None
        if over is not None:
            _merge(style, over, PPR_ORDER)
    return style


def _style_metrics(style) -> dict:
    d = style.find(qn("a:defRPr"))
    ln = style.find(qn("a:lnSpc") + "/" + qn("a:spcPct"))
    before = style.find(qn("a:spcBef"))
    m = {
        "size": int(d.get("sz")) / 100 if d is not None and d.get("sz") else None,
        "caps": d is not None and d.get("cap") == "all",
        "line": int(ln.get("val")) / 100000 if ln is not None else 1.0,
        "marL": int(style.get("marL", 0)),
        "before_pt": 0.0, "before_pct": 0.0,
    }
    if before is not None:
        pts, pct = before.find(qn("a:spcPts")), before.find(qn("a:spcPct"))
        if pts is not None:
            m["before_pt"] = int(pts.get("val")) / 100
        if pct is not None:
            m["before_pct"] = int(pct.get("val")) / 100000
    return m


def _apply_style(shape, style) -> None:
    txBody = shape.text_frame._txBody
    lst = txBody.find(qn("a:lstStyle"))
    if lst is None:
        lst = OxmlElement("a:lstStyle")
        txBody.insert(1, lst)
    for c in list(lst):
        lst.remove(c)
    lst.append(deepcopy(style))


# =========================================================================== geometry

def slug(text: str, limit: int = 24) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    return t[:limit].rstrip("_") or "item"


class Box:
    def __init__(self, left, top, width, height):
        self.left, self.top, self.width, self.height = int(left), int(top), int(width), int(height)

    @property
    def bottom(self):
        return self.top + self.height


def _remove(shape) -> None:
    el = shape._element
    el.getparent().remove(el)


def _lines(text: str, size_pt: float, width_emu: int, indent_emu: int = 0, caps: bool = False,
           char_width: float = 0.0) -> int:
    usable_pt = width_emu / 12700 - 14.4 - indent_emu / 12700  # minus text box insets and indent
    per_line = max(6, int(usable_pt / (size_pt * ((char_width or CHAR_WIDTH) + (0.12 if caps else 0)))))
    lines, cur = 1, 0
    for word in text.split():
        need = len(word) + (1 if cur else 0)
        if cur + need > per_line and cur:
            lines, cur = lines + 1, len(word)
        else:
            cur += need
    return lines


def _point_height(point: dict, size: float, width: int, m: dict) -> int:
    line = 1.2 * m["line"]
    h = _lines(point["text"], size, width, m["marL"], m["caps"]) * size * line
    if point.get("detail"):
        h += _lines(point["detail"], size * 0.75, width, m["marL"], m["caps"]) * size * 0.75 * line + size * 0.2
    h += m["before_pt"] + m["before_pct"] * size
    return int((h + 7.2) * 12700)  # + top/bottom insets


def add_points(slide, n: int, points: list[dict], region: Box, style, bottom: int | None = None) -> None:
    """Stack the points as separate text boxes in `region`.

    Uses the largest font size that fits. If the template's text area is too small even at 18 pt,
    the points may continue below it, down to `bottom` (above the footer).
    """
    m = _style_metrics(style)
    tall = Box(region.left, region.top, region.width, max(region.height, (bottom or 0) - region.top))
    attempts = [(region, s) for s in (28, 26, 24, 22, 20, 18)] + [(tall, s) for s in (24, 22, 20, 18)]
    for area, size in attempts:
        if size > 24 and len(points) > 3:
            continue
        heights = [_point_height(p, size, area.width, m) for p in points]
        gap = int(size * 0.5 * 12700)
        if sum(heights) + gap * (len(points) - 1) <= area.height:
            break
    else:
        raise PlanError([f"Slide {n}: the points do not fit on the slide even at 18 pt. "
                         "Shorten them, drop a 'detail', or split the slide."])
    top = region.top
    for k, (p, h) in enumerate(zip(points, heights), 1):
        box = slide.shapes.add_textbox(Emu(region.left), Emu(top), Emu(region.width), Emu(h))
        box.name = f"click{k}_{slug(p['text'])}"
        _apply_style(box, style)
        tf = box.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.vertical_anchor = MSO_ANCHOR.TOP
        para = tf.paragraphs[0]
        para.text = p["text"].strip()
        for run in para.runs:
            run.font.size = Pt(size)
        if p.get("detail"):
            d = tf.add_paragraph()
            d.text = p["detail"].strip()
            pPr = d._p.get_or_add_pPr()
            bullet = any(style.find(qn(t)) is not None for t in ("a:buChar", "a:buAutoNum", "a:buBlip"))
            hanging = int(style.get("indent", 0)) < 0
            # line the detail up with the point's text, not with its bullet
            pPr.set("marL", str(m["marL"] + (int(size * 0.75 * 12700) if bullet and not hanging else 0)))
            pPr.set("indent", "0")
            pPr.insert(0, OxmlElement("a:buNone"))
            d.space_before = Pt(size * 0.2)
            for run in d.runs:
                run.font.size = Pt(round(size * 0.75))
        top += h + gap


def add_picture_fit(slide, path: Path, box: Box):
    pic = slide.shapes.add_picture(str(path), Emu(box.left), Emu(box.top))
    scale = min(box.width / pic.width, box.height / pic.height)
    pic.width, pic.height = int(pic.width * scale), int(pic.height * scale)
    pic.left = box.left + (box.width - pic.width) // 2
    pic.top = box.top + (box.height - pic.height) // 2
    pic.name = "Picture " + slug(path.stem)
    return pic


def _bottom_limit(prs, layout, top: int) -> int:
    """Lowest y for content: above footer, date and slide number areas."""
    limit = int(prs.slide_height * 0.92)
    for ph in list(layout.placeholders) + list(layout.slide_master.placeholders):
        if ph.placeholder_format.type in LATENT_TYPES and ph.top is not None and ph.top > top:
            limit = min(limit, ph.top - int(prs.slide_height * 0.02))
    return limit


def fit_title(title: str, box: Box, style) -> float | None:
    """Font size (pt) at which the title fits its area: the template's size, or smaller, down to 60%.

    None if it doesn't fit even then.
    """
    m = _style_metrics(style)
    base = m["size"] or 44
    for scale in (1.0, 0.9, 0.8, 0.7, 0.6):
        size = base * scale
        rows = max(1, int((box.height / 12700 - 7.2) / (size * 1.2 * m["line"]) + 0.2))
        if _lines(title, size, box.width, 0, m["caps"], TITLE_CHAR_WIDTH) <= rows:
            return None if scale == 1.0 else size  # None: keep the template's size
    return -1.0


def _add_latent(slide, layout, ph_type, text: str | None = None) -> None:
    src = next((p for p in layout.placeholders if p.placeholder_format.type == ph_type), None)
    if src is None:
        return
    slide.shapes.clone_placeholder(src)
    ph = slide.shapes[-1]
    if text is not None:
        ph.text_frame.text = text
    else:  # slide number field
        p = ph.text_frame.paragraphs[0]._p
        fld = OxmlElement("a:fld")
        fld.set("id", "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}")
        fld.set("type", "slidenum")
        t = OxmlElement("a:t")
        t.text = "‹#›"
        fld.append(t)
        p.append(fld)


def build_slide(prs, picks: dict, n: int, spec: dict, base_dir: Path, plan: dict) -> list[str]:
    """Add one slide; return warnings."""
    warns = []
    points = spec.get("points") or []
    kind = spec.get("type") or ("title" if n == 1 and not points else "content")
    image = None
    if spec.get("image"):
        image = Path(spec["image"]) if Path(spec["image"]).is_absolute() else base_dir / spec["image"]
        if not image.exists():
            raise PlanError([f"Slide {n}: image {str(image)!r} not found."])
    if spec.get("layout"):
        layout = find_layout(prs, spec["layout"])
    elif kind == "title":
        layout = picks["title"]
    elif image is not None and picks["picture"] is not None:
        layout = picks["picture"]
    else:
        layout = picks["content"]
    slide = prs.slides.add_slide(layout)
    W, H = prs.slide_width, prs.slide_height
    margin = int(W * 0.05)

    # Take positions from the layout: a slide placeholder finds its layout placeholder by idx, which
    # some templates leave ambiguous. python-pptx clones the layout's placeholders in document order
    # (slide.placeholders would sort them by idx).
    phs = [sh for sh in slide.shapes if sh.is_placeholder]
    layout_phs = list(layout.iter_cloneable_placeholders())
    pairs = dict(zip(map(id, phs), layout_phs)) if len(phs) == len(layout_phs) else {}

    def geo(ph) -> Box:
        src = pairs.get(id(ph), ph)
        return Box(src.left or 0, src.top or 0, src.width or 0, src.height or 0)

    def pin(ph) -> None:  # write the position into the slide, so every program places it the same
        b = geo(ph)
        if b.width and b.height:
            ph.left, ph.top, ph.width, ph.height = Emu(b.left), Emu(b.top), Emu(b.width), Emu(b.height)

    def area(ph) -> float:
        b = geo(ph)
        return b.width * b.height / (W * H)

    title_ph = next((p for p in phs if p.placeholder_format.type in TITLE_TYPES), None)
    title = " ".join(str(spec["title"]).split())
    if title_ph is not None:
        pin(title_ph)
        title_ph.text_frame.text = title
        title_box = geo(title_ph)
        size = fit_title(title, title_box, text_style(layout, "title"))
        if size is not None and size < 0:
            raise PlanError([f"Slide {n}: the title is too long for the template's title area. Shorten it."])
        if size:
            for run in title_ph.text_frame.paragraphs[0].runs:
                run.font.size = Pt(round(size))
    else:
        title_box = Box(margin, int(H * 0.06), W - 2 * margin, int(H * 0.16))
        tb = slide.shapes.add_textbox(Emu(title_box.left), Emu(title_box.top), Emu(title_box.width),
                                      Emu(title_box.height))
        tb.name = "Title"
        _apply_style(tb, text_style(layout, "title"))
        tb.text_frame.word_wrap = True
        tb.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
        tb.text_frame.text = title
        for run in tb.text_frame.paragraphs[0].runs:
            run.font.size = Pt(32)

    bodies = sorted((p for p in phs if p.placeholder_format.type in BODY_TYPES and area(p) >= BIG),
                    key=lambda p: -area(p))
    if not bodies and points:  # some templates only have a large "subtitle" area for text
        bodies = sorted((p for p in phs if p.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE
                         and area(p) >= BIG), key=lambda p: -area(p))
    body_layout_ph = None
    if bodies:
        b = bodies[0]
        region = geo(b)
        body_layout_ph = pairs.get(id(b))
        _remove(b)
    else:
        top = title_box.bottom + int(H * 0.05)
        region = Box(title_box.left, top, W - title_box.left - margin, _bottom_limit(prs, layout, top) - top)
    body_style = text_style(layout, "body", body_layout_ph)

    if spec.get("subtitle"):
        sub = next((p for p in phs if p.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE and p not in bodies
                    and (not points or geo(p).bottom <= region.top + int(H * 0.01))), None)
        if sub is None:
            # a small text area between the title and the content area (a "subline")
            sub = next((p for p in sorted(phs, key=lambda p: geo(p).top)
                        if p.placeholder_format.type in BODY_TYPES and p not in bodies
                        and title_box.top <= geo(p).top and geo(p).bottom <= region.top + int(H * 0.01)
                        and geo(p).left < title_box.left + title_box.width
                        and title_box.left < geo(p).left + geo(p).width), None)
        if sub is not None:
            pin(sub)
            sub.text_frame.text = spec["subtitle"].strip()
        else:  # no place for it in the layout: a text box under the title, above the points
            text = spec["subtitle"].strip()
            in_area = bool(points or bodies)  # under the title, or at the top of the layout's text area
            top = region.top if in_area else title_box.bottom + int(H * 0.02)
            h = int((_lines(text, 20, region.width) * 24 + 7.2) * 12700)
            sb = slide.shapes.add_textbox(Emu(region.left if in_area else title_box.left), Emu(top),
                                          Emu(region.width if in_area else title_box.width), Emu(h))
            sb.name = "Subtitle"
            _apply_style(sb, body_style)
            for tag in ("a:buChar", "a:buAutoNum", "a:buBlip"):
                for el in sb.text_frame._txBody.iter(qn(tag)):
                    el.getparent().replace(el, OxmlElement("a:buNone"))
            sb.text_frame.word_wrap = True
            sb.text_frame.text = text
            for run in sb.text_frame.paragraphs[0].runs:
                run.font.size, run.font.italic = Pt(20), True
            if points:
                shift = h + int(H * 0.03)
                region = Box(region.left, region.top + shift, region.width, region.height - shift)

    if image is not None:
        pic_ph = next((p for p in phs if p.placeholder_format.type in PICTURE_TYPES), None)
        if pic_ph is not None:
            pin(pic_ph)
            pic = pic_ph.insert_picture(str(image))
            pic.name = "Picture " + slug(image.stem)
        elif points:
            split = int(region.width * 0.58)
            add_picture_fit(slide, image, Box(region.left + split + margin // 2, region.top,
                                              region.width - split - margin // 2, region.height))
            region = Box(region.left, region.top, split, region.height)
        else:
            add_picture_fit(slide, image, region)

    if points:
        add_points(slide, n, points, region, body_style, _bottom_limit(prs, layout, region.top))

    # Remove placeholders that stayed empty; their prompt text would not show, but they clutter.
    for ph in list(slide.placeholders):
        if ph._element.tag == qn("p:pic"):
            continue
        if not (ph.has_text_frame and ph.text_frame.text.strip()):
            _remove(ph)

    if kind != "title":
        if plan.get("footer"):
            _add_latent(slide, layout, PP_PLACEHOLDER.FOOTER, str(plan["footer"]))
        if plan.get("slide_numbers"):
            _add_latent(slide, layout, PP_PLACEHOLDER.SLIDE_NUMBER)

    slide.notes_slide.notes_text_frame.text = plain_narration(spec)
    return warns


# =========================================================================== script

def _clean(text) -> str:
    return re.sub(r"[ \t]+", " ", str(text or "")).strip()


def narration_md(spec: dict) -> str:
    lines = []
    if _clean(spec.get("say")):
        lines.append(_clean(spec["say"]))
    for p in spec.get("points") or []:
        lines.append("[click] " + _clean(p["say"]))
    if _clean(spec.get("end")):
        lines.append(_clean(spec["end"]))
    return "\n".join(lines)


def plain_narration(spec: dict) -> str:
    text = narration_md(spec).replace("[click] ", "")
    text = re.sub(r"\[pause[^\]]*\]\s*", "", text, flags=re.I)
    return re.sub(r"\[([^\]]+)\]\(/[^)]*/\)", r"\1", text)


def script_md(plan: dict) -> str:
    out = []
    front = {k: plan[k] for k in ("voice", "speed") if plan.get(k) not in (None, "")}
    if front:
        out += ["---"] + [f"{k}: {v}" for k, v in front.items()] + ["---", ""]
    for n, s in enumerate(plan["slides"], 1):
        title = " ".join(str(s["title"]).split())
        out += [f"# Slide {n}: {title}", narration_md(s), ""]
    return "\n".join(out)


# =========================================================================== main

def geometry_problems(prs) -> list[str]:
    W, H = prs.slide_width, prs.slide_height
    probs = []
    for n, slide in enumerate(prs.slides, 1):
        for sh in slide.shapes:
            if sh.left is None or sh.width is None or not sh.name.lower().startswith("click"):
                continue
            if sh.left < 0 or sh.top < 0 or sh.left + sh.width > W + 12700 or sh.top + sh.height > H + 12700:
                probs.append(f"Slide {n}: shape {sh.name!r} reaches outside the slide.")
    return probs


def estimate_seconds(words: int, pauses: float) -> float:
    return words / WORDS_PER_MINUTE * 60 + pauses + 1.6  # + lead-in and tail


def make_deck(plan: dict, template: Path | None, base_dir: Path):
    prs = open_template(template)
    picks = pick_layouts(prs, plan.get("layouts"))
    warns = []
    for n, spec in enumerate(plan["slides"], 1):
        warns += build_slide(prs, picks, n, spec, base_dir, plan)
    return prs, picks, warns


def build(plan_path: Path, template_arg: str | None, out: Path) -> int:
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    warnings = validate_plan(plan)
    template = resolve_template(template_arg, plan.get("template"))
    prs, picks, more = make_deck(plan, template, plan_path.parent)
    warnings += more

    name = slug(plan.get("file_name") or plan["title"], 50)
    out.mkdir(parents=True, exist_ok=True)
    deck_path = out / f"{name}.pptx"
    script_path = out / f"{name}_script.md"
    prs.save(str(deck_path))
    script_path.write_text(script_md(plan), encoding="utf-8")

    # Check the saved files exactly the way the SlideSync app will.
    result = check(parse_script(script_path), read_deck(deck_path))
    problems = result.errors + geometry_problems(Presentation(str(deck_path)))
    print(f"Template: {template.name if template else 'none (plain 16:9 deck)'}")
    print("Layouts: " + ", ".join(f"{r}={picks[r].name.strip()!r}" for r in ROLES if picks.get(r) is not None))
    print("\nSlide | Title | Clicks | Words | Seconds")
    total_words, total_secs = 0, 0.0
    for n, s in enumerate(plan["slides"], 1):
        text = narration_md(s)
        pauses = sum(float(x or 1) for x in re.findall(r"\[pause\s*(\d+(?:\.\d+)?)?", text, re.I))
        words = len(re.sub(r"\[[^\]]*\]", " ", text).split())
        secs = estimate_seconds(words, pauses)
        total_words, total_secs = total_words + words, total_secs + secs
        print(f"{n} | {' '.join(str(s['title']).split())} | {len(s.get('points') or [])} | {words} | {secs:.0f}")
    print(f"\nTotal: {len(plan['slides'])} slides, {total_words} words, about {total_secs / 60:.1f} minutes")
    for w in warnings + result.warnings:
        print("WARNING:", w)
    print(f"\nDeck:   {deck_path}\nScript: {script_path}")
    if problems:
        print("\nCHECK FAILED:")
        for p in problems:
            print(" -", p)
        return 1
    print("\nCHECK OK: deck and script match. Both files are ready for SlideSync.")
    return 0


def _test_png(w: int = 480, h: int = 320) -> bytes:
    rows = b"".join(b"\x00" + bytes(v for x in range(w) for v in (60 + x * 120 // w, 110 + y * 100 // h, 170))
                    for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def test_deck(template: Path | None, out: Path) -> int:
    prs = open_template(template)
    print(template_report(prs, template))
    out.mkdir(parents=True, exist_ok=True)
    pic = out / "slidesync_test_picture.png"
    pic.write_bytes(_test_png())
    plan = json.loads(json.dumps(TEST_PLAN).replace("<test picture>", pic.name))
    picks = pick_layouts(prs)
    room = max(1, points_capacity(prs, picks["content"], text_style(picks["content"], "body")))
    if room < 5:  # show as many points as the template has room for
        plan["slides"][2]["title"] = f"{room} points: the most that fit"
        for spec in plan["slides"][1:]:
            spec["points"] = spec["points"][:room]
        plan["slides"][1].pop("subtitle")
    try:
        deck, _, warns = make_deck(plan, template, out)
    finally:
        pic.unlink()
    for w in warns:
        print("WARNING:", w)
    target = out / f"{template.stem if template else 'plain'} - SlideSync test.pptx"
    deck.save(str(target))
    print(f"\nTest deck: {target}\nOpen it and check every slide: title, points, picture, footer, slide number.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("plan", nargs="?", help="slide plan (JSON)")
    ap.add_argument("--template", help="PowerPoint template (.pptx or .potx). Default: the template in the "
                                       "skill's templates folder")
    ap.add_argument("--out", default=".", help="output folder (default: current folder)")
    ap.add_argument("--check-template", "--list-layouts", action="store_true",
                    help="show which layouts and styles of the template the builder uses, and exit")
    ap.add_argument("--test-deck", action="store_true", help="build a sample deck with the template, and exit")
    ap.add_argument("--list-templates", action="store_true", help="list the templates in the skill")
    ap.add_argument("--example", action="store_true", help="print an example plan and exit")
    a = ap.parse_args(argv)
    try:
        if a.example:
            print(json.dumps(EXAMPLE_PLAN, indent=2))
            return 0
        if a.list_templates:
            found = skill_templates()
            print("\n".join(p.stem for p in found) if found else
                  "No template in the skill: decks get a plain design. Put the company template (.pptx) into "
                  "the skill's templates folder.")
            return 0
        if a.check_template or a.test_deck:
            wanted = None
            if a.plan:
                wanted = json.loads(Path(a.plan).read_text(encoding="utf-8-sig")).get("template")
            template = resolve_template(a.template, wanted)
            if a.test_deck:
                return test_deck(template, Path(a.out))
            print(template_report(open_template(template), template))
            return 0
        if not a.plan:
            ap.error("give the plan file, or --check-template / --test-deck / --example")
        return build(Path(a.plan), a.template, Path(a.out))
    except PlanError as e:
        print("PLAN ERROR, nothing was built. Fix the plan and run again:")
        for p in e.problems:
            print(" -", p)
        return 2
    except json.JSONDecodeError as e:
        print(f"PLAN ERROR: the plan is not valid JSON ({e}). Write it with json.dump.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
