---
name: eumolpus-pptx
description: Converts a user's PowerPoint deck (.pptx) into a Eumolpus lesson preserving every slide's exact layout, colors, fonts, shapes, tables, charts and pictures, then directs rich animations, timing and English narration using direct.py without touching the design (DESIGN KEPT). Use whenever the user attaches a PowerPoint presentation (.pptx or .ppt) to turn into a narrated training video.
---

# Eumolpus PowerPoint Converter & Director

When the user gives you a PowerPoint presentation, **the deck IS the design**. Every slide's position, colors, fonts, logos, pictures, shapes, tables, charts, and slide text stay exactly as in PowerPoint. You never rebuild, restyle, reword, move, add, or remove anything on the slides (not even for layout remarks) unless the user explicitly asks you to change the design.

You add **only** animations (`data-*`), `wrap` spans for pointing, timing, and spoken English narration—strictly via `direct.py`—and `eumolpus-verify` confirms `DESIGN KEPT`.

## Files in this skill

Find this skill's folder: the folder containing this `SKILL.md` (if needed, search the filesystem for `pptx_to_lesson.py`).

| File | Purpose |
|---|---|
| `scripts/pptx_to_lesson.py` | Converts `.pptx` into `lesson/lesson.html`, `lesson/media/`, `lesson/conversion.txt` and `lesson/deck_map.json` (stdlib only—never use `python-pptx` or hand-rewrite!) |
| `scripts/direct.py` | Applies a JSON direction plan (`data-*` attributes, `wrap` spans, and `<aside data-narration>`) while mathematically guarding the design |
| `scripts/design.py` | Design fingerprint verifier used by `direct.py` and `check_lesson.py` |
| `references/pptx-directing.md` | Specialist playbook for creating studio-grade motion (charts, tables, wraps, camera tours, Magic Move, ambient) on converted decks |

## Step 1: Convert the deck

If the user attached an old `.ppt` (or `.pps`/`.odp`/`.key`), ask them to save it as `.pptx` in PowerPoint (**File → Save As → PowerPoint Presentation**) and attach that.

Run the converter in the code interpreter:
```python
import subprocess, sys
pptx_skill = "<this skill's folder>"
cmd = [sys.executable, f"{pptx_skill}/scripts/pptx_to_lesson.py", "deck.pptx", "--out", "lesson"]
# If the user also attached .ttf/.otf/.woff font files, put them in a folder and add: "--fonts", "user_fonts"
r = subprocess.run(cmd, capture_output=True, text=True)
print(r.stdout, r.stderr)
```

Read the **entire** `lesson/conversion.txt` report carefully (and `lesson/deck_map.json` when inspecting complex diagrams):
- **FONTS:** Any font marked `NOT AVAILABLE` changes letter widths and may shift line wraps. Report those font names to the user and offer to re-convert if they attach the `.ttf`/`.otf` files. (Arial, Calibri, Cambria, Times New Roman, and Courier New already have metric-identical stand-ins.)
- **NOT CONVERTED EXACTLY:** Tell the user every item in plain words (e.g., EMF/WMF graphics, 3D/glow effects, SmartArt without saved drawing, newer chart types, embedded video/audio).
- **SLIDES:** Every addressable element ID with its `[x,y w×h]` stage box (`#s2-title-1`, paragraphs `-p1`, `-p2`, table rows `-r1`, `-r2`, chart series `-s1`, `-s2`, SmartArt/group parts), **connector topology** (`connects #s3-box-1 [right] -> #s3-box-2 [left]`), PowerPoint's own animations (with `≈` Eumolpus effect suggestions), transitions, **PowerPoint review comments** (`Comment:`), and speaker notes.

### Two modes for collaborative PowerPoint decks
1. **Keep Exact Deck (default — `DESIGN KEPT`):** Best for finished corporate slides. Use `pptx_to_lesson.py` output untouched and direct strictly via `direct.py`. Never hand-edit layout/CSS unless asked.
2. **Clean Diagram / Redesign Mode (only when the user asks to redesign/clean up a rough working deck or specific wireframe diagram slides):** Use `lesson/deck_map.json` (elements, `connections` graph, `comments`, `notes`) as the structured source of truth, then generate clean animated 2D box-and-connector diagrams with `eumolpus-motion`'s `svg_helpers.diagram_graph()`—**never** hand-type SVG box or connector coordinates! (If upgrading only specific diagram slides inside an otherwise preserved deck, pass `--accept-design` after user approval.)

## Step 2: Inspect & compare with the original deck

Using **`eumolpus-verify`**, run:
```python
r = subprocess.run([sys.executable, f"{verify_skill}/scripts/check_lesson.py", "lesson/lesson.html",
                    "--preview", "preview"], capture_output=True, text=True)
```
If the user also attached a **PDF export** (or PNG slides) of the deck, add `"--reference", "deck.pdf"`! Every slide is placed side by side against PowerPoint's own picture (`preview/compare.png` + `DIFFERS` lines). Report any differing slides and the likely cause (usually a missing font or minor chart rendering difference). If no PDF was given, politely offer that attaching a PDF export enables visual side-by-side comparison.

## Step 3: Propose the direction storyboard (and wait for approval)

Read `references/pptx-directing.md` (and optionally `eumolpus-motion/references/DIRECTION.md` strictly for motion & timing—**never** for layout, colors, or fonts).

Show the user a compact storyboard table and wait for approval before running `direct.py`:

