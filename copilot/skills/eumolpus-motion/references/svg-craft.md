# Inline SVG Craft for 1920 × 1080 Video

Eumolpus runs offline without external images or JS chart libraries. Clean inline `<svg>` is your superpower for turning abstract explanations into memorable visual stories. Follow these craft rules so every illustration looks designed by a studio, never improvised.

## 1. Stage Sizing & ViewBox Discipline

- Available content area inside `section[data-slide]` (`padding: 110px 140px`) is **1640 × 860 px** (minus ~140 px for `<h2>` + margin → roughly **1640 × 680 px** below a heading).
- Always match `viewBox="0 0 W H"` to the exact CSS/HTML `width` and `height` (`1:1` pixel ratio) so stroke widths and SVG font sizes match your HTML typography seamlessly:
  - Full-width diagram below heading: `viewBox="0 0 1640 660" width="1640" height="660"`
  - Half-width illustration (in a 2-column split): `viewBox="0 0 740 580" width="740" height="580"`
  - Card icon: `viewBox="0 0 84 84" width="84" height="84"`
- Leave **24–36 px padding** inside the `viewBox` edges around strokes, circles, and badges so thick strokes or `pop`/`pulse` animations never clip against the SVG viewport.

## 2. Visual Cohesion & Theme Tokens

Never hardcode mismatched rainbow hex colors inside SVGs. Use your `:root` CSS variables directly:
- Primary outlines & structural ink: `stroke="var(--ink)"`
- Active / focal highlights: `var(--accent)` and soft tint `var(--accent-soft)`
- Positive / secondary flow: `var(--second)` and soft tint `var(--second-soft)`
- Neutral fills / tracks / inactive connectors: `var(--card)`, `var(--line)`, `var(--bar)`, `var(--muted)`
- **Typography inside SVG:** Always set `svg text { font-family: "Liberation Sans", "DejaVu Sans", sans-serif; }` in `<style>`. Keep SVG label font sizes **>= 26 px** (28–36 px for diagram labels, 40–52 px for callout numbers) so they stay crisp at 720p.

## 3. Stroke Hierarchy & Iconography System

Consistent stroke weight is the fastest visual cue of professional craft:
- **Card icons (`84 × 84`):** `fill="none" stroke="var(--ink)" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"`. Use 3–6 crisp geometric primitives per icon (never messy 40-point blobs).
- **Diagrams & scenes (`1640 × 660`):**
  - Primary containers / objects: `stroke-width="5"` to `"8"`, rounded corners (`rx="18"` to `"28"`).
  - Flow lines & connectors: `stroke-width="6"` to `"10"`, `stroke-linecap="round"`.
  - Background gridlines / subtle guides: `stroke-width="2"` to `"3"`, `stroke="var(--line)"`.
  - Soft region backdrops (great `[pan]` targets!): `fill="var(--second-soft)"` or `var(--accent-soft)`, `rx="32"`, no stroke.

## 4. Making Eumolpus SVG Animations Work Flawlessly

### `data-enter="draw"` (stroke drawing)
- `draw` animates `stroke-dashoffset` on `<path>`, `<line>`, `<polyline>`, `<polygon>`, `<circle>`, `<ellipse>`, `<rect>` — then fades their fill in during the last 40%, and fades `<text>` labels in once preceding shapes finish!
- **Pitfall:** Putting `data-enter="draw"` on a `<g>` that contains only fill-only shapes (`stroke="none"`) just fades them in. Always give drawn artwork a crisp `stroke` and `stroke-width`.
- **Sequential construction:** Add `data-draw="sequence"` on the `<svg>` or `<g>`. Use `data-draw-order="1"` to draw the central hub first even if it sits later in DOM order (so it paints on top of connecting lines!). Use `data-draw-delay="0.2"` for dramatic pauses before a key piece.
- **Duration:** Default is `max(1.2 s, 0.5 s × shape count)`. For a complex diagram with 10+ shapes, explicitly set `data-duration="1.8"` to `"2.4"` so it stays brisk and finishes well before the next `[click]`.
- **Dashed lines & arrowheads:** Eumolpus preserves `stroke-dasharray` (using a clip wipe) and holds `<marker>` arrowheads until their line completes!

### `[move id to slot]` & `data-enter="move"`
- Keep moving elements and their invisible target slots in the **same `<svg>`**!
- Define slots as invisible geometry matching the moving element's size: `<rect id="slot-b" x="1100" y="420" width="120" height="80" fill="none"/>` (never `display: none`—the runtime measures its bounding box!).
- Wrap a composite object (box + text label) in `<g id="pkg-1">…</g>` so the whole object glides as one unit.

### `[travel id along path]` & `data-enter="follow"`
- Draw the traveling object (van, parcel, arrow, drone, signal dot) **centered on the path's starting point** and **pointing right (`+X`)** when using `rotate` or `data-follow-rotate="auto"`.
- Make the guide `<path id="track">` smooth (cubic Bézier `C` / `S`) with no sharp zero-length kinks so `rotate` turns fluidly. If the guide path shouldn't be visible, use `fill="none" stroke="none"` (it stays in the DOM and is measurable!).
- Match `over N` (or `data-duration="N"`) to the spoken sentence duration (~2.8 words/sec).

### `[morph a to b]` & `data-enter="morph"`
- Both `<path>`s (or `<polygon>`s) must live in the **same `<svg>`** coordinate system. Put the target shape inside `<defs><path id="target" d="…"/></defs>`.
- Eumolpus resamples both paths to 181 points and aligns closed paths (`Z`) automatically to prevent twisting. For cleanest morphs, draw both closed shapes in the same direction (both clockwise) and roughly similar coordinate scale.
- For bars/gauges that fill smoothly in place, `<polygon points="…" data-step="1" data-enter="morph" data-morph-points="…">` is super clean and exact.

### `[pan]` & `[focus]` on SVG parts
- Give each logical region a soft background `<rect id="zone-auth" …/>` or a grouped `<g id="cluster-db">…</g>` with generous padding so the camera frames it cleanly without cropping labels.
- Remember: `focus` automatically keeps the camera inside the 1920 × 1080 stage and dims everything outside the focused box!

## 5. Never Do This in Inline SVG
- No `<animate>`, `<animateTransform>`, `<animateMotion>`, or `<set>` for cued events (SMIL never waits for `[click]`).
- No external `<image href="https://…">` or `<use href="icons.svg#x">`.
- No tiny `<text font-size="14">` — keep all readable SVG text >= 26 px (or >= 22 px for axis tick numbers).
- Never duplicate an `id` anywhere on the same slide (even inside `<defs>`!).
