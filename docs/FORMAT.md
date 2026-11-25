# Lesson format

A SlideSync lesson is **one HTML file**: the slides, their styling and the narration. You write it
yourself or have the Copilot agent write it. SlideSync never changes how a slide looks; it only
decides **when** things appear, and voices the narration with Kokoro.

This page is the complete reference. It is also part of the Copilot skill, so Copilot follows
exactly these rules.

## A complete example

```html
<!DOCTYPE html>
<html lang="en" data-voice="af_heart" data-speed="1.0">
<head>
<meta charset="utf-8">
<title>Forklift safety basics</title>
<style>
  body { font-family: "Segoe UI", Arial, sans-serif; background: #f7f5f0; }
  section[data-slide] { padding: 110px 140px; }
  h2 { font-size: 68px; }
  li { font-size: 40px; }
</style>
</head>
<body>

<section data-slide>
  <h1>Forklift safety basics</h1>
  <aside data-narration>Welcome to forklift safety basics.</aside>
</section>

<section data-slide>
  <h2>Three things to check</h2>
  <ul>
    <li data-step="1">Brakes</li>
    <li data-step="2" data-enter="wipe">Forks and chains</li>
    <li data-step="3">Warning lights</li>
  </ul>
  <p id="tip" class="callout" data-enter="pop">Never skip the check.</p>
  <aside data-narration>
    Before you drive, check three things. [click] First, the brakes.
    [click] Second, the forks and chains. [pause 1]
    [click] And third, the warning lights. [show tip] Never skip this check.
  </aside>
</section>

</body>
</html>
```

`examples/forklift-safety/lesson.html` is a longer example with every feature.

## Slides

| Markup | Meaning |
|---|---|
| `<section data-slide>` | One slide. Slides play in document order. |
| `<aside data-narration>` | What Kokoro says on this slide (one per slide). It never shows in the video. |

- Each slide is shown on a **1920 × 1080** stage (16:9). SlideSync positions the `<section>` at
  the top left of the stage and gives it exactly that size; style everything inside it.
  `<html data-size="1280x720">` sets another stage size.
- Don't hide or position slides yourself (no `display: none`, no slide frameworks).
- A slide without narration shows for its lead-in and tail only (1.6 s by default).

## Narration

Plain English text. Cues in square brackets say when something happens:

