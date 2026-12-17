# Copilot Agent: "Lesson Writer"

A Microsoft 365 Copilot agent, built in **Agent Builder** (no Copilot Studio required), that plans, directs, writes, converts, polishes and verifies Eumolpus training lessons.

Instead of one overloaded skill file, the agent uses **five focused, progressive-disclosure skills**—staying comfortably inside Microsoft 365 Copilot Agent Builder's limits (**5 of 8 max skills**, **60 of 350 max files total**, every `SKILL.md` well under 20,000 characters, max folder depth 2, zero `.css` or unsupported script-folder files). That leaves **3 free skill slots** if you also want to attach your own company brand, glossary or domain skills!

## The five modular skills (`copilot/upload/`)

| Skill zip | Role | Inside |
|---|---|---|
| `eumolpus-author.zip` | **Plan, script & format** | Authoring workflow, `FORMAT.md`, 28 Kokoro voice pairings (`voices.md`), 5 curated 1920 × 1080 color palettes & brand-mapping guide (`themes.md`), complete example lesson |
| `eumolpus-motion.zip` | **Broadcast motion & visuals** | 3-layer choreography playbook, `DIRECTION.md`, advanced choreography cookbook (Magic Move, UI walkthroughs, restrained CSS `@keyframes`, camera tours), inline SVG craft guide, **6 split pattern modules** (26 directed patterns total—loaded selectively per storyboard), and `svg_helpers.py` (exact bar charts, trend lines, donut gauges, flow diagrams & pace estimator) |
| `eumolpus-pptx.zip` | **PowerPoint & PDF → video (Studio Direction Pack + exact order)** | Strict 3-input Studio Direction Pack workflow, Named Beats (`[beat:name]`), visual cluster expansion (`C0`, `C1`, …), causal `chain`/`data-after` compiler & `ORDER OK` validator (`direct.py`), design guard (`design.py`), spatial clustering & annotated map analyzer (`analyze.py`), OOXML + PDF Guided Cinema converters (`pptx_to_lesson.py`, `pdf_to_lesson.py`, `pdfimport.py`, `pptximport/`), and `pptx-directing.md` |
| `eumolpus-polish.zip` | **Studio round-trip & upgrades** | Surgical slide editor & Studio-tweak preservation auditor (`patch_lesson.py`: `inspect`, `get`, `replace`, `insert`, `delete`, `audit-preserved`), Review Mode note handling, and `upgrade-playbook.md` ("Make it better") |
| `eumolpus-verify.zip` | **Check, review, order, preview & zip** | Eumolpus's own checker (including `data-after` chains), `DESIGN KEPT` + `ORDER OK` guards (`--skeleton`, `--brief`), pacing review, **Motion Profile** craft audit (`60 fps`, `tabular-nums`, visual density, Magic Move pairs, ambient restraint), storyboard estimator, browser preview & PDF reference comparison (`check_lesson.py`), and `.zip` packager |

> **Core vs. optional:** Upload all 5 for the complete workflow. If you never convert PowerPoints or never round-trip from Studio, `eumolpus-author.zip`, `eumolpus-motion.zip` and `eumolpus-verify.zip` form the minimal 3-skill core.

## How it produces standout animations

- **Progressive disclosure, zero context bloat.** Copilot loads only the skill(s) and the exact split pattern files needed for the approved storyboard (for example, `data-charts.html` + `advanced-motion.html` instead of dumping one 50 KB pattern monolith into context).
- **Broadcast-grade choreography.** Covers all 17 classic Eumolpus patterns plus **Magic Move** 2-slide continuity (`data-transition="morph"` + `data-morph-id`), **software UI walkthroughs** (cursor `[move]` + button `[pulse]` + `appear` state swaps), **live system architectures** (restrained CSS `@keyframes` dashed flows + `[pan]` tours + `data-ambient="float"`), **annotated spotlights** (`data-ambient="ken-burns"` + region overlays), **radial donut gauges**, **trend line charts**, and **60 fps** (`data-fps="60"`).
- **Mathematically exact charts & SVGs.** `eumolpus-motion/scripts/svg_helpers.py` generates proportional bar charts, smooth trend lines, radial donut arcs and evenly spaced flow diagrams with theme CSS variables so coordinates and proportions never break.
- **Self-auditing quality loop.** `eumolpus-verify/scripts/check_lesson.py` validates structure & cues (`CHECK OK`), checks pacing (`REVIEW OK`), inspects animation richness & FPS (`MOTION PROFILE` + `CRAFT` notes), prints a second-by-second `--storyboard`, and captures key frames + layout warnings via `--preview` where a sandbox browser is present.
- **Zero lost Studio edits.** `eumolpus-polish/scripts/patch_lesson.py` edits only the targeted slide(s) and audits that untouched slides keep every manual Studio tweak (`PRESERVED OK`: cue offsets, pauses, voices, marks, `data-ambient`, `data-morph-id`, `data-fps`, etc.) while resolving Studio Review Mode timestamped notes.

## PowerPoint & PDF decks with exact reveal order (3-input Studio Direction Pack workflow)

