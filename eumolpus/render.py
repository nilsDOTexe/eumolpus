"""Render a lesson to MP4 with headless Chromium and FFmpeg.

* Every slide is its own segment, cached by a hash of everything that affects its pixels. After an
  edit only the changed slides are rendered again; FFmpeg joins the segments without re-encoding.
* Frames: the runtime plans each slide's unique frames in JS (`eumolpus.planSlides`), then a pool
  of headless Chromium browsers captures unique frames in parallel chunks and streams them into
  FFmpeg as an AVI MPNG stream with zero-byte repeat chunks (exact CFR output, skipping redundant
  PNG decode and Lanczos scaling on static frames).
* The narration is loudness-normalized (-16 LUFS) once, cached by input hash, and muxed with
  chapter marks per slide.
"""

from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import functools
import hashlib
import json
import os
import re
import shutil
import struct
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

ORIGIN = "http://lesson.eumolpus/"
HEIGHTS = {"720p": 720, "1080p": 1080, "4k": 2160}
QUALITIES = {"standard": (18, "veryfast"), "high": (15, "medium")}
FPS_CHOICES = (30, 60)

# Deterministic CPU Skia rasterization: pixel-identical to default headless Chromium while avoiding
# per-browser SwiftShader GPU process overhead (~110 MB RAM + compositor bottleneck per instance).
_CHROMIUM_ARGS = [
    "--font-render-hinting=none",
    "--hide-scrollbars",
    "--disable-lcd-text",
    "--force-color-profile=srgb",
    "--disable-gpu",
]
_CHUNK_FRAMES = 12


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
    exe = os.environ.get("EUMOLPUS_FFMPEG") or shutil.which("ffmpeg")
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


@functools.lru_cache(maxsize=16)
def _has_encoder_for(exe: str, name: str) -> bool:
    r = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True)
    return f" {name} " in r.stdout


def _has_encoder(name: str) -> bool:
    return _has_encoder_for(ffmpeg_exe(), name)


def _avi_header(width: int, height: int, fps: int, total_frames: int) -> bytes:
    """Streaming AVI header for lossless Motion PNG (MPNG) with exact rational frame rate 1/fps."""
    us_per_frame = round(1_000_000 / fps)
    avih_body = struct.pack(
        "<14I",
        us_per_frame, 0, 0, 0, total_frames, 0, 1, 0, width, height, 0, 0, 0, 0,
    )
    avih = b"avih" + struct.pack("<I", len(avih_body)) + avih_body
    strh_body = struct.pack(
        "<4s4sIHH8I4h",
        b"vids", b"MPNG", 0, 0, 0, 0, 1, fps, 0, total_frames, 0, 0, 0,
        0, 0, width, height,
    )
    strh = b"strh" + struct.pack("<I", len(strh_body)) + strh_body
    strf_body = struct.pack(
        "<IiiHHIIiiII",
        40, width, height, 1, 24, int.from_bytes(b"MPNG", "little"),
        width * height * 3, 0, 0, 0, 0,
    )
    strf = b"strf" + struct.pack("<I", len(strf_body)) + strf_body
    strl_body = b"strl" + strh + strf
    strl = b"LIST" + struct.pack("<I", len(strl_body)) + strl_body
    hdrl_body = b"hdrl" + avih + strl
    hdrl = b"LIST" + struct.pack("<I", len(hdrl_body)) + hdrl_body
    riff = b"RIFF" + struct.pack("<I", 0) + b"AVI "
    movi = b"LIST" + struct.pack("<I", 0) + b"movi"
    return riff + hdrl + movi


def _avi_chunk(data: bytes) -> bytes:
    """One word-aligned AVI 00dc frame chunk; empty data is a zero-byte repeat frame."""
    n = len(data)
    return b"00dc" + struct.pack("<I", n) + data + (b"\x00" if (n & 1) else b"")


_AVI_NULL_CHUNK = _avi_chunk(b"")


