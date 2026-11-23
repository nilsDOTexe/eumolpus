"""The Copilot skill packages: up to date, within Agent Builder's limits, and working."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COPILOT = ROOT / "copilot"
sys.path.insert(0, str(COPILOT))
import make_skills  # noqa: E402

pptx = pytest.importorskip("pptx")
from pptx.oxml.ns import qn  # noqa: E402
SKILLS = ["training-video-builder", "slidesync-check"]


def zip_contents(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as z:
        # templates/ holds the user's company template(s); only the README there comes from us
        return {n: z.read(n) for n in z.namelist() if not n.startswith("templates/") or n.endswith("README.txt")}


@pytest.fixture(scope="module")
def unpacked(tmp_path_factory):
    out = tmp_path_factory.mktemp("upload")
    make_skills.main(["--out", str(out)])
    dirs = {}
    for name in SKILLS:
        d = out / name
        with zipfile.ZipFile(out / f"{name}.zip") as z:
            z.extractall(d)
        dirs[name] = d
    return out, dirs


def run(*args, cwd=None, env_path=None):
    env = None
    if env_path:  # run a script from the sources: slidesync comes from the repository
        env = {**os.environ, "PYTHONPATH": str(env_path)}
    r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=cwd, env=env)
    return r.returncode, r.stdout + r.stderr


def test_committed_zips_are_up_to_date(unpacked):
    out, _ = unpacked
    for name in SKILLS:
        assert zip_contents(COPILOT / "upload" / f"{name}.zip") == zip_contents(out / f"{name}.zip"), (
            f"copilot/upload/{name}.zip is stale: run python copilot/make_skills.py")


def test_skill_packages_meet_agent_builder_limits(unpacked):
    out, dirs = unpacked
    for name, d in dirs.items():
        text = (d / "SKILL.md").read_text(encoding="utf-8")
        front = re.match(r"---\n(.*?)\n---\n", text, re.S).group(1)
        meta = dict(line.split(": ", 1) for line in front.splitlines())
        assert meta["name"] == name and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)
        assert 0 < len(meta["description"]) <= 1024
        assert len(text) < 20000
        files = [p for p in d.rglob("*") if p.is_file()]
        assert all(len(p.relative_to(d).parts) <= 3 for p in files)  # max directory depth 3
        assert all(p.suffix in (".md", ".py", ".txt") for p in files)
        assert (out / f"{name}.zip").stat().st_size < 50e6


def test_prompt_contains_the_instructions_verbatim():
    instructions = (COPILOT / "agent-instructions.txt").read_text(encoding="utf-8").strip()
    assert instructions in (COPILOT / "agent-builder-prompt.md").read_text(encoding="utf-8")
    for f in ("agent-instructions.txt", "agent-instructions-no-skills.txt"):
        assert len((COPILOT / f).read_text(encoding="utf-8")) < 8000


def test_builder_makes_matching_deck_and_script(unpacked, tmp_path):
    _, dirs = unpacked
    builder = dirs["training-video-builder"] / "scripts" / "build_training.py"
    code, out = run(builder, "--example")
    plan = json.loads(out)
    plan["slides"].append({
        "title": "Where to find it", "image": "pic.png", "say": "Here is where to look.",
        "points": [{"text": "Next to the charger", "say": "Next to the charger."},
                   {"text": "In the driver app", "say": "And in the driver app."}],
    })
    (tmp_path / "pic.png").write_bytes((ROOT / "assets" / "slidesync.png").read_bytes())
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

    code, out = run(builder, tmp_path / "plan.json", "--out", tmp_path / "out")
    assert code == 0, out
    assert "CHECK OK" in out
    deck = pptx.Presentation(str(tmp_path / "out" / "forklift_safety.pptx"))
    names = [[sh.name for sh in s.shapes] for s in deck.slides]
    assert [n for n in names[1] if n.startswith("click")] == [
        "click1_brakes", "click2_forks_and_chains", "click3_warning_lights"]
    assert any(n.startswith("Picture") for n in names[3])
    assert "Press the pedal" in deck.slides[1].notes_slide.notes_text_frame.text
    script = (tmp_path / "out" / "forklift_safety_script.md").read_text(encoding="utf-8")
    assert script.startswith("---\nvoice: af_heart\n---")
    assert "[click] First, the brakes." in script and "[pause 1]" in script

    code, out = run(dirs["slidesync-check"] / "scripts" / "check_files.py",
                    tmp_path / "out" / "forklift_safety.pptx", tmp_path / "out" / "forklift_safety_script.md")
    assert code == 0 and "CHECK OK" in out


def test_builder_rejects_bad_plans(unpacked, tmp_path):
    builder = unpacked[1]["training-video-builder"] / "scripts" / "build_training.py"
    plan = {"title": "t", "slides": [
        {"title": "a", "say": "Hello [click] there", "points": ["x"]},
        {"title": "b", "points": [{"text": "w " * 9, "detail": "more words " * 9, "say": "s"}] * 6},
    ]}
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    code, out = run(builder, tmp_path / "plan.json", "--out", tmp_path / "out")
    assert code == 2 and "nothing was built" in out
    assert "contains [click]" in out and "must be an object" in out
    assert not (tmp_path / "out").exists()

    plan["slides"] = plan["slides"][1:]  # valid, but the points can't fit
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    code, out = run(builder, tmp_path / "plan.json", "--out", tmp_path / "out")
    assert code == 2 and "do not fit" in out


def test_check_skill_reports_mismatches(unpacked, tmp_path):
    checker = unpacked[1]["slidesync-check"] / "scripts" / "check_files.py"
    sample = ROOT / "examples"
    code, out = run(checker, sample / "sample.pptx", sample / "sample_script.md")
    assert code == 0, out
    bad = (sample / "sample_script.md").read_text(encoding="utf-8").replace("[click] Tell", "Tell")
    (tmp_path / "bad.md").write_text(bad, encoding="utf-8")
    code, out = run(checker, sample / "sample.pptx", tmp_path / "bad.md")
    assert code == 1
    assert "1 [click] in script, 2 in deck" in out and "Fix:" in out


# ----------------------------------------------------------------------------- company templates

BUILDER_SRC = COPILOT / "skills" / "training-video-builder" / "scripts"
MAIN_CT = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
POTX_CT = "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"


def make_template(path: Path, *, german=False, drop_content=False, example_slides=0, potx=False) -> Path:
    """A stand-in for a company template, made from python-pptx's default template."""
    prs = pptx.Presentation()
    prs.slide_width, prs.slide_height = 12192000, 6858000
    if german:
        for layout, name in zip(prs.slide_layouts, ["Titelfolie", "Titel und Inhalt", "Abschnitt"]):
            layout.name = name
    for n in range(example_slides):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = f"Example {n}"
    if drop_content:
        prs.slide_layouts.remove(prs.slide_layouts[1])  # no "Title and Content" layout
    prs.save(str(path))
    if potx:
        data = path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(path, "w") as zout:
            for item in zin.infolist():
                body = zin.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    body = body.replace(MAIN_CT.encode(), POTX_CT.encode())
                zout.writestr(item, body)
    return path


