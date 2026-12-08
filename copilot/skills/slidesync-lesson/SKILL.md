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

- The stage is 1920 × 1080. Leave generous margins (at least 100 px). Titles 60 to 110 px, body text at least 30 px. Nothing may reach outside the stage. (Your checker can't measure these; SlideSync's layout check later warns about text smaller than 24 px, text closer than 40 px to the edge and anything outside the stage, so keep to them yourself.)
- Put all styling into one `<style>` block in `<head>`, with the colors as CSS variables (`--accent`, `--ink`, `--paper`, …) and the same look on every slide.
- Use `font-family: "Liberation Sans", "DejaVu Sans", sans-serif` unless the user provides font files: other names (Segoe UI, Calibri, Inter) fall back to DejaVu Sans, which is 10 to 15 % wider than Calibri or Arial, so leave room. **No external URLs** at all: no web fonts, no images from the internet, no scripts.
- Draw icons and illustrations as **inline SVG** (simple shapes, the lesson's colors). If you create image files, put them in a `media/` folder and refer to them as `media/name.png`.
- Every point that the narration introduces gets `data-step` and appears on its `[click]`. Titles may enter at the slide start with `data-enter` and a small `data-delay`.
- Slides are plain, visible `<section data-slide>` elements, never nested, never in `<template>` or `<details>`, never `display:none`/`hidden`, and no slide framework. Each `id` is used once per slide. An element has either `data-step` or a `[show]` cue, not both; a child's `data-step` is not lower than its parent's. `[focus]`/`[mark]` targets must already be visible when the cue fires.
- Formulas: prefer `<math>` (MathML) or SVG. LaTeX (`$x^2$`, `$$…$$`) is converted to MathML by SlideSync, but your checker can't confirm the conversion, so use it only for formulas MathML would make long. Don't use `text-transform: uppercase` on text with Greek letters (π would become Π); use `<span style="text-transform:none">π</span>`. Don't use SVG animation tags (`<animate>`) for cues.
- Use the effects with taste: `slide-up` or `fade` for most points, `pop` for a callout, `draw` for an SVG diagram, `zoom` for a big number, `type` for one short closing line. More effects (see "More effects" in FORMAT.md): `wipe-up`/`wipe-left`…, `iris`, `blur`, `grow-up` for bars and axes, `count` for a number that counts up, `data-stagger="0.12"` to bring in the children of a list or chart one after another, `data-ease="spring"`, `data-draw="sequence"` for diagrams; `[pulse id]`, `[shake id]`, `[flash id]` to emphasise something already visible. `[focus id]` once or twice in a lesson for a detail worth zooming into. `data-enter="words"` reveals a key sentence word by word. `[move id to other]` and `[travel id along path]` move something that is already visible (a token to its slot, a point along a curve), `[morph path to other]` reshapes an SVG path, and `[pan id]` walks the camera across a large diagram without dimming. Also available (see FORMAT.md): `[move id 300,-80]`, `[turn id 90]`, `[scale id 1.5]`, in-place `data-enter="move|morph|follow"`, `data-emphasis="pulse"`, `[read id]` for a read-along of a key sentence, `[focus id 1.5 dim=0.5]`, `[pulse id x2]`, `[flash id #ffd23f]`, `words-highlight`, `blur-up`, `data-ease="elastic"`, `data-stagger-from="center"`, `count` with `data-to`/`data-decimals`, `draw` with `data-draw-order`/`data-draw-delay`. Use them sparingly: one or two kinds of motion per slide read calmer than many.
- Transitions: set one calm transition for the whole lesson on `<html>` (`data-transition="fade"`), and `data-transition="dip"` on a slide that starts a new chapter. Use `push-left` only for a sequence of slides that belong together. Never mix many different transitions.
- Marks: `[mark id]` when the narration refers back to something already on the slide ("this number", "the second rule"), at most two or three per slide. Use `data-mark="highlight"` for a phrase in a sentence, `circle` for a number or icon, the default (underline or box) otherwise.
- Two speakers: only if the user asks for a dialogue or interview. Then use `[voice am_michael] … [/voice]` (or another voice from FORMAT.md) for the second speaker and keep each passage to a few sentences.

Narration rules:

- English, spoken style: short sentences, active voice, "you". Write numbers as they are spoken. Leave company acronyms as they are written (SAP, KPI): the user decides their pronunciation once in SlideSync's Words tab.
- One `[click]` per step, placed just before the words that introduce the point.
- Math may be written as math: 1/3, x², 10^6, P(A|B), f(x), ≤, √ are read aloud correctly ("one third", "x squared"), and subtitles show them as written. Write decimals with a point (1.5), or put `data-decimal=","` on `<html>` for a lesson written with decimal commas; write dates in words. Put `[speed]` and `[voice]` at sentence boundaries (the checker warns otherwise).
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
