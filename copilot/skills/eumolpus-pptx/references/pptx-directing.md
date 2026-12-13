# Directing Converted PowerPoint Decks for Studio-Grade Motion

A converted PowerPoint deck is visually locked—yet with `direct.py` you can turn even a dense corporate deck into a smooth, broadcast-quality narrated video while printing `DESIGN KEPT` every time.

## 1. Know Your Addressable Units (from `conversion.txt`)

| Deck object | ID pattern in `conversion.txt` | Best animation treatment |
|---|---|---|
| Title / subtitle | `#s2-title-1`, `#s2-subtitle-2` | Slide-start `blur-up` / `slide-up` + `fade` (`data-delay="0.3"`) |
| Bullet text box | Paragraphs `#s2-body-2-p1`, `-p2`, `-p3` | One paragraph per `[click]` (`slide-up` or `slide-left`); never animate the whole box at once if there are 3+ points |
| Table | Rows `#s5-table-2-r1`, `-r2`, `-r3` | Keep header row `-r1` visible; reveal data rows `-r2`, `-r3` per `[click]` (`slide-up`), OR keep table visible and `[mark]` each discussed row (`data-mark="box"`) |
| Bar / column chart | Series `#s4-chart-1-s1`, `-s2` | `data-enter="grow-up" data-ease="spring"` per `[click]` so bars spring up from the axis |
| Line / area chart | Series `#s4-chart-1-s1` | `data-enter="wipe-right"` or `draw` (for SVG paths) |
| Pie / doughnut chart | Series `#s4-chart-1-s1` | `data-enter="iris"` or `data-stagger="0.12" data-each="pop"` |
| Lines, arrows, connectors | `#s3-connector-4`, `#s3-arrow-5` (`connects #A -> #B`) | **Always `data-enter="draw"`** (traces straight, elbow, curved & rotated connectors along their exact path from tail to arrowhead; pair with `data-delay` right before the target box `#B`) |
| SmartArt & grouped diagrams | `#s3-smartart-1`, child `#s3-shape-2`, `#s3-connector-3` | Reveal child boxes & connectors step by step following `connects #from -> #to` in `conversion.txt` (or `deck_map.json`) |
| Single-KPI callout box | `#s3-kpi-1` (contains one number) | `data-enter="count"` (add `data-duration="1.2"`) |
| Hero photo / illustration | `#s1-picture-3` | `data-enter="zoom"` or subtle `data-ambient="ken-burns"` on opening/chapter slides |
| Master / layout items | Listed under `background from the layout/master` | **Leave completely untouched** so logos, footers, and page numbers stay rock-steady |

## 2. Turning Dense Slides Into Guided Cinema

Corporate slides are often packed with text, wide tables, or complex diagrams. Never let a busy slide sit static for 30 seconds:

1. **Spotlight key numbers & terms with `wrap` + `[mark]`:**
   Use `direct.py`'s `wrap` to isolate a single KPI, deadline, or key phrase inside an existing paragraph without changing a pixel of styling:
   ```json
   "wrap": [
     {"in": "s4-body-2-p3", "text": "$2.4M", "id": "s4-rev", "attrs": {"data-mark": "circle"}},
     {"in": "s4-body-2-p4", "text": "zero downtime", "id": "s4-zero", "attrs": {"data-mark": "highlight", "data-mark-color": "#ffd08a"}}
   ]
   ```
   *(If the same word appears twice in one paragraph, pass `"occurrence": 2`.)*
2. **Guided camera tours on dense diagrams or tables:**
   Zoom smoothly into regions of a cluttered slide (`[pan s6-group-left 1.5]` → `[focus s6-chart-2 1.6 dim=0.5]` → `[unfocus]`). Keep camera moves on **at most 1/3 of slides** and leave >= 4 words between camera cues.
3. **Magic Move between consecutive PowerPoint slides (`DESIGN KEPT`!):**
   Many corporate decks reuse the same visual anchor (a section pill, a diagram, a product photo, or a KPI box) across consecutive slides in a new position or size! Because `data-morph-id` and `data-transition="morph"` are `data-*` attributes, you can link them in `plan.json`:
   - Slide 3 element `#s3-badge-1`: `{"data-morph-id": "sec-badge"}`
   - Slide 4 `attrs`: `{"data-transition": "morph", "data-lead-in": "0.9"}`
   - Slide 4 element `#s4-badge-1`: `{"data-morph-id": "sec-badge"}` *(leave visible at slide start—no `data-step` or `data-enter`!)*
   Result: Apple-Keynote-grade Magic Move across the user's own PowerPoint slides, with `DESIGN KEPT`!
4. **Always enable 60 fps (`"data-fps": "60"` in `"lesson"`):**
   Smooths every `spring` chart reveal, `[focus]`/`[pan]` camera glide, `data-ambient`, and Magic Move transition.

## 3. Respecting PowerPoint's Own Animations (While Upgrading Them)

`conversion.txt` reports PowerPoint's original click sequence (e.g., `click 1: fly in from bottom #s2-card-1 (≈ slide-up)`):
- **Keep the author's reveal order** unless it contradicts the spoken story.
- **Calm down chaotic decks:** If a slide originally mixed Spin, Bounce, Random Bars, and Fly-In from four directions, unify its content onto **one clean family** (e.g., `slide-up` for cards, `grow-up` + `spring` for chart bars) plus at most one accent (`pop`, `count`, or `[flash]`).
- **Keep `data-step` clean:** Only add `data-step` to elements you explicitly trigger with `[click]` in that slide's narration. Never leave an unused `data-step` or skip a step number.

## 4. Elevating Speaker Notes into Natural Spoken Narration

- Speaker notes are often fragments (`- Q3 up 14% / mention EMEA / wrap up`) or written in German/another language.
- Translate into clear spoken **English** (Kokoro is English-only), using short active sentences and `"you"`.
- Never read a bulleted slide verbatim like a robot—explain the *meaning* while timing `[click]` right before the phrase that introduces each item.
- Aim for **40–120 words (15–45 s)** per slide. If a slide's notes exceed 150 words, tighten the spoken phrasing so viewers stay engaged without cutting key facts.
