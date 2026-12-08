"""The lesson library in the data folder.

    <home>/
      lessons/<id>/          one lesson folder each (see project.py), plus .slidesync/meta.json
      lexicon.txt            pronunciations for all lessons
      settings.json          default voice and speed
      slidesync.db           jobs
"""

from __future__ import annotations

import difflib
import io
import json
import re
import secrets
import shutil
import tempfile
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from ..history import History
from ..lesson import LessonError, parse_lesson
from ..narration import NarrationError, parse_narration
from ..project import Project, atomic_write
from ..timeline import Settings
from ..tts import SpeechRate

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
MAX_UNZIPPED = 1_000_000_000
MAX_FILE = 200_000_000  # one file in a zip, as really extracted
MAX_RATIO = 500  # a file bigger than RATIO_FROM that is compressed more than this is a zip bomb
RATIO_FROM = 20_000_000
INCOMING_TTL = 3600  # seconds a staged upload is kept
MAX_FILES = 5000
HTML_NAME = "lesson.html"


class LibraryError(ValueError):
    pass


@dataclass
class UserSettings:
    voice: str = "af_heart"
    speed: float = 1.0


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", re.sub(r"['\u2019]", "", text.lower())).strip("-")
    if len(s) > 48:  # cut between words
        cut = s[:49].rfind("-")
        s = s[:cut] if cut > 0 else s[:48]
    return s.strip("-") or "lesson"


class Blob:
    """One file unpacked from an upload. Kept in memory up to 8 MB, on disk beyond, so a large zip never has to
    fit into memory. Compares equal to its bytes (tests)."""
    SPOOL = 8 << 20

    def __init__(self) -> None:
        self.f = tempfile.SpooledTemporaryFile(max_size=self.SPOOL)
        self.size = 0

    def write(self, chunk: bytes) -> None:
        self.f.write(chunk)
        self.size += len(chunk)

    def chunks(self):
        self.f.seek(0)
        while chunk := self.f.read(1 << 20):
            yield chunk

    def read(self) -> bytes:
        return b"".join(self.chunks())

    def copy_to(self, path: Path) -> None:
        with open(path, "wb") as out:
            for chunk in self.chunks():
                out.write(chunk)

    def same_as(self, path: Path) -> bool:
        if path.stat().st_size != self.size:
            return False
        with open(path, "rb") as f:
            return all(f.read(len(c)) == c for c in self.chunks())

    def __eq__(self, other) -> bool:
        return self.read() == other if isinstance(other, (bytes, bytearray)) else NotImplemented

    def __len__(self) -> int:
        return self.size


@dataclass
class Package:
    """An uploaded lesson: the HTML source and its media files (paths relative to the HTML)."""
    name: str
    source: str
    files: dict  # relative posix path -> Blob


def read_upload(filename: str, data) -> Package:
    """data: the uploaded bytes, or a binary file (Starlette's spooled upload: a large zip stays on disk)."""
    name = Path(filename or "lesson.html").name
    if name.lower().endswith((".html", ".htm")):
        return Package(name, _decode(data if isinstance(data, (bytes, bytearray)) else data.read(), name), {})
    if not name.lower().endswith(".zip"):
        raise LibraryError("Upload an .html file or a .zip with the lesson and its media.")
    try:
        z = zipfile.ZipFile(io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data)
    except zipfile.BadZipFile as e:
        raise LibraryError("The zip file is damaged.") from e
    # Windows tools write "dir\\file": use "/" everywhere
    entries = [(i, i.filename.replace("\\", "/")) for i in z.infolist()]
    infos = [(i, n) for i, n in entries if not i.is_dir() and not n.endswith("/") and not _junk(n)]
    if len(infos) > MAX_FILES or sum(i.file_size for i, _ in infos) > MAX_UNZIPPED:
        raise LibraryError("The zip is too large (at most 5000 files and 1 GB).")
    for i, n in infos:
        if i.file_size > MAX_FILE or (i.file_size > RATIO_FROM and i.file_size > MAX_RATIO * max(i.compress_size, 1)):
            raise LibraryError(f"{n} is too large or looks like a zip bomb.")
    htmls = [(i, n) for i, n in infos if n.lower().endswith((".html", ".htm"))]
    if not htmls:
        raise LibraryError("The zip contains no .html file.")

    def rank(e):
        p = PurePosixPath(e[1])
        return (len(p.parts), p.name.lower() != "lesson.html", p.name.lower() != "index.html", p.name)
    main = sorted(htmls, key=rank)[0]
    root = PurePosixPath(main[1]).parent
    budget = [MAX_UNZIPPED]  # what may still be extracted, counted on the bytes really read
    files = {}
    for i, name in infos:
        p = PurePosixPath(name)
        if i is main[0]:
            continue
        try:
            rel = p.relative_to(root) if str(root) != "." else p
        except ValueError:
            continue  # outside the lesson's folder in the zip
        if any(part in ("..", "") or ":" in part for part in rel.parts) or rel.parts[0] == ".slidesync" or p.is_absolute():
            continue
        files[str(rel)] = _extract(z, i, name, budget)
    html = _extract(z, main[0], main[1], budget).read()
    return Package(PurePosixPath(main[1]).name, _decode(html, main[1]), files)


def _extract(z: zipfile.ZipFile, info: zipfile.ZipInfo, name: str, budget: list) -> Blob:
    """Unpack one entry, counting the bytes that really come out (the sizes in the zip header can lie)."""
    out = Blob()
    try:
        with z.open(info) as f:
            while chunk := f.read(1 << 20):
                out.write(chunk)
                budget[0] -= len(chunk)
                if out.size > MAX_FILE or budget[0] < 0:
                    raise LibraryError(f"{name} is too large (the zip must unpack to less than 1 GB, "
                                       "with files under 200 MB).")
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as e:
        raise LibraryError(f"The zip file is damaged ({name}).") from e
    return out


def _junk(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return any(p.startswith("__MACOSX") or p in (".DS_Store", "Thumbs.db") for p in parts)


def _decode(data: bytes, name: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise LibraryError(f"{name} is not UTF-8 text.") from e


class Library:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.lessons_dir = self.home / "lessons"
        self.lessons_dir.mkdir(parents=True, exist_ok=True)
        self.lexicon_path = self.home / "lexicon.txt"
        self.speech_rate = SpeechRate(self.home / "speech-rate.json")  # how fast Kokoro is on this computer
        self._projects: dict[str, Project] = {}
        for lid in self.ids():
            self.clean_incoming(self.lessons_dir / lid)

    # --- settings ----------------------------------------------------------------------------
    def settings(self) -> UserSettings:
        p = self.home / "settings.json"
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return UserSettings(voice=str(d.get("voice", "af_heart")), speed=float(d.get("speed", 1.0)))
        except (OSError, ValueError, TypeError):
            return UserSettings()

    def save_settings(self, s: UserSettings) -> None:
        atomic_write(self.home / "settings.json", json.dumps(asdict(s), indent=2))
        for p in self._projects.values():
            p.settings = self._project_settings()

    def _project_settings(self) -> Settings:
        s = self.settings()
        return Settings(voice=s.voice, speed=s.speed)

    # --- lessons -----------------------------------------------------------------------------
    def folder(self, lesson_id: str) -> Path:
        if not ID_RE.match(lesson_id or ""):
            raise LibraryError("Unknown lesson.")
        f = self.lessons_dir / lesson_id
        if not (f / HTML_NAME).is_file():
            raise LibraryError("Unknown lesson.")
        return f

    def project(self, lesson_id: str) -> Project:
        folder = self.folder(lesson_id)
        p = self._projects.get(lesson_id)
        if p is None:
            p = Project(folder, HTML_NAME, global_lexicon=self.lexicon_path, settings=self._project_settings(),
                        speech_rate=self.speech_rate)
            self._projects[lesson_id] = p
        return p

    def history(self, lesson_id: str) -> History:
        p = self.project(lesson_id)
        return History(p.state / "history", p.folder)

    def meta(self, lesson_id: str) -> dict:
        p = self.folder(lesson_id) / ".slidesync" / "meta.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"id": lesson_id, "title": lesson_id, "created": 0, "updated": 0, "filename": HTML_NAME}

    def touch(self, lesson_id: str, **fields) -> dict:
        m = self.meta(lesson_id)
        m.update(fields)
        m["updated"] = time.time()
        atomic_write(self.folder(lesson_id) / ".slidesync" / "meta.json", json.dumps(m, indent=2))
        return m

    def ids(self) -> list[str]:
        return sorted(p.name for p in self.lessons_dir.iterdir() if (p / HTML_NAME).is_file())

    def create(self, pkg: Package) -> str:
        lesson = _parse(pkg.source)
        title = lesson.title or (lesson.slides[0].title if lesson.slides else "") or Path(pkg.name).stem
        base = slugify(title)
        lesson_id = base
        while (self.lessons_dir / lesson_id).exists():
            lesson_id = f"{base}-{secrets.token_hex(2)}"
        folder = self.lessons_dir / lesson_id
        tmp = self.lessons_dir / f".{lesson_id}.incoming"
        shutil.rmtree(tmp, ignore_errors=True)
        _write_package(tmp, pkg)
        (tmp / ".package.json").unlink()
        tmp.rename(folder)
        now = time.time()
        atomic_write(folder / ".slidesync" / "meta.json", json.dumps(
            {"id": lesson_id, "title": title, "created": now, "updated": now, "filename": pkg.name}, indent=2))
        History(folder / ".slidesync" / "history").record(pkg.source, f"Imported {pkg.name}", "upload")
        return lesson_id

    def delete(self, lesson_id: str) -> None:
        folder = self.folder(lesson_id)
        self._projects.pop(lesson_id, None)
        trash = self.lessons_dir / f".{lesson_id}.deleted.{secrets.token_hex(3)}"
        folder.rename(trash)
        shutil.rmtree(trash, ignore_errors=True)

    # --- re-upload -----------------------------------------------------------------------------
    def stage_upload(self, lesson_id: str, pkg: Package) -> dict:
        project = self.project(lesson_id)
        _parse(pkg.source)
        token = secrets.token_hex(8)
        self.clean_incoming(project.folder)
        incoming = project.state / "incoming" / token
        _write_package(incoming, pkg)
        return {"token": token, "diff": diff(project.source(), pkg.source, project.folder, pkg.files)}

    def clean_incoming(self, folder: Path) -> None:
        """Staged uploads that were neither applied nor discarded are deleted after an hour."""
        inc = Path(folder) / ".slidesync" / "incoming"
        if not inc.is_dir():
            return
        for d in inc.iterdir():
            try:
                if time.time() - d.stat().st_mtime > INCOMING_TTL:
                    shutil.rmtree(d, ignore_errors=True)
            except OSError:
                pass

    def apply_upload(self, lesson_id: str, token: str, narrate=None) -> None:
        """Put a staged upload in the lesson. `narrate` (called once everything is in place) may raise:
        then the lesson is put back as it was and the error propagates. Replaced media files are
        kept in the history, so Undo brings them back too."""
        if not re.fullmatch(r"[0-9a-f]{16}", token or ""):
            raise LibraryError("Unknown upload.")
        project = self.project(lesson_id)
        incoming = project.state / "incoming" / token
        if not (incoming / HTML_NAME).is_file():
            raise LibraryError("This upload has expired. Upload the file again.")
        hist = self.history(lesson_id)
        with project.lock:
            after = {}
            for f in incoming.rglob("*"):
                rel = f.relative_to(incoming).as_posix()
                if f.is_file() and rel not in (HTML_NAME, ".package.json"):
                    after[rel] = f.read_bytes()
            before = hist.capture(after)
            changed = [r for r in after if before[r] != after[r]]  # identical files need no history
            media = {"before": {r: before[r] for r in changed}, "after": {r: after[r] for r in changed}}
            old_source = project.source()
            source = (incoming / HTML_NAME).read_text(encoding="utf-8")
            meta = json.loads((incoming / ".package.json").read_text(encoding="utf-8"))
            try:
                hist.apply_media(media["after"])
                project.save_source(source)
                if narrate:
                    narrate()
            except BaseException:
                hist.apply_media(media["before"])
                project.save_source(old_source)
                raise
            hist.record(source, f"Uploaded {meta.get('name', HTML_NAME)}", "upload", media)
        shutil.rmtree(project.state / "incoming", ignore_errors=True)
        lesson = parse_lesson(source)
        # the lesson keeps its own file name for exports, whatever the uploaded file was called
        self.touch(lesson_id, title=lesson.title or self.meta(lesson_id).get("title"))

    def discard_upload(self, lesson_id: str, token: str) -> None:
        if re.fullmatch(r"[0-9a-f]{16}", token or ""):
            shutil.rmtree(self.project(lesson_id).state / "incoming" / token, ignore_errors=True)

    # --- export --------------------------------------------------------------------------------
    def export_zip(self, lesson_id: str) -> bytes:
        project = self.project(lesson_id)
        buf = io.BytesIO()
        name = self.meta(lesson_id).get("filename") or HTML_NAME
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(project.folder.rglob("*")):
                rel = f.relative_to(project.folder)
                if not f.is_file() or rel.parts[0] == ".slidesync":
                    continue
                z.write(f, name if rel.as_posix() == HTML_NAME else rel.as_posix())
        return buf.getvalue()


def _parse(source: str):
    try:
        lesson = parse_lesson(source)
    except LessonError as e:
        raise LibraryError(str(e)) from e
    if not lesson.slides:
        raise LibraryError("No slides found. Each slide must be a <section data-slide> element "
                           "(see the format reference).")
    return lesson


def _write_package(folder: Path, pkg: Package) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / HTML_NAME).write_text(pkg.source, encoding="utf-8")
    for rel, data in pkg.files.items():
        if rel == HTML_NAME:
            continue
        p = folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, Blob):
            data.copy_to(p)
        else:
            p.write_bytes(data)
    (folder / ".package.json").write_text(json.dumps({"name": pkg.name}), encoding="utf-8")


def _spoken(lesson, slide) -> str:
    try:
        return parse_narration(lesson.narration_raw(slide)).spoken_text
    except NarrationError:
        return lesson.narration_raw(slide).strip()


def diff(old_source: str, new_source: str, folder: Path, new_files: dict) -> dict:
    """What a re-upload changes: slides added/removed/changed, narration diffs, files."""
    old, new = parse_lesson(old_source), parse_lesson(new_source)
    slides = []
    for i in range(max(len(old.slides), len(new.slides))):
        a = old.slides[i] if i < len(old.slides) else None
        b = new.slides[i] if i < len(new.slides) else None
        if a is None:
            slides.append({"number": i + 1, "change": "added", "title": b.title})
            continue
        if b is None:
            slides.append({"number": i + 1, "change": "removed", "title": a.title})
            continue
        ta, tb = _spoken(old, a), _spoken(new, b)
        na, nb = parse_narration_count(old, a), parse_narration_count(new, b)
        markup_changed = old_source[a.start:a.close] != new_source[b.start:b.close]
        if not markup_changed:
            continue
        lines = list(difflib.ndiff(_sentences(ta), _sentences(tb)))
        changes = [l for l in lines if l[:1] in "+-"]
        slides.append({
            "number": i + 1, "change": "changed", "title": b.title or a.title,
            "narration": changes, "cues": [na, nb] if na != nb else None,
            "visual": _strip_narration(old, a) != _strip_narration(new, b),
        })
    files = []
    for rel, data in sorted(new_files.items()):
        p = folder / rel
        if not p.is_file():
            files.append({"path": rel, "change": "added"})
        elif not (data.same_as(p) if isinstance(data, Blob) else p.read_bytes() == data):
            files.append({"path": rel, "change": "changed"})
    return {"slides": slides, "files": files, "before": len(old.slides), "after": len(new.slides),
            "title": new.title}


def parse_narration_count(lesson, slide) -> int:
    try:
        return len(parse_narration(lesson.narration_raw(slide)).cues)
    except NarrationError:
        return -1


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _strip_narration(lesson, slide) -> str:
    src = lesson.source[slide.start:slide.close]
    if slide.narration:
        a, b = slide.narration[0] - slide.start, slide.narration[1] - slide.start
        src = src[:a] + src[b:]
    return src
