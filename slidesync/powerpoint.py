"""`slidesync render`: apply a timeline to a copy of the deck and export an MP4 with PowerPoint.

Windows + PowerPoint only (uses COM via pywin32). PowerPoint itself makes every change, so
the timed deck is always a valid file you can open and inspect.

What happens per slide:
  0. If the slide has no animations of its own, shapes named click1, click2, ... get an
     entrance animation (fade by default) as On-Click steps 1, 2, ...
  1. Every animation effect is set to "With Previous" with an absolute delay computed by
     `timing.schedule`, so On-Click steps fire at their [click] time and effects inside a
     step keep their original choreography.
  2. The slide's narration WAV is embedded (off-slide, invisible) and starts with the slide.
     Audio and animations share the slide's own timeline, so they cannot drift apart.
  3. The slide auto-advances after its narration.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .deck import click_step_of
from .timing import AFTER_PREVIOUS, ON_CLICK, WITH_PREVIOUS, Effect, schedule

msoTrue, msoFalse = -1, 0
TRIGGERS = {1: ON_CLICK, 2: WITH_PREVIOUS, 3: AFTER_PREVIOUS}
msoAnimTriggerOnPageClick, msoAnimTriggerWithPrevious = 1, 2
# Entrance effects used for shapes named clickN.
EFFECTS = {"fade": 10, "appear": 1, "wipe": 22, "fly in": 2}
msoAnimEffectMediaPlay = 83
ppEffectNone = 0
VIDEO_STATUS = {0: "none", 1: "in progress", 2: "queued", 3: "done", 4: "failed"}
NARRATION_NAME = "slidesync narration"


class RenderError(Exception):
    pass


def render(out: Path, deck: Path | None = None, height: int = 1080, fps: int = 30, quality: int = 85,
           video: bool = True, visible: bool = False, effect: str = "fade", log=print,
           progress=lambda done, total: None) -> Path:
    """Write out/timed.pptx and (if video) out/video.mp4. Returns the path of the last one."""
    try:
        import pythoncom
        import win32com.client
    except ImportError as e:
        raise RenderError("Rendering needs Windows with PowerPoint and pywin32 (pip install pywin32).") from e

    out = out.resolve()
    tl = json.loads((out / "timeline.json").read_text(encoding="utf-8"))
    src = Path(deck or tl["deck"]).resolve()
    timed = out / "timed.pptx"
    shutil.copyfile(src, timed)

    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("PowerPoint.Application")
        pres = app.Presentations.Open(str(timed), msoFalse, msoFalse, msoTrue if visible else msoFalse)
        try:
            n = len(tl["slides"])
            for i, s in enumerate(tl["slides"]):
                added = _apply_slide(pres.Slides(s["number"]), s, out, EFFECTS.get(effect, EFFECTS["fade"]))
                how = f", animated {added} named shape(s)" if added else ""
                log(f"slide {s['number']:>3}: timed ({len(s['clicks'])} click(s), {s['duration']:.2f}s{how})")
                progress(i + 1, n if not video else 2 * n)
            pres.Save()
            log(f"timed deck: {timed}")
            if not video:
                return timed
            mp4 = out / "video.mp4"
            if mp4.exists():
                mp4.unlink()
            log(f"exporting video ({height}p, {fps} fps); PowerPoint needs roughly the video's length...")
            pres.CreateVideo(str(mp4), True, 5, height, fps, quality)
            _wait_for_video(pres, tl["total_duration"], log, started=time.time(),
                            progress=lambda f: progress(n + int(f * n), 2 * n))
            log(f"video: {mp4}")
            return mp4
        finally:
            pres.Close()
            if app.Presentations.Count == 0:
                app.Quit()
    finally:
        pythoncom.CoUninitialize()


def _apply_slide(slide, entry: dict, out: Path, effect_id: int = EFFECTS["fade"]) -> int:
    """Time one slide. Returns how many named shapes got an animation added."""
    seq = slide.TimeLine.MainSequence
    added = _animate_named_shapes(slide, seq, effect_id)
    effects = [seq.Item(i) for i in range(1, seq.Count + 1)]
    plan = [
        Effect(
            trigger=TRIGGERS.get(e.Timing.TriggerType, WITH_PREVIOUS),
            delay=e.Timing.TriggerDelayTime,
            duration=e.Timing.Duration,
            repeat=_repeat(e),
        )
        for e in effects
    ]
    clicks = entry["clicks"]
    n_click = sum(p.trigger == ON_CLICK for p in plan)
    if n_click != len(clicks):
        raise RenderError(
            f"Slide {entry['number']}: deck has {n_click} On-Click steps but the timeline has "
            f"{len(clicks)}. Re-run 'slidesync build' after changing the deck."
        )
    starts = schedule(plan, clicks)
    # Two passes: changing trigger types regroups effects, so set all triggers first.
    for e in effects:
        e.Timing.TriggerType = msoAnimTriggerWithPrevious
    for e, start in zip(effects, starts):
        e.Timing.TriggerDelayTime = start

    wav = str(out / entry["audio"])
    shp = slide.Shapes.AddMediaObject2(wav, msoFalse, msoTrue, -200, -200, 48, 48)
    shp.Name = NARRATION_NAME
    _remove_effects_for(slide, shp)
    play = seq.AddEffect(shp, msoAnimEffectMediaPlay, 0, msoAnimTriggerWithPrevious, 1)
    play.Timing.TriggerDelayTime = 0

    tr = slide.SlideShowTransition
    extra = 0.0
    try:
        if tr.EntryEffect != ppEffectNone:
            extra = float(tr.Duration)
    except Exception:
        pass
    tr.AdvanceOnClick = msoFalse
    tr.AdvanceOnTime = msoTrue
    tr.AdvanceTime = round(entry["duration"] + extra, 2)
    return added


def _animate_named_shapes(slide, seq, effect_id: int) -> int:
    """Shapes named clickN -> entrance effect on click N, unless the slide has its own clicks."""
    if any(seq.Item(i).Timing.TriggerType == msoAnimTriggerOnPageClick for i in range(1, seq.Count + 1)):
        return 0
    steps: dict[int, list] = {}
    for i in range(1, slide.Shapes.Count + 1):
        shp = slide.Shapes.Item(i)
        n = click_step_of(shp.Name)
        if n is not None:
            steps.setdefault(n, []).append(shp)
    count = 0
    for n in sorted(steps):
        for j, shp in enumerate(steps[n]):
            trigger = msoAnimTriggerOnPageClick if j == 0 else msoAnimTriggerWithPrevious
            eff = seq.AddEffect(shp, effect_id, 0, trigger, -1)
            if effect_id != EFFECTS["appear"]:
                eff.Timing.Duration = 0.5
            count += 1
    return count


def _repeat(effect) -> float:
    try:
        return float(effect.Timing.RepeatCount)
    except Exception:
        return 1.0


def _remove_effects_for(slide, shp) -> None:
    """Inserting media can add a default click-to-play trigger; remove it."""
    seqs = [slide.TimeLine.MainSequence] + [
        slide.TimeLine.InteractiveSequences.Item(i)
        for i in range(1, slide.TimeLine.InteractiveSequences.Count + 1)
    ]
    for seq in seqs:
        for i in range(seq.Count, 0, -1):
            try:
                if seq.Item(i).Shape.Name == shp.Name:
                    seq.Item(i).Delete()
            except Exception:
                pass


def _wait_for_video(pres, total: float, log, started: float, progress=lambda f: None) -> None:
    last = -1
    while True:
        status = pres.CreateVideoStatus
        if status == 3:
            return
        if status == 4:
            raise RenderError("PowerPoint reported that the video export failed.")
        if status == 0:
            raise RenderError("PowerPoint did not start the video export.")
        elapsed = int(time.time() - started)
        progress(min(0.95, elapsed / max(total * 1.5, 1)))  # PowerPoint reports no percentage
        if elapsed // 30 != last:
            last = elapsed // 30
            log(f"  ... {VIDEO_STATUS.get(status, status)}, {elapsed}s elapsed (video length {total:.0f}s)")
        time.sleep(2)
