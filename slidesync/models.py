"""The Kokoro voice model: where it lives, whether it is there, and downloading it.

In the Docker image the model and all English voices are baked in (HF_HOME=/opt/models) and the
container runs with HF_HUB_OFFLINE=1, so nothing is downloaded at runtime.

    slidesync models            # show status
    slidesync models --download # fetch model + all English voices (the Docker build does this)
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass

REPO = "hexgrad/Kokoro-82M"
MODEL_FILES = ["config.json", "kokoro-v1_0.pth"]
SPACY_MODEL = "en_core_web_sm"
DEFAULT_VOICE = "af_heart"

# English Kokoro voices, best-rated first (grades from the model card's VOICES.md).
VOICES = {
    "af_heart": "Heart · American female",
    "af_bella": "Bella · American female",
    "af_nicole": "Nicole · American female, soft",
    "af_aoede": "Aoede · American female",
    "af_kore": "Kore · American female",
    "af_sarah": "Sarah · American female",
    "af_nova": "Nova · American female",
    "af_sky": "Sky · American female",
    "af_alloy": "Alloy · American female",
    "af_jessica": "Jessica · American female",
    "af_river": "River · American female",
    "am_fenrir": "Fenrir · American male",
    "am_michael": "Michael · American male",
    "am_puck": "Puck · American male",
    "am_echo": "Echo · American male",
    "am_eric": "Eric · American male",
    "am_liam": "Liam · American male",
    "am_onyx": "Onyx · American male",
    "am_adam": "Adam · American male",
    "am_santa": "Santa · American male",
    "bf_emma": "Emma · British female",
    "bf_isabella": "Isabella · British female",
    "bf_alice": "Alice · British female",
    "bf_lily": "Lily · British female",
    "bm_george": "George · British male",
    "bm_fable": "Fable · British male",
    "bm_lewis": "Lewis · British male",
    "bm_daniel": "Daniel · British male",
}


@dataclass
class Status:
    ok: bool
    text: str
    detail: str = ""


def _cached(filename: str):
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


def status() -> Status:
    missing = [m for m in ("kokoro", "torch", "huggingface_hub", "spacy") if importlib.util.find_spec(m) is None]
    if missing:
        return Status(False, "Voice engine not installed", "Missing Python packages: " + ", ".join(missing))
    if importlib.util.find_spec(SPACY_MODEL) is None:
        return Status(False, "Language data missing", f"The spaCy model {SPACY_MODEL} is not installed.")
    absent = [f for f in MODEL_FILES + [f"voices/{v}.pt" for v in VOICES] if not _cached(f)]
    if absent:
        return Status(False, "Voice model incomplete", f"{len(absent)} file(s) missing, e.g. {absent[0]}.")
    return Status(True, "Kokoro ready", f"{len(VOICES)} English voices")


def download(log=print) -> None:
    for f in MODEL_FILES + [f"voices/{v}.pt" for v in VOICES]:
        if not _cached(f):
            log(f"downloading {f}")
            model_file(f)
    log("voice model ready")
