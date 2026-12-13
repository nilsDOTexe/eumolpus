<div align="center">
  <img src="assets/eumolpus.svg" width="84" height="84" alt="Eumolpus logo">
  <h1>Eumolpus</h1>
  <p><strong>Turn a single HTML lesson into a narrated, timed training video — 100% locally.</strong></p>
  <p>
    <a href="#workflow-overview">Workflow</a> ·
    <a href="#setup">Setup</a> ·
    <a href="#copilot-agent">Copilot Agent</a> ·
    <a href="#using-eumolpus-studio">Studio Guide</a> ·
    <a href="#the-timeline">Timeline</a> ·
    <a href="#lesson-format">Lesson Format</a> ·
    <a href="#command-line">CLI</a> ·
    <a href="#troubleshooting">Troubleshooting</a> ·
    <a href="#development">Development</a> ·
    <a href="#license">License</a>
  </p>
</div>

Eumolpus converts a self-contained HTML file into a finished training video. It voices your script with [Kokoro](https://github.com/hexgrad/kokoro), synchronizes every animation to the exact word spoken, and renders a loudness-normalized MP4 with subtitles. In **Eumolpus Studio**, a visual timeline shows every word, cue, and animation—so you can drag a cue to another word, add a pause, or fix a pronunciation without touching the HTML.

Everything runs **on your own machine** in a single Docker container—on CPU (no GPU needed), completely offline after setup, and without sending lesson data to any external AI service.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/studio-dark.png">
  <img src="docs/studio.png" alt="Eumolpus Studio: the slide list, the preview with a selected element, the narration and the timeline">
</picture>

---

## Workflow Overview

Eumolpus separates **content creation** from **voicing, timing, and rendering**, using a single HTML file as the source of truth throughout:

```text
  1. Author                      2. Refine in Studio                 3. Deliver
 ┌────────────────────────┐     ┌──────────────────────────────┐    ┌──────────────────────────┐
 │ Copilot agent          │     │ Eumolpus Studio              │    │ <lesson>.mp4             │
 │ (from a topic, doc, or │────►│ • Auto-voice with Kokoro     │───►│ <lesson>.srt / .vtt      │
 │  PowerPoint deck)      │     │ • Check layout & timing      │    │ <lesson>-narration.mp3   │
 │                        │     │ • Fix acronyms & glossary    │    │ <lesson>-narration.wav   │
 │ …or write HTML by hand │     │ • Drag cues & pauses         │    │ <lesson>.png (thumbnail) │
 └────────────────────────┘     └──────────────────────────────┘    └──────────────────────────┘
           ▲                                   │
           └───── Export HTML + feedback ──────┘
                  (round-trip without losing timeline edits)
```

1. **Create the lesson (`lesson.html` or `.zip`)** — Generate it with the included [Microsoft 365 Copilot agent](#copilot-agent) (from a topic, a document, or an existing PowerPoint deck), or author the HTML directly.
2. **Import into Eumolpus Studio** — Drop the file into the library. Kokoro immediately voices the narration and maps every word to the timeline.
3. **Check, tune, and polish** — Fix layout or timing warnings in **Check**, set acronym pronunciations in **Words**, and fine-tune cues, transitions, and pauses visually on the timeline.
4. **Iterate when needed** — For larger structural or design edits, click **Export** to hand the updated HTML (including all your timeline changes) back to Copilot, then **Upload** the revision with a side-by-side diff.
5. **Render** — Export a 720p, 1080p, or 4K MP4 with chapter markers, word-timed subtitles, and standalone narration audio.

---

## Setup

### Prerequisites

- **Windows:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine) with **WSL 2**
- **Linux / macOS:** Docker with Docker Compose
- **Hardware:** CPU only — no GPU required

### Quick Start

1. **Clone the repository** (on Windows, clone inside WSL):

   ```bash
   git clone https://github.com/nilsDOTexe/traings-video-creation.git eumolpus
   cd eumolpus
   ```

2. **Start Eumolpus Studio:**

   ```bash
   docker compose up -d
   ```

   The first start downloads the prebuilt image (~3 GB, containing the Kokoro voice model, Chromium, and FFmpeg). To build the image locally instead, run:

   ```bash
   docker compose up -d --build
   ```

3. **Open Studio** in your browser at **<http://localhost:8080>**.
   On Windows, you can double-click `Eumolpus.url` (or copy it to your desktop) as a shortcut.

Eumolpus runs in the background (`restart: unless-stopped`) and binds to `127.0.0.1:8080`, so it is reachable only from your computer.

### Storage, Fonts & Updates

| Setting | Default & How to Customize |
|---|---|
| **Lessons & videos (`EUMOLPUS_DATA`)** | Stored in `./data` next to `compose.yaml` (in Windows Explorer: `\\wsl$\<distro>\...\eumolpus\data`). To store files directly in your Windows user folder instead:<br>`EUMOLPUS_DATA=/mnt/c/Users/<you>/Eumolpus docker compose up -d` |
| **Company fonts (`EUMOLPUS_FONTS`)** | Lessons can use fonts bundled in the image (Liberation, DejaVu, Noto, plus Carlito and Caladea, which match the metrics of Calibri and Cambria) or fonts inside the lesson zip. For company-wide fonts, drop `.ttf`/`.otf` files into `./fonts` (or set `EUMOLPUS_FONTS`) and run `docker compose up -d`. |
| **Updating Eumolpus** | Run `git pull && docker compose pull && docker compose up -d`. Your lessons, renders, and settings in `data/` remain untouched. |

---

## Copilot Agent

Eumolpus includes a ready-to-use **Microsoft 365 Copilot agent** (built in Agent Builder—no Copilot Studio required) split across five focused skills (`eumolpus-author`, `eumolpus-motion`, `eumolpus-pptx`, `eumolpus-polish`, `eumolpus-verify`) that stay well within M365 Copilot's limits while leaving 3 skill slots free for your own brand or glossary skills. Setup takes about five minutes: see **[copilot/README.md](copilot/README.md)**.

- **From a topic or document:** Plans a storyboard, applies curated or company themes, selects from 26 modular animation patterns (including Magic Move, ambient motion, software UI walkthroughs, radial gauges, trend lines, and restrained CSS `@keyframes` flows), generates exact SVG charts via `svg_helpers.py`, and verifies pacing, motion craft, and layout before delivery.
- **From an existing PowerPoint:** Converts the deck faithfully—preserving every shape, image, table, chart, color, and font—and directs only animations, timing, and English narration via `direct.py`. Its checker verifies `DESIGN KEPT` and can compare every slide against a PDF export.
- **Round-tripping from Studio:** Patches only the slides you ask to change (`patch_lesson.py`), addresses Check warnings and Review Mode timestamped notes, and audits that untouched slides preserve every manual Studio edit (`PRESERVED OK`).

---

## Using Eumolpus Studio

Studio is organized into four areas: the **slide list** (left, with transitions between slides), the **live preview** (center), the **inspector panels** (**Edit**, **Words**, **Check**, **Videos**, **History** on the right), and the **timeline** (bottom). Studio follows your system's light or dark theme; use the moon/sun button in the top bar to switch manually.

### 1. Import a lesson

Drop a `.html` file (or a `.zip` containing the HTML plus its local images/fonts) into the library. Kokoro immediately starts voicing it (roughly 3× faster than real time on a laptop CPU), and every voiced passage is cached.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/library-dark.png">
  <img src="docs/library.png" alt="The library: continue where you left off, search, status filters and the import tile">
</picture>

### 2. Run through the Check tab

Open **Check** to catch problems before rendering: steps missing a `[click]`, missing local images, blocked external URLs, text overflowing a slide, or narration that runs too fast. Click any warning to jump straight to the affected slide or element.

### 3. Fix acronyms and pronunciations

Open **Words** to review every acronym and unfamiliar term (e.g., `SAP`, `KPI`, `LOTO`, product names). Studio shows how Kokoro currently pronounces each term and lets you audition it in context. With one click, choose to spell it out (`S-A-P`), read it as a word, provide a "sounds like …" spelling, or keep it as is.

Choose **All lessons** to save the entry to your shared company glossary in **Settings** (where you can also bulk-paste entries like `SAP = S A P` or export the list for colleagues). For any other word in the script, click it directly on the **Words** track in the timeline → **Pronunciation…** and enter a phonetic spelling (`sequel` for SQL) or Kokoro phonemes (`/kˈOkəɹO/`).

### 4. Watch, tune timing, and edit narration

- Press <kbd>Space</kbd> to play/pause, or click any slide on the left to jump to it.
- Click any element in the preview to select it: use the floating toolbar below it to change its entrance effect, or insert `[show]`, `[mark]`, and `[focus]` cues from the narration panel.
- Edit the spoken text in the **Edit** tab and click **Apply** (or <kbd>Ctrl</kbd>+<kbd>Enter</kbd>). Kokoro re-voices only the passages whose text changed (a passage runs up to the next `[pause]`), keeping vocal flow natural. Moving cues or adjusting pauses requires no re-voicing and updates instantaneously.

### 5. Render the video

Click **Render**, pick **720p**, **1080p**, or **4K**, and choose **Render video**. Studio produces:

| Output File | Description |
|---|---|
| `<lesson>.mp4` | H.264 video, AAC audio, loudness-normalized narration, with a chapter marker per slide |
| `<lesson>.srt`, `<lesson>.vtt` | Subtitles timed to the word (choose *As written* or *As spoken* in the Render panel) |
| `<lesson>-narration.mp3`, `.wav` | Standalone narration audio |
| `<lesson>.png` | Video thumbnail |

When you re-render after making changes, only the slides that actually changed are rendered again.

### Round-tripping bigger changes with Copilot

Because Studio writes every timeline and text edit directly back into the lesson's HTML, you never lose work when going back to Copilot:

1. Click **Export** in Studio, download the current lesson file, describe what you want changed, and copy the generated prompt (which includes any open items from the **Check** tab and instructs Copilot to preserve your edits).
2. Attach the downloaded file in your Copilot chat and paste the prompt.
3. Click **Upload** in Studio with Copilot's updated file. Studio previews the exact diff (slides, narration, assets) before applying it.
4. Every previous version is preserved in **History**, where you can inspect, restore, or download it at any time.

---

## The Timeline

The overview strip above the tracks shows the entire lesson; click or drag it to scrub or scroll. Every edit saves immediately to the HTML and supports full undo/redo.

| Track | What you can do |
|---|---|
| **Slides** | Click a slide for its settings. Click the blue transition strip at a slide's start to switch transitions (fade, dip to black, push, zoom, soft wipe, or cut) and drag its edge to adjust duration. Drag the hatched lead-in or tail to adjust silence before/after narration. Double-click to jump to the slide. |
| **Voice** | Displays the narration waveform. Hatched blocks are pauses—drag their right edge to resize, or click to edit/remove. Passages assigned to a second voice show its name; click to change voices. |
| **Words** | Shows every word at the exact moment it is spoken. Click a word to insert a pause before it, fix its pronunciation, switch voices (or Shift-click a range for a passage), or—with an element selected in the preview—insert `[show]`, `[hide]`, `[mark]`, or `[focus]` right there. Shift-click a second word to adjust speaking speed for a passage. |
| **Cues** | One dot per `[click]`, `[show]`, `[hide]`, `[focus]`, `[pan]`, `[mark]`, `[pulse]`, `[shake]`, `[flash]`, `[move]`, `[travel]`, `[morph]`, `[turn]`, `[scale]`, or `[read]`. Drag a cue onto another word; enable **Free** (or hold <kbd>Alt</kbd>) to place it anywhere freely. Right-click to nudge in seconds or remove. |
| **Animations** | One bar per animated element (non-overlapping bars share a row). Drag the right edge to change duration, drag the bar to add delay after its cue, or right-click to change the entrance/exit effect. Custom CSS animations appear here too. |
| **Camera** | Displays `[focus]` camera zooms. |
| **Marks** | Displays `[mark]` highlights (underline, box, circle, or highlighter). Right-click a bar to change its style. |

### Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| <kbd>Space</kbd> | Play / pause |
| <kbd>←</kbd> / <kbd>→</kbd> | Step one frame back / forward (hold <kbd>Shift</kbd> for 1 second) |
| <kbd>Page Up</kbd> / <kbd>Page Down</kbd> | Previous / next slide |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd> | Undo / redo |
| <kbd>Delete</kbd> | Remove the selected pause or cue |
| <kbd>Ctrl</kbd>+scroll | Zoom the timeline |
| <kbd>Ctrl</kbd>+<kbd>Enter</kbd> | Apply narration text changes |
| <kbd>Esc</kbd> | Deselect |

---

## Lesson Format

A lesson is standard HTML + CSS built around three conventions:

```html
<section data-slide>
  <h2>Three things to check</h2>
  <ul>
    <li data-step="1">Brakes</li>
    <li data-step="2" data-enter="wipe">Forks and chains</li>
    <li data-step="3">Warning lights</li>
  </ul>
  <aside data-narration>
    Before you drive, check three things. [click] First, the brakes.
    [click] Second, the forks and chains. [pause 1] [click] And third, the warning lights.
  </aside>
</section>
```

- `<section data-slide>` defines a slide on a 1920 × 1080 stage.
- `<aside data-narration>` contains the script voiced by Kokoro.
- `data-step`, `data-enter`, `data-transition`, and inline cues (`[click]`, `[show id]`, `[mark id]`, `[focus id]`, `[voice …]`, `[pause]`, etc.) control what happens and when.

### Further Reading & Examples

- **[docs/FORMAT.md](docs/FORMAT.md)** — Complete syntax and attribute reference (for authors and Copilot).
- **[docs/DIRECTION.md](docs/DIRECTION.md)** — Director's guide: pacing, choosing the right motion, and common pitfalls.
- **[examples/forklift-safety/lesson.html](examples/forklift-safety/lesson.html)** — Complete sample lesson.
- **[examples/patterns/lesson.html](examples/patterns/lesson.html)** — 17 directed slide patterns demonstrating every built-in effect.

*(Content and figures in both example lessons are fictional demo data; the forklift example is not real safety training.)*

### How It Works Under the Hood

1. **Word-anchored narration:** Kokoro voices each slide and outputs timestamps for every word. Cues fire at the start of the following word (0.2 s early, plus any custom offset). Because cues anchor to words, editing a sentence or pause automatically shifts everything after it.
2. **Single deterministic timeline:** Studio's preview and the video renderer share the exact same computed timeline and runtime (`eumolpus/runtime/runtime.js`), which can seek the page to any exact timestamp—guaranteeing what you preview is what gets rendered.
3. **Incremental Chromium + FFmpeg rendering:** Headless Chromium captures frames (static stretches are captured once). Each slide renders as an independent cached segment in parallel, hashed by all inputs that affect it. FFmpeg concatenates the segments, muxes loudness-normalized audio, and embeds slide chapters.
4. **Non-destructive & sandboxed:** Timeline edits modify only the specific attributes or narration text they touch; the rest of your HTML stays byte-for-byte intact. Lesson scripts never execute (blocked by CSP), external network requests are blocked, and Studio's preview runs in a sandboxed iframe with an opaque origin (no `allow-same-origin`) controlled strictly over `postMessage`.
5. **Math & subtitles:** LaTeX expressions (`$x^2$`, `$$…$$`) render as native MathML without altering the LaTeX in your source file. Subtitles default to the written narration (`1/3`, `x²`), or switch to `--subtitles spoken` (*As spoken* in Studio) for phonetic captions (`one third`, `x squared`) without re-rendering video segments.

---

## Command Line

The Docker image bundles the `eumolpus` CLI for automation and batch rendering:

```bash
# Check a lesson inside Studio's data volume
docker compose exec eumolpus eumolpus check /data/lessons/<id>/lesson.html

# Render a local lesson folder directly
docker compose run --rm -v "$PWD/my-lesson:/work" eumolpus \
  eumolpus render /work/lesson.html --height 1080 -o /work/out
```

| Command | Description |
|---|---|
| `eumolpus check lesson.html` | Validate lesson structure and cues (exits `1` on errors) |
| `eumolpus check --layout lesson.html` | Also inspect in Chromium for overflow, clipping, text `< 24 px`, or edge crowding |
| `eumolpus review lesson.html [--storyboard] [--preview DIR] [--estimate]` | Direction feedback (dead air, crowded steps, motion variety); `--storyboard` prints a second-by-second script; `--preview` saves key-frame PNGs; `--estimate` computes timing without TTS |
| `eumolpus narrate lesson.html` | Voice the lesson and print cue timestamps |
| `eumolpus render lesson.html -o out [--height 720\|1080\|2160] [--subtitles written\|spoken]` | Voice (if needed) and render MP4, subtitles, audio, and thumbnail |
| `eumolpus serve [--port 8080] [--data DIR]` | Launch Eumolpus Studio |
| `eumolpus voices` | List the 28 built-in English Kokoro voices |
| `eumolpus models [--download]` | Check or download the Kokoro voice model |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| <http://localhost:8080> doesn't open | Run `docker compose ps` to confirm the container is running (healthy), or `docker compose logs` to see errors. If port `8080` is busy, change the left port in `compose.yaml`. |
| Red errors in the Check tab | Each item shows what to fix and where. Narration errors can be fixed in **Edit**; structural HTML issues can be fixed by downloading, editing, and re-uploading the file. |
| Missing image or font in the rendered video | Rendering is completely offline: package assets inside the lesson `.zip` using relative paths (`media/x.png`) rather than internet URLs. The **Check** tab flags external links. |
| Text is cut off or overflows the slide | Shown in **Check** once the preview loads. Shorten the copy or reduce its font size in the HTML. |
| A word is mispronounced | Click the word on the **Words** track in the timeline → **Pronunciation…** (or review acronyms in the **Words** tab). |
| A JS animation library (e.g., GSAP) doesn't run | Lesson JavaScript is disabled for security and determinism. Use `data-enter` effects or CSS `@keyframes`. |
| Rendering feels slow | Static slides render in seconds; most time goes into animated slides. Subsequent renders skip unchanged slides automatically. |
| Disk space is growing | Open **Settings → Storage** to clear voice and slide caches, and delete old renders from each lesson's **Videos** tab. |

---

## Development

### Repository Layout

| Folder | Contents |
|---|---|
| `eumolpus/` | Python package: lesson parser & editor (`lesson.py`, `edit.py`), narration parser (`narration.py`), Kokoro TTS (`tts.py`), timeline (`timeline.py`), checker (`check.py`), direction review (`review.py`), key-frame previews (`preview.py`), browser runtime (`runtime/`), renderer (`render.py`), and Studio API (`server/`) |
| `studio/` | Studio web app (React + TypeScript + Vite); `npm run build` outputs to `eumolpus/server/static` |
| `copilot/` | Agent Builder prompt, skill sources (`skills/`), and packaged skill zip (`upload/`) |
| `examples/` | Sample forklift lesson and 17 slide patterns (`patterns/`) |
| `docs/` | Lesson format spec, director's guide, design notes, and screenshots |
| `tests/` | Python test suite (fake TTS + real Chromium); `studio/src/*.test.ts` for Studio and timeline math |

### Local Setup

Local development requires **Python 3.10–3.12** (Kokoro 0.9.4 does not support Python 3.13+; if your system Python is newer, use `uv venv -p 3.12` or `python3.12 -m venv .venv`).

```bash
python -m venv .venv && . .venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch
pip install -e ".[dev]" && python -m playwright install chromium
eumolpus models --download                         # Kokoro model and voices (~340 MB)
(cd studio && npm ci && npm run build)             # or `npm run dev` on :5173 next to `eumolpus serve`
EUMOLPUS_FAKE_TTS=1 eumolpus serve --data ./data   # fast fake voice for UI development
pytest                                             # and: (cd studio && npm test)
python copilot/make_skills.py                      # rebuild Copilot skill after editing skills, docs, patterns, or eumolpus/
```

CI (`.github/workflows/ci.yml`) runs both test suites, builds the Docker image, pushes it to `ghcr.io/<owner>/eumolpus` on `main` and `v*` tags, and renders the example lesson inside the container. Tests will fail if the packaged skills in `copilot/upload/` are out of date.

---

## License

Eumolpus is under the [MIT License](LICENSE). It is provided as is, without warranty: check the
videos you make with it before you use them for training.

The Docker image also contains third-party software under its own licenses, among them the
Kokoro-82M voice model (Apache-2.0), eSpeak NG (GPL-3.0) and FFmpeg (GPL). See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the full list and how to get their source
code.

Eumolpus is an independent project, not affiliated with or endorsed by Microsoft or Docker.
Microsoft 365, Copilot, PowerPoint and Windows are trademarks of the Microsoft group of companies;
Docker is a trademark of Docker, Inc.
