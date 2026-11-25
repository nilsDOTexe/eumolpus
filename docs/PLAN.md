# SlideSync 2: feature plan

**Status:** implemented, 2026-11-25 (milestones M1–M3). Differences from the draft below:

- Live progress uses Server-Sent Events (`/api/events`) instead of WebSockets: the server only
  pushes, so SSE is simpler and does the same job.
- "Drag an element from the preview onto a word": you click the element in the preview, then click
  the word in the timeline and choose *Show it here* (or *Hide it here*, *Zoom to it here*).
  Dragging across the preview iframe and the timeline isn't reliable in browsers.
- Golden-frame tests check the runtime's state at chosen times (hidden before a cue, shown after
  it, reused frames while nothing moves) instead of comparing images.
- The Docker image is built and pushed by CI; `compose.yaml` pulls it, or builds it with
  `--build`.

**2.1 (2026-11-25):** slide transitions (`data-transition`), highlight marks (`[mark id]`), a
second voice for passages (`[voice x] … [/voice]`), the **Words** tab for acronyms and names
(one-click pronunciation decisions into the company list), and **Export** with a ready-made
message for Copilot. See docs/FORMAT.md and the README.

**2.2 (2026-11-26):** Studio redesign ("Paper", light and dark): a slide list with a picture of each
slide (made by the server, remade only when the slides look different), a toolbar under the
element selected in the preview, the panels as a switch at the top, narration first in the Edit
tab, a compact timeline (shared animation rows, an overview strip, Snap/Free), and a library with
search, filters and "continue where you left off". Keys work again after clicking the preview.

**In one sentence:** you drop a finished HTML lesson (slides + narration in one file) into a
local web app. SlideSync voices it with Kokoro, shows every animation on a timeline where
you can drag it and add pauses, and renders an MP4.

## Scope

| In | Out (deliberately) |
|---|---|
| Docker container in WSL, local web app at `http://localhost:8080` | PowerPoint (rendering and import) |
| **Kokoro** as the only voice engine, **CPU only** | Other TTS engines, voice cloning, GPU features |
| **One HTML file per lesson: the slides and the narration inside it**, styled by the user (from Copilot) | Themes, layouts, components, templates: the look is entirely the HTML's |
| A few `data-` attributes and narration cues that SlideSync understands | Any LLM access inside SlideSync |
| Animation runtime, timeline editor, renderer | Screen recording, avatars, LMS packages |
| MP4 + subtitles | |

**Principles:**
- **The HTML file is the single source of truth.** Studio edits (cue moves, pauses, timing)
  are written back into it as plain markup.
- **The user can always** download the current file, tweak it (by hand or with Copilot) and
  re-upload it.
- **SlideSync never changes how slides look,** only *when* things appear.
- Preview = render.
- Everything stays local.

---

## 1. Workflow

```
Copilot / any editor                                 SlideSync (Docker, localhost:8080)
  writes lesson.html            ── upload ──►   ┌──────────────────────────────────────┐
  (slides, styling, narration)                  │ 1 Import   html or zip (html + media)│
        ▲                                       │ 2 Check    structure, cues, media    │
        │   big changes: download, edit,        │ 3 Narrate  Kokoro, word timestamps   │
        └── re-upload (same lesson)  ◄──────────│ 4 Tune     timeline: drag, pauses    │
                                                │ 5 Render   MP4, SRT/VTT, thumbnail   │
                                                └──────────────────────────────────────┘
```

**Re-upload:** uploading a new version of an existing lesson replaces the file but keeps the
voice cache, so only changed sentences are spoken again. Studio shows what changed (slides
added or removed, narration diff, cues moved) before the new version is applied.

---

## 2. Lesson format

Plain HTML with your own CSS. SlideSync only needs to know three things: where slides are,
what is spoken, and what appears when.

