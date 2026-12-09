"""Render a lesson to MP4 with headless Chromium and FFmpeg.

* Every slide is its own segment, cached by a hash of everything that affects its pixels. After an
  edit only the changed slides are rendered again; FFmpeg joins the segments without re-encoding.
* Frames: `slidesync.seek(t)` then a screenshot. The runtime reports when nothing moves, so a
  static frame is captured once and repeated.
* Several browser pages render different slides at the same time (one per CPU core, up to 4).
* The narration is loudness-normalized (-16 LUFS) and muxed with chapter marks per slide.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import subtitles
from .check import check
from .page import RUNTIME_DIR, build_page, csp, layout_messages, new_nonce
from .project import Project, atomic_write
from .tts import Engine

ORIGIN = "http://lesson.slidesync/"
HEIGHTS = {"720p": 720, "1080p": 1080, "4k": 2160}
QUALITIES = {"standard": (18, "veryfast"), "high": (15, "medium")}
FPS_CHOICES = (30, 60)


class RenderError(Exception):
    pass


class Cancelled(RenderError):
    pass


@dataclass
class RenderOptions:
    height: int = 1080
    workers: int = 0  # 0 = automatic
    crf: Optional[int] = None
    quality: str = "standard"  # "standard" (CRF 18, veryfast) or "high" (CRF 15, medium); frames are always PNG
    fps: Optional[int] = None  # 30 or 60; None = use the lesson's data-fps (default 30)
    subtitles: str = "written"  # or "spoken" ("one third" for 1/3); only the .srt/.vtt files change
    cancel: Optional[threading.Event] = None
    progress: Callable[[float, str], None] = lambda fraction, message: None
    log: Callable[[str], None] = lambda message: None


@dataclass
class RenderResult:
    files: dict = field(default_factory=dict)  # kind -> Path
    duration: float = 0.0
    rendered_slides: int = 0
    cached_slides: int = 0
    seconds: float = 0.0


def ffmpeg_exe() -> str:
    exe = os.environ.get("SLIDESYNC_FFMPEG") or shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as e:
        raise RenderError("FFmpeg not found. Install ffmpeg (the Docker image includes it).") from e


def _check(opts: "RenderOptions") -> None:
    if opts.cancel is not None and opts.cancel.is_set():
        raise Cancelled("Render cancelled.")


def _run(args: list[str], opts: Optional["RenderOptions"] = None) -> None:
    """Run FFmpeg; with `opts`, a cancel stops it within a fraction of a second."""
    if opts is not None:
        _check(opts)
    proc = subprocess.Popen([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        while True:
            try:
                _out, err = proc.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if opts is not None:
                    _check(opts)
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    if proc.returncode != 0:
        raise RenderError(f"FFmpeg failed: {err.strip()[-800:]}")


def _has_encoder(name: str) -> bool:
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-encoders"], capture_output=True, text=True)
    return f" {name} " in r.stdout


def lesson_file(folder: Path, rel: str) -> Optional[Path]:
    """A file inside the lesson folder for a URL path, or None (never outside it, never state)."""
    from urllib.parse import unquote

    rel = unquote(rel.split("?", 1)[0].split("#", 1)[0]).lstrip("/")
    if not rel:
        return None
    root = Path(folder).resolve()
    p = (root / rel).resolve()
    if root not in p.parents or ".slidesync" in p.relative_to(root).parts:
        return None
    return p if p.is_file() else None


def referenced_files(folder: Path, lesson) -> set[Path]:
    """Local files the lesson uses, including fonts and images referenced from its CSS files."""
    from .lesson import CSS_URL_RE, is_local_ref

    found: set[Path] = set()
    todo = [(r.url, Path(folder)) for r in lesson.resources if is_local_ref(r.url)]
    while todo:
        url, base = todo.pop()
        rel = os.path.relpath(base / url.split("?", 1)[0].split("#", 1)[0], folder)
        p = lesson_file(folder, rel)
        if p is None or p in found:
            continue
        found.add(p)
        if p.suffix.lower() == ".css":
            text = p.read_text(encoding="utf-8", errors="replace")
            todo += [((m.group(2) or m.group(4)).strip(), p.parent) for m in CSS_URL_RE.finditer(text)
                     if is_local_ref((m.group(2) or m.group(4)).strip())]
    return found


def _runtime_hash() -> str:
    h = hashlib.sha256()
    for name in ("runtime.js", "runtime.css"):
        h.update((RUNTIME_DIR / name).read_bytes())
    return h.hexdigest()[:16]


def segment_hashes(project: Project, timeline: dict, height: int, crf: int, fps: Optional[int] = None,
                   preset: str = "veryfast") -> list[str]:
    lesson = project.lesson()
    src = lesson.source
    outside = []  # everything outside the slides: styles and scripts that affect every slide
    pos = 0
    for s in lesson.slides:
        outside.append(src[pos:s.start])
        pos = s.close
    outside.append(src[pos:])
    files = sorted((str(p.relative_to(project.folder.resolve())), p.stat().st_size, int(p.stat().st_mtime))
                   for p in referenced_files(project.folder, lesson))
    use_fps = fps or timeline["fps"]
    common = json.dumps([_runtime_hash(), "png", height, crf, preset, timeline["size"], use_fps, "".join(outside), files])
    hashes = []
    parts = [src[s.start:s.close] + json.dumps(_relative(ts), sort_keys=True)
             for s, ts in zip(lesson.slides, timeline["slides"])]
    for i, ts in enumerate(timeline["slides"]):
        # A slide that enters with a transition shows the end of the previous non-skipped slide at its start.
        prev_i = next((j for j in range(i - 1, -1, -1) if not timeline["slides"][j].get("skipped")), None)
        before = parts[prev_i] if prev_i is not None and ts.get("transition") else ""
        h = hashlib.sha256((common + parts[i] + before).encode("utf-8"))
        hashes.append(h.hexdigest()[:24])
    return hashes


def _relative(ts: dict) -> dict:
    t0 = ts["start"]
    els = [{**e, "events": [{**ev, "start": round(ev["start"] - t0, 4)} for ev in e["events"]]} for e in ts["elements"]]
    focus = [{**f, "start": round(f["start"] - t0, 4), "end": round(f["end"] - t0, 4)} for f in ts["focus"]]
    marks = [{**m, "start": round(m["start"] - t0, 4), "end": round(m["end"] - t0, 4)} for m in ts.get("marks", [])]
    emphasis = [{**e, "start": round(e["start"] - t0, 4)} for e in ts.get("emphasis", [])]
    actions = [{**a, "start": round(a["start"] - t0, 4)} for a in ts.get("actions", [])]
    return {"duration": ts["duration"], "skipped": bool(ts.get("skipped")), "elements": els, "focus": focus,
            "marks": marks, "emphasis": emphasis, "actions": actions, "ambient": ts.get("ambient", []),
            "transition": ts.get("transition")}


MAX_VIDEO_WIDTH = 8192  # widest frame the H.264 encoder settings here accept reliably


def render(project: Project, engine: Engine, out_dir: Path, opts: Optional[RenderOptions] = None,
           name: Optional[str] = None) -> RenderResult:
    opts = opts or RenderOptions()
    if opts.subtitles not in subtitles.FORMS:
        raise RenderError(f"subtitles must be one of: {', '.join(subtitles.FORMS)}.")
    if opts.quality not in QUALITIES:
        raise RenderError(f"quality must be one of: {', '.join(QUALITIES)}.")
    if opts.fps is not None and opts.fps not in FPS_CHOICES:
        raise RenderError(f"fps must be one of: {', '.join(map(str, FPS_CHOICES))}.")
    default_crf, preset = QUALITIES[opts.quality]
    crf = default_crf if opts.crf is None else opts.crf
    t_start = time.time()
    opts.progress(0.0, "Narrating")

    def narrating(st) -> None:
        _check(opts)  # Kokoro can take minutes: stop between passages
        opts.progress(0.1 * st.fraction, st.message)

    timeline = project.narrate(engine, progress=narrating)
    _check(opts)
    lesson = project.lesson()
    errors = check(lesson, project.folder).errors
    if errors:
        raise RenderError("The lesson has errors:\n" + "\n".join(f"- {e}" for e in errors))
    if not timeline["slides"]:
        raise RenderError("The lesson has no slides.")
    sw, sh = timeline["size"]
    out_w = round(opts.height * sw / sh / 2) * 2
    if out_w > MAX_VIDEO_WIDTH:  # H.264 can't encode it: say so before minutes of frames
        raise RenderError(f"At {opts.height}p this {sw}x{sh} stage makes a video {out_w} px wide; the most is "
                          f"{MAX_VIDEO_WIDTH}. Choose a lower height or a less wide data-size.")

    for w in layout_issues(project, timeline):  # what Studio's Check panel shows, also for CLI renders
        opts.log("WARNING " + w)

    active_slides = [i for i, s in enumerate(timeline["slides"]) if not s.get("skipped")]
    if not active_slides:
        raise RenderError("All slides are skipped; include at least one slide to render.")
    fps = opts.fps or timeline["fps"]
    seg_dir = project.state / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    hashes = segment_hashes(project, timeline, opts.height, crf, fps=fps, preset=preset)
    todo = [i for i in active_slides if not (seg_dir / f"{hashes[i]}.mp4").is_file()]
    frames = [max(1, round(s["duration"] * fps)) if not s.get("skipped") else 0 for s in timeline["slides"]]
    total = sum(frames)
    done_cached = sum(frames[i] for i in active_slides if i not in todo)
    opts.log(f"{len(todo)} of {len(active_slides)} slide(s) to render ({fps} fps, {opts.quality}), {len(active_slides) - len(todo)} cached")

    if todo:
        nonce = new_nonce()
        page_html = build_page(lesson, timeline, "render", nonce)
        workers = opts.workers or max(1, min(4, (os.cpu_count() or 2) // 2, len(todo)))
        asyncio.run(_render_segments(project.folder, page_html, nonce, timeline, todo, hashes, frames, seg_dir,
                                     opts, workers, total, done_cached, fps=fps, crf=crf, preset=preset))

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = name or _slug(timeline.get("title") or lesson.title or project.folder.name)
    opts.progress(0.92, "Joining slides")
    tmp = out_dir / f".{stem}.tmp"
    tmp.mkdir(exist_ok=True)
    try:
        lst = tmp / "segments.txt"
        lst.write_text("".join(f"file '{(seg_dir / f'{hashes[i]}.mp4').as_posix()}'\n" for i in active_slides), encoding="utf-8")
        silent = tmp / "video.mp4"
        _run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(silent)], opts)
        meta = tmp / "chapters.txt"
        meta.write_text(_chapters(timeline), encoding="utf-8")
        opts.progress(0.95, "Adding narration")
        video = out_dir / f"{stem}.mp4"
        _run(["-i", str(silent), "-i", str(project.narration_wav()), "-f", "ffmetadata", "-i", str(meta),
              "-map", "0:v", "-map", "1:a", "-map_metadata", "2", "-map_chapters", "2", "-c:v", "copy",
              "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
              "-movflags", "+faststart", str(video)], opts)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    res = RenderResult(duration=timeline["duration"], rendered_slides=len(todo),
                       cached_slides=len(active_slides) - len(todo))
    res.files["video"] = video
    # Subtitles come from the timeline after the video: their form never invalidates a cached segment.
    srt, vtt = out_dir / f"{stem}.srt", out_dir / f"{stem}.vtt"
    atomic_write(srt, subtitles.to_srt(timeline, opts.subtitles))
    atomic_write(vtt, subtitles.to_vtt(timeline, opts.subtitles))
    res.files["srt"], res.files["vtt"] = srt, vtt
    opts.progress(0.97, "Narration audio")
    wav = out_dir / f"{stem}-narration.wav"
    _run(["-i", str(project.narration_wav()), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", str(wav)], opts)
    res.files["wav"] = wav
    if _has_encoder("libmp3lame"):
        mp3 = out_dir / f"{stem}-narration.mp3"
        _run(["-i", str(wav), "-c:a", "libmp3lame", "-b:a", "160k", str(mp3)], opts)
        res.files["mp3"] = mp3
    opts.progress(0.99, "Thumbnail")
    thumb = out_dir / f"{stem}.png"
    first = timeline["slides"][active_slides[0]]
    _run(["-ss", f"{max(0.0, first['duration'] - 0.2):.3f}", "-i", str(video), "-frames:v", "1",
          "-vf", "scale=1280:-2", str(thumb)], opts)
    res.files["thumbnail"] = thumb
    res.seconds = time.time() - t_start
    opts.progress(1.0, "Done")
    return res


async def _render_segments(folder: Path, page_html: str, nonce: str, timeline: dict, todo: list[int],
                           hashes: list[str], frames: list[int], seg_dir: Path, opts: RenderOptions,
                           workers: int, total: int, done: int, fps: int = 30, crf: int = 18,
                           preset: str = "veryfast") -> None:
    from playwright.async_api import async_playwright

    W, H = timeline["size"]
    scale = max(1.0, opts.height / H)  # capture at least at CSS size, then scale down sharply
    state = {"done": done}
    queue: asyncio.Queue = asyncio.Queue()
    for i in todo:
        queue.put_nowait(i)

    async def route(r):
        url = r.request.url
        if not url.startswith(ORIGIN):
            return await r.abort()
        rel = url[len(ORIGIN):].split("?", 1)[0]
        if rel == "":
            return await r.fulfill(body=page_html, content_type="text/html; charset=utf-8",
                                   headers={"Content-Security-Policy": csp(nonce)})
        if rel.startswith("_ss/"):
            p = RUNTIME_DIR / rel[4:]
            return await (r.fulfill(path=str(p)) if p.is_file() else r.abort())
        p = lesson_file(folder, rel)
        return await (r.fulfill(path=str(p)) if p else r.abort())

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(args=["--font-render-hinting=none", "--hide-scrollbars",
                                                 "--disable-lcd-text", "--force-color-profile=srgb"])
        try:
            async def worker():
                ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=scale)
                page = await ctx.new_page()
                await page.route("**/*", route)
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.goto(ORIGIN, wait_until="load")
                await page.evaluate("slidesync.ready")
                if errors:
                    raise RenderError("The runtime failed: " + errors[0])
                missing = await page.evaluate("slidesync.missingSlides()")
                if missing:  # the parser saw these slides but the browser didn't build them: blank frames
                    raise RenderError(f"Slide(s) {', '.join(map(str, missing))} are not part of the page the browser "
                                      "shows (for example inside <noscript>). Move them out.")
                cdp = await ctx.new_cdp_session(page)
                while True:
                    try:
                        i = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                    await _segment(page, cdp, timeline["slides"][i], frames[i], fps,
                                   seg_dir / f"{hashes[i]}.mp4", opts, state, total, crf=crf, preset=preset)
                await ctx.close()

            await asyncio.gather(*(worker() for _ in range(workers)))
        finally:
            await browser.close()


async def _segment(page, cdp, slide: dict, n: int, fps: int, target: Path, opts: RenderOptions, state: dict,
                   total: int, crf: int = 18, preset: str = "veryfast") -> None:
    """Render one slide to an H.264 segment of exactly n frames using lossless PNG frame capture."""
    tmp = target.with_name(target.stem + ".part.mp4")
    proc = await asyncio.create_subprocess_exec(
        ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(fps),
        "-c:v", "png", "-i", "-",
        "-vf", f"scale=-2:{opts.height}:flags=lanczos:in_range=pc:out_range=tv,format=yuv420p",
        "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-tune", "stillimage",
        "-r", str(fps), "-g", str(fps * 4), "-movflags", "+faststart", str(tmp),
        stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    last_key, last_frame = None, b""
    try:
        for f in range(n):
            if opts.cancel is not None and opts.cancel.is_set():
                raise Cancelled("Render cancelled.")
            t = slide["start"] + f / fps
            key = await page.evaluate("t => slidesync.seek(t)", t)
            if key != last_key or not last_frame:
                shot = await cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True})
                last_frame, last_key = base64.b64decode(shot["data"]), key
            proc.stdin.write(last_frame)
            await proc.stdin.drain()
            state["done"] += 1
            if state["done"] % 15 == 0:
                opts.progress(0.1 + 0.82 * state["done"] / max(total, 1), f"Rendering slide {slide['number']}")
        proc.stdin.close()
        err = await proc.stderr.read()
        if await proc.wait() != 0:
            raise RenderError(f"FFmpeg failed on slide {slide['number']}: {err.decode()[-600:]}")
        tmp.replace(target)
    except BaseException:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        tmp.unlink(missing_ok=True)
        raise


def _chapters(timeline: dict) -> str:
    def esc(s: str) -> str:
        return re.sub(r"([=;#\\\n])", r"\\\1", s)

    lines = [";FFMETADATA1", f"title={esc(timeline.get('title') or 'Lesson')}"]
    for s in timeline["slides"]:
        if s.get("skipped"):
            continue
        a = int(round(s["start"] * 1000))
        b = int(round((s["start"] + s["duration"]) * 1000))
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={a}", f"END={b}", f"title={esc(s['title'])}"]
    return "\n".join(lines) + "\n"


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return s[:60] or "lesson"


def prune_segments(project: Project, keep: set[str]) -> int:
    """Delete cached segments not in `keep`. Returns the number of files removed."""
    n = 0
    for p in (project.state / "segments").glob("*.mp4"):
        if p.stem not in keep:
            p.unlink(missing_ok=True)
            n += 1
    return n


def snapshot(project: Project, timeline: dict, t: float, target: Path, width: int = 640) -> Path:
    """One still frame (PNG) at time t, e.g. a library thumbnail."""
    snapshots(project, timeline, [(t, target)], width)
    return target


def _with_page(project: Project, timeline: dict, use, scale: float = 1.0):
    """Open the lesson in headless Chromium like the renderer does and return use(page) (an async function)."""
    lesson = project.lesson()
    nonce = new_nonce()
    page_html = build_page(lesson, timeline, "render", nonce)
    W, H = timeline["size"]

    async def run():
        from playwright.async_api import async_playwright

        async def route(r):
            url = r.request.url
            if not url.startswith(ORIGIN):
                return await r.abort()
            rel = url[len(ORIGIN):].split("?", 1)[0]
            if rel == "":
                return await r.fulfill(body=page_html, content_type="text/html; charset=utf-8",
                                       headers={"Content-Security-Policy": csp(nonce)})
            if rel.startswith("_ss/"):
                return await r.fulfill(path=str(RUNTIME_DIR / rel[4:]))
            p = lesson_file(project.folder, rel)
            return await (r.fulfill(path=str(p)) if p else r.abort())

        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            try:
                page = await browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=scale)
                await page.route("**/*", route)
                await page.goto(ORIGIN, wait_until="load")
                await page.evaluate("slidesync.ready")
                return await use(page)
            finally:
                await browser.close()

    return asyncio.run(run())


def snapshots(project: Project, timeline: dict, shots: list[tuple[float, Path]], width: int = 640) -> list[Path]:
    """Still frames (PNG) at several times, in one browser session: thumbnails of the lesson and its slides."""
    async def use(page):
        for t, target in shots:
            await page.evaluate("t => slidesync.seek(t)", t)
            target.parent.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(target))

    _with_page(project, timeline, use, width / timeline["size"][0])
    return [target for _, target in shots]


def layout_issues(project: Project, timeline: dict) -> list[str]:
    """The layout report of the real page (what Studio's Check panel shows), as warnings: elements outside the
    stage or cut off, tiny text, text at the edge, and slides the browser didn't build."""
    async def use(page):
        return await page.evaluate("[slidesync.layoutReport(), slidesync.missingSlides()]")

    report, missing = _with_page(project, timeline, use)
    return layout_messages(report, missing)
