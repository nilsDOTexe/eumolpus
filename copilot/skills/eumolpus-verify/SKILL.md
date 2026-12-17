---
name: eumolpus-verify
description: Validates, reviews, audits motion craft, storyboards, previews key frames in a browser, compares converted PowerPoint decks against PDF references and packages Eumolpus lessons into lesson.zip using Eumolpus's own checker, review and runtime code. Use before delivering any lesson (new, PowerPoint-converted or edited), or whenever the user uploads a lesson.html to check, debug errors or review pacing and animations.
---

# Eumolpus Lesson Verifier & Packager

Every Eumolpus lesson—whether authored from scratch, converted from PowerPoint, or edited from Studio—**must** pass this skill's `check_lesson.py` before delivery. It runs Eumolpus's exact checker, director's review, motion craft audit, storyboard estimator, and browser preview, so a lesson that prints `CHECK OK` here imports cleanly into Eumolpus Studio.

## Files in this skill

Find this skill's folder: the folder containing this `SKILL.md` (if needed, search the filesystem for `check_lesson.py`).

| File | Purpose |
|---|---|
| `scripts/check_lesson.py` | Runs validation, design guard (`DESIGN KEPT`), reveal-order guard (`ORDER OK`), pacing review, motion craft profile, storyboard, browser preview, PDF comparison, and `--zip` packaging |
| `scripts/design.py` + `scripts/direct.py` | Design fingerprint verifier and element reveal-order validator (`validate_order`) |
| `scripts/eumolpus/` | Eumolpus's own parser, checker, timing estimator, review, and preview engine |
| `scripts/runtime/` + `assets/runtime.css.txt` | Eumolpus's deterministic browser runtime used for `--preview` and `--reference` |

## Step 1: Run the full check, review, storyboard & preview

```python
import subprocess, sys
verify_skill = "<this skill's folder>"
r = subprocess.run([sys.executable, f"{verify_skill}/scripts/check_lesson.py", "lesson.html",
                    "--storyboard", "--preview", "preview"], capture_output=True, text=True)
print(r.stdout, r.stderr)
```

For a **Studio Direction Pack** skeleton (`directed-skeleton.html` compiled from `pack/lesson-skeleton.html` + `plan.json`), run with `--skeleton` and `--brief`:
```python
r = subprocess.run([sys.executable, f"{verify_skill}/scripts/check_lesson.py", "directed-skeleton.html",
                    "--skeleton", "--brief", "pack/deck-brief.json", "--storyboard"], capture_output=True, text=True)
print(r.stdout, r.stderr)
```
*(`--skeleton` checks HTML, cues, `data-after` chains, `DESIGN KEPT`, `ORDER OK`, pacing review, and storyboard without failing on local `media/` files that stay inside Eumolpus Studio.)*

For a standalone converted PowerPoint deck where the user also attached a PDF export or PNG slides, add `"--brief", "lesson/direction-pack/deck-brief.json"` and `"--reference", "deck.pdf"`.

## Step 2: Read every section of the output and iterate

`check_lesson.py` prints six sections in order:

1. **Structural & Cue Check (`CHECK OK` / `CHECK FAILED`):**
   - Fix **every** `ERROR` and re-run until `CHECK OK` prints.
   - Fix every `WARNING` unless there is a clear, deliberate reason (e.g., an intentional silent pause slide).
   - For converted PowerPoint/PDF decks, confirm **`DESIGN KEPT`** and **`ORDER OK`** (when `--brief deck-brief.json` is passed). If `ORDER WARNING` appears (orphan floating text before its card, or a connector firing before its source/after its target), fix the beat/cluster order in `plan.json` and re-run `direct.py`. If `DESIGN CHANGED` appears, re-apply `plan.json` onto a clean `lesson-skeleton.html` / conversion via `direct.py` (use `--accept-design` only when the user explicitly asked for a design change).
