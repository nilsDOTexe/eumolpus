"""Cross-check a narration script against a deck."""

from __future__ import annotations

from dataclasses import dataclass, field

from .deck import SlideInfo
from .script import Pause, Script


@dataclass
class CheckResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    slide_errors: dict[int, list[str]] = field(default_factory=dict)  # short messages per slide

    @property
    def ok(self) -> bool:
        return not self.errors


def check(script: Script, deck: list[SlideInfo]) -> CheckResult:
    res = CheckResult()
    by_num = {s.number: s for s in deck}

    def error(slide: int | None, long: str, short: str) -> None:
        res.errors.append(long)
        if slide is not None:
            res.slide_errors.setdefault(slide, []).append(short)

    for ss in script.slides:
        info = by_num.get(ss.number)
        if info is None:
            error(None, f"Script line {ss.line}: '# Slide {ss.number}' but the deck has only {len(deck)} slides.", "")
        elif info.hidden:
            res.warnings.append(f"Slide {ss.number} is hidden in the deck; its narration is ignored.")

    for info in deck:
        if info.hidden:
            continue
        n = info.number
        ss = script.slide(n)
        label = f"Slide {n}" + (f" ({info.title!r})" if info.title else "")
        if ss is None:
            error(n, f"{label}: no '# Slide {n}' section in the script.", "no narration section in script")
            continue
        if info.source == "names" and info.named_steps != list(range(1, len(info.named_steps) + 1)):
            have = ", ".join(f"click{k}" for k in info.named_steps)
            error(n, f"{label}: shape names must count up from click1 without gaps (found {have}).",
                  f"shape names have gaps ({have})")
        elif ss.clicks != info.clicks:
            what = "On-Click animation step(s)" if info.source == "animations" else "click step(s) from shape names"
            error(n, f"{label}: script has {ss.clicks} [click] marker(s), deck has {info.clicks} {what}.",
                  f"{ss.clicks} [click] in script, {info.clicks} in deck")
        if info.triggers:
            error(n, f"{label}: uses trigger animations (start on click of a shape). "
                     "Use normal On-Click steps instead.", "trigger animations not supported")
        if info.source == "animations" and info.named_steps:
            res.warnings.append(
                f"{label}: has its own animations, so the clickN shape names are ignored on this slide."
            )
        if not ss.spoken_text and not any(isinstance(i, Pause) for i in ss.items):
            res.warnings.append(f"{label}: no narration; it will show only for the lead-in and tail time.")
    return res
