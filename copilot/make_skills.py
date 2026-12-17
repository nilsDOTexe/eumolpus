"""Package the modular Copilot skills as .zip files Agent Builder accepts (copilot/upload/*.zip).

The agent splits its expertise across five focused skills (well within Agent Builder's 8-skill limit,
leaving three free slots for a user's own brand, glossary or domain skills):

  - eumolpus-author.zip  Format reference (docs/FORMAT.md), voices, themes, example lesson, authoring workflow
  - eumolpus-motion.zip  Director's guide (docs/DIRECTION.md), choreography & SVG craft, split pattern modules, svg_helpers.py
  - eumolpus-pptx.zip    Deck Direction Pack & PowerPoint/PDF engine (pptx_to_lesson.py, pdf_to_lesson.py, analyze.py, direct.py, design.py, pdfimport.py, pptximport/)
  - eumolpus-polish.zip  Studio round-trip patching (patch_lesson.py) & animation upgrade playbook
  - eumolpus-verify.zip  Eumolpus's own checker, review, motion profile, storyboard, browser preview & zip packager

Agent Builder limits enforced automatically across every skill AND across all skills combined:
  - At most 8 skills per agent, at most 350 files across all skills combined
  - Allowed file types only (no .css or extensionless files); scripts/ accepts only script extensions
  - Folders at most 3 levels deep; <= 25 MB per file; <= 50 MB per skill zip
  - SKILL.md < 20,000 characters; front matter has name (<= 64 chars, [a-z0-9-]+, matches folder) and
    description (<= 1,024 chars) only
  - Zero third-party copyright text or verbatim reproduction wording (Agent Builder's RAI check)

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
SKILL_ORDER = ("eumolpus-author", "eumolpus-motion", "eumolpus-pptx", "eumolpus-polish", "eumolpus-verify")
SHARED = ["__init__.py", "lesson.py", "narration.py", "check.py", "models.py", "normalize.py", "latex.py",  # standard library
          "review.py", "timeline.py", "tts.py", "page.py", "preview.py"]  # + numpy (review), Playwright (preview)
DECK_SCRIPTS = ["pptx_to_lesson.py", "pdf_to_lesson.py", "direct.py", "design.py", "analyze.py", "pdfimport.py"]
RUNTIME = {"runtime.js": "scripts/runtime/runtime.js", "preview.cjs": "scripts/runtime/preview.cjs",
           "runtime.css": "assets/runtime.css.txt"}  # scripts/ takes only scripts
EXAMPLE = ROOT / "examples" / "forklift-safety"
STAMP = (2026, 1, 1, 0, 0, 0)  # fixed timestamps: same sources -> same zip

# Agent Builder's limits for skills (learn.microsoft.com: "Skills in declarative agents", support matrix).
# Files in scripts/ must be scripts: Agent Builder refused a .json, .txt and .md there.
MAX_SKILLS = 8
MAX_FILE_MB, MAX_ZIP_MB, MAX_FILES, MAX_DEPTH = 25, 50, 350, 3
MAX_SKILL_CHARS, MAX_NAME_CHARS, MAX_DESC_CHARS = 20000, 64, 1024
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
TYPES = {".json", ".xml", ".yaml", ".yml", ".ini", ".config", ".utf8", ".docx", ".doc", ".docm", ".pdf", ".txt", ".rtf",
         ".md", ".ppt", ".pptx", ".ppsm", ".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".html", ".htm", ".png", ".jpg",
         ".jpeg", ".gif", ".bmp", ".log", ".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".sh", ".bash"}
SCRIPT_TYPES = {".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".sh", ".bash"}
# Signs of material copied from elsewhere (a copyright line, "taken from") and wording that reads like a request to
# reproduce something verbatim; Agent Builder's copyright check refuses both.
COPIED = re.compile(r"©\s*(\d{4}|[A-Z])|\(c\)\s*\d{4}|copyright\s+(\(c\)|©|\d{4})|all rights reserved|taken from|"
                    r"word for word|pixel-perfect", re.I)


def _front_matter(skill_text: str) -> tuple[list[str], dict[str, str]]:
    if not skill_text.startswith("---"):
        return [], {}
    parts = skill_text.split("---", 2)
    if len(parts) < 3:
        return [], {}
    keys: list[str] = []
    values: dict[str, str] = {}
    cur: str | None = None
    for ln in parts[1].strip().splitlines():
        if not ln.strip():
            continue
        if not ln[0].isspace() and ":" in ln:
            k, _, v = ln.partition(":")
            k = k.strip()
            keys.append(k)
            values[k] = v.strip().strip('"').strip("'")
            cur = k
        elif cur is not None:
            values[cur] = (values[cur] + " " + ln.strip()).strip()
    return keys, values


def problems(files: dict[str, bytes], expected_name: str | None = None) -> list[str]:
    """Everything Agent Builder would refuse in one skill package."""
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
    keys, fm = _front_matter(skill)
    if keys != ["name", "description"]:
        out.append(f"SKILL.md: the front matter has {keys or 'nothing'}; Agent Builder wants name and description only")
    else:
        sname = fm.get("name", "")
        sdesc = fm.get("description", "")
        if not sname or len(sname) > MAX_NAME_CHARS or not NAME_RE.match(sname):
            out.append(f"SKILL.md: name '{sname}' must be 1..{MAX_NAME_CHARS} lowercase letters, digits and hyphens")
        elif expected_name and sname != expected_name:
            out.append(f"SKILL.md: name '{sname}' must match the skill folder '{expected_name}'")
        if not sdesc or len(sdesc) > MAX_DESC_CHARS:
            out.append(f"SKILL.md: description is {len(sdesc)} characters (must be 1..{MAX_DESC_CHARS})")
    for name, data in files.items():  # its copyright check refuses material copied from elsewhere
        if name == "LICENSE.txt":
            continue
        m = COPIED.search(data.decode("utf-8", "replace"))
        if m:
            out.append(f"{name}: \"{m.group(0)}\" suggests copied third-party material, which Agent Builder's "
                       "copyright check refuses")
    return out


def aggregate_problems(all_skills: dict[str, dict[str, bytes]]) -> list[str]:
    """Limits Agent Builder enforces across all skills of one agent combined."""
    out = []
    if len(all_skills) > MAX_SKILLS:
        out.append(f"{len(all_skills)} skills: Agent Builder takes at most {MAX_SKILLS} skills per agent")
    total_files = sum(len(f) for f in all_skills.values())
    if total_files > MAX_FILES:
        out.append(f"{total_files} files across all skills: Agent Builder takes at most {MAX_FILES} total")
    return out


def skill_files(skill: Path) -> dict[str, bytes]:
    files = {
        p.relative_to(skill).as_posix(): p.read_bytes()
        for p in sorted(skill.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and ".claude" not in p.parts
    }
    name = skill.name
    files["LICENSE.txt"] = (ROOT / "LICENSE").read_bytes()
    if name == "eumolpus-author":
        files["references/FORMAT.md"] = (ROOT / "docs" / "FORMAT.md").read_bytes()
        for p in sorted(EXAMPLE.rglob("*")):
            rel = p.relative_to(EXAMPLE)
            if p.is_file() and ".eumolpus" not in rel.parts:
                files[f"example/{rel.as_posix()}"] = p.read_bytes()
    elif name == "eumolpus-motion":
        files["references/DIRECTION.md"] = (ROOT / "docs" / "DIRECTION.md").read_bytes()
    elif name == "eumolpus-pptx":
        deck_root = ROOT / "eumolpus" / "deck"
        for mod in DECK_SCRIPTS:
            files[f"scripts/{mod}"] = (deck_root / mod).read_bytes()
        for p in sorted((deck_root / "pptximport").glob("*.py")):
            files[f"scripts/pptximport/{p.name}"] = p.read_bytes()
    elif name == "eumolpus-verify":
        deck_root = ROOT / "eumolpus" / "deck"
        files["scripts/design.py"] = (deck_root / "design.py").read_bytes()
        files["scripts/direct.py"] = (deck_root / "direct.py").read_bytes()
        for mod in SHARED:
            files[f"scripts/eumolpus/{mod}"] = (ROOT / "eumolpus" / mod).read_bytes()
        for src_name, target in RUNTIME.items():
            files[target] = (ROOT / "eumolpus" / "runtime" / src_name).read_bytes()
    return files


def discover_skills(skills_dir: Path = SKILLS) -> list[Path]:
    found = [p for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").exists()]
    order = {name: i for i, name in enumerate(SKILL_ORDER)}
    return sorted(found, key=lambda p: (order.get(p.name, 999), p.name))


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
    skills = discover_skills()
    all_files: dict[str, dict[str, bytes]] = {}
    for skill in skills:
        files = skill_files(skill)
        bad = problems(files, expected_name=skill.name)
        if bad:
            for b in bad:
                print(f"ERROR [{skill.name}]: {b}.")
            return 1
        all_files[skill.name] = files
    agg = aggregate_problems(all_files)
    if agg:
        for b in agg:
            print(f"ERROR: {b}.")
        return 1

    expected_zips = {f"{name}.zip" for name in all_files}
    for old in sorted(a.out.glob("*.zip")):
        if old.name not in expected_zips:
            old.unlink()

    total_files = 0
    total_mb = 0.0
    for name, files in all_files.items():
        target = a.out / f"{name}.zip"
        write_zip(target, files)
        size = target.stat().st_size / 1e6
        chars = len(files["SKILL.md"].decode("utf-8"))
        total_files += len(files)
        total_mb += size
        print(f"{target}  ({len(files):2d} files, SKILL.md {chars:5d} chars, {size:.2f} MB)")
        if size > MAX_ZIP_MB:
            print(f"ERROR: Agent Builder takes at most {MAX_ZIP_MB} MB per skill.")
            return 1
    print(f"TOTAL: {len(all_files)}/{MAX_SKILLS} skills, {total_files}/{MAX_FILES} files, {total_mb:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
