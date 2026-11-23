# Input format

slidesync takes two files: a **deck** (`.pptx`) and a **narration script** (`.md`). Both are
usually AI-generated, so this page ends with instructions you can paste into those AI tools.

## The narration script

```markdown
---
voice: af_heart
speed: 1.0
---

<!-- Comments like this are ignored. -->

# Slide 1: Welcome
Welcome to forklift safety basics.

# Slide 2: Three things to check
Before you drive, check three things. [click] First, the brakes.
[click] Second, the forks and chains. [pause 1]
[click] And third, the warning lights.
```

| Element | Meaning |
|---|---|
| `# Slide N` or `# Slide N: Title` | Starts the narration for slide N (its position in the deck, as PowerPoint numbers it). The title is only for readability. |
| `[click]` | The slide's next **On-Click animation step** starts here: at the start of the next spoken word (minus `click_lead`). It can go between sentences or mid-sentence ("Start with a [click] walk around the truck"). |
| `[pause]`, `[pause 1.5]` | Silence, in seconds (default 1). Markers right after a pause fire after it. |
| Blank line | Paragraph break (a natural pause in the speech). |
| `<!-- ... -->` | Comment; not spoken. |
| `[word](/phonemes/)` | Kokoro's pronunciation override, passed through, e.g. `[Kokoro](/kˈOkəɹO/)`. |
| Front matter | Optional defaults: `voice`, `speed`, `lead_in`, `tail`, `click_lead`. Command-line flags win. |

Rules:

- Every visible slide needs a `# Slide N` section. It may be empty or only `[pause 3]`.
- Each section has **exactly as many `[click]` markers as the slide has On-Click steps**.
  `slidesync check` lists every mismatch.
- The slide advances when its narration ends (after `tail` seconds of silence).
- Hidden slides are skipped and need no section.

## The deck

Each slide gets its click steps in one of two ways:

**A. Named shapes (recommended for AI-built decks).** The slide has no animations. Every
element that should appear during the narration is its own shape, named `click1_…`,
`click2_…`, … in the Selection Pane (Home → Arrange → Selection Pane). SlideSync adds an
entrance animation (Fade, Appear, Wipe or Fly in; you choose in the app) to each and fires it
at its `[click]`. Shapes with the same number appear together (`click2_icon` and
`click2_text`). Numbers must count up from 1 without gaps. Everything else is visible from the
start.

**B. Your own animations.** Normal animations triggered **On Click**: one click = one step =
one `[click]`. Inside a step, **With Previous** and **After Previous** effects are fine, and
their relative timing is kept. If a step fades in a box and 0.5 s later an arrow, that
still happens, starting at the step's `[click]` time. Animations that start by themselves at
the beginning of a slide need no marker. If a slide has its own On-Click animations, any
`clickN` names on it are ignored.

You can mix A and B slide by slide. In both cases:

- Not supported: **trigger** animations (start when a specific shape is clicked).
- Slide transitions are fine. Existing slide timings and "advance on click" settings are
  overwritten.
- Embedded videos that play On Click count as a click step like any other animation.

## Timing settings

| Setting | Default | What it does |
|---|---|---|
| `lead_in` | 0.6 s | Silence at the start of each slide before the voice begins |
| `tail` | 1.0 s | Silence at the end of each slide before it advances |
| `click_lead` | 0.2 s | Start each animation this long before its word, so the element is already fading in when it is mentioned |
| `voice` | `af_heart` | Any Kokoro English voice: `af_*` / `am_*` (American), `bf_*` / `bm_*` (British) |
| `speed` | 1.0 | Speech speed |

---

## Prompt snippet for the narration AI

> Write the narration as Markdown, one section per slide, starting with `# Slide N: <slide title>`
> where N is the slide number. Write only words to be spoken: no stage directions, no
> bullet points, no Markdown formatting. For each slide, insert the marker `[click]` exactly
> where the next animated element should appear, right before the words that introduce it.
> Use exactly as many `[click]` markers as the slide has click animations (listed below
> per slide). Use `[pause 1]` for a deliberate one-second pause. Write numbers, units and
> abbreviations the way they should be spoken (for example "three point five meters",
> "P P E").
>
> Click animations per slide: (paste the output of `slidesync check`, or the slide plan)

## Instructions for the slide AI

For Microsoft 365 Copilot, a complete agent setup (prompt and skills) is in
[copilot/](../copilot/README.md). For
other tools, the key rules: one shape per point, named `click1_…`, `click2_…` in narration
order, no animations, and the same slide plan for both deck and narration.

Tip: make the narration AI and slide AI work from the same slide plan (slide → list of
points in order). Then the number of points on each slide is its number of clicks, and both
outputs match.
