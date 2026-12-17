# Advanced Motion Choreography Cookbook

Use these tested multi-beat patterns when directing lessons that deserve broadcast-grade polish. Every technique below works 100% deterministically in Eumolpus's runtime and Chromium renderer (no JavaScript needed).

## 1. Magic Move Continuity (`data-transition="morph"` + `data-morph-id`)

Magic Move transforms an element's bounding box smoothly from Slide N to Slide N+1 while the rest of the slide cross-fades. It creates instant visual continuity—viewers never lose orientation.

### Best uses
- **Overview → Detail zoom:** Slide N shows 3 or 4 pillar cards; Slide N+1 has `data-transition="morph"` where the chosen card expands into a left-hand hero sidebar (`data-morph-id="pillar-2"`) while new detail steps appear on the right.
- **Persistent diagram reframing:** Slide N shows a full-width system diagram (`data-morph-id="sys-map"`); Slide N+1 shrinks it into the left 45% column while a checklist or KPI panel enters on the right.
- **KPI carry-over:** Slide N reveals a giant centered metric (`data-morph-id="kpi-99"`); Slide N+1 glides it cleanly into the top-right badge while explaining how to reach it.

### Exact rules (so it never glitches)
1. Place `data-morph-id="same-name"` on **one** element on Slide N and **one** element on Slide N+1.
2. Put `data-transition="morph" data-transition-duration="0.9" data-lead-in="0.9"` on Slide N+1 (so narration starts right as the morph lands).
3. **CRITICAL:** The incoming element on Slide N+1 must have **NO `data-step`, NO `data-enter`, and NO `[show]`**! Slide-start entrances wait until after the transition finishes, which would make the incoming target invisible during the morph.
4. Keep the outgoing element on Slide N visible at the end of Slide N (no `data-out` or `[hide]` on it).
5. Morph **1 to 3 elements** per transition—morphing 10 small elements looks tangled.
6. Add `data-fps="60"` on `<html>` so the glide is silky smooth.

## 2. Software & UI Walkthrough Choreography

Never explain software with bullet lists. Build a clean, stylized vector mock-up of the interface (browser chrome, sidebar, toolbar, form or modal, button) and direct it live:

1. **Frame enters calmly:** App window enters at slide start (`data-enter="fade"` or `zoom`, `0.5s`).
2. **Cursor glides to target:** Place a crisp SVG pointer cursor `<svg id="cur" class="cursor">` at a neutral resting spot, then move it with `[move cur to btn-save over 0.7]`.
3. **Click feedback:** Immediately fire `[pulse btn-save]` (or `[flash btn-save]`) on the word that names clicking the button.
4. **State transition:** Stack the "before" view (`data-out="2" data-exit="appear"`) and the "after" view (`data-step="2" data-enter="appear"`) inside a `position: relative` panel container with `position: absolute; inset: 0;` so the screen flips crisply on `[click]`.
5. **Guided detail zoom:** If showing a specific form field or badge, use `[focus panel-detail 1.6 dim=0.5]` → `[mark field-id]` → `[unfocus]`.

## 3. Broadcast-Grade CSS `@keyframes` Loops

