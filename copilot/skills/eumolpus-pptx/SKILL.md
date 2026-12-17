---
name: eumolpus-pptx
description: Directs PowerPoint (.pptx) and PDF slide decks into narrated Eumolpus training videos using Eumolpus Studio's Direction Pack (direction-pack.zip, deck-brief.json, slides-annotated.png), Named Beats, visual clusters (C0..Ck) and causal chains via direct.py (DESIGN KEPT + ORDER OK). Enforces the 3-input gate (.pptx + .pdf + Studio Direction Pack) before directing. Use whenever the user attaches or mentions a PowerPoint (.pptx/.ppt) or PDF slide deck.
---

# Eumolpus Deck Director (PowerPoint & PDF + Studio Direction Pack)

When the user gives you a PowerPoint or PDF presentation, **the deck IS the design**. Every slide's position, colors, fonts, logos, pictures, shapes, tables, charts, and slide text stay locked unless the user explicitly asks to rebuild the deck.

You add **only** animations (`data-*`), `wrap` spans for pointing, timing, and spoken English narration—compiled cleanly via `direct.py`—so `eumolpus-verify` confirms **`DESIGN KEPT`**, **`ORDER OK`**, and **`CHECK OK`**.

## MANDATORY 3-INPUT GATE (Check First — Do Not Skip!)

Before reading scripts, proposing a storyboard, or writing a `plan.json`, verify what the user attached:

- **For a PowerPoint deck (`.pptx` / `.ppt`):** Require **ALL THREE**:
  1. **`.pptx`** — the PowerPoint presentation (if `.ppt`, `.pps`, `.odp`, or `.key`, ask them to save as `.pptx` in PowerPoint first).
  2. **`.pdf`** — PowerPoint's own PDF export (**File → Save as PDF**) so you can see the true rendered slides and Studio can fall back cleanly on SmartArt/3D/degraded slides.
  3. **Studio Direction Pack** — **`direction-pack.zip`** (or `deck-brief.json` + `slides-annotated.png`), generated in **Eumolpus Studio → Import PPTX / PDF → Copilot Pack → Download**.
- **For a PDF-only slide deck (no `.pptx`):** Require **BOTH**:
  1. **`.pdf`** — the PDF slide deck.
  2. **Studio Direction Pack** — **`direction-pack.zip`** (or `deck-brief.json` + `slides-annotated.png`).

### If any required attachment is missing — STOP!
Do **not** guess element order from a bare `.pptx` or `.pdf`. Reply concisely in the user's language with a checklist and the 3 quick steps:

> To guarantee accurate element reveal order and visual fidelity, please attach all 3 files:
> - `[✓ / ✗]` Your PowerPoint deck (`.pptx`)
> - `[✓ / ✗]` PowerPoint's PDF export (`.pdf` — via **File → Save as PDF**)
> - `[✓ / ✗]` Eumolpus Studio's Direction Pack (`direction-pack.zip`)
>
> **How to get the Direction Pack in 30 seconds:**
> 1. In PowerPoint, export your deck as PDF (**File → Save as PDF**).
> 2. Open **Eumolpus Studio** → click **Import PPTX / PDF** → attach both your `.pptx` and `.pdf` (plus any brand `.ttf`/`.otf` fonts) → click **Import & build Direction Pack**.
> 3. Download **`direction-pack.zip`** from Studio's **Copilot Pack** dialog and attach all 3 files here.

*(Only if the user explicitly confirms they do not have Eumolpus Studio available right now, follow the **Standalone Fallback** at the bottom of this file.)*

## Files in this skill

Find this skill's folder: the folder containing this `SKILL.md` (if needed, search the filesystem for `direct.py`).

| File | Purpose |
|---|---|
| `scripts/direct.py` | Compiles Named Beats (`[beat:name]`), visual clusters (`C0`, `C1`, …), and `chain` (`data-after`) from `plan.json` onto `lesson-skeleton.html` or `lesson.html`, checks `DESIGN KEPT` and `ORDER OK` |
| `scripts/design.py` | Design fingerprint guard used by `direct.py` and `check_lesson.py` |
| `scripts/pptx_to_lesson.py` | Fallback standalone `.pptx` (+ `--pdf` hybrid) converter + Direction Pack builder |
| `scripts/pdf_to_lesson.py` | Fallback standalone `.pdf` Guided Cinema converter + Direction Pack builder |
| `scripts/analyze.py` | Spatial clustering, reading-order + connector DAG sorting, annotated map generator |
| `references/pptx-directing.md` | Specialist playbook for Named Beats, clusters, causal chains, charts, tables, `wrap` pointing, Magic Move, and PDF Guided Cinema |

