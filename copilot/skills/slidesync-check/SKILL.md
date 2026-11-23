---
name: slidesync-check
description: Checks a PowerPoint deck and a narration script for the SlideSync video tool and explains what to fix. Use when the user uploads a .pptx and a script (.md or .txt) and asks to check, validate or fix them, or says SlideSync shows red rows or click mismatches.
---

# SlideSync file check

The SlideSync app voices a narration script and fires each slide's click steps at the `[click]` markers. It refuses files that don't match. This skill runs the same check as the app and explains the result.

## Rules the files must follow

- The script has one section per visible slide, starting with a line `# Slide N: <title>`, where N is the slide's position in the deck.
- A slide's click steps are either its shapes named `click1_…`, `click2_…` (shapes with the same number appear together, numbers count up from 1 without gaps) or, if the slide has its own animations, its On-Click animation steps.
- Each section has exactly one `[click]` per click step, placed right before the words that introduce that element.
- The only markers are `[click]` and `[pause N]`. No other headings, bullets or formatting in the script.

## Steps

1. Get both files. If one is missing, ask for it.
2. Find this skill's folder (the folder of this `SKILL.md`; if you don't know its path, search for `check_files.py`). Run the check with the code interpreter:

   ```python
   import subprocess, sys
   r = subprocess.run([sys.executable, "<this skill's folder>/scripts/check_files.py", "<deck.pptx>", "<script.md>"],
                      capture_output=True, text=True)
   print(r.stdout, r.stderr, "exit code", r.returncode)
   ```

3. Report the result in plain words: the per-slide table, then each problem with its fix. Don't repeat slides that are OK one by one.
4. If the user asks you to fix the script: change only the `[click]` markers and section headings, keep the wording, run the check again until it prints `CHECK OK`, and offer the corrected script as a download. To fix the deck (shape names), tell the user what to rename in PowerPoint (Home > Arrange > Selection Pane), or, if the deck was made with the training-video-builder skill in this chat, rebuild both files from the plan instead.
