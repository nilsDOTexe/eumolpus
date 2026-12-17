"""The modular Copilot skill packages: up to date, within all Agent Builder limits, and working standalone."""

import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from conftest import ROOT, lesson_html

sys.path.insert(0, str(ROOT / "copilot"))
import make_skills  # noqa: E402

UPLOAD = ROOT / "copilot" / "upload"
SKILL_NAMES = make_skills.SKILL_ORDER
ZIPS = {name: UPLOAD / f"{name}.zip" for name in SKILL_NAMES}


def contents(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def test_committed_zips_are_up_to_date(tmp_path):
    assert make_skills.main(["--out", str(tmp_path)]) == 0
    committed = sorted(p.name for p in UPLOAD.glob("*.zip"))
    built = sorted(p.name for p in tmp_path.glob("*.zip"))
    assert committed == built == sorted(f"{n}.zip" for n in SKILL_NAMES), (
        "copilot/upload is stale: run python copilot/make_skills.py"
    )
    for name in SKILL_NAMES:
        assert contents(ZIPS[name]) == contents(tmp_path / f"{name}.zip"), f"{name}.zip is stale"


def test_all_skills_contents_and_agent_builder_limits():
    all_files = {name: contents(ZIPS[name]) for name in SKILL_NAMES}
    assert len(all_files) <= make_skills.MAX_SKILLS
    assert sum(len(f) for f in all_files.values()) <= make_skills.MAX_FILES
    assert make_skills.aggregate_problems(all_files) == []

    assert {"SKILL.md", "LICENSE.txt", "references/FORMAT.md", "references/voices.md",
            "references/themes.md", "example/lesson.html"} <= set(all_files["eumolpus-author"])
    assert {"SKILL.md", "LICENSE.txt", "references/DIRECTION.md", "references/choreography.md",
            "references/svg-craft.md", "scripts/svg_helpers.py", "patterns/base-styles.html",
            "patterns/openings-closings.html", "patterns/data-charts.html", "patterns/processes-systems.html",
            "patterns/comparisons-rules.html", "patterns/advanced-motion.html"} <= set(all_files["eumolpus-motion"])
    assert {"SKILL.md", "LICENSE.txt", "references/pptx-directing.md", "scripts/pptx_to_lesson.py",
            "scripts/pdf_to_lesson.py", "scripts/analyze.py", "scripts/pdfimport.py",
            "scripts/direct.py", "scripts/design.py"} <= set(all_files["eumolpus-pptx"])
    assert {"SKILL.md", "LICENSE.txt", "references/upgrade-playbook.md",
            "scripts/patch_lesson.py"} <= set(all_files["eumolpus-polish"])
    assert {"SKILL.md", "LICENSE.txt", "scripts/check_lesson.py", "scripts/design.py", "scripts/direct.py",
            "scripts/eumolpus/check.py", "scripts/eumolpus/review.py", "scripts/eumolpus/preview.py",
            "scripts/runtime/runtime.js", "assets/runtime.css.txt",
            "scripts/runtime/preview.cjs"} <= set(all_files["eumolpus-verify"])

    for name, files in all_files.items():
        # Agent Builder: "File type ... is not supported for skill script files" for anything but scripts in scripts/
        assert [n for n in files if n.startswith("scripts/")] == [
            n for n in files if n.startswith("scripts/") and n.endswith((".py", ".js", ".cjs"))], name
        assert ZIPS[name].stat().st_size < 50e6, name
        assert make_skills.problems(files, expected_name=name) == [], name
        head = files["SKILL.md"].decode("utf-8")
        assert head.startswith(f"---\nname: {name}\ndescription: "), name


def test_package_limits_are_enforced():
    files = {"SKILL.md": b"---\nname: Bad_Name\nlicense: MIT\n---\n" + b"x" * 20000, "a/b/c/d/e.py": b"",
             "style.css": b"", "Makefile": b"", "scripts/shapes.json": b"{}", "scripts/runtime/runtime.css.txt": b"",
             "assets/shapes.json": b"{}", "references/notes.txt": b"", "scripts/x/run.sh": b""}
    out = "\n".join(make_skills.problems(files))
    assert "a/b/c/d/e.py: folders" in out and "style.css: Agent Builder doesn't take" in out and "Makefile:" in out
    assert "scripts/shapes.json: only scripts" in out and "scripts/runtime/runtime.css.txt: only scripts" in out
    assert "assets/shapes.json" not in out and "references/notes.txt" not in out and "run.sh" not in out
    assert "SKILL.md: 20036 characters" in out and "front matter has ['name', 'license']" in out

    # Front-matter name mismatch and oversized description
    bad_fm = {"SKILL.md": f"---\nname: other-name\ndescription: {'d' * 1025}\n---\n".encode()}
    fm_out = "\n".join(make_skills.problems(bad_fm, expected_name="my-skill"))
    assert "must match the skill folder" in fm_out and "description is 1025 characters" in fm_out

    # Aggregate limits: > 8 skills and > 350 files total across all skills
    too_many_skills = {f"s-{i}": {"SKILL.md": b""} for i in range(9)}
    agg_out = "\n".join(make_skills.aggregate_problems(too_many_skills))
    assert "at most 8 skills" in agg_out
    too_many_files = {"a": {f"f{i}.txt": b"" for i in range(200)}, "b": {f"g{i}.txt": b"" for i in range(151)}}
    assert "at most 350 total" in "\n".join(make_skills.aggregate_problems(too_many_files))


def test_package_has_no_copied_material():
    """Agent Builder refuses copied third-party material or verbatim-reproduction wording."""
    files = {"SKILL.md": b"---\nname: x\ndescription: y\n---\n", "LICENSE.txt": b"Copyright (c) 2026 Eumolpus",
             "scripts/table.py": "# © Ecma International, taken from Apache POI".encode(),
             "scripts/ok.py": "SYMBOLS = set('©®') ; f = lambda c: c  # (c) for a char".encode()}
    out = "\n".join(make_skills.problems(files))
    assert "scripts/table.py" in out and "LICENSE.txt" not in out and "ok.py" not in out
    with zipfile.ZipFile(ZIPS["eumolpus-pptx"]) as z:
        assert "scripts/pptximport/preset_shapes.py" not in z.namelist()
    for name in ("agent-instructions.txt", "agent-builder-prompt.md"):
        text = (ROOT / "copilot" / name).read_text(encoding="utf-8")
        assert not make_skills.COPIED.search(text), name


def test_agent_instructions_fit_and_match_the_builder_prompt():
    """Agent Builder takes at most 8,000 characters of instructions; the builder prompt carries the same text."""
    text = (ROOT / "copilot" / "agent-instructions.txt").read_text(encoding="utf-8")
    assert len(text) < 8000
    assert text.strip() in (ROOT / "copilot" / "agent-builder-prompt.md").read_text(encoding="utf-8")
    for token in (*SKILL_NAMES, "--storyboard", "--preview", "storyboard table", "DESIGN KEPT", "PRESERVED OK",
                  "data-fps", "data-morph-id", "data-ambient", "MANDATORY 3-INPUT GATE",
                  "direction-pack.zip", "deck-brief.json", "slides-annotated.png", "plan.json", "ORDER OK", "data-after"):
        assert token in text, token


def run_checker(tmp_path, *args):
    d = tmp_path / "verify_skill"
    if not d.exists():
        with zipfile.ZipFile(ZIPS["eumolpus-verify"]) as z:
            z.extractall(d)
    # -I: isolated, like a fresh sandbox; the script must find its own copy of the checker.
    r = subprocess.run([sys.executable, "-I", str(d / "scripts" / "check_lesson.py"), *map(str, args)],
                       capture_output=True, text=True, cwd=tmp_path)
    return r.returncode, r.stdout + r.stderr, d


def test_checker_passes_the_example_and_packages_it(tmp_path):
    auth = tmp_path / "author_skill"
    with zipfile.ZipFile(ZIPS["eumolpus-author"]) as z:
        z.extractall(auth)
    code, out, _ = run_checker(tmp_path, auth / "example" / "lesson.html", "--zip", tmp_path / "lesson.zip")
    assert code == 0 and "CHECK OK" in out and "MOTION PROFILE:" in out, out
    assert zipfile.ZipFile(tmp_path / "lesson.zip").namelist() == ["lesson.html"]


def test_checker_reviews_storyboards_and_previews_all_motion_patterns(tmp_path):
    mot = tmp_path / "motion_skill"
    with zipfile.ZipFile(ZIPS["eumolpus-motion"]) as z:
        z.extractall(mot)
    pattern_files = sorted((mot / "patterns").glob("*.html"))
    assert len(pattern_files) == 6
    for pf in pattern_files:
        code, out, _ = run_checker(tmp_path, pf, "--storyboard")
        assert code == 0 and "CHECK OK" in out and "REVIEW OK" in out, (pf.name, out)
        assert "WARNING" not in out and "Traceback" not in out, (pf.name, out)
        if pf.name == "advanced-motion.html":
            assert "magic-move=1" in out and "ambient=2" in out and "keyframes=2" in out, out


def test_all_motion_patterns_render_cleanly_in_chromium(tmp_path, chromium):
    pytest.importorskip("PIL")
    from eumolpus.lesson import read_lesson
    from eumolpus.preview import preview
    from eumolpus.review import estimate

    mot = tmp_path / "motion_skill"
    with zipfile.ZipFile(ZIPS["eumolpus-motion"]) as z:
        z.extractall(mot)
    for pf in sorted((mot / "patterns").glob("*.html")):
        lesson = read_lesson(pf)
        res = preview(lesson, estimate(lesson), pf.parent, tmp_path / pf.stem, width=480, per_slide=2)
        assert res.layout == [] and res.errors == [], (pf.name, res.layout, res.errors)


def test_svg_helpers_generate_valid_clean_lessons(tmp_path, chromium):
    pytest.importorskip("PIL")
    from eumolpus.check import check_file
    from eumolpus.lesson import read_lesson
    from eumolpus.preview import preview
    from eumolpus.review import estimate, review

    mot = tmp_path / "motion_skill"
    with zipfile.ZipFile(ZIPS["eumolpus-motion"]) as z:
        z.extractall(mot)
    spec = importlib.util.spec_from_file_location("svg_helpers", mot / "scripts" / "svg_helpers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    bars = mod.bar_chart([("Mon", 46, "46k"), ("Tue", 36, "36k"), ("Wed", 33, "33k"), ("Thu", 40, "40k")],
                         highlight=0, highlight_id="pk-bar", average=(38.75, "avg 39k", "avg-ln"))
    trend = mod.line_chart([("Q1", 12), ("Q2", 28), ("Q3", 45), ("Q4", 62)], y_suffix="%", peak_id="pk-q4")
    gauge = mod.donut_gauge(86, "Completion", gauge_id="g1", step=1)
    flow = mod.flow_diagram([("n1", "Plan", "Define goals"), ("n2", "Build", "Write slides"),
                             ("n3", "Verify", "Check & preview")], highlight_index=2)

    pace = mod.estimate_pace("First sentence here. [click] Next point arrives now. [pause 0.5] [click] Final step.")
    assert pace["words"] == 9 and len(pace["click_gaps"]) == 1 and pace["max_gap"] < 12

    base = (mot / "patterns" / "base-styles.html").read_text(encoding="utf-8")
    css = base.split("<style>", 1)[1].split("</style>", 1)[0]
    html = (
        f'<!DOCTYPE html><html lang="en" data-transition="fade" data-fps="60"><head><meta charset="utf-8">'
        f'<style>{css}</style></head><body>'
        f'<section data-slide><h2 data-enter="slide-up">Weekly bars</h2>{bars}'
        f'<aside data-narration>Look at [click] our weekly totals. [flash pk-bar] Monday leads the week, '
        f'[show avg-ln] well above average.</aside></section>'
        f'<section data-slide><h2>Quarterly trend</h2>{trend}'
        f'<aside data-narration>Progress climbed steadily. [click] Every quarter improved, [mark pk-q4] peaking in Q4.</aside></section>'
        f'<section data-slide class="center"><h2>Completion rate</h2><div style="display:flex;justify-content:center">{gauge}</div>'
        f'<aside data-narration>Our rollout hit [click] eighty-six percent completion [mark g1] across all teams.</aside></section>'
        f'<section data-slide class="center"><h2>Three-step loop</h2>{flow}'
        f'<aside data-narration>Follow three steps. [click] First plan the goals clearly. [click] Next build each slide. '
        f'[click] Finally verify everything before delivery.</aside></section>'
        f'</body></html>'
    )
    f = tmp_path / "gen.html"
    f.write_text(html, encoding="utf-8")
    assert check_file(f).issues == []
    lesson = read_lesson(f)
    tl = estimate(lesson)
    assert review(lesson, tl) == []
    pv = preview(lesson, tl, tmp_path, tmp_path / "pv", width=480, per_slide=2)
    assert pv.layout == [] and pv.errors == []


def test_patch_lesson_surgical_edits_and_preservation_audit(tmp_path):
    pol = tmp_path / "polish_skill"
    with zipfile.ZipFile(ZIPS["eumolpus-polish"]) as z:
        z.extractall(pol)
    patch = str(pol / "scripts" / "patch_lesson.py")

    orig = tmp_path / "orig.html"
    work = tmp_path / "lesson.html"
    src = (
        '<!DOCTYPE html><html lang="en" data-voice="af_heart" data-transition="fade" data-fps="60">'
        '<head><meta charset="utf-8"><title>Demo</title></head><body>\n'
        '<section data-slide><h1 data-enter="blur-up">Slide One</h1>'
        '<aside data-narration>Welcome [pause 0.5] to slide one.</aside></section>\n\n'
        '<section data-slide data-lead-in="1.2"><h2 id="h2" data-mark="underline">Slide Two</h2>'
        '<p data-step="1" data-duration="0.9">Point</p>'
        '<aside data-narration>Now [click +0.3] look at [mark h2] slide two.</aside></section>\n\n'
        '<section data-slide><h2>Slide Three</h2>'
        '<aside data-narration>[voice am_michael] Goodbye. [/voice]</aside></section>\n'
        '</body></html>\n'
    )
    orig.write_text(src, encoding="utf-8")
    work.write_text(src, encoding="utf-8")

    # inspect & get
    r = subprocess.run([sys.executable, "-I", "-S", patch, "inspect", str(work)], capture_output=True, text=True)
    assert r.returncode == 0 and "3 slide(s)" in r.stdout and "offsets(1)" in r.stdout and "data-fps=60" in r.stdout
    r = subprocess.run([sys.executable, "-I", "-S", patch, "get", str(work), "2"], capture_output=True, text=True)
    assert r.returncode == 0 and "[click +0.3]" in r.stdout

    # replace slide 1 only -> audit-preserved passes for untouched slides 2 and 3
    s1 = tmp_path / "s1.html"
    s1.write_text('<section data-slide><h1 data-enter="slide-up">Updated One</h1>'
                  '<aside data-narration>Fresh intro.</aside></section>', encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", "-S", patch, "replace", str(work), "1", str(s1)], capture_output=True, text=True)
    assert r.returncode == 0 and "REPLACED slide 1" in r.stdout
    r = subprocess.run([sys.executable, "-I", "-S", patch, "audit-preserved", str(orig), str(work), "--changed", "1"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "PRESERVED OK" in r.stdout

    # insert slide after 2 -> audit-preserved still passes (untouched slides 2 & 3 still byte-identical)
    s_new = tmp_path / "s_new.html"
    s_new.write_text('<section data-slide><h2>Inserted</h2><aside data-narration>Extra.</aside></section>', encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", "-S", patch, "insert", str(work), "2", str(s_new)], capture_output=True, text=True)
    assert r.returncode == 0 and "now 4 slide(s)" in r.stdout
    r = subprocess.run([sys.executable, "-I", "-S", patch, "audit-preserved", str(orig), str(work), "--changed", "1"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "PRESERVED OK" in r.stdout

    # tamper with untouched slide 2's Studio offset -> audit-preserved fails!
    work.write_text(work.read_text(encoding="utf-8").replace("[click +0.3]", "[click]"), encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", "-S", patch, "audit-preserved", str(orig), str(work), "--changed", "1"],
                       capture_output=True, text=True)
    assert r.returncode == 1 and "PRESERVED FAILED" in r.stdout


def test_checker_shows_tips_and_craft_notes_but_still_passes(tmp_path):
    f = tmp_path / "flat.html"
    f.write_text(lesson_html("<h1>Title</h1><aside data-narration>Hello.</aside>",
                             "<h2>Static</h2><p>Text</p><aside data-narration>" + "Words here and there. " * 12 + "</aside>",
                             "<h2>Thanks</h2><aside data-narration>Bye.</aside>"))
    code, out, _ = run_checker(tmp_path, f)
    assert code == 0 and "CHECK OK" in out and "REVIEW: 3 tip(s)" in out and "MOTION PROFILE:" in out, out
    assert "title slide doesn't move" in out and "Nothing moves on this slide" in out and "No slide transitions" in out
    code, out, _ = run_checker(tmp_path, f, "--no-review")
    assert code == 0 and "TIP" not in out and "REVIEW" not in out and "MOTION PROFILE" not in out

    # Craft notes catch missing 60 fps and tabular-nums
    fps30 = tmp_path / "fps30.html"
    fps30.write_text(lesson_html('<div data-step="1" data-enter="count" data-ease="spring">100</div>'
                                 '<aside data-narration>[click] One hundred.</aside>'))
    code, out, _ = run_checker(tmp_path, fps30)
    assert code == 0 and 'data-fps="60"' in out and "tabular-nums" in out, out


def test_checker_preview_runs_or_says_why_not(tmp_path):
    auth = tmp_path / "author_skill"
    with zipfile.ZipFile(ZIPS["eumolpus-author"]) as z:
        z.extractall(auth)
    code, out, _ = run_checker(tmp_path, auth / "example" / "lesson.html", "--preview", tmp_path / "preview")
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


def test_svg_helpers_diagram_graph_builds_valid_routed_svg(tmp_path):
    """svg_helpers.diagram_graph builds aligned 2D box-and-connector diagrams with exact border ports."""
    spec = importlib.util.spec_from_file_location(
        "svg_helpers_test", ROOT / "copilot" / "skills" / "eumolpus-motion" / "scripts" / "svg_helpers.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    svg = mod.diagram_graph(
        nodes=[
            {"id": "n-start", "title": "Draft in PowerPoint", "col": 0, "row": 0, "shape": "pill", "step": 1},
            {"id": "n-check", "title": "Approved?", "col": 1, "row": 0, "shape": "diamond", "step": 2},
            {"id": "n-export", "title": "Animate in Eumolpus", "col": 2, "row": 0, "highlight": True, "step": 3},
            {"id": "n-store", "title": "Publish LMS", "col": 2, "row": 1, "shape": "cylinder", "step": 4},
        ],
        edges=[
            {"from": "n-start", "to": "n-check", "step": 2},
            {"from": "n-check", "to": "n-export", "label": "Yes", "step": 3},
            {"from": "n-check", "to": "n-start", "label": "Revise", "route": "elbow", "dashed": True, "step": 3},
            {"from": "n-export", "to": "n-store", "step": 4},
        ],
    )
    assert "<svg" in svg and 'id="n-check"' in svg and 'id="n-check-to-n-export"' in svg
    assert 'marker-end="url(#diagram-svg-arr)"' in svg and ">Yes</text>" in svg and ">Revise</text>" in svg
    # Verify a lesson containing the generated SVG passes Eumolpus's own checker
    f = tmp_path / "diag_lesson.html"
    f.write_text(lesson_html(
        svg + '<aside data-narration>[click] Draft. [click] Review. [click] Animate. [click] Publish.</aside>'
    ), encoding="utf-8")
    code, out, _ = run_checker(tmp_path, f, "--no-review")
    assert code == 0 and "CHECK OK" in out, out


def test_checker_skeleton_and_order_ok_on_direction_pack(tmp_path):
    """eumolpus-pptx + eumolpus-verify validate a Studio Direction Pack skeleton without media/ on disk."""
    from eumolpus.deck import build_direction_pack, convert_pptx

    pptx_dir = tmp_path / "pptx_skill"
    with zipfile.ZipFile(ZIPS["eumolpus-pptx"]) as z:
        z.extractall(pptx_dir)

    conv_dir = tmp_path / "conv"
    res = convert_pptx(ROOT / "tests" / "fixtures" / "features.pptx", conv_dir)
    pack_dir = tmp_path / "pack"
    build_direction_pack(res, pack_dir)

    # Copy ONLY direction-pack.zip into an isolated folder (no media/ files on disk!)
    iso = tmp_path / "iso"
    iso.mkdir()
    with zipfile.ZipFile(pack_dir / "direction-pack.zip") as z:
        z.extractall(iso)

    directed = iso / "directed-skeleton.html"
    r = subprocess.run([
        sys.executable, "-I", "-S", str(pptx_dir / "scripts" / "direct.py"),
        str(iso / "lesson-skeleton.html"), str(iso / "starter-plan.json"),
        "--brief", str(iso / "deck-brief.json"),
        "--out", str(directed), "--check",
    ], capture_output=True, text=True)
    assert r.returncode == 0 and "DESIGN KEPT" in r.stdout and "ORDER OK" in r.stdout, r.stdout + r.stderr

    code, out, _ = run_checker(tmp_path, directed, "--skeleton", "--brief", iso / "deck-brief.json", "--storyboard")
    assert code == 0 and "DESIGN KEPT" in out and "ORDER OK" in out and "CHECK OK" in out, out