```html
<!doctype html>
<html lang="en" data-voice="af_heart" data-speed="1.0">
<head>
  <style> /* your styling, fonts, everything */ </style>
</head>
<body>

<section data-slide>
  <h1>Forklift safety basics</h1>
  <aside data-narration>Welcome to forklift safety basics.</aside>
</section>

<section data-slide data-tail="1.5">
  <h2>Three things to check</h2>
  <ul>
    <li data-step="1">Brakes</li>
    <li data-step="2" data-enter="wipe">Forks and chains</li>
    <li data-step="3">Warning lights</li>
  </ul>
  <img id="truck" src="media/truck.svg" data-step="1" data-enter="slide-left" data-delay="0.2">
  <p id="tip" class="callout" data-enter="pop">Never skip the check.</p>
  <aside data-narration>
    Before you drive, check three things. [click] First, the brakes.
    [click] Second, the forks and chains. [pause 1]
    [click] And third, the warning lights. [show tip]
  </aside>
</section>

</body>
</html>
```

### 2.1 Structure
| Markup | Meaning |
|---|---|
| `<section data-slide>` | One slide. The renderer shows it on a 1920×1080 stage (other sizes via `data-size` on `<html>`). |
| `<aside data-narration>` | What Kokoro speaks on this slide. It's never shown in the video. |
| `data-voice`, `data-speed` | On `<html>` for the whole lesson, or on a slide to override it |
| `data-lead-in`, `data-tail` | Silence before or after a slide's narration (seconds) |

### 2.2 Animations (attributes on any element)
| Attribute | Meaning |
|---|---|
| `data-step="n"` | Hidden until the n-th `[click]`; several elements can share a step |
| `id` + `[show id]` cue | Hidden until that cue |
| `data-enter` | `fade` (default), `appear`, `wipe`, `slide-left/right/up/down`, `zoom`, `pop`, `draw` (SVG strokes), `type` (text) |
| `data-exit` + `data-out="n"` or `[hide id]` | Leaves at step n or at that cue |
| `data-duration`, `data-delay` | Animation length, delay after its cue (seconds) |
| *(your own CSS animations)* | Allowed. They start when their slide or element appears, are shown on the timeline, and are seeked frame-exactly. |

### 2.3 Narration cues
| Cue | Meaning |
|---|---|
| `[click]` | Next step, fired at the start of the following word |
| `[click +0.3]` | Same, shifted by seconds (written by the timeline when dragged freely) |
| `[show id]`, `[hide id]` | One element enters or leaves |
| `[focus id]`, `[unfocus]` | Zoom to an element, dim the rest |
| `[pause 1.5]` | Silence |
| `[speed 0.9]…[/speed]` | Slower or faster speech for a passage |
| `[word](/phonemes/)` | Kokoro pronunciation override |
| `<!-- … -->` | Comment, not spoken |

### 2.4 Rules for the HTML
- Everything needed (images, fonts, CSS) is inline or in the uploaded zip. The container
  renders offline; the checker lists every external URL.
- JavaScript in the lesson is ignored when rendering, because only the runtime controls
  time. The checker reports scripts and animations it can't control (for example GIFs and
  JS libraries).
- **`docs/FORMAT.md` is the complete reference.** It's written so it can be handed to
  Copilot as instructions, and the checker also runs in the Copilot skill.

---

## 3. Platform
- **One image** `slidesync` (CPU) and one `compose.yaml`. `docker compose up -d` once with
  `restart: unless-stopped`. The port binds to `127.0.0.1` only. A Windows `.url` shortcut
  opens Studio.
- **Inside the image:**
  - Python 3.12: FastAPI with Server-Sent Events for progress, and a job queue backed by SQLite.
  - Kokoro, CPU PyTorch, and all English voices.
  - Chromium via Playwright, and FFmpeg.
  - The Studio front end (React + TypeScript), served as static files.
- **One volume** `~/SlideSync` holds the lessons and caches. It's reachable from Windows via
  `\\wsl$\…`, or as a folder under `/mnt/c`.
- **The CLI in the same image:**
  `docker compose exec slidesync slidesync check|narrate|render lesson.html`.
- CI builds and tests the image and publishes it to GHCR.

---

## 4. Studio

### 4.1 Screens
1. **Library:** lessons with thumbnail, duration and last render. Drop an HTML file or zip
   to create a lesson, or onto an existing lesson to re-upload it.
