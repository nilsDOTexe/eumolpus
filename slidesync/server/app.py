"""SlideSync Studio: the HTTP API and the web app.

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
import threading
import time
import wave
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .. import __version__, models
from ..check import check, timing_issues
from ..edit import EditError, apply
from ..lesson import LessonError
from ..page import build_page, csp, new_nonce, runtime_file
from ..project import read_lexicon, write_lexicon
from ..render import RenderError, RenderOptions, lesson_file, referenced_files, render, snapshot, snapshots
from ..terms import describe, find_terms, unreviewed
from ..timeline import apply_lexicon
from ..tts import Engine, FakeEngine
from .jobs import EventBus, JobContext, JobManager
from .library import Library, LibraryError, UserSettings, read_upload

STATIC = Path(__file__).with_name("static")
HEIGHTS = {720: "720p", 1080: "1080p", 2160: "4K"}
SLIDE_THUMB_WIDTH = 384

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
    jobs = JobManager(home / "slidesync.db", bus)
    app = FastAPI(title="SlideSync Studio", version=__version__, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.library, app.state.jobs, app.state.bus = lib, jobs, bus

    # --- helpers -----------------------------------------------------------------------------
    def fail(e: Exception, status: int = 400):
        raise HTTPException(status, str(e))

    def project(lesson_id: str):
        try:
            return lib.project(lesson_id)
        except LibraryError as e:
            raise HTTPException(404, str(e)) from e

    def lesson_state(lesson_id: str) -> dict:
        p = project(lesson_id)
        try:
            lesson = p.lesson()
        except LessonError as e:
            return {"error": str(e)}
        issues = check(lesson, p.folder).to_json()
        tl = p.cached_timeline(engine)
        if tl:
            issues += [i.__dict__ for i in timing_issues(tl)]
        open_terms = unreviewed(find_terms(lesson), p.lexicon())
        if open_terms:
            names = ", ".join(t.text for t in open_terms[:6]) + (", …" if len(open_terms) > 6 else "")
            issues.append({"level": "warning", "slide": None, "line": None, "key": None, "kind": "terms",
                           "message": f"{len(open_terms)} acronym(s) without a pronunciation decision: {names}. "
                                      "Check how Kokoro says them in the Words tab."})
        return {
            "meta": lib.meta(lesson_id), "issues": issues, "timeline": tl, "history": lib.history(lesson_id).can(),
            "narrating": _job_json(jobs.active(lesson_id, "narrate")),
            "size": list(lesson.size), "voice": lesson.setting(None, "voice"), "speed": lesson.setting(None, "speed"),
            "transition": lesson.setting(None, "transition"),
            "slideThumbs": slide_thumbs(lesson_id, p, tl),
            "hasFiles": bool(referenced_files(p.folder, lesson)),
            "transitionDuration": lesson.setting(None, "transition-duration"),
        }

    def thumbs_manifest(p) -> dict:
        try:
            return json.loads((p.state / "slides" / "index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def slide_thumbs(lesson_id: str, p, tl: Optional[dict]) -> Optional[int]:
        """Version of the slide thumbnails (for cache-busting URLs); starts a job when they are missing or out of date."""
        m = thumbs_manifest(p)
        if tl and (m.get("key") != visual_key(p.source()) or m.get("count") != len(tl["slides"])):
            if not (jobs.active(lesson_id, "thumbs") or jobs.active(lesson_id, "narrate")):
                jobs.submit("thumbs", lesson_id)
        return m.get("version") if m.get("ok") else None

    def make_thumbs(p, tl: dict, lesson_thumb: bool) -> None:
        """The library thumbnail and one picture per slide (its last frame, with every step shown)."""
        key = visual_key(p.source())
        folder = p.state / "slides"
        shots = [(s["start"] + max(s["duration"] - 0.05, 0), folder / f"{i + 1}.png") for i, s in enumerate(tl["slides"])]
        ok = False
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

    def _job_json(job):
        return job.to_json() if job else None

    def ensure_narrated(lesson_id: str) -> Optional[dict]:
        """The current timeline, or None after starting a narrate job."""
        p = project(lesson_id)
        tl = p.cached_timeline(engine)
        if tl:
            return tl
        if not jobs.active(lesson_id, "narrate"):
            jobs.submit("narrate", lesson_id)
        return None

    def changed(lesson_id: str) -> None:
        bus.publish({"type": "lesson", "id": lesson_id})

    def speaking(lesson_id: str):
        """Progress of a narration that an edit, undo or restore waits for (not a job): sent as events."""
        def report(st) -> None:
            bus.publish({"type": "speaking", "id": lesson_id, "message": st.message, "progress": st.fraction,
                         "passages": st.passages, "slides": st.slides, "done": st.done,
                         "eta": None if st.eta is None else round(time.time() + st.eta, 1)})
        return report

    # --- jobs ----------------------------------------------------------------------------------
    def run_narrate(ctx: JobContext) -> dict:
        p = lib.project(ctx.lesson)
        tl = p.narrate(engine, progress=lambda st: ctx.progress(0.95 * st.fraction, st.message, st.eta))
        ctx.progress(0.97, "Slide pictures")
        make_thumbs(p, tl, lesson_thumb=True)
        changed(ctx.lesson)
        return {"duration": tl["duration"], "synthesized": tl.get("synthesized", 0)}

    def run_render(ctx: JobContext) -> dict:
        lower_priority()
        p = lib.project(ctx.lesson)
        height = int(ctx.params.get("height", 1080))
        rid = time.strftime("%Y%m%d-%H%M%S") + f"-{HEIGHTS.get(height, height)}"
        out = p.state / "renders" / rid
        try:
            res = render(p, engine, out, RenderOptions(height=height, cancel=ctx.cancel, progress=ctx.progress))
        except BaseException:
            shutil.rmtree(out, ignore_errors=True)
            raise
        info = {"id": rid, "height": height, "created": time.time(), "duration": res.duration,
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
            tts = {"ok": True, "text": "Test voice (SLIDESYNC_FAKE_TTS)", "detail": ""}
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
        d = await request.json()
        voice = d.get("voice", "af_heart")
        if voice not in models.VOICES:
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
        d = await request.json()
        entries = d.get("entries")
        if not isinstance(entries, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in entries.items()):
            raise HTTPException(400, "entries must map words to pronunciations.")
        clean = {}
        for k, v in entries.items():
            k, v = " ".join(k.split()), " ".join(v.split())
            if not k or not v:
                continue
            if "=" in k or "\n" in k or len(k) > 60 or len(v) > 120:
                raise HTTPException(400, f"Invalid entry for {k!r}.")
            clean[k] = v
        write_lexicon(_lexicon_path(lesson), clean)
        for lid in ([lesson] if lesson else lib.ids()):
            changed(lid)
        return {"entries": clean}

    @app.post("/api/listen")
    async def listen(request: Request):
        d = await request.json()
        text = str(d.get("text", "")).strip()[:400]
        voice = d.get("voice") or lib.settings().voice
        if not text or voice not in models.VOICES:
            raise HTTPException(400, "text and a known voice are required.")
        try:
            speed = min(2.0, max(0.5, float(d.get("speed") or lib.settings().speed)))
        except (TypeError, ValueError):
            speed = 1.0
        lex = read_lexicon(lib.lexicon_path)
        if d.get("lesson"):
            lex.update(read_lexicon(project(d["lesson"]).folder / "lexicon.txt"))
        if isinstance(d.get("lexicon"), dict):
            lex.update({k: v for k, v in d["lexicon"].items() if isinstance(k, str) and isinstance(v, str) and v})
        spoken, _ = apply_lexicon(text, lex)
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
                        "busy": _job_json(jobs.active(lid, "render") or jobs.active(lid, "narrate"))})
        out.sort(key=lambda m: m.get("updated", 0), reverse=True)
        return out

    @app.post("/api/lessons")
    async def create_lesson(file: UploadFile = File(...)):
        data = await file.read()
        try:
            pkg = read_upload(file.filename or "lesson.html", data)
            lesson_id = await run_in_threadpool(lib.create, pkg)
        except LibraryError as e:
            fail(e)
        jobs.submit("narrate", lesson_id)
        changed(lesson_id)
        return {"id": lesson_id}

    @app.get("/api/lessons/{lesson_id}")
    def get_lesson(lesson_id: str):
        state = lesson_state(lesson_id)
        if state.get("timeline") is None and "error" not in state:
            ensure_narrated(lesson_id)
            state["narrating"] = _job_json(jobs.active(lesson_id, "narrate"))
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
            found = describe(find_terms(lesson), read_lexicon(p.folder / "lexicon.txt"), read_lexicon(lib.lexicon_path))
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
        project(lesson_id)
        data = await file.read()
        try:
            pkg = read_upload(file.filename or "lesson.html", data)
            return await run_in_threadpool(lib.stage_upload, lesson_id, pkg)
        except (LibraryError, LessonError) as e:
            fail(e)

    @app.post("/api/lessons/{lesson_id}/upload/{token}/apply")
    async def apply_upload(lesson_id: str, token: str):
        try:
            await run_in_threadpool(lib.apply_upload, lesson_id, token)
        except LibraryError as e:
            fail(e)
        ensure_narrated(lesson_id)
        changed(lesson_id)
        return lesson_state(lesson_id)

    @app.delete("/api/lessons/{lesson_id}/upload/{token}")
    def discard_upload(lesson_id: str, token: str):
        lib.discard_upload(lesson_id, token)
        return {"ok": True}

    # --- editing -------------------------------------------------------------------------------
    def _edit(lesson_id: str, cmd: dict) -> dict:
        p = project(lesson_id)
        with p.lock:
            tl = p.narrate(engine)
            new, label = apply(p.source(), tl, cmd)
            p.save_source(new)
            lib.history(lesson_id).record(new, label)
            p.narrate(engine, speaking(lesson_id))
        lib.touch(lesson_id)
        return {**lesson_state(lesson_id), "label": label}

    @app.post("/api/lessons/{lesson_id}/edit")
    async def edit(lesson_id: str, request: Request):
        cmd = await request.json()
        if not isinstance(cmd, dict):
            raise HTTPException(400, "Send one edit command.")
        try:
            out = await run_in_threadpool(_edit, lesson_id, cmd)
        except EditError as e:
            fail(e, 422)
        changed(lesson_id)
        return out

    def _step(lesson_id: str, delta: int) -> dict:
        p = project(lesson_id)
        with p.lock:
            r = lib.history(lesson_id).step(delta)
            if r is None:
                raise HTTPException(409, "Nothing to undo." if delta < 0 else "Nothing to redo.")
            source, entry = r
            p.save_source(source)
            p.narrate(engine, speaking(lesson_id))
        lib.touch(lesson_id)
        return {**lesson_state(lesson_id), "label": entry["label"]}

    @app.post("/api/lessons/{lesson_id}/undo")
    async def undo(lesson_id: str):
        out = await run_in_threadpool(_step, lesson_id, -1)
        changed(lesson_id)
        return out

    @app.post("/api/lessons/{lesson_id}/redo")
    async def redo(lesson_id: str):
        out = await run_in_threadpool(_step, lesson_id, 1)
        changed(lesson_id)
        return out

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
        if src is None:
            raise HTTPException(404, "Unknown version.")
        with p.lock:
            p.save_source(src)
            h.record(src, f"Restored version {vid}", "restore")
            p.narrate(engine, speaking(lesson_id))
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
        d = await request.json() if (await request.body()) else {}
        height = int(d.get("height", 1080))
        if height not in HEIGHTS:
            raise HTTPException(400, "height must be 720, 1080 or 2160.")
        errors = check(p.lesson(), p.folder).errors
        if errors:
            raise HTTPException(422, "Fix the errors in the check report first: " + str(errors[0]))
        job = jobs.submit("render", lesson_id, {"height": height})
        return job.to_json()

    @app.get("/api/lessons/{lesson_id}/renders")
    def renders(lesson_id: str):
        return _renders(project(lesson_id))

    @app.get("/api/lessons/{lesson_id}/renders/{rid}/{name}")
    def render_file(lesson_id: str, rid: str, name: str, download: bool = False):
        p = project(lesson_id)
        base = (p.state / "renders").resolve()
        f = (base / rid / name).resolve()
        if base not in f.parents or not f.is_file() or f.name == "render.json":
            raise HTTPException(404, "Unknown file.")
        return FileResponse(f, filename=f.name if download else None,
                            content_disposition_type="attachment" if download else "inline")

    @app.delete("/api/lessons/{lesson_id}/renders/{rid}")
    def delete_render(lesson_id: str, rid: str):
        p = project(lesson_id)
        base = (p.state / "renders").resolve()
        d = (base / rid).resolve()
        if d.parent != base or not d.is_dir():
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
        d = await request.json()
        what = set(d.get("what", []))
        for lid in lib.ids():
            st = lib.project(lid).state
            if "voice" in what:
                shutil.rmtree(st / "tts", ignore_errors=True)
            if "segments" in what:
                shutil.rmtree(st / "segments", ignore_errors=True)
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
        page = build_page(p.lesson(), tl, "preview", nonce)
        return HTMLResponse(page, headers={"Content-Security-Policy": csp(nonce), "Cache-Control": "no-store"})

    @app.get("/lessons/{lesson_id}/view/{path:path}")
    def preview_file(lesson_id: str, path: str):
        f = lesson_file(project(lesson_id).folder, path)
        if not f:
            raise HTTPException(404)
        return FileResponse(f)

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
        return HTMLResponse("<h1>SlideSync Studio</h1><p>The web app is not built. Run <code>npm run build</code> "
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
