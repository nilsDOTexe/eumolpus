---
name: eumolpus-polish
description: Edits, updates, round-trips and upgrades existing Eumolpus lesson HTML files—especially lessons exported from Eumolpus Studio with manual timeline tweaks or Review Mode timestamped notes—using surgical slide patching (patch_lesson.py) that preserves every Studio edit verbatim. Use whenever the user uploads a lesson.html or lesson.zip to edit, fix issues from Studio's Check tab, address Review Mode notes, or asks to make a lesson better, more dynamic or less boring.
---

# Eumolpus Lesson Editor & Animation Upgrader

When a user uploads an existing `lesson.html` (or `.zip` exported from Eumolpus Studio), **that uploaded file is the single source of truth**—never edit an older version from earlier in the chat, and **never** regenerate the whole file from scratch.

Eumolpus Studio stores the user's careful timeline work directly inside the HTML: shifted cue offsets (`[click +0.3]`, `[show tip -0.4]`), `[pause]`, `[voice]`, `[speed]`, `[mark]`, `[word](/phonemes/)`, `data-duration`, `data-delay`, `data-after`, `data-lead-in`, `data-tail`, `data-transition`, `data-transition-duration`, `data-mark`, `data-mark-color`, `data-mark-fit`, `data-ambient`, `data-morph-id`, `data-fps`, `data-decimal`, and `data-skip`. **Every single one of these must survive untouched in every slide you did not change.**

## Files in this skill

Find this skill's folder: the folder containing this `SKILL.md` (if needed, search the filesystem for `patch_lesson.py`).

| File | Purpose |
|---|---|
| `scripts/patch_lesson.py` | Safe stdlib CLI: `inspect`, `get`, `replace`, `insert`, `delete`, and `audit-preserved` (verifies untouched slides kept every Studio edit byte-for-byte!) |
| `references/upgrade-playbook.md` | Concrete recipes for transforming flat, static, or bullet-heavy lessons into vivid animated videos ("Make it better") |

## Step 1: Unpack & inspect the uploaded lesson

If the user uploaded a `.zip`, unzip it into a clean working folder `work/` (keeping `media/` and `fonts/` intact beside `lesson.html`). Make an untouched backup copy `orig.html` before any edit!

Inspect the lesson structure and Studio tweaks:
```python
import shutil, subprocess, sys
polish_skill = "<this skill's folder>"
shutil.copyfile("work/lesson.html", "orig.html")
r = subprocess.run([sys.executable, f"{polish_skill}/scripts/patch_lesson.py", "inspect", "work/lesson.html"],
                   capture_output=True, text=True)
print(r.stdout, r.stderr)
```

Also run **`eumolpus-verify`**'s `check_lesson.py work/lesson.html --storyboard` to see current errors, review tips, motion profile, and exact second-by-second cue timing.

## Step 2: Map EVERY request, Studio Check issue, and Review Mode note

When the user pasted the message from **Studio → Export**, it may include up to three sections—handle **all** of them systematically:
1. **`Eumolpus found these problems`:** Exact errors/warnings/layout issues by slide & line. Fix every one.
2. **`Review notes from watching the video`:** Timestamped viewer feedback like:
   `- Slide 4 (01:12): This chart appears too late [near "Monday is the peak"]`
   `- Slide 7 (02:05): Too much text, hard to follow`
   Map each note to its exact slide and spoken phrase in the storyboard!
3. **`Please change this`:** The user's explicit edit or upgrade request.

**Check if this is a converted PowerPoint or PDF deck!** Look for `Deck import` in `inspect` output. If so, **do not alter its visual design** unless the user explicitly asked for a design change—use **`eumolpus-pptx`**'s `direct.py` (`plan.json`) instead of hand-editing layout/styles!

## Step 3: Edit ONLY the target slides with `patch_lesson.py`

1. Extract only the slide(s) you need to change:
   ```python
   r = subprocess.run([sys.executable, f"{polish_skill}/scripts/patch_lesson.py", "get", "work/lesson.html", "4"],
                      capture_output=True, text=True)
   print(r.stdout)
   ```
2. Write the updated `<section data-slide>…</section>` to a temp file (e.g., `slide4.html`), keeping any Studio timing tweaks on untouched parts of that slide!
3. Apply surgically:
   - Replace slide N: `patch_lesson.py replace work/lesson.html 4 slide4.html`
   - Insert a new slide after slide N (`0` = at start): `patch_lesson.py insert work/lesson.html 4 new_slide.html`
   - Delete slide N: `patch_lesson.py delete work/lesson.html 6`
4. If adding new CSS rules for a newly designed slide (e.g., from **`eumolpus-motion`**), **append** those rules cleanly inside `<style>` without deleting or renaming existing CSS classes used by other slides!
5. If upgrading the whole lesson to 60 fps (`data-fps="60"`), add `data-fps="60"` on `<html>` without stripping `data-voice`, `data-speed`, `data-transition`, or `data-decimal`.

## Step 4: "Make it better / more dynamic" workflow

When the user asks to improve an existing lesson's pacing, visuals, or animations:
1. Run `check_lesson.py work/lesson.html --storyboard` (from **`eumolpus-verify`**) and read every `TIP` and the `MOTION PROFILE`.
2. Read `references/upgrade-playbook.md` and consult **`eumolpus-motion`** for the specific replacement patterns needed.
3. Present a **concise upgrade table** (which slides you propose transforming, what problem each fixes, and the exact new animation choreography—noting which slides stay untouched to preserve Studio timing) and wait for approval if making major structural/visual changes. (For small targeted fixes from Studio Export, apply them directly!)
4. Apply the approved upgrades slide by slide with `patch_lesson.py`, preserving all untouched slides verbatim.

## Step 5: Audit Studio-tweak preservation & verify

Before delivering, run **both** audits:

1. **Preservation audit** (list the 1-based slide numbers you intentionally modified):
   ```python
   r = subprocess.run([sys.executable, f"{polish_skill}/scripts/patch_lesson.py", "audit-preserved",
                       "orig.html", "work/lesson.html", "--changed", "4,5"], capture_output=True, text=True)
   print(r.stdout, r.stderr)
   ```
   Confirm `PRESERVED OK`! If any untouched slide changed or lost a Studio attribute/cue offset, fix immediately.

2. **Full verification & packaging** via **`eumolpus-verify`**:
   Run `check_lesson.py work/lesson.html --storyboard --preview preview`, iterate until `CHECK OK`, clean review, and zero layout warnings, then package with `--zip lesson.zip` (or offer `lesson.html` if there are no local media/font files). Summarize exactly what changed per slide and remind the user to upload it via Studio's **Upload** button (which previews the diff before applying) and to download right away.
