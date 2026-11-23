"""Command line: slidesync check | build | render | make."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .build import BuildError, build
from .check import check
from .deck import read_deck
from .script import ScriptError, parse_script
from .timing import Timing


def _add_build_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("deck", type=Path, help="the .pptx with On-Click animations")
    p.add_argument("script", type=Path, help="the narration script (.md)")
    p.add_argument("-o", "--out", type=Path, help="output folder (default: <deck name>_video)")
    p.add_argument("--voice", help="Kokoro voice, e.g. af_heart, am_michael, bf_emma (default: af_heart)")
    p.add_argument("--speed", type=float, help="speech speed (default: 1.0)")
    p.add_argument("--lead-in", type=float, help="silence before narration on each slide, s (default: 0.6)")
    p.add_argument("--tail", type=float, help="silence after narration on each slide, s (default: 1.0)")
    p.add_argument("--click-lead", type=float, help="start animations this early before their word, s (default: 0.2)")
    p.add_argument("--device", help="torch device for Kokoro: cpu or cuda (default: auto)")


def _add_render_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--height", type=int, default=1080, help="video height: 720, 1080, 2160 (default: 1080)")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--quality", type=int, default=85, help="1-100 (default: 85)")
    p.add_argument("--no-video", action="store_true", help="only write timed.pptx, skip the MP4 export")
    p.add_argument("--visible", action="store_true", help="show the PowerPoint window while working")
    p.add_argument("--effect", default="fade", choices=["fade", "appear", "wipe", "fly in"],
                   help="animation added to shapes named click1, click2, ... (default: fade)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="slidesync", description="Time PowerPoint animations to TTS narration.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gui", help="open the app window")

    c = sub.add_parser("check", help="validate script against deck (no TTS, any OS)")
    c.add_argument("deck", type=Path)
    c.add_argument("script", type=Path)

    b = sub.add_parser("build", help="generate narration audio, timeline.json, subtitles (any OS)")
    _add_build_args(b)

    r = sub.add_parser("render", help="apply timeline to the deck and export MP4 (Windows + PowerPoint)")
    r.add_argument("out", type=Path, help="the folder written by 'build'")
    r.add_argument("--deck", type=Path, help="use this deck instead of the one recorded in timeline.json")
    _add_render_args(r)

    m = sub.add_parser("make", help="build + render in one go (Windows + PowerPoint)")
    _add_build_args(m)
    _add_render_args(m)

    a = ap.parse_args(argv)
    if a.cmd == "gui":
        from .gui import main as gui_main

        return gui_main()
    try:
        if a.cmd == "check":
            return _check(a)
        if a.cmd in ("build", "make"):
            out = _build(a)
            if a.cmd == "build":
                return 0
            a.out, a.deck_override = out, None
        if a.cmd in ("render", "make"):
            from .powerpoint import RenderError, render

            try:
                render(a.out, getattr(a, "deck_override", None) if a.cmd == "make" else a.deck,
                       a.height, a.fps, a.quality, not a.no_video, a.visible, a.effect)
            except RenderError as e:
                print(f"error: {e}", file=sys.stderr)
                return 1
        return 0
    except (ScriptError, BuildError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def _check(a) -> int:
    script = parse_script(a.script)
    deck = read_deck(a.deck)
    res = check(script, deck)
    visible = [s for s in deck if not s.hidden]
    for info in visible:
        ss = script.slide(info.number)
        mark = "ok " if ss and ss.clicks == info.clicks else "ERR"
        words = len(ss.spoken_text.split()) if ss else 0
        print(f"{mark} slide {info.number:>3}: {info.clicks} click step(s), "
              f"{ss.clicks if ss else '-'} [click] marker(s), {words} words  {info.title!r}")
    for w in res.warnings:
        print(f"warning: {w}")
    for e in res.errors:
        print(f"error: {e}", file=sys.stderr)
    print("OK" if res.ok else f"{len(res.errors)} problem(s) found")
    return 0 if res.ok else 1


def _build(a) -> Path:
    script = parse_script(a.script)  # front matter supplies defaults; CLI flags win
    s = script.settings
    t = Timing()

    def pick(flag, key, default, conv=float):
        if flag is not None:
            return flag
        return conv(s[key]) if key in s else default

    timing = Timing(
        lead_in=pick(a.lead_in, "lead_in", t.lead_in),
        tail=pick(a.tail, "tail", t.tail),
        click_lead=pick(a.click_lead, "click_lead", t.click_lead),
    )
    from .tts import KokoroEngine, KokoroRuntime

    engine = KokoroEngine(
        voice=pick(a.voice, "voice", "af_heart", str),
        speed=pick(a.speed, "speed", 1.0),
        runtime=KokoroRuntime(device=a.device),
    )
    out = a.out or a.deck.with_name(a.deck.stem + "_video")
    build(a.deck, a.script, out, engine, timing)
    print(f"built: {out}")
    return out


if __name__ == "__main__":
    sys.exit(main())