def _avi_batch_bytes(batch: list[tuple[bytes, int]], is_last_chunk: bool) -> bytearray:
    """Serialize captured `(png_bytes, repeat_count)` pairs into AVI chunks.

    Each repeated frame uses an 8-byte zero-length chunk so FFmpeg decodes and Lanczos-scales each
    unique PNG once and duplicates the scaled YUV420p reference in its `fps` filter (byte-identical
    output, PSNR = inf). For the final run when `cnt > 1`, the last frame repeats the PNG once so
    the AVI demuxer emits a packet at PTS = total_frames - 1 before EOF.
    """
    buf = bytearray()
    last_idx = len(batch) - 1
    for j, (png, cnt) in enumerate(batch):
        buf += _avi_chunk(png)
        if not (is_last_chunk and j == last_idx):
            if cnt > 1:
                buf += _AVI_NULL_CHUNK * (cnt - 1)
        elif cnt > 1:
            if cnt > 2:
                buf += _AVI_NULL_CHUNK * (cnt - 2)
            buf += _avi_chunk(png)
    return buf


def lesson_file(folder: Path, rel: str) -> Optional[Path]:
    """A file inside the lesson folder for a URL path, or None (never outside it, never state)."""
    from urllib.parse import unquote

    rel = unquote(rel.split("?", 1)[0].split("#", 1)[0]).lstrip("/")
    if not rel:
        return None
    root = Path(folder).resolve()
    p = (root / rel).resolve()
    if root not in p.parents or ".eumolpus" in p.relative_to(root).parts:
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


def _files_meta(folder: Path, lesson) -> list[tuple[str, int, int]]:
    root = folder.resolve()
    return sorted((str(p.relative_to(root)), p.stat().st_size, int(p.stat().st_mtime))
                  for p in referenced_files(folder, lesson))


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
    files = _files_meta(project.folder, lesson)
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


def _layout_hash(project: Project, lesson, timeline: dict) -> str:
    payload = json.dumps([
        _runtime_hash(),
        timeline["size"],
        lesson.source,
        _files_meta(project.folder, lesson),
        [_relative(s) for s in timeline["slides"]],
    ], sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _read_layout_cache(project: Project, h: str) -> Optional[list[str]]:
    p = project.state / "layout-issues.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("hash") == h and isinstance(data.get("warnings"), list):
            return data["warnings"]
    except (OSError, ValueError):
        pass
    return None


def _write_layout_cache(project: Project, h: str, warnings: list[str]) -> None:
    try:
        atomic_write(project.state / "layout-issues.json", json.dumps({"hash": h, "warnings": warnings}))
    except OSError:
        pass


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 16):
            h.update(chunk)
    return h.hexdigest()[:24]


