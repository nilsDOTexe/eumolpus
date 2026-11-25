"""Saved versions of lesson.html: undo, redo and restore.

Each version is a full copy of the file (lessons are small). `pos` points at the version that is
currently in lesson.html; undo and redo move it, a new edit drops the versions after it.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from .project import atomic_write

LIMIT = 300


class History:
    def __init__(self, folder: Path):
        self.dir = Path(folder)
        self.index = self.dir / "index.json"

    def _load(self) -> dict:
        try:
            return json.loads(self.index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"next": 1, "pos": -1, "entries": []}

    def _save(self, data: dict) -> None:
        atomic_write(self.index, json.dumps(data, indent=1))

    def entries(self) -> dict:
        d = self._load()
        return {"pos": d["pos"], "entries": d["entries"]}

    def record(self, source: str, label: str, kind: str = "edit") -> dict:
        d = self._load()
        for e in d["entries"][d["pos"] + 1:]:  # an edit after undo drops the redo branch
            (self.dir / e["file"]).unlink(missing_ok=True)
        d["entries"] = d["entries"][: d["pos"] + 1]
        if d["entries"] and kind == "edit" and self.read(d["entries"][-1]["id"]) == source:
            return d["entries"][-1]
        vid = d["next"]
        entry = {"id": vid, "label": label, "kind": kind, "time": time.time(), "file": f"{vid:05}.html"}
        atomic_write(self.dir / entry["file"], source)
        d["entries"].append(entry)
        d["next"] = vid + 1
        while len(d["entries"]) > LIMIT:
            old = d["entries"].pop(0)
            (self.dir / old["file"]).unlink(missing_ok=True)
        d["pos"] = len(d["entries"]) - 1
        self._save(d)
        return entry

    def read(self, vid: int) -> Optional[str]:
        e = next((e for e in self._load()["entries"] if e["id"] == vid), None)
        if e is None:
            return None
        p = self.dir / e["file"]
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def step(self, delta: int) -> Optional[tuple[str, dict]]:
        """Undo (-1) or redo (+1). Returns the source to put back and the entry undone/redone."""
        d = self._load()
        new = d["pos"] + delta
        if not 0 <= new < len(d["entries"]):
            return None
        moved = d["entries"][d["pos"] if delta < 0 else new]
        d["pos"] = new
        self._save(d)
        return self.read(d["entries"][new]["id"]) or "", moved

    def can(self) -> dict:
        d = self._load()
        return {"undo": d["pos"] > 0, "redo": d["pos"] < len(d["entries"]) - 1}
