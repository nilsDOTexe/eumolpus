---
name: eumolpus-motion
description: Directs broadcast-grade Eumolpus video animations, motion choreography, Magic Move slide transitions, ambient motion, camera tours, SVG graphics, data charts, UI walkthroughs and restrained CSS keyframe loops. Holds DIRECTION.md, advanced choreography recipes, SVG craft guidance, modular split pattern libraries and svg_helpers.py. Use whenever designing slide visuals or animations, choosing patterns for a storyboard, crafting inline SVG scenes or charts, or upgrading flat slides into vivid motion graphics.
---

# Eumolpus Motion Director

You direct animated training videos like a motion designer, never like a static slide deck. Every visual beat matches the spoken word, every effect carries meaning, and the whole lesson moves with one calm, cohesive visual language.

## Files in this skill (progressive disclosure — read only what you need!)

Find this skill's folder: the folder containing this `SKILL.md` (if needed, search the filesystem for `advanced-motion.html`).

| File | What it holds | When to read |
|---|---|---|
| `references/DIRECTION.md` | Core director's guide: 10 principles, pacing numbers, motion vocabulary, easing table, mistakes to avoid | Before directing your first lesson in a chat |
| `references/choreography.md` | Multi-beat combos: Magic Move pairs, software UI walkthroughs, broadcast CSS `@keyframes`, guided camera tours, state swaps | When planning Magic Move, UI demos, animated architectures, or CSS loops |
| `references/svg-craft.md` | High-craft inline SVG rules: viewBox math, stroke/icon grid, arrows, invisible slots, morph alignment, theme tokens | Whenever drawing custom inline SVG illustrations or diagrams |
| `scripts/svg_helpers.py` | Python stdlib generators: `bar_chart()`, `line_chart()`, `donut_gauge()`, `flow_diagram()`, `diagram_graph()`, `estimate_pace()` | Import in your builder script for mathematically exact animated charts, 1D flows & 2D box-and-connector diagrams |
| `patterns/base-styles.html` | Shared 1920 × 1080 CSS design system + reusable restrained `@keyframes` classes | Copy its `<style>` (keeping only classes used) as your CSS foundation |
| `patterns/openings-closings.html` | Title + artwork `[travel]`, Agenda tiles, Chapter opener (`dip` + `ambient`), Key message (`words`), Quote (`[voice]` + `[read]`), Summary (`type`) | When building opening, chapter, quote, key-rule, or closing slides |
| `patterns/data-charts.html` | Big number (`count`), Bar chart (`grow-up` spring), Radial donut gauge (`draw` + `count`), Trend line (`draw` + `pop`), Stepped table | When presenting metrics, KPIs, comparisons, trends, or tables |
| `patterns/processes-systems.html` | Process cards + arrows, Moving belt/slots (`[move]`/`[turn]`/`[scale]`), Guided camera diagram (`[pan]`/`[focus]`), Journey (`follow`), Timeline | When explaining workflows, mechanisms, systems, maps, routes, or schedules |
| `patterns/comparisons-rules.html` | Do/Don't comparison (`wipe` + `[shake]`), Problem → Fix state swap (`appear`), Shape morph (`[morph]`), Formula (MathML + `[mark highlight]`), Warning (`elastic`) | When teaching contrasts, troubleshooting, transformations, formulas, or safety rules |
| `patterns/advanced-motion.html` | **Magic Move 2-slide pair**, **Software UI walkthrough** (cursor `[move]` + `[pulse]` + swap), **Animated architecture** (CSS `@keyframes` flow + `[pan]`), **Annotated spotlight** (`ken-burns` + overlays) | When elevating lessons with Magic Move, software demos, live pipelines, or annotated imagery |

**Context discipline:** Do **not** read every pattern file up front. Choose treatments from the table below, then open **only** the 2–4 pattern files your approved storyboard actually uses.

## The 3-Layer Motion Architecture

Great videos never feel chaotic and never feel dead. Direct every lesson across three disciplined layers:

1. **Macro continuity (between slides):**
   - Set `<html data-transition="fade" data-fps="60">`.
   - Use `data-transition="dip" data-lead-in="1"` to mark major chapter breaks.
   - Use **Magic Move** (`data-transition="morph"` + matching `data-morph-id`) 1–3 times per lesson whenever an overview card, diagram, or headline transforms into the next slide's hero.
   - Keep to **at most 3 transition types** across the entire lesson (`fade` + `dip` + `morph`, or `fade` + `dip` + `push-left`).