## Step 1: Unpack & inspect the Direction Pack + PDF

Unpack `direction-pack.zip` in the code interpreter:
```python
import json, zipfile
from pathlib import Path

pack_dir = Path("pack")
with zipfile.ZipFile("direction-pack.zip") as z:
    z.extractall(pack_dir)
brief = json.loads((pack_dir / "deck-brief.json").read_text(encoding="utf-8"))
print("Source:", brief["source_kind"], "Slides:", len(brief["slides"]),
      "PDF attached:", brief.get("pdf_attached"),
      "PDF fallback slides:", brief.get("pdf_fallback_slides"))
print("Fonts:", brief.get("fonts"), "Warnings:", brief.get("warnings"))
for s in brief["slides"]:
    print(f"\n=== Slide {s['number']}: {s['title']} ({s.get('source', 'pptx')}) ===")
    print("  Recommended flow:", s["recommended_flow"])
    for c in s["clusters"]:
        print(f"  {c['id']} [{c['role']}] member_ids={c['member_ids']} rect={c['rect']} text={c['text'][:100]!r}")
    if s["connections"]:
        print("  Connections:", s["connections"])
    if s["anim_steps"]:
        print("  PPTX animations:", s["anim_steps"])
    if s["comments"]:
        print("  Comments:", s["comments"])
    if s["notes"]:
        print("  Notes:", s["notes"][:200])
```

**Inspect visually before deciding order!**
- View `pack/slides-annotated.png` (and `pack/maps/slide-NN.png` for complex diagrams) AND the attached `.pdf` pages.
- Green boxes (`C0`, `C1`, `C2`, …) show visual groups (e.g., an ungrouped card background + its icon + its heading + its body text are already merged into ONE cluster ID `C1` so text never floats in mid-air before its card!).
- Cyan order badges (`1`, `2`, `3`, …) and arrows show the topological reading / connector DAG order.
- Check `pdf_fallback_slides`: if a slide fell back to PDF Guided Cinema (`source == "pdf"`), its clusters are transparent spotlight regions (`#sN-region-1`, …) over the high-resolution PDF page — direct those with `[pan]`, `[focus]`, and `[mark]`, NOT entrance animations!

## Step 2: Propose the Direction Storyboard (and wait for approval)

Read `references/pptx-directing.md` before proposing the storyboard.
Show a compact storyboard table listing exact cluster reveal order and wait for user approval:

| Slide | Visual Clusters & Reveal Order | Motion & Pointing | Narration (1 line) | Est. Sec |
|---|---|---|---|---|

Include directly under the table:
- Missing fonts (`NOT AVAILABLE` / non-standard fonts in `brief["fonts"]`) and any `warnings`.
- Any `pdf_fallback_slides` (explain they use crisp PDF Guided Cinema with `[pan]`/`[focus]`/`[mark]`).
- Whether speaker notes and PowerPoint review comments were found (and how they shaped the narration; translate non-English notes/comments into English narration).

## Step 3: Author `plan.json` using Named Beats, Clusters & Chains

**Never** hand-edit HTML or count manual `data-step="1"`, `data-step="2"`, `data-step="3"` numbers across dozens of shapes!
Use `direct.py`'s **Named Beats + Clusters + Chains** format (or refine `pack/starter-plan.json`):

```json
{
  "lesson": {"data-transition": "fade", "data-fps": "60", "data-voice": "af_heart"},
  "slides": {
    "1": {
      "start": [
        {"target": "C0", "enter": "blur-up"},
        {"target": "C1", "after": "C0", "enter": "fade", "delay": 0.2}
      ],
      "narration": "Welcome to our quarterly safety briefing. Let us review three workflow updates."
    },
    "2": {
      "attrs": {"data-transition": "dip", "data-lead-in": "1"},
      "beats": {
        "step1": {"show": ["C1"], "enter": "slide-up"},
        "flow":  {"chain": ["s2-connector-4", "C2"], "enter": "slide-up"},
        "step3": {"show": ["C3"], "enter": "slide-up"},
        "chart": {"show": ["s2-chart-5-s1"], "enter": "grow-up", "ease": "spring"}
      },
      "wrap": [
        {"in": "s2-body-2-p2", "text": "40%", "id": "s2-forty", "attrs": {"data-mark": "circle"}}
      ],
      "narration": "Three stages drive the rollout. [beat:step1] First, intake verifies every order. [beat:flow] That feeds straight into staging, where delays fell [mark s2-forty] forty percent. [beat:step3] Finally, dispatch confirms release, [beat:chart] shown in the weekly trend."
    }
  }
}
```

