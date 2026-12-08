"""Check a SlideSync lesson and package it.

    python check_lesson.py lesson.html                 # check: prints problems and CHECK OK / CHECK FAILED
    python check_lesson.py lesson.html --zip out.zip   # check, then package the HTML and every file it uses

Uses SlideSync's own checker (the `slidesync` folder next to this script), so a lesson that passes
here passes in SlideSync Studio too.
"""

from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from slidesync.check import check_file  # noqa: E402
from slidesync.lesson import CSS_URL_RE, is_local_ref, read_lesson  # noqa: E402


def used_files(html: Path) -> list:
    """Local files the lesson references, including those referenced from its CSS files."""
    root = html.parent.resolve()
    found = []
    todo = [(r.url, root) for r in read_lesson(html).resources if is_local_ref(r.url)]
    while todo:
        url, base = todo.pop()
        p = (base / unquote(urlsplit(url).path)).resolve()
        if root not in p.parents or not p.is_file() or p in found:
            continue
        found.append(p)
        if p.suffix.lower() == ".css":
            text = p.read_text(encoding="utf-8", errors="replace")
            todo += [((m.group(2) or m.group(4)).strip(), p.parent) for m in CSS_URL_RE.finditer(text)
                     if is_local_ref((m.group(2) or m.group(4)).strip())]
    return sorted(found)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("lesson", type=Path)
    ap.add_argument("--zip", type=Path, help="write a zip with the lesson and its files (only if the check passes)")
    a = ap.parse_args(argv)
    if not a.lesson.is_file():
        print(f"ERROR: {a.lesson} not found")
        return 1
    try:
        res = check_file(a.lesson)
    except Exception as e:  # a checker bug must not look like a crash to the agent
        print(f"ERROR: could not check {a.lesson.name}: {e}")
        print("CHECK FAILED: 1 error(s). Fix them and run the check again.")
        return 1
    for i in res.issues:
        print(f"{i.level.upper():8} {i}")
    if not res.ok:  # unreadable or unparsable files end here with a clean message, never a traceback
        print(f"CHECK FAILED: {len(res.errors)} error(s). Fix them and run the check again.")
        return 1
    lesson = read_lesson(a.lesson)
    steps = sum(1 for s in lesson.slides for e in s.elements if e.attr("data-step"))
    print(f"{len(lesson.slides)} slide(s), {steps} element(s) with data-step")
    print("CHECK OK")
    if a.zip:
        root = a.lesson.parent.resolve()
        files = used_files(a.lesson)
        with zipfile.ZipFile(a.zip, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(a.lesson, "lesson.html")
            for f in files:
                z.write(f, f.relative_to(root).as_posix())
        print(f"wrote {a.zip} (lesson.html + {len(files)} file(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