| Slide | PowerPoint Animation | Proposed Motion & Pointing | Narration (1 line) | Est. Sec |
|---|---|---|---|---|

Also include right under the table:
- Any missing fonts (`NOT AVAILABLE`) or `NOT CONVERTED EXACTLY` notes.
- Whether speaker notes and/or **PowerPoint review comments** were present (and how reviewer comments were incorporated into the animation or narration plan; translate non-English notes/comments into English narration).

### Direction strategy for converted decks
- Start from the deck's existing animations listed in `conversion.txt` (keep their order unless it fights spoken logic) and unify each slide onto **one primary motion family plus at most one accent**.
- **Follow the connector graph on diagram slides:** `conversion.txt` lists `connects #box-a [right] -> #box-b [left]` for glued connectors. Animate diagrams in causal flow order (`#box-a` `slide-up` → `#connector` `draw` with short `data-delay` → `#box-b` `slide-up`) rather than guessing connector order. Always use `data-enter="draw"` (not `grow-right`) on elbow/curved/rotated connectors so bent paths trace smoothly along their exact route!
- **Honor PowerPoint comments:** Treat unresolved `Comment:` lines from colleagues as direct review/direction guidance (e.g., emphasis requests, pacing notes, explanations to include in narration), while keeping the visible slide text untouched unless asked.
- **Leave master/layout elements untouched** (logos, footers, page numbers, background shapes stay visible from slide start).
- Bring paragraphs (`-p1`, `-p2`), table rows (`-r1`, `-r2`), and chart series (`-s1`, `-s2`) in on their own `[click]` right before the words that name them.
- Upgrade static dense slides using `wrap` + `[mark]`, `[focus]`/`[pan]` camera tours (at most 1/3 of slides), chart `grow-up` + `spring`, line `draw`, KPI `count`, and Magic Move `data-morph-id` across consecutive slides sharing a recurring shape/header!

## Step 4: Write spoken English narration

- Base narration on each slide's speaker notes—**always in English** (translate German or other-language notes; the Kokoro voice is English). Keep the visible slide text untouched!
- Rewrite terse bulleted notes into crisp, natural spoken English: active voice, `"you"`, 40–120 words per slide. Where a slide has no notes, explain what the slide *means* rather than reading every bullet mechanically.
- Place cues immediately before the words that name each element; leave 6–14 words (2–5 s) between `[click]`s; add `[pause 0.5]` at major turns and `[speed 0.9] … [/speed]` around the key rule (at sentence boundaries only).

## Step 5: Apply direction strictly via `direct.py`

**Never** edit `lesson/lesson.html` by hand or rewrite it from scratch. Write `plan.json` and run `direct.py`:

```python
import json, subprocess, sys

plan = {
    "lesson": {"data-transition": "fade", "data-fps": "60", "data-voice": "af_heart"},
    "slides": {
        "1": {
            "elements": {
                "s1-title-1": {"data-enter": "blur-up"},
                "s1-subtitle-2": {"data-enter": "fade", "data-delay": "0.4"},
                "s1-picture-3": {"data-ambient": "ken-burns"}
            },
            "narration": "Welcome to our quarterly operations review. Today we walk through three priorities."
        },
        "2": {
            "attrs": {"data-transition": "dip", "data-lead-in": "1"},
            "elements": {
                "s2-content-2-p1": {"data-step": "1", "data-enter": "slide-up"},
                "s2-content-2-p2": {"data-step": "2", "data-enter": "slide-up"},
                "s2-chart-3-s1": {"data-step": "3", "data-enter": "grow-up", "data-ease": "spring"}
            },
            "wrap": [
                {"in": "s2-content-2-p2", "text": "40 %", "id": "s2-forty", "attrs": {"data-mark": "circle"}}
            ],
            "narration": "Two drivers shaped the quarter. [click] First, throughput climbed steadily. [click] Second, rework dropped by [mark s2-forty] forty percent. [click] Look at the chart to see how each site contributed."
        }
    }
}
open("plan.json", "w", encoding="utf-8").write(json.dumps(plan, ensure_ascii=False, indent=1))
r = subprocess.run([sys.executable, f"{pptx_skill}/scripts/direct.py", "lesson/lesson.html", "plan.json"],
                   capture_output=True, text=True)
print(r.stdout, r.stderr)
```

To revise any slide, simply update `plan.json` (remember: set an attribute to `null` to remove a previously added `data-*` attribute) and re-run `direct.py`—or re-convert cleanly and re-apply `plan.json`.

## Step 6: Verify `DESIGN KEPT` + `CHECK OK` and package

Switch to **`eumolpus-verify`** and run:
```python
r = subprocess.run([sys.executable, f"{verify_skill}/scripts/check_lesson.py", "lesson/lesson.html",
                    "--storyboard", "--preview", "preview"], capture_output=True, text=True)
```
- The output **must** print both **`DESIGN KEPT`** and **`CHECK OK`**.
- If it prints `DESIGN CHANGED`, something touched HTML/CSS outside `data-*`/narration: re-run `pptx_to_lesson.py` and re-apply `plan.json` with `direct.py`. Use `--accept-design` **only** if the user explicitly requested a visual design edit.
- Converted decks print any original PowerPoint layout quirks as a single `NOTE`—leave them alone (do not alter the deck's layout).
- Fix review tips until clean, then package with `--zip lesson.zip` (converted lessons nearly always have `media/` files, so deliver `lesson.zip`) and remind the user to download right away.