For PowerPoint decks, **Eumolpus Studio** does the heavy visual parsing locally and builds a **Direction Pack** (`direction-pack.zip`) containing:
- `slides-annotated.png` + `maps/slide-NN.png`: real rendered slides overlaid with green visual cluster boxes (`C0`, `C1`, … — grouping ungrouped cards, icons, headings, and body text) and cyan reading/connector order badges (`1`, `2`, `3`, …).
- `deck-brief.json`: full text per paragraph/row/series, chart types & values, theme colors, connector DAG topology, PowerPoint build animations (`click`/`with`/`after`), comments, notes, and recommended order.
- `lesson-skeleton.html` + `starter-plan.json`: lightweight validation target so Copilot validates **`DESIGN KEPT`**, **`ORDER OK`**, and **`CHECK OK`** locally without passing multi-megabyte media zips back and forth.

The Copilot agent **requires all 3 files** for PowerPoint decks (and stops with a checklist if any is missing):
1. **Your `.pptx`** (save legacy `.ppt` as `.pptx` in PowerPoint first).
2. **PowerPoint's `.pdf` export** (**File → Save as PDF** — visual ground truth + automatic fallback for SmartArt/3D/degraded slides).
3. **Studio's `direction-pack.zip`** (via Studio → **Import PPTX / PDF** → **Copilot Pack → Download**). *(For PDF-only slide decks: attach `.pdf` + Studio's `direction-pack.zip`.)*

Copilot inspects the annotated slide maps + PDF, agrees the storyboard, writes a compact **`plan.json`** using Named Beats (`[beat:name]`), clusters (`C0`, `C1`, …), and causal `chain` (`data-after`), verifies `DESIGN KEPT` + `ORDER OK` + `CHECK OK`, and hands you **`plan.json`** (~10 KB) to paste or drop right back into Studio!

## Setup (once, ~5 minutes)

1. In Microsoft 365 Copilot (app or <https://m365.cloud.microsoft>) go to **Agents & Skills** → **New agent**.
2. Paste everything between the two lines in [agent-builder-prompt.md](agent-builder-prompt.md) into **Message Agent Builder** and send it.
3. On the **Configure** tab, confirm the instructions match [agent-instructions.txt](agent-instructions.txt) and that **Code interpreter** is **on** (leave web search and image generation off).
4. Under **Skills** → **Add**, upload the five `.zip` files from `copilot/upload/`:
   - `eumolpus-author.zip`
   - `eumolpus-motion.zip`
   - `eumolpus-pptx.zip`
   - `eumolpus-polish.zip`
   - `eumolpus-verify.zip`
5. In the **Try it** pane, test: *"Create a 2-minute animated lesson on washing your hands."* Approve the storyboard; confirm you receive `lesson.html` or `lesson.zip` after `CHECK OK`. Then select **Create**.

**Updating an existing agent:** under **Skills**, remove the old skill package(s), upload the five new `.zip` files from `copilot/upload/`, and paste the updated [agent-instructions.txt](agent-instructions.txt) into the instructions field on **Configure**.

## Using it

1. **New lesson:** Name topic, audience, target length, optional company colors/fonts, and attach any source docs. Approve or refine the storyboard table, then download the finished lesson right away (Copilot keeps generated files only for the chat session) and drop it into Eumolpus Studio.
2. **From PowerPoint or PDF:** Export your PowerPoint as `.pdf` (**File → Save as PDF**), click **Import PPTX / PDF** in Eumolpus Studio to import both (plus any brand fonts) and download **`direction-pack.zip`**, then attach **all 3 files** (`.pptx`, `.pdf`, `direction-pack.zip`) in Copilot with the copied prompt. Approve the storyboard, download Copilot's compact **`plan.json`**, and paste/drop it into Studio's **Copilot Pack** or **Upload** button!
3. **Round-trip from Studio:** Click **Export** in Eumolpus Studio (with your Check items and Review Mode notes), attach the exported file in Copilot, and paste the copied prompt. Upload Copilot's revision back in Studio with **Upload** to inspect the diff before applying.

## Rebuilding the skill packages (developers)

```bash
python copilot/make_skills.py
```

`make_skills.py` packages all five skills into `copilot/upload/*.zip` and enforces every Agent Builder rule (max 8 skills, max 350 total files, allowed extensions, script-only `scripts/`, max depth 3, `< 20,000` chars per `SKILL.md`, `name`/`description` front-matter limits, and Responsible-AI copyright checks).

## Troubleshooting

| Problem | Fix |
|---|---|
| The agent doesn't invoke a skill | Confirm all 5 skills appear under **Skills** on Configure and **Code interpreter** is on. Prompt explicitly: *"Use eumolpus-author, eumolpus-motion and eumolpus-verify."* |
| "CHECK FAILED" repeatedly | Ask the agent to print `check_lesson.py` output and fix the first `ERROR` only, then re-check. |
| "PREVIEW UNAVAILABLE" | Copilot's sandbox has no Chromium browser in this session. Proceed—`CHECK OK`, review, motion profile and storyboard remain valid; inspect visuals in Studio's Check tab. |
| Video feels slow or plain | Attach the exported lesson and ask: *"Use eumolpus-polish and eumolpus-motion to upgrade pacing, SVG visuals and animations."* |
| Converted deck differs from PowerPoint | Attach a PDF export and any font marked `NOT AVAILABLE` in `conversion.txt`, and ask the agent to re-convert and re-compare. |
| "DESIGN CHANGED" on a PowerPoint lesson | Ask the agent to re-convert with `pptx_to_lesson.py` and re-apply `plan.json` via `direct.py`. If you requested a visual edit, tell it to run `--accept-design`. |
| Studio timing edits disappeared | Ask the agent to re-run `patch_lesson.py audit-preserved` against the original uploaded file and restore untouched slides. |
