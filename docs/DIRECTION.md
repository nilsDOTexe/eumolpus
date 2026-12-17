# Directing a lesson

[FORMAT.md](FORMAT.md) says what a lesson *can* do. This page says what makes a *good video*: which motion
fits which content, how fast things should happen, and what to avoid. It is part of the `eumolpus-motion`
Copilot skill, and the agent reads it before directing a lesson.

`examples/patterns/lesson.html` puts it into practice: 17 slides, one per common kind of content, each with a
comment that says when to use it and how its motion works. It uses every effect, cue and easing, and passes the
checker and the review without a tip. The `eumolpus-motion` skill also ships split pattern modules (including
Magic Move, ambient hero, radial gauge, trend line, UI walkthrough and animated architecture scenes). Copy the
CSS and the slides you need, then change the content.

## Ten principles

1. **The picture follows the voice.** Every change happens at the word that names it. Put the cue right before
   that word: `Check [click] the brakes`, not `[click] Next, before you drive anywhere, check the brakes`.
2. **One new thing at a time.** Viewers can't read and listen at once. Bring each point in when the voice
   reaches it (`data-step="n"` and its `[click]`); never show five points and then talk through them.
3. **Keep the picture alive, but calm.** Something should change every 3 to 8 seconds, never nothing for more
   than about 12 seconds. Two changes less than a second apart compete; if they belong together, stagger them.
4. **One kind of motion per slide, plus one accent.** The content of a slide enters one way (slide-up, or fade);
   one element may do something special (a count, a draw, a pop). Five different effects look like a demo reel.
5. **Every effect means something.** grow = an amount, draw = something being built, count = a magnitude,
   move = a change of place, morph = a change of form, wipe = a direction, words = weight. If an effect has no
   meaning on this slide, use fade or slide-up.
6. **Same thing, same motion.** Cards always slide up, bars always grow up, stages always pop, across the whole
   lesson. Consistency reads as quality.
7. **Show, don't list.** A process is a row of cards with arrows, a figure is a big number, a comparison is two
   columns, a change is a morph. At most one slide in four is a bullet list.
8. **Point at what you talk about.** When the voice refers back to something already visible ("this number",
   "the second rule"), [mark] it, like a trainer with a pointer. Zoom ([focus]) only for detail that is too small
   to see otherwise.
9. **Give key moments room.** `[pause 0.5]` to `[pause 1]` after a big reveal or a rule; `[speed 0.9] … [/speed]` for
   the sentence that matters most; a dark slide for the key message.
10. **Design for a screen seen from a distance.** Big type, wide margins, one accent colour, few words on screen.
    The voice carries the detail; the slide carries the structure.

## Pacing in numbers

Kokoro speaks about **2.8 words per second** at speed 1 (about 165 words a minute). The review estimates all
times from the text with the same rate.

| What | Aim for |
|---|---|
| Slide length | 15 to 45 s (40 to 120 words). Split a slide above 60 s or 150 words. |
| Steps per slide | 2 to 5; at most 6. |
| Time between two [click]s | 2 to 5 s (6 to 14 words); never under 1 s. |
| Longest stretch without a change | 12 s. |
| First change after the voice starts | within 7 s on a slide with steps. |
| Entrance length | 0.4 to 0.8 s for text and cards (the defaults); 1.2 to 2.5 s for `draw`; 1 to 1.6 s for `count`. |
| Animation vs. next step | An entrance must finish before the next [click]; shorten it with `data-duration` or say more. |
| Slide-start entrances | Top to bottom, `data-delay` 0.15 to 0.6 s apart. |
| Stagger gap | 0.08 to 0.2 s for a group the voice names at once ("four stages"); 0.5 to 0.8 s (with `data-stagger-max`) for a group the voice reads out item by item in one sentence. |
| Marks / emphasis | At most 3 marks and 2 emphasis cues per slide. |
| Camera | One [pan]/[focus] sequence per slide at most, on at most a third of the slides; zoom 1.4 to 1.8. |
| `type` | One short line (up to 40 characters). |
| `words` | One sentence (up to 12 words). |
| Transitions | One for the lesson (`fade`); `dip` (with `data-lead-in="1"`) where a chapter starts. |
| Pauses | `[pause 0.3]` to `[pause 1]`; more feels like a fault. |

## Content to treatment

Find the row for each slide's content; the pattern number is the slide in `patterns.html`.

