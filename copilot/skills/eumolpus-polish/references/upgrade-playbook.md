# Animation & Pacing Upgrade Playbook ("Make It Better")

Use this diagnostic checklist when a user says a lesson feels **slow, flat, boring, cluttered, or busy**—or when `check_lesson.py` reports review tips or a weak `MOTION PROFILE`.

## 1. Diagnose From `check_lesson.py` + `patch_lesson.py inspect`

| Symptom in report / video | Root cause | High-impact upgrade |
|---|---|---|
| Dead air (`>= 12 s` static) | Long narration block with no visual beat | Split text into 2–4 `[click]` steps, or add `[mark]` / `[pan]` / `[show]` callouts right on the key words |
| First change > 7 s after voice starts | Long spoken preamble before `[click 1]` | Trim intro to 1 crisp sentence (6–12 words) OR bring in a visual opener at slide start (`data-enter="draw"` / `slide-up`) |
| Steps < 1 s apart (`crowded`) | Rapid-fire `[click]`s on a short phrase | Group items under one parent with `data-step="n" data-stagger="0.15" data-each="slide-up"` (or expand explanation between clicks) |
| Animation still running at next `[click]` | Long `draw`/`count`/stagger before a short phrase | Shorten `data-duration` (e.g., `1.4` instead of `3.0`) or add a `[pause 0.4]` / extra words before the next `[click]` |
| Every slide uses `fade` or `slide-up` only | Missing semantic motion grammar | Match motion to meaning: `count` for KPIs, `grow-up` + `spring` for bars, `draw` for diagrams/routes, `wipe-left`/`right` for comparisons, `words` for the golden rule, `morph` for transformations |
| Bullet-list fatigue (>= 50% lists) | Slides built like reading handouts | Convert each list using `eumolpus-motion`'s Content-to-Treatment Matrix: process → cards + arrows; numbers → big stat or donut gauges; rules → Do/Don't split; system → inline SVG + `[pan]` |
| No pointing anywhere in the lesson | Viewer doesn't know where to look when voice refers back | Add 1–3 `[mark id]` cues (`underline`, `highlight`, `box`, `circle`) right before phrases like *"this number"*, *"the second rule"*, *"here"* |
| Slides feel disconnected | Cut/fade between linked concepts | Link 1–2 overview→detail slide pairs with **Magic Move** (`data-transition="morph"` + matching `data-morph-id`, incoming target visible from slide start!) |
| Jerky springs, pans, or ambient motion | Default 30 fps | Add `data-fps="60"` on `<html>` |
| Static hero slides / diagrams | Nothing breathes during speech | Add subtle `data-ambient="float"` on an emblem or `data-ambient="ken-burns"` on a hero visual (max 1 per slide), or a single restrained CSS `@keyframes` flow line in a pipeline diagram |
| Busy / chaotic slide (> 3 motion families) | Too many competing effects | Pick ONE primary content effect (`slide-up`) + ONE semantic accent (`count` or `draw`); drop redundant effects |
| Counting numbers jitter horizontally | Proportional font digits | Add `font-variant-numeric: tabular-nums;` on every `data-enter="count"` element |

## 2. High-Leverage Slide Transformations (Before → After)

### Bullet list of 4 steps → Animated Process Flow
- **Before:** `<ul><li data-step="1">Scan</li>…</ul>`
- **After:** 4 horizontal cards with `84 × 84` inline SVG icons and connecting arrows (`grow-right` → card `slide-up` `+0.2s`, key card `data-emphasis="pulse"`). Use `eumolpus-motion/patterns/processes-systems.html` or `svg_helpers.flow_diagram()`.

### Text paragraph with statistics → Big Number / Donut Gauge / Bar Chart
- **Before:** `<p>Errors dropped from 5.2% in January to 0.3% in May, and Monday peaks at 46,000 parcels.</p>`
- **After:** Split into a crisp Trend Line (`svg_helpers.line_chart()`) or Bar Chart (`svg_helpers.bar_chart()`) where bars spring up (`grow-up` `spring`), peak flashes (`[flash]`), and key numbers count up (`count` + `tabular-nums`).

### Wall of text explaining a system → Guided Camera Diagram
- **Before:** 5 bullets describing how 3 components talk to each other.
- **After:** One clean `1640 × 650` inline SVG with 3 soft-tinted region rects, sequential `draw` (or restrained CSS `.flow-line`), then `[pan zone-1 1.5]` → `[pan zone-2 1.5]` → `[focus core 1.6 dim=0.5]` → `[unfocus]`.

### Two sequential related slides → Magic Move Pair
- **Before:** Slide 3 lists 3 pillars; Slide 4 fades to a new heading about Pillar 2.
- **After:** Give Pillar 2 card `data-morph-id="pillar-2"` on Slide 3, set `data-transition="morph" data-lead-in="0.9"` on Slide 4, and place the expanded Pillar 2 card on Slide 4 with `data-morph-id="pillar-2"` (visible from slide start, no `data-step`/`data-enter`).

## 3. Preserving User Craft While Upgrading

- **Never discard user-tuned timing** on slides you don't redesign: keep `[click +0.3]`, `[pause]`, `[voice]`, `[word](/phonemes/)`, and custom `data-duration`/`data-delay`.
- **Keep the lesson's existing brand palette & fonts** (`:root` variables and `@font-face`), even when introducing new slide layouts from `eumolpus-motion`.
- **Verify with `patch_lesson.py audit-preserved`** after every round-trip edit!