### Why this eliminates wrong element order
1. **`[beat:name]` binds directly to `"beats": {"name": {...}}`:** `direct.py` assigns `data-step="1..N"` in the exact order `[beat:...]` markers appear in narration and rewrites `[beat:name]` to `[click]`. You can never miscount steps or mismatch click 3 with step 4!
2. **Cluster IDs (`C1`, `C2`, …) expand atomically:** Targeting `"C1"` applies the beat to every shape inside that visual card (card rect + icon + heading + body), preventing orphan text floating over an empty canvas! You can also pass cluster IDs to `[mark C1]` or `[focus C2 1.6 dim=0.5]` — `direct.py` resolves them to the cluster's bounding anchor element automatically.
3. **`"chain": ["s2-connector-4", "C2"]` compiles to `data-after`:** Element 1 runs on the beat (connectors automatically use `data-enter="draw"`); Element 2 automatically gets `data-after="<elem1-id>"` and waits until Element 1 finishes—zero manual `data-delay` arithmetic, zero overlapping animations!
4. **Automatic reset on every run:** Every slide using `"beats"` clears stale `data-step` / `data-enter` / `data-after` before applying your beats, so iterating `plan.json` is 100% idempotent.

## Step 4: Compile & Verify against `lesson-skeleton.html` (`DESIGN KEPT` + `ORDER OK` + `CHECK OK`)

Run BOTH `direct.py` and `eumolpus-verify`'s `check_lesson.py` against `pack/lesson-skeleton.html` and `pack/deck-brief.json`:

```python
import subprocess, sys
pptx_skill = "<eumolpus-pptx skill folder>"
verify_skill = "<eumolpus-verify skill folder>"

r1 = subprocess.run([
    sys.executable, f"{pptx_skill}/scripts/direct.py",
    "pack/lesson-skeleton.html", "plan.json",
    "--brief", "pack/deck-brief.json",
    "--out", "directed-skeleton.html", "--check"
], capture_output=True, text=True)
print(r1.stdout, r1.stderr)

r2 = subprocess.run([
    sys.executable, f"{verify_skill}/scripts/check_lesson.py",
    "directed-skeleton.html", "--skeleton",
    "--brief", "pack/deck-brief.json", "--storyboard"
], capture_output=True, text=True)
print(r2.stdout, r2.stderr)
```

Iterate `plan.json` until ALL THREE verdicts pass:
- **`DESIGN KEPT`** (zero unintended edits to layout/CSS/text)
- **`ORDER OK`** (zero orphan floating text/icons, zero connectors appearing before their source/after their target)
- **`CHECK OK`** (zero cue/step/`data-after` errors, clean storyboard timing, resolved review tips)

## Step 5: Deliver compact `plan.json` for Eumolpus Studio

Offer **`plan.json`** as a download (tiny ~10 KB file, no multi-megabyte media zip needed!). Give a concise summary (slide count, estimated duration, cluster reveal flow, any font/fallback notes) and tell the user:
1. Download **`plan.json`** right away (session files are temporary).
2. In Eumolpus Studio, open the lesson's **Copilot Pack** dialog (or click **Upload** / drop `plan.json` onto the editor) to preview the slide-by-slide diff, confirm **Design kept + Order OK**, and apply it onto the full lesson with media and Kokoro narration.

## Optional: Motion-First Redesign Mode (Only If Explicitly Requested)

If the user explicitly asks to **redesign / rebuild** a rough deck into bespoke Eumolpus motion slides instead of keeping PowerPoint's visuals, extract `theme_colors`, `clusters`, `connections`, chart data, `notes`, and `comments` from `deck-brief.json`, then switch to **`eumolpus-author`** + **`eumolpus-motion`** (`svg_helpers.diagram_graph`, `bar_chart`, `line_chart`, `donut_gauge`) to author a fresh `lesson.html` and verify with `eumolpus-verify`.

## Standalone Fallback (Only If User Explicitly Confirms No Studio Access)

If the user says they cannot run Eumolpus Studio right now and still wants a complete `lesson.zip`:
- For `.pptx` (+ optional `.pdf` + optional fonts): run
  `python scripts/pptx_to_lesson.py deck.pptx --out lesson --pdf deck.pdf` (omit `--pdf` only if unavailable). This creates `lesson/lesson.html` AND `lesson/direction-pack/` (`deck-brief.json`, `slides-annotated.png`, `starter-plan.json`).
- For `.pdf` only: run
  `python scripts/pdf_to_lesson.py deck.pdf --out lesson`.
- Proceed through Steps 1–4 using `lesson/lesson.html` and `lesson/direction-pack/deck-brief.json`, verify with `check_lesson.py lesson/lesson.html --brief lesson/direction-pack/deck-brief.json --storyboard --preview preview`, and package with `--zip lesson.zip`.