| Content | Pattern | Layout | Motion |
|---|---|---|---|
| Opening | 1 Title | Dark slide, kicker, title, one-line promise, artwork | Kicker slide-up, title blur-up, lead fade, artwork draws; optional [travel] |
| Chapter start | 3, 5, 10, 14 | Kicker "Stage n · Name" above the slide's own title | `data-transition="dip"` with `data-lead-in="1"` |
| Outline of 3 to 5 parts | 2 Agenda | Tiles in a row with number, icon, name, one line | One [click], `data-stagger` + `data-each="slide-left"`; box [mark] on the key part |
| Steps of a process | 5 Process | Cards in a row with arrows between | One card per [click]; arrow grow-right first, card slide-up +0.2 s |
| A figure to remember | 3 Big number | Huge number, its meaning beside it | `count` on [click], meaning fades in +0.8 s, circle [mark] when referred back to; a second number `zoom`s rather than counting again |
| A few values to compare | 4 Bar chart | Bars, baseline, values and labels below | Baseline grow-right, bars grow-up staggered with spring, values fade; [flash] the bar being discussed |
| A system, network or map | 10 Diagram | One SVG with regions | `draw` with `data-draw="sequence"`, parts pop staggered, then [pan] / [focus] / [unfocus] |
| A route or journey | 14 Journey | Path with stops | Path draws; object follows (`data-enter="follow"`) or [travel]s; stops pop on [show] |
| Wrong vs. right, before vs. after | 7 Comparison | Two halves, same structure | Halves wipe outwards from the middle; badges grow (back ease); [shake] the wrong one |
| Sorting, assigning, a mechanism | 6 Moving into place | One SVG scene, invisible slot targets | [move id to slot], [turn], [scale]; in-place `data-enter="move"` |
| An improvement or transformation | 11 Change of shape | Old shape, new shape in `<defs>` | [morph a to b]; new value counts from the old one (`data-from`) |
| A formula or rule of thumb | 12 Formula | Formula large, worked example below | Formula wipes in; highlight [mark] per term with its own colour; [unmark]; result counts |
| The one sentence to remember | 9 Key message | Dark slide, 3 to 8 huge words | `words` on [click], `[speed 0.9]`, `[pause]`, follow-up line blur |
| A warning or safety rule | 13 Warning | Warm background, sign, rule, facts | Sign pops (elastic), [flash] it; rule `words-highlight`; `[pause 1]` |
| What to do when something fails | 8 Problem then fix | State panel left, steps right | Problem [mark]ed, notice slides down on [show] and goes on [hide]; steps slide-right per [click]; state swaps with `appear` |
| History, schedule, a day | 15 Timeline | Axis, events alternating above/below | Axis grows; per [click] dot pops, stem grows, label wipes away from the axis |
| A quote, testimonial, dialogue | 16 Quote | Dark slide, big quote, name | Quote mark iris, [read] while a second [voice] reads it, name blur |
| Closing | 17 Summary | The agenda tiles again, closing line | Tiles staggered at the voice's pace, closing line `type` |
| A screenshot or photo | – | Image large, with transparent boxes placed over its regions | Image fade or zoom; box [mark] or [focus] on the overlay boxes as the voice names them |
| A list that really is a list | 2 or 7 | 3 to 5 short items with icons | One item per [click] (slide-up or slide-left), [mark] when referred back |
| A table | – | 3 to 5 rows, few columns | Rows per [click] (slide-up), or the table at once and [mark] / highlight the row being discussed |

## The motion vocabulary

### Entrances (`data-enter`)