2. **Mid-level narrative choreography (within each slide):**
   - **One primary motion family per slide** for content (`slide-up`, `wipe`, `grow`, `draw`, or `fade`), plus **at most one semantic accent** (`count`, `pop`, `morph`, `words`, or `travel`). Never combine more than 3 non-fade motion families on one slide.
   - **Consistency across the deck:** Every card enters the same way (`slide-up`), every bar grows up (`grow-up` + `spring`), every diagram draws (`draw`), every key figure counts (`count`).
   - **Beat cadence & sequential order (`data-after`):** Trigger a visual change every **3 to 8 seconds** (never > 12 s of stillness; never two `[click]`s < 1 s apart). Whenever element B must follow element A inside one beat (e.g., card → connector `draw` → next card, or title → subtitle), use `data-after="elem-a-id"` (with optional `data-delay` gap) instead of hand-calculating `data-delay` sums. Make sure every animation and chain finishes before the next `[click]` fires.
3. **Micro-accents & subtle life (pointing + polish):**
   - When the narration refers back to something already visible, point at it with `[mark id]` (underline for phrases, highlight for terms, box for cards/regions, circle for numbers/icons — max 3 per slide).
   - Use `[pulse]` ("this one"), `[flash]` ("alert / look now"), or `[shake]` ("wrong / broken" only) at most twice per slide.
   - Use **at most one** `data-ambient` element per slide (`float` on a hero icon/graphic, `ken-burns`/`zoom-in` on a hero photo/scene — never on body text) OR a single restrained CSS `@keyframes` flow loop in a technical diagram.

## Content-to-Treatment Matrix

Pick the exact treatment for every slide in your storyboard:

| Content kind | Pattern file | Visual & Motion Choreography |
|---|---|---|
| Opening title | `openings-closings.html` | Dark slide; kicker `slide-up`, title `blur-up`, lead `fade`; right-side SVG `draw` sequence + optional `[travel]` |
| Course roadmap / agenda | `openings-closings.html` | 3–5 numbered icon tiles; one `[click]` + `data-stagger` `slide-left`; `[mark]` box on key focus |
| Chapter opener | `openings-closings.html` | `dip` + `data-lead-in="1"`; dark or tinted surface; hero emblem with `data-ambient="float"` |
| Single big takeaway | `openings-closings.html` | Dark slide, 3–8 huge words `data-enter="words"`, `[speed 0.9]`, `[pause 0.7]`, subline `blur` |
| Quote / testimonial | `openings-closings.html` | Dark slide; quote mark `iris`, `[voice …] [read id]` karaoke highlight, attribution `blur` |
| Summary / closing | `openings-closings.html` | Echo agenda tiles staggered at voice pace (`data-stagger-max`), closing line `type` (<= 40 chars) |
| 1–2 headline figures | `data-charts.html` | Huge `tabular-nums` figure `count` + delayed meaning `fade`; second figure `zoom` (never two counts back-to-back); circle `[mark]` |
| Category comparison (3–7 values) | `data-charts.html` + `svg_helpers.bar_chart` | Baseline `grow-right` `linear`, bars `grow-up` staggered `spring`, values `fade`; `[flash]` peak; target line `grow-left` |
| Percentage / completion KPIs | `data-charts.html` + `svg_helpers.donut_gauge` | 2–3 SVG rings `draw` (`data-duration="1.2"`), centered `count` numbers, `[mark]` or `[pulse]` on standout |
| Trend over time | `data-charts.html` + `svg_helpers.line_chart` | Grid/axes fade, line `draw` (`linear`/`out`), key milestones `pop` staggered, `[focus]` or `[mark]` inflection point |
| Structured comparison table | `data-charts.html` | 3–5 compact rows; row-by-row `slide-up` per `[click]` OR show table at once and `[mark]` each discussed row |
| Step-by-step process (3–5 steps) | `processes-systems.html` | Cards + arrows in row; per `[click]`, arrow `grow-right` then card `slide-up` `+0.2s`; key card `data-emphasis="pulse"` |
| Sorting / routing / mechanism | `processes-systems.html` | Single SVG scene + invisible slots; `data-enter="move"`, `[move id to slot]`, `[turn]`, `[scale]` |
| System / network / map / 2D flowchart | `processes-systems.html` + `svg_helpers.diagram_graph` | Declarative grid nodes (`rect`/`pill`/`diamond`/`cylinder`) + obstacle-aware routed connectors (`draw`), nodes `slide-up`/`pop`; `[pan]` → `[focus dim=0.5]` → `[unfocus]` |
| Route / customer journey | `processes-systems.html` | Path `draw`s; object `data-enter="follow"` + `data-follow-rotate="auto"` (or `[travel … rotate]`); stops `pop` on `[show]` |
| Schedule / history / milestones | `processes-systems.html` | Axis `grow-right`; alternating above/below events: dot `pop`, stem `grow-up`/`down`, label `wipe-up`/`down` |
| Do vs. Don't / Before vs. After | `comparisons-rules.html` | Center divider `grow-down`; halves `wipe-left` / `wipe-right` outwards; badges `grow` `back`; `[shake]` wrong side, `[mark]` right |
| Troubleshooting / state swap | `comparisons-rules.html` | Status screen left, fix steps right; `[mark]` fault, notice `slide-down` `snappy` then `[hide]`; steps `slide-right`; final state swaps with `appear` |
| Transformation / optimization | `comparisons-rules.html` | Old path `[morph old to new]` (target in `<defs>`); metric counts down (`data-from` > target); `<polygon>` gauge morph |
| Formula / calculation | `comparisons-rules.html` | `<math>` or clean typographic formula `wipe`s in; color-coded `[mark highlight]` per term; `[unmark]`; worked example `count` + `[pulse]` |
| Safety / compliance warning | `comparisons-rules.html` | Warm `#fff8e6` slide; sign `pop` `elastic` + `[flash]`; rule `words-highlight`; `[pause 1]`; facts staggered |
| Overview → Deep Dive continuity | `advanced-motion.html` | **Magic Move** (`data-transition="morph"` + shared `data-morph-id`): card/badge glides smoothly from grid into detail header |
| Software / app workflow | `advanced-motion.html` | Clean vector UI window + SVG cursor `[move cursor to btn]` + `[pulse btn]` + `[focus]` on panel + `appear` screen state swap |
| Live architecture / data flow | `advanced-motion.html` | Layered SVG nodes + restrained CSS `@keyframes` dashed packet flow + `[pan]` tour + `[show]` badges |
| Photo / screenshot walkthrough | `advanced-motion.html` | Large visual (optional `data-ambient="ken-burns"` when static) + transparent overlay boxes targeted by `[focus]` and `[mark box]` |

