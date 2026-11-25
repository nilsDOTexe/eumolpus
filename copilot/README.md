# Copilot agent: "Lesson Writer"

A Microsoft 365 Copilot agent, built in **Agent Builder**, that writes SlideSync lessons: one HTML
file with the slides, their design and the narration. It works from a topic, a document or an
existing PowerPoint, in your company's design if you give it one. Everything here works in Agent
Builder; you don't need Copilot Studio.

## How it stays reliable

- **One skill** ([about skills](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/agent-builder-add-skills)):
  a zip with instructions, the format reference, a complete example lesson and SlideSync's own
  checker, which runs in Copilot's code interpreter.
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
| `skills/`, `make_skills.py` | Sources of the skill; `make_skills.py` builds the zip (it adds the checker, `docs/FORMAT.md` and the example) |

## Setup (once, about 5 minutes)

1. In Microsoft 365 Copilot (app or <https://m365.cloud.microsoft>) go to **Agents & Skills** →
   **New agent**. Paste the prompt from [agent-builder-prompt.md](agent-builder-prompt.md)
   (everything between the two lines) into the **Message Agent Builder** box and send it.
2. On the **Configure** tab, check that the instructions match
   [agent-instructions.txt](agent-instructions.txt) and that **Code interpreter** is on.
3. Under **Skills** → **Add**, upload `upload/slidesync-lesson.zip`.
4. In the **Try it** pane, ask: *"Create a 2-minute lesson on washing your hands."* Approve the
   plan; you should get a `lesson.zip` or `lesson.html` after a `CHECK OK`. Then select **Create**.

## Using it

1. Describe the lesson: topic, audience, length, and attach source material. For your company
   look, attach your PowerPoint template or name your colors and fonts.
2. Approve or change the slide plan.
3. Download the lesson right away (Copilot keeps generated files only for the chat session).
4. In SlideSync Studio, drop it into the library. To replace a lesson, drop the new file on the
   lesson's **Upload** button; Studio shows what changed before it applies it.

To change a lesson after timing it in Studio: download the HTML from Studio (**HTML** button),
attach it in the chat, and say what to change.

## If something goes wrong

| Problem | Fix |
|---|---|
| The agent doesn't use the skill | Check the skill is listed under **Skills** on the Configure tab and that the code interpreter is on. Ask: "Use the slidesync-lesson skill." |
| "CHECK FAILED" again and again | Ask the agent to show the checker output and fix the first error only, then check again. |
| Studio shows red errors | Download the HTML, attach it in the chat and say "Check this lesson and fix the errors." |
| External image or font warnings | Ask the agent to draw the picture as inline SVG, or put the file in the zip. |
