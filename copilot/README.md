# Copilot agent: "Lesson Writer"

A Microsoft 365 Copilot agent, built in **Agent Builder**, that writes SlideSync lessons: one HTML
file with the slides, their design and the narration. It works from a topic or a document, in
your company's design if you give it one, or from your PowerPoint, which it recreates exactly and
only brings to life. Everything here works in Agent Builder; you don't need Copilot Studio.

## How it makes good videos

- **Directs, not decorates.** The skill carries a director's guide ([DIRECTION.md](../docs/DIRECTION.md):
  pacing in numbers, which motion suits which content, the mistakes that look amateur) and a
  library of 17 directed slide patterns ([patterns](../examples/patterns/lesson.html): title,
  agenda, big number, chart, process, things moving into place, comparison, problem and fix, key
  message, diagram with a camera, change of shape, formula, warning, journey, timeline, quote,
  summary). Together they use every effect, easing, mark, camera move and cue SlideSync has.
- **Storyboard first.** You approve a table with a pattern, what the viewer sees and how it moves,
  and the narration for every slide before it writes the HTML.
- **Reviews its own work.** The skill's script estimates the length without a voice (about ±10 %
  of Kokoro), then flags what makes a video feel slow or busy: dead air, steps that come too
  close or too late, animations still running at the next step, too many kinds of motion, a deck
  of bullet lists, no transitions, nothing to look at. `--storyboard` prints what happens at which
  second with the words spoken at that moment.
- **Looks at the result.** Where Copilot's sandbox has a browser with Playwright, the script takes
  pictures of each slide's key moments and checks the layout (cut-off or tiny text). Where it
  doesn't, it says so and the agent goes on with the check and the review.

## Your PowerPoint, exactly as it is

Give the agent a `.pptx` and the video looks like your deck, pixel for pixel: the skill's converter
writes every slide as HTML with each shape, picture, text box, table and chart at its exact
position, in its colours and fonts, including the slide master (logo, footer, page number). The
speaker notes become the first draft of the narration (in English). The agent then directs the deck:
it proposes which element appears on which click and how it moves, starting from your deck's own
animations, and writes the narration. It changes nothing else. The checker compares every slide's
design with the conversion and refuses a lesson whose design changed (unless you asked for it).

For the best result, attach:

- **The .pptx** (an old .ppt: save it as .pptx first).
- **A PDF export of the deck** (PowerPoint: File → Export → PDF), if you can. The agent puts every
  slide next to PowerPoint's own picture of it and tells you where they differ.
- **Your company fonts** as .ttf or .otf files, if the deck uses fonts that aren't on every computer.
  Without them, the agent tells you which fonts it had to replace. Arial, Calibri, Cambria, Times New
  Roman and Courier New need nothing: SlideSync has fonts with the same widths, so lines break as in
  PowerPoint. For a font in every lesson, put its files in SlideSync's `fonts` folder instead (see the
  main README).

What doesn't come across exactly, and the agent says so when a deck has it: charts are redrawn
from their data (colours, axes and labels match; fine details may differ), EMF/WMF pictures, 3D,
glow and reflection effects, SmartArt without its saved drawing, and newer chart types (waterfall,
treemap, …). Video and audio on slides aren't played.

## How it stays reliable

- **One skill** ([about skills](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/agent-builder-add-skills)):
  a zip with instructions, the guide, the format reference, the patterns, a complete example
  lesson and SlideSync's own checker, review and preview, which run in Copilot's code interpreter.
- **Checked before delivery.** Copilot runs the checker until it prints `CHECK OK`, so the lesson
  that reaches SlideSync is valid: one `[click]` per step, existing ids, no external files.
- **Timing tweaks survive.** When you upload a lesson that you adjusted in SlideSync Studio,
  Copilot edits that file and keeps your moved cues, pauses and durations.

## What's in this folder

| File | What it is for |
|---|---|
| [agent-builder-prompt.md](agent-builder-prompt.md) | Prompt for Agent Builder that creates the agent |
| `upload/slidesync-lesson.zip` | The skill to upload |
| [agent-instructions.txt](agent-instructions.txt) | The agent's instructions (also inside the prompt) |
| `skills/`, `make_skills.py` | Sources of the skill; `make_skills.py` builds the zip (it adds the checker, review and preview from `slidesync/`, `docs/FORMAT.md`, `docs/DIRECTION.md`, the patterns and the example) and refuses files Agent Builder wouldn't take |

## Setup (once, about 5 minutes)

1. In Microsoft 365 Copilot (app or <https://m365.cloud.microsoft>) go to **Agents & Skills** →
   **New agent**. Paste the prompt from [agent-builder-prompt.md](agent-builder-prompt.md)
   (everything between the two lines) into the **Message Agent Builder** box and send it.
2. On the **Configure** tab, check that the instructions match
   [agent-instructions.txt](agent-instructions.txt) and that **Code interpreter** is on.
3. Under **Skills** → **Add**, upload `upload/slidesync-lesson.zip`.
4. In the **Try it** pane, ask: *"Create a 2-minute lesson on washing your hands."* Approve the
   storyboard; you should get a `lesson.zip` or `lesson.html` after a `CHECK OK`. Then select **Create**.

**Updating an existing agent:** upload the new `upload/slidesync-lesson.zip` under **Skills**
(replace the old one) and paste the new [agent-instructions.txt](agent-instructions.txt) into the
instructions on the **Configure** tab.

## Using it

1. Describe the lesson: topic, audience, length, and attach source material. For your company
   look, name your colors and fonts. To turn a finished PowerPoint into a video, attach it (and a
   PDF export and your font files, see above).
2. Approve or change the storyboard: one row per slide with its pattern, what appears and how,
   and the narration in one line.
3. Download the lesson right away (Copilot keeps generated files only for the chat session).
4. In SlideSync Studio, drop it into the library. To replace a lesson, drop the new file on the
   lesson's **Upload** button; Studio shows what changed before it applies it.

To change a lesson after timing it in Studio: download the HTML from Studio (**HTML** button),
attach it in the chat, and say what to change. *"Make it better"* works too: the agent reviews the
lesson and improves its pacing, motion and slide designs.

## If something goes wrong

| Problem | Fix |
|---|---|
| The agent doesn't use the skill | Check the skill is listed under **Skills** on the Configure tab and that the code interpreter is on. Ask: "Use the slidesync-lesson skill." |
| "CHECK FAILED" again and again | Ask the agent to show the checker output and fix the first error only, then check again. |
| Studio shows red errors | Download the HTML, attach it in the chat and say "Check this lesson and fix the errors." |
| External image or font warnings | Ask the agent to draw the picture as inline SVG, or put the file in the zip. |
| "PREVIEW UNAVAILABLE" | Copilot's sandbox has no browser for the pictures this time. Nothing is wrong with the lesson; check the layout in Studio's Check tab instead. |
| The video feels slow or busy | Attach the lesson and say "Make it better", or name the slide: "Slide 4 is too static." |
| A converted slide doesn't look like the deck | Attach a PDF export of the deck and the fonts it uses, and ask the agent to compare again. A font named "NOT AVAILABLE" in its report is the usual cause. |
| "DESIGN CHANGED" | Something other than animations and narration was edited. Ask the agent to convert the deck again and re-apply its plan. If you asked for that change, tell it to accept the design. |
