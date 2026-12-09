"""Package the Copilot skill as the .zip file Agent Builder takes (copilot/upload/slidesync-lesson.zip).

The skill gets a copy of SlideSync's own code: the checker (standard library), the review and the preview (they
need numpy, and Playwright for the preview), the browser runtime, the format reference (docs/FORMAT.md), the
director's guide (docs/DIRECTION.md), the pattern library (examples/patterns) and the example lesson. So Copilot
writes, checks, reviews and previews lessons exactly like SlideSync reads them. The skill's own scripts come along
too, among them the PowerPoint converter (scripts/pptximport, standard library only), which exists only here:
SlideSync itself takes finished HTML.

Agent Builder accepts only some file types (.md, .html, .txt, .json, .py, .js, .cjs, … but not .css or files without
an extension), folders at most three deep, and in scripts/ nothing but scripts (.py, .js, .cjs, …; it refuses
e.g. a .json or .txt there as "not supported for skill script files"). So runtime.css goes in as
assets/runtime.css.txt (check_lesson.py puts the runtime back together) and LICENSE as LICENSE.txt.

Everything in the skill is SlideSync's own work: Agent Builder's responsible-AI check refuses an agent whose skill
contains material copied from elsewhere ("may be violating copyright"), even under a free license.

    python copilot/make_skills.py
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "copilot" / "skills"
UPLOAD = ROOT / "copilot" / "upload"
SHARED = ["__init__.py", "lesson.py", "narration.py", "check.py", "models.py", "normalize.py", "latex.py",  # standard library
          "review.py", "timeline.py", "tts.py", "page.py", "preview.py"]  # + numpy (review), Playwright (preview)
RUNTIME = {"runtime.js": "scripts/runtime/runtime.js", "preview.cjs": "scripts/runtime/preview.cjs",
           "runtime.css": "assets/runtime.css.txt"}  # scripts/ takes only scripts
EXAMPLE = ROOT / "examples" / "forklift-safety"
PATTERNS = ROOT / "examples" / "patterns" / "lesson.html"
STAMP = (2026, 1, 1, 0, 0, 0)  # fixed timestamps: same sources -> same zip
# Agent Builder's limits for skills (learn.microsoft.com: "Skills in declarative agents", support matrix).
# Files in scripts/ must be scripts: Agent Builder refused a .json and a .txt there (2026-12-09), and a
# .md ("File type .md is not supported for skill script files", reported by another project).
MAX_FILE_MB, MAX_ZIP_MB, MAX_FILES, MAX_DEPTH, MAX_SKILL_CHARS = 25, 50, 350, 3, 20000
TYPES = {".json", ".xml", ".yaml", ".yml", ".ini", ".config", ".utf8", ".docx", ".doc", ".docm", ".pdf", ".txt", ".rtf",
         ".md", ".ppt", ".pptx", ".ppsm", ".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".html", ".htm", ".png", ".jpg",
         ".jpeg", ".gif", ".bmp", ".log", ".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".sh", ".bash"}
SCRIPT_TYPES = {".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".sh", ".bash"}
# Signs of material copied from elsewhere (a copyright line, "taken from") and wording that reads like a request to
# reproduce something verbatim; Agent Builder's copyright check refuses both.
COPIED = re.compile(r"©\s*(\d{4}|[A-Z])|\(c\)\s*\d{4}|copyright\s+(\(c\)|©|\d{4})|all rights reserved|taken from|"
                    r"word for word|pixel-perfect", re.I)


def problems(files: dict[str, bytes]) -> list[str]:
    """Everything Agent Builder would refuse in a skill package."""
    out = []
    for name, data in files.items():
        if Path(name).suffix.lower() not in TYPES:
            out.append(f"{name}: Agent Builder doesn't take this file type")
        elif name.startswith("scripts/") and Path(name).suffix.lower() not in SCRIPT_TYPES:
            out.append(f"{name}: only scripts can go in scripts/ (put data and documents next to SKILL.md or in assets/)")
        if name.count("/") > MAX_DEPTH:
            out.append(f"{name}: folders at most {MAX_DEPTH} deep")
        if len(data) > MAX_FILE_MB * 1e6:
            out.append(f"{name} is larger than {MAX_FILE_MB} MB, Agent Builder's limit per file")
    if len(files) > MAX_FILES:
        out.append(f"{len(files)} files: Agent Builder takes at most {MAX_FILES}")
    skill = files.get("SKILL.md", b"").decode("utf-8")
    if len(skill) >= MAX_SKILL_CHARS:  # the whole file: whether the front matter counts isn't documented
        out.append(f"SKILL.md: {len(skill)} characters, Agent Builder takes fewer than {MAX_SKILL_CHARS}")
    head = skill.split("---")[1] if skill.startswith("---") else ""
    keys = [ln.split(":")[0].strip() for ln in head.strip().splitlines() if ln and not ln[0].isspace()]
    if keys != ["name", "description"]:
        out.append(f"SKILL.md: the front matter has {keys or 'nothing'}; Agent Builder wants name and description only")
    for name, data in files.items():  # its copyright check refuses material copied from elsewhere
        if name == "LICENSE.txt":
            continue
        m = COPIED.search(data.decode("utf-8", "replace"))
        if m:
            out.append(f"{name}: \"{m.group(0)}\" suggests copied third-party material, which Agent Builder's "
                       "copyright check refuses")
    return out


def skill_files(skill: Path) -> dict[str, bytes]:
    files = {
        p.relative_to(skill).as_posix(): p.read_bytes()
        for p in sorted(skill.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }
    for name in SHARED:
        files[f"scripts/slidesync/{name}"] = (ROOT / "slidesync" / name).read_bytes()
    for name, target in RUNTIME.items():
        files[target] = (ROOT / "slidesync" / "runtime" / name).read_bytes()
    files["FORMAT.md"] = (ROOT / "docs" / "FORMAT.md").read_bytes()
    files["DIRECTION.md"] = (ROOT / "docs" / "DIRECTION.md").read_bytes()
    files["patterns.html"] = PATTERNS.read_bytes()
    files["LICENSE.txt"] = (ROOT / "LICENSE").read_bytes()  # the scripts are a copy of SlideSync's MIT code
    for p in sorted(EXAMPLE.rglob("*")):
        rel = p.relative_to(EXAMPLE)
        if p.is_file() and ".slidesync" not in rel.parts:
            files[f"example/{rel.as_posix()}"] = p.read_bytes()
    return files


def write_zip(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, files[name])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=UPLOAD)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    for skill in sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").exists()):
        files = skill_files(skill)
        bad = problems(files)
        if bad:
            for b in bad:
                print(f"ERROR: {b}.")
            return 1
        target = a.out / f"{skill.name}.zip"
        write_zip(target, files)
        size = target.stat().st_size / 1e6
        print(f"{target}  ({len(files)} files, {size:.2f} MB)")
        if size > MAX_ZIP_MB:
            print(f"ERROR: Agent Builder takes at most {MAX_ZIP_MB} MB per skill.")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
