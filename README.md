<img src="assets/slidesync.png" width="64" height="64" alt="">

# SlideSync: narrated training videos from HTML lessons

SlideSync turns one HTML file into a finished training video. It voices the narration with
[Kokoro](https://github.com/hexgrad/kokoro), makes every element appear exactly when the narration
reaches it, and renders an MP4 with subtitles. A timeline shows every animation and every word, so
you can drag a cue to another word or add a pause, without touching the HTML.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/studio-dark.png">
  <img src="docs/studio.png" alt="SlideSync Studio: the slide list, the preview with a selected element, the narration and the timeline">
</picture>

```
 Copilot agent ─────────► lesson.html ─────────► SlideSync Studio ─────────► video.mp4
 (plans the lesson,        slides + design +      (voice, timeline,           + subtitles.srt/.vtt
  writes and checks it)    narration in one file   render)                   + narration.mp3
```

Everything runs on your computer, in one Docker container, without internet after setup and
without any AI service: the lesson comes finished from you or from Copilot.

**Contents:** [Install](#install) · [Copilot agent](#the-copilot-agent) ·
[Make a video](#make-a-video) · [The timeline](#the-timeline) · [Lesson format](#lesson-format) ·
[How it works](#how-it-works) · [Command line](#command-line) ·
[Troubleshooting](#troubleshooting) · [Development](#development) · [License](#license)

## Install

You need **Docker** with **WSL 2** on Windows (Docker Desktop, or Docker Engine inside WSL), or
Docker on Linux or a Mac. No GPU: SlideSync runs on the CPU.

1. Get this repository into WSL, e.g. `git clone https://github.com/nilsDOTexe/traings-video-creation.git slidesync`.
2. Start it:

   ```bash
   cd slidesync
   docker compose up -d
   ```

   The first start downloads the image (about 3 GB: voice model, browser, FFmpeg). To build it
   yourself instead, run `docker compose up -d --build`.
3. Open **<http://localhost:8080>** in your Windows browser. Double-click `SlideSync.url` for a
   shortcut; copy it to your desktop.

SlideSync keeps running in the background and starts again with Docker
(`restart: unless-stopped`). It is reachable only from your computer.

**Where your files are:** lessons, videos and settings are in the `data` folder next to
`compose.yaml` (in Explorer: `\\wsl$\<distro>\...\slidesync\data`). To keep them in your Windows
user folder instead, start it with `SLIDESYNC_DATA=/mnt/c/Users/<you>/SlideSync docker compose up -d`.

**Your fonts:** lessons can use the fonts in the image (Liberation, DejaVu, Noto, and Carlito and
Caladea, which have the widths of Calibri and Cambria) and fonts that come with the lesson. For a
company font in every lesson, put its `.ttf` or `.otf` files in the `fonts` folder next to
`compose.yaml` (or set `SLIDESYNC_FONTS`) and run `docker compose up -d` again.

**Update:** `git pull && docker compose pull && docker compose up -d`. Your lessons stay.

## The Copilot agent

A Microsoft 365 Copilot agent (built in Agent Builder, no Copilot Studio needed) plans a lesson with
you and writes the HTML: from a topic or a document, in your company's design if you give it one.
It directs every slide like a video, not a slide deck: it picks a proven pattern per slide, times
each animation to the words, and reviews its own work (pacing estimate, storyboard, pictures of the
key frames) with SlideSync's checker before it hands the lesson to you.

Give it a **PowerPoint** and it recreates the deck exactly (every shape, picture, table and chart
where it is, in its colours and fonts) and adds only the animations and the narration, starting
from your speaker notes and your deck's own animations. Its checker makes sure the design stays
untouched, and with a PDF export of the deck it compares every slide with PowerPoint's own picture.
Setup takes about five minutes: [copilot/README.md](copilot/README.md).

## Make a video

Studio shows the slides on the left (with the transition between each pair), the preview in the
middle, and the panels on the right: **Edit**, **Words**, **Check**, **Videos** and **History**. The
timeline runs along the bottom. It follows your system's light or dark mode; the moon/sun button
switches it.

1. **Import:** drop the lesson (`.html`, or a `.zip` with the HTML and its images) into the
   library. Kokoro starts speaking it right away (about a third of real time on a laptop CPU;
   everything it has spoken is cached).

   <picture>
     <source media="(prefers-color-scheme: dark)" srcset="docs/library-dark.png">
     <img src="docs/library.png" alt="The library: continue where you left off, search, status filters and the import tile">
   </picture>

2. **Check:** the **Check** tab lists anything that would go wrong: a step without its
   `[click]`, a missing image, a file from the internet, text that doesn't fit the slide, narration
   that's too fast. Click an entry to jump there.
3. **Acronyms:** the **Words** tab lists every acronym and unknown name in the narration (SAP, KPI,
   LOTO, product names), says how Kokoro pronounces it now, and plays it in its sentence. One click
   decides: spell it out (S-A-P), say it as a word, "sounds like …", or keep it. Decide for
   **All lessons** and it goes into your company's pronunciation list, so the next lesson already
   gets it right.
4. **Watch and tune:** press <kbd>Space</kbd> to play, or click a slide on the left to jump to it.
   Fix the timing on the timeline (below) and the narration text in the **Edit** tab. Click an
   element in the preview to select it: a small toolbar under it changes how it enters, and the
   narration panel offers `[show]`, `[mark]` and `[focus]` for it. After **Apply**, Kokoro speaks every passage whose text
   changed again, in full (a passage runs up to the next `[pause]`), so the voice flows naturally.
   That takes a few seconds; the title bar, the preview and the narration panel show it with a
   running timer, and everything updates when it's done. Moving cues or changing pauses needs no
   new speech and is instant.
5. **Render:** **Render** → choose 720p, 1080p or 4K → **Render video**. You get:

   | File | What it is |
   |---|---|
   | `<lesson>.mp4` | The video (H.264, AAC, loudness-normalized narration, a chapter per slide) |
   | `<lesson>.srt`, `<lesson>.vtt` | Subtitles, timed to the word |
   | `<lesson>-narration.mp3`, `.wav` | The narration alone |
   | `<lesson>.png` | A thumbnail |

   After a change, only the slides that changed are rendered again.

**Bigger changes with Copilot:** Copilot still has the version you uploaded, and Studio stores every
change in the HTML. So click **Export**: download the current version (with all your timeline
changes), write what Copilot should change, and copy the ready-made message. It tells Copilot to
continue from this file and keep your changes, and lists the open problems from the Check tab.
Attach the file in the Copilot chat, paste the message, and **Upload** the file Copilot gives
back. Studio shows what changed (slides, narration, files) before it applies the new version.
Every version is kept in **History**, where you can restore or download it.

## The timeline

| Track | What you can do |
|---|---|
| **Slides** | Click a slide for its settings (or its picture in the slide list). The blue strip at a slide's start is its transition: click it to choose another one (fade, dip to black, push, zoom, soft wipe, or a cut), drag its end for the length. Drag the hatched start or end to change the silence before or after its narration. Double-click to jump to it. |
| **Voice** | The narration waveform. Pauses are hatched blocks: drag their end to change the length, click them to change or remove them. Passages spoken by a second voice are labelled with its name: click to change the voice. |
| **Words** | Every word at the moment it's spoken. Click a word to insert a pause before it, fix its pronunciation, speak it (or a Shift-clicked passage) with another voice, or (with an element selected in the preview) show, hide, mark or zoom to that element there. Shift-click a second word to change the speed of a passage. |
| **Cues** | One dot per `[click]`, `[show]`, `[hide]`, `[focus]`, `[pan]`, `[mark]`, `[pulse]`, `[shake]`, `[flash]`, `[move]`, `[travel]`, `[morph]`, `[turn]`, `[scale]`, `[read]`. Drag it onto another word; with **Free** (or holding <kbd>Alt</kbd>) it lands exactly where you drop it. Right-click to shift it in seconds or remove it. |
| **Animations** | One bar per element and animation; bars share a row when they don't overlap. Drag the right end for its duration, drag the bar to delay it after its cue, right-click to choose another effect or when it leaves. Your own CSS animations are shown too. |
| **Camera** | `[focus]` zooms. |
| **Marks** | `[mark]` highlights: underline, box, circle or highlighter. Right-click the element's bar for the style. |

The strip above the tracks shows the whole lesson: click or drag it to scroll. Every change is saved
in the HTML right away and can be undone.

| Key | Does |
|---|---|
| <kbd>Space</kbd> | Play / pause |
| <kbd>←</kbd> <kbd>→</kbd> | One frame back / forward (with <kbd>Shift</kbd>: one second) |
| <kbd>Page Up</kbd> <kbd>Page Down</kbd> | Previous / next slide |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd>, <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd> | Undo, redo |
| <kbd>Delete</kbd> | Remove the selected pause or cue |
| <kbd>Ctrl</kbd>+wheel | Zoom the timeline |
| <kbd>Ctrl</kbd>+<kbd>Enter</kbd> | Apply the narration text |
| <kbd>Esc</kbd> | Deselect |

**Pronunciation:** the **Words** tab covers acronyms and names. For any other word, click it in the
timeline → **Pronunciation…**, and write how it sounds (`sequel` for SQL) or give Kokoro phonemes
(`/kˈOkəɹO/`), for this lesson or for all lessons. The list for all lessons is in **Settings**,
together with the default voice and speed: paste a list from your company glossary there
(`SAP = S A P`, one per line), or download it to share with colleagues.

## Lesson format

A lesson is plain HTML with your own CSS. SlideSync needs three things:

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

- `<section data-slide>` is one slide on a 1920 × 1080 stage;
- `<aside data-narration>` is what Kokoro says;
- `data-step`, `data-enter`, `data-transition`, `[click]`, `[show id]`, `[mark id]`, `[focus id]`,
  `[voice …]`, `[pause]` and friends say
  what appears when.

The complete reference, for people and for Copilot: [docs/FORMAT.md](docs/FORMAT.md). How to
use it for a video that looks professional (pacing, which motion for which content, mistakes to
avoid): [docs/DIRECTION.md](docs/DIRECTION.md). A full example lesson:
[examples/forklift-safety/lesson.html](examples/forklift-safety/lesson.html); 17 directed slide
patterns that use every effect: [examples/patterns/lesson.html](examples/patterns/lesson.html)
(content and figures of both are made up for the demo; the forklift lesson is not real safety training).

## How it works

1. **Narration:** Kokoro speaks each slide and reports when every word starts. A cue fires at the
   start of the word after it (0.2 s early, plus its own shift). Pauses, lead-in and tail are
   silence. Every cue is tied to a word, so when a sentence or a pause changes, everything after it
   moves along.
2. **One timeline:** from the cues and the `data-` attributes SlideSync computes when every
   animation starts and how long it takes. The preview in Studio and the renderer use exactly
   this timeline and the same small runtime (`slidesync/runtime/runtime.js`), which can put the
   page into the state of any moment: what you see in the preview is what the video shows.
3. **Render:** headless Chromium shows each frame and takes a screenshot. Frames where nothing
   moves are captured once. Each slide becomes its own video segment (several in parallel),
   cached by a hash of everything that affects it. FFmpeg joins the segments and adds the
   narration and chapters.
4. **Your file stays yours:** timeline edits rewrite only the attribute or the narration text they
   touch; the rest of the HTML stays byte for byte as you uploaded it. The lesson's own scripts
   never run (a Content Security Policy blocks them), and nothing is loaded from the internet.
   The preview in Studio runs in a sandboxed frame with its own opaque origin (no `allow-same-origin`);
   Studio drives it only through `postMessage`, so lesson content can't reach Studio or its API.
5. **Formulas:** LaTeX in slide text (`$x^2$`, `$$…$$`) is turned into MathML in the page that
   preview and render load; the lesson file keeps the LaTeX.

Subtitles show the narration as written ("1/3", "x²"). `--subtitles spoken` (or *Subtitles: As spoken*
in Studio's Render panel) writes them as the voice says them ("one third", "x squared"), with the same
cues and timing; the video segments are not rendered again for that.

## Command line

The image contains the `slidesync` command, which works on any lesson folder:

```bash
docker compose exec slidesync slidesync check  /data/lessons/<id>/lesson.html
docker compose run --rm -v "$PWD/my-lesson:/work" slidesync slidesync render /work/lesson.html --height 1080 -o /work/out
```

| Command | Does |
|---|---|
| `slidesync check lesson.html` | Check the lesson (exit code 1 on errors) |
| `slidesync check --layout lesson.html` | Also open it in the browser: text outside the slide, cut off, smaller than 24 px or at the edge (render prints the same warnings) |
| `slidesync review lesson.html [--storyboard] [--preview DIR] [--estimate]` | Direction tips (dead air, crowded or late steps, too many kinds of motion, …); `--storyboard` lists what happens at which second with the words spoken; `--preview` saves a picture of each slide's key moments; `--estimate` times it without the voice |
| `slidesync narrate lesson.html` | Speak it and print the cue times |
| `slidesync render lesson.html -o out [--height 720\|1080\|2160] [--subtitles written\|spoken]` | Narrate if needed, render MP4, subtitles and audio |
| `slidesync serve [--port 8080] [--data DIR]` | Run Studio |
| `slidesync voices` | List the 28 English voices |
| `slidesync models [--download]` | Check (or download) the voice model |

## Troubleshooting

| Problem | Fix |
|---|---|
| <http://localhost:8080> doesn't open | `docker compose ps` should show the container as running (healthy). `docker compose logs` shows why it isn't. Port taken? Change the left `8080` in `compose.yaml`. |
| Red errors in the Check tab | They say what to fix and where. Narration errors you can fix in the Edit tab; others in the HTML (download it, fix it, upload it). |
| A picture or font is missing in the video | Rendering is offline: files must be in the lesson zip with relative paths (`media/x.png`), not links to the internet. The Check tab lists such links. |
| Text is cut off or reaches outside the slide | The Check tab lists it after the preview loads. Make the text shorter or smaller in the HTML. |
| A word is mispronounced | Click it in the timeline → **Pronunciation…** |
| An animation from a library (GSAP, …) doesn't play | Scripts don't run. Use `data-enter` effects or CSS `@keyframes`. |
| Render is slow | Most time goes into slides with moving content. Static slides render in seconds. Only changed slides render again. |
| Disk fills up | **Settings → Storage** clears the voice and slide caches; delete old videos in each lesson's **Videos** tab. |

## Development

| Folder | Contents |
|---|---|
| `slidesync/` | Python package: lesson parser and editor (`lesson.py`, `edit.py`), narration syntax (`narration.py`), Kokoro (`tts.py`), timeline (`timeline.py`), checker (`check.py`), direction review and storyboard (`review.py`), key-frame preview (`preview.py`), runtime (`runtime/`), renderer (`render.py`), Studio API (`server/`) |
| `studio/` | Studio web app (React + TypeScript + Vite); `npm run build` writes into `slidesync/server/static` |
| `copilot/` | The Agent Builder prompt, the skill source (`skills/`) and the packaged skill (`upload/`) |
| `examples/` | Example lesson; slide patterns (`patterns/`) |
| `docs/` | Lesson format, director's guide, plan, screenshots |
| `tests/` | Python tests (fake voice, real Chromium); `studio/src/*.test.ts` for the timeline math |

Development needs **Python 3.10 to 3.12** (Kokoro 0.9.4 doesn't install on 3.13+; with a newer system Python
use `uv venv -p 3.12` or `python3.12 -m venv .venv`).

```bash
python -m venv .venv && . .venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch
pip install -e ".[dev]" && python -m playwright install chromium
slidesync models --download                       # Kokoro model and voices (~340 MB)
(cd studio && npm ci && npm run build)            # or `npm run dev` on :5173 next to `slidesync serve`
SLIDESYNC_FAKE_TTS=1 slidesync serve --data ./data   # a fast fake voice for UI work
pytest                                            # and: (cd studio && npm test)
python copilot/make_skills.py                     # rebuild the Copilot skill after changing it, the docs, the patterns or slidesync/
```

CI (`.github/workflows/ci.yml`) runs both test suites, builds the Docker image, pushes it to
`ghcr.io/<owner>/slidesync` from `main` and `v*` tags, and renders the example inside it. A test
fails if `copilot/upload/slidesync-lesson.zip` is out of date.

## License

SlideSync is under the [MIT License](LICENSE). It is provided as is, without warranty: check the
videos you make with it before you use them for training.

The Docker image also contains third-party software under its own licenses, among them the
Kokoro-82M voice model (Apache-2.0), eSpeak NG (GPL-3.0) and FFmpeg (GPL). See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the full list and how to get their source
code.

SlideSync is an independent project, not affiliated with or endorsed by Microsoft or Docker.
Microsoft 365, Copilot, PowerPoint and Windows are trademarks of the Microsoft group of companies;
Docker is a trademark of Docker, Inc.
