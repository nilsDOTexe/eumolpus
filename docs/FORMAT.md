# Lesson format

A Eumolpus lesson is **one HTML file**: the slides, their styling and the narration. You write it
yourself or have the Copilot agent write it. Eumolpus never changes how a slide looks; it only
decides **when** things appear, and voices the narration with Kokoro.

This page is the complete reference. It is also part of the `eumolpus-author` Copilot skill, so Copilot follows
exactly these rules.

## A complete example

```html
<!DOCTYPE html>
<html lang="en" data-voice="af_heart" data-speed="1.0">
<head>
<meta charset="utf-8">
<title>Forklift safety basics</title>
<style>
  body { font-family: "Liberation Sans", "DejaVu Sans", sans-serif; background: #f7f5f0; }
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

`examples/forklift-safety/lesson.html` is a complete lesson (`example/lesson.html` in the `eumolpus-author` skill).
`examples/patterns/lesson.html` is a library of 17 directed slides (title, chart, process, comparison, diagram
with a camera, journey, quote, …) that together use every effect, easing, mark and cue; the `eumolpus-motion`
skill ships an expanded modular pattern library organized by topic. How to choose among them for a good video:
[DIRECTION.md](DIRECTION.md).

## Slides

| Markup | Meaning |
|---|---|
| `<section data-slide>` | One slide. Slides play in document order. Add `data-skip` to exclude a slide from playback and render while keeping it in the file. |
| `<aside data-narration>` | What Kokoro says on this slide (one per slide). It never shows in the video. |

- Each slide is shown on a **1920 × 1080** stage (16:9). Eumolpus positions the `<section>` at
  the top left of the stage and gives it exactly that size; style everything inside it.
  `<html data-size="1280x720">` sets another stage size: `WIDTHxHEIGHT`, each side an even number from
  320 to 3840, at most 4 times as wide as high or the other way round (16:9 recommended; the checker warns
  otherwise). The video may be at most 8192 px wide: a very wide stage needs a lower video height. It only
  works on `<html>`, not on a slide.
- Slides are `<section data-slide>` elements that sit directly in the page, one after the other. Don't
  nest them, don't put them in `<template>`, `<details>` or a hidden element, and don't hide or position
  slides yourself (no `display: none`, `hidden`, no slide frameworks): the checker reports these.
- A slide without narration shows for its lead-in and tail only (1.6 s by default).

## Narration

Plain English text. Cues in square brackets say when something happens:

| Cue | Meaning |
|---|---|
| `[click]` | The next **step** of the slide starts (all elements with that `data-step`). |
| `[show id]` | The element with `id="id"` enters. |
| `[hide id]` | The element with `id="id"` leaves. |
| `[focus id]` | The camera zooms to the element and dims the rest of the slide. `[focus id 1.6 dim=0.5]` sets the zoom and how much it dims (see [Focus](#focus)). |
| `[pan id]` | The camera moves to the element without dimming the rest; chains with `[focus]` and other `[pan]`s. |
| `[unfocus]` | The camera zooms back out after `[focus]` or `[pan]` (otherwise it stays until the slide ends). |
| `[mark id]` | Draws a highlight on the element with `id="id"`: an underline, a box, a circle or a highlighter stroke (see [Marks](#marks)). |
| `[unmark]`, `[unmark id]` | Removes all marks, or the mark on one element (otherwise marks stay until the slide ends or the element leaves). |
| `[pulse id]`, `[shake id]`, `[flash id]` | Briefly emphasises an element that is already visible; `x2` repeats it, `#ffd23f` sets the colour (see [Emphasis cues](#emphasis-cues)). |
| `[read id]` | Read-along: each word of the element lights up while the voice says it. |
| `[move id to other]`, `[move id 300,-80]` | The element glides to the place of another element, or by pixels, and stays there (see [Moving and reshaping](#moving-and-reshaping)). |
| `[turn id 90]`, `[scale id 1.5]` | The element turns by degrees, or grows to a factor of its size, around its centre. |
| `[travel id along path]` | The element follows an SVG shape from its start to its end (`rotate`: and points along it). |
| `[morph path to other]` | An SVG `<path>` (or `<polygon>`) changes its shape into another one. |
| `[pause]`, `[pause 1.5]` | Silence, in seconds (default 1; 0 to 30). |
| `[speed 0.9] … [/speed]` | Speak this passage slower or faster (0.5 to 2, relative to the voice speed; combined with `data-speed` the result is limited to 0.5 to 2). |
| `[voice am_michael] … [/voice]` | Another voice speaks this passage, e.g. a second speaker in a dialogue. |
| `[word](/phonemes/)` | Kokoro pronunciation for one word, e.g. `[Kokoro](/kˈOkəɹO/)`. |
| `<!-- … -->` | A comment; not spoken. |

- A cue fires at the start of the **word that follows it**, 0.2 s early so the picture leads the
  voice slightly. It can stand mid-sentence: `Start with a [click] walk around the truck.`
- `[click +0.3]` or `[show tip -0.5]` shifts a cue by seconds (-10 to +10). The Studio timeline writes these
  when you drag a cue freely; you rarely type them.
- `id`s in cues start with a letter or `_` and contain only letters, digits, `_ - : .` (no spaces,
  accents or `/`), and each id is used once per slide.
- Square brackets are reserved for cues: write "see the note" instead of "see [note]".
- A cue (or its `data-delay`) that lands after the end of the slide never shows; the checker names it.
  The checker also warns about slides longer than 3 minutes.
- A blank line is a paragraph break: a natural pause in the speech.
- The narration is English: the voices are American and British English.
- For a dialogue, give each speaker a voice and keep the passages in order:
  `[voice am_michael] What do I check first? [/voice] The brakes, always the brakes.`
  Passages don't nest; `[speed]` may be used inside them.
- Write numbers and abbreviations the way they should be spoken if Kokoro gets them wrong
  ("twenty twenty-five", "S Q L"), or add them to the pronunciation list in Studio.
- Math and symbols are read aloud: 1/3 "one third", x² "x squared", 10^6 "ten to the sixth", P(A|B)
  "P of A given B", f(x) "f of x", ∑ ∫ √ ≤ ≥ < > × ÷ by name, #1 "number one", 1989–2008 "1989 to 2008".
  Subtitles show what you wrote. Write decimals with a point (1.5, not 1,5), or put `data-decimal=","` on
  `<html>` if the lesson writes 1,5 and 1.000; write dates in words. The checker flags anything Kokoro can't
  say, and Studio's Check panel offers a one-click fix where there is one obvious rewrite (1,5 to 1.5, 3-5 to
  3 to 5). A pronunciation entry or `[word](/phonemes/)` overrides these rules.
- `[speed]` and `[voice]` inside a sentence restart the intonation: put them at sentence boundaries (the
  checker warns otherwise).

## Animation attributes

Put these on any element inside a slide:

| Attribute | Meaning |
|---|---|
| `data-step="n"` | Hidden until the n-th `[click]`. Several elements may share a step. Needs a value. |
| `data-after="id"` | Enters automatically right after element `#id` on the same slide finishes entering (+ this element's `data-delay`), inheriting its step/cue. Chains (`A → B → C`) resolve in order without manual delay math. Use instead of `data-step` or `[show]`. |
| `data-enter="…"` | How it appears (default `fade`). |
| `data-exit="…"` | How it leaves (default `fade`). |
| `data-out="n"` | Leaves at the n-th `[click]`. |
| `data-duration="0.8"` | Length of its animation in seconds (0 to 60). |
| `data-delay="0.2"` | Waits this long after its cue (0 to 60; staggers elements of one step). |
| `data-ease="spring"` | The easing curve: `out` (default), `in-out`, `linear`, `back`, `spring`, `elastic`, `snappy`. |
| `data-ease-out="linear"` | The easing of its exit, if it should differ (default: exits accelerate away). |
| `data-stagger="0.12"` | The children of this element enter one after another, 0.12 s apart (0 to 5), each with this element's effect. `data-stagger-of="li"` picks which descendants (default: the direct children). Works for children of an SVG `<g>`. `data-stagger-from="last"` or `"center"` changes which child comes first. `data-each="slide-up"` is another way to write the children's effect. A long list starts all its children within 1.5 s (the gap shrinks to fit); `data-stagger-max="4"` allows more (0 to 60). |
| `data-draw="sequence"` | With `draw`: the strokes are drawn one after another in document order (default `parallel`: all at once). On a shape inside: `data-draw-order="2"` changes its place in the sequence, `data-draw-delay="0.4"` waits before it. Without `data-duration`, `draw` takes 0.5 s per shape (at least 1.2 s). |
| `data-from="0"` | With `count`: the number to count up from (default 0). With `grow-*`: the size to start from, e.g. `0.2` for 20 %. |
| `data-to="1.6449"`, `data-decimals="4"` | With `count`: count to this number (default: the number written) and show this many decimals. |
| `data-emphasis="pulse"` | `pulse`, `shake` or `flash` right after the element has entered. |
| `data-move-duration="1.2"` | Length of `[move]`, `[travel]` and `[morph]` on this element (0 to 60; defaults 0.8, 1.6 and 1.0 s). |

An element with `data-enter` but no step and no `[show]` cue enters when its slide starts, after its
`data-delay` (good for titles). Slide-start entrances wait until the slide's transition is done (for
`dip`: until its black half has passed), so nothing plays underneath the transition.

If a child has its own `data-step`, it must not be lower than its parent's: a child can't appear before
the element it sits in (the checker warns). Use either `data-step` or a `[show]` cue on an element, not both: it
would enter at whichever comes first (the checker warns).

Exits take 65 % of the entrance length unless `data-duration` is set.

Effects for `data-enter` and `data-exit`:

| Effect | Default length | Looks like |
|---|---|---|
| `fade` | 0.5 s | fades in |
| `appear` | 0 s | appears at once |
| `wipe` | 0.7 s | revealed left to right |
| `slide-left`, `slide-right`, `slide-up`, `slide-down` | 0.6 s | moves in that direction while fading in |
| `zoom` | 0.5 s | grows from 85 % while fading in |
| `pop` | 0.5 s | springs in with a real overshoot, growing in place (also SVG shapes) |
| `draw` | 1.2 s | draws the strokes of an `<svg>` (lines, paths, shapes), then fills them; labels (`<text>`) fade in with the fill; dashed lines keep their dashes; arrowheads (markers) appear when their line is complete |
| `type` | length of the text at 28 characters per second (0.5 to 6 s) | types the text letter by letter (HTML text and SVG `<text>`) |

Exits play the effect in reverse. `draw` needs SVG shapes (`path`, `line`, `polyline`, `polygon`, `circle`,
`ellipse`, `rect`) in the element or inside it; without them it wipes in. `type` on an empty element fades in.

### More effects

| Effect | Default length | Looks like |
|---|---|---|
| `wipe-left`, `wipe-right`, `wipe-up`, `wipe-down` | 0.7 s | revealed in that direction with a soft edge (`wipe` = `wipe-right`) |
| `iris` | 0.8 s | opens as a circle from the centre |
| `blur` | 0.7 s | sharpens while fading in |
| `grow-up`, `grow-down`, `grow-left`, `grow-right` | 0.7 s | grows from the opposite edge without fading: bars, axes, arrows |
| `grow` | 0.6 s | grows from the centre |
| `words` | the number of words at 4 per second (0.5 to 6 s) | the text appears word by word, each word fading in and rising into place (HTML and SVG `<text>`) |
| `words-highlight` | as `words` | like `words`, and the newest word shows in the mark colour for a moment |
| `blur-up` | 0.7 s | sharpens while rising 40 px into place |
| `count` | 1.4 s | counts the first number in the text up from `data-from` (default 0) to the number written; keeps decimals, thousands separators and the text around the number (`$1,250,000 k`). As an exit it counts back down. Add `font-variant-numeric: tabular-nums` |

`pop` springs in with a real overshoot (0.5 s). Example, a bar chart whose bars grow one after another:

```html
<div data-step="1" data-enter="grow-up" data-stagger="0.15" data-ease="spring">
  <i style="height:200px"></i><i style="height:320px"></i><i style="height:140px"></i>
</div>
<p data-enter="count" data-from="0">12,500</p>
```

### Changing in place

Three effects don't make an element appear or leave: it is visible from the start and changes at its
`data-step` (or `[show]` cue); with `data-out` and the same `data-exit` the change is undone.

| Effect | Default length | Needs | Does |
|---|---|---|---|
| `move` | 0.8 s | `data-move="300,-80"` | moves the element by these pixels |
| `morph` | 1.0 s | `data-morph="M …"` on a `<path>`, `data-morph-points="…"` on a `<polygon>`/`<polyline>` | changes its shape into the new one |
| `follow` | 1.6 s | `data-follow="#curve"` (an SVG shape); `data-follow-rotate="auto"` turns it along the curve | travels along the shape |

```html
<path d="M 100 100 L 300 100 L 300 300 L 100 300 Z" data-step="2" data-enter="morph"
      data-morph="M 200 80 L 320 300 L 80 300 Z" data-out="3" data-exit="morph"/>
```

### Emphasis cues

`[pulse id]` (0.6 s, grows briefly), `[shake id]` (0.5 s) and `[flash id]` (0.7 s, flashes
`data-mark-color` or the mark colour) draw attention to an element that is already visible. The target
must be visible at that moment. Options: `[pulse id x2]` repeats it (up to `x5`), `[flash id #ffd23f]` sets the
colour (`[mark id #e5484d]` too).

### Read-along

`[read id]` lights up each word of the element while the voice says it, like karaoke: put it right
before the narration reads the element's text aloud. Words the voice says differently (numbers, symbols)
light up between their neighbours. The colour is `data-mark-color` (default yellow); `[read id #9ef]` sets it.

### Marks

`[mark id]` in the narration draws attention to an element that is already visible, like a trainer
pointing at it. The mark is drawn in 0.45 to 0.8 s (depending on its kind) and stays until
`[unmark]`, until the element leaves, or until the slide ends. A second `[mark id]` on the same element
ends the first. The target must be visible (not `display: none`, not inside a closed `<details>`, and
already shown when the cue fires); marks follow elements that move.

| Attribute (on the marked element) | Meaning |
|---|---|
| `data-mark="underline"` | A line under the text, line by line (default for text: `p`, `li`, headings, `span`, …). |
| `data-mark="box"` | A rounded frame around the element (default for images, SVGs and boxes). |
| `data-mark="circle"` | An ellipse drawn around the element. |
| `data-mark="highlight"` | A highlighter stroke over the text, line by line. |
| `data-mark-fit="block"` | Box and circle marks on text hug the text lines; this uses the whole block box instead. |
| `data-mark-color="#e5484d"` | Its colour (default: red-orange; yellow for `highlight`). The CSS variable `--ss-mark-color` works too, e.g. for all marks of a lesson. |

### Moving and reshaping

These cues act on an element that is already visible. Each one ends where it arrives: the element stays
there for the rest of the slide. They use the element's `data-ease` (default `in-out`) and its
`data-move-duration`, or `over 1.2` in the cue: `[move ball to slot over 1.2]`.

- `[move ball 300,-80]` moves the element by pixels from its own place; `[move ball 0,0]` brings it back.
- `[turn arrow 90]` turns it by degrees (negative: anticlockwise), `[scale box 1.5]` grows it to 1.5× its
  size (`[scale box 1]` back), both around its centre. Moves, turns and scales add up.

- `[move ball to slot]` glides the element so that its centre lands on the centre of `#slot`. `#slot` can
  be any element, also an invisible placeholder (`visibility: hidden`, transparent). Moves chain:
  `[move ball to a] … [move ball to b]`.
- `[travel car along road]` moves the element's centre along the SVG shape `#road` (`<path>`, `<line>`,
  `<circle>`, …) from its start to its end. The element jumps to the start of the shape when the cue
  fires, so place it there. The shape may be invisible (`stroke="none"`) but must be displayed.
  `[travel car along road rotate]` also turns the element along the path (draw it pointing right).