| Cue | Meaning |
|---|---|
| `[click]` | The next **step** of the slide starts (all elements with that `data-step`). |
| `[show id]` | The element with `id="id"` enters. |
| `[hide id]` | The element with `id="id"` leaves. |
| `[focus id]` | The camera zooms to the element and dims the rest of the slide. |
| `[unfocus]` | The camera zooms back out (otherwise it stays until the slide ends). |
| `[mark id]` | Draws a highlight on the element with `id="id"`: an underline, a box, a circle or a highlighter stroke (see [Marks](#marks)). |
| `[unmark]`, `[unmark id]` | Removes all marks, or the mark on one element (otherwise marks stay until the slide ends or the element leaves). |
| `[pause]`, `[pause 1.5]` | Silence, in seconds (default 1). |
| `[speed 0.9] … [/speed]` | Speak this passage slower or faster (0.5 to 2, relative to the voice speed). |
| `[voice am_michael] … [/voice]` | Another voice speaks this passage, e.g. a second speaker in a dialogue. |
| `[word](/phonemes/)` | Kokoro pronunciation for one word, e.g. `[Kokoro](/kˈOkəɹO/)`. |
| `<!-- … -->` | A comment; not spoken. |

- A cue fires at the start of the **word that follows it**, 0.2 s early so the picture leads the
  voice slightly. It can stand mid-sentence: `Start with a [click] walk around the truck.`
- `[click +0.3]` or `[show tip -0.5]` shifts a cue by seconds. The Studio timeline writes these
  when you drag a cue freely; you rarely type them.
- A blank line is a paragraph break: a natural pause in the speech.
- The narration is English: the voices are American and British English.
- For a dialogue, give each speaker a voice and keep the passages in order:
  `[voice am_michael] What do I check first? [/voice] The brakes, always the brakes.`
  Passages don't nest; `[speed]` may be used inside them.
- Write numbers and abbreviations the way they should be spoken if Kokoro gets them wrong
  ("twenty twenty-five", "S Q L"), or add them to the pronunciation list in Studio.

## Animation attributes

Put these on any element inside a slide:

| Attribute | Meaning |
|---|---|
| `data-step="n"` | Hidden until the n-th `[click]`. Several elements may share a step. |
| `data-enter="…"` | How it appears (default `fade`). |
| `data-exit="…"` | How it leaves (default `fade`). |
| `data-out="n"` | Leaves at the n-th `[click]`. |
| `data-duration="0.8"` | Length of its animation in seconds. |
| `data-delay="0.2"` | Waits this long after its cue (staggers elements of one step). |

An element with `data-enter` but no step and no `[show]` cue enters when its slide starts, after its
`data-delay` (good for titles).

Effects for `data-enter` and `data-exit`:

| Effect | Default length | Looks like |
|---|---|---|
| `fade` | 0.5 s | fades in |
| `appear` | 0 s | appears at once |
| `wipe` | 0.7 s | revealed left to right |
| `slide-left`, `slide-right`, `slide-up`, `slide-down` | 0.6 s | moves in that direction while fading in |
| `zoom` | 0.5 s | grows from 85 % while fading in |
| `pop` | 0.45 s | springs in with a slight overshoot |
| `draw` | 1.2 s | draws the strokes of an `<svg>` (lines, paths, shapes), then fills them |
| `type` | 1.5 s | types the text letter by letter |

Exits play the effect in reverse.

### Marks

`[mark id]` in the narration draws attention to an element that is already visible, like a trainer
pointing at it. The mark is drawn in about half a second and stays until `[unmark]`, until the
element leaves, or until the slide ends.

| Attribute (on the marked element) | Meaning |
|---|---|
| `data-mark="underline"` | A line under the text, line by line (default for text: `p`, `li`, headings, `span`, …). |
| `data-mark="box"` | A rounded frame around the element (default for images, SVGs and boxes). |
| `data-mark="circle"` | An ellipse drawn around the element. |
| `data-mark="highlight"` | A highlighter stroke over the text, line by line. |
| `data-mark-color="#e5484d"` | Its colour (default: red-orange; yellow for `highlight`). The CSS variable `--ss-mark-color` works too, e.g. for all marks of a lesson. |

Rules (the checker enforces them):

- `data-step` numbers count up from 1 without gaps, and the narration has exactly one `[click]` per
  step.
- `[show]`, `[hide]`, `[focus]` and `[mark]` name an `id` on the same slide.
- `data-out` names an existing step.

## Lesson settings

On `<html>`, or on one `<section data-slide>` to override them for that slide:

| Attribute | Meaning |
|---|---|
| `data-voice="am_michael"` | Kokoro voice (see the voice list in Studio; e.g. `af_heart`, `am_michael`, `bf_emma`, `bm_george`). |
| `data-speed="0.95"` | Speaking speed, 0.5 to 2. |
| `data-lead-in="0.6"` | Silence before the slide's narration (default 0.6 s). |
| `data-tail="1"` | Silence after it, before the next slide (default 1 s). |
| `data-transition="fade"` | How a slide replaces the previous one (default `none`: a cut). On `<html>` for every slide. |
| `data-transition-duration="0.8"` | Length of the transition in seconds (0 to 3). |

Transitions:

| Transition | Default length | Looks like |
|---|---|---|
| `none` | – | a cut |
| `fade` | 0.6 s | the new slide fades in over the old one |
| `dip` | 1 s | fades through black: good between chapters |
| `push-left`, `push-right`, `push-up`, `push-down` | 0.8 s | the new slide pushes the old one out in that direction |
| `zoom` | 0.7 s | the old slide grows slightly while the new one fades in |
| `wipe` | 0.8 s | the new slide is revealed left to right with a soft edge |

A transition plays at the start of its slide, during its lead-in, so it adds no time. One
transition for the whole lesson (`<html data-transition="fade">`) with an occasional `dip` between
chapters looks calm and professional.

## Your own CSS animations

CSS `@keyframes` animations are allowed. They start when their slide starts, or when their
element (or a parent with `data-step`) enters. They're shown on the timeline and rendered
frame by frame. Endless loops (`infinite`) keep moving for the whole slide.

## What doesn't work

| | Why |
|---|---|
| `<script>`, JavaScript libraries | SlideSync controls time; scripts don't run in preview or video. |
| Files from the internet (fonts, images, CSS by URL) | Rendering is offline. Put files in the lesson zip and use relative paths, e.g. `media/truck.png`. |
| Animated GIFs, `<video>`, `<iframe>`, `<canvas>` | They don't follow the timeline. Use SVG and the animations above. |
| CSS transitions on hover or focus | Nobody hovers in a video. |

Fonts: system fonts like Arial, Segoe UI, DejaVu Sans and Liberation Sans work everywhere. For a
company font, put the font file in the zip and load it with `@font-face { src: url(fonts/brand.woff2) }`.

## Files

- **Only the HTML:** upload `lesson.html` (any name ending in `.html`).
- **With images or fonts:** upload a `.zip` with the HTML and its files in folders next to it.
  SlideSync uses `lesson.html` (or `index.html`, or the only `.html`) as the lesson.
- **After you tweak the timing in Studio** the HTML contains your changes (moved cues, pauses,
  durations). Download it from Studio before you change it elsewhere, and upload the new version
  to the same lesson.
