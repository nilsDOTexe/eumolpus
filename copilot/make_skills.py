"""Package the Copilot skill as the .zip file Agent Builder takes (copilot/upload/slidesync-lesson.zip).

The skill gets a copy of SlideSync's own checker (standard-library modules of the `slidesync`
package), the format reference (docs/FORMAT.md) and the example lesson, so Copilot writes and
checks lessons exactly like SlideSync reads them.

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
SHARED = ["__init__.py", "lesson.py", "narration.py", "check.py", "models.py", "normalize.py", "latex.py"]  # standard library only
EXAMPLE = ROOT / "examples" / "forklift-safety"
STAMP = (2026, 1, 1, 0, 0, 0)  # fixed timestamps: same sources -> same zip
MAX_FILE_MB, MAX_ZIP_MB = 25, 50  # Agent Builder's limits for skills


def skill_files(skill: Path) -> dict[str, bytes]:
    files = {
        p.relative_to(skill).as_posix(): p.read_bytes()
        for p in sorted(skill.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }
    for name in SHARED:
        files[f"scripts/slidesync/{name}"] = (ROOT / "slidesync" / name).read_bytes()
    files["FORMAT.md"] = (ROOT / "docs" / "FORMAT.md").read_bytes()
    files["LICENSE"] = (ROOT / "LICENSE").read_bytes()  # the checker is a copy of SlideSync's MIT code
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
        big = [n for n, d in files.items() if len(d) > MAX_FILE_MB * 1e6]
        if big:
            print(f"ERROR: {big[0]} is larger than {MAX_FILE_MB} MB, Agent Builder's limit per file.")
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