2. **Lesson editor:** preview, narration panel and timeline.
3. **Check report**, also shown inline:
   - slides without narration, step numbers with no matching `[click]` (or the reverse),
     unknown ids
   - missing media, external URLs, content outside the 1920×1080 stage
   - unsupported scripts or animations
   - slide length and speaking rate
4. **Render queue:** progress, ETA, cancel, downloads.
5. **Settings:** default voice and speed, pronunciation lexicon (applies to all lessons),
   cache cleanup.

### 4.2 Lesson editor

```
┌───────────────────────────────────────────────────────────────────────────────────────┐
│ ◂ Forklift safety      Voice: Heart ▾  1.0×     ⏮ ⏵ ⏭  0:42 / 5:18   ⤓ HTML  ⤒ Upload  Render ▸ │
├──────────────────────────────────────────────────────────┬────────────────────────────┤
│                                                          │ Narration · slide 2        │
│            preview (exact frame at the playhead)         │ Before you drive, check    │
│                                                          │ three things. ⟨1⟩ First,   │
│                                                          │ the brakes. ⟨2⟩ Second, …  │
│                                                          │ ⏸1.0  ⟨3⟩ And third, the   │
│                                                          │ warning lights. ⟨tip⟩      │
├──────────────────────────────────────────────────────────┴────────────────────────────┤
│        0:30          0:35          0:40          0:45          0:50          0:55     │
│ Slides  ▕ 1 Title  ▏▕ 2 Three things to check ──────────────────────────▏▕ 3 Brakes …  │
│ Voice   ▁▂▅▇▅▂▁▂▆▇▅▃▁   ▂▅▇▆▃▁▂▅▇▅▂ ░░pause░░ ▁▃▆▇▅▂▁▂▅▇▆▃▁                          │
│ Words   Before you drive, check three things. First, the brakes. Second, the forks… │
│ Anim    ◆1 ▭▭ li:Brakes   ◆2 ▭▭ li:Forks     ◆3 ▭▭ li:Warning  ◆tip ▭ pop             │
│         └ #truck ▭▭▭▭ slide-left                                                      │
│ Camera                                   ◆focus truck ▭▭▭▭▭▭▭▭                         │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

Clicking a bar selects and outlines its element in the preview, and the reverse works too.
`⤓ HTML` downloads the current file, with all timeline edits included.

---

## 5. The timeline

Every change is saved back into the HTML as the markup from section 2, so the file stays
complete and readable.

### 5.1 Tracks
| Track | Content |
|---|---|
| **Slides** | One block per slide (lead-in + narration + tail) |
| **Voice** | Kokoro waveform; pauses as hatched blocks |
| **Words** | Every spoken word at its exact time |
| **Animations** | One bar per animated element: starts at its cue (diamond), length = duration. Elements of the same step are grouped. Your own CSS animations appear as well. |
| **Camera** | `[focus]` ranges |

### 5.2 Moving animations
| Action | Written to the HTML |
|---|---|
| Drag a cue diamond to another word | The `[click]` / `[show id]` marker moves before that word |
| Drag with Alt (no word snap) | `[click +0.35]`: an exact shift in seconds |
| Drag a bar's right edge | `data-duration` on the element |
| Drag one element within its step group | `data-delay` on the element |
| Right-click a bar | Change `data-enter`, add an exit, remove the cue |
| Drag an element from the preview onto a word | A new `[show id]` cue (adds an `id` if there isn't one) |

Rules:
- Cues snap to word starts.
- A step can't move before the previous one (red outline instead of reordering).
- Everything is undoable (Ctrl+Z / Ctrl+Y).

### 5.3 Managing the narration
| Action | Result |
|---|---|
| Click between two words → **Insert pause** | `[pause 0.5]`; drag its edge to change the length, Delete removes it |
| Drag a slide's start or end edge | `data-lead-in` / `data-tail` on that slide |
| Edit text in the narration panel | Only the changed sentence is spoken again (about 1–2 s on CPU); cues stay on their words |
| Select a passage → speed | `[speed 0.9]…[/speed]` |
| Click a word → **Pronunciation** | Lexicon entry with Listen, for this lesson or all lessons |
| Play from any point, loop a range | Preview with audio, frame-exact |

Every cue hangs on a word. A new pause or a changed sentence therefore shifts everything
after it automatically; nothing is re-timed by hand.

### 5.4 Technically
- The server computes one timeline model (`timeline.json`: words, pauses, cues, animations
  with start and length). Preview and render use the same model.
- Preview is an iframe running the runtime; scrubbing calls `seek(t)`, play runs in real
  time with the audio.
- Edits are small commands (`moveCue`, `insertPause`, `setDuration`, …). The server applies
  them to the HTML with a **format-preserving rewrite**: only the touched attribute or
  narration text changes; the rest of the file stays byte-for-byte as uploaded.
- Each save keeps a snapshot (`.slidesync/history/`), restorable in the editor. Re-uploads
  appear there as versions too.

---

## 6. Runtime and rendering
- **`slidesync-runtime.js`:** injected by SlideSync (the user's HTML doesn't need to include
  it).
  - It lays the slides out on the stage and hides elements until their cues.
  - It drives all enter and exit animations (Web Animations API) plus the lesson's own CSS
    animations from one clock.
  - It exposes `seek(t)` and `play()`.
- **Render:** Chromium headless; for each frame `seek(t)`, then a screenshot. Static frames
  are captured once and repeated, and chunks render in parallel tabs (CPU cores).
- **Incremental:** each slide segment is cached by the hash of its HTML, media and audio.
  After an edit only changed slides are rendered again; FFmpeg joins segments without
  re-encoding.
- **Audio:** per-slide Kokoro WAVs, loudness normalized (−16 LUFS).
- **Targets (to measure):** 10 min at 1080p in under 10 min on 4 cores from scratch; under
  30 s after a one-slide change.

## 7. Outputs
- MP4 (H.264 + AAC), 720p, 1080p or 4K, 30 fps, chapter marks per slide
- Subtitles SRT and VTT (word-exact), as separate files (no burned-in captions)
- Narration WAV or MP3, thumbnail PNG

## 8. Copilot side (Agent Builder)
- **One skill** with `FORMAT.md` (the reference from section 2), an example lesson and the
  checker script. Copilot writes the complete HTML (look included) and runs the checker
  before offering the file.
- **No templates** in the skill. The company look is whatever the user tells Copilot,
  for example by attaching the company template as a reference.

---

## 9. What gets removed from the current code
- **PowerPoint and its timing model:** `slidesync/powerpoint.py`, `deck.py`,
  `timing.schedule`, `pywin32`, `python-pptx`.
- **The Windows app and installer:** tkinter `gui.py`, `install.py`, `SlideSync.pyw`,
  `portable.py`, `tools/bundle.py`, `.github/workflows/bundle.yml`,
  `tests/test_install.py`. The installer parts were uncommitted work from yesterday.
- **The old Copilot and example files:**
  - `copilot/add_company_template.py` and the template handling in the skills
    (`templates/`, `make_skills.py` template parts)
  - the plan-JSON-to-PPTX builder script
  - `examples/sample.pptx`, `make_sample_deck.py`

**Kept:**
- Kokoro engine and cache (`tts.py`)
- Word-timestamp timing (`narrate_slide`, extended with offset, speed, show/hide)
- Narration syntax (`script.py`, extended; now read from `<aside data-narration>`)
- Subtitles
- The checker (rewritten for HTML)

## 10. Milestones
| # | Milestone | Content |
|---|---|---|
| **M1** | **Engine** | Docker image + compose, format v1 + `FORMAT.md`, HTML parser, checker, Kokoro narration with all cues, runtime (`seek`/`play`, enter and exit animations, CSS animations), renderer with frame reuse, MP4 + SRT/VTT, CLI, sample lesson, golden-frame tests in CI. Old code removed; Copilot skill updated. |
| **M2** | **Studio + timeline** | Library, upload and re-upload with diff, editor with preview, narration panel, **timeline (section 5)**, check report, render queue, history, HTML download |
| **M3** | **Polish** | `[focus]` camera, `draw`/`type` animations, chapters, incremental render, parallel render, pronunciation lexicon UI |

**Possible later** (not planned): interactive HTML player, SCORM, 9:16 and 1:1 formats,
background music from your own file.
