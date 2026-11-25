---
name: slidesync-lesson
description: Writes a narrated training lesson for SlideSync as one HTML file (slides, styling and narration with [click] cues), from a topic, a document or an existing PowerPoint, checks it with SlideSync's checker and packages it as lesson.zip. Use when the user wants a new training video or lesson, approves a slide plan, asks to change a lesson, uploads a lesson.html to edit or check, or asks to convert a PowerPoint into a SlideSync lesson.
---

# SlideSync lesson writer

SlideSync turns one HTML file into a narrated training video: it voices the narration in each slide with the Kokoro text-to-speech voice and shows every element exactly when the narration reaches its cue. You write that HTML file. The format is in `FORMAT.md` in this skill's folder: **read it completely before you write the first lesson.** `example/lesson.html` is a complete, good-looking lesson that uses every feature: read it too and match its quality.

Find this skill's folder: the folder of this `SKILL.md`. If you don't know its path, search the file system for `check_lesson.py`.

## Step 1: Gather

Find out the topic, the audience, the target length in minutes and the source material (attached files or text). Ask only for what is missing, in one message.

- If the user attaches a **PowerPoint** to convert: read it with the code interpreter (python-pptx: slide titles, texts, the order of the points, speaker notes, and the theme colors and fonts). Its speaker notes are the first draft of the narration. Keep its content and order; rebuild the design in HTML with its colors.
- If the user describes or attaches their **company design** (template, colors, fonts, logo): use those colors and fonts in the lesson's CSS for every slide.
- One minute of narration is about 150 words.

## Step 2: Plan

Show the plan as a table: Slide | Title | What appears, in order | Words of narration. Wait until the user approves or changes it.

- One slide per 30 to 60 seconds of narration. At most 5 points that appear one by one per slide.
- Slide 1 is a title slide. The last slide is a short summary.
- Vary the slide designs: a list, cards in a row, a big number, a diagram drawn in SVG, a quote, a comparison. Don't make every slide a bullet list.

## Step 3: Write the lesson

Write the whole file in one go with the code interpreter (`open("lesson.html", "w", encoding="utf-8").write(html)`), following `FORMAT.md` exactly.

Design rules, so the video looks professional:

- The stage is 1920 × 1080. Leave generous margins (at least 100 px). Titles 60 to 110 px, body text at least 30 px. Nothing may reach outside the stage.
- Put all styling into one `<style>` block in `<head>`, with the colors as CSS variables (`--accent`, `--ink`, `--paper`, …) and the same look on every slide.
- Use system fonts (Segoe UI, Arial, DejaVu Sans, Liberation Sans) unless the user provides font files. **No external URLs** at all: no web fonts, no images from the internet, no scripts.
- Draw icons and illustrations as **inline SVG** (simple shapes, the lesson's colors). If you create image files, put them in a `media/` folder and refer to them as `media/name.png`.
- Every point that the narration introduces gets `data-step` and appears on its `[click]`. Titles may enter at the slide start with `data-enter` and a small `data-delay`.
- Use the effects with taste: `slide-up` or `fade` for most points, `pop` for a callout, `draw` for an SVG diagram, `zoom` for a big number, `type` for one short closing line. `[focus id]` once or twice in a lesson for a detail worth zooming into.
- Transitions: set one calm transition for the whole lesson on `<html>` (`data-transition="fade"`), and `data-transition="dip"` on a slide that starts a new chapter. Use `push-left` only for a sequence of slides that belong together. Never mix many different transitions.
- Marks: `[mark id]` when the narration refers back to something already on the slide ("this number", "the second rule"), at most two or three per slide. Use `data-mark="highlight"` for a phrase in a sentence, `circle` for a number or icon, the default (underline or box) otherwise.
- Two speakers: only if the user asks for a dialogue or interview. Then use `[voice am_michael] … [/voice]` (or another voice from FORMAT.md) for the second speaker and keep each passage to a few sentences.

Narration rules:

- English, spoken style: short sentences, active voice, "you". Write numbers as they are spoken. Leave company acronyms as they are written (SAP, KPI): the user decides their pronunciation once in SlideSync's Words tab.
- One `[click]` per step, placed just before the words that introduce the point.
- 40 to 120 words per slide.

## Step 4: Check

Run the checker on the file:

```python
import subprocess, sys
skill = "<this skill's folder>"
r = subprocess.run([sys.executable, f"{skill}/scripts/check_lesson.py", "lesson.html"], capture_output=True, text=True)
print(r.stdout, r.stderr)
```

It prints every problem with its slide and line, and `CHECK OK` when the lesson is valid. Fix every ERROR and run it again until it prints `CHECK OK`. Fix warnings unless there is a good reason.

## Step 5: Deliver

Package and offer the lesson:

```python
r = subprocess.run([sys.executable, f"{skill}/scripts/check_lesson.py", "lesson.html", "--zip", "lesson.zip"], capture_output=True, text=True)
print(r.stdout, r.stderr)
```

This writes `lesson.zip` with the HTML and every file it uses (only if the check passes). Offer `lesson.zip` (or `lesson.html` if the lesson has no other files) as a download and tell the user to download it right away, because generated files are kept only for this chat. In SlideSync Studio they drop it into the library, or onto an existing lesson to replace it.

## Changing a lesson

- If the user uploads a `lesson.html` (usually exported from SlideSync Studio with **Export → for Copilot**), it is the **newest version**: edit that file, not one you wrote earlier in this chat. Studio stores the user's tweaks in it (`[click +0.3]`, `[pause 0.5]`, `[voice …]`, `[mark …]`, `data-duration`, `data-delay`, `data-lead-in`, `data-tail`, `data-transition`, `data-mark`). Keep every one of them that belongs to a part you don't change.
- The export comes with a message that lists the problems SlideSync found. Fix those as well as what the user asks for.
- Change only what the user asks for, check again (step 4) and deliver again (step 5).

## Checking a lesson

If the user uploads a lesson and asks what is wrong (or reports errors from SlideSync's check report), run the checker on it, explain each problem in one short sentence, and offer to fix it.
