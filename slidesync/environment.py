"""Detect PowerPoint and manage the Kokoro voice model.

    python -m slidesync.environment             # show status
    python -m slidesync.environment --download  # download model + all English voices
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from dataclasses import dataclass

REPO = "hexgrad/Kokoro-82M"
MODEL_FILES = ["config.json", "kokoro-v1_0.pth"]
SPACY_MODEL = "en_core_web_sm"
SPACY_URL = (
    "https://github.com/explosion/spacy-models/releases/download/"
    "en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
)

# English Kokoro voices, best-rated first (grades from the model card's VOICES.md).
VOICES = {
    "af_heart": "American female (best)",
    "af_bella": "American female (very good)",
    "af_nicole": "American female, soft",
    "af_aoede": "American female",
    "af_kore": "American female",
    "af_sarah": "American female",
    "af_nova": "American female",
    "af_sky": "American female",
    "af_alloy": "American female",
    "af_jessica": "American female",
    "af_river": "American female",
    "am_fenrir": "American male",
    "am_michael": "American male",
    "am_puck": "American male",
    "am_echo": "American male",
    "am_eric": "American male",
    "am_liam": "American male",
    "am_onyx": "American male",
    "am_adam": "American male",
    "am_santa": "American male",
    "bf_emma": "British female",
    "bf_isabella": "British female",
    "bf_alice": "British female",
    "bf_lily": "British female",
    "bm_george": "British male",
    "bm_fable": "British male",
    "bm_lewis": "British male",
    "bm_daniel": "British male",
}


@dataclass
class Status:
    ok: bool
    text: str
    detail: str = ""
    action: str = ""  # what a fix button should do: "download", "repair" or ""


# --- PowerPoint -----------------------------------------------------------------------

OFFICE_NAMES = {"16": "2016 or later / Microsoft 365", "15": "2013", "14": "2010"}


def powerpoint_status() -> Status:
    if sys.platform != "win32":
        return Status(False, "Not available on this computer",
                      "Video export needs PowerPoint on Windows. Audio and subtitles still work.")
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        return Status(False, "Windows connector missing", "Run install.bat again (pywin32 is missing).")
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CurVer") as k:
            prog_id = winreg.QueryValue(k, None)  # e.g. "PowerPoint.Application.16"
    except OSError:
        return Status(False, "PowerPoint not found",
                      "Install the Microsoft PowerPoint desktop app (the web version cannot export videos).")
    ver = prog_id.rsplit(".", 1)[-1]
    if not ver.isdigit() or int(ver) < 14:
        return Status(False, f"PowerPoint {ver} is too old", "Video export needs PowerPoint 2010 or later.")
    path = ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\powerpnt.exe") as k:
            path = winreg.QueryValue(k, None)
    except OSError:
        pass
    return Status(True, f"PowerPoint {OFFICE_NAMES.get(ver, ver)} found", path)


# --- Kokoro ---------------------------------------------------------------------------

def _cached(filename: str) -> str | None:
    from huggingface_hub import try_to_load_from_cache

    p = try_to_load_from_cache(REPO, filename)
    return p if isinstance(p, str) else None


def model_file(filename: str) -> str:
    """Local path of a model file; downloads it only if it is not cached yet."""
    p = _cached(filename)
    if p:
        return p
    from huggingface_hub import hf_hub_download

    return hf_hub_download(REPO, filename)


def kokoro_status(voice: str = "af_heart") -> Status:
    missing = [m for m in ("kokoro", "torch", "huggingface_hub", "spacy") if importlib.util.find_spec(m) is None]
    if missing:
        return Status(False, "Voice engine not installed", f"Missing: {', '.join(missing)}. Run install.bat.")
    if importlib.util.find_spec(SPACY_MODEL) is None:
        return Status(False, "Language data missing", "One-time download of about 13 MB.", "repair")
    need = MODEL_FILES + [f"voices/{voice}.pt"]
    absent = [f for f in need if not _cached(f)]
    if absent:
        size = "about 330 MB" if "kokoro-v1_0.pth" in absent else "under 1 MB"
        return Status(False, "Voice model not downloaded", f"One-time download, {size}.", "download")
    return Status(True, "Kokoro voice model ready", f"voice {voice}")


def download(voices=None, log=print) -> None:
    """Install the spaCy English data if needed and fetch model + voices into the HF cache."""
    if importlib.util.find_spec(SPACY_MODEL) is None:
        log("installing English language data...")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run([_python(), "-m", "pip", "install", SPACY_URL],
                           capture_output=True, text=True, creationflags=flags)
        if r.returncode != 0:
            raise RuntimeError(f"Installing {SPACY_MODEL} failed:\n{r.stdout[-800:]}{r.stderr[-800:]}")
        importlib.invalidate_caches()
    for f in MODEL_FILES + [f"voices/{v}.pt" for v in (voices or VOICES)]:
        if not _cached(f):
            log(f"downloading {f}...")
            model_file(f)
    log("voice model ready")


def _python() -> str:
    # In the GUI we run under pythonw.exe; pip should run with the console python next to it.
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[: -len("pythonw.exe")] + "python.exe"
    return exe


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m slidesync.environment")
    ap.add_argument("--download", action="store_true", help="download the Kokoro model and English voices")
    a = ap.parse_args(argv)
    if a.download:
        download()
    for name, st in (("PowerPoint", powerpoint_status()), ("Kokoro", kokoro_status())):
        print(f"{name:<11} {'OK ' if st.ok else '-- '} {st.text}  {st.detail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
