"""Direct a lesson from a plan: named beats, visual clusters, causal chains, and narration, without touching design.

    python direct.py lesson.html plan.json [--brief deck-brief.json] [--check] [--validate-only]

Supports BOTH:
  1. High-level Beat / Cluster / Chain format (recommended — prevents click drift, orphan text & delay math):
     {
       "lesson": {"data-voice": "af_heart", "data-fps": "60", "data-transition": "fade"},
       "slides": {
         "2": {
           "start": [{"target": "C0", "enter": "blur-up"}],
           "beats": {
             "intake":  {"show": ["C1"], "enter": "slide-up"},
             "route":   {"chain": ["s2-conn-1", "C2"]},
             "deliver": {"chain": ["s2-conn-2", "C3"], "emphasis": "pulse"}
           },
           "narration": "Three steps run in order. [beat:intake] First, intake logs the parcel. [beat:route] Next, routing assigns a lane. [beat:deliver] Finally, [mark C3] dispatch confirms delivery."
         }
       }
     }

  2. Classic low-level per-element format (100% backwards-compatible):
     {
       "slides": {
         "2": {
           "attrs": {"data-transition": "fade"},
           "elements": {"s2-content-2-p1": {"data-step": "1", "data-enter": "slide-up"}},
           "wrap": [{"in": "s2-content-2-p1", "text": "40 %", "id": "s2-forty", "attrs": {"data-mark": "circle"}}],
           "narration": "First [click] point with [mark s2-forty] forty percent."
         }
       }
     }

Compiles [beat:name] -> [click], cluster IDs (C0, C1, ...) -> all member shapes, and chain:[A,B,C] -> data-step
+ data-after chains, validates element reveal order (orphan overlays, connector causal order) and DESIGN KEPT.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    from .design import stamped, verify
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from design import stamped, verify  # noqa: E402

TAG_RE = re.compile(r"<([a-zA-Z][\w:-]*)((?:\s+[^\s\"'>/=]+(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))?)*)\s*(/?)>")
ATTR_RE = re.compile(r"\s+([^\s\"'>/=]+)(?:\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))?")
NAME_RE = re.compile(r"^data-[a-z0-9][a-z0-9-]*$")
ID_RE = re.compile(r"^[A-Za-z][\w-]*$")
COMMENT_RE = re.compile(r"<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>", re.S | re.I)
BEAT_CUE_RE = re.compile(r"\[\s*beat\s*:\s*([A-Za-z_][\w-]*)(?:\s+([+-]\d+(?:\.\d+)?))?\s*\]", re.I)
TARGET_CUE_RE = re.compile(
    r"\[\s*(show|hide|focus|pan|mark|unmark|pulse|shake|flash|move|morph|travel|turn|scale|read)\s+([A-Za-z_][\w:.-]*)\b",
    re.I,
)

RESET_ATTRS = (
    "data-step", "data-after", "data-out", "data-enter", "data-exit", "data-delay", "data-duration",
    "data-ease", "data-ease-out", "data-emphasis", "data-stagger", "data-each", "data-stagger-of",
    "data-stagger-from", "data-stagger-max", "data-ambient", "data-morph-id", "data-from", "data-to",
    "data-decimals", "data-zoom", "data-mark", "data-mark-color", "data-mark-fit",
)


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


# --- Brief & Cluster Helpers --------------------------------------------------------------------------

def _brief_slide(brief: Optional[dict], slide_no: int) -> Optional[dict]:
    if not brief or not isinstance(brief.get("slides"), list):
        return None
    for s in brief["slides"]:
        if int(s.get("number", -1)) == slide_no:
            return s
    return None


def _cluster_lookup(bslide: Optional[dict]) -> Tuple[Dict[str, dict], set[str], Dict[str, Tuple[str, Optional[str]]]]:
    """Return (clusters_by_id, connector_ids, suggested_effects_by_elem_id) for one slide."""
    clusters: Dict[str, dict] = {}
    conn_ids: set[str] = set()
    suggested: Dict[str, Tuple[str, Optional[str]]] = {}
    if not bslide:
        return clusters, conn_ids, suggested
    for c in bslide.get("clusters", []):
        cid = str(c["id"])
        clusters[cid] = c
        eff = str(c.get("suggested_enter") or "slide-up")
        ease = c.get("suggested_ease")
        for mid in c.get("member_ids", []):
            suggested[mid] = (eff, ease)
        for part in c.get("parts", []):
            suggested[part["id"]] = (eff, ease)
    for e in bslide.get("connections", []):
        cid = str(e["id"])
        conn_ids.add(cid)
        suggested[cid] = ("draw", None)
    for e in bslide.get("free_connectors", []):
        cid = str(e["id"])
        conn_ids.add(cid)
        suggested[cid] = ("draw", None)
    return clusters, conn_ids, suggested


def _expand_target(
    token: str,
    clusters: Dict[str, dict],
    slide_no: int,
) -> Tuple[List[str], str]:
    """Expand a cluster id (e.g. 'C1') or raw element id ('#s2-box-1' or 's2-box-1') into (member_ids, anchor_id)."""
    raw = str(token).strip().lstrip("#")
    if raw in clusters:
        c = clusters[raw]
        members = [str(m) for m in c.get("member_ids") or [c["anchor_id"]]]
        anchor = str(c.get("anchor_id") or members[0])
        return members, anchor
    if re.fullmatch(r"C\d+", raw) and clusters:
        avail = ", ".join(sorted(clusters))
        raise PlanError(f"slide {slide_no}: unknown cluster '{raw}' (available: {avail})")
    return [raw], raw


def _rewrite_cluster_cues(narration: str, clusters: Dict[str, dict]) -> str:
    """Resolve cluster IDs inside targeted cues like [mark C2] or [focus C1 1.5] -> anchor element id."""
    if not clusters:
        return narration

    def _sub(m: re.Match) -> str:
        kind, tgt = m.group(1), m.group(2)
        if tgt in clusters:
            anchor = str(clusters[tgt].get("anchor_id") or clusters[tgt]["member_ids"][0])
            return f"[{kind} {anchor}"
        return m.group(0)

    return TARGET_CUE_RE.sub(_sub, narration)


def _compile_slide_beats(
    slide_no: int,
    spec: dict,
    bslide: Optional[dict],
) -> Tuple[Dict[str, Dict[str, Optional[str]]], Optional[str], bool]:
    """Compile high-level `start` + `beats` + `[beat:name]` narration into concrete element data-* dicts.

    Returns (compiled_elements, compiled_narration, should_reset_existing).
    """
    clusters, conn_ids, suggested = _cluster_lookup(bslide)
    has_high_level = bool("beats" in spec or "start" in spec or spec.get("reset"))
    narration = spec.get("narration")
    compiled: Dict[str, Dict[str, Optional[str]]] = {}

    def _put(eid: str, attrs: Dict[str, Optional[str]]) -> None:
        compiled.setdefault(eid, {}).update(attrs)

    def _default_effect(eid: str, override_enter: Optional[str], override_ease: Optional[str]) -> Tuple[str, Optional[str]]:
        if eid in conn_ids:
            # Connectors always trace cleanly with `draw` unless explicitly set to fade/appear
            if override_enter in ("fade", "appear", "draw"):
                return override_enter, override_ease
            return "draw", override_ease
        if override_enter:
            return override_enter, override_ease
        s_eff, s_ease = suggested.get(eid, ("slide-up", None))
        return s_eff, override_ease if override_ease is not None else s_ease

    # Normalize list-style beats ([{"id": "b1", ...}, {"at": "start", ...}]) into canonical start + dict beats
    beats = spec.get("beats")
    extra_starts: List[dict] = []
    if isinstance(beats, list):
        beats_dict: Dict[str, dict] = {}
        for idx, b in enumerate(beats):
            if not isinstance(b, dict):
                raise PlanError(f"slide {slide_no}: each entry in 'beats' list must be an object")
            if b.get("at") == "start":
                targets = list(b.get("show") or []) + list(b.get("chain") or [])
                prev_t = None
                for ti, t in enumerate(targets):
                    entry = {"target": t}
                    for k in ("enter", "ease", "delay", "duration", "ambient"):
                        if b.get(k) is not None and (k != "delay" or ti == 0):
                            entry[k] = b[k]
                    if prev_t is not None and b.get("chain"):
                        entry["after"] = prev_t
                    extra_starts.append(entry)
                    prev_t = t
            else:
                bid = str(b.get("id") or f"b{idx + 1}")
                bcopy = {k: v for k, v in b.items() if k not in ("id", "at")}
                beats_dict[bid] = bcopy
        beats = beats_dict

    # 1. Slide-start entrances
    if "start" in spec or extra_starts:
        starts = (list(spec["start"]) if "start" in spec and isinstance(spec["start"], list) else []) + extra_starts
        if "start" in spec and not isinstance(spec["start"], list):
            raise PlanError(f"slide {slide_no}: 'start' must be a list of targets or objects")
        for item in starts:
            if isinstance(item, str):
                item = {"target": item}
            if not isinstance(item, dict) or "target" not in item:
                raise PlanError(f"slide {slide_no}: each 'start' entry needs 'target'")
            members, _ = _expand_target(str(item["target"]), clusters, slide_no)
            after_tok = item.get("after")
            after_anchor = _expand_target(str(after_tok), clusters, slide_no)[1] if after_tok else None
            for mid in members:
                eff, ease = _default_effect(mid, item.get("enter"), item.get("ease"))
                a: Dict[str, Optional[str]] = {"data-enter": eff}
                if ease:
                    a["data-ease"] = str(ease)
                if after_anchor:
                    a["data-after"] = after_anchor
                if item.get("delay") is not None:
                    a["data-delay"] = _value(item["delay"])
                if item.get("duration") is not None:
                    a["data-duration"] = _value(item["duration"])
                if item.get("ambient") is not None:
                    a["data-ambient"] = _value(item["ambient"])
                _put(mid, a)

    # 2. Named beats -> deterministic [click] ordering + data-step + data-after chains
    if beats is not None:
        if not isinstance(beats, dict):
            raise PlanError(f"slide {slide_no}: 'beats' must be an object mapping beat names to actions")
        if narration is None:
            raise PlanError(f"slide {slide_no}: 'beats' requires 'narration' containing [beat:<name>] markers")
        if not isinstance(narration, str):
            raise PlanError(f"slide {slide_no}: 'narration' must be text")

        # Rewrite cluster IDs inside [mark C1], [focus C2 1.5], etc.
        narration = _rewrite_cluster_cues(narration, clusters)

        # Discover [beat:name] markers in exact spoken order and rewrite them to [click]
        beat_order: List[str] = []
        seen_beats: set[str] = set()

        def _replace_beat(m: re.Match) -> str:
            bname = m.group(1)
            offset = m.group(2)
            if bname not in beats:
                avail = ", ".join(beats.keys())
                raise PlanError(f"slide {slide_no}: [beat:{bname}] is not defined in 'beats' (defined: {avail})")
            if bname in seen_beats:
                raise PlanError(f"slide {slide_no}: [beat:{bname}] is used more than once in narration")
            seen_beats.add(bname)
            beat_order.append(bname)
            return f"[click {offset}]" if offset else "[click]"

        narration = BEAT_CUE_RE.sub(_replace_beat, narration)
        unused = [k for k in beats if k not in seen_beats]
        if unused:
            raise PlanError(f"slide {slide_no}: beat(s) defined in 'beats' but never placed in narration: "
                            + ", ".join(f"[beat:{u}]" for u in unused))

        for step_no, bname in enumerate(beat_order, 1):
            bdef = beats[bname]
            if not isinstance(bdef, dict):
                raise PlanError(f"slide {slide_no}, beat '{bname}': expected an object")
            allowed_b = {"show", "chain", "enter", "ease", "duration", "delay", "stagger", "emphasis", "out", "exit",
                         "from", "to", "decimals"}
            bad_b = set(bdef) - allowed_b
            if bad_b:
                raise PlanError(f"slide {slide_no}, beat '{bname}': unknown key(s) {', '.join(sorted(bad_b))}")

            ov_enter = bdef.get("enter")
            ov_ease = bdef.get("ease")
            ov_dur = _value(bdef["duration"]) if bdef.get("duration") is not None else None
            base_delay = float(bdef["delay"]) if bdef.get("delay") is not None else 0.0
            stagger = float(bdef["stagger"]) if bdef.get("stagger") is not None else 0.0
            emph = bdef.get("emphasis")

            last_anchors: List[str] = []

            # Simultaneous items (`show`), optionally staggered cleanly
            show_list = bdef.get("show") or []
            if isinstance(show_list, str):
                show_list = [show_list]
            for idx, tok in enumerate(show_list):
                members, anchor = _expand_target(str(tok), clusters, slide_no)
                dly = round(base_delay + idx * stagger, 3)
                for mid in members:
                    eff, ease = _default_effect(mid, ov_enter, ov_ease)
                    a: Dict[str, Optional[str]] = {"data-step": str(step_no), "data-enter": eff}
                    if ease:
                        a["data-ease"] = str(ease)
                    if ov_dur is not None:
                        a["data-duration"] = ov_dur
                    if dly > 0:
                        a["data-delay"] = f"{dly:g}"
                    for k in ("from", "to", "decimals"):
                        if bdef.get(k) is not None:
                            a[f"data-{k}"] = _value(bdef[k])
                    _put(mid, a)
                last_anchors = members

            # Sequential items (`chain`): A enters at step_no, B data-after=A, C data-after=B!
            chain_list = bdef.get("chain") or []
            if isinstance(chain_list, str):
                chain_list = [chain_list]
            prev_anchor: Optional[str] = last_anchors[0] if last_anchors else None
            for idx, tok in enumerate(chain_list):
                members, anchor = _expand_target(str(tok), clusters, slide_no)
                for mid in members:
                    eff, ease = _default_effect(mid, ov_enter, ov_ease)
                    a = {"data-enter": eff}
                    if prev_anchor is None:
                        a["data-step"] = str(step_no)
                        if base_delay > 0:
                            a["data-delay"] = f"{base_delay:g}"
                    else:
                        a["data-after"] = prev_anchor
                        if stagger > 0:
                            a["data-delay"] = f"{stagger:g}"
                    if ease:
                        a["data-ease"] = str(ease)
                    if ov_dur is not None:
                        a["data-duration"] = ov_dur
                    elif mid in conn_ids:
                        # Crisp brisk connector draw so the chained destination box follows smoothly
                        a["data-duration"] = "0.45"
                    _put(mid, a)
                prev_anchor = anchor
                last_anchors = members

            if emph and last_anchors:
                _put(last_anchors[0], {"data-emphasis": str(emph)})

            # Optional exits on this beat (`out`)
            out_list = bdef.get("out") or []
            if isinstance(out_list, str):
                out_list = [out_list]
            for tok in out_list:
                members, _ = _expand_target(str(tok), clusters, slide_no)
                for mid in members:
                    a = {"data-out": str(step_no)}
                    if bdef.get("exit"):
                        a["data-exit"] = str(bdef["exit"])
                    _put(mid, a)
    elif isinstance(narration, str):
        narration = _rewrite_cluster_cues(narration, clusters)
        if BEAT_CUE_RE.search(narration):
            raise PlanError(f"slide {slide_no}: narration contains [beat:...] markers but 'beats' is missing")

    return compiled, narration, has_high_level


def apply(source: str, plan: dict, brief: Optional[dict] = None) -> Tuple[str, List[str]]:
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
    tags_by_slide: Dict[int, List[Tag]] = {i: [] for i in range(1, len(sections) + 1)}

    def slide_of(pos: int) -> Optional[int]:
        for n, (a, b) in enumerate(bounds, 1):
            if a <= pos < b:
                return n
        return None

    for t in tags:
        sn = slide_of(t.start)
        if sn is not None and t is not sections[sn - 1]:
            tags_by_slide[sn].append(t)
        ident = t.get("id")
        if ident:
            by_id.setdefault(ident, t)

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
        unknown = set(spec) - {"attrs", "start", "beats", "elements", "wrap", "narration", "reset"}
        if unknown:
            raise PlanError(f"slide {n}: unknown key(s) {', '.join(sorted(unknown))} "
                            "(use attrs, start, beats, elements, wrap, narration)")
        what = []
        bslide = _brief_slide(brief, n)
        compiled_elems, compiled_narr, should_reset = _compile_slide_beats(n, spec, bslide)
        if should_reset:
            # Clear stale animation attributes on this slide before re-applying a beat/start plan
            for t in tags_by_slide[n]:
                clear = {a: None for a in RESET_ATTRS if t.get(a) is not None}
                if clear:
                    change(t, clear)

        if "attrs" in spec:
            change(sections[n - 1], _attrs(f"slide {n}", spec["attrs"]))
            what.append("slide attributes")

        # Merge compiled beat/start attributes first, then any explicit low-level element overrides
        merged_elements: Dict[str, Dict[str, Optional[str]]] = dict(compiled_elems)
        elements = spec.get("elements", {})
        if not isinstance(elements, dict):
            raise PlanError(f"slide {n}: 'elements' must map element ids to attributes")
        clusters, _, _ = _cluster_lookup(bslide)
        for ident, attrs in elements.items():
            norm = _attrs(f"slide {n}, #{ident}", attrs)
            members, _ = _expand_target(ident, clusters, n) if ident in clusters else ([ident], ident)
            for mid in members:
                merged_elements.setdefault(mid, {}).update(norm)

        for ident, attrs in merged_elements.items():
            tag = by_id.get(ident)
            if tag is None:
                raise PlanError(f"slide {n}: there is no element with id '{ident}'")
            if slide_of(tag.start) != n:
                raise PlanError(f"slide {n}: '{ident}' is on slide {slide_of(tag.start)}, not on slide {n}")
            change(tag, _attrs(f"slide {n}, #{ident}", attrs))

        if spec.get("beats"):
            what.append(f"{len(spec['beats'])} beat(s)")
        if merged_elements:
            what.append(f"{len(merged_elements)} element(s)")
        wraps = spec.get("wrap", [])
        if not isinstance(wraps, list):
            raise PlanError(f"slide {n}: 'wrap' must be a list")
        for w in wraps:
            edits.append(_wrap(source, n, w, by_id, slide_of, new_ids))
        if wraps:
            what.append(f"{len(wraps)} wrapped text(s)")
        if "narration" in spec:
            edits.append(_narration(source, n, bounds[n - 1], compiled_narr if compiled_narr is not None else spec["narration"]))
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


# --- Order & Reveal Integrity Validator ---------------------------------------------------------------

def validate_order(source: str, brief: Optional[dict]) -> List[str]:
    """Check semantic reveal order against deck-brief.json: orphan overlapping text & connector causality."""
    if not brief or not isinstance(brief.get("slides"), list):
        return []
    tags = _tags(source)
    sections = [t for t in tags if t.name == "section" and t.get("data-slide") is not None]
    bounds = [(t.start, sections[i + 1].start if i + 1 < len(sections) else len(source))
              for i, t in enumerate(sections)]

    def slide_of(pos: int) -> Optional[int]:
        for n, (a, b) in enumerate(bounds, 1):
            if a <= pos < b:
                return n
        return None

    slide_tags: Dict[int, Dict[str, Tag]] = {i: {} for i in range(1, len(sections) + 1)}
    for t in tags:
        ident = t.get("id")
        if ident:
            sn = slide_of(t.start)
            if sn is not None:
                slide_tags[sn][ident] = t

    issues: List[str] = []
    for bsl in brief["slides"]:
        sn = int(bsl.get("number", 0))
        if sn not in slide_tags:
            continue
        tmap = slide_tags[sn]

        # Build effective (step, chain_depth) for each element on slide sn
        # (0, 0) = static at slide start; (0, d>0) = slide-start entrance; (k, d) = click k + chain depth d
        memo: Dict[str, Tuple[int, int]] = {}

        def _rank(eid: str, seen: Optional[set] = None) -> Tuple[int, int]:
            if eid in memo:
                return memo[eid]
            tag = tmap.get(eid)
            if tag is None:
                return (0, 0)
            step_v = tag.get("data-step")
            if step_v and step_v.strip().isdigit():
                r = (int(step_v), 0)
                memo[eid] = r
                return r
            after_v = (tag.get("data-after") or "").strip().lstrip("#")
            if after_v:
                seen = seen or set()
                if after_v in seen:
                    return (0, 0)
                seen.add(eid)
                ps, pd = _rank(after_v, seen)
                r = (ps, pd + 1)
                memo[eid] = r
                return r
            if tag.get("data-enter") is not None or tag.get("data-each") is not None:
                memo[eid] = (0, 1)
                return (0, 1)
            memo[eid] = (0, 0)
            return (0, 0)

        # 1. Orphan overlapping content check: inner element sitting on top of an animated card container
        for ov in bsl.get("overlaps", []):
            cont, inner = ov.get("container", ""), ov.get("inner", "")
            if cont not in tmap or inner not in tmap:
                continue
            cr = _rank(cont)
            ir = _rank(inner)
            if cr[0] >= 1 and ir[0] == 0:
                issues.append(
                    f"[slide {sn}] #{inner} sits inside animated box #{cont} (step {cr[0]}) but stays visible from "
                    f"slide start — animate their cluster together or give #{inner} step {cr[0]} / data-after=\"{cont}\"."
                )
            elif cr[0] >= 1 and ir < cr:
                issues.append(
                    f"[slide {sn}] #{inner} appears before its container box #{cont} — reveal #{cont} first or together."
                )

        # 2. Glued connector causal order check (from -> connector -> to)
        for edge in bsl.get("connections", []):
            cid = edge.get("id", "")
            fid = edge.get("from_id") or ""
            tid = edge.get("to_id") or ""
            if cid not in tmap:
                continue
            cr = _rank(cid)
            fr = _rank(fid) if fid in tmap else (0, 0)
            tr = _rank(tid) if tid in tmap else (0, 0)
            # Only flag when at least one part of the diagram is stepped
            if max(cr[0], fr[0], tr[0]) == 0:
                continue
            if cr < fr:
                issues.append(
                    f"[slide {sn}] connector #{cid} enters before its source #{fid} ({edge.get('from_cluster')} -> "
                    f"{edge.get('to_cluster')}). Chain #{cid} after #{fid} or put them on the same beat."
                )
            if tr[0] > 0 and cr > tr:
                issues.append(
                    f"[slide {sn}] connector #{cid} enters after its target #{tid} ({edge.get('from_cluster')} -> "
                    f"{edge.get('to_cluster')}). Reveal #{cid} before or with #{tid}."
                )
            ent = (tmap[cid].get("data-enter") or "").strip().lower()
            if ent.startswith("grow"):
                issues.append(
                    f"[slide {sn}] connector #{cid} uses data-enter=\"{ent}\": prefer data-enter=\"draw\" so bent/angled "
                    "connectors trace cleanly along their path."
                )

    return issues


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


def _auto_brief(lesson_path: Path, plan_path: Path, explicit: Optional[Path]) -> Optional[dict]:
    candidates = [explicit] if explicit else [
        lesson_path.parent / "deck-brief.json",
        plan_path.parent / "deck-brief.json",
    ]
    for p in candidates:
        if p and p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("lesson", type=Path)
    ap.add_argument("plan", type=Path)
    ap.add_argument("--brief", type=Path, help="deck-brief.json for cluster expansion and order validation")
    ap.add_argument("--out", type=Path, help="write result here instead of overwriting lesson")
    ap.add_argument("--validate-only", action="store_true", help="compile and validate without modifying files")
    ap.add_argument("--check", action="store_true", help="also run Eumolpus structural check if available")
    a = ap.parse_args(argv)
    try:
        source = a.lesson.read_text(encoding="utf-8")
        plan = json.loads(a.plan.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: {e}")
        return 1
    except json.JSONDecodeError as e:
        print(f"ERROR: {a.plan} is not valid JSON: {e}")
        return 1
    brief = _auto_brief(a.lesson, a.plan, a.brief)
    before = verify(source)
    try:
        out, done = apply(source, plan, brief=brief)
    except PlanError as e:
        print(f"ERROR: {e}. Nothing was changed.")
        return 1
    after = verify(out)
    if after and not before:
        print(f"ERROR: the plan would change the design ({', '.join(after)}). Nothing was changed.")
        return 1

    order_issues = validate_order(out, brief)
    if not a.validate_only:
        target = a.out or a.lesson
        target.write_text(out, encoding="utf-8")
    for d in done:
        print(d)
    if stamped(out) is not None:
        print("DESIGN KEPT" if not after else f"DESIGN CHANGED before this plan: {', '.join(after)}")
    if order_issues:
        for oi in order_issues:
            print(f"ORDER WARNING  {oi}")
        print(f"ORDER: {len(order_issues)} ordering issue(s) found — fix before delivering.")
    elif brief is not None:
        print("ORDER OK: no orphan overlays or out-of-order connectors.")

    if a.check:
        try:
            from eumolpus.check import check_source  # type: ignore

            is_skel = a.lesson.name == "lesson-skeleton.html"
            res = check_source(out, folder=None if is_skel else a.lesson.parent)
            for i in res.issues:
                print(f"{i.level.upper():8} {i}")
            if not res.ok:
                print(f"CHECK FAILED: {len(res.errors)} error(s).")
                return 1
            print("CHECK OK")
        except ImportError:
            pass

    if not a.validate_only:
        print(f"Next: python check_lesson.py {a.out or a.lesson} --storyboard")
    return 0


if __name__ == "__main__":
    sys.exit(main())