def _prepare_audio(project: Project, opts: RenderOptions) -> tuple[Path, Path, Optional[Path]]:
    """Loudness-normalize the narration once (-16 LUFS, 48 kHz) and cache WAV, AAC (M4A) and MP3.

    Re-renders whose narration audio hasn't changed reuse the cached files in 0 ms. On a miss,
    loudnorm runs once to produce the 48 kHz WAV master, then AAC and MP3 encode in parallel.
    """
    src_wav = project.narration_wav()
    want_mp3 = _has_encoder("libmp3lame")
    audio_hash = _file_sha256(src_wav)
    base = project.state / "audio"
    cache_dir = base / audio_hash
    m4a = cache_dir / "audio.m4a"
    wav = cache_dir / "narration.wav"
    mp3 = cache_dir / "narration.mp3" if want_mp3 else None
    if m4a.is_file() and wav.is_file() and (mp3 is None or mp3.is_file()):
        return m4a, wav, mp3

    base.mkdir(parents=True, exist_ok=True)
    tmp = base / f".{audio_hash}.{os.getpid()}.{threading.get_ident()}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        tmp_wav = tmp / "narration.wav"
        tmp_m4a = tmp / "audio.m4a"
        tmp_mp3 = tmp / "narration.mp3"
        # Single loudnorm pass produces the exact 48 kHz PCM master.
        _run(["-i", str(src_wav), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", str(tmp_wav)], opts)
        # Encode AAC (for MP4 mux) and MP3 (downloadable audio) concurrently on separate cores.
        if want_mp3:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f_aac = pool.submit(_run, ["-i", str(tmp_wav), "-c:a", "aac", "-b:a", "192k", str(tmp_m4a)], opts)
                f_mp3 = pool.submit(_run, ["-i", str(tmp_wav), "-c:a", "libmp3lame", "-b:a", "160k", str(tmp_mp3)], opts)
                f_aac.result()
                f_mp3.result()
        else:
            _run(["-i", str(tmp_wav), "-c:a", "aac", "-b:a", "192k", str(tmp_m4a)], opts)
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_wav.replace(wav)
        tmp_m4a.replace(m4a)
        if want_mp3 and mp3 is not None:
            tmp_mp3.replace(mp3)
        # Keep only the current narration audio hash on disk.
        for child in base.iterdir():
            if child.is_dir() and child.name != audio_hash and not child.name.startswith("."):
                shutil.rmtree(child, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return m4a, wav, mp3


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

    lh = _layout_hash(project, lesson, timeline)
    cached_warnings = _read_layout_cache(project, lh)
    if cached_warnings is not None:
        for w in cached_warnings:
            opts.log("WARNING " + w)
        need_layout = False
    elif not todo:
        for w in layout_issues(project, timeline):  # what Studio's Check panel shows, also for CLI renders
            opts.log("WARNING " + w)
        need_layout = False
    else:
        need_layout = True  # run inside worker 0 of _render_segments to avoid an extra Chromium launch

    opts.log(f"{len(todo)} of {len(active_slides)} slide(s) to render ({fps} fps, {opts.quality}), {len(active_slides) - len(todo)} cached")

    audio_fut: Optional[concurrent.futures.Future] = None
    audio_pool: Optional[concurrent.futures.ThreadPoolExecutor] = None

    def _start_audio_bg() -> None:
        nonlocal audio_fut, audio_pool
        if audio_fut is None:
            audio_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            audio_fut = audio_pool.submit(_prepare_audio, project, opts)

    try:
        if todo:
            nonce = new_nonce()
            page_html = build_page(lesson, timeline, "render", nonce)
            cpus = os.cpu_count() or 2
            todo_frames = sum(frames[i] for i in todo)
            auto_workers = max(1, min(cpus, 6, max(1, (todo_frames + 29) // 30)))
            workers = opts.workers or auto_workers
            asyncio.run(_render_segments(
                project, page_html, nonce, timeline, todo, hashes, frames, seg_dir,
                opts, workers, total, done_cached, fps=fps, crf=crf, preset=preset,
                layout_hash=lh if need_layout else None, on_capture_done=_start_audio_bg,
            ))

        out_dir.mkdir(parents=True, exist_ok=True)
        stem = name or _slug(timeline.get("title") or lesson.title or project.folder.name)
        opts.progress(0.93, "Finalizing audio & video")

        # Prepare normalized audio (instant on cache hit, or already running in background from capture end)
        audio_m4a, audio_wav, audio_mp3 = audio_fut.result() if audio_fut is not None else _prepare_audio(project, opts)
    finally:
        if audio_pool is not None:
            audio_pool.shutdown(wait=True)

    # Subtitles come from the timeline: their form never invalidates a cached segment.
    srt, vtt = out_dir / f"{stem}.srt", out_dir / f"{stem}.vtt"
    atomic_write(srt, subtitles.to_srt(timeline, opts.subtitles))
    atomic_write(vtt, subtitles.to_vtt(timeline, opts.subtitles))

    tmp = out_dir / f".{stem}.tmp"
    tmp.mkdir(exist_ok=True)
    video = out_dir / f"{stem}.mp4"
    thumb = out_dir / f"{stem}.png"
    first_seg = seg_dir / f"{hashes[active_slides[0]]}.mp4"
    first = timeline["slides"][active_slides[0]]
    try:
        lst = tmp / "segments.txt"
        lst.write_text("".join(f"file '{(seg_dir / f'{hashes[i]}.mp4').as_posix()}'\n" for i in active_slides), encoding="utf-8")
        meta = tmp / "chapters.txt"
        meta.write_text(_chapters(timeline), encoding="utf-8")
        opts.progress(0.96, "Joining slides")
        # Single-pass stream-copy concat+mux with cached AAC, in parallel with thumbnail extraction & audio copy.
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_mux = pool.submit(_run, [
                "-f", "concat", "-safe", "0", "-i", str(lst),
                "-i", str(audio_m4a),
                "-f", "ffmetadata", "-i", str(meta),
                "-map", "0:v", "-map", "1:a", "-map_metadata", "2", "-map_chapters", "2",
                "-c", "copy", "-movflags", "+faststart", str(video),
            ], opts)
            f_thumb = pool.submit(_run, [
                "-ss", f"{max(0.0, first['duration'] - 0.2):.3f}", "-i", str(first_seg),
                "-frames:v", "1", "-vf", "scale=1280:-2", str(thumb),
            ], opts)
            wav = out_dir / f"{stem}-narration.wav"
            shutil.copyfile(audio_wav, wav)
            mp3 = None
            if audio_mp3 is not None:
                mp3 = out_dir / f"{stem}-narration.mp3"
                shutil.copyfile(audio_mp3, mp3)
            f_mux.result()
            f_thumb.result()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    res = RenderResult(duration=timeline["duration"], rendered_slides=len(todo),
                       cached_slides=len(active_slides) - len(todo))
    res.files["video"] = video
    res.files["srt"], res.files["vtt"] = srt, vtt
    res.files["wav"] = wav
    if mp3 is not None:
        res.files["mp3"] = mp3
    res.files["thumbnail"] = thumb
    res.seconds = time.time() - t_start
    opts.progress(1.0, "Done")
    return res


async def _render_segments(project: Project, page_html: str, nonce: str, timeline: dict, todo: list[int],
                           hashes: list[str], frames: list[int], seg_dir: Path, opts: RenderOptions,
                           workers: int, total: int, done: int, fps: int = 30, crf: int = 18,
                           preset: str = "veryfast", layout_hash: Optional[str] = None,
                           on_capture_done: Optional[Callable[[], None]] = None) -> None:
    from playwright.async_api import async_playwright

    folder = project.folder
    W, H = timeline["size"]
    scale = max(1.0, opts.height / H)  # capture at least at CSS size, then scale down sharply
    state = {"done": done, "last_report": done}
    cpus = os.cpu_count() or 2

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
        browsers: list = []

        async def open_worker(idx: int):
            _check(opts)
            b = await pw.chromium.launch(args=_CHROMIUM_ARGS)
            browsers.append(b)
            ctx = await b.new_context(viewport={"width": W, "height": H}, device_scale_factor=scale)
            page = await ctx.new_page()
            await page.route("**/*", route)
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            await page.goto(ORIGIN, wait_until="load")
            await page.evaluate("eumolpus.ready")
            if errors:
                raise RenderError("The runtime failed: " + errors[0])
            if idx == 0:
                if layout_hash is not None:
                    report, missing = await page.evaluate("[eumolpus.layoutReport(), eumolpus.missingSlides()]")
                    warnings = layout_messages(report, missing)
                    _write_layout_cache(project, layout_hash, warnings)
                    for w in warnings:
                        opts.log("WARNING " + w)
                else:
                    missing = await page.evaluate("eumolpus.missingSlides()")
                if missing:  # the parser saw these slides but the browser didn't build them: blank frames
                    raise RenderError(f"Slide(s) {', '.join(map(str, missing))} are not part of the page the browser "
                                      "shows (for example inside <noscript>). Move them out.")
            cdp = await ctx.new_cdp_session(page)
            return b, ctx, page, cdp

        close_task: Optional[asyncio.Task] = None

        async def _close_browsers() -> None:
            to_close = list(browsers)
            browsers.clear()
            if to_close:
                await asyncio.gather(*(b.close() for b in to_close), return_exceptions=True)

        try:
            worker_objs = await asyncio.gather(*(open_worker(w) for w in range(workers)))
            _check(opts)

            # 1. Plan unique frames per slide in parallel across all workers inside JS (zero IPC per frame).
            plan_buckets: list[list[list[int]]] = [[] for _ in range(workers)]
            for idx, si in enumerate(todo):
                plan_buckets[idx % workers].append([si, frames[si]])
            plan_results = await asyncio.gather(*(
                worker_objs[w][2].evaluate("([specs, fps]) => eumolpus.planSlides(specs, fps)", [plan_buckets[w], fps])
                for w in range(workers) if plan_buckets[w]
            ))
            plans: dict[int, list[list[int]]] = {}
            for pr in plan_results:
                for k, v in pr.items():
                    plans[int(k)] = v
            _check(opts)

            # 2. Schedule slides heaviest-first (LPT) in small intra-slide chunks so all workers stay busy
            #    (even on single-slide edits) and each slide streams directly into its FFmpeg encoder.
            slide_order = sorted(todo, key=lambda i: len(plans[i]) * 3 + frames[i], reverse=True)
            chunk_queue: asyncio.Queue = asyncio.Queue()
            slide_states: dict[int, dict] = {}
            for si in slide_order:
                runs = plans[si]
                chunks = [runs[k:k + _CHUNK_FRAMES] for k in range(0, len(runs), _CHUNK_FRAMES)]
                slide_states[si] = {
                    "n_chunks": len(chunks),
                    "ready": {},
                    "event": asyncio.Event(),
                    "started": asyncio.Event(),
                    "target": seg_dir / f"{hashes[si]}.mp4",
                    "total_frames": frames[si],
                    "number": timeline["slides"][si]["number"],
                }
                for ci, ch in enumerate(chunks):
                    chunk_queue.put_nowait((si, ci, ch))

            # Bound concurrent FFmpeg encoders and buffered PNG chunks to prevent thread thrashing & RAM spikes.
            enc_sem = asyncio.Semaphore(max(1, min(2, cpus // 2 or 1)))
            buf_sem = asyncio.Semaphore(max(workers * 4, 8))
            vf = f"scale=-2:{opts.height}:flags=lanczos:in_range=pc:out_range=tv,format=yuv420p,fps={fps}"
            exe = ffmpeg_exe()

            async def encoder_task(pos: int, si: int) -> None:
                st = slide_states[si]
                n_total = st["total_frames"]
                n_chunks = st["n_chunks"]
                target: Path = st["target"]
                tmp = target.with_name(target.stem + ".part.mp4")
                proc = None
                try:
                    # Acquire encoder slots strictly in slide_order so an earlier slide can never be starved
                    # behind a later slide waiting on buf_sem.
                    if pos > 0:
                        await slide_states[slide_order[pos - 1]]["started"].wait()
                    while 0 not in st["ready"]:
                        _check(opts)
                        st["event"].clear()
                        if 0 not in st["ready"]:
                            await st["event"].wait()

                    async with enc_sem:
                        st["started"].set()
                        for ci in range(n_chunks):
                            while ci not in st["ready"]:
                                _check(opts)
                                st["event"].clear()
                                if ci not in st["ready"]:
                                    await st["event"].wait()
                            _check(opts)
                            batch = st["ready"].pop(ci)
                            buf_sem.release()
                            is_last_chunk = (ci == n_chunks - 1)
                            if proc is None:
                                first_png = batch[0][0]
                                cap_w, cap_h = struct.unpack(">II", first_png[16:24])
                                proc = await asyncio.create_subprocess_exec(
                                    exe, "-hide_banner", "-loglevel", "error", "-y",
                                    "-f", "avi", "-i", "-",
                                    "-vf", vf,
                                    "-color_range", "tv", "-colorspace", "bt709",
                                    "-color_primaries", "bt709", "-color_trc", "bt709",
                                    "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
                                    "-tune", "stillimage", "-g", str(fps * 4),
                                    "-frames:v", str(n_total), "-movflags", "+faststart", str(tmp),
                                    stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                )
                                proc.stdin.write(_avi_header(cap_w, cap_h, fps, n_total))
                            proc.stdin.write(_avi_batch_bytes(batch, is_last_chunk))
                            await proc.stdin.drain()
                        proc.stdin.close()
                        err_task = asyncio.create_task(proc.stderr.read())
                        while True:
                            try:
                                rc = await asyncio.wait_for(proc.wait(), timeout=0.2)
                                break
                            except asyncio.TimeoutError:
                                _check(opts)
                        err = await err_task
                        if rc != 0:
                            raise RenderError(f"FFmpeg failed on slide {st['number']}: {err.decode()[-600:]}")
                        tmp.replace(target)
                except BaseException:
                    st["started"].set()
                    # Release any remaining buffered chunks for this slide so capture workers never block on cancel.
                    while st["ready"]:
                        st["ready"].popitem()
                        buf_sem.release()
                    if proc is not None and proc.returncode is None:
                        proc.kill()
                        await proc.wait()
                    tmp.unlink(missing_ok=True)
                    raise

            async def capture_worker(w_idx: int) -> None:
                _, _, page, cdp = worker_objs[w_idx]
                while True:
                    _check(opts)
                    try:
                        si, ci, ch = chunk_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                    await buf_sem.acquire()
                    start = timeline["slides"][si]["start"]
                    slide_num = timeline["slides"][si]["number"]
                    batch: list[tuple[bytes, int]] = []
                    try:
                        for f, cnt in ch:
                            _check(opts)
                            await page.evaluate("t => eumolpus.seek(t)", start + f / fps)
                            shot = await cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True})
                            batch.append((base64.b64decode(shot["data"]), cnt))
                            state["done"] += cnt
                            if state["done"] - state["last_report"] >= 15:
                                state["last_report"] = state["done"]
                                opts.progress(0.1 + 0.82 * state["done"] / max(total, 1), f"Rendering slide {slide_num}")
                    except BaseException:
                        buf_sem.release()
                        raise
                    st = slide_states[si]
                    st["ready"][ci] = batch
                    st["event"].set()

            enc_tasks = [asyncio.create_task(encoder_task(pos, si)) for pos, si in enumerate(slide_order)]
            cap_tasks = [asyncio.create_task(capture_worker(w)) for w in range(workers)]
            try:
                await asyncio.gather(*cap_tasks)
                # Close browsers immediately and start audio normalization while final FFmpeg tail finishes.
                close_task = asyncio.create_task(_close_browsers())
                if on_capture_done is not None:
                    on_capture_done()
                await asyncio.gather(*enc_tasks)
            except BaseException:
                for task in (*cap_tasks, *enc_tasks):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*cap_tasks, *enc_tasks, return_exceptions=True)
                raise
        finally:
            if close_task is not None:
                await close_task
            else:
                await _close_browsers()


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
            browser = await pw.chromium.launch(args=_CHROMIUM_ARGS)
            try:
                ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=scale)
                page = await ctx.new_page()
                await page.route("**/*", route)
                await page.goto(ORIGIN, wait_until="load")
                await page.evaluate("eumolpus.ready")
                return await use(page)
            finally:
                await browser.close()

    return asyncio.run(run())


def snapshots(project: Project, timeline: dict, shots: list[tuple[float, Path]], width: int = 640) -> list[Path]:
    """Still frames (PNG) at several times, in one browser session: thumbnails of the lesson and its slides."""
    if not shots:
        return []
    snapshots_multi(project, timeline, [(width, shots)])
    return [target for _, target in shots]


def snapshots_multi(project: Project, timeline: dict, groups: list[tuple[int, list[tuple[float, Path]]]]) -> None:
    """Capture multiple `(width, [(t, path), ...])` groups in a single Chromium session using CDP."""
    groups = [(w, s) for w, s in groups if s]
    if not groups:
        return
    W, H = timeline["size"]

    async def use(page):
        cdp = await page.context.new_cdp_session(page)
        cur_w = None
        for width, shots in groups:
            if width != cur_w:
                await cdp.send("Emulation.setDeviceMetricsOverride", {
                    "width": W, "height": H, "deviceScaleFactor": width / W, "mobile": False,
                })
                cur_w = width
            for t, target in shots:
                await page.evaluate("t => eumolpus.seek(t)", t)
                target.parent.mkdir(parents=True, exist_ok=True)
                shot = await cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True})
                target.write_bytes(base64.b64decode(shot["data"]))

    _with_page(project, timeline, use, groups[0][0] / W)


def layout_issues(project: Project, timeline: dict) -> list[str]:
    """The layout report of the real page (what Studio's Check panel shows), as warnings: elements outside the
    stage or cut off, tiny text, text at the edge, and slides the browser didn't build."""
    lesson = project.lesson()
    lh = _layout_hash(project, lesson, timeline)
    cached = _read_layout_cache(project, lh)
    if cached is not None:
        return cached

    async def use(page):
        return await page.evaluate("[eumolpus.layoutReport(), eumolpus.missingSlides()]")

    report, missing = _with_page(project, timeline, use)
    warnings = layout_messages(report, missing)
    _write_layout_cache(project, lh, warnings)
    return warnings