- `[morph shape to circle]` turns the `<path id="shape">` (or a `<polygon>`) into the shape of `<path id="circle">`, which
  usually sits hidden in `<defs>`. Both paths must use the same coordinates (the same `<svg>`).
  Closed shapes (ending in `Z`) morph without twisting; any two paths work.

```html
<svg viewBox="0 0 800 400">
  <path id="shape" d="M 100 100 L 300 100 L 300 300 L 100 300 Z" fill="#2f5bea"/>
  <defs><path id="round" d="M 200 100 A 100 100 0 1 1 199.9 100 Z"/></defs>
</svg>
<aside data-narration>A square [morph shape to round] becomes a circle.</aside>
```

### Focus

`[focus id]` zooms the camera to the element (at most 2×; `data-zoom="1.5"` on the element sets the
factor, 1 to 4) and dims the rest. Two `[focus]` cues in a row pan from one element to the other.
`[pan id]` moves the camera the same way without dimming: use it to walk through a large diagram,
`[pan a] … [pan b] … [focus c] … [unfocus]`.
`[focus id 1.6]` zooms exactly 1.6× (1 to 4), even if the element would fit larger; `dim=0.5` dims half as much
(`dim=0`: not at all). A camera still zoomed in when the slide ends zooms out during the next transition.
Focus follows elements that move. The target must be visible and not tiny.

