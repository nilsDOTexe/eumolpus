"""Direct a lesson from a plan: animations, timing and narration, without touching its design.

    python direct.py lesson.html plan.json

The plan is JSON. Everything in it is optional:

    {
      "lesson": {"data-voice": "af_heart", "data-speed": "1.0"},
      "slides": {
        "2": {
          "attrs": {"data-transition": "fade"},
          "elements": {
            "s2-title-1": {"data-enter": "slide-up"},
            "s2-content-2-p1": {"data-step": "1"},
            "s2-content-2-p2": {"data-step": "2", "data-enter": "slide-right"},
            "s2-picture-3": {"data-enter": null}
          },
          "wrap": [{"in": "s2-content-2-p2", "text": "40 %", "id": "s2-forty", "attrs": {"data-mark": "circle"}}],
          "narration": "Two things matter. [click] First … [click] Second, [mark s2-forty] forty percent …"
        }
      }
    }

- "lesson" sets attributes of <html>; a slide's "attrs" those of its <section>; "elements" those of the
  element with that id, which must be on that slide. Slides are counted from 1 in document order.
- Only data-* attributes can be set. A value of null removes the attribute.
- "wrap" puts a span with an id (and data-* attributes) around a piece of text inside an element, so a cue
  can point at a single word or number. The text must sit in one piece inside the element.
- "narration" replaces the slide's <aside data-narration> (plain text with cues; < and & are escaped).

A lesson converted from PowerPoint carries a design fingerprint; this script can't change the design, and it
says so if the file was changed by hand in a way that did. Run check_lesson.py afterwards.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from design import stamped, verify  # noqa: E402

TAG_RE = re.compile(r"<([a-zA-Z][\w:-]*)((?:\s+[^\s\"'>/=]+(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))?)*)\s*(/?)>")
ATTR_RE = re.compile(r"\s+([^\s\"'>/=]+)(?:\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))?")
NAME_RE = re.compile(r"^data-[a-z0-9][a-z0-9-]*$")
ID_RE = re.compile(r"^[A-Za-z][\w-]*$")
COMMENT_RE = re.compile(r"<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>", re.S | re.I)


class PlanError(ValueError):
    pass


class Tag:
    def __init__(self, m: re.Match):
        self.start, self.end = m.start(), m.end()
        self.name = m.group(1).lower()
        self.self_closing = bool(m.group(3))
        self.attrs: List[Tuple[str, Optional[str]]] = []
        for a in ATTR_RE.finditer(m.group(2)):
            v = a.group(2)
            if v is not None and v[:1] in "\"'":
                v = v[1:-1]
            self.attrs.append((a.group(1).lower(), html.unescape(v) if v is not None else None))

    def get(self, name: str) -> Optional[str]:
        for k, v in self.attrs:
            if k == name:
                return v if v is not None else ""
        return None

    def render(self, changes: Dict[str, Optional[str]]) -> str:
        out, done = [], set()
        for k, v in self.attrs:
            if k in changes:
                done.add(k)
                if changes[k] is None:
                    continue
                v = changes[k]
            out.append(k if v is None else f'{k}="{html.escape(v, quote=True)}"')
        for k, v in changes.items():
            if k not in done and v is not None:
                out.append(f'{k}="{html.escape(v, quote=True)}"')
        return f"<{self.name}" + "".join(" " + a for a in out) + (" />" if self.self_closing else ">")


def _tags(source: str) -> List[Tag]:
    """Start tags outside comments, scripts and styles."""
    blanks = COMMENT_RE.sub(lambda m: " " * len(m.group(0)), source)
    return [Tag(m) for m in TAG_RE.finditer(blanks)]


def _value(v) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float, str)):
        return str(v)
    raise PlanError(f"attribute values must be text or numbers, not {type(v).__name__}")


def _attrs(where: str, attrs) -> Dict[str, Optional[str]]:
    if not isinstance(attrs, dict):
        raise PlanError(f"{where}: expected an object of attributes")
    out = {}
    for k, v in attrs.items():
        k = str(k).strip().lower()
        if not NAME_RE.match(k):
            raise PlanError(f"{where}: '{k}' is not a data-* attribute. Only data-* attributes can change; the "
                            f"design (classes, styles, positions) stays as it is")
        if k == "data-slide":
            raise PlanError(f"{where}: data-slide can't be changed")
        out[k] = _value(v)
    return out


def apply(source: str, plan: dict) -> Tuple[str, List[str]]:
    """The lesson with the plan applied, and what was done."""
    if not isinstance(plan, dict):
        raise PlanError("the plan must be a JSON object")
    unknown = set(plan) - {"lesson", "slides"}
    if unknown:
        raise PlanError(f"unknown key(s) in the plan: {', '.join(sorted(unknown))} (use 'lesson' and 'slides')")
    tags = _tags(source)
    sections = [t for t in tags if t.name == "section" and t.get("data-slide") is not None]
    if not sections:
        raise PlanError("the lesson has no <section data-slide>")
    bounds = []
    for i, t in enumerate(sections):
        end = sections[i + 1].start if i + 1 < len(sections) else len(source)
        bounds.append((t.start, end))
    by_id: Dict[str, Tag] = {}
    for t in tags:
        ident = t.get("id")
        if ident:
            by_id.setdefault(ident, t)

    def slide_of(pos: int) -> Optional[int]:
        for n, (a, b) in enumerate(bounds, 1):
            if a <= pos < b:
                return n
        return None

    edits: List[Tuple[int, int, str]] = []  # (start, end, replacement)
    done: List[str] = []
    tag_changes: Dict[int, Tuple[Tag, Dict[str, Optional[str]]]] = {}

    def change(tag: Tag, attrs: Dict[str, Optional[str]]):
        if tag.start in tag_changes:
            tag_changes[tag.start][1].update(attrs)
        else:
            tag_changes[tag.start] = (tag, dict(attrs))

    if "lesson" in plan:
        root = next((t for t in tags if t.name == "html"), None)
        if root is None:
            raise PlanError("the lesson has no <html> tag for the 'lesson' attributes")
        change(root, _attrs("lesson", plan["lesson"]))
        done.append(f"lesson: {len(plan['lesson'])} attribute(s)")
    slides = plan.get("slides", {})
    if not isinstance(slides, dict):
        raise PlanError("'slides' must be an object like {\"1\": {...}, \"2\": {...}}")
    new_ids = set()
    for key, spec in slides.items():
        try:
            n = int(str(key))
        except ValueError:
            raise PlanError(f"slide '{key}': slides are numbered from 1")
        if not 1 <= n <= len(sections):
            raise PlanError(f"slide {n}: the lesson has {len(sections)} slide(s)")
        if not isinstance(spec, dict):
            raise PlanError(f"slide {n}: expected an object")
        unknown = set(spec) - {"attrs", "elements", "wrap", "narration"}
        if unknown:
            raise PlanError(f"slide {n}: unknown key(s) {', '.join(sorted(unknown))} "
                            "(use attrs, elements, wrap, narration)")
        what = []
        if "attrs" in spec:
            change(sections[n - 1], _attrs(f"slide {n}", spec["attrs"]))
            what.append("slide attributes")
        elements = spec.get("elements", {})
        if not isinstance(elements, dict):
            raise PlanError(f"slide {n}: 'elements' must map element ids to attributes")
        for ident, attrs in elements.items():
            tag = by_id.get(ident)
            if tag is None:
                raise PlanError(f"slide {n}: there is no element with id '{ident}'")
            if slide_of(tag.start) != n:
                raise PlanError(f"slide {n}: '{ident}' is on slide {slide_of(tag.start)}, not on slide {n}")
            change(tag, _attrs(f"slide {n}, #{ident}", attrs))
        if elements:
            what.append(f"{len(elements)} element(s)")
        wraps = spec.get("wrap", [])
        if not isinstance(wraps, list):
            raise PlanError(f"slide {n}: 'wrap' must be a list")
        for w in wraps:
            edits.append(_wrap(source, n, w, by_id, slide_of, new_ids))
        if wraps:
            what.append(f"{len(wraps)} wrapped text(s)")
        if "narration" in spec:
            edits.append(_narration(source, n, bounds[n - 1], spec["narration"]))
            what.append("narration")
        done.append(f"slide {n}: " + (", ".join(what) or "nothing"))
    for tag, attrs in tag_changes.values():
        edits.append((tag.start, tag.end, tag.render(attrs)))
    edits.sort(key=lambda e: (e[0], e[1]))
    for (a1, b1, _), (a2, b2, _) in zip(edits, edits[1:]):
        if a2 < b1:
            raise PlanError("two changes of the plan touch the same text (e.g. a wrap and the narration)")
    out = source
    for a, b, text in reversed(edits):
        out = out[:a] + text + out[b:]
    return out, done


def _wrap(source: str, n: int, w, by_id, slide_of, new_ids) -> Tuple[int, int, str]:
    if not isinstance(w, dict) or not {"in", "text", "id"} <= set(w):
        raise PlanError(f"slide {n}: each wrap needs 'in' (element id), 'text' and 'id'")
    host, text, ident = str(w["in"]), str(w["text"]), str(w["id"])
    if not ID_RE.match(ident):
        raise PlanError(f"slide {n}: '{ident}' is not a usable id (letters, digits, - and _, starting with a letter)")
    if ident in by_id or ident in new_ids:
        raise PlanError(f"slide {n}: the id '{ident}' is already used")
    new_ids.add(ident)
    tag = by_id.get(host)
    if tag is None or slide_of(tag.start) != n:
        raise PlanError(f"slide {n}: there is no element '{host}' on this slide to wrap text in")
    if tag.self_closing:
        raise PlanError(f"slide {n}: '{host}' has no text")
    close = _closing(source, tag)
    inner = source[tag.end:close]
    needle = html.escape(text, quote=False)
    occ = int(w.get("occurrence", 1))
    if occ < 1:
        raise PlanError(f"slide {n}: wrap occurrence must be 1 or higher")
    # only in text, never inside a tag
    hits = 0
    for m in re.finditer(re.escape(needle), inner):
        before = inner[:m.start()]
        if before.rfind("<") > before.rfind(">"):
            continue
        if "<" in inner[m.start():m.end()]:
            continue
        hits += 1
        if hits < occ:
            continue
        attrs = _attrs(f"slide {n}, wrap '{text}'", w.get("attrs", {}))
        extra = "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in attrs.items() if v is not None)
        a = tag.end + m.start()
        return a, a + len(needle), f'<span id="{ident}"{extra}>{needle}</span>'
    raise PlanError(f"slide {n}: '{text}' isn't in #{host} in one piece (it may be split by formatting); wrap a "
                    "shorter piece or use the whole element")


def _closing(source: str, tag: Tag) -> int:
    """Where the element of a start tag ends (its closing tag), counting nested tags of the same name."""
    depth = 1
    for m in re.finditer(rf"<(/?){tag.name}\b[^>]*>", source[tag.end:], re.I):
        if m.group(0).endswith("/>"):
            continue
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return tag.end + m.start()
    raise PlanError(f"<{tag.name} id=\"{tag.get('id')}\"> is never closed")


def _narration(source: str, n: int, bound: Tuple[int, int], text) -> Tuple[int, int, str]:
    if not isinstance(text, str):
        raise PlanError(f"slide {n}: the narration must be text")
    body = html.escape(text.strip(), quote=False)
    a, b = bound
    part = source[a:b]
    m = re.search(r"(<aside\b[^>]*\bdata-narration\b[^>]*>)(.*?)(</aside>)", part, re.S | re.I)
    if m:
        return a + m.start(2), a + m.end(2), body
    end = part.lower().rfind("</section>")
    if end < 0:
        raise PlanError(f"slide {n}: its </section> is missing")
    return a + end, a + end, f"<aside data-narration>{body}</aside>\n"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    lesson, plan_path = argv
    try:
        with open(lesson, encoding="utf-8") as f:
            source = f.read()
        with open(plan_path, encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: {e}")
        return 1
    except json.JSONDecodeError as e:
        print(f"ERROR: {plan_path} is not valid JSON: {e}")
        return 1
    before = verify(source)
    try:
        out, done = apply(source, plan)
    except PlanError as e:
        print(f"ERROR: {e}. Nothing was changed.")
        return 1
    after = verify(out)
    if after and not before:  # can't happen through apply(); a guard against bugs
        print(f"ERROR: the plan would change the design ({', '.join(after)}). Nothing was changed.")
        return 1
    with open(lesson, "w", encoding="utf-8") as f:
        f.write(out)
    for d in done:
        print(d)
    if stamped(out) is not None:
        print("DESIGN KEPT" if not after else f"DESIGN CHANGED before this plan: {', '.join(after)}")
    print(f"Next: python check_lesson.py {lesson} --storyboard --preview preview")
    return 0


if __name__ == "__main__":
    sys.exit(main())
