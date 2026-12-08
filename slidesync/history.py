"""Saved versions of lesson.html: undo, redo and restore.

Each version is a full copy of the file (lessons are small). `pos` points at the version that is
currently in lesson.html; undo and redo move it, a new edit drops the versions after it.

A version made by an upload or a restore may also have changed media files. The bytes of those
files, before and after the change, are kept in `files/<id>/{before,after}/<path>` so that undo,
redo and restore can put them back. A file that did not exist on one side is listed in
`entry["media"]["absentBefore"]` / `["absentAfter"]`; a version whose files were too big to keep
says `"skipped": true`.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Optional

from .project import atomic_write

LIMIT = 300
MAX_MEDIA = 300_000_000  # bytes kept per version (before + after); beyond that the version cannot undo its files

Media = dict  # relative posix path -> bytes, or None for "no such file"


class History:
    def __init__(self, folder: Path, root: Optional[Path] = None):
        self.dir = Path(folder)
        self.index = self.dir / "index.json"
        self.root = Path(root) if root else self.dir.parent.parent  # the lesson folder (.slidesync/history/..)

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

    def _drop(self, e: dict) -> None:
        (self.dir / e["file"]).unlink(missing_ok=True)
        shutil.rmtree(self.dir / "files" / str(e["id"]), ignore_errors=True)

    def record(self, source: str, label: str, kind: str = "edit", media: Optional[dict] = None) -> dict:
        """`media`: {"before": {path: bytes|None}, "after": {...}} for the files this version changed."""
        d = self._load()
        for e in d["entries"][d["pos"] + 1:]:  # an edit after undo drops the redo branch
            self._drop(e)
        d["entries"] = d["entries"][: d["pos"] + 1]
        if d["entries"] and kind == "edit" and self.read(d["entries"][-1]["id"]) == source:
            return d["entries"][-1]
        vid = d["next"]
        entry = {"id": vid, "label": label, "kind": kind, "time": time.time(), "file": f"{vid:05}.html"}
        atomic_write(self.dir / entry["file"], source)
        if media and (media["before"] or media["after"]):
            entry["media"] = self._store_media(vid, media)
        d["entries"].append(entry)
        d["next"] = vid + 1
        while len(d["entries"]) > LIMIT:
            self._drop(d["entries"].pop(0))
        d["pos"] = len(d["entries"]) - 1
        self._save(d)
        return entry

    def _store_media(self, vid: int, media: dict) -> dict:
        paths = sorted(set(media["before"]) | set(media["after"]))
        if sum(len(b) for side in media.values() for b in side.values() if b) > MAX_MEDIA:
            return {"skipped": True, "paths": paths}
        base = self.dir / "files" / str(vid)
        for side in ("before", "after"):
            for rel, data in media[side].items():
                if data is not None:
                    atomic_write(base / side / _safe(rel), data)
        return {"paths": paths,
                "absentBefore": sorted(r for r, b in media["before"].items() if b is None),
                "absentAfter": sorted(r for r, b in media["after"].items() if b is None)}

    def _entry_media(self, e: dict, side: str) -> Media:
        m = e.get("media")
        if not m or m.get("skipped"):
            return {}
        absent = set(m.get("absent" + side.capitalize(), []))
        out: Media = {}
        for rel in m["paths"]:
            f = self.dir / "files" / str(e["id"]) / side / _safe(rel)
            out[rel] = None if rel in absent else (f.read_bytes() if f.is_file() else None)
        return out

    def media_between(self, a: int, b: int) -> Media:
        """The files to set (path -> bytes, None = delete) to go from history position `a` to `b`."""
        entries = self._load()["entries"]
        out: Media = {}
        if b < a:
            for i in range(a, b, -1):
                out.update(self._entry_media(entries[i], "before"))
        else:
            for i in range(a + 1, b + 1):
                out.update(self._entry_media(entries[i], "after"))
        return out

    def capture(self, paths) -> Media:
        """What these files hold in the lesson folder right now (None = absent)."""
        out: Media = {}
        for rel in paths:
            f = self.root / _safe(rel)
            out[rel] = f.read_bytes() if f.is_file() else None
        return out

    def apply_media(self, files: Media) -> None:
        for rel, data in files.items():
            f = self.root / _safe(rel)
            if data is None:
                f.unlink(missing_ok=True)
            else:
                atomic_write(f, data)

    def read(self, vid: int) -> Optional[str]:
        e = next((e for e in self._load()["entries"] if e["id"] == vid), None)
        if e is None:
            return None
        p = self.dir / e["file"]
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def peek(self, delta: int) -> Optional[tuple[str, dict, Media]]:
        """What undo (-1) or redo (+1) would do, without doing it: the source to put back, the entry
        undone/redone and the media files to set. None when there is nothing to undo/redo."""
        d = self._load()
        new = d["pos"] + delta
        if not 0 <= new < len(d["entries"]):
            return None
        moved = d["entries"][d["pos"] if delta < 0 else new]
        return self.read(d["entries"][new]["id"]) or "", moved, self.media_between(d["pos"], new)

    def step(self, delta: int) -> Optional[tuple[str, dict]]:
        """Undo (-1) or redo (+1): moves `pos`. Returns the source to put back and the entry undone/redone."""
        r = self.peek(delta)
        if r is None:
            return None
        d = self._load()
        d["pos"] += delta
        self._save(d)
        return r[0], r[1]

    def index_of(self, vid: int) -> Optional[int]:
        return next((i for i, e in enumerate(self._load()["entries"]) if e["id"] == vid), None)

    def pos(self) -> int:
        return self._load()["pos"]

    def can(self) -> dict:
        d = self._load()
        return {"undo": d["pos"] > 0, "redo": d["pos"] < len(d["entries"]) - 1}


def _safe(rel: str) -> Path:
    """A relative path that stays inside its folder (history files come from our own records, but be sure)."""
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError(f"unsafe path {rel!r}")
    return p