def unpack_builder(tmp_path: Path, *templates: Path) -> Path:
    out = tmp_path / "upload"
    args = ["--out", str(out)] + [x for t in templates for x in ("--template", str(t))]
    assert make_skills.main(args) == 0
    skill = tmp_path / "skill"
    with zipfile.ZipFile(out / "training-video-builder.zip") as z:
        z.extractall(skill)
    return skill


def test_company_template_goes_into_the_skill(tmp_path):
    potx = make_template(tmp_path / "ACME Corporate.potx", german=True, example_slides=2, potx=True)
    skill = unpack_builder(tmp_path, potx)
    stored = skill / "templates" / "ACME Corporate.pptx"
    with zipfile.ZipFile(stored) as z:  # stored as .pptx: skills don't take .potx files
        assert MAIN_CT in z.read("[Content_Types].xml").decode()
    builder = skill / "scripts" / "build_training.py"
    code, out = run(builder, "--list-templates")
    assert out.strip() == "ACME Corporate"

    code, plan = run(builder, "--example")
    (tmp_path / "plan.json").write_text(plan, encoding="utf-8")
    code, out = run(builder, tmp_path / "plan.json", "--out", tmp_path / "out")
    assert code == 0, out
    assert "Template: ACME Corporate.pptx" in out and "content='Titel und Inhalt'" in out
    deck = pptx.Presentation(str(tmp_path / "out" / "forklift_safety.pptx"))
    assert len(deck.slides) == 3  # the template's example slides are gone
    point = next(sh for sh in deck.slides[1].shapes if sh.name.startswith("click1"))
    lvl1 = point.text_frame._txBody.find(qn("a:lstStyle") + "/" + qn("a:lvl1pPr"))
    assert lvl1 is not None and lvl1.find(qn("a:buChar")) is not None  # the template's bullet style


def test_several_templates_the_agent_asks_which(tmp_path):
    skill = unpack_builder(tmp_path, make_template(tmp_path / "Sales.pptx"),
                           make_template(tmp_path / "Production.pptx", german=True))
    builder = skill / "scripts" / "build_training.py"
    code, plan = run(builder, "--example")
    plan = json.loads(plan)
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    code, out = run(builder, tmp_path / "plan.json", "--out", tmp_path / "out")
    assert code == 2 and "Ask the user which one" in out and "'Production'" in out
    plan["template"] = "production"
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    code, out = run(builder, tmp_path / "plan.json", "--out", tmp_path / "out")
    assert code == 0 and "Template: Production.pptx" in out


@pytest.mark.parametrize("variant", [{}, {"german": True}, {"drop_content": True}])
def test_builder_copes_with_different_templates(tmp_path, variant):
    template = make_template(tmp_path / "t.pptx", **variant)
    sys.path[:0] = [str(BUILDER_SRC), str(ROOT)]
    import build_training as bt

    prs, picks, _ = bt.make_deck(bt.EXAMPLE_PLAN, template, tmp_path)
    prs.save(str(tmp_path / "deck.pptx"))
    if variant.get("drop_content"):  # no title+content layout: points go below the title
        assert picks["content"].name == "Title Only"
    names = [sh.name for sh in pptx.Presentation(str(tmp_path / "deck.pptx")).slides[1].shapes]
    assert [n for n in names if n.startswith("click")] == [
        "click1_brakes", "click2_forks_and_chains", "click3_warning_lights"]
    assert bt.geometry_problems(pptx.Presentation(str(tmp_path / "deck.pptx"))) == []


def test_test_deck_and_template_report(tmp_path):
    template = make_template(tmp_path / "Corp.pptx", german=True)
    code, out = run(BUILDER_SRC / "build_training.py", "--test-deck", "--template", template, "--out", tmp_path,
                    env_path=ROOT)
    assert code == 0, out
    assert "used for content slides" in out and "Room for about" in out
    assert (tmp_path / "Corp - SlideSync test.pptx").exists()