Eumolpus runs CSS `@keyframes` deterministically on the slide clock (starting when the slide or the element's `data-step` enters) and tests them across their full cycle in the layout checker.

Use **at most one subtle loop per slide**, strictly in technical diagrams, pipelines, or status visuals:

### Marching-ants data / energy flow along an SVG path
```css
@keyframes flow-dash {
  from { stroke-dashoffset: 48; }
  to   { stroke-dashoffset: 0; }
}
.flow-line {
  stroke-dasharray: 14 10;
  animation: flow-dash 1.4s linear infinite;
}
```
*(Set the `from` offset to an exact integer multiple of `dash + gap`—here `2 × (14 + 10) = 48`—for a seamless loop!)*

### Quiet beacon / radar ring on an active node
```css
@keyframes beacon {
  0%   { transform: scale(1); opacity: 0.65; }
  100% { transform: scale(1.75); opacity: 0; }
}
.beacon-ring {
  transform-box: fill-box;
  transform-origin: center;
  animation: beacon 2.2s ease-out infinite;
}
```
*(Always keep the expanding ring inside the `<svg>` bounds with plenty of margin so `layoutReport()` never flags overflow!)*

### Slow mechanical rotation (gear, fan, radar sweep)
```css
@keyframes spin-slow {
  from { transform: rotate(0deg); }
  to   { transform: rotate(360deg); }
}
.gear {
  transform-box: fill-box;
  transform-origin: center;
  animation: spin-slow 12s linear infinite;
}
```

### Subtle status breathing halo
```css
@keyframes soft-breathe {
  0%, 100% { opacity: 0.45; }
  50%      { opacity: 1; }
}
.status-led { animation: soft-breathe 2.4s ease-in-out infinite; }
```

**Hard CSS animation rules:**
- Never animate text blocks, cards, or headlines with endless loops.
- Always set `transform-box: fill-box; transform-origin: center;` on SVG shapes that scale or rotate.
- Never let a translated/scaled loop cross outside the 1920 × 1080 stage edge.

## 4. Guided Camera Tours (`[pan]` + `[focus]` + `[mark]`)

For rich architecture diagrams, floor plans, or maps:
1. Build the whole scene in **one `<svg>`** with soft tinted background `<rect id="zone-a">` regions (or invisible `fill="none"` boxes) that frame each area cleanly with ~40 px padding.
2. Reveal the skeleton first (`data-enter="draw" data-draw="sequence"`), then staggered icons/nodes (`data-enter="pop" data-stagger="0.06"`).
3. Tour smoothly without dimming: `[pan zone-a 1.5]` … (at least 5–8 words) … `[pan zone-b 1.5]`.
4. Drop into a dramatic close-up for the single crucial element: `[focus core-node 1.7 dim=0.5]` … `[mark core-node]`.
5. Pull back cleanly before closing the slide: `[unfocus]`.

## 5. Multi-Beat Storytelling Without Visual Chaos

Notice how to keep `review.py` at **0 tips** while creating deeply engaging slides:
- `review.py` counts distinct **entrance families** besides `fade` and `appear` (`slide-*`, `wipe-*`, `grow-*`, `blur-*`, `words*` each count as 1 family; `draw`, `pop`, `count`, `zoom`, `iris`, `type` each count as 1). Keep **<= 3 non-fade entrance families** per slide (ideally 1 primary + 1 accent!).
- Action cues (`[move]`, `[turn]`, `[scale]`, `[travel]`, `[morph]`), pointing cues (`[mark]`, `[pulse]`, `[flash]`, `[shake]`), and camera cues (`[pan]`, `[focus]`) **do not** inflate entrance-family clutter—combining 1 crisp entrance (`draw` or `slide-up`) with purposeful `[move]`/`[mark]`/`[pan]` choreography creates rich motion graphics that still feel effortlessly calm!
- **Sequential order without delay arithmetic (`data-after`):** Whenever one element must wait for another element's entrance (or `data-stagger` span) to finish before starting—for example `#box-a` (`data-step="1"`) → `#arrow-1` (`data-after="box-a" data-enter="draw"`) → `#box-b` (`data-after="arrow-1" data-enter="slide-up"`)—use `data-after="id"` instead of computing manual `data-delay` sums. Add `data-delay="0.15"` for a crisp pause between links. Never mix `data-step` or `[show]` on the same element as `data-after`.
- **Timing check:** Before `[click 2]`, verify that `[click 1]`'s entrance duration (plus any `data-after` chain or stagger `span`) has finished! Example: a `2.4 s` `draw` needs at least ~8 words (~2.8 s) before the next `[click]`.