Rules (the checker enforces them):

- `data-step` numbers count up from 1 without gaps, and the narration has exactly one `[click]` per
  step.
- Every cue names an `id` on the same slide (`[move]`, `[travel]` and `[morph]` name two). `[morph]` needs two
  `<path>`s and `[travel]` an SVG shape to follow.
- `data-out` names an existing step.

## Lesson settings

On `<html>`, or on one `<section data-slide>` to override them for that slide:

| Attribute | Meaning |
|---|---|
| `data-voice="am_michael"` | Kokoro voice (see the voice list in Studio; e.g. `af_heart`, `am_michael`, `bf_emma`, `bm_george`). |
| `data-speed="0.95"` | Speaking speed, 0.5 to 2. |
| `data-lead-in="0.6"` | Silence before the slide's narration (default 0.6 s; 0 to 30). |
| `data-tail="1"` | Silence after it, before the next slide (default 1 s; 0 to 30). |
| `data-transition="fade"` | How a slide replaces the previous one (default `none`: a cut). On `<html>` for every slide. |
| `data-transition-duration="0.8"` | Length of the transition in seconds (0 to 3). |
| `data-fps="60"` | Frame rate on `<html>`: `30` (default) or `60` for smoother springs, zooms and pans. |
| `data-decimal=","` | Numbers are written with a decimal comma: 1,5 is read "1 point 5" and 1.000 "1000" (default `.`). |

