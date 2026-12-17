"""Eumolpus Studio: the HTTP API and the web app.

All state lives in the data folder (see library.py). The API binds to localhost in the Docker
image's compose file; nothing here talks to the internet.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
import os
import shutil
import tempfile
import threading
import time
import wave
from contextlib import contextmanager
from pathlib import Path
from typing import List, Optional

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .. import __version__, models
from ..check import check, check_source, timing_issues
from ..edit import EditError, apply
from ..lesson import LessonError
from ..page import build_page, csp, new_nonce, runtime_file
from ..project import read_lexicon, write_lexicon
from ..render import (
    RenderError,
    RenderOptions,
    lesson_file,
    referenced_files,
    render,
    snapshot,
    snapshots,
    snapshots_multi,
)
_ORIG_SNAPSHOT = snapshot
_ORIG_SNAPSHOTS = snapshots
from ..terms import describe, find_terms, unreviewed
from ..timeline import apply_lexicon
from ..tts import Engine, FakeEngine
from .jobs import EventBus, JobContext, JobManager
from .library import Library, LibraryError, Package, UserSettings, read_upload

STATIC = Path(__file__).with_name("static")
HEIGHTS = {720: "720p", 1080: "1080p", 2160: "4K"}
SLIDE_THUMB_WIDTH = 384

# Studio drives the preview over postMessage, so its iframe runs sandboxed without allow-same-origin: the lesson
# gets an opaque origin and can never reach Studio's pages or API. The bridge accepts messages only from the
# parent window at the Studio origin, and only these: init {t, key} (answered by ready {css, layout, rect}),
# seek {t, key, measure}, highlight {key} (both answered by rect {rect} when asked). It sends select {key} on a
# click and key {...} on a key press, so Space, arrows and Ctrl+Z keep working with the preview focused.
PREVIEW_BRIDGE = """(() => {
  if (window.parent === window) return;
  const studio = new URL(location.href).origin;
  const rt = () => window.eumolpus;
  const send = (msg) => parent.postMessage(Object.assign({ eumolpus: 1 }, msg), studio);
  const rect = (key) => { try { return rt().rectOf ? rt().rectOf(key) : null; } catch (e) { return null; } };
  const show = (m) => { rt().seek(m.t); rt().highlight(m.key); };
  window.addEventListener('message', async (e) => {
    const m = e.data;
    if (e.source !== parent || e.origin !== studio || !m || m.eumolpus !== 1 || !rt()) return;
    if (m.type === 'init') {
      await rt().ready;
      show(m);
      send({ type: 'ready', css: rt().cssAnimations(), layout: rt().layoutReport(), rect: rect(m.key) });
    } else if (m.type === 'seek') {
      show(m);
      if (m.measure) send({ type: 'rect', rect: rect(m.key) });
    } else if (m.type === 'highlight') {
      rt().highlight(m.key);
      send({ type: 'rect', rect: rect(m.key) });
    }
  });
  document.addEventListener('click', (e) => {
    e.preventDefault();
    if (rt()) send({ type: 'select', key: rt().elementAt(e.clientX, e.clientY) });
  });
  document.addEventListener('dblclick', (e) => {
    e.preventDefault();
    if (!rt() || !rt().editableInfo) return;
    const key = rt().elementAt(e.clientX, e.clientY);
    const info = rt().editableInfo(key);
    if (info) send({ type: 'editText', ...info });
  });
  // Keys Studio uses must not scroll or navigate the frame.
  const OWN = new Set([' ', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown', 'Backspace']);
  document.addEventListener('keydown', (e) => {
    if (OWN.has(e.key) || ((e.ctrlKey || e.metaKey) && /^[zy]$/i.test(e.key))) e.preventDefault();
    send({ type: 'key', key: e.key, code: e.code, ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey,
           altKey: e.altKey });
  });
})();"""


def with_bridge(page: str, nonce: str) -> str:
    """The preview page with PREVIEW_BRIDGE right after the runtime script (which defines window.eumolpus)."""
    tag = f'<script nonce="{nonce}">{PREVIEW_BRIDGE}</script>'
    i = page.find(f'<script nonce="{nonce}" src=')
    j = page.find("</script>", i) if i >= 0 else -1
    return page[:j + 9] + tag + page[j + 9:] if j >= 0 else page + tag


_NARRATION_RE = re.compile(r"<aside\b[^>]*\bdata-narration\b.*?</aside>", re.S | re.I)
_DATA_ATTR_RE = re.compile(r"\sdata-[\w-]+(?:=(?:\"[^\"]*\"|'[^']*'|[^\s>]+))?")


def visual_key(source: str) -> str:
    """What the slides look like, without narration and timing: slide thumbnails stay valid while only those change."""
    text = _DATA_ATTR_RE.sub("", _NARRATION_RE.sub("", source))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def atomic_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


def lower_priority() -> None:
    """Run the calling thread, and the Chromium and FFmpeg processes it starts, at a lower CPU priority.

    A render keeps every core busy for minutes; at normal priority, Studio itself, playback and
    Kokoro would have to fight it for the CPU. Linux only (that's where the Docker image runs).
    """
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
    except (AttributeError, OSError):
        pass


def create_app(home: Path, engine: Engine) -> FastAPI:
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    lib = Library(home)
    bus = EventBus()
    jobs = JobManager(home / "eumolpus.db", bus)
    app = FastAPI(title="Eumolpus Studio", version=__version__, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.library, app.state.jobs, app.state.bus = lib, jobs, bus
    active_speaking: dict[str, dict] = {}
    speaking_lock = threading.Lock()
    app.state.active_speaking = active_speaking

    if hasattr(engine, "prepare"):
        def _warmup() -> None:
            try:
                engine.prepare(lib.settings().voice)
            except Exception:  # noqa: BLE001 - missing model is reported on /api/status, never crashes startup
                pass

        threading.Thread(target=_warmup, name="eumolpus-tts-warmup", daemon=True).start()

    # --- helpers -----------------------------------------------------------------------------
    def fail(e: Exception, status: int = 400):
        raise HTTPException(status, str(e))

    async def body(request: Request, optional: bool = False) -> dict:
        """The request's JSON object; 400 for anything else. `optional`: an empty body means {}."""
        raw = await request.body()
        if optional and not raw.strip():
            return {}
        try:
            d = json.loads(raw)
        except ValueError:  # also UnicodeDecodeError
            raise HTTPException(400, "Invalid JSON") from None
        if not isinstance(d, dict):
            raise HTTPException(400, "Expected a JSON object")
        return d

    def project(lesson_id: str):
        try:
            return lib.project(lesson_id)
        except LibraryError as e:
            raise HTTPException(404, str(e)) from e

    def lesson_state(lesson_id: str) -> dict:
        p = project(lesson_id)
        source = p.source()
        try:
            lesson = p.lesson(source)
        except LessonError as e:
            return {"error": str(e)}
        lexicon = p.lexicon()
        issues = check(lesson, p.folder).to_json()
        tl = p.cached_timeline(engine, source=source, lexicon=lexicon)
        if tl:
            issues += [i.__dict__ for i in timing_issues(tl)]
        voice = lesson.setting(None, "voice") or lib.settings().voice
        open_terms = unreviewed(find_terms(lesson, voice=voice, acronyms_only=True), lexicon)
        if open_terms:
            names = ", ".join(t.text for t in open_terms[:6]) + (", …" if len(open_terms) > 6 else "")
            issues.append({"level": "warning", "slide": None, "line": None, "key": None, "kind": "terms",
                           "message": f"{len(open_terms)} acronym(s) without a pronunciation decision: {names}. "
                                      "Check how Kokoro says them in the Words tab."})
        live_narrate = _active_narrating(lesson_id)
        pack_dir = p.state / "direction-pack"
        return {
            "meta": lib.meta(lesson_id), "issues": issues, "timeline": tl,
            "staleTimeline": p.last_timeline() if tl is None and live_narrate is not None else None,
            "history": lib.history(lesson_id).can(),
            "narrating": live_narrate,
            "narrateError": None if tl else narrate_error(lesson_id, p, source=source, lexicon=lexicon),
            "size": list(lesson.size), "fps": lesson.fps, "voice": lesson.setting(None, "voice"), "speed": lesson.setting(None, "speed"),
            "transition": lesson.setting(None, "transition"),
            "slideThumbs": slide_thumbs(lesson_id, p, tl, source=source),
            "hasFiles": bool(referenced_files(p.folder, lesson)),
            "transitionDuration": lesson.setting(None, "transition-duration"),
            "hasDirectionPack": (pack_dir / "deck-brief.json").is_file(),
        }

    def thumbs_manifest(p) -> dict:
        try:
            return json.loads((p.state / "slides" / "index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def slide_thumbs(lesson_id: str, p, tl: Optional[dict], source: Optional[str] = None) -> Optional[int]:
        """Version of the slide thumbnails (for cache-busting URLs); starts a job when they are missing or out of date."""
        m = thumbs_manifest(p)
        if tl and (m.get("key") != visual_key(p.source() if source is None else source) or m.get("count") != len(tl["slides"])):
            if not (jobs.active(lesson_id, "thumbs") or jobs.active(lesson_id, "narrate")):
                jobs.submit("thumbs", lesson_id)
        return m.get("version") if m.get("ok") else None

    def make_thumbs(p, tl: dict, lesson_thumb: bool) -> None:
        """The library thumbnail and one picture per slide (its last frame, with every step shown)."""
        key = visual_key(p.source())
        folder = p.state / "slides"
        shots = [(s["start"] + max(s["duration"] - 0.05, 0), folder / f"{i + 1}.png") for i, s in enumerate(tl["slides"])]
        ok = False
        if snapshots is _ORIG_SNAPSHOTS and snapshot is _ORIG_SNAPSHOT:
            groups = [(SLIDE_THUMB_WIDTH, shots)]
            if lesson_thumb and tl["slides"]:
                first = tl["slides"][0]
                groups.append((640, [(first["start"] + max(first["duration"] - 0.05, 0), p.state / "thumbnail.png")]))
            try:
                snapshots_multi(p, tl, groups)
                ok = True
            except Exception as e:  # noqa: BLE001 - missing thumbnails must not fail the job
                print(f"slide thumbnails failed: {e}")
        else:
            try:
                snapshots(p, tl, shots, SLIDE_THUMB_WIDTH)
                ok = True
            except Exception as e:  # noqa: BLE001 - missing thumbnails must not fail the job
                print(f"slide thumbnails failed: {e}")
            if lesson_thumb:
                try:
                    first = tl["slides"][0]
                    snapshot(p, tl, first["start"] + first["duration"] - 0.05, p.state / "thumbnail.png", 640)
                except Exception as e:  # noqa: BLE001
                    print(f"thumbnail failed: {e}")
        folder.mkdir(parents=True, exist_ok=True)
        atomic_json(folder / "index.json", {"key": key, "count": len(tl["slides"]), "ok": ok, "version": int(time.time() * 1000)})

    # The error of the last failed narrate job, per lesson: (inputs hash it failed for, message).
    # While it is for the current inputs, GET must not start another job (that would loop forever).
    narrate_errors: dict[str, tuple[str, str]] = {}

    def narrate_error(lesson_id: str, p=None, source: Optional[str] = None,
                      lexicon: Optional[dict[str, str]] = None) -> Optional[str]:
        e = narrate_errors.get(lesson_id)
        if not e:
            return None
        p = p or project(lesson_id)
        try:
            src = p.source() if source is None else source
            return e[1] if e[0] == p.inputs_hash(src, engine, lexicon=lexicon) else None
        except OSError:
            return None

    def _job_json(job):
        return job.to_json() if job else None

    def _active_narrating(lesson_id: str) -> Optional[dict]:
        """The active narrate job, or a live inline narration (edit/undo/redo/restore/upload) in Job shape."""
        job = _job_json(jobs.active(lesson_id, "narrate"))
        if job:
            return job
        with speaking_lock:
            snap = active_speaking.get(lesson_id)
            if not snap:
                return None
            out = dict(snap)
        now = time.time()
        out["elapsed"] = round(max(0.0, now - out["started"]), 2) if out.get("started") else 0.0
        out["remaining"] = max(0.0, round(out["eta"] - now, 2)) if out.get("eta") is not None else None
        return out

    def ensure_narrated(lesson_id: str) -> Optional[dict]:
        """The current timeline, or None after starting a narrate job."""
        p = project(lesson_id)
        tl = p.cached_timeline(engine)
        if tl:
            return tl
        with speaking_lock:
            inline = lesson_id in active_speaking
        if not inline and not jobs.active(lesson_id, "narrate") and not narrate_error(lesson_id, p):
            jobs.submit("narrate", lesson_id)
        return None

    def changed(lesson_id: str) -> None:
        bus.publish({"type": "lesson", "id": lesson_id})

    @contextmanager
    def speaking_session(lesson_id: str):
        """Track an inline narration (edit, undo, redo, restore, upload) so reloads and other tabs see it too."""
        started = time.time()
        with speaking_lock:
            active_speaking[lesson_id] = {
                "id": f"speaking-{lesson_id}", "lesson": lesson_id, "kind": "narrate", "status": "running",
                "progress": 0.0, "message": "Checking what changed…", "error": None, "result": None,
                "created": started, "started": started, "finished": None, "eta": None,
                "remaining": None, "elapsed": 0.0, "params": "{}",
            }

        def report(st) -> None:
            now = time.time()
            rem = None if st.eta is None else max(0.0, round(st.eta, 2))
            eta_ts = None if st.eta is None else round(now + st.eta, 1)
            elapsed = round(max(0.0, now - started), 2)
            with speaking_lock:
                if st.done:
                    active_speaking.pop(lesson_id, None)
                elif lesson_id in active_speaking:
                    active_speaking[lesson_id].update(
                        progress=round(st.fraction, 4), message=st.message, eta=eta_ts,
                        remaining=rem, elapsed=elapsed,
                    )
            bus.publish({"type": "speaking", "id": lesson_id, "message": st.message,
                         "progress": round(st.fraction, 4),
                         "passages": st.passages, "spoken": st.spoken, "slides": st.slides, "done": st.done,
                         "remaining": rem, "elapsed": elapsed, "eta": eta_ts})

        try:
            yield report
        finally:
            with speaking_lock:
                active_speaking.pop(lesson_id, None)

    # --- jobs ----------------------------------------------------------------------------------
    def run_narrate(ctx: JobContext) -> dict:
        p = lib.project(ctx.lesson)
        source = p.source()
        m = thumbs_manifest(p)
        # Visuals didn't change (e.g. lexicon or default voice edit): skip re-taking slide pictures.
        vkey = visual_key(source)
        thumbs_ok = bool(m.get("ok") and m.get("key") == vkey and (p.state / "thumbnail.png").is_file())
        scale = 1.0 if thumbs_ok else 0.95
        try:
            tl = p.narrate(engine, progress=lambda st: ctx.progress(scale * st.fraction, st.message, st.eta),
                           cancel=ctx.cancel)
        except Exception as e:  # noqa: BLE001 - remember why, for the lesson state
            if not ctx.cancel.is_set():
                narrate_errors[ctx.lesson] = (p.inputs_hash(source, engine), str(e) or type(e).__name__)
            raise
        narrate_errors.pop(ctx.lesson, None)
        if not (thumbs_ok and m.get("count") == len(tl["slides"])):
            ctx.progress(0.97, "Slide pictures")
            make_thumbs(p, tl, lesson_thumb=True)
        changed(ctx.lesson)
        return {"duration": tl["duration"], "synthesized": tl.get("synthesized", 0)}

    def run_render(ctx: JobContext) -> dict:
        lower_priority()
        p = lib.project(ctx.lesson)
        height = int(ctx.params.get("height", 1080))
        subs = ctx.params.get("subtitles", "written")
        fps = ctx.params.get("fps")
        fps = int(fps) if fps is not None else None
        quality = ctx.params.get("quality", "standard")
        rid = time.strftime("%Y%m%d-%H%M%S") + f"-{HEIGHTS.get(height, height)}"
        out = p.state / "renders" / rid
        try:
            res = render(p, engine, out, RenderOptions(height=height, subtitles=subs, fps=fps, quality=quality,
                                                       cancel=ctx.cancel, progress=ctx.progress))
        except BaseException:
            shutil.rmtree(out, ignore_errors=True)
            raise
        used_fps = fps or p.lesson().fps
        info = {"id": rid, "height": height, "fps": used_fps, "quality": quality, "subtitles": subs,
                "created": time.time(), "duration": res.duration,
                "seconds": round(res.seconds, 1), "rendered": res.rendered_slides, "cached": res.cached_slides,
                "files": {k: v.name for k, v in res.files.items()},
                "sizes": {k: v.stat().st_size for k, v in res.files.items()}}
        (out / "render.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        shutil.copyfile(res.files["thumbnail"], p.state / "thumbnail.png")
        changed(ctx.lesson)
        return info

    def run_thumbs(ctx: JobContext) -> dict:
        p = lib.project(ctx.lesson)
        tl = p.cached_timeline(engine)
        if not tl:
            return {"skipped": True}
        ctx.progress(0.2, "Slide pictures")
        make_thumbs(p, tl, lesson_thumb=not (p.state / "thumbnail.png").is_file())
        changed(ctx.lesson)
        return {"slides": len(tl["slides"])}

    jobs.register("narrate", run_narrate)
    jobs.register("thumbs", run_thumbs)
    jobs.register("render", run_render, lane="render")

    # --- status and settings -----------------------------------------------------------------
    @app.get("/api/status")
    def status():
        if isinstance(engine, FakeEngine):
            tts = {"ok": True, "text": "Test voice (EUMOLPUS_FAKE_TTS)", "detail": ""}
        else:
            st = models.status()
            tts = {"ok": st.ok, "text": st.text, "detail": st.detail}
        from ..render import ffmpeg_exe

        try:
            ffmpeg = bool(ffmpeg_exe())
        except RenderError:
            ffmpeg = False
        return {"version": __version__, "tts": tts, "ffmpeg": ffmpeg, "home": str(home)}

    @app.get("/api/voices")
    def voices():
        return [{"id": k, "name": v} for k, v in models.VOICES.items()]

    @app.get("/api/settings")
    def get_settings():
        s = lib.settings()
        return {"voice": s.voice, "speed": s.speed}

    @app.put("/api/settings")
    async def put_settings(request: Request):
        d = await body(request)
        voice = d.get("voice", "af_heart")
        if not isinstance(voice, str) or voice not in models.VOICES:
            raise HTTPException(400, "Unknown voice.")
        try:
            speed = float(d.get("speed", 1.0))
        except (TypeError, ValueError):
            raise HTTPException(400, "Speed must be a number.") from None
        if not 0.5 <= speed <= 2.0:
            raise HTTPException(400, "Speed must be from 0.5 to 2.")
        lib.save_settings(UserSettings(voice, speed))
        return get_settings()

    def _lexicon_path(lesson_id: Optional[str]) -> Path:
        return (project(lesson_id).folder / "lexicon.txt") if lesson_id else lib.lexicon_path

    @app.get("/api/lexicon")
    def get_lexicon(lesson: Optional[str] = None):
        return {"entries": read_lexicon(_lexicon_path(lesson))}

    @app.put("/api/lexicon")
    async def put_lexicon(request: Request, lesson: Optional[str] = None):
        d = await body(request)
        entries = d.get("entries")
        if not isinstance(entries, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in entries.items()):
            raise HTTPException(400, "entries must map words to pronunciations.")
        clean = {}
        for k, v in entries.items():
            k, v = " ".join(k.split()), " ".join(v.split())
            if not k or not v:
                continue
            if "\n" in k or len(k) > 60 or len(v) > 120:  # "=" is fine: the file escapes it (project._esc)
                raise HTTPException(400, f"Invalid entry for {k!r}.")
            clean[k] = v
        write_lexicon(_lexicon_path(lesson), clean)
        for lid in ([lesson] if lesson else lib.ids()):
            changed(lid)
        return {"entries": clean}

    @app.post("/api/listen")
    async def listen(request: Request):
        d = await body(request)
        text = str(d.get("text", "")).strip()[:400]
        voice = d.get("voice") or lib.settings().voice
        if not text or not isinstance(voice, str) or voice not in models.VOICES:
            raise HTTPException(400, "text and a known voice are required.")
        try:
            speed = min(2.0, max(0.5, float(d.get("speed") or lib.settings().speed)))
        except (TypeError, ValueError):
            speed = 1.0
        lex = read_lexicon(lib.lexicon_path)
        decimal = "."
        if d.get("lesson"):
            if not isinstance(d["lesson"], str):
                raise HTTPException(400, "lesson must be a lesson id.")
            p = project(d["lesson"])
            for k, v in read_lexicon(p.folder / "lexicon.txt").items():
                for old in [x for x in lex if x.lower() == k.lower()]:
                    del lex[old]
                lex[k] = v
            try:
                decimal = "," if p.lesson().setting(None, "decimal", ".") == "," else "."
            except LessonError:
                pass
        if isinstance(d.get("lexicon"), dict):
            for k, v in d["lexicon"].items():
                if isinstance(k, str) and isinstance(v, str) and v:
                    for old in [x for x in lex if x.lower() == k.lower()]:
                        del lex[old]
                    lex[k] = v
        spoken, _ = apply_lexicon(text, lex, decimal=decimal)
        syn = await run_in_threadpool(engine.synthesize, spoken, voice, speed)
        return Response(_wav_bytes(syn.audio, engine.sample_rate), media_type="audio/wav")

    # --- library -------------------------------------------------------------------------------
    @app.get("/api/lessons")
    def list_lessons():
        out = []
        for lid in lib.ids():
            p = lib.project(lid)
            meta = lib.meta(lid)
            tl_path = p.state / "timeline.json"
            info = {"slides": None, "duration": None}
            try:
                tl = json.loads(tl_path.read_text(encoding="utf-8"))
                info = {"slides": len(tl["slides"]), "duration": tl["duration"]}
            except (OSError, ValueError, KeyError):
                try:
                    info["slides"] = len(p.lesson().slides)
                except (OSError, LessonError):
                    pass
            renders = _renders(p)
            out.append({**meta, **info, "thumbnail": (p.state / "thumbnail.png").is_file(),
                        "lastRender": renders[0] if renders else None,
                        "busy": _job_json(jobs.active(lid, "render")) or _active_narrating(lid)})
        out.sort(key=lambda m: m.get("updated", 0), reverse=True)
        return out

    @app.post("/api/lessons")
    async def create_lesson(file: UploadFile = File(...)):
        try:  # file.file is spooled to disk by Starlette: a large zip is never read into memory whole
            pkg = await run_in_threadpool(read_upload, file.filename or "lesson.html", file.file)
            lesson_id = await run_in_threadpool(lib.create, pkg)
        except LibraryError as e:
            fail(e)
        jobs.submit("narrate", lesson_id)
        changed(lesson_id)
        return {"id": lesson_id}

    @app.post("/api/lessons/import-deck")
    async def import_deck(
        pptx: Optional[UploadFile] = File(None),
        pdf: Optional[UploadFile] = File(None),
        fonts: List[UploadFile] = File(default=[]),
        mode: str = Form("hybrid"),
    ):
        """Import a PowerPoint (.pptx), PDF (.pdf), or PPTX+PDF pair and build the Studio Direction Pack."""
        from ..deck import (
            PdfError,
            PptxError,
            build_direction_pack,
            convert_pdf,
            convert_pptx,
            hybrid_upgrade_pptx,
        )
        from ..preview import PreviewUnavailable, preview as render_preview
        from ..review import estimate

        if pptx is None and pdf is None:
            raise HTTPException(400, "Attach at least a PowerPoint (.pptx) or PDF (.pdf) file.")
        if mode not in ("hybrid", "exact-ooxml", "pdf-cinema"):
            raise HTTPException(400, "mode must be 'hybrid', 'exact-ooxml', or 'pdf-cinema'.")
        if pptx is not None:
            ext = Path(pptx.filename or "").suffix.lower()
            if ext in (".ppt", ".pps", ".key", ".odp"):
                raise HTTPException(400, f"{pptx.filename} is not a .pptx file. Save it as .pptx in PowerPoint first.")
            if ext != ".pptx":
                raise HTTPException(400, "PowerPoint upload must be a .pptx file.")
        if pdf is not None:
            ext = Path(pdf.filename or "").suffix.lower()
            if ext not in (".pdf", ".zip"):
                raise HTTPException(400, "PDF upload must be a .pdf file (or a .zip of slide PNGs).")

        def _run_import() -> dict:
            with tempfile.TemporaryDirectory(prefix="eumolpus-deck-") as tmp:
                tdir = Path(tmp)
                out_dir = tdir / "converted"
                pptx_path = None
                pdf_path = None
                fonts_dir = None

                if pptx is not None:
                    pptx_path = tdir / (Path(pptx.filename or "deck.pptx").name or "deck.pptx")
                    with open(pptx_path, "wb") as f:
                        shutil.copyfileobj(pptx.file, f)
                if pdf is not None:
                    pdf_path = tdir / (Path(pdf.filename or "deck.pdf").name or "deck.pdf")
                    with open(pdf_path, "wb") as f:
                        shutil.copyfileobj(pdf.file, f)
                if fonts:
                    fonts_dir = tdir / "fonts"
                    fonts_dir.mkdir(parents=True, exist_ok=True)
                    for ff in fonts:
                        fname = Path(ff.filename or "").name
                        if fname and Path(fname).suffix.lower() in (".ttf", ".otf", ".woff", ".woff2"):
                            with open(fonts_dir / fname, "wb") as out_f:
                                shutil.copyfileobj(ff.file, out_f)

                fallback_slides: List[int] = []
                base_images: dict[int, Path] = {}
                pdf_attached = False

                if mode == "pdf-cinema" or (pptx_path is None and pdf_path is not None):
                    if pdf_path is None:
                        raise HTTPException(400, "PDF file is required for pdf-cinema mode.")
                    res = convert_pdf(pdf_path, out_dir)
                    pdf_attached = True
                    for s in res.slides:
                        p_img = out_dir / "media" / f"pdf-slide-{s.number:02d}.png"
                        if p_img.is_file():
                            base_images[s.number] = p_img
                else:
                    assert pptx_path is not None
                    res = convert_pptx(pptx_path, out_dir, fonts_dir)
                    if pdf_path is not None:
                        try:
                            ref_imgs, fallback_slides = hybrid_upgrade_pptx(
                                res, pdf_path, out_dir, auto_fallback=(mode == "hybrid")
                            )
                            base_images = {i: p for i, p in enumerate(ref_imgs, 1)}
                            pdf_attached = True
                        except PdfError as e:
                            res.warnings.append(f"Attached PDF could not be rasterized ({e}); using OOXML slides.")

                # Package converted HTML + media/ into a Studio Library lesson
                html_src = res.html_path.read_text(encoding="utf-8")
                files: dict[str, bytes] = {}
                media_root = out_dir / "media"
                if media_root.is_dir():
                    for mf in sorted(media_root.rglob("*")):
                        if mf.is_file():
                            files[mf.relative_to(out_dir).as_posix()] = mf.read_bytes()
                src_name = (pptx_path or pdf_path).stem if (pptx_path or pdf_path) else "deck"
                pkg = Package(f"{src_name}.html", html_src, files)
                lesson_id = lib.create(pkg)
                proj = lib.project(lesson_id)

                # When no PDF renders are present, try real Chromium frames for crisp annotated maps
                if not base_images:
                    try:
                        l_obj = proj.lesson()
                        est_tl = estimate(l_obj)
                        pv_dir = tdir / "pv"
                        pv = render_preview(l_obj, est_tl, proj.folder, pv_dir, width=960, per_slide=1, keep_frames=True)
                        for sh in pv.shots:
                            if sh.path.is_file():
                                base_images[sh.slide] = sh.path
                    except (PreviewUnavailable, Exception):
                        pass

                # Build Direction Pack directly inside the lesson's .eumolpus/direction-pack folder
                pack_dir = proj.state / "direction-pack"
                shutil.rmtree(pack_dir, ignore_errors=True)
                # Point res.html_path to the live lesson HTML so lesson-skeleton.html matches byte-for-byte
                res.html_path = proj.folder / "lesson.html"
                title = lib.meta(lesson_id).get("title") or src_name
                pack = build_direction_pack(
                    res, pack_dir, base_images=base_images, fallback_slides=fallback_slides,
                    pdf_attached=pdf_attached, lesson_title=title,
                )
                lib.touch(
                    lesson_id,
                    sourceKind=res.source_kind,
                    pdfAttached=pdf_attached,
                    fallbackSlides=fallback_slides,
                    deckWarnings=res.warnings,
                    deckFonts=res.fonts,
                    hasDirectionPack=True,
                )
                return {
                    "id": lesson_id,
                    "title": title,
                    "slides": len(res.slides),
                    "sourceKind": res.source_kind,
                    "pdfAttached": pdf_attached,
                    "fallbackSlides": fallback_slides,
                    "warnings": res.warnings,
                    "fonts": res.fonts,
                    "hasOverview": bool(pack.get("overview_path")),
                }

        try:
            info = await run_in_threadpool(_run_import)
        except (PptxError, PdfError, LibraryError, LessonError) as e:
            fail(e)
        jobs.submit("narrate", info["id"])
        changed(info["id"])
        return info

    @app.get("/api/lessons/{lesson_id}/direction-pack")
    def get_direction_pack(lesson_id: str):
        p = project(lesson_id)
        pack_dir = p.state / "direction-pack"
        brief_path = pack_dir / "deck-brief.json"
        if not brief_path.is_file():
            return {"available": False}
        brief = json.loads(brief_path.read_text(encoding="utf-8"))
        prompt_path = pack_dir / "copilot-prompt.txt"
        prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else ""
        slides_summary = [
            {
                "number": s["number"],
                "title": s["title"],
                "source": s.get("source", "pptx"),
                "clusters": len(s.get("clusters", [])),
                "connections": len(s.get("connections", [])),
                "hasAnimations": bool(s.get("anim_steps")),
                "comments": len(s.get("comments", [])),
            }
            for s in brief.get("slides", [])
        ]
        return {
            "available": True,
            "sourceKind": brief.get("source_kind", "pptx"),
            "pdfAttached": bool(brief.get("pdf_attached")),
            "fallbackSlides": brief.get("pdf_fallback_slides", []),
            "fonts": brief.get("fonts", []),
            "warnings": brief.get("warnings", []),
            "themeColors": brief.get("theme_colors", {}),
            "slides": slides_summary,
            "hasOverview": (pack_dir / "slides-annotated.png").is_file(),
            "prompt": prompt,
        }

    @app.get("/api/lessons/{lesson_id}/direction-pack/download")
    def download_direction_pack(lesson_id: str, file: str = "zip", slide: Optional[int] = None):
        p = project(lesson_id)
        pack_dir = p.state / "direction-pack"
        if not pack_dir.is_dir():
            raise HTTPException(404, "No Direction Pack available for this lesson.")
        if slide is not None:
            mp = pack_dir / "maps" / f"slide-{int(slide):02d}.png"
            if not mp.is_file():
                raise HTTPException(404, f"No annotated map for slide {slide}.")
            return FileResponse(mp, media_type="image/png", headers={"Cache-Control": "no-cache"})
        mapping = {
            "zip": (pack_dir / "direction-pack.zip", "application/zip", f"{lesson_id}-direction-pack.zip", True),
            "brief": (pack_dir / "deck-brief.json", "application/json", "deck-brief.json", True),
            "map": (pack_dir / "slides-annotated.png", "image/png", "slides-annotated.png", False),
            "starter": (pack_dir / "starter-plan.json", "application/json", "starter-plan.json", True),
            "prompt": (pack_dir / "copilot-prompt.txt", "text/plain; charset=utf-8", "copilot-prompt.txt", True),
            "skeleton": (pack_dir / "lesson-skeleton.html", "text/html; charset=utf-8", "lesson-skeleton.html", True),
        }
        entry = mapping.get(file)
        if entry is None:
            raise HTTPException(400, "Unknown Direction Pack file.")
        path, media_type, fname, as_attach = entry
        if not path.is_file():
            raise HTTPException(404, f"{fname} is not available for this lesson.")
        headers = {"Cache-Control": "no-cache"}
        if as_attach:
            headers["Content-Disposition"] = f'attachment; filename="{fname}"'
        return FileResponse(path, media_type=media_type, headers=headers)

    @app.post("/api/lessons/{lesson_id}/apply-plan")
    async def apply_direction_plan(lesson_id: str, request: Request):
        """Compile a Copilot beat/cluster plan.json onto this lesson, validate DESIGN KEPT + ORDER OK, and stage or apply."""
        from ..deck import PlanError, apply as apply_plan, validate_order, verify as verify_design

        p = project(lesson_id)
        d = await body(request)
        raw_plan = d.get("plan")
        if isinstance(raw_plan, str):
            try:
                plan = json.loads(raw_plan)
            except json.JSONDecodeError as e:
                raise HTTPException(400, f"Invalid JSON in plan: {e}") from None
        elif isinstance(raw_plan, dict):
            plan = raw_plan
        elif isinstance(d, dict) and ("slides" in d or "lesson" in d):
            plan = {k: v for k, v in d.items() if k in ("lesson", "slides")}
        else:
            raise HTTPException(400, "Provide a valid plan.json object under 'plan'.")

        stage_only = bool(d.get("stage", True))
        brief_path = p.state / "direction-pack" / "deck-brief.json"
        brief = json.loads(brief_path.read_text(encoding="utf-8")) if brief_path.is_file() else None

        def _compile():
            src = p.source()
            before = verify_design(src)
            out, summary = apply_plan(src, plan, brief=brief)
            after = verify_design(out)
            if after and not before:
                raise PlanError(f"This plan would alter the converted design ({', '.join(after)}).")
            order_issues = validate_order(out, brief)
            chk = check_source(out, p.folder)
            return out, summary, (not after), order_issues, chk.to_json()

        try:
            out, summary, design_kept, order_issues, check_issues = await run_in_threadpool(_compile)
        except (PlanError, LessonError) as e:
            fail(e)

        if stage_only:
            try:
                staged = await run_in_threadpool(lib.stage_upload, lesson_id, Package("plan.json", out, {}))
            except (LibraryError, LessonError) as e:
                fail(e)
            return {
                **staged,
                "summary": summary,
                "designKept": design_kept,
                "orderIssues": order_issues,
                "checkIssues": check_issues,
            }

        # Direct apply with history & Kokoro re-narration
        def _apply_direct():
            with p.lock:
                old = p.source()
                p.save_source(out)
                try:
                    with speaking_session(lesson_id) as report:
                        narrate_or_422(p, report)
                except BaseException:
                    p.save_source(old)
                    raise
                lib.history(lesson_id).record(out, "Applied Copilot direction plan", "edit")
            lib.touch(lesson_id)

        await run_in_threadpool(_apply_direct)
        changed(lesson_id)
        return {
            "state": lesson_state(lesson_id),
            "summary": summary,
            "designKept": design_kept,
            "orderIssues": order_issues,
            "checkIssues": check_issues,
        }

    @app.get("/api/lessons/{lesson_id}")
    def get_lesson(lesson_id: str):
        state = lesson_state(lesson_id)
        if state.get("timeline") is None and "error" not in state:
            ensure_narrated(lesson_id)
            state["narrating"] = _active_narrating(lesson_id)
            if state["narrating"] is not None and state.get("staleTimeline") is None:
                state["staleTimeline"] = project(lesson_id).last_timeline()
        return state

    @app.delete("/api/lessons/{lesson_id}")
    def delete_lesson(lesson_id: str):
        project(lesson_id)
        jobs.delete_for_lesson(lesson_id)
        lib.delete(lesson_id)
        changed(lesson_id)
        return {"ok": True}

    @app.get("/api/lessons/{lesson_id}/thumbnail.png")
    def thumbnail(lesson_id: str):
        p = project(lesson_id).state / "thumbnail.png"
        if not p.is_file():
            raise HTTPException(404, "No thumbnail yet.")
        return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-cache"})

    @app.get("/api/lessons/{lesson_id}/slides/{number}.png")
    def slide_thumbnail(lesson_id: str, number: int):
        p = project(lesson_id).state / "slides" / f"{number}.png"
        if not p.is_file():
            raise HTTPException(404, "No picture of this slide yet.")
        return FileResponse(p, media_type="image/png", headers={"Cache-Control": "max-age=31536000, immutable"})

    @app.get("/api/lessons/{lesson_id}/narration.wav")
    def narration(lesson_id: str):
        p = project(lesson_id).narration_wav()
        if not p.is_file():
            raise HTTPException(404, "Not narrated yet.")
        return FileResponse(p, media_type="audio/wav", headers={"Cache-Control": "no-cache"})

    @app.get("/api/lessons/{lesson_id}/peaks")
    def peaks(lesson_id: str):
        p = project(lesson_id).state / "peaks.json"
        if not p.is_file():
            raise HTTPException(404, "Not narrated yet.")
        return FileResponse(p, media_type="application/json", headers={"Cache-Control": "no-cache"})

    @app.get("/api/lessons/{lesson_id}/source")
    def source(lesson_id: str):
        return Response(project(lesson_id).source(), media_type="text/plain; charset=utf-8")

    @app.get("/api/lessons/{lesson_id}/terms")
    async def terms(lesson_id: str):
        p = project(lesson_id)

        def run():
            lesson = p.lesson()
            voice = lesson.setting(None, "voice") or lib.settings().voice
            decimal = "," if lesson.setting(None, "decimal", ".") == "," else "."
            found = describe(
                find_terms(lesson, voice=voice),
                read_lexicon(p.folder / "lexicon.txt"),
                read_lexicon(lib.lexicon_path),
                voice=voice,
                decimal=decimal,
            )
            return [t.to_json() for t in found]

        try:
            return {"terms": await run_in_threadpool(run)}
        except LessonError as e:
            fail(e)

    @app.get("/api/lessons/{lesson_id}/download")
    def download(lesson_id: str, zip: bool = False):
        p = project(lesson_id)
        name = lib.meta(lesson_id).get("filename") or "lesson.html"
        if zip:
            data = lib.export_zip(lesson_id)
            fname = Path(name).stem + ".zip"
            return Response(data, media_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="{fname}"'})
        return Response(p.source().encode("utf-8"), media_type="text/html; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    # --- re-upload -----------------------------------------------------------------------------
    @app.post("/api/lessons/{lesson_id}/upload")
    async def stage_upload(lesson_id: str, file: UploadFile = File(...)):
        p = project(lesson_id)
        fname = file.filename or "lesson.html"
        if fname.lower().endswith(".json"):
            from ..deck import PlanError, apply as apply_plan, validate_order, verify as verify_design

            def _stage_plan():
                raw = file.file.read().decode("utf-8-sig")
                plan = json.loads(raw)
                brief_path = p.state / "direction-pack" / "deck-brief.json"
                brief = json.loads(brief_path.read_text(encoding="utf-8")) if brief_path.is_file() else None
                src = p.source()
                before = verify_design(src)
                out, summary = apply_plan(src, plan, brief=brief)
                after = verify_design(out)
                if after and not before:
                    raise PlanError(f"This plan would alter the converted design ({', '.join(after)}).")
                staged = lib.stage_upload(lesson_id, Package(fname, out, {}))
                return {**staged, "summary": summary, "designKept": not after, "orderIssues": validate_order(out, brief)}

            try:
                return await run_in_threadpool(_stage_plan)
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise HTTPException(400, f"{fname} is not valid UTF-8 JSON: {e}") from None
            except (PlanError, LibraryError, LessonError) as e:
                fail(e)
        try:  # file.file is spooled to disk by Starlette: a large zip is never read into memory whole
            pkg = await run_in_threadpool(read_upload, fname, file.file)
            return await run_in_threadpool(lib.stage_upload, lesson_id, pkg)
        except (LibraryError, LessonError) as e:
            fail(e)

    @app.post("/api/lessons/{lesson_id}/upload/{token}/apply")
    async def apply_upload(lesson_id: str, token: str):
        p = project(lesson_id)

        def narrate() -> None:
            with speaking_session(lesson_id) as report:
                narrate_or_422(p, report)

        try:
            await run_in_threadpool(lib.apply_upload, lesson_id, token, narrate)
        except LibraryError as e:
            fail(e)
        changed(lesson_id)
        return lesson_state(lesson_id)

    @app.delete("/api/lessons/{lesson_id}/upload/{token}")
    def discard_upload(lesson_id: str, token: str):
        lib.discard_upload(lesson_id, token)
        return {"ok": True}

    # --- editing -------------------------------------------------------------------------------
    def narrate_or_422(p, progress=None) -> dict:
        """Narrate the lesson as it is now; Kokoro failing is a 422 with the reason (callers roll back)."""
        try:
            return p.narrate(engine, progress) if progress else p.narrate(engine)
        except (HTTPException, LessonError):
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"Kokoro could not speak this: {str(e) or type(e).__name__}") from e

    def check_base(p, d: dict) -> None:
        """409 when the client's timeline (`base` = its inputs hash) is not the current one any more."""
        base = d.get("base")
        if base is None:
            return
        if not isinstance(base, str) or base != p.inputs_hash(p.source(), engine):
            raise HTTPException(409, "The lesson changed in the meantime. Studio reloaded it; please try again.")

    def _edit(lesson_id: str, cmd: dict) -> dict:
        p = project(lesson_id)
        cmd = dict(cmd)
        base = cmd.pop("base", None)
        with p.lock:
            check_base(p, {"base": base})
            tl = narrate_or_422(p)
            old = p.source()
            new, label = apply(old, tl, cmd)
            p.save_source(new)
            try:
                with speaking_session(lesson_id) as report:
                    narrate_or_422(p, report)
            except BaseException:
                p.save_source(old)  # the failed edit must not stay in the lesson
                raise
            lib.history(lesson_id).record(new, label)
        lib.touch(lesson_id)
        return {**lesson_state(lesson_id), "label": label}

    @app.post("/api/lessons/{lesson_id}/edit")
    async def edit(lesson_id: str, request: Request):
        cmd = await body(request)
        try:
            out = await run_in_threadpool(_edit, lesson_id, cmd)
        except EditError as e:
            fail(e, 422)
        changed(lesson_id)
        return out

    def _move(p, h, source: str, media: dict, back: tuple[str, dict], lesson_id: str) -> None:
        """Put `source` and the media files in the lesson and narrate it; on failure restore `back`
        (the old source and the files as they were) and raise."""
        old_source, old_media = back
        h.apply_media(media)
        p.save_source(source)
        try:
            with speaking_session(lesson_id) as report:
                narrate_or_422(p, report)
        except BaseException:
            h.apply_media(old_media)
            p.save_source(old_source)
            raise

    def _step(lesson_id: str, delta: int, d: dict) -> dict:
        p = project(lesson_id)
        h = lib.history(lesson_id)
        with p.lock:
            check_base(p, d)
            r = h.peek(delta)
            if r is None:
                raise HTTPException(409, "Nothing to undo." if delta < 0 else "Nothing to redo.")
            source, entry, media = r
            _move(p, h, source, media, (p.source(), h.capture(media)), lesson_id)
            h.step(delta)
        lib.touch(lesson_id)
        return {**lesson_state(lesson_id), "label": entry["label"]}

    @app.post("/api/lessons/{lesson_id}/undo")
    async def undo(lesson_id: str, request: Request):
        out = await run_in_threadpool(_step, lesson_id, -1, await body(request, optional=True))
        changed(lesson_id)
        return out

    @app.post("/api/lessons/{lesson_id}/redo")
    async def redo(lesson_id: str, request: Request):
        out = await run_in_threadpool(_step, lesson_id, 1, await body(request, optional=True))
        changed(lesson_id)
        return out

    @app.post("/api/lessons/{lesson_id}/narrate")
    def retry_narrate(lesson_id: str):
        """Try again after a failed narration (also forgets the error)."""
        p = project(lesson_id)
        narrate_errors.pop(lesson_id, None)
        if not p.cached_timeline(engine) and not jobs.active(lesson_id, "narrate"):
            jobs.submit("narrate", lesson_id)
        return JSONResponse(lesson_state(lesson_id), status_code=202)

    @app.get("/api/lessons/{lesson_id}/history")
    def history(lesson_id: str):
        project(lesson_id)
        return lib.history(lesson_id).entries()

    @app.get("/api/lessons/{lesson_id}/history/{vid}")
    def history_version(lesson_id: str, vid: int):
        src = lib.history(lesson_id).read(vid)
        if src is None:
            raise HTTPException(404, "Unknown version.")
        return Response(src.encode("utf-8"), media_type="text/html; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="lesson-v{vid}.html"'})

    def _restore(lesson_id: str, vid: int) -> dict:
        p = project(lesson_id)
        h = lib.history(lesson_id)
        src = h.read(vid)
        target = h.index_of(vid)
        if src is None or target is None:
            raise HTTPException(404, "Unknown version.")
        with p.lock:
            media = h.media_between(h.pos(), target)  # the files of that version
            before = h.capture(media)
            _move(p, h, src, media, (p.source(), before), lesson_id)
            h.record(src, f"Restored version {vid}", "restore", {"before": before, "after": media})
        lib.touch(lesson_id)
        return lesson_state(lesson_id)

    @app.post("/api/lessons/{lesson_id}/history/{vid}/restore")
    async def restore(lesson_id: str, vid: int):
        out = await run_in_threadpool(_restore, lesson_id, vid)
        changed(lesson_id)
        return out

    # --- render --------------------------------------------------------------------------------
    def _renders(p) -> list[dict]:
        out = []
        for f in (p.state / "renders").glob("*/render.json"):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        return sorted(out, key=lambda r: r["created"], reverse=True)

    @app.post("/api/lessons/{lesson_id}/render")
    async def start_render(lesson_id: str, request: Request):
        p = project(lesson_id)
        d = await body(request, optional=True)
        height = d.get("height", 1080)
        if isinstance(height, str) and height.isdigit():
            height = int(height)
        if isinstance(height, bool) or not isinstance(height, int) or height not in HEIGHTS:
            raise HTTPException(400, "height must be 720, 1080 or 2160.")
        subs = d.get("subtitles", "written")
        if subs not in ("written", "spoken"):  # as written ("1/3") or as spoken ("one third")
            raise HTTPException(400, "subtitles must be 'written' or 'spoken'.")
        fps = d.get("fps")
        if fps is not None:
            if isinstance(fps, str) and fps.isdigit():
                fps = int(fps)
            if isinstance(fps, bool) or fps not in (30, 60):
                raise HTTPException(400, "fps must be 30 or 60.")
        quality = d.get("quality", "standard")
        if quality not in ("standard", "high"):
            raise HTTPException(400, "quality must be 'standard' or 'high'.")
        errors = check(p.lesson(), p.folder).errors
        if errors:
            raise HTTPException(422, "Fix the errors in the check report first: " + str(errors[0]))
        job = jobs.submit("render", lesson_id, {"height": height, "subtitles": subs, "fps": fps, "quality": quality})
        return job.to_json()

    @app.get("/api/lessons/{lesson_id}/renders")
    def renders(lesson_id: str):
        return _renders(project(lesson_id))

    @app.get("/api/lessons/{lesson_id}/renders/{rid}/{name}")
    def render_file(lesson_id: str, rid: str, name: str, download: bool = False):
        p = project(lesson_id)
        base = (p.state / "renders").resolve()
        try:
            f = (base / rid / name).resolve()
            ok = base in f.parents and f.is_file() and f.name != "render.json"
        except (ValueError, OSError):  # NUL byte, name too long
            ok = False
        if not ok:
            raise HTTPException(404, "Unknown file.")
        return FileResponse(f, filename=f.name if download else None,
                            content_disposition_type="attachment" if download else "inline")

    @app.delete("/api/lessons/{lesson_id}/renders/{rid}")
    def delete_render(lesson_id: str, rid: str):
        p = project(lesson_id)
        base = (p.state / "renders").resolve()
        try:
            d = (base / rid).resolve()
            ok = d.parent == base and d.is_dir()
        except (ValueError, OSError):
            ok = False
        if not ok:
            raise HTTPException(404, "Unknown render.")
        shutil.rmtree(d)
        changed(lesson_id)
        return {"ok": True}

    # --- jobs and events -----------------------------------------------------------------------
    @app.get("/api/jobs")
    def list_jobs(lesson: Optional[str] = None):
        return [j.to_json() for j in jobs.list(lesson)]

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str):
        if not jobs.cancel(job_id):
            raise HTTPException(409, "The job is not running.")
        return {"ok": True}

    @app.get("/api/events")
    async def events(request: Request):
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()
        unsubscribe = bus.subscribe(lambda e: loop.call_soon_threadsafe(q.put_nowait, e))

        async def stream():
            try:
                yield "retry: 2000\n\n"
                while not await request.is_disconnected():
                    try:
                        e = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(e)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                unsubscribe()

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # --- storage -------------------------------------------------------------------------------
    def _usage() -> dict:
        sizes = {"voice": 0, "segments": 0, "renders": 0}
        for lid in lib.ids():
            st = lib.project(lid).state
            for key, sub in (("voice", "tts"), ("segments", "segments"), ("renders", "renders")):
                sizes[key] += sum(f.stat().st_size for f in (st / sub).rglob("*") if f.is_file())
        return sizes

    @app.get("/api/storage")
    async def storage():
        return await run_in_threadpool(_usage)

    @app.post("/api/storage/clear")
    async def clear_cache(request: Request):
        d = await body(request)
        what = d.get("what", [])
        if not isinstance(what, list) or not all(isinstance(w, str) for w in what):
            raise HTTPException(400, "what must be a list of cache names.")
        what = set(what)
        for lid in lib.ids():
            st = lib.project(lid).state
            if "voice" in what:
                shutil.rmtree(st / "tts", ignore_errors=True)
            if "segments" in what:
                shutil.rmtree(st / "segments", ignore_errors=True)
                shutil.rmtree(st / "audio", ignore_errors=True)
                (st / "layout-issues.json").unlink(missing_ok=True)
        return await run_in_threadpool(_usage)

    # --- preview -------------------------------------------------------------------------------
    @app.get("/_ss/{name}")
    def runtime(name: str):
        p = runtime_file(name)
        if not p:
            raise HTTPException(404)
        return FileResponse(p, headers={"Cache-Control": "no-cache"})

    @app.get("/lessons/{lesson_id}/view/")
    def preview(lesson_id: str):
        p = project(lesson_id)
        tl = p.cached_timeline(engine)
        if tl is None:
            return HTMLResponse("<p style='font:16px sans-serif;color:#888'>Narrating…</p>", status_code=409)
        nonce = new_nonce()
        page = with_bridge(build_page(p.lesson(), tl, "preview", nonce), nonce)
        return HTMLResponse(page, headers={"Content-Security-Policy": csp(nonce), "Cache-Control": "no-store"})

    @app.get("/lessons/{lesson_id}/view/{path:path}")
    def preview_file(lesson_id: str, path: str, request: Request):
        p = project(lesson_id)
        try:
            f = lesson_file(p.folder, path)
        except (ValueError, OSError):  # NUL byte, name too long
            f = None
        if not f:
            raise HTTPException(404)
        # The sandboxed preview has an opaque origin, and fonts load with CORS: allow them, for font loads only
        # (a script's fetch() has Sec-Fetch-Dest "empty", so lesson files stay unreadable to other sites).
        font = request.headers.get("sec-fetch-dest") == "font"
        return FileResponse(f, headers={"Access-Control-Allow-Origin": "*"} if font else None)

    # --- the web app ---------------------------------------------------------------------------
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        f = (STATIC / path).resolve() if path else None
        if f and STATIC.resolve() in f.parents and f.is_file():
            return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"}
                                if "/assets/" in f.as_posix() else None)
        index = STATIC / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return HTMLResponse("<h1>Eumolpus Studio</h1><p>The web app is not built. Run <code>npm run build</code> "
                            "in <code>studio/</code> (the Docker image does this).</p>")

    @app.exception_handler(LibraryError)
    async def library_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    return app


def _wav_bytes(audio: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()
