"""Still frames of a lesson and its layout report, without a voice or a render.

    result = preview(lesson, timeline, folder, out_dir)

Opens the lesson in headless Chromium exactly like the renderer (page.build_page plus the runtime) and takes
a frame after every step has settled and at the end of every slide. Pillow puts them on one contact sheet per
slide and an overview of all slides. The runtime's layout report (text outside the slide, cut off, too small,
at the edge) comes with it.

The Copilot skill runs this with an estimated timeline (review.estimate), so the agent can look at its lesson
before it delivers it. Copilot's sandbox has Playwright, but which flavour is not documented: the Python package
is tried first, then Node's (runtime/preview.cjs); SLIDESYNC_PREVIEW_DRIVER=python or =node uses only one. If no
driver can start a browser, PreviewUnavailable says why.

    matches = compare(lesson, timeline, folder, reference_pictures, out_dir)

puts the end of every slide next to a picture of the same slide (a deck converted from PowerPoint next to
PowerPoint's own export) and says how much of each slide looks different.
"""

from __future__ import annotations

import json
import mimetypes
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
from urllib.parse import unquote, urlsplit

from .lesson import Lesson
from .page import RUNTIME_DIR, build_page, csp, layout_messages, new_nonce

ORIGIN = "http://lesson.slidesync/"
NODE_DRIVER = "preview.cjs"
SETTLE = 0.15  # a frame this long after the last animation of a step has finished


class PreviewUnavailable(RuntimeError):
    pass


@dataclass
class Shot:
    slide: int  # slide number
    t: float  # lesson time
    label: str
    path: Path


@dataclass
class PreviewResult:
    shots: List[Shot] = field(default_factory=list)
    sheets: List[Path] = field(default_factory=list)  # one per slide
    overview: Optional[Path] = None
    layout: List[str] = field(default_factory=list)  # warnings
    errors: List[str] = field(default_factory=list)  # errors of the page (the runtime failed)
    driver: str = ""


def plan(timeline: dict, out_dir: Path, per_slide: int = 6) -> List[Shot]:
    """When to take frames: once each group of changes (a cue, or the slide start) has settled, and at the end."""
    fps = timeline.get("fps", 30)
    shots: List[Shot] = []
    for s in timeline["slides"]:
        t0, end = s["start"], s["start"] + s["duration"] - 1.0 / fps
        groups: dict = {}

        def add(cue, done, what):
            k = ("cue", cue) if cue is not None else ("start", 0)
            old = groups.get(k)
            groups[k] = (max(old[0], done) if old else done, old[1] if old else what)

        names = {}
        step = 0
        for i, c in enumerate(s["cues"]):
            step += c["kind"] == "click"
            names[i] = f"click {step}" if c["kind"] == "click" else " ".join(
                x for x in (c["kind"], c.get("target")) if x)
        for el in s["elements"]:
            for ev in el["events"]:
                add(ev["cue"], ev["start"] + ev.get("span", ev["duration"]), names.get(ev["cue"], "start"))
        for m in s.get("marks", []):
            add(m["cue"], m["start"] + m["in"], names.get(m["cue"]))
        for f in s.get("focus", []):
            add(f["cue"], f["start"] + f["in"], names.get(f["cue"]))
        for a in s.get("actions", []):
            add(a["cue"], a["start"] + a["duration"], names.get(a["cue"]))
        times = []
        for done, what in sorted(groups.values(), key=lambda g: g[0]):
            t = min(done + SETTLE, end)
            if times and t - times[-1][0] < 0.3:
                times[-1] = (t, what)
            else:
                times.append((t, what))
        if not times or end - times[-1][0] > 0.3:
            times.append((end, "end"))
        else:
            times[-1] = (end, times[-1][1])
        if len(times) > per_slide:  # evenly spaced, always with the last
            k = len(times) - 1
            times = [times[round(i * k / (per_slide - 1))] for i in range(per_slide)]
        for j, (t, what) in enumerate(times):
            shots.append(Shot(s["number"], round(t, 4), f"{t - t0:.1f} s  {what or ''}".rstrip(),
                              Path(out_dir) / f"slide-{s['number']:02d}-{j + 1}.png"))
    return shots


