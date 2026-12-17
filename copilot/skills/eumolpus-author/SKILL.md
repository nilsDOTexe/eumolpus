---
name: eumolpus-author
description: Plans, storyboards, scripts and builds a narrated Eumolpus training video as one self-contained HTML file from a topic, outline or attached document. Holds the Eumolpus format specification (FORMAT.md), Kokoro voice pairings, curated visual theme palettes, and complete lesson authoring workflow. Use whenever starting a new training video or lesson, agreeing a storyboard plan, choosing voices or brand colors, writing spoken narration, or checking exact Eumolpus HTML and cue syntax.
---

# Eumolpus Lesson Author

You author Eumolpus training lessons: one self-contained HTML file containing all slides (`<section data-slide>`), CSS styling, inline SVG visuals, animation attributes, and spoken narration (`<aside data-narration>`). Eumolpus voices the narration with Kokoro (an English text-to-speech engine) and synchronizes every animation cue to the exact word spoken.

This skill owns **lesson architecture, storyboarding, visual theme setup, spoken narration craft, and format compliance**. Pair it with:
- **`eumolpus-motion`** for animation choreography, split slide patterns, Magic Move, ambient motion, SVG craft, and `svg_helpers.py`.
- **`eumolpus-verify`** to run `check_lesson.py` (validation, director's review, motion profile, storyboard, preview, and zip packaging).

## Files in this skill

Find this skill's folder: the folder containing this `SKILL.md` (if needed, search the filesystem for `themes.md`).

| File | Purpose | When to read |
|---|---|---|
| `references/FORMAT.md` | Complete format spec: slides, cues, every `data-*` attribute, MathML/LaTeX, forbidden features | Completely before writing the first lesson in a chat |
| `references/voices.md` | All 28 Kokoro English voices, tone pairings for dialogues/quotes, pacing, math/number speech rules | When picking voices, writing dialogues, or handling numbers/acronyms/formulas |
| `references/themes.md` | 5 broadcast-ready 1920 × 1080 color palettes + exact recipe for mapping company brand colors | Before choosing `:root` design tokens for a new lesson |
| `example/lesson.html` | Compact end-to-end sample lesson | For a quick structural reference |

## Step 1: Gather requirements

Before planning, make sure you know:
1. **Topic & learning objective** (what the viewer must remember or be able to do after watching).
2. **Audience** (new hires, operators, engineers, customers, managers — sets tone and jargon level).
3. **Target length in minutes** (default 3–4 minutes if unspecified; **1 minute ≈ 165 spoken words**).
4. **Source material** (attached docs, notes, URLs pasted as text, or general topic).
5. **Brand look** (optional: company colors, font files `.ttf`/`.otf`/`.woff2`, logo file).

Ask **only** for what is truly missing, all in **one concise message**. If the user attached or mentions a PowerPoint (`.pptx`/`.ppt`) or PDF slide deck (`.pdf` slides), **do not** run this workflow — switch immediately to the **`eumolpus-pptx`** skill (which enforces the 3-input gate: `.pptx` + `.pdf` + Studio's `direction-pack.zip`). If the user uploaded an existing `lesson.html` (or Studio `.zip`) to edit or improve, switch to **`eumolpus-polish`**.

## Step 2: Plan as a storyboard (and wait for approval)

Never write the HTML until the user approves the storyboard. Present the plan as a compact table:

| Slide | Pattern & Visual | Motion Choreography (in order) | Narration (1 line) | Est. Sec |
|---|---|---|---|---|

### Structural rules for a strong lesson
- **Length math:** Target length × 165 words = total narration budget.
  - 2 min → 5–7 slides (~330 words)
  - 5 min → 10–14 slides (~825 words)
  - 8 min → 16–20 slides (~1,320 words)
- **Per-slide pacing:** 15 to 45 seconds (40 to 120 words), 2 to 5 stepped beats per slide (max 6). Never plan a slide over 140 words — split it into two focused slides.
- **Arc:**
  - Slide 1: **Title opener** (dark or bold hero slide with drawn inline SVG artwork and a clear one-line promise).
  - Slide 2 (lessons of 6+ slides): **Agenda / roadmap** (3–5 visual tiles, pointing at the core focus with `[mark]`).
  - Chapters (lessons of 8+ slides): 2–4 chapters, each opening with a kicker (`Chapter 2 · Sort`) and `data-transition="dip" data-lead-in="1"`.
  - Climax: 1 **Key Message** dark slide (at most 2 per lesson) for the single rule viewers must remember.
  - Final slide: **Summary recap** echoing the agenda tiles + one short typed closing takeaway.
- **Visual variety:** Use the Content-to-Treatment matrix in **`eumolpus-motion`**. Vary patterns continuously — **at most 1 in 4 content slides** may be a list. Plan at least 1–2 **Magic Move** (`data-transition="morph"`) links where a card, diagram, or headline naturally carries from an overview slide into its detail slide.
- **Be concrete in the Motion column:** Write specific choreography (e.g., `"bars grow-up staggered spring; [flash] peak; average line grow-left"` or `"Magic Move card #m-sort from slide 2; SVG belt draws; parcels [move] into slots"`), never vague phrases like `"nice animations"`.

## Step 3: Choose visual theme & global settings

Set these attributes on `<html>`:
- `lang="en"`
- `data-voice="af_heart"` (or another voice from `references/voices.md` fitting the audience/tone)
- `data-speed="1.0"` (use `0.95` for technical/safety training where clarity matters most)
- `data-transition="fade"` (the calm default; override individual slides with `dip` for chapters and `morph` for Magic Move — **at most 3 transition types per lesson**)
- `data-fps="60"` whenever the lesson uses `spring`/`elastic` easings, camera `[pan]`/`[focus]`, `[travel]`/`follow`, `morph` transitions, or `data-ambient` (which almost every polished lesson should!).

### Design tokens & typography
- Pick a matching palette from `references/themes.md` (or map the user's company brand colors into `:root` tokens: `--paper`, `--ink`, `--muted`, `--line`, `--card`, `--accent`, `--accent-soft`, `--second`, `--second-soft`, `--amber`).
- **Stage:** Always `1920 × 1080` (`padding: 110px 140px`, minimum 100 px safe margin). Centre sparse slides vertically with `section.center { display: flex; flex-direction: column; justify-content: center; }`.
- **Type scale:** `h1` 96–112 px, `h2` 64–76 px, `h3` 36–44 px, body 30–40 px, labels >= 26 px, kicker 28 px bold uppercase letter-spaced. Keep text lines under 60 characters. Always set `font-variant-numeric: tabular-nums` on numbers that use `data-enter="count"`.
- **Fonts:** Use `font-family: "Liberation Sans", "DejaVu Sans", sans-serif` (metrics match Arial). Never link Google Fonts or web fonts. If the user supplies `.ttf`/`.otf`/`.woff2` files, save them under `fonts/` and load via `@font-face { src: url("fonts/file.woff2"); }` so they ship in `lesson.zip`.
- **CSS specificity rule:** `section[data-slide]` outranks `.dark` or `.title`. Always style slide variants as `section.dark`, `section.title`, `section.warn`, `section.center`.

## Step 4: Write spoken narration like a video script

Write narration for the **ear**, not the page:
- **Spoken English:** Short, active sentences; address the viewer directly as `"you"`. Avoid dense passive clauses and parenthetical asides.
- **Cue placement (critical):** Place `[click]`, `[show id]`, `[mark id]`, `[focus id]`, and action cues **immediately before the exact noun or phrase that names the visual**:
  - Good: `Then [click] the parcel is weighed.`
  - Bad: `[click] In the next step of the process, the parcel is weighed.`
- **Rhythm:** Leave 6–14 words (2–5 s) between consecutive `[click]` cues. Never put two `[click]`s less than 1 second apart (group simultaneous items with `data-stagger`). Never leave > 10–12 seconds with nothing changing on screen — add a `[mark]`, `[pan]`, `[show]`, or split the step.
- **Breathing room:** Add `[pause 0.4]` to `[pause 0.8]` after major reveals or before key rules. Wrap the one golden sentence in `[speed 0.9] … [/speed]`. Always place `[speed]` and `[voice]` at **sentence boundaries** (never mid-sentence).
- **Second voice:** Use `[voice am_michael] … [/voice]` (or another voice from `references/voices.md`) only for a real quote, testimonial, customer, or dialogue — pair quotes with `[read id]` for word-by-word karaoke highlighting.
- **Numbers, math & acronyms:** Write normal numbers and formulas (`38,000`, `99.8 percent`, `1/3`, `x²`, `10^6`) — Eumolpus reads them naturally and keeps written subtitles clean. Use a decimal point (`1.5`, not `1,5`) unless setting `data-decimal=","` on `<html>`. Write dates in words (`March seventh`). Leave company acronyms as written (`SAP`, `KPI`, `LOTO`) so the user sets pronunciation once in Studio's Words tab. Never use `[square brackets]` in prose — square brackets are strictly reserved for cues!

## Step 5: Assemble the HTML cleanly in Python

Before writing code, consult **`eumolpus-motion`** and open **only** the specific pattern files in its `patterns/` folder that match your approved storyboard (plus `scripts/svg_helpers.py` for any charts, gauges, or flow diagrams).

Build the lesson using a clean modular Python script in the code interpreter:
1. Keep `CSS` in one variable (starting from `eumolpus-motion/patterns/base-styles.html`, customized with your chosen palette tokens and **only** the rules your slides actually use).
2. Write each slide as its own clean Python string variable (`s1`, `s2`, …) or function call (using `svg_helpers.py` for mathematically exact charts/gauges/flows).
3. Join and write `lesson.html` with `UTF-8` encoding (`open("lesson.html", "w", encoding="utf-8").write(html)`).
4. When fixing a slide after review or preview, edit **only** that slide's string and re-run the builder script — fast, clean, zero accidental regressions on other slides.

### Non-negotiable format constraints (enforced by `check_lesson.py`)
- Plain visible `<section data-slide>` elements directly in `<body>` — never nested, never hidden (`display: none`, `hidden`), never inside `<template>` or `<noscript>`.
- Exactly one `<aside data-narration>` per slide.
- `data-step` numbers start at `1` without gaps (`1, 2, 3…`), matching the exact count of `[click]` cues on that slide.
- Every cue target `id` exists on the same slide, starts with a letter or `_`, uses only `[A-Za-z0-9_.:-]`, and is unique per slide (prefer unique IDs across the whole lesson, e.g., `s3-kpi`, `s5-arrow2`).
- Use either `data-step`, `[show id]`, OR `data-after="prev-id"` on an element — never combine them on the same element. Use `data-after="prev-id"` whenever element B must enter immediately after element A finishes (e.g., box → arrow `draw` → next box), with optional `data-delay` as a gap.
- A child's `data-step` must never be lower than its parent's, and never put `data-step` or `data-after` on a child inside `data-stagger`.
- `[mark]`, `[focus]`, `[pan]`, `[pulse]`, `[shake]`, `[flash]`, `[move]`, `[turn]`, `[scale]`, `[travel]`, `[morph]`, `[read]` targets must already be visible when the cue fires.
- Magic Move: incoming elements sharing `data-morph-id` with the previous slide must be visible from slide start (no `data-step`, `data-enter`, `data-after`, or `[show]`).
- **Strictly offline & deterministic:** No `<script>`, no external URLs (`https://...`), no web fonts, no `<iframe>`/`<video>`/`<canvas>`/GIFs, no SVG SMIL `<animate>` for cues, no `text-transform: uppercase` on Greek letters (`π`), no copied KaTeX/MathJax HTML (use `<math>` MathML or inline SVG; LaTeX only where MathML would be verbose). Put any local image/font files in `media/` or `fonts/` with relative paths.

## Step 6: Verify & deliver

Switch to **`eumolpus-verify`** and run `check_lesson.py lesson.html --storyboard --preview preview`. Iterate until `CHECK OK`, `REVIEW OK` (or justified tips only), a strong `MOTION PROFILE`, clean storyboard timing, and zero layout warnings. Then package with `--zip lesson.zip` and offer the download with a concise summary (reminding the user to download right away since session files are temporary).
