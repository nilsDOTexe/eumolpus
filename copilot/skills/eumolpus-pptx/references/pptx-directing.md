# Directing Converted PowerPoint & PDF Decks with Exact Element Order

A Studio-imported deck is visually locked (`DESIGN KEPT`), yet with **Named Beats**, **visual clusters (`C0`, `C1`, …)**, and **`chain` (`data-after`)** you can turn corporate slides into broadcast-grade narrated video with guaranteed causal reveal order (`ORDER OK`).

## 1. Know Your Addressable Units (from `deck-brief.json` & `slides-annotated.png`)

| Deck object | How it appears in `deck-brief.json` | Best animation treatment |
|---|---|---|
| Title / subtitle | Cluster `C0` (`role: "title"`) | Leave static OR reveal at `"at": "start"` with `blur-up` / `fade` (`delay: 0.3`) |
| Visual card (box + icon + heading + body) | Cluster `C1`, `C2`, `C3` (`member_ids: [...]`) | **Always animate the cluster ID (`"show": ["C1"]`)** so card, icon, and text arrive together — never animate text before its background box! |
| Bullet text box | Paragraphs `#s2-body-2-p1`, `-p2`, `-p3` | One paragraph per `[beat:...]` (`slide-up` or `slide-left`), OR group tightly linked lines with `"stagger": 0.14` |
| Table | Rows `#s5-table-2-r1`, `-r2`, `-r3` | Keep header row `-r1` visible; reveal data rows `-r2`, `-r3` per beat (`slide-up`), OR keep table visible and `[mark]` each discussed row |
| Bar / column chart | Series `#s4-chart-1-s1`, `-s2` | `"enter": "grow-up", "ease": "spring"` per beat so bars spring up from the axis |
| Line / area chart | Series `#s4-chart-1-s1` | `"enter": "wipe-right"` or `"draw"` |
| Pie / doughnut chart | Series `#s4-chart-1-s1` | `"enter": "iris"` or `"stagger": 0.12` with `pop` |
| Lines, arrows, connectors | `#s3-connector-4` in `connections: [{from, to, connector}]` | **Always chain in causal order:** `"chain": ["C1", "s3-connector-4", "C2"]` with `"connector_enter": "draw"` (never reveal a connector before its source or after its target!) |
| Single-KPI callout | Cluster with `role: "kpi"` (single metric) | `"enter": "count", "duration": 1.1` (use `fade`/`pop` if the cluster also has a label shape) |
| Hero photo / illustration | Cluster with `role: "media"` | `"enter": "zoom"` or `"ambient": "ken-burns"` via `"elements"` on opening/chapter slides |
| Master / layout items | Excluded from clusters (background/logo/footer) | **Leave untouched** so logos, footers, and page numbers stay rock-steady |
| PDF Guided Cinema slide | `source: "pdf"` with regions `#sN-region-1` (`C0..Ck`) | **Do NOT animate entrance on regions!** Use `[pan C1 1.5]`, `[focus C2 1.6 dim=0.5]`, `[mark C2]`, and `[unfocus]` to guide the viewer's eye across the crisp PDF page |

## 2. Beat Schema Reference (`plan.json`)

Every slide in `"slides"` supports `"attrs"`, `"start"`, `"beats"`, `"wrap"`, `"elements"` (fine-grained overrides), and `"narration"`:

```json
{
  "lesson": {"data-transition": "fade", "data-fps": "60", "data-voice": "af_heart"},
  "slides": {
    "3": {
      "attrs": {"data-transition": "fade"},
      "start": [
        {"target": "C0", "enter": "blur-up"}
      ],
      "beats": {
        "b2": {"show": ["C1"], "enter": "slide-up"},
        "b3": {"chain": ["s3-connector-4", "C2"], "enter": "slide-up"},
        "b4": {"show": ["C3", "C4"], "enter": "slide-up", "stagger": 0.18}
      },
      "wrap": [
        {"in": "s3-body-2-p2", "text": "$2.4M", "id": "s3-rev", "attrs": {"data-mark": "circle"}}
      ],
      "elements": {
        "s3-picture-9": {"data-ambient": "ken-burns"}
      },
      "narration": "Our workflow has four stages. [beat:b2] Intake checks every request. [beat:b3] It routes directly to verification, where savings hit [mark s3-rev] two point four million dollars. [beat:b4] Both approval and archival finish automatically."
    }
  }
}
```

