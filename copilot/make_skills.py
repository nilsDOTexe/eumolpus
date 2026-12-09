"""Package the Copilot skill as the .zip file Agent Builder takes (copilot/upload/slidesync-lesson.zip).

The skill gets a copy of SlideSync's own code: the checker (standard library), the review and the preview (they
need numpy, and Playwright for the preview), the browser runtime, the format reference (docs/FORMAT.md), the
director's guide (docs/DIRECTION.md), the pattern library (examples/patterns) and the example lesson. So Copilot
writes, checks, reviews and previews lessons exactly like SlideSync reads them. The skill's own scripts come along
too, among them the PowerPoint converter (scripts/pptximport, standard library only), which exists only here:
SlideSync itself takes finished HTML.

Agent Builder accepts only some file types (.md, .html, .txt, .py, .js, .cjs, … but not .css, .json or files without
an extension) and folders at most three deep: runtime.css goes in as runtime.css.txt, LICENSE as LICENSE.txt, and
data the scripts need goes in a .py module (e.g. pptximport/preset_shapes.py).

    python copilot/make_skills.py
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "copilot" / "skills"
UPLOAD = ROOT / "copilot" / "upload"
SHARED = ["__init__.py", "lesson.py", "narration.py", "check.py", "models.py", "normalize.py", "latex.py",  # standard library
          "review.py", "timeline.py", "tts.py", "page.py", "preview.py"]  # + numpy (review), Playwright (preview)
RUNTIME = {"runtime.js": "runtime.js", "runtime.css": "runtime.css.txt", "preview.cjs": "preview.cjs"}
EXAMPLE = ROOT / "examples" / "forklift-safety"
PATTERNS = ROOT / "examples" / "patterns" / "lesson.html"
STAMP = (2026, 1, 1, 0, 0, 0)  # fixed timestamps: same sources -> same zip
# Agent Builder's limits for skills (learn.microsoft.com: "Skills in declarative agents", support matrix).
# The documented list includes .json, but Agent Builder refused a skill with a .json file (2026-12-09).
MAX_FILE_MB, MAX_ZIP_MB, MAX_FILES, MAX_DEPTH, MAX_SKILL_CHARS = 25, 50, 350, 3, 20000
TYPES = {".xml", ".yaml", ".yml", ".ini", ".config", ".utf8", ".docx", ".doc", ".docm", ".pdf", ".txt", ".rtf",
         ".md", ".ppt", ".pptx", ".ppsm", ".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".html", ".htm", ".png", ".jpg",
         ".jpeg", ".gif", ".bmp", ".log", ".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".sh", ".bash"}


def problems(files: dict[str, bytes]) -> list[str]:
    """Everything Agent Builder would refuse in a skill package."""
    out = []
    for name, data in files.items():
        if Path(name).suffix.lower() not in TYPES:
            out.append(f"{name}: Agent Builder doesn't take this file type")
        if name.count("/") > MAX_DEPTH:
            out.append(f"{name}: folders at most {MAX_DEPTH} deep")
        if len(data) > MAX_FILE_MB * 1e6:
            out.append(f"{name} is larger than {MAX_FILE_MB} MB, Agent Builder's limit per file")
    if len(files) > MAX_FILES:
        out.append(f"{len(files)} files: Agent Builder takes at most {MAX_FILES}")
    body = files.get("SKILL.md", b"").decode("utf-8").split("\n---", 1)[-1]
    if len(body) >= MAX_SKILL_CHARS:
        out.append(f"SKILL.md: {len(body)} characters of instructions, Agent Builder takes fewer than {MAX_SKILL_CHARS}")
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
        files[f"scripts/runtime/{target}"] = (ROOT / "slidesync" / "runtime" / name).read_bytes()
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