2. **Director's Review (`REVIEW OK` or `TIP` lines):**
   - Flags dead air (`>= 12 s` static), late first change (`>= 7 s`), crowded `[click]`s (`< 1 s`), animations still running at the next step, busy slides (`> 3` motion families), too many steps (`> 6`), long slides (`> 75 s` or `> 150` words), bullet-list fatigue, missing transitions, excessive marks/emphasis, or missing pointing.
   - Fix every tip you cannot clearly justify.
3. **Motion Craft Profile (`MOTION PROFILE` + `CRAFT` lines):**
   - Summarizes FPS (`30` vs `60`), visual density (`<svg>`/`<img>`/`<table>`/`<math>`), motion palette, cues, transitions, Magic Move pairs, ambient motion, and CSS `@keyframes`.
   - Fix `CRAFT` suggestions before delivery: enable `data-fps="60"` when using springs/camera/travel/Magic Move/ambient, add `tabular-nums` for `count`, diversify beyond plain `fade`/`slide-up`, add inline SVG visuals where helpful, and verify Magic Move pairs have matching `data-morph-id` + `data-transition="morph"`.
4. **Storyboard (`--storyboard`):**
   - Prints every slide's exact estimated timestamps and the spoken words (`«…»`) at each cue.
   - Read it like a video director:
     - Does every `[click]` and `[mark]` land right on the phrase that names its visual?
     - Are steps spaced comfortably (`2` to `5 s` apart)?
     - Does something change within the first `7 s` and at least every `10–12 s`?
5. **Browser Preview & Layout Check (`--preview DIR`):**
   - Writes `DIR/overview.png` (final frame of every slide) and `DIR/slide-NN.png` (contact sheets after every step), plus layout warnings (`outside the slide`, `cut off`, `small text`, `close to slide edge`).
   - Fix **every** layout warning on newly authored slides (shorten copy, adjust font size or margins, tighten SVG `viewBox`). On converted PowerPoint decks, original layout remarks are summarized as a single `NOTE`—leave them alone to keep the deck's design.
   - If the sandbox prints `PREVIEW UNAVAILABLE`, continue cleanly—the check, review, motion profile, and storyboard still stand.
6. **PowerPoint Reference Comparison (`--reference deck.pdf`):**
   - Writes `DIR/compare.png` and `DIR/compare-NN.png` (`reference | lesson | differences in red`) plus `DIFFERS` lines when > 2% differs. Inspect differing slides and tell the user clearly why (usually a missing font or minor chart difference).

Repeat Step 1 until `CHECK OK`, clean review & motion profile, and zero layout warnings!

## Step 3: Package and deliver

Run `--zip` on the exact verified file:
```python
r = subprocess.run([sys.executable, f"{verify_skill}/scripts/check_lesson.py", "lesson.html",
                    "--no-review", "--zip", "lesson.zip"], capture_output=True, text=True)
print(r.stdout, r.stderr)
```
- `--zip` writes `lesson.zip` with `lesson.html` plus every referenced local file (`media/`, `fonts/`) **only** if `CHECK OK` and `DESIGN KEPT` pass.
- Offer **`lesson.zip`** as a download (or **`lesson.html`** alone if `wrote lesson.zip (lesson.html + 0 file(s))` reported 0 extra files).
- If `--preview` succeeded, show `preview/overview.png` so the user sees the visual result immediately.
- Give a short summary: slide count, estimated length, any conversion/font notes, and remind the user to **download the file right away** (session files are temporary) and drop it into Eumolpus Studio's library (or onto an existing lesson's **Upload** button to update it with a diff preview).

## Quick troubleshooting when checking a user's uploaded lesson

If a user uploads a broken `lesson.html` and asks what is wrong:
1. Run `check_lesson.py lesson.html --storyboard`.
2. Explain each `ERROR`, `WARNING`, and `TIP` in one plain sentence with its slide number.
3. Offer to fix them (switching to **`eumolpus-polish`** so untouched Studio edits stay intact).