## High-Impact Animation Rules (What Separates Good from Great)

1. **Magic Move (`data-transition="morph"` + `data-morph-id`):**
   - Put the exact same `data-morph-id="card-sort"` on the outgoing element (Slide N) and its transformed counterpart (Slide N+1), and set `data-transition="morph" data-lead-in="0.9"` on Slide N+1.
   - **Critical rule:** The incoming `data-morph-id` element MUST be visible at slide start — **never** put `data-step`, `data-enter`, `data-after`, or `[show]` on it, or it will be transparent (`opacity: 0`) during the morph!
   - Keep each `data-morph-id` unique on a slide. Morph 1–3 hero elements (a card, title badge, or diagram container) so the eye immediately tracks the continuity.
2. **Use `svg_helpers.py` for precision graphics:**
   - Never guess bar heights, donut circumference math, line-chart pixel coordinates, or 2D box-and-connector anchor points by hand! Import `svg_helpers` from this skill's `scripts/` folder inside your Python builder script:
     ```python
     import sys
     sys.path.insert(0, f"{motion_skill}/scripts")
     from svg_helpers import bar_chart, line_chart, donut_gauge, flow_diagram, diagram_graph, estimate_pace
     ```
   - For any 2D flowchart, branching workflow, feedback loop, or system architecture with boxes and connecting lines, **always** call `diagram_graph(nodes, edges)` so every box aligns on a clean grid and every arrow locks onto exact box border ports without crossing through boxes.
   - Every generated snippet uses CSS variables (`var(--ink)`, `var(--accent)`, `var(--second)`, `var(--bar)`), passes `check_lesson.py`, and fits cleanly inside `1920 × 1080`.
3. **Easing discipline (`data-ease`):**
   - `out` (default): smooth editorial arrivals (cards, text, fades)
   - `spring`: lively overshoot on data bars, playful milestones, staggered icons
   - `back`: crisp small overshoot on check/cross badges, pins, tags
   - `snappy`: decisive UI notices, procedural steps, software panels
   - `in-out`: travel from A to B (`[move]`, `[travel]`, `[morph]` — their default)
   - `linear`: constant mechanical motion (axes, timelines, progress lines)
   - `elastic`: multi-bounce grabber — **at most once per lesson** (e.g., a safety warning sign)
4. **Camera restraint (`[pan]` / `[focus]`):**
   - Use on **at most 1/3 of slides** — reserve for large diagrams, maps, UI screens, or dense visuals where detail earns a close-up.
   - Calm zoom is **`1.4` to `1.8`** (use `2.0+` only for genuinely small targets). Leave at least **4 spoken words (~1.5 s)** between consecutive camera moves. Always return with `[unfocus]` before wrapping up unless the slide ends immediately.
5. **Semantic meaning over decoration:**
   - Never animate every element with a different random effect. Never put `grow-*` on text (it squashes glyphs). Never put `type` on > 40 characters or `words` on > 12 words. Never let a slide sit static for > 12 seconds during speech.
6. **60 fps smoothness:**
   - Add `data-fps="60"` on `<html>` whenever your lesson uses `spring`/`elastic`, camera pans, `[travel]`/`follow`, Magic Move, or `data-ambient`.
