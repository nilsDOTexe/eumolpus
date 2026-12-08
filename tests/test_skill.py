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
    names = set(contents(ZIP))
    assert {"SKILL.md", "FORMAT.md", "example/lesson.html", "scripts/check_lesson.py", "scripts/slidesync/check.py"} <= names
    assert ZIP.stat().st_size < 50e6
    head = contents(ZIP)["SKILL.md"].decode()
    assert head.startswith("---\nname: slidesync-lesson\ndescription: ")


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
