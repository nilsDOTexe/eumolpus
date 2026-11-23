# Copilot agent: "Training Video Builder"

A Microsoft 365 Copilot agent, built in **Agent Builder**, that turns a topic or source document
into the two files SlideSync needs: a deck in your company template and a narration script that
always match each other. Everything here works in Agent Builder; you don't need Copilot Studio.

## How it stays reliable

- **Skills with fixed scripts.** The agent has two
  [skills](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/agent-builder-add-skills):
  zip packages with instructions, Python scripts and files, which run in Copilot's code
  interpreter. Copilot only writes the slide plan as data. A script that is the same every time
  builds the deck **and** the script from that one plan and checks them with SlideSync's own
  checker (the same code as the app).
- **Your company template is part of the skill.** You put your .pptx into the skill package.
  The script builds every deck with it: it picks the template's title layout, its title-and-text
  layout and, for slides with a picture, its text-and-picture layout, and uses the template's
  fonts, colors and bullets.
- **No animations from Copilot.** Copilot can't reliably build PowerPoint animations. The deck
  names every element that should appear during the narration `click1_…`, `click2_…`, and
  SlideSync adds the animations on your laptop.

## What's in this folder

| File | What it is for |
|---|---|
| [agent-builder-prompt.md](agent-builder-prompt.md) | Prompt for Agent Builder that creates the agent |
| `upload/training-video-builder.zip` | Skill: plans, builds and checks deck + script. Your template goes in here. |
| `upload/slidesync-check.zip` | Skill: checks a deck and a script you upload and explains the fixes |
| `Add company template.bat` | Puts your template into the skill zip and shows a test deck |
| [agent-instructions.txt](agent-instructions.txt) | The agent's instructions (also inside the prompt) |
| [agent-instructions-no-skills.txt](agent-instructions-no-skills.txt) | Fallback if your tenant has no skills (see the end) |
| `skills/`, `make_skills.py` | Sources of the skills; `make_skills.py` builds the zips |

## Setup (once, about 10 minutes)

### 1. Put your company template into the skill

Use your company's normal PowerPoint template (.pptx or .potx). Either way works:

- **With SlideSync installed:** drag the template onto **`Add company template.bat`**. It
  checks the template, puts it into `upload\training-video-builder.zip` (a .potx is saved as
  .pptx, because skills don't take .potx files) and opens a **test deck** next to your template.
  Look through it: title slide, points, picture, footer. You can drag several templates at once.
- **By hand:** double-click `upload\training-video-builder.zip` in Explorer, open its
  `templates` folder and drag your template into it. It must be a **.pptx**: in PowerPoint,
  save a .potx with *File → Save As → PowerPoint Presentation (.pptx)*.

Limits from Agent Builder: up to 25 MB per file and 50 MB per skill. If your template is
bigger, delete its example slides and use *File → Compress Pictures* in PowerPoint.

### 2. Create the agent

In Microsoft 365 Copilot (app or <https://m365.cloud.microsoft>) go to **Agents & Skills** →
**New agent**. Paste the prompt from [agent-builder-prompt.md](agent-builder-prompt.md)
(everything between the two lines) into the **Message Agent Builder** box and send it.

### 3. Check the Configure tab

- Name: Training Video Builder.
- Instructions: if they differ from [agent-instructions.txt](agent-instructions.txt), replace
  them with that text. Agent Builder sometimes rewrites what you give it.
- Conversation starters: present.
- Skills: if Agent Builder created skills of its own, delete them.

### 4. Add the skills

On the **Configure** tab, expand **Skills** → **Add** and upload
`upload\training-video-builder.zip` (with your template inside). Repeat for
`upload\slidesync-check.zip`. Upload the zip files as they are; don't unpack them. Then review
the skill details Agent Builder shows: the template should be listed among the files.

### 5. Test

In the **Try it** pane, ask: *"Which templates do you have?"* The agent should name your
template. Then: *"Create a 2-minute training video on ladder safety for warehouse staff."* It
should show a plan table, then after your OK run the build and offer two downloads. Open the
.pptx: it should be in your template. Then select **Create**.

**New or changed template later:** repeat step 1, then on the **Configure** tab remove the
`training-video-builder` skill and add the new zip.

### Why not let Agent Builder write the skills?

Agent Builder can create a skill from a description, but then Copilot writes the build script
itself, and it would differ every time you set it up. The uploaded packages contain a script
that is tested against SlideSync and many different templates.

## What makes a template work well

Any normal company template works. The script finds the layouts by their placeholders, not by
their names, so the language of the layout names doesn't matter. It works best if the template
has:

- a **title slide** layout with a title and a subtitle,
- a **title and content** layout with one large text area (the points go there, one per text
  box, in the template's text style),
- optionally a layout with a title, a text area and a **picture** area,
- a 16:9 slide size, which matches the video.

Example slides in the template are removed; only its masters and layouts are used. If the
template has a footer or slide number area, the agent can fill it ("add the footer 'Internal'
and slide numbers"). To force a layout, name it in the template so it contains
`SlideSync title`, `SlideSync content` or `SlideSync picture`
(*View → Slide Master*, right-click the layout → *Rename Layout*), or ask the agent to use a
specific layout.

## Using it

1. Start a chat with the agent. Give the topic, audience, length and source material.
2. The agent shows a **slide plan table**. Change it until it's right, then approve it.
3. The agent builds both files, checks them and offers two downloads:
   `<topic>.pptx` and `<topic>_script.md`. **Download them right away**: Copilot keeps
   generated files only for the current session.
4. Save both in the same folder. In SlideSync, pick the deck: the script is found
   automatically because of the `_script.md` name. Press **Check**, then **Create video**.

To change something later, ask in the same chat ("make slide 3 shorter", "add a slide about
X after slide 4"). The agent edits the plan and rebuilds **both** files.

## If something goes wrong

| Problem | Fix |
|---|---|
| No **Skills** section in Agent Builder | Skills may not be available in your tenant yet, and users can't add them in tenants with Information Barriers. Use the fallback below. |
| The agent writes its own PowerPoint code instead of using the skill | Say "Use the training-video-builder skill." If it keeps happening, check on the Configure tab that both skills are listed and that the instructions match `agent-instructions.txt`. |
| The deck has a plain design | The template is missing from the skill. Ask the agent "Which templates do you have?", then repeat setup steps 1 and 4. |
| "PLAN ERROR" or "CHECK FAILED" in the agent's output | Normal: the agent fixes the plan and runs the script again. If it gives up, ask it to "fix the plan as the messages say and run the build again". |
| Agent says it can't create files or run code | The code interpreter needs a Microsoft 365 Copilot license, or Copilot Chat without metered usage. Ask your IT admin. |
| Wrong layouts | Ask the agent to "check the template" and to use a specific layout, or rename layouts in the template (see above). |
| SlideSync shows red rows | Upload both files to the agent with "Check my files". |
| Text overflows a slide | Ask the agent to shorten the points on that slide, or fix it in PowerPoint. Keep the shape names! |
| You want different animations | In SlideSync, choose Fade, Appear, Wipe or Fly in under "Animation for clickN shapes", or animate the slide yourself in PowerPoint. A slide with its own On-Click animations uses those instead of the names. |

Editing the deck in PowerPoint afterwards is fine. To rename a shape: **Home → Arrange →
Selection Pane**, then double-click the name.

## Fallback: without skills

If your tenant has no skills, create the agent by hand on the **Configure** tab and paste
[agent-instructions-no-skills.txt](agent-instructions-no-skills.txt) as the instructions.
There, Copilot writes the build code itself in every chat. That works, but it is less
consistent, and you attach the template in each chat.