Transitions:

| Transition | Default length | Looks like |
|---|---|---|
| `none` | – | a cut |
| `fade` | 0.6 s | the new slide fades in over the old one |
| `morph` | 0.8 s | Magic Move: elements sharing `data-morph-id="name"` across consecutive slides glide and resize smoothly from their old box to their new box while the rest cross-fades. Keep each `data-morph-id` unique per slide, and leave the incoming target visible from slide start (no `data-step`, `data-enter` or `[show]`) |
| `dip` | 1 s | fades through black: good between chapters |
| `push-left`, `push-right`, `push-up`, `push-down` | 0.8 s | the new slide pushes the old one out in that direction |
| `zoom` | 0.7 s | the old slide grows slightly while the new one fades in |
| `wipe` | 0.8 s | the new slide is revealed left to right with a soft edge |

Ambient motion (`data-ambient` on any element, e.g. a hero photo or diagram): `ken-burns` (slow zoom-in + slight drift), `zoom-in`, `zoom-out`, `pan-left`, `pan-right`, or `float` (gentle vertical bob). Runs deterministically while the element is visible.

A transition starts with its slide, so it adds no time. It plays during the slide's lead-in (0.6 s by
default) only when it is no longer than that: with the default lengths that is just `fade`. `dip`, `push`, `wipe` and
`zoom` are longer, so the voice starts while they are still playing; slide-start entrances wait for them (see
Animation attributes). To keep the first words clear of the transition, set `data-lead-in` at least as long as it. One
transition for the whole lesson (`<html data-transition="fade">`) with an occasional `dip` between
chapters looks calm and professional.

