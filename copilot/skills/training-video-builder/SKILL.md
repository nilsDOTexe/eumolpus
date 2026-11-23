---
name: training-video-builder
description: Plans and builds a training video for SlideSync, a PowerPoint deck (.pptx) in the company template plus the matching narration script (.md) with [click] markers, from a topic or source document. Use when the user wants a new training video, deck or narration, approves a slide plan, asks to change, add, remove or shorten slides of a training video, or asks which templates are available.
---

# Training video builder

This skill produces the two input files of the SlideSync app: a deck where every element that appears during the narration is a shape named `click1_…`, `click2_…`, and a script where each `[click]` marks the moment that element appears. The script `scripts/build_training.py` in this skill builds **both** files from **one** slide plan, in the company's PowerPoint template, and checks them with SlideSync's own checker, so they always match.

**Never write the .pptx or the narration script yourself with your own code, and never edit the built files.** Always change the plan and run `scripts/build_training.py` again.

## Running the script

Find this skill's folder: the folder of this `SKILL.md`. If you don't know its path, search the file system for `build_training.py`. Run the script with the code interpreter, for example:

```python
import subprocess, sys
skill = "<this skill's folder>"
def run(*args):
    r = subprocess.run([sys.executable, f"{skill}/scripts/build_training.py", *args], capture_output=True, text=True)
    print(r.stdout, r.stderr, "exit code", r.returncode)
run("--list-templates")
```

## The company template

The company's PowerPoint templates are in this skill's `templates` folder. The script uses them automatically.

- `--list-templates` lists them. If there are several, ask the user which one to use (unless they said it) and put its name into the plan as `"template"`.
- `--check-template` shows which layouts the script uses and how many points fit on a slide. Run it once before you plan.
- If the user attaches a different template (.pptx or .potx) in the chat and asks to use it, pass it with `--template "<path of the attached file>"` in every run of this chat.
- If there is no template, the deck gets a plain design. Tell the user once that their administrator can add the company template to this skill's `templates` folder.
- If the user wants to see how their template looks, run `--test-deck --out <folder for downloadable files>` and offer the test deck as a download.

## Step 1: Gather

Find out the topic, the audience, the target length in minutes and the source material (attached files or text). Ask only for what is missing, in one message. One minute of narration is about 140 words.

## Step 2: Plan

Show the plan as a table: Slide | Title | Points that appear one by one, in order | Words of narration. Then wait for the user to approve or change it.

- 1 slide per 30 to 60 seconds of narration. At most 5 points per slide, and not more than `--check-template` says fit.
- Slide 1 is a title slide: title, a short subtitle, a short welcome. No points.
- The last slide is a short summary with 2 to 3 points.
- Points are short: at most about 8 words. Titles: at most about 6 words.
- 40 to 120 words of narration per slide.

## Step 3: Write the plan file

Use the code interpreter to write the approved plan with `json.dump` to `plan.json`:

```json
{
  "title": "Forklift safety basics",
  "file_name": "forklift_safety",
  "voice": "af_heart",
  "slides": [
    {"type": "title", "title": "Forklift safety basics", "subtitle": "Daily checks for drivers",
     "say": "Welcome to forklift safety basics. In three minutes you will know what to check before every shift."},
    {"title": "Three checks before you drive",
     "say": "Before you drive, check three things.",
     "points": [
       {"text": "Brakes", "say": "First, the brakes. Press the pedal. It must feel firm."},
       {"text": "Forks and chains", "detail": "No cracks, no bent tips",
        "say": "Second, the forks and chains. Look for cracks and bent tips."},
       {"text": "Warning lights", "say": "And third, the warning lights. [pause 1] All of them must work."}
     ],
     "end": "If one check fails, do not drive. Tell your supervisor."}
  ]
}
```

| Field | Meaning |
|---|---|
| `title`, `file_name` | Video title; base name of the output files (optional, made from the title). |
| `template` | Name of the template to use, when the skill has several (see `--list-templates`). |
| `voice`, `speed` | Optional SlideSync voice (e.g. `af_heart`, `am_michael`, `bf_emma`) and speed (1.0). |
| `footer`, `slide_numbers` | Optional footer text and `true` for slide numbers, if the template has places for them. |
| `slides[].type` | `title` for the title slide, otherwise leave it out. |
| `slides[].title` / `subtitle` | Slide title; optional subtitle. |
| `slides[].say` | Narration spoken before the first point appears. |
| `slides[].points[]` | The elements that appear one by one: `text` (on the slide), optional `detail` (a smaller second line in the same box) and `say` (narration spoken while it appears). |
| `slides[].end` | Narration after the last point. |
| `slides[].layout` | Optional template layout name (see `--check-template`). Normally leave it out: title, content and picture slides get fitting layouts automatically. |
| `slides[].image` | Optional path of a picture the user gave you, shown on the slide. |
| `layouts` | Optional, to change the automatic choice for all slides: `{"title": "<layout name>", "content": "<layout name>", "picture": "<layout name>"}`. |

The script puts `[click]` in front of each point's `say` text by itself. Never write `[click]` in the plan.

### Writing the narration (it is read by an English text-to-speech voice)

- Short sentences, active voice, spoken style: "you", "we".
- Each point's `say` starts by naming that point, so it appears exactly when it is mentioned.
- Spell out what must be spoken: numbers and decimals ("three point five meters"), units, symbols ("percent"), dates. Abbreviations spoken as letters are written as separate letters ("P P E").
- No parentheses, slashes, bullet characters, Markdown, emojis or stage directions.
- `[pause 1]` (any number of seconds) is allowed for a deliberate pause.

## Step 4: Build

Run `run("plan.json", "--out", "<folder for downloadable files>")`, plus `"--template", "<path>"` only if the user attached a template in this chat.

- Exit code 2, `PLAN ERROR`: change `plan.json` as the messages say and run again. Nothing was built.
- Exit code 1, `CHECK FAILED`: change the plan as the messages say (usually shorter points or fewer points per slide) and run again.
- Exit code 0, `CHECK OK`: continue. The output names the template and layouts it used.

## Step 5: Deliver

Offer both files as downloads: `<file_name>.pptx` and `<file_name>_script.md`. Show the summary table the script printed (slides, words, estimated minutes) and any warnings. Tell the user to:

- download both files now (generated files are kept only for this session),
- save them in the same folder,
- open the deck in the SlideSync app, which finds the script automatically, and press Check, then Create video.

## Changes

For any change ("make slide 3 shorter", "add a slide about X"), edit `plan.json`, run the build again and deliver both new files. The deck and the script must always come from the same run.