### Start & Beat fields
- `"start"`: list of slide-start items (`{"target": "C0", "enter": "blur-up", "after": "prev", "delay": 0.2, "duration": 0.6, "ambient": "ken-burns"}`).
- `"beats"`: object mapping each beat name (`"b2"`, `"b3"`, …) to its action object, referenced as `[beat:b2]` in `"narration"`.
- `"show": ["C1", "s3-shape-2"]`: reveals listed clusters/IDs together on this beat. Add `"stagger": 0.15` to stagger multiple targets cleanly via `data-delay` steps without needing extra `[beat:...]` cues.
- `"chain": ["C1", "s3-conn-4", "C2"]`: reveals targets sequentially in strict causal order! Item 1 starts on the beat; Item 2 gets `data-after="<item1-anchor>"`; Item 3 gets `data-after="<item2-anchor>"` (plus optional `"stagger": 0.1` seconds between links). Connectors automatically use `data-enter="draw"`.
- `"enter"` / `"ease"` / `"duration"` / `"delay"` / `"emphasis"`: motion family (`slide-up`, `fade`, `grow-up`, `draw`, `pop`, `count`, `wipe-right`, `blur-up`), easing (`out`, `spring`, `back`, `snappy`, `linear`), duration in seconds, initial delay in seconds, post-entrance emphasis.
- `"out": ["C1"]` (plus optional `"exit"`): hides the listed clusters/IDs when this beat fires (great for state swaps!).

### Cluster-aware cues in narration
You can reference cluster IDs directly inside `[mark C1]`, `[focus C2 1.6 dim=0.5]`, `[pan C2 1.4]`, `[pulse C1]`, `[flash C1]`, or `[shake C1]` — `direct.py` automatically resolves `C1` to its container/anchor element ID!

## 3. Order Rules Enforced by `ORDER OK` (`validate_order`)

`direct.py --brief deck-brief.json --check` and `check_lesson.py --brief deck-brief.json` automatically catch the two classic slide-order bugs:
1. **No orphan overlays:** If element A sits visually inside card/container B (as recorded in `deck-brief.json`), A must NEVER appear earlier than B! Using cluster IDs (`C1`) prevents this automatically.
2. **Causal connector order:** For every glued connector `A -> B` in `connections`:
   - `connector` must not appear **before** its source `A`,
   - target `B` must not appear **before** `connector` (unless all three appear together on the same beat),
   - `connector` should use `data-enter="draw"` (not `grow-right` or `slide-up`).

## 4. Turning Dense Slides & PDF Pages Into Guided Cinema

1. **Spotlight key numbers & phrases with `wrap` + `[mark]`:**
   Isolate a single KPI or term inside an existing paragraph without changing styling (`"occurrence": 2` if repeated).
2. **Guided camera tours on dense diagrams, tables, or PDF fallback slides:**
   Use `[pan C1 1.5]` → `[focus C2 1.6 dim=0.5]` → `[mark C2]` → `[unfocus]`. Keep camera moves on **at most 1/3 of slides** (or on PDF-cinema slides) and leave >= 4 spoken words between moves.
3. **Magic Move between consecutive slides (`DESIGN KEPT`):**
   Put `{"data-morph-id": "sec-badge"}` in `"elements"` on Slide N and Slide N+1, and `{"data-transition": "morph", "data-lead-in": "0.9"}` in Slide N+1 `"attrs"`. Leave the incoming target visible from slide start (no beat, no `data-enter`, no `data-after`).
4. **Always set `"data-fps": "60"` in `"lesson"`** for smooth springs, camera glides, `draw` traces, and Magic Move.

## 5. Respecting PowerPoint's Own Animations & Speaker Notes

- `deck-brief.json` preserves PowerPoint's real click/with/after build sequence (`anim_steps`). Keep the author's intended logical sequence when it matches the visual flow, and unify chaotic mixed effects onto **one primary motion family plus at most one accent** per slide.
- Translate non-English speaker notes and PowerPoint review comments (`comments`) into crisp, natural spoken **English** (40–120 words per slide; 6–14 words between beats; `[pause 0.5]` at major turns; `[speed 0.9] … [/speed]` around the key rule at sentence boundaries only).