def preview(lesson: Lesson, timeline: dict, folder: Path, out_dir: Path, runtime_dir: Path = RUNTIME_DIR,
            width: int = 960, per_slide: int = 6, keep_frames: bool = False) -> PreviewResult:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = plan(timeline, out_dir, per_slide)
    res = _capture(lesson, timeline, folder, shots, runtime_dir, width)
    out = PreviewResult(shots=shots, layout=layout_messages(res["report"], res["missing"]), errors=res["errors"],
                        driver=res["driver"])
    out.sheets, out.overview = _sheets(timeline, shots, out_dir, keep_frames)
    return out


def _capture(lesson: Lesson, timeline: dict, folder: Path, shots: List[Shot], runtime_dir: Path, width: int) -> dict:
    nonce = new_nonce()
    job = {
        "html": build_page(lesson, timeline, "render", nonce), "csp": csp(nonce), "origin": ORIGIN,
        "runtime": {n: str(p) for n in ("runtime.js", "runtime.css") if (p := _runtime_file(runtime_dir, n))},
        "folder": str(Path(folder).resolve()), "size": timeline["size"], "scale": width / timeline["size"][0],
        "shots": [{"t": s.t, "path": str(s.path)} for s in shots],
    }
    reasons = []
    drivers = [("python", _python), ("node", _node)]
    only = os.environ.get("SLIDESYNC_PREVIEW_DRIVER", "").strip().lower()  # force one, e.g. to debug a sandbox
    drivers = [d for d in drivers if d[0] == only] or drivers
    for name, driver in drivers:
        try:
            res = driver(job, runtime_dir)
            res["driver"] = name
            return res
        except PreviewUnavailable as e:
            reasons.append(f"{name}: {e}")
    raise PreviewUnavailable("; ".join(reasons))


@dataclass
class Match:
    slide: int
    differs: float  # share of the slide that looks different, 0..1
    sheet: Path  # reference | lesson | differences


DIFF_LEVEL = 48  # grey levels: smaller differences are anti-aliasing and colour profiles, not design


