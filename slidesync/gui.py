"""SlideSync desktop app (tkinter). Start with SlideSync.bat, or: python -m slidesync.gui"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__
from .check import check
from .deck import read_deck
from .environment import VOICES, Status, download, kokoro_status, powerpoint_status
from .script import ScriptError, parse_script
from .timing import Timing

ASSETS = Path(__file__).resolve().parent.parent / "assets"
GREEN, RED, AMBER, GREY = "#16a34a", "#dc2626", "#d97706", "#9ca3af"
QUALITY = {"720p": 720, "1080p (Full HD)": 1080, "2160p (4K)": 2160}
EFFECTS = {"Fade": "fade", "Appear": "appear", "Wipe": "wipe", "Fly in": "fly in"}
PREVIEW_TEXT = "Hello! This is how I will sound in your training videos. [click] Let's get started."


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    return Path(base) / "SlideSync" / "settings.json"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.ppt: Status | None = None
        self.kokoro: Status | None = None
        self.kokoro_loaded = False
        self.settings = self._load_settings()

        root.title("SlideSync - narrated training videos")
        root.minsize(860, 720)
        if self.settings.get("geometry"):
            root.geometry(self.settings["geometry"])
        self._set_icon()
        self._style()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.after(100, self._drain)
        self.refresh_status()
        if self.deck_var.get() and self.script_var.get():
            root.after(300, self.run_check)

    # --- layout --------------------------------------------------------------------

    def _style(self) -> None:
        st = ttk.Style(self.root)
        if sys.platform == "win32" and "vista" in st.theme_names():
            st.theme_use("vista")
        elif "clam" in st.theme_names():
            st.theme_use("clam")
        base = ("Segoe UI", 10) if sys.platform == "win32" else ("DejaVu Sans", 10)
        self.root.option_add("*Font", base)
        st.configure(".", font=base)
        st.configure("Title.TLabel", font=(base[0], 16, "bold"))
        st.configure("Sub.TLabel", foreground="#6b7280")
        st.configure("Bold.TLabel", font=(base[0], 10, "bold"))
        st.configure("Section.TLabelframe.Label", font=(base[0], 10, "bold"))
        st.configure("Accent.TButton", font=(base[0], 10, "bold"), padding=(14, 6))
        st.configure("Treeview", rowheight=24)

    def _build(self) -> None:
        r = self.root
        r.columnconfigure(0, weight=1)
        pad = {"padx": 12, "pady": (0, 8)}

        head = ttk.Frame(r)
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        ttk.Label(head, text="SlideSync", style="Title.TLabel").pack(side="left")
        ttk.Label(head, text="  PowerPoint + narration script  →  timed, narrated video",
                  style="Sub.TLabel").pack(side="left", pady=(6, 0))
        ttk.Label(head, text=f"v{__version__}", style="Sub.TLabel").pack(side="right")

        # 1 Setup
        setup = ttk.LabelFrame(r, text=" 1  Setup ", style="Section.TLabelframe", padding=(10, 6))
        setup.grid(row=1, column=0, sticky="ew", **pad)
        setup.columnconfigure(2, weight=1)
        self.ppt_dot, self.ppt_text = self._status_row(setup, 0, "PowerPoint")
        self.kok_dot, self.kok_text = self._status_row(setup, 1, "Voice engine")
        self.fix_btn = ttk.Button(setup, text="Download", command=self.fix_kokoro)
        ttk.Button(setup, text="Check again", command=self.refresh_status).grid(row=0, column=4, sticky="e")

        # 2 Files
        files = ttk.LabelFrame(r, text=" 2  Files ", style="Section.TLabelframe", padding=(10, 6))
        files.grid(row=2, column=0, sticky="ew", **pad)
        files.columnconfigure(1, weight=1)
        s = self.settings
        self.deck_var = tk.StringVar(value=s.get("deck", ""))
        self.script_var = tk.StringVar(value=s.get("script", ""))
        self.out_var = tk.StringVar(value=s.get("out", ""))
        self._file_row(files, 0, "PowerPoint deck", self.deck_var, self.pick_deck)
        self._file_row(files, 1, "Narration script", self.script_var, self.pick_script,
                       extra=("Edit", lambda: self._open(self.script_var.get())))
        self._file_row(files, 2, "Output folder", self.out_var, self.pick_out,
                       extra=("Open", lambda: self._open(self.out_var.get())))

        # 3 Voice and timing
        opts = ttk.LabelFrame(r, text=" 3  Voice and timing ", style="Section.TLabelframe", padding=(10, 6))
        opts.grid(row=3, column=0, sticky="ew", **pad)
        voice_labels = [f"{k}  –  {v}" for k, v in VOICES.items()]
        self.voice_var = tk.StringVar(value=self._voice_label(s.get("voice", "af_heart")))
        ttk.Label(opts, text="Voice").grid(row=0, column=0, sticky="w")
        cb = ttk.Combobox(opts, textvariable=self.voice_var, values=voice_labels, state="readonly", width=34)
        cb.grid(row=0, column=1, sticky="w", padx=(6, 6))
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_status())
        self.preview_btn = ttk.Button(opts, text="▶ Listen", command=self.preview_voice)
        self.preview_btn.grid(row=0, column=2, sticky="w")
        self.speed_var = tk.DoubleVar(value=s.get("speed", 1.0))
        self._spin(opts, 0, 3, "Speed", self.speed_var, 0.7, 1.4, 0.05)

        self.lead_var = tk.DoubleVar(value=s.get("lead_in", Timing.lead_in))
        self.tail_var = tk.DoubleVar(value=s.get("tail", Timing.tail))
        self.clead_var = tk.DoubleVar(value=s.get("click_lead", Timing.click_lead))
        self._spin(opts, 1, 0, "Pause before narration (s)", self.lead_var, 0, 5, 0.1)
        self._spin(opts, 1, 3, "Pause after narration (s)", self.tail_var, 0, 10, 0.1)
        self._spin(opts, 2, 0, "Animation starts before word (s)", self.clead_var, 0, 2, 0.05)

        self.quality_var = tk.StringVar(value=s.get("quality", "1080p (Full HD)"))
        ttk.Label(opts, text="Video quality").grid(row=2, column=3, sticky="w", padx=(18, 0), pady=(6, 0))
        ttk.Combobox(opts, textvariable=self.quality_var, values=list(QUALITY), state="readonly",
                     width=16).grid(row=2, column=4, sticky="w", padx=6, pady=(6, 0))
        self.effect_var = tk.StringVar(value=s.get("effect", "Fade"))
        ttk.Label(opts, text="Animation for clickN shapes").grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Combobox(opts, textvariable=self.effect_var, values=list(EFFECTS), state="readonly",
                     width=10).grid(row=3, column=1, sticky="e", padx=6, pady=(6, 0))
        self.visible_var = tk.BooleanVar(value=s.get("visible", False))
        ttk.Checkbutton(opts, text="Show PowerPoint while exporting", variable=self.visible_var).grid(
            row=3, column=3, columnspan=2, sticky="w", padx=(18, 0), pady=(6, 0))

        # 4 Check
        chk = ttk.LabelFrame(r, text=" 4  Slides ", style="Section.TLabelframe", padding=(10, 6))
        chk.grid(row=4, column=0, sticky="nsew", **pad)
        r.rowconfigure(4, weight=1)
        chk.columnconfigure(0, weight=1)
        chk.rowconfigure(0, weight=1)
        cols = ("slide", "title", "source", "deck", "script", "words", "status")
        self.tree = ttk.Treeview(chk, columns=cols, show="headings", height=7)
        for c, label, w, anchor in [
            ("slide", "Slide", 50, "center"), ("title", "Title", 220, "w"), ("source", "Clicks from", 110, "w"),
            ("deck", "Clicks in deck", 95, "center"), ("script", "[click] in script", 120, "center"),
            ("words", "Words", 60, "center"), ("status", "Status", 260, "w"),
        ]:
            self.tree.heading(c, text=label)
            self.tree.column(c, width=w, anchor=anchor, stretch=c in ("title", "status"))
        self.tree.tag_configure("ok", foreground=GREEN)
        self.tree.tag_configure("err", foreground=RED)
        self.tree.tag_configure("muted", foreground=GREY)
        sb = ttk.Scrollbar(chk, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.summary = ttk.Label(chk, text="Choose a deck and a narration script.", style="Sub.TLabel")
        self.summary.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

        # Actions
        act = ttk.Frame(r)
        act.grid(row=5, column=0, sticky="ew", padx=12, pady=(0, 6))
        act.columnconfigure(4, weight=1)
        self.btn_check = ttk.Button(act, text="Check", command=self.run_check)
        self.btn_audio = ttk.Button(act, text="Audio only", command=lambda: self.run_make("audio"))
        self.btn_deck = ttk.Button(act, text="Timed deck only", command=lambda: self.run_make("deck"))
        self.btn_video = ttk.Button(act, text="Create video", style="Accent.TButton",
                                    command=lambda: self.run_make("video"))
        for i, b in enumerate((self.btn_check, self.btn_audio, self.btn_deck)):
            b.grid(row=0, column=i, padx=(0, 6))
        self.btn_video.grid(row=0, column=5, sticky="e")
        self.progress = ttk.Progressbar(act, mode="determinate", maximum=100)
        self.progress.grid(row=0, column=4, sticky="ew", padx=12)
        self.status = ttk.Label(r, text="", style="Sub.TLabel")
        self.status.grid(row=6, column=0, sticky="w", padx=12)

        self.logbox = ScrolledText(r, height=7, state="disabled", relief="flat", background="#f6f7f9",
                                   font=("Consolas", 9) if sys.platform == "win32" else ("DejaVu Sans Mono", 9))
        self.logbox.grid(row=7, column=0, sticky="ew", padx=12, pady=(4, 12))

    def _status_row(self, parent, row, label):
        dot = tk.Canvas(parent, width=14, height=14, highlightthickness=0, background=self._bg())
        dot.create_oval(2, 2, 12, 12, fill=GREY, outline="", tags="dot")
        dot.grid(row=row, column=0, padx=(0, 6), pady=3)
        ttk.Label(parent, text=label, style="Bold.TLabel", width=13).grid(row=row, column=1, sticky="w")
        text = ttk.Label(parent, text="checking...")
        text.grid(row=row, column=2, sticky="w")
        return dot, text

    def _file_row(self, parent, row, label, var, pick, extra=None):
        ttk.Label(parent, text=label, width=16).grid(row=row, column=0, sticky="w", pady=2)
        e = ttk.Entry(parent, textvariable=var)
        e.grid(row=row, column=1, sticky="ew", padx=6, pady=2)
        e.bind("<FocusOut>", lambda ev: self.run_check(quiet=True))
        ttk.Button(parent, text="Browse...", command=pick).grid(row=row, column=2, pady=2)
        if extra:
            ttk.Button(parent, text=extra[0], command=extra[1], width=6).grid(row=row, column=3, padx=(6, 0), pady=2)

    def _spin(self, parent, row, col, label, var, lo, hi, step):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w", padx=(18 if col else 0, 0), pady=(6, 0))
        ttk.Spinbox(parent, textvariable=var, from_=lo, to=hi, increment=step, width=6,
                    format="%.2f").grid(row=row, column=col + 1, sticky="w", padx=6, pady=(6, 0))

    def _bg(self) -> str:
        return ttk.Style(self.root).lookup("TLabelframe", "background") or self.root.cget("background")

    def _set_icon(self) -> None:
        try:
            if sys.platform == "win32" and (ASSETS / "slidesync.ico").exists():
                self.root.iconbitmap(str(ASSETS / "slidesync.ico"))
            elif (ASSETS / "slidesync.png").exists():
                self.root.iconphoto(True, tk.PhotoImage(file=str(ASSETS / "slidesync.png")))
        except tk.TclError:
            pass

    # --- thread plumbing ------------------------------------------------------------

    def post(self, fn, *args) -> None:
        self.q.put((fn, args))

    def _drain(self) -> None:
        try:
            while True:
                fn, args = self.q.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(80, self._drain)

    def log(self, msg: str) -> None:
        self.post(self._append_log, str(msg))

    def _append_log(self, msg: str) -> None:
        self.logbox.configure(state="normal")
        self.logbox.insert("end", msg + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def set_progress(self, frac: float, text: str | None = None) -> None:
        def apply():
            self.progress["value"] = max(0, min(100, frac * 100))
            if text is not None:
                self.status.configure(text=text)
        self.post(apply)

    def run_bg(self, what: str, fn, done=None) -> None:
        if self.busy:
            return
        self._set_busy(True, what)

        def worker():
            try:
                result = fn()
                if done:
                    self.post(done, result)
            except Exception as e:  # shown to the user, details in the log
                self.log(traceback.format_exc().rstrip())
                self.post(self._error, what, e)
            finally:
                self.post(self._set_busy, False, None)

        threading.Thread(target=worker, daemon=True).start()

    def _set_busy(self, busy: bool, what: str | None) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for b in (self.btn_check, self.btn_audio, self.btn_deck, self.btn_video, self.preview_btn, self.fix_btn):
            b.configure(state=state)
        if busy:
            self.status.configure(text=f"{what}...")
            self.progress["value"] = 0
        else:
            self._update_buttons()

    def _error(self, what: str, e: Exception) -> None:
        self.status.configure(text=f"{what} failed.")
        messagebox.showerror("SlideSync", f"{what} failed:\n\n{e}")

    # --- status ---------------------------------------------------------------------

    def voice(self) -> str:
        return self.voice_var.get().split()[0]

    def _voice_label(self, key: str) -> str:
        return f"{key}  –  {VOICES.get(key, '')}"

    def refresh_status(self) -> None:
        voice = self.voice()

        def work():
            return powerpoint_status(), kokoro_status(voice)

        def show(res):
            self.ppt, self.kokoro = res
            self._paint(self.ppt_dot, self.ppt_text, self.ppt)
            self._paint(self.kok_dot, self.kok_text, self.kokoro)
            if self.kokoro.action:
                self.fix_btn.configure(text="Download" if self.kokoro.action == "download" else "Repair")
                self.fix_btn.grid(row=1, column=4, sticky="e", pady=3)
            else:
                self.fix_btn.grid_remove()
            if self.kokoro.ok and not self.kokoro_loaded:
                self._warm_up()
            self._update_buttons()

        threading.Thread(target=lambda: self.post(show, work()), daemon=True).start()

    def _paint(self, dot, label, st: Status, color: str | None = None) -> None:
        dot.itemconfigure("dot", fill=color or (GREEN if st.ok else (AMBER if st.action else RED)))
        label.configure(text=st.text + (f"  —  {st.detail}" if st.detail else ""))

    def _warm_up(self) -> None:
        """Load the voice model in the background so the first job starts right away."""
        self._paint(self.kok_dot, self.kok_text, Status(True, "Loading voice model...", ""), AMBER)
        voice = self.voice()

        def work():
            from .tts import shared_runtime

            try:
                rt = shared_runtime()
                rt.pipeline(voice[0])
                rt.voice(voice)
                self.kokoro_loaded = True
                self.post(self._paint, self.kok_dot, self.kok_text, Status(True, "Kokoro voice model ready", ""))
            except Exception as e:
                self.log(traceback.format_exc().rstrip())
                self.post(self._paint, self.kok_dot, self.kok_text, Status(False, "Voice model failed to load", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _update_buttons(self) -> None:
        if self.busy:
            return
        ppt_ok = bool(self.ppt and self.ppt.ok)
        kok_ok = bool(self.kokoro and self.kokoro.ok)
        self.btn_audio.configure(state="normal" if kok_ok else "disabled")
        self.preview_btn.configure(state="normal" if kok_ok else "disabled")
        self.btn_deck.configure(state="normal" if kok_ok and ppt_ok else "disabled")
        self.btn_video.configure(state="normal" if kok_ok and ppt_ok else "disabled")

    def fix_kokoro(self) -> None:
        voice = self.voice()
        self.progress.configure(mode="indeterminate")
        self.progress.start(15)

        def done(_):
            self.refresh_status()

        def work():
            try:
                download(voices=None, log=self.log)  # all English voices are small; fetch them all
            finally:
                self.post(self.progress.stop)
                self.post(self.progress.configure, {"mode": "determinate"})

        self.log(f"Downloading the Kokoro voice model (voice {voice})...")
        self.run_bg("Downloading voice model", work, done)

    # --- files ----------------------------------------------------------------------

    def pick_deck(self) -> None:
        p = filedialog.askopenfilename(title="PowerPoint deck", filetypes=[("PowerPoint", "*.pptx")],
                                       initialdir=self._dir(self.deck_var.get()))
        if not p:
            return
        deck = Path(p)
        self.deck_var.set(str(deck))
        if not self.script_var.get() or not Path(self.script_var.get()).exists():
            for cand in (deck.with_suffix(".md"), deck.with_name(deck.stem + "_script.md"),
                         deck.with_suffix(".txt"), deck.with_name(deck.stem + "_script.txt")):
                if cand.exists():
                    self.script_var.set(str(cand))
                    break
        self.out_var.set(str(deck.with_name(deck.stem + "_video")))
        self.run_check(quiet=True)

    def pick_script(self) -> None:
        p = filedialog.askopenfilename(title="Narration script",
                                       filetypes=[("Narration script", "*.md *.txt"), ("All files", "*.*")],
                                       initialdir=self._dir(self.script_var.get() or self.deck_var.get()))
        if p:
            self.script_var.set(p)
            self.run_check(quiet=True)

    def pick_out(self) -> None:
        p = filedialog.askdirectory(title="Output folder", initialdir=self._dir(self.out_var.get()))
        if p:
            self.out_var.set(p)

    @staticmethod
    def _dir(p: str) -> str:
        return str(Path(p).parent) if p else str(Path.home())

    def _open(self, p: str) -> None:
        if not p or not Path(p).exists():
            messagebox.showinfo("SlideSync", "Nothing there yet.")
            return
        if sys.platform == "win32":
            os.startfile(p)  # noqa: S606 - opens with the user's default app
        else:
            subprocess.Popen(["xdg-open", p])

    # --- check ----------------------------------------------------------------------

    def run_check(self, quiet: bool = False) -> bool:
        deck, script = self.deck_var.get().strip(), self.script_var.get().strip()
        self.tree.delete(*self.tree.get_children())
        if not deck or not script:
            self.summary.configure(text="Choose a deck and a narration script.")
            return False
        try:
            if not Path(deck).exists():
                raise FileNotFoundError(f"Deck not found: {deck}")
            if not Path(script).exists():
                raise FileNotFoundError(f"Script not found: {script}")
            info = read_deck(deck)
            sc = parse_script(Path(script))
        except (ScriptError, FileNotFoundError, OSError, KeyError, ValueError) as e:
            self.summary.configure(text=f"✖  {e}", foreground=RED)
            if not quiet:
                messagebox.showerror("SlideSync", str(e))
            return False
        res = check(sc, info)
        source = {"animations": "animations", "names": "shape names", "none": "—"}
        for s in info:
            ss = sc.slide(s.number)
            words = len(ss.spoken_text.split()) if ss else 0
            if s.hidden:
                vals, tag = (s.number, s.title, "", "", "", "", "hidden – skipped"), "muted"
            else:
                errs = res.slide_errors.get(s.number)
                status = ("✖  " + "; ".join(errs)) if errs else "✔  ok"
                vals = (s.number, (ss.title if ss and ss.title else s.title), source[s.source], s.clicks,
                        ss.clicks if ss else "—", words, status)
                tag = "err" if errs else "ok"
            self.tree.insert("", "end", values=vals, tags=(tag,))
        extra = [e for e in res.errors if e.startswith("Script line")]
        for w in res.warnings:
            self.log(f"note: {w}")
        for e in res.errors:
            self.log(f"problem: {e}")
        total_words = sum(len(s.spoken_text.split()) for s in sc.slides)
        if res.ok:
            mins = total_words / 150
            self.summary.configure(
                text=f"✔  All {sum(not s.hidden for s in info)} slides match.  "
                     f"{total_words} words ≈ {mins:.1f} min of narration.", foreground=GREEN)
        else:
            more = f"  {extra[0]}" if extra else ""
            self.summary.configure(text=f"✖  {len(res.errors)} problem(s) – see the red rows.{more}",
                                   foreground=RED)
        return res.ok

    # --- jobs -----------------------------------------------------------------------

    def _timing(self) -> Timing:
        return Timing(lead_in=float(self.lead_var.get()), tail=float(self.tail_var.get()),
                      click_lead=float(self.clead_var.get()))

    def run_make(self, what: str) -> None:
        if not self.run_check():
            messagebox.showwarning("SlideSync", "Fix the problems shown in the slide list first.")
            return
        deck, script = Path(self.deck_var.get()), Path(self.script_var.get())
        out = Path(self.out_var.get() or deck.with_name(deck.stem + "_video"))
        self.out_var.set(str(out))
        timing, voice, speed = self._timing(), self.voice(), float(self.speed_var.get())
        quality, effect = QUALITY[self.quality_var.get()], EFFECTS[self.effect_var.get()]
        visible = bool(self.visible_var.get())
        self._save_settings()
        audio_share = 1.0 if what == "audio" else (0.5 if what == "video" else 0.8)

        def work():
            from .build import build
            from .tts import KokoroEngine

            self.log(f"── {deck.name}: creating narration with voice {voice}")
            build(deck, script, out, KokoroEngine(voice, speed), timing, log=self.log,
                  progress=lambda d, n: self.set_progress(audio_share * d / max(n, 1),
                                                          f"Creating narration: slide {d} of {n}"))
            if what == "audio":
                return out / "narration.wav"
            from .powerpoint import render

            def prog(d, n):
                label = "Exporting video with PowerPoint" if what == "video" and d > n / 2 else "Timing the slides"
                self.set_progress(audio_share + (1 - audio_share) * d / max(n, 1), label)

            return render(out, height=quality, video=(what == "video"), visible=visible, effect=effect,
                          log=self.log, progress=prog)

        def done(result: Path):
            self.set_progress(1.0, f"Done: {result}")
            names = {"audio": "The narration audio", "deck": "The timed deck", "video": "The video"}
            if messagebox.askyesno("SlideSync", f"{names[what]} is ready:\n{result}\n\nOpen it now?"):
                self._open(str(result))

        self.run_bg({"audio": "Creating audio", "deck": "Creating timed deck", "video": "Creating video"}[what],
                    work, done)

    def preview_voice(self) -> None:
        voice, speed = self.voice(), float(self.speed_var.get())

        def work():
            from .build import write_wav
            from .script import parse_script as ps
            from .timing import narrate_slide
            from .tts import KokoroEngine

            eng = KokoroEngine(voice, speed)
            sa = narrate_slide(ps(f"# Slide 1\n{PREVIEW_TEXT}").slides[0], eng, Timing(lead_in=0.1, tail=0.2))
            path = Path(tempfile.gettempdir()) / f"slidesync_preview_{voice}.wav"
            write_wav(path, sa.audio, sa.sample_rate)
            return path

        def play(path: Path):
            self.status.configure(text=f"Playing {voice}")
            if sys.platform == "win32":
                import winsound

                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                self.log(f"preview written to {path}")

        self.run_bg(f"Preparing voice sample ({voice})", work, play)

    # --- settings -------------------------------------------------------------------

    def _load_settings(self) -> dict:
        try:
            return json.loads(settings_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_settings(self) -> None:
        data = {
            "deck": self.deck_var.get(), "script": self.script_var.get(), "out": self.out_var.get(),
            "voice": self.voice(), "geometry": self.root.geometry(),
            "quality": self.quality_var.get(), "effect": self.effect_var.get(),
            "visible": bool(self.visible_var.get()),
        }
        for key, var in (("speed", self.speed_var), ("lead_in", self.lead_var), ("tail", self.tail_var),
                         ("click_lead", self.clead_var)):
            try:
                data[key] = float(var.get())
            except (tk.TclError, ValueError):
                pass
        try:
            settings_path().parent.mkdir(parents=True, exist_ok=True)
            settings_path().write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _close(self) -> None:
        if self.busy and not messagebox.askyesno("SlideSync", "A job is still running. Quit anyway?"):
            return
        self._save_settings()
        self.root.destroy()


def main() -> int:
    if sys.platform == "win32":
        try:  # crisp text on high-DPI laptop screens
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
