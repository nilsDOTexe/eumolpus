"""Package the Copilot skills as the .zip files Agent Builder takes (copilot/upload/*.zip).

Each skill gets a copy of SlideSync's own checker (slidesync/script.py, deck.py, check.py), so
Copilot checks the files exactly like the app does.

    python copilot/make_skills.py                                  # rebuild copilot/upload/*.zip
    python copilot/make_skills.py --template "Company template.potx"  # with your company template

--template (repeatable) puts the template into the deck builder skill's templates/ folder, as
.pptx (Agent Builder doesn't take .potx files in skills). The same works by hand: open the zip in
Explorer and drag a .pptx into its templates folder.
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "copilot" / "skills"
UPLOAD = ROOT / "copilot" / "upload"
BUILDER = "training-video-builder"
SHARED = ["__init__.py", "script.py", "deck.py", "check.py"]  # stdlib only, no Kokoro/PowerPoint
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
    return files


def template_files(paths: list[Path]) -> dict[str, bytes]:
    """templates/<name>.pptx for each template, checked by the builder itself."""
    sys.path[:0] = [str(SKILLS / BUILDER / "scripts"), str(ROOT)]
    import build_training as bt  # needs python-pptx

    files = {}
    for path in paths:
        data = bt.as_pptx(path)  # raises PlanError for files that aren't PowerPoint files
        prs = bt.open_template(path)
        picks = bt.pick_layouts(prs)
        if len(data) > MAX_FILE_MB * 1e6:
            raise bt.PlanError([f"{path.name} is {len(data) / 1e6:.0f} MB; a skill file may have at most "
                                f"{MAX_FILE_MB} MB. In PowerPoint: File > Compress Pictures, and delete "
                                "the example slides, then save and try again."])
        files[f"templates/{path.stem}.pptx"] = data
        print(f"{path.name}: title slides use {picks['title'].name.strip()!r}, "
              f"content slides {picks['content'].name.strip()!r}")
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
    ap.add_argument("--template", type=Path, action="append", default=[],
                    help="company template (.pptx or .potx) to put into the deck builder skill; repeatable")
    ap.add_argument("--out", type=Path, default=UPLOAD)
    a = ap.parse_args(argv)
    extra = {}
    if a.template:
        try:
            extra = template_files(a.template)
        except Exception as e:  # PlanError or unreadable file
            print("ERROR:", getattr(e, "problems", [e])[0])
            return 1
    a.out.mkdir(parents=True, exist_ok=True)
    for skill in sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").exists()):
        files = skill_files(skill)
        if skill.name == BUILDER:
            files.update(extra)
        target = a.out / f"{skill.name}.zip"
        write_zip(target, files)
        size = target.stat().st_size / 1e6
        print(f"{target}  ({len(files)} files, {size:.1f} MB)")
        if size > MAX_ZIP_MB:
            print(f"  ERROR: Agent Builder takes at most {MAX_ZIP_MB} MB per skill. Make the template smaller "
                  "(File > Compress Pictures).")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