| Effect | What it says | Use for | Avoid |
|---|---|---|---|
| `fade` | "here is the next thing" | Anything; the safe default; supporting text after a key element | — |
| `slide-up` | "next point" | Cards, list items, panels: the standard for content | Huge elements (they travel too far) |
| `slide-left`, `slide-right` | movement along a row | Items of a row or a list that reads left to right (`slide-left` moves leftwards, so it comes from the right) | Mixing both directions on one slide |
| `slide-down` | arriving from above | A notice or banner that drops in | Normal content |
| `blur`, `blur-up` | coming into focus | A title, a follow-up sentence, a name | Several on one slide |
| `zoom` | "look at this" | A single number or picture | Text blocks |
| `pop` | something lands | Icons, dots, pins, badges, small SVG shapes | Large blocks of text |
| `grow-up`, `grow-down`, `grow-left`, `grow-right` | an amount, a length | Bars, axes, lines, arrows, connectors (they grow from the opposite edge, without fading) | Text: it gets squeezed while growing |
| `grow` | grows from the centre | Badges, check marks, circles | Text |
| `wipe` (= `wipe-right`), `wipe-left`, `wipe-up`, `wipe-down` | revealed in a direction | A formula, a line of text, panels opening from a middle line, labels moving away from an axis | Using it where the direction means nothing |
| `iris` | opens like a circle | A round icon, a quote mark, a photo of a person | Text |
| `draw` | being built | Line art, diagrams, routes, icons in SVG; `data-draw="sequence"` for a construction (`data-draw-order` and `data-draw-delay` on a shape change its turn or make it wait) | Text-only elements; diagrams that should already be there |
| `count` | a magnitude | One number per element; `data-from` to start elsewhere (count down: `data-from` above the value); `data-to`, `data-decimals` to control it; always `font-variant-numeric: tabular-nums` | Numbers the voice doesn't say |
| `type` | being written | One short closing line or a command | More than about 40 characters |
| `words` | weight, deliberateness | The key sentence, word by word | Long text (it takes 0.25 s a word) |
| `words-highlight` | like `words`, newest word lit | A rule or warning | Next to another word effect |
| `appear` | an instant switch | A screen or display changing state | Normal content (it looks like a glitch) |

`data-after="id"` chains an element to enter right after `#id` finishes (no manual `data-delay` math: Box A → Connector `data-after="box-a"` → Box B `data-after="conn-1"`); `data-delay` adds an optional gap; `data-stagger` on a parent brings its children in one after another (`data-each` names their effect, `data-stagger-of` picks which descendants, `data-stagger-from="last"` or `"center"` changes the order, `data-stagger-max` lets a long group take more than 1.5 s).

### Changes in place (the element stays visible)

| Tool | Use for |
|---|---|
| `data-enter="move"` + `data-move="dx,dy"` at a step | Shifting something by a known distance (a row onto a belt). `data-out` + `data-exit="move"` takes it back. |
| `[move id to target]` | "This goes there": sorting, matching, assigning. Make targets invisible slot elements (`fill="none"`, or transparent). |
| `[move id dx,dy]` | Moving by pixels (lift, push aside). `[move id 0,0]` returns. |
| `[turn id 45]` | A lever, a needle, a dial, a diverter. Turns around the element's centre. |
| `[scale id 1.2]` … `[scale id 1]` | Making one part bigger while the voice talks about it. |
| `[travel id along path]`, `data-enter="follow"` + `data-follow` | A vehicle on a route, a point on a curve, a parcel on its way. Draw the object pointing right; add `rotate` (`data-follow-rotate="auto"`) to turn it with the path. Set the length (`over 3`, `data-duration`) to match the words. |
| `[morph a to b]`, `data-enter="morph"` + `data-morph` / `data-morph-points` | A shape becoming another: tangle to loop, empty gauge to full, square to circle. Give both shapes the same number of points. |

`data-move-duration` (or `over 1.2` in the cue) sets the length; `data-ease` the easing (default `in-out`).

### Pointing and emphasis (the element is already visible)

| Tool | Use for |
|---|---|
| `[mark id]`, `data-mark="underline"` (the default for text) | A phrase or a line the voice refers to |
| `data-mark="highlight"` | A word or term inside a sentence or formula; give each term its own `data-mark-color` |
| `data-mark="box"` | A card, a tile, an image, a region of a screenshot (`data-mark-fit="block"` frames the whole element) |
| `data-mark="circle"` | A number, an icon, one spot |
| `[unmark]`, `[unmark id]` | Clearing marks before the voice moves on |
| `[pulse id]` | "This one": a gentle nudge on a card or a result; `data-emphasis="pulse"` pulses right after it enters |
| `[shake id]` | Wrong, broken, not allowed: only on the "don't" example |
| `[flash id]`, `[flash id #ffd23f]` | Alert or "look here now" on a bar, a sign, a value |
| `[read id]` | The voice reads the element's text aloud: a quote, a rule, a definition |

### Camera

| Tool | Use for |
|---|---|
| `[pan id 1.5]` | Walking through a large diagram region by region, without dimming |
| `[focus id]`, `[focus id 1.6 dim=0.5]` | A close-up on one detail with the rest dimmed; `data-zoom` on the element sets its zoom |
| `[unfocus]` | Back to the whole slide before the voice moves on (always, unless the slide ends) |

Zoom 1.4 to 1.8 looks calm; 2 and more only for small detail. Camera moves need about 1 s, so leave at least 4
words between two of them.

### Exits and swaps

