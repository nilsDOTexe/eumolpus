"""LaTeX formulas in slide text ($x^2$, \\(…\\), $$…$$, \\[…\\]) become MathML when the page is built.

The lesson file keeps what the author wrote; only the page that preview and render load gets <math>.
The conversion needs the `latex2mathml` package; without it (the Copilot sandbox) nothing is converted
and the checker warns as before. Standard library only at import time.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

# $…$ only when it looks like math (a backslash, ^, _ or braces inside), so "$5 or $10" stays money.
LATEX_RE = re.compile(r"\$\$(.+?)\$\$|\\\((.+?)\\\)|\\\[(.+?)\\\]|(?<![\w$])\$(?=\S)([^$\n]*[\\^_{}][^$\n]*)(?<=\S)\$(?![\w$])",
                      re.S)
TAG_RE = re.compile(r"<!--.*?-->|<(/?)([a-zA-Z][\w:-]*)[^>]*?(/?)>", re.S)
# Text inside these is not slide text: styles, scripts, code samples, existing MathML, SVG, the narration.
SKIP = {"style", "script", "code", "pre", "kbd", "samp", "textarea", "math", "svg", "template", "aside"}


def available() -> bool:
    try:
        import latex2mathml.converter  # noqa: F401
    except ImportError:
        return False
    return True


def to_mathml(tex: str, display: bool = False) -> Optional[str]:
    """MathML for one formula, or None if it can't be converted (unbalanced braces, unknown commands: the
    converter accepts those silently and draws something wrong)."""
    depth = 0
    for ch in re.sub(r"\\[{}]", "", tex):
        depth += {"{": 1, "}": -1}.get(ch, 0)
        if depth < 0:
            return None
    if depth:
        return None
    try:
        from latex2mathml.converter import convert
        out = convert(tex.strip(), display="block" if display else "inline")
    except Exception:  # noqa: BLE001  any parse error of the formula
        return None
    return out if out.startswith("<math") and "\\" not in out else None


def find(source: str, start: int, end: int) -> List[Tuple[int, int, str, bool]]:
    """(start, end, formula, display) of every LaTeX formula in the text of source[start:end]."""
    out: List[Tuple[int, int, str, bool]] = []
    skip: List[str] = []
    pos = start
    while pos < end:
        m = TAG_RE.search(source, pos, end)
        stop = m.start() if m else end
        if not skip and stop > pos:
            for f in LATEX_RE.finditer(source, pos, stop):
                tex = next(g for g in f.groups() if g is not None)
                out.append((f.start(), f.end(), tex, f.group(0).startswith(("$$", "\\["))))
        if not m:
            break
        if m.group(2):
            name = m.group(2).lower()
            if m.group(1):  # closing tag
                if skip and skip[-1] == name:
                    skip.pop()
            elif not m.group(3) and name in SKIP:  # nested <svg> in <svg> also counts, so the pop matches
                skip.append(name)
        pos = m.end()
    return out


def replacements(source: str, spans: List[Tuple[int, int]]) -> List[Tuple[int, int, str]]:
    """(start, end, mathml) for the formulas inside the given spans (slides) that convert."""
    if not available():
        return []
    out = []
    for a, b in spans:
        for s, e, tex, display in find(source, a, b):
            ml = to_mathml(tex, display)
            if ml:
                out.append((s, e, ml))
    return out


def problems(source: str, spans: List[Tuple[int, int]]) -> List[Tuple[int, str]]:
    """(position, formula) of formulas that would show literally: all of them without latex2mathml, otherwise
    the ones that don't convert."""
    conv = available()
    out = []
    for a, b in spans:
        for s, _e, tex, display in find(source, a, b):
            if not conv or to_mathml(tex, display) is None:
                out.append((s, tex))
    return out