def compare(lesson: Lesson, timeline: dict, folder: Path, references: List[Path], out_dir: Path,
            runtime_dir: Path = RUNTIME_DIR, width: int = 960) -> List[Match]:
    """Every slide as it ends next to a reference picture of the same slide (e.g. PowerPoint's own export).

    Writes compare-NN.png per slide (reference, lesson, and the lesson with differing areas in red) and
    compare.png with all of them, and says how much of each slide differs. Needs Pillow."""
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
    except ImportError:
        raise PreviewUnavailable("comparing needs Pillow")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = timeline.get("fps", 30)
    shots = [Shot(s["number"], round(s["start"] + s["duration"] - 1.0 / fps, 4), "end",
                  out_dir / f"lesson-{s['number']:02d}.png") for s in timeline["slides"]]
    _capture(lesson, timeline, folder, shots, runtime_dir, width)
    try:
        font = ImageFont.load_default(size=16)
    except TypeError:
        font = ImageFont.load_default()
    matches: List[Match] = []
    tiles = []
    for shot, ref_path in zip(shots, references):
        if not shot.path.is_file():
            continue
        mine = Image.open(shot.path).convert("RGB")
        ref = Image.open(ref_path).convert("RGB").resize(mine.size)
        small = (320, max(1, round(320 * mine.height / mine.width)))
        a = ref.resize(small).filter(ImageFilter.GaussianBlur(1)).convert("L")
        b = mine.resize(small).filter(ImageFilter.GaussianBlur(1)).convert("L")
        diff = ImageChops.difference(a, b).point(lambda v: 255 if v > DIFF_LEVEL else 0)
        hist = diff.histogram()
        share = hist[255] / (small[0] * small[1])
        mask = diff.resize(mine.size).filter(ImageFilter.MaxFilter(5))
        marked = Image.composite(Image.new("RGB", mine.size, "#ff2d55"), mine.point(lambda v: 128 + v // 2), mask)
        bar = 28
        sheet = Image.new("RGB", (mine.width * 3 + 12, mine.height + bar), "#888888")
        d = ImageDraw.Draw(sheet)
        for i, (img, label) in enumerate(((ref, "reference"), (mine, "lesson"),
                                          (marked, f"differences: {share * 100:.1f} % of the slide"))):
            x = i * (mine.width + 6)
            d.rectangle([x, 0, x + mine.width, bar], fill="#111111")
            d.text((x + 8, 5), f"slide {shot.slide} · {label}", fill="#ffffff", font=font)
            sheet.paste(img, (x, bar))
        p = out_dir / f"compare-{shot.slide:02d}.png"
        sheet.save(p)
        matches.append(Match(shot.slide, share, p))
        tiles.append(sheet)
        shot.path.unlink(missing_ok=True)
    if tiles:
        tw = 960
        th = round(tiles[0].height * tw / tiles[0].width)
        cols = 2
        rows = (len(tiles) + cols - 1) // cols
        grid = Image.new("RGB", (cols * tw + 6, rows * th + (rows - 1) * 6), "#888888")
        for i, t in enumerate(tiles):
            grid.paste(t.resize((tw, th)), ((i % cols) * (tw + 6), (i // cols) * (th + 6)))
        grid.save(out_dir / "compare.png")
    return matches


def _runtime_file(runtime_dir: Path, name: str) -> Optional[Path]:
    """The runtime file; the Copilot skill stores runtime.css as runtime.css.txt (Agent Builder takes no .css)."""
    for cand in (name, name + ".txt"):
        p = Path(runtime_dir) / cand
        if p.is_file():
            return p
    return None


def _lesson_file(folder: Path, rel: str) -> Optional[Path]:
    p = (Path(folder) / unquote(urlsplit(rel).path)).resolve()
    return p if Path(folder).resolve() in p.parents and p.is_file() and ".slidesync" not in p.parts else None


def _respond(job: dict, url: str):
    """(body bytes, content type, headers) for a request of the page, or None to refuse it."""
    if not url.startswith(job["origin"]):
        return None
    rel = url[len(job["origin"]):].split("?", 1)[0].split("#", 1)[0]
    if rel == "":
        return job["html"].encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": job["csp"]}
    if rel.startswith("_ss/"):
        p = job["runtime"].get(rel[4:])
        ctype = "text/css" if rel.endswith(".css") else "text/javascript"
        return (Path(p).read_bytes(), ctype, {}) if p else None
    p = _lesson_file(Path(job["folder"]), rel)
    if not p:
        return None
    return p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream", {}


LAUNCH_ARGS = ["--font-render-hinting=none", "--hide-scrollbars", "--disable-lcd-text", "--force-color-profile=srgb"]


def _python(job: dict, runtime_dir: Path) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise PreviewUnavailable(f"no Python Playwright ({e})")
    W, H = job["size"]
    try:
        with sync_playwright() as pw:
            browser, why = None, []
            for opts in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
                try:
                    browser = pw.chromium.launch(args=LAUNCH_ARGS, **opts)
                    break
                except Exception as e:  # no browser installed for this channel
                    why.append(str(e).splitlines()[0][:160])
            if browser is None:
                raise PreviewUnavailable("no browser: " + why[0])
            try:
                page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=job["scale"])
                errors: list = []
                page.on("pageerror", lambda e: errors.append(str(e)))

                def route(r):
                    got = _respond(job, r.request.url)
                    if got is None:
                        return r.abort()
                    body, ctype, headers = got
                    return r.fulfill(body=body, content_type=ctype, headers=headers)

                page.route("**/*", route)
                page.goto(job["origin"], wait_until="load")
                page.evaluate("slidesync.ready")
                report, missing = page.evaluate("[slidesync.layoutReport(), slidesync.missingSlides()]")
                for s in job["shots"]:
                    page.evaluate("t => slidesync.seek(t)", s["t"])
                    page.screenshot(path=s["path"])
                return {"report": report, "missing": missing, "errors": errors}
            finally:
                browser.close()
    except PreviewUnavailable:
        raise
    except Exception as e:
        raise PreviewUnavailable(f"Python Playwright failed: {str(e).splitlines()[0][:200]}")


def _node(job: dict, runtime_dir: Path) -> dict:
    node = shutil.which("node")
    script = _runtime_file(runtime_dir, NODE_DRIVER) or _runtime_file(RUNTIME_DIR, NODE_DRIVER)
    if not node or not script:
        raise PreviewUnavailable("no Node.js" if not node else f"{NODE_DRIVER} is missing")
    env = dict(os.environ)
    paths = [p for p in env.get("NODE_PATH", "").split(os.pathsep) if p]
    npm = shutil.which("npm")
    if npm:  # globally installed packages (npm i -g playwright) aren't found by require() without NODE_PATH
        try:
            root = subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=30).stdout.strip()
            if root:
                paths.append(root)
        except (OSError, subprocess.SubprocessError):
            pass
    paths.append(str(Path.cwd() / "node_modules"))
    env["NODE_PATH"] = os.pathsep.join(paths)
    with tempfile.TemporaryDirectory() as tmp:
        jf = Path(tmp) / "job.json"
        node_job = dict(job, html_file=str(Path(tmp) / "page.html"))
        Path(node_job["html_file"]).write_text(job["html"], encoding="utf-8")
        del node_job["html"]
        jf.write_text(json.dumps(node_job), encoding="utf-8")
        try:
            r = subprocess.run([node, str(script), str(jf)], capture_output=True, text=True, timeout=600, env=env)
        except (OSError, subprocess.SubprocessError) as e:
            raise PreviewUnavailable(f"Node failed: {e}")
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    try:
        out = json.loads(lines[-1])
    except (IndexError, ValueError):
        raise PreviewUnavailable("Node driver: " + (r.stderr.strip().splitlines() or ["no output"])[-1][:200])
    if out.get("unavailable"):
        raise PreviewUnavailable(out["unavailable"])
    return out


def _sheets(timeline: dict, shots: List[Shot], out_dir: Path, keep_frames: bool):
    """One contact sheet per slide (its frames side by side, labelled) and an overview of every slide's last frame.
    Without Pillow the single frames stay."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return [], None
    try:
        font = ImageFont.load_default(size=16)  # Pillow 10.1+
    except TypeError:
        font = ImageFont.load_default()
    shots = [s for s in shots if s.path.is_file()]
    if not shots:
        return [], None
    sheets = []
    by_slide: dict = {}
    for s in shots:
        by_slide.setdefault(s.slide, []).append(s)
    lasts = []
    for n, group in by_slide.items():
        imgs = [Image.open(s.path).convert("RGB") for s in group]
        tw = 640
        th = round(imgs[0].height * tw / imgs[0].width)
        cols = min(3, len(imgs))
        rows = (len(imgs) + cols - 1) // cols
        bar = 28
        sheet = Image.new("RGB", (cols * tw + (cols - 1) * 6, rows * (th + bar) + (rows - 1) * 6), "#888888")
        d = ImageDraw.Draw(sheet)
        for i, (img, s) in enumerate(zip(imgs, group)):
            x, y = (i % cols) * (tw + 6), (i // cols) * (th + bar + 6)
            d.rectangle([x, y, x + tw, y + bar], fill="#111111")
            d.text((x + 8, y + 5), f"slide {n} · {s.label}", fill="#ffffff", font=font)
            sheet.paste(img.resize((tw, th)), (x, y + bar))
        p = out_dir / f"slide-{n:02d}.png"
        sheet.save(p)
        sheets.append(p)
        lasts.append((n, imgs[-1]))
    # Overview: every slide as it ends.
    tw = 480
    th = round(lasts[0][1].height * tw / lasts[0][1].width)
    cols = min(4, len(lasts))
    rows = (len(lasts) + cols - 1) // cols
    ov = Image.new("RGB", (cols * tw + (cols - 1) * 6, rows * (th + 26) + (rows - 1) * 6), "#888888")
    d = ImageDraw.Draw(ov)
    for i, (n, img) in enumerate(lasts):
        x, y = (i % cols) * (tw + 6), (i // cols) * (th + 26 + 6)
        d.rectangle([x, y, x + tw, y + 26], fill="#111111")
        title = next((s["title"] for s in timeline["slides"] if s["number"] == n), "")
        d.text((x + 6, y + 4), f"{n}  {title[:50]}", fill="#ffffff", font=font)
        ov.paste(img.resize((tw, th)), (x, y + 26))
    overview = out_dir / "overview.png"
    ov.save(overview)
    if not keep_frames:
        for s in shots:
            s.path.unlink(missing_ok=True)
    return sheets, overview
