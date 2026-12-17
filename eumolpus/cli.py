"""Eumolpus command line.

    eumolpus check   lesson.html          check structure, cues and files
    eumolpus review  lesson.html          director's tips (pacing, motion), storyboard, preview frames
    eumolpus narrate lesson.html          speak it (cached) and write the timeline
    eumolpus render  lesson.html -o out   narrate if needed, then render MP4 + subtitles
    eumolpus serve                        start Eumolpus Studio (the Docker image runs this)
    eumolpus voices                       list the Kokoro voices
    eumolpus models [--download]          voice model status / download
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from . import __version__


def engine():
    if os.environ.get("EUMOLPUS_FAKE_TTS") == "1":
        from .tts import FakeEngine

        return FakeEngine()
    from .tts import KokoroEngine

    return KokoroEngine()


def _project(path: Path):
    from .project import Project

    data = os.environ.get("EUMOLPUS_HOME")
    lex = Path(data) / "lexicon.txt" if data else None
    return Project.for_file(path, global_lexicon=lex)


def cmd_check(a) -> int:
    from .check import check_file

    res = check_file(a.lesson)
    for i in res.issues:
        print(f"{i.level.upper():8} {i}")
    if res.ok and getattr(a, "layout", False):  # the real page in Chromium: needs the narration (cached after once)
        from .render import layout_issues

        p = _project(a.lesson)
        for w in layout_issues(p, p.narrate(engine())):
            print(f"WARNING  {w}")
    print("CHECK OK" if res.ok else f"CHECK FAILED: {len(res.errors)} error(s)")
    return 0 if res.ok else 1


def cmd_review(a) -> int:
    from .check import check_file
    from .review import estimate, review, storyboard

    res = check_file(a.lesson)
    for i in res.errors:
        print(f"ERROR    {i}")
    if not res.ok:
        print(f"CHECK FAILED: {len(res.errors)} error(s); run eumolpus check for details.")
        return 1
    if a.estimate:
        from .lesson import read_lesson

        lesson = read_lesson(a.lesson)
        tl = estimate(lesson)
    else:
        p = _project(a.lesson)
        lesson, tl = p.lesson(), p.narrate(engine())
    if a.storyboard:
        print("\n".join(storyboard(tl, lesson)))
    tips = review(lesson, tl)
    for i in tips:
        print(f"TIP      {i}")
    if a.preview:
        from .preview import PreviewUnavailable, preview

        try:
            r = preview(lesson, tl, a.lesson.resolve().parent, a.preview)
        except PreviewUnavailable as e:
            print(f"PREVIEW UNAVAILABLE: {e}")
            return 1
        for w in r.errors:
            print(f"ERROR    The runtime failed in the browser: {w}")
        for w in r.layout:
            print(f"WARNING  {w}")
        print(f"preview: {len(r.sheets)} slide sheet(s) and {r.overview} in {a.preview}")
    print(f"{len(tips)} tip(s)" + (" (timing estimated without a voice)" if a.estimate else ""))
    return 0


def cmd_narrate(a) -> int:
    from .check import check_file, timing_issues

    res = check_file(a.lesson)
    for i in res.issues:
        print(f"{i.level.upper():8} {i}")
    if not res.ok:
        return 1
    p = _project(a.lesson)
    t = time.time()
    tl = p.narrate(engine(), progress=lambda st: print(f"\r{st.message}" + (f", about {st.eta:.0f} s left" if st.eta and not st.done else "")
                                                     + " " * 10, end="", flush=True))
    print()
    for s in tl["slides"]:
        cues = ", ".join(f"{c['kind']}@{c['time'] - s['start']:.2f}" for c in s["cues"]) or "-"
        print(f"slide {s['number']:>3}  {s['duration']:6.2f}s  {cues}")
    for i in timing_issues(tl):
        print(f"WARNING  {i}")
    print(f"total {tl['duration']:.1f}s, {tl.get('synthesized', 0)} block(s) synthesized in {time.time() - t:.1f}s")
    return 0


def cmd_render(a) -> int:
    from .render import RenderError, RenderOptions, render

    p = _project(a.lesson)
    out = a.out or a.lesson.resolve().parent.with_name(a.lesson.resolve().parent.name + "_video")
    last = [-1]

    def progress(f: float, msg: str) -> None:
        pct = int(f * 100)
        if pct != last[0]:
            last[0] = pct
            print(f"\r{pct:3d}%  {msg:<40}", end="", flush=True)

    try:
        res = render(p, engine(), out, RenderOptions(height=a.height, workers=a.workers, subtitles=a.subtitles,
                                                     fps=a.fps, quality=a.quality,
                                                     progress=progress, log=lambda m: print(f"\n{m}")))
    except RenderError as e:
        print(f"\nERROR: {e}")
        return 1
    print(f"\nrendered {res.rendered_slides} slide(s), {res.cached_slides} from cache, in {res.seconds:.0f}s")
    for kind, path in res.files.items():
        print(f"  {kind:<9} {path}")
    return 0


def cmd_serve(a) -> int:
    import uvicorn

    from .server.app import create_app

    home = Path(a.data or os.environ.get("EUMOLPUS_HOME") or Path.home() / "Eumolpus")
    try:
        home.mkdir(parents=True, exist_ok=True)
        probe = home / ".write-test"
        probe.write_text("ok")
        probe.unlink()
    except OSError as e:
        print(f"ERROR: Eumolpus can't write to its data folder {home} ({e.strerror}).\n"
              f"Give user id {os.getuid() if hasattr(os, 'getuid') else '?'} access to it, e.g. on the host: "
              "sudo chown -R 1000:1000 ./data")
        return 1
    app = create_app(home, engine())
    print(f"Eumolpus Studio {__version__}: http://{'localhost' if a.host in ('0.0.0.0', '127.0.0.1') else a.host}"
          f":{a.port}  (data: {home})")
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
    return 0


def cmd_voices(a) -> int:
    from .models import VOICES

    for k, v in VOICES.items():
        print(f"{k:<12} {v}")
    return 0


def cmd_models(a) -> int:
    from . import models

    if a.download:
        models.download()
    st = models.status()
    print(f"{'OK' if st.ok else '--'}  {st.text}  {st.detail}")
    return 0 if st.ok else 1


def cmd_import_deck(a) -> int:
    if a.deck.suffix.lower() == ".pdf":
        from .deck.pdf_to_lesson import main as pdf_main

        return pdf_main([str(a.deck), "--out", str(a.out)])
    from .deck.pptx_to_lesson import main as pptx_main

    args = [str(a.deck), "--out", str(a.out)]
    if a.pdf:
        args += ["--pdf", str(a.pdf)]
    if a.fonts:
        args += ["--fonts", str(a.fonts)]
    if a.no_fallback:
        args.append("--no-fallback")
    return pptx_main(args)


def cmd_direct(a) -> int:
    from .deck.direct import main as direct_main

    args = [str(a.lesson), str(a.plan)]
    if a.brief:
        args += ["--brief", str(a.brief)]
    if a.check:
        args.append("--check")
    if a.validate_only:
        args.append("--validate-only")
    return direct_main(args)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="eumolpus", description="Narrated training videos from HTML lessons.")
    ap.add_argument("--version", action="version", version=f"eumolpus {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="check a lesson")
    p.add_argument("lesson", type=Path)
    p.add_argument("--layout", action="store_true",
                   help="also open the lesson in the browser: text outside the slide, cut off, too small or at the edge")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("review", help="director's tips on pacing and motion, with a storyboard and preview frames")
    p.add_argument("lesson", type=Path)
    p.add_argument("--storyboard", action="store_true", help="print what appears when, with the words spoken")
    p.add_argument("--preview", type=Path, metavar="DIR", help="write a contact sheet per slide and an overview")
    p.add_argument("--estimate", action="store_true", help="estimate the timing instead of narrating with Kokoro")
    p.set_defaults(fn=cmd_review)
    p = sub.add_parser("narrate", help="speak a lesson and write its timeline")
    p.add_argument("lesson", type=Path)
    p.set_defaults(fn=cmd_narrate)
    p = sub.add_parser("render", help="render MP4, subtitles and narration audio")
    p.add_argument("lesson", type=Path)
    p.add_argument("-o", "--out", type=Path, help="output folder (default: <lesson folder>_video)")
    p.add_argument("--height", type=int, choices=[720, 1080, 2160], default=1080)
    p.add_argument("--fps", type=int, choices=[30, 60], default=None,
                   help="frames per second: 30 or 60 (default: lesson's data-fps, or 30)")
    p.add_argument("--quality", choices=["standard", "high"], default="standard",
                   help="encoding quality: standard (CRF 18) or high (CRF 15, slower)")
    p.add_argument("--workers", type=int, default=0, help="parallel browser pages (default: automatic)")
    p.add_argument("--subtitles", choices=["written", "spoken"], default="written",
                   help="subtitle text: as written (1/3, x²; default) or as spoken (one third, x squared)")
    p.set_defaults(fn=cmd_render)
    p = sub.add_parser("serve", help="start Eumolpus Studio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--data", type=Path, help="data folder (default: $EUMOLPUS_HOME or ~/Eumolpus)")
    p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("voices", help="list voices")
    p.set_defaults(fn=cmd_voices)
    p = sub.add_parser("models", help="voice model status")
    p.add_argument("--download", action="store_true")
    p.set_defaults(fn=cmd_models)
    p = sub.add_parser("import-deck", help="convert a .pptx (with optional .pdf) or .pdf deck and build its Direction Pack")
    p.add_argument("deck", type=Path, help="source .pptx or .pdf file")
    p.add_argument("--pdf", type=Path, help="companion PowerPoint PDF export (for exact renders & hybrid fallback)")
    p.add_argument("--fonts", type=Path, help="folder with custom .ttf/.otf/.woff font files")
    p.add_argument("--no-fallback", action="store_true", help="keep OOXML on all slides even if --pdf is given")
    p.add_argument("-o", "--out", type=Path, default=Path("lesson"), help="output folder (default: lesson)")
    p.set_defaults(fn=cmd_import_deck)
    p = sub.add_parser("direct", help="apply a Copilot beat/cluster plan.json to a lesson and validate reveal order")
    p.add_argument("lesson", type=Path)
    p.add_argument("plan", type=Path)
    p.add_argument("--brief", type=Path, help="deck-brief.json (auto-detected next to lesson/plan)")
    p.add_argument("--check", action="store_true", help="also run Eumolpus structural check")
    p.add_argument("--validate-only", action="store_true", help="validate without overwriting lesson")
    p.set_defaults(fn=cmd_direct)
    a = ap.parse_args(argv)
    if getattr(a, "lesson", None) is not None and not a.lesson.is_file():
        print(f"ERROR: {a.lesson} not found")
        return 1
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