Most things should stay until the slide ends: the slide's end is the exit. Use `data-out="n"` (with
`data-exit`) or `[hide id]` only when something must make room: a notice that has done its job, a "before" state
replaced by the "after" state in the same place. Stack the two states with `position: absolute` in a
`position: relative` container, give the old one `data-out` and the new one the same step. `data-exit` plays the
effect backwards and takes 65 % of the entrance length; `data-ease-out` changes its easing.

### Easing (`data-ease`)

| Easing | Feel | Use for |
|---|---|---|
| `out` (default) | smooth arrival | Almost everything |
| `in-out` | travel from A to B | Moves, travel, morphs (their default) |
| `linear` | mechanical, constant | Axes, progress bars, time |
| `back` | small overshoot | Badges, buttons, icons |
| `spring` | lively overshoot | Bars of a chart, playful lists |
| `elastic` | several bounces | One attention-grabber (a warning sign), at most once a lesson |
| `snappy` | quick, decisive | Notices, steps of a procedure, UI-like elements |

### Slide transitions

| Transition | Use for |
|---|---|
| `fade` | The whole lesson: `<html data-transition="fade">` |
| `morph` | Magic Move: elements sharing `data-morph-id="name"` across consecutive slides glide and resize smoothly from old to new position (good for carrying a hero card, diagram or title into the next slide). Leave the incoming `data-morph-id` element visible from slide start (no `data-step`, `data-enter` or `[show]`) and set `data-lead-in="0.8"` or higher when speech should wait for the glide |
| `dip` | The first slide of a chapter (with `data-lead-in="1"` so the voice starts after the black) |
| `push-left` | A slide that continues the previous one (same subject, next part); `push-right` to go back |
| `push-up`, `push-down` | Rarely: a vertical sequence (levels of a hierarchy) |
| `zoom` | Rarely: going into a detail of the previous slide |
| `wipe` | Rarely: a strong change of scene |
| `none` | A deliberate hard cut |

Never more than three kinds in one lesson.

### Ambient motion (`data-ambient`) and 60 fps

Use `data-ambient` sparingly (at most one element per slide) to keep a hero photo, background art or standalone diagram gently alive while the voice speaks: `ken-burns` (slow zoom-in with slight drift), `zoom-in`, `zoom-out`, `pan-left`, `pan-right`, or `float` (gentle vertical bob). Avoid putting ambient motion on body text or busy multi-step layouts.

Set `data-fps="60"` on `<html>` whenever a lesson uses `spring` or `elastic` easings, camera `[pan]`/`[focus]` moves, `[travel]`/`follow`, `morph` transitions or `data-ambient`—the extra frames make curves and zooms visibly silkier.

Subtle, deterministic CSS `@keyframes` (such as a slow `stroke-dashoffset` flow along a pipe or circuit, a quiet status pulse, or a slow rotating gear) can add broadcast polish to technical diagrams. Keep loops slow and restrained, and ensure elements stay inside the 1920 × 1080 stage at every point of the loop.

### Voice

