#!/usr/bin/env python3
"""Check a deck (.pptx) and a narration script (.md or .txt) exactly like the SlideSync app does.

Usage:
    python check_files.py deck.pptx script.md

Prints one line per slide, then every problem with the fix. Exit code 0 = OK, 1 = problems.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from slidesync.check import check  # noqa: E402
from slidesync.deck import read_deck  # noqa: E402
from slidesync.script import ScriptError, parse_script  # noqa: E402

FIXES = {  # substring of the checker's message -> how to fix it
    "section in the script": "Add a '# Slide N: <title>' section for it to the script (it may be empty).",
    "deck has only": "Remove the extra section from the script, or add the missing slides to the deck.",
    "[click] marker": "Make the number of [click] markers equal the number of click steps: one per "
                      "clickN number (shapes with the same number count once) or one per On-Click animation.",
    "count up from click1": "Rename the shapes so the numbers run 1, 2, 3 without gaps "
                            "(PowerPoint: Home > Arrange > Selection Pane, double-click a name).",
    "trigger animations": "Replace the trigger animation with a normal On-Click animation.",
}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    deck_path, script_path = (Path(a) for a in argv)
    if deck_path.suffix.lower() not in (".pptx", ".pptm") and script_path.suffix.lower() in (".pptx", ".pptm"):
        deck_path, script_path = script_path, deck_path
    try:
        deck = read_deck(deck_path)
    except Exception as e:  # not a pptx, damaged, ...
        print(f"DECK ERROR: cannot read {deck_path.name} as a PowerPoint file ({e}). Save it as .pptx.")
        return 1
    try:
        script = parse_script(script_path)
    except ScriptError as e:
        print(f"SCRIPT ERROR in {script_path.name}: {e}")
        print("Fix: every section starts with a line '# Slide N: <title>'. The only markers are [click] "
              "and [pause N]. No other headings, bullets or text before the first section.")
        return 1
    except UnicodeDecodeError:
        print(f"SCRIPT ERROR: {script_path.name} is not UTF-8 text. Save it as plain UTF-8 text (.md or .txt).")
        return 1

    result = check(script, deck)
    print("Slide | Title | Click steps in deck (from) | [click] in script | Status")
    for info in deck:
        ss = script.slide(info.number)
        if info.hidden:
            status = "hidden, skipped"
        else:
            status = "; ".join(result.slide_errors.get(info.number, [])) or "OK"
        src = {"names": "shape names", "animations": "animations", "none": "-"}[info.source]
        print(f"{info.number} | {info.title or '-'} | {info.clicks} ({src}) | "
              f"{ss.clicks if ss else '-'} | {status}")
    for w in result.warnings:
        print("WARNING:", w)
    if result.ok:
        words = sum(len(s.spoken_text.split()) for s in script.slides)
        print(f"\nCHECK OK: {len(deck)} slides, {words} words (about {words / 140:.1f} minutes of speech). "
              "Ready for SlideSync.")
        return 0
    print("\nPROBLEMS:")
    for e in result.errors:
        fix = next((f for key, f in FIXES.items() if key in e), "")
        print(f" - {e}" + (f"\n   Fix: {fix}" if fix else ""))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
