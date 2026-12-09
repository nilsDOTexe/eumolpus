---
name: slidesync-lesson
description: Plans, directs and writes a narrated training video for SlideSync as one HTML file (slides, design, narration with cues that time every animation), from a topic or a document; converts the user's own PowerPoint, keeping its design, and only adds motion and narration to it; reviews its pacing and motion, previews its frames, checks it with SlideSync's checker and packages it as lesson.zip. Use when the user wants a new training video or lesson, gives a PowerPoint to turn into a video, approves a slide plan, asks to change, improve or convert a lesson, or uploads a lesson.html to edit or check.
---

# SlideSync lesson director

SlideSync turns one HTML file into a narrated training video: Kokoro (an English text-to-speech voice) speaks the
narration of each slide, and every element appears, moves or is highlighted exactly when the narration reaches its
cue. You write that HTML file, and you direct it like a video, not like a slide deck: what the viewer sees changes
with what they hear.

## The files in this skill

Find this skill's folder: the folder of this `SKILL.md` (if you don't know its path, search the file system for
`check_lesson.py`).

| File | What it is | When to read it |
|---|---|---|
| `DIRECTION.md` | How to direct: principles, pacing numbers, which layout and motion for which content, the meaning of every effect, mistakes to avoid | **Completely, before you plan the first lesson in a chat** |
| `FORMAT.md` | The exact format: slides, narration cues, every attribute and effect, rules | **Completely, before you write the first lesson** |
| `patterns.html` | 17 directed slide patterns (title, agenda, process, big number, chart, diagram with camera, comparison, journey, timeline, quote, …) with a comment on each, sharing one CSS design system | Before you write: the CSS and the patterns you plan to use |
| `example/lesson.html` | A short complete lesson | For a quick look at a whole file |
| `scripts/check_lesson.py` | Check, review, storyboard, preview, compare with the deck and zip (SlideSync's own code) | Run it, step 4 |
| `scripts/pptx_to_lesson.py` | Converts the user's PowerPoint into a lesson with the same design | "From a PowerPoint" |
| `scripts/direct.py` | Adds animations, timing and narration to a lesson from a JSON plan, without touching its design | "From a PowerPoint" |

## Step 1: Gather

Find out the topic, the audience, the target length in minutes and the source material (attached files or
text). Ask only for what is missing, all in one message.

- **A PowerPoint (.pptx):** don't plan or write slides. Follow **"From a PowerPoint"** below instead of steps 2
  and 3: the deck is converted with its design kept, and you only direct it.
- **Company design** (template, colours, fonts, logo): put the colours into the CSS tokens of `patterns.html`
  (`--ink`, `--paper`, `--accent`, `--teal`, …) and keep the rest of the design system.
- One minute of narration is about 165 words.

## Step 2: Plan as a storyboard

Show the plan as a table and wait until the user approves or changes it:

| Slide | Pattern | What the viewer sees, in order (and how it moves) | Narration in one line | Seconds |
|---|---|---|---|---|

- Choose each slide's pattern from **"Content to treatment" in DIRECTION.md**. Vary them: at most one slide in four
  is a list. A lesson of 5 minutes has about 10 to 14 slides.
- Slide 1 is a title slide, the last slide a summary with one closing line. A lesson of more than about 8 slides
  has 2 to 4 chapters, each starting with a kicker ("Stage 2 · Sort") and `dip`.
- One slide per 15 to 45 seconds (40 to 120 words), 2 to 5 steps per slide.
- The "what the viewer sees" column names the motion: "3 cards, one per click, slide-up; arrow grows before each",
  "number counts up, circle mark when referred back". Keep it short.
- Plan one key message slide (pattern 9) for the most important rule, at most two per lesson.

## Step 3: Write the lesson

Read `patterns.html` and build the lesson from its CSS and patterns. Write it with the code interpreter as
Python: one `CSS` string (the patterns' `<style>`, with the company tokens and only the rules the lesson uses) and
one string per slide, joined and written with `open("lesson.html", "w", encoding="utf-8").write(html)`. When you
fix one slide later, change only that string and write the file again.

**Direction** (details and numbers in DIRECTION.md):

- Every point the narration introduces appears on its own `[click]`, placed **right before the words that name
  it**: `Then [click] the parcel is weighed.` Titles and the frame of the slide may enter at the slide start
  (`data-enter` without a step, small `data-delay`s from top to bottom).
- One kind of motion for the content of a slide, plus at most one accent. The same kind of element moves the same
  way in the whole lesson. Effects carry meaning: grow for amounts, draw for diagrams, count for numbers, move for
  "this goes there", morph for a change of form, words for the key sentence.
- When the narration refers back to something visible, `[mark]` it (at most three per slide). `[pulse]`,
  `[shake]` (wrong examples only) and `[flash]` at most twice per slide. Camera (`[pan]`, `[focus]`, `[unfocus]`) on
  at most a third of the slides, for diagrams and detail, zoom 1.4 to 1.8.
- Something on screen changes every 3 to 8 seconds; never nothing for more than 12 seconds; never two [click]s
  less than a second apart (bring such items in together with `data-stagger`).
- Transitions: `<html data-transition="fade">`, `data-transition="dip"` plus `data-lead-in="1"` on chapter
  starts, `push-left` only for a slide that continues the previous one.

**Design** (details in DIRECTION.md, "Visual design for video"):

- Stage 1920 × 1080, padding at least 100 px, titles 60 to 112 px, body text at least 30 px, labels at least 26 px.
  Nothing may reach outside the stage. Fill the stage; centre sparse slides vertically.
- All styling in one `<style>` in `<head>`, colours as CSS variables. Style slide variants as `section.dark`,
  `section.title` (a plain `.title` loses against `section[data-slide]`).
- `font-family: "Liberation Sans", "DejaVu Sans", sans-serif` unless the user provides font files (other names
  fall back to DejaVu Sans, 10 to 15 % wider). **No external URLs**: no web fonts, no images from the internet, no
  scripts. Icons and illustrations as inline SVG in the lesson's colours; give every part that moves, is marked or is
  a camera target an `id`. Image files go in `media/` (`media/name.png`).
- Numbers that count: `font-variant-numeric: tabular-nums`.

**Narration:**

- English, spoken style: short sentences, active voice, "you". 40 to 120 words per slide.
- Numbers and symbols may be written normally (38,000, 99.8 percent, 1/3, x²); they are read correctly and the
  subtitles show them as written. Decimals with a point; dates in words. Leave company acronyms as written (SAP, KPI):
  the user sets their pronunciation once in SlideSync's Words tab.
- `[pause 0.5]` after a big reveal or before the key sentence; `[speed 0.9] … [/speed]` around the key sentence;
  `[speed]` and `[voice]` only at sentence boundaries.
- A second voice (`[voice am_michael] … [/voice]`, others in FORMAT.md) only for a statement by a person in the
  lesson (a colleague, a customer) or when the user asks for a dialogue; `[read id]` when the voice reads the text on
  screen aloud.

**Format rules the checker enforces** (all in FORMAT.md): slides are plain, visible `<section data-slide>`
elements, never nested; one `<aside data-narration>` per slide; `data-step` numbers count 1, 2, 3 … without gaps and
the narration has exactly one `[click]` per step; every cue names an `id` on the same slide, unique per slide; an
element has either `data-step` or a `[show]` cue, not both; a child's `data-step` is not lower than its parent's;
`[mark]`, `[focus]`, emphasis and move cues need their target visible when they fire. Square brackets in narration
are only for cues. No `<script>`, no SVG `<animate>`, no `text-transform: uppercase` on Greek letters. Formulas as
`<math>` (MathML) or SVG; LaTeX only where MathML would be long.

## Step 4: Check, review and look

Run the script on the file:

```python
import subprocess, sys
skill = "<this skill's folder>"
r = subprocess.run([sys.executable, f"{skill}/scripts/check_lesson.py", "lesson.html", "--storyboard",
                    "--preview", "preview"], capture_output=True, text=True)
print(r.stdout, r.stderr)
```

It prints, in this order:

1. **The check:** every problem with its slide and line, then `CHECK OK` or `CHECK FAILED`. Fix every ERROR and run
   it again until it prints `CHECK OK`. Fix warnings unless there is a good reason.
2. **The review:** `TIP` lines about pacing and motion (nothing changes for 15 s, steps too close, an animation still
   running at the next step, a busy slide, too many lists, transitions, marks, camera), then `REVIEW OK` or the
   number of tips. Fix the tips; keep one only for a reason you can name.
3. **The storyboard** (with `--storyboard`): per slide, every moment something changes, with the seconds (estimated
   from the text, within about 10 %) and the words spoken at that moment. Read it like a director: does each cue sit
   on the word it belongs to? Are the steps 2 to 5 s apart? Does each slide show something new within 7 s?
4. **The preview** (with `--preview DIR`): `DIR/overview.png` (every slide as it ends) and one contact sheet per slide
   with a frame after every step, plus layout `WARNING`s (text outside the slide, cut off, too small, at the edge).
   Look at the images if you can; fix every layout warning. If it prints `PREVIEW UNAVAILABLE`, the sandbox has no
   browser: skip the preview, keep the sizes and margins above, and rely on the check and the review.

Repeat until the check is OK, the review has no tips you can't justify, and the preview has no layout warnings.
Tell the user only what affects them.

## Step 5: Deliver

```python
r = subprocess.run([sys.executable, f"{skill}/scripts/check_lesson.py", "lesson.html", "--zip", "lesson.zip"],
                   capture_output=True, text=True)
print(r.stdout, r.stderr)
```

This writes `lesson.zip` with the HTML and every file it uses (only if the check passes). Offer `lesson.zip` (or
`lesson.html` if the lesson uses no other files) as a download, with a short summary: slides, estimated length,
anything the user should know. If the preview worked, show `overview.png` too. Tell the user to download the lesson
right away, because generated files are kept only for this chat. In SlideSync Studio they drop it into the library,
or onto an existing lesson to replace it.

## From a PowerPoint

The user's deck is the design. The video must look **exactly** like it: every slide, position, colour, font,
picture and word stays. You add only motion, timing and narration. DIRECTION.md and `patterns.html` are your
inspiration for *how things move and when*, never for layout, colours, fonts or content. Don't rebuild, restyle,
reword, move, add or remove anything on the slides, not even to fix a layout warning, unless the user asks.

1. **Convert** (no python-pptx, no rewriting by hand):
   `python {skill}/scripts/pptx_to_lesson.py deck.pptx --out lesson` (add `--fonts DIR` with font files the user
   attached: .ttf, .otf or .woff). An old `.ppt`: ask for a `.pptx` (PowerPoint: File > Save As). It writes
   `lesson/lesson.html`, `lesson/media/` and `lesson/conversion.txt`. Read the whole report: **FONTS** (a font that
   is NOT AVAILABLE changes letter shapes and may move line breaks: tell the user and offer to use their font
   files), **NOT CONVERTED EXACTLY** (tell the user each point in plain words), and per slide the element ids,
   PowerPoint's own animations and transition, and the speaker notes.
2. **Look:** `check_lesson.py lesson/lesson.html --preview preview`. If the user gave a PDF export of the deck or
   its slides as PNG files, add `--reference deck.pdf`: every slide next to PowerPoint's own picture of it
   (`preview/compare.png`, `DIFFERS` lines). Look at slides that differ and tell the user why (usually a missing
   font or a chart PowerPoint draws a little differently). Without a reference, compare `overview.png` with the deck
   yourself if you can see it.
3. **Plan the direction** as the storyboard table of step 2 (the "Pattern" column becomes "PowerPoint animation"):
   per slide, what appears on which `[click]` and how it moves, and one line of narration. Start from the deck's
   own animations in conversion.txt (their order and the effect named after ≈) and improve with DIRECTION.md: the
   point appears right before the words that name it, one kind of motion per slide, marks when the voice refers
   back. Wait for the user's approval.
4. **Narration:** from the speaker notes (in English: translate them), rewritten in spoken style with cues; from the
   slide's text where there are no notes. 40 to 120 words per slide.
5. **Apply** with a plan file and `direct.py`, never by editing the HTML:

```python
import json, subprocess, sys
plan = {"lesson": {"data-transition": "fade"},
        "slides": {"2": {"elements": {"s2-title-1": {"data-enter": "fade"},
                                      "s2-content-2-p1": {"data-step": "1", "data-enter": "slide-up"},
                                      "s2-content-2-p2": {"data-step": "2", "data-enter": "slide-up"}},
                         "wrap": [{"in": "s2-content-2-p2", "text": "40 %", "id": "s2-forty"}],
                         "narration": "Two rules. [click] First, … [click] Second, [mark s2-forty] forty percent …"}}}
open("plan.json", "w", encoding="utf-8").write(json.dumps(plan, ensure_ascii=False, indent=1))
subprocess.run([sys.executable, f"{skill}/scripts/direct.py", "lesson/lesson.html", "plan.json"])
```

   Targets are the ids in conversion.txt: a shape or text box (`#s2-content-2`), its paragraphs (`-p1`, `-p2` …:
   one point per click), table rows (`-r1` …), chart series (`-s1` …), a group's parts. `wrap` gives a word or number
   its own id for `[mark]`. Leave elements from the layout or master (logo, footer, page number) alone. Good
   effects on converted slides: `fade`, `slide-up`/`-left`/`-right`, `wipe`, `zoom`, `blur-up`, `pop`; `[mark]`,
   `[focus]` and `[pulse]` work on any id. Run `direct.py` again with a corrected plan to change something.
6. **Check** as in step 4: it must print `DESIGN KEPT` and `CHECK OK`. `DESIGN CHANGED` means something else than
   animations and narration changed: convert again and re-apply the plan. Only if the user asked for a design
   change, run the check with `--accept-design`. Layout remarks of a converted deck are summed up in one `NOTE`:
   leave them. Then step 5.

## Changing a lesson

- If the user uploads a `lesson.html` (usually exported from SlideSync Studio with **Export → for Copilot**), it is
  the **newest version**: edit that file, not one you wrote earlier in this chat. Studio stores the user's tweaks in
  it (`[click +0.3]`, `[pause 0.5]`, `[voice …]`, `[mark …]`, `data-duration`, `data-delay`, `data-lead-in`,
  `data-tail`, `data-transition`, `data-mark`). Keep every one of them in the parts you don't change.
- Edit with targeted string replacements on that file, not by regenerating it.
- The export comes with a message that lists the problems SlideSync found. Fix those as well as what the user asks
  for.
- Change only what the user asks for, then step 4 and step 5 again.
- "Make it better / more engaging": run the review and the storyboard first, then fix what they show with
  DIRECTION.md (patterns instead of lists, steps on the right words, marks where the voice refers back).

## Checking a lesson

If the user uploads a lesson and asks what is wrong (or reports errors from SlideSync's check), run the script on
it, explain each problem and each tip in one short sentence, and offer to fix them.
