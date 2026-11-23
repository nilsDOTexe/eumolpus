<img src="assets/slidesync.png" width="64" height="64" alt="">

# SlideSync: narrated training videos from PowerPoint

SlideSync turns a PowerPoint deck and a narration script into a finished training video. It
speaks the narration with [Kokoro TTS](https://github.com/hexgrad/kokoro), makes every element
appear exactly when the narration mentions it, and has PowerPoint export the MP4. No manual
timing, no video editing.

A Microsoft 365 Copilot agent writes both input files for you, in your company's PowerPoint
template.

```
 Copilot agent ──────────► deck.pptx + deck_script.md ──────► SlideSync app ──────► video.mp4
 (plans the slides with     (your company template,           (voice, timing,       + subtitles.srt
  you, builds both files)    elements named click1, click2)    PowerPoint export)   + timed.pptx
```

**Contents:** [What you need](#what-you-need) ·
[1. Install SlideSync](#1-install-slidesync-on-windows) ·
[2. Set up the Copilot agent](#2-set-up-the-copilot-agent-once) ·
[3. Create a deck and script](#3-create-a-deck-and-a-script-with-the-agent) ·
[4. Make the video](#4-make-the-video) ·
[Without Copilot](#writing-decks-and-scripts-without-copilot) ·
[How the timing works](#how-the-timing-works) ·
[Troubleshooting](#troubleshooting) ·
[Command line](#command-line) ·
[Development](#development)

## What you need

- A Windows laptop with the **PowerPoint desktop app** (2010 or later; Microsoft 365 is
  ideal). The web version of PowerPoint can't export videos.
- For the Copilot agent: **Microsoft 365 Copilot** with **Agent Builder**. Copilot Studio is
  not needed.
- Your company's PowerPoint **template** (.pptx or .potx).
- A few GB of disk space and an internet connection for the one-time setup. After that,
  SlideSync runs offline.

## 1. Install SlideSync on Windows

1. Download this repository (**Code → Download ZIP**) and unpack it somewhere permanent, e.g.
   `Documents\SlideSync`. Or `git clone` it.
2. Double-click **`Install SlideSync.bat`**. It takes about 10 minutes and needs no admin
   rights. It:
   - installs [uv](https://docs.astral.sh/uv/), which sets up a private Python 3.12 inside the
     folder (other Python installs are not touched),
   - installs PyTorch (the GPU build if you have an NVIDIA card, otherwise the CPU build),
     SlideSync and the Kokoro voice engine,
   - downloads the voice model and all 28 English voices (about 340 MB),
   - puts a **SlideSync** shortcut on your desktop and in the Start menu.
3. Start **SlideSync** from the shortcut.

To update later: replace the folder's files with the new version and run
`Install SlideSync.bat` again. It keeps what is already installed.

**Try it right away** with the example: in SlideSync, pick `examples\sample.pptx` (the script
`examples\sample_script.md` is picked up automatically when you choose it) and press
**Create video**.

## 2. Set up the Copilot agent (once)

The agent is built in **Agent Builder** from a prompt plus two **skills**: zip packages with
instructions and Python scripts that run in Copilot's code interpreter. Copilot only plans the
slides with you. A fixed, tested script in the skill builds the deck and the script from the
same plan and checks them with SlideSync's own checker, so they always match.

1. **Put your company template into the skill.** Either:
   - drag your template onto **`copilot\Add company template.bat`**. It checks the template,
     puts it into `copilot\upload\training-video-builder.zip` (a .potx is saved as .pptx) and
     opens a test deck so you can see how slides will look; or
   - open `copilot\upload\training-video-builder.zip` in Explorer and drag your template (as
     .pptx) into its `templates` folder.
2. **Create the agent.** In Microsoft 365 Copilot, go to **Agents & Skills** → **New agent**
   and paste the prompt from [copilot/agent-builder-prompt.md](copilot/agent-builder-prompt.md)
   into the **Message Agent Builder** box.
3. **Add the skills.** On the **Configure** tab, expand **Skills** → **Add** and upload
   `copilot\upload\training-video-builder.zip`, then `copilot\upload\slidesync-check.zip`.
4. **Test it** in the **Try it** pane: ask *"Which templates do you have?"*. The agent should
   name your template. Then select **Create**.

Details, limits and what makes a template work well:
[copilot/README.md](copilot/README.md).

## 3. Create a deck and a script with the agent

1. Open the agent and describe the video: topic, audience, length, and attach source
   material if you have any. Example: *"Create a 5-minute training video on ladder safety
   for warehouse staff."*
2. The agent shows a **slide plan** as a table. Change it until it's right, then approve it.
3. The agent builds and checks both files and offers two downloads: `<topic>.pptx` and
   `<topic>_script.md`. **Download them right away**, because Copilot keeps generated files only
   for the current chat session.
4. Save both files in the same folder.

To change something, ask in the same chat ("make slide 3 shorter", "add a slide about X").
The agent rebuilds both files.

## 4. Make the video

![SlideSync window](docs/screenshot.png)
<sub>Screenshot from a test machine without PowerPoint (hence the red dot). On Windows the
window uses the native look and shows the PowerPoint version it found.</sub>

1. **Setup**: shows whether PowerPoint was found and whether the voice engine is ready. If
   something is missing, a **Download** or **Repair** button appears.
2. **Files**: pick the deck. The script next to it (`<deck>_script.md`) is picked
   automatically. The output folder defaults to `<deck>_video`.
3. **Voice and timing**: choose a voice and press **Listen** to hear it. The default pauses
   work well. You can also choose how the elements appear (Fade, Appear, Wipe or Fly in).
4. **Slides**: shows every slide with its click steps and `[click]` markers. Red rows say
   exactly what doesn't match.
5. **Create video**: SlideSync creates the narration, times the deck and has PowerPoint
   export `video.mp4`. PowerPoint takes about as long as the video itself. Also available:
   **Timed deck only** (to check it in PowerPoint first) and **Audio only**.

The output folder contains:

| File | What it is |
|---|---|
| `video.mp4` | The finished video |
| `timed.pptx` | The deck with timings and narration; also plays as a self-running slideshow |
| `subtitles.srt` | Subtitles |
| `narration.wav`, `audio\` | The narration, as one file and per slide |

Synthesized speech is cached: after you edit one sentence, only that part is generated again.

## Writing decks and scripts without Copilot

Any tool works, as long as the two files follow the format in
[docs/FORMAT.md](docs/FORMAT.md). In short, the script has one section per slide, and
`[click]` marks where the next element appears:

```markdown
# Slide 2: Three things to check
Before you drive, check three things. [click] First, the brakes. [click] Second, the forks.
```

On slide 2 of the deck, the elements are two shapes named `click1_brakes` and `click2_forks`
(Home → Arrange → Selection Pane), or two normal On-Click animations. SlideSync checks that
the counts match before it does anything.

## How the timing works

1. Kokoro speaks each slide's narration and reports **when each word starts**. A `[click]`
   fires at the start of the next word (0.2 s early, adjustable). So the timing is exact,
   even mid-sentence, without cutting the speech into choppy pieces.
2. PowerPoint itself, controlled by SlideSync, changes a copy of the deck. It adds entrance
   animations to the `clickN` shapes, sets every animation to start automatically at its exact
   time, embeds each slide's narration, and sets the slide to advance when the narration
   ends. Effects within one click step keep their relative timing.
3. Audio and animations run on the same slide timeline, so they **cannot drift apart**, even
   in a long video. PowerPoint's own *Create a Video* renders the MP4, so effects look exactly
   like in the slideshow.

## Troubleshooting

| Problem | Fix |
|---|---|
| Installer can't download (company network or proxy) | Ask IT to allow `astral.sh`, `github.com`, `pypi.org`, `download.pytorch.org` and `huggingface.co`, or run the installer once on another network. If you need a proxy, set `HTTPS_PROXY` first. |
| "Windows protected your PC" on a .bat file | Click *More info*, then *Run anyway*. The scripts are plain text; you can read them first. |
| "PowerPoint not found" | Install the PowerPoint desktop app. |
| Video export fails or hangs | Close other PowerPoint windows and try again. Use **Timed deck only** and open `timed.pptx` to see what PowerPoint does. Ticking **Show PowerPoint while exporting** can help. |
| Red rows in the slide list | Ask the agent to "check my files" and upload both, or fix the `[click]` markers by hand: one per click step. |
| A word is mispronounced | Write it the way it's spoken, or use Kokoro's syntax: `[Kokoro](/kˈOkəɹO/)`. |
| Agent problems (no skills, wrong template, ...) | See [copilot/README.md](copilot/README.md#if-something-goes-wrong). |
| Something else | The log at the bottom of the SlideSync window has the details. |

## Command line

The app is a front end for the `slidesync` command. In a terminal in the SlideSync folder:

```powershell
.venv\Scripts\slidesync check deck.pptx deck_script.md
.venv\Scripts\slidesync make  deck.pptx deck_script.md -o out --voice am_michael
.venv\Scripts\slidesync build deck.pptx deck_script.md -o out    # audio + timeline only
.venv\Scripts\slidesync render out --no-video                    # timed.pptx only
```

## Development

| Folder | Contents |
|---|---|
| `slidesync/` | The app: script parser, deck reader, checker, Kokoro, timing, PowerPoint layer, GUI |
| `copilot/` | The Agent Builder prompt, the skill sources (`skills/`) and the packaged skills (`upload/`) |
| `scripts/install.ps1` | The Windows installer behind `Install SlideSync.bat` |
| `examples/` | Sample deck and script |
| `docs/` | Input format and screenshot |
| `tests/` | Tests |

```bash
uv venv --python 3.12 && uv pip install -e ".[dev]"
pytest
python examples/make_sample_deck.py   # regenerates examples/sample.pptx
python copilot/make_skills.py         # rebuilds copilot/upload/*.zip after changing a skill or the checker
```

The PowerPoint layer (`slidesync/powerpoint.py`) is tested against a fake PowerPoint object
model; everything else runs on any OS. A test fails if the skill zips are out of date.
