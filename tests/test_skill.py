"""The Copilot skill package: up to date, within Agent Builder's limits, and working on its own."""

import subprocess
import sys
import zipfile
from pathlib import Path

from conftest import ROOT, lesson_html

sys.path.insert(0, str(ROOT / "copilot"))
import make_skills  # noqa: E402

ZIP = ROOT / "copilot" / "upload" / "slidesync-lesson.zip"


def contents(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def test_committed_zip_is_up_to_date(tmp_path):
    make_skills.main(["--out", str(tmp_path)])
    assert contents(ZIP) == contents(tmp_path / ZIP.name), "copilot/upload is stale: run python copilot/make_skills.py"


def test_skill_contents_and_limits():
    files = contents(ZIP)
    assert {"SKILL.md", "FORMAT.md", "DIRECTION.md", "patterns.html", "LICENSE.txt", "example/lesson.html",
            "scripts/check_lesson.py", "scripts/slidesync/check.py", "scripts/slidesync/review.py",
            "scripts/slidesync/preview.py", "scripts/runtime/runtime.js", "assets/runtime.css.txt",
            "scripts/runtime/preview.cjs"} <= set(files)
    # Agent Builder: "File type … is not supported for skill script files" for anything but scripts in scripts/
    assert [n for n in files if n.startswith("scripts/")] == [
        n for n in files if n.startswith("scripts/") and n.endswith((".py", ".js", ".cjs"))]
    assert ZIP.stat().st_size < 50e6
    assert make_skills.problems(files) == []
    head = files["SKILL.md"].decode()
    assert head.startswith("---\nname: slidesync-lesson\ndescription: ")


def test_package_limits_are_enforced():
    files = {"SKILL.md": b"---\nname: x\nlicense: MIT\n---\n" + b"x" * 20000, "a/b/c/d/e.py": b"", "style.css": b"",
             "Makefile": b"", "scripts/shapes.json": b"{}", "scripts/runtime/runtime.css.txt": b"",
             "assets/shapes.json": b"{}", "references/notes.txt": b"", "scripts/x/run.sh": b""}
    out = "\n".join(make_skills.problems(files))
    assert "a/b/c/d/e.py: folders" in out and "style.css: Agent Builder doesn't take" in out and "Makefile:" in out
    assert "scripts/shapes.json: only scripts" in out and "scripts/runtime/runtime.css.txt: only scripts" in out
    assert "assets/shapes.json" not in out and "references/notes.txt" not in out and "run.sh" not in out
    assert "SKILL.md: 20029 characters" in out and "front matter has ['name', 'license']" in out


def test_package_has_no_copied_material():
    """Agent Builder refused the agent ("may be violating copyright") while the skill held a table copied from the
    ECMA-376 standard: the skill carries only SlideSync's own work, and its wording asks for nothing verbatim."""
    files = {"SKILL.md": b"---\nname: x\ndescription: y\n---\n", "LICENSE.txt": b"Copyright (c) 2026 SlideSync",
             "scripts/table.py": "# © Ecma International, taken from Apache POI".encode(),
             "scripts/ok.py": "SYMBOLS = set('©®') ; f = lambda c: c  # (c) for a char".encode()}
    out = "\n".join(make_skills.problems(files))
    assert "scripts/table.py" in out and "LICENSE.txt" not in out and "ok.py" not in out
    with zipfile.ZipFile(ZIP) as z:
        assert "scripts/pptximport/preset_shapes.py" not in z.namelist()
    for name in ("agent-instructions.txt", "agent-builder-prompt.md"):
        text = (ROOT / "copilot" / name).read_text(encoding="utf-8")
        assert not make_skills.COPIED.search(text), name


def test_agent_instructions_fit_and_match_the_builder_prompt():
    """Agent Builder takes at most 8,000 characters of instructions; the builder prompt carries the same text."""
    text = (ROOT / "copilot" / "agent-instructions.txt").read_text(encoding="utf-8")
    assert len(text) < 8000
    assert text.strip() in (ROOT / "copilot" / "agent-builder-prompt.md").read_text(encoding="utf-8")
    for name in ("DIRECTION.md", "FORMAT.md", "patterns.html", "--storyboard", "--preview", "storyboard table"):
        assert name in text, name


def run_checker(tmp_path, *args):
    d = tmp_path / "skill"
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(d)
    # -I: isolated, like a fresh sandbox; the script must find its own copy of the checker.
    r = subprocess.run([sys.executable, "-I", str(d / "scripts" / "check_lesson.py"), *map(str, args)],
                       capture_output=True, text=True, cwd=tmp_path)
    return r.returncode, r.stdout + r.stderr, d


def test_checker_passes_the_example_and_packages_it(tmp_path):
    code, out, d = run_checker(tmp_path, tmp_path / "skill" / "example" / "lesson.html")
    code, out, d = run_checker(tmp_path, d / "example" / "lesson.html", "--zip", tmp_path / "lesson.zip")
    assert code == 0 and "CHECK OK" in out, out
    assert zipfile.ZipFile(tmp_path / "lesson.zip").namelist() == ["lesson.html"]


def test_checker_reviews_storyboards_and_previews_the_patterns(tmp_path):
    d = tmp_path / "skill"
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(d)
    code, out, _ = run_checker(tmp_path, d / "patterns.html", "--storyboard")
    assert code == 0 and "CHECK OK" in out and "REVIEW OK" in out and "Slide 17 ·" in out, out
    assert "(estimated)" in out and "Traceback" not in out


def test_checker_shows_tips_but_still_passes(tmp_path):
    f = tmp_path / "flat.html"
    f.write_text(lesson_html("<h1>Title</h1><aside data-narration>Hello.</aside>",
                             "<h2>Static</h2><p>Text</p><aside data-narration>" + "Words here and there. " * 12 + "</aside>",
                             "<h2>Thanks</h2><aside data-narration>Bye.</aside>"))
    code, out, _ = run_checker(tmp_path, f)
    assert code == 0 and "CHECK OK" in out and "REVIEW: 3 tip(s)" in out, out
    assert "title slide doesn't move" in out and "Nothing moves on this slide" in out and "No slide transitions" in out
    code, out, _ = run_checker(tmp_path, f, "--no-review")
    assert code == 0 and "TIP" not in out and "REVIEW" not in out


def test_checker_preview_runs_or_says_why_not(tmp_path):
    d = tmp_path / "skill"
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(d)
    code, out, _ = run_checker(tmp_path, d / "example" / "lesson.html", "--preview", tmp_path / "preview")
    assert code == 0 and "Traceback" not in out, out
    assert "PREVIEW:" in out or "PREVIEW UNAVAILABLE:" in out, out


def test_checker_reports_errors_and_packages_media(tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "a.svg").write_text("<svg/>")
    bad = tmp_path / "bad.html"
    bad.write_text(lesson_html('<p data-step="1">x</p><aside data-narration>No cue.</aside>'))
    code, out, _ = run_checker(tmp_path, bad)
    assert code == 1 and "CHECK FAILED" in out and "[click]" in out
    good = tmp_path / "good.html"
    good.write_text(lesson_html('<img src="media/a.svg" alt="a"><aside data-narration>Hi.</aside>'))
    code, out, _ = run_checker(tmp_path, good, "--zip", tmp_path / "g.zip")
    assert code == 0, out
    assert sorted(zipfile.ZipFile(tmp_path / "g.zip").namelist()) == ["lesson.html", "media/a.svg"]


def test_checker_never_prints_a_traceback(tmp_path):
    cases = {
        "unclosed.html": "<html><body><section data-slide><p>x</p></body></html>".encode(),
        "cp1252.html": lesson_html("<p>caf\xe9</p>").encode("cp1252"),
        "utf16.html": lesson_html("<p>x</p>").encode("utf-16"),
        "bom_crlf.html": b"\xef\xbb\xbf" + lesson_html("<p>x</p><aside data-narration>Hi.</aside>").replace("\n", "\r\n").encode(),
        "empty.html": b"",
    }
    for name, data in cases.items():
        f = tmp_path / name
        f.write_bytes(data)
        code, out, _ = run_checker(tmp_path, f)
        assert "Traceback" not in out, (name, out)
        assert code == (0 if name == "bom_crlf.html" else 1), (name, out)
        assert ("CHECK OK" if code == 0 else "CHECK FAILED") in out, (name, out)


def test_python_range_excludes_313_for_kokoro():
    """Audit M11: kokoro 0.9.4 does not install on Python 3.13."""
    import tomllib
    from pathlib import Path
    meta = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())["project"]
    assert "kokoro==0.9.4" in meta["dependencies"] and meta["requires-python"] == ">=3.10,<3.13"