## Your own CSS animations

CSS `@keyframes` animations are allowed. They start when their slide starts, or when their
element (or a parent with `data-step`) enters. They're shown on the timeline and rendered
frame by frame. Endless loops (`infinite`) keep moving for the whole slide.

## Formulas

Write formulas as MathML (`<math>`), which is typeset with the bundled math font Latin Modern Math, or as SVG.
LaTeX in slide text is converted to MathML when the slide is shown: `$x^2$` and `\(…\)` inline,
`$$…$$` and `\[…\]` as a block. The lesson file keeps the LaTeX. `$` only counts as math when the text between
contains `\`, `^`, `_` or braces, so "$5 or $10" stays money. Formulas inside `<code>`, `<pre>`, `<svg>` and the
narration are not converted. A formula that can't be converted (unbalanced braces, an unknown command) shows
literally, and the checker says which one.

```html
<math display="block"><mfrac><mrow><mi>a</mi><mo>+</mo><mi>b</mi></mrow><mn>2</mn></mfrac></math>
```

Text with `text-transform: uppercase` turns Greek letters into capitals (π becomes Π): put the letter
in a `<span style="text-transform:none">`.

## What doesn't work

| | Why |
|---|---|
| `<script>`, JavaScript libraries | Eumolpus controls time; scripts don't run in preview or video. |
| Files from the internet (fonts, images, CSS by URL) | Rendering is offline. Put files in the lesson zip and use relative paths, e.g. `media/truck.png`. |
| Animated GIFs, `<video>`, `<iframe>`, `<canvas>`, `<object>`, `<embed>` | They don't follow the timeline. Use SVG and the animations above. |
| SVG SMIL (`<animate>`, `<animateTransform>`, `<set>`) for cues | It starts with the slide and keeps running on the slide's clock, so it renders the same every time, but `begin` events such as `click` never fire. Use `data-enter` or CSS `@keyframes` for things that must appear at a cue. |
| Slide frameworks, hidden or nested slides, slides in `<template>` | Slides must be plain visible `<section data-slide>` elements. |
| KaTeX / MathJax (scripts, or their HTML copied from a web page) | Write LaTeX directly or `<math>` (MathML); see Formulas. The checker warns about copied KaTeX/MathJax markup. |
| CSS transitions on hover or focus | Nobody hovers in a video. |

Fonts: the video is rendered with the fonts of the Eumolpus image: DejaVu Sans / Serif / Mono, Liberation
Sans / Serif / Mono (look-alikes of Arial, Times New Roman and Courier New), Noto fonts, Noto Color Emoji and
Latin Modern (Roman and Math, used for `<math>`).
Any other name (Segoe UI, Calibri, Inter, ...) falls back to DejaVu Sans, which is 10 to 15 % wider: text
that fits on your PC can wrap in the video. Use `"Liberation Sans", "DejaVu Sans", sans-serif`, or for a
company font put the font file in the zip and load it with `@font-face { src: url(fonts/brand.woff2) }`.

Layout: Studio's Check panel, `eumolpus check --layout` and every render open the lesson in the browser and
warn about elements that reach outside the stage, are cut off, have text smaller than 24 px, or have text
closer than 40 px to the edge (each checked once it is fully in).

## Files

- **Only the HTML:** upload `lesson.html` (any name ending in `.html`).
- **With images or fonts:** upload a `.zip` with the HTML and its files in folders next to it.
  Eumolpus uses `lesson.html` (or `index.html`, or the only `.html`) as the lesson.
- **After you tweak the timing in Studio** the HTML contains your changes (moved cues, pauses,
  durations). Download it from Studio before you change it elsewhere, and upload the new version
  to the same lesson.