| Cue | Use for |
|---|---|
| `[pause 0.5]` | After a big reveal, before a key sentence, between two thoughts on one slide |
| `[speed 0.9] … [/speed]` | The sentence that matters most; `[speed 1.1]` for an aside. Whole sentences only. |
| `[voice am_michael] … [/voice]` | A quote, a customer, the second person of a dialogue. Not for variety alone. |
| `[word](/phonemes/)` | A name Kokoro says wrongly (the user can also fix it in Studio's Words tab) |
| `data-voice`, `data-speed` on `<html>` | The lesson's voice and pace (0.9 to 1.0 for training) |
| `data-lead-in`, `data-tail` on a slide | More silence before or after a slide (a chapter start, a final thought) |

## Visual design for video

- **Stage:** 1920 × 1080. Padding at least 100 px (the patterns use 110 px top and bottom, 140 px left and right).
  Fill the stage: sparse slides centre their content vertically (`display: flex; flex-direction: column;
  justify-content: center` on the section).
- **Type:** titles 64 to 112 px, slide headings 60 to 76 px, body 30 to 48 px, labels at least 26 px; a kicker
  (28 px, bold, letter-spaced, accent colour) above headings. Lines under 60 characters. Bold for headings and
  numbers, regular for everything else.
- **Colour:** define tokens on `:root` (`--paper`, `--ink`, `--muted`, `--line`, `--card`, `--accent`, one second
  colour) and use only them. One accent for "this matters", the second colour for "good/OK" or a second data
  series. Dark slides (ink background) for the title, key messages and quotes. A company palette replaces the
  tokens; the structure stays.
- **Fonts:** `"Liberation Sans", "DejaVu Sans", sans-serif` (Arial-like); company fonts only as files in the zip.
- **Illustrations:** inline SVG, simple geometry, stroke widths 5 to 10, round caps and joins, the lesson's
  colours. Give every part that moves, is marked or is a camera target an `id`. Draw vehicles and arrows pointing
  right. Keep one `<svg>` per scene, so moves and morphs share coordinates.
- **Icons:** 64 to 90 px line icons in one style across the lesson (the patterns draw theirs in an 84 × 84 box).
- **CSS gotcha:** `section[data-slide] { … }` outranks `.title { … }`. Style slide variants as `section.title`,
  `section.dark`, so their background wins.
- **What changes later must have its place reserved:** elements hidden until their step still take up their
  space, so the layout doesn't jump. Stacked states use `position: absolute`.

## Directing a deck converted from PowerPoint

A lesson made by the `eumolpus-pptx` skill's `pptx_to_lesson.py` looks exactly like the user's deck, and it must stay
that way: its layout, colours, fonts, pictures and wording are the user's decisions, even where this guide would
choose differently (small footer text, a bullet slide, a busy chart). Direct it only with `data-*` attributes and
the narration; the principles, the pacing numbers and the motion vocabulary above apply in full, the sections on
treatment and visual design don't.

- **Units.** Every shape, text box, picture, table and chart is a positioned `<div class="pp">` with an `id`. Text
  paragraphs (`-p1`, `-p2` …), table rows (`-r1` …) and chart series (`-s1` …) have their own ids, so a point,
  a row or a data series can come in on its own `[click]`. Elements of the slide layout (logo, footer, page
  number, background shapes) are there from the start; leave them alone.
- **Start from the deck's animations.** The conversion report lists them per slide with the nearest Eumolpus
  effect ("fly in from bottom ≈ slide-up"). Keep their order unless it fights the narration, and settle them on
  one kind of motion per slide.
- **Motion that keeps the design:** `fade`, `slide-up` (and the other directions), `wipe`, `blur-up`, `zoom` and
  `pop` work on any element; `draw` on lines, arrows and outlined shapes; `grow-up` on chart series (bars grow
  from the axis); `data-stagger` on a pie's series brings in slice by slice; `count` on a text box that shows one
  number; `words` or `type` on one short line (a subline, a label).
- **Pointing:** `[mark id]` works on any id (paragraphs underline line by line, boxes get a frame); give a single
  word or number its own id with direct.py's `wrap`. `[focus id]` zooms the camera on a detail of a dense slide
  (a chart, a table row): at most a third of the slides.
- **Narration** comes from the speaker notes: rewrite them for speaking (they are often keywords), in English.
  Where a slide has no notes, say what the slide means, not what it lists.

## Mistakes that make a video look amateur

| Mistake | Fix |
|---|---|
| All points appear at once and the voice talks through them | One point per [click], at the word that names it |
| A [click] at the start of a long sentence | Move it to the noun the point is about |
| Every slide a title with bullets | Use the content-to-treatment table: cards, big numbers, diagrams, comparisons |
| Five effects on one slide; a different effect on every slide | One kind of motion per slide plus one accent; the same element type moves the same way everywhere |
| Points one or two words apart | Bring them in together with `data-stagger`, or say more about each |
| A slide where nothing changes for 15 s | Split the content into steps, or [mark] / [pan] what the voice talks about |
| An animation still running when the next step starts | Shorter `data-duration`, or more words before the next [click] |
| `type` on a paragraph, `words` on a long text | `fade` or `slide-up`; keep `type` and `words` for one line |
| [focus] on every slide, zoom 2 or more on a big element | One close-up where detail needs it, zoom 1.4 to 1.8, always [unfocus] |
| Many different transitions | `fade` for the lesson, `dip` for chapters |
| Something appears after the voice has stopped | Put its cue before the last words |
| A number that jitters while counting | `font-variant-numeric: tabular-nums` |
| Endless CSS animations (pulsing, spinning) | Leave them out, or keep one very subtle loop |
| Tiny text, text at the edge, content outside the stage | Sizes and margins above; the preview reports them |

## Before you deliver

1. `check_lesson.py` prints `CHECK OK`.
2. The review shows no tips, or each remaining tip has a reason.
3. The storyboard reads like a script: every cue sits on the word it belongs to, steps come 2 to 5 s apart.
4. If the preview works in the sandbox: `overview.png` shows every slide filled and balanced, and there are no
   layout warnings.
