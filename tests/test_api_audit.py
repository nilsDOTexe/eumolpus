"""Regression tests for the Studio audit (server side): failing narration, stale clients, odd input,
media in history, upload clean-up and limits, lexicon escaping, lesson ids."""

import io
import os
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from slidesync.project import read_lexicon, write_lexicon
from slidesync.server import library
from slidesync.server.app import create_app
from slidesync.server.library import LibraryError, read_upload, slugify
from slidesync.tts import FakeEngine

from conftest import lesson_html
from test_api import PNG, wait_narrated

HTML = lesson_html("<h1>One</h1><aside data-narration>First [click] slide.</aside>",
                   "<h1>Two</h1><aside data-narration>Second slide.</aside>")


class Flaky(FakeEngine):
    """Raises for any text with BOOM in it."""

    def synthesize(self, text, voice, speed):
        if "BOOM" in text:
            raise RuntimeError("kokoro exploded")
        return super().synthesize(text, voice, speed)


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    monkeypatch.setattr("slidesync.server.app.snapshot", lambda *a, **k: None)

    def fake_snapshots(project, timeline, shots, width=640):
        for _, target in shots:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(PNG)
        return [t for _, t in shots]

    monkeypatch.setattr("slidesync.server.app.snapshots", fake_snapshots)
    clients = []

    def make(engine=None, home=None):
        app = create_app(home or tmp_path / "home", engine or FakeEngine())
        c = TestClient(app, raise_server_exceptions=False)
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)


def new_lesson(c, html=HTML, name="lesson.html", files=None):
    if files:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(name, html)
            for k, v in files.items():
                z.writestr(k, v)
        name, data = "l.zip", buf.getvalue()
    else:
        data = html.encode()
    lid = c.post("/api/lessons", files={"file": (name, data)}).json()["id"]
    return lid, wait_narrated(c, lid)


def source(c, lid):
    return c.get(f"/api/lessons/{lid}/source").text


# --- S1 ------------------------------------------------------------------------------------------
def test_failed_narration_rolls_back_edit_undo_restore(make_client):
    c = make_client(Flaky())
    lid, st = new_lesson(c)
    U = f"/api/lessons/{lid}"
    before = source(c, lid)
    r = c.post(U + "/edit", json={"op": "setNarration", "slide": 0, "text": "BOOM goes it."})
    assert r.status_code == 422
    assert r.json()["detail"] == "Kokoro could not speak this: kokoro exploded"
    assert source(c, lid) == before
    h = c.get(U + "/history").json()
    assert len(h["entries"]) == 1  # nothing recorded
    st = c.get(U).json()
    assert st["timeline"] and st["narrateError"] is None  # still the good state
    # a later good edit works
    assert c.post(U + "/edit", json={"op": "setNarration", "slide": 0, "text": "Fine."}).status_code == 200
    # a history version that cannot be spoken: undo/restore roll back too
    p = c.app.state.library.project(lid)
    hist = c.app.state.library.history(lid)
    bad = before.replace("First [click] slide.", "BOOM [click] slide.")
    entry = hist.record(bad, "bad", "edit")  # as if an older engine had accepted it
    hist.step(-1)  # pos back on "Fine."
    cur = source(c, lid)
    assert c.post(f"{U}/history/{entry['id']}/restore").status_code == 422
    assert source(c, lid) == cur
    assert hist.pos() == len(hist.entries()["entries"]) - 2
    assert c.post(U + "/redo").status_code == 422
    assert source(c, lid) == cur and hist.pos() == len(hist.entries()["entries"]) - 2


def test_failed_narrate_job_does_not_loop_and_can_be_retried(make_client):
    c = make_client(Flaky())
    lid, _ = new_lesson(c)
    U = f"/api/lessons/{lid}"
    # make the current source unspeakable behind the server's back (e.g. engine change)
    p = c.app.state.library.project(lid)
    p.save_source(source(c, lid).replace("Second slide.", "BOOM slide."))
    for _ in range(100):
        st = c.get(U).json()
        if st["narrateError"]:
            break
        time.sleep(0.05)
    assert st["narrateError"] == "kokoro exploded" and st["timeline"] is None
    n = len(c.get("/api/jobs").json())
    for _ in range(5):
        time.sleep(0.1)
        assert c.get(U).json()["narrateError"] == "kokoro exploded"
    assert len(c.get("/api/jobs").json()) == n  # no new jobs on GET
    r = c.post(U + "/narrate")
    assert r.status_code == 202
    for _ in range(100):  # fails again, error is back, one new job
        st = c.get(U).json()
        if st["narrateError"] and not st["narrating"]:
            break
        time.sleep(0.05)
    assert st["narrateError"] and len(c.get("/api/jobs").json()) == n + 1
    p.save_source(source(c, lid).replace("BOOM", "Fine"))  # other inputs: error no longer applies
    assert c.get(U).json()["narrateError"] is None
    for _ in range(100):
        if c.get(U).json()["timeline"]:
            break
        time.sleep(0.05)
    assert c.get(U).json()["timeline"]


def test_failed_narration_on_upload_apply_rolls_back(make_client):
    c = make_client(Flaky())
    lid, _ = new_lesson(c, files={"media/a.txt": "old"})
    U = f"/api/lessons/{lid}"
    before = source(c, lid)
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("lesson.html", before.replace("Second slide.", "BOOM slide."))
        zf.writestr("media/a.txt", "new")
    tok = c.post(U + "/upload", files={"file": ("x.zip", z.getvalue())}).json()["token"]
    r = c.post(f"{U}/upload/{tok}/apply")
    assert r.status_code == 422 and "Kokoro could not speak this" in r.json()["detail"]
    assert source(c, lid) == before
    assert (c.app.state.library.project(lid).folder / "media" / "a.txt").read_text() == "old"
    assert len(c.get(U + "/history").json()["entries"]) == 1


# --- S2 ------------------------------------------------------------------------------------------
def test_stale_base_is_a_conflict(make_client):
    c = make_client()
    lid, st = new_lesson(c)
    U = f"/api/lessons/{lid}"
    base = st["timeline"]["inputs"]
    ok = c.post(U + "/edit", json={"op": "setNarration", "slide": 1, "text": "Changed.", "base": base})
    assert ok.status_code == 200
    src = source(c, lid)
    r = c.post(U + "/edit", json={"op": "setNarration", "slide": 1, "text": "Stale.", "base": base})
    assert r.status_code == 409
    assert r.json()["detail"] == "The lesson changed in the meantime. Studio reloaded it; please try again."
    assert source(c, lid) == src
    assert c.post(U + "/undo", json={"base": base}).status_code == 409
    new_base = ok.json()["timeline"]["inputs"]
    assert c.post(U + "/undo", json={"base": new_base}).status_code == 200
    assert c.post(U + "/redo", json={"base": base}).status_code == 200  # base == inputs after undo
    assert c.post(U + "/redo", json={"base": "nope"}).status_code == 409
    assert c.post(U + "/undo").status_code == 200  # no body, no base: as before


# --- S3 / S4 -------------------------------------------------------------------------------------
def test_malformed_json_gives_400(make_client):
    c = make_client()
    lid, _ = new_lesson(c)
    U = f"/api/lessons/{lid}"
    J = {"content-type": "application/json"}
    for method, path in [("post", U + "/edit"), ("put", "/api/lexicon"), ("put", "/api/settings"),
                         ("post", "/api/listen"), ("post", U + "/render"), ("post", "/api/storage/clear"),
                         ("post", U + "/undo")]:
        for bad, msg in [(b"{bad", "Invalid JSON"), (b"[1,2]", "Expected a JSON object"), (b"null", "Expected a JSON object")]:
            r = getattr(c, method)(path, content=bad, headers=J)
            assert r.status_code == 400 and r.json()["detail"] == msg, (path, bad, r.status_code)
    assert c.post(U + "/render", json={"height": "abc"}).status_code == 400
    assert c.post(U + "/render", json={"height": [1]}).status_code == 400
    assert c.post("/api/listen", json={"text": "hi", "voice": ["x"]}).status_code == 400
    assert c.post("/api/listen", json={"text": "hi", "lesson": 5}).status_code == 400
    assert c.put("/api/settings", json={"voice": {"a": 1}}).status_code == 400
    assert c.post("/api/storage/clear", json={"what": 5}).status_code == 400
    assert c.post(U + "/edit", json={"op": "setNarration", "slide": "x", "text": 4}).status_code == 422
    assert c.post(U + "/edit", json={"op": "moveCue", "slide": 0, "cue": {}, "word": []}).status_code == 422


def test_nul_in_urls(make_client):
    c = make_client()
    lid, _ = new_lesson(c)
    for url in [f"/lessons/{lid}/view/media%00x", f"/lessons/{lid}/view/%00",
                f"/api/lessons/{lid}/renders/a%00b/x.mp4", f"/api/lessons/{lid}/renders/{'a' * 5000}/x"]:
        assert c.get(url).status_code in (400, 404), url
    assert c.delete(f"/api/lessons/{lid}/renders/a%00b").status_code == 404


# --- S5 ------------------------------------------------------------------------------------------
def upload_zip(c, lid, html, files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("lesson.html", html)
        for k, v in files.items():
            z.writestr(k, v)
    r = c.post(f"/api/lessons/{lid}/upload", files={"file": ("p.zip", buf.getvalue())})
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    r2 = c.post(f"/api/lessons/{lid}/upload/{tok}/apply")
    assert r2.status_code == 200, r2.text
    return r.json()


def test_media_is_part_of_history(make_client):
    c = make_client()
    lid, _ = new_lesson(c, files={"media/a.svg": "A0"})
    U = f"/api/lessons/{lid}"
    media = c.app.state.library.project(lid).folder / "media"
    html = source(c, lid)
    upload_zip(c, lid, html, {"media/a.svg": "A1", "media/new.txt": "N1"})  # v2: changes a, adds new
    assert (media / "a.svg").read_text() == "A1" and (media / "new.txt").exists()
    upload_zip(c, lid, html, {"media/a.svg": "A2"})  # v3
    assert (media / "a.svg").read_text() == "A2"
    assert c.post(U + "/undo").status_code == 200 and (media / "a.svg").read_text() == "A1"
    assert c.post(U + "/undo").status_code == 200
    assert (media / "a.svg").read_text() == "A0" and not (media / "new.txt").exists()
    assert c.post(U + "/redo").status_code == 200
    assert (media / "a.svg").read_text() == "A1" and (media / "new.txt").read_text() == "N1"
    ids = [e["id"] for e in c.get(U + "/history").json()["entries"]]
    # restore the import (v1): media back to the original, and that restore itself can be undone
    assert c.post(f"{U}/history/{ids[0]}/restore").status_code == 200
    assert (media / "a.svg").read_text() == "A0" and not (media / "new.txt").exists()
    assert c.post(U + "/undo").status_code == 200
    assert (media / "a.svg").read_text() == "A1" and (media / "new.txt").read_text() == "N1"
    assert c.post(U + "/redo").status_code == 200 and (media / "a.svg").read_text() == "A0"
    # restore v2 (a new edit dropped v3): back to A1 + new.txt
    assert c.post(f"{U}/history/{ids[1]}/restore").status_code == 200
    assert (media / "a.svg").read_text() == "A1" and (media / "new.txt").read_text() == "N1"
    assert c.post(U + "/undo").status_code == 200 and (media / "a.svg").read_text() == "A0"


# --- S6 / S7 -------------------------------------------------------------------------------------
def test_stale_staged_uploads_are_cleaned(make_client, tmp_path):
    home = tmp_path / "h2"
    c = make_client(home=home)
    lid, _ = new_lesson(c)
    U = f"/api/lessons/{lid}"
    inc = home / "lessons" / lid / ".slidesync" / "incoming"
    toks = [c.post(U + "/upload", files={"file": ("l.html", HTML.encode())}).json()["token"] for _ in range(2)]
    assert len(list(inc.iterdir())) == 2
    old = time.time() - 7200
    os.utime(inc / toks[0], (old, old))
    c.post(U + "/upload", files={"file": ("l.html", HTML.encode())})
    assert not (inc / toks[0]).exists() and len(list(inc.iterdir())) == 2
    os.utime(inc / toks[1], (old, old))
    library.Library(home)  # startup
    assert not (inc / toks[1]).exists()


def test_upload_keeps_file_name(make_client):
    c = make_client()
    lid, _ = new_lesson(c, name="my lesson.html")
    before = c.get(f"/api/lessons/{lid}").json()["meta"]["filename"]
    r = c.post(f"/api/lessons/{lid}/upload", files={"file": ("Copilot output (2).html", HTML.encode())})
    assert c.post(f"/api/lessons/{lid}/upload/{r.json()['token']}/apply").status_code == 200
    assert c.get(f"/api/lessons/{lid}").json()["meta"]["filename"] == before == "my lesson.html"
    assert "my lesson.html" in c.get(f"/api/lessons/{lid}/download").headers["content-disposition"]


# --- S8 / S9 -------------------------------------------------------------------------------------
def make_zip(entries, compression=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


def test_zip_bomb_is_rejected():
    big = make_zip([("lesson.html", HTML), ("media/zeros.bin", bytes(250_000_000))])
    assert len(big) < 1_000_000
    with pytest.raises(LibraryError):
        read_upload("b.zip", big)
    # many files, each under the per-file limit, together over the total (1 GB): stop while reading
    z = make_zip([("lesson.html", HTML)] + [(f"m/{i}.bin", bytes(150_000_000)) for i in range(7)])
    with pytest.raises(LibraryError):
        read_upload("b.zip", z)


def test_zip_header_lying_about_size(monkeypatch):
    monkeypatch.setattr(library, "MAX_FILE", 1000)
    data = bytearray(make_zip([("lesson.html", HTML), ("m.bin", b"x" * 5000)]))
    z = zipfile.ZipFile(io.BytesIO(bytes(data)))
    # patch the declared size in the central directory and local header to 10 bytes
    import struct
    for sig, off in ((b"PK\x01\x02", 24), (b"PK\x03\x04", 22)):
        i = 0
        while (i := bytes(data).find(sig, i)) != -1:
            if sig == b"PK\x03\x04":
                n = struct.unpack_from("<H", data, i + 26)[0]
                name = bytes(data[i + 30:i + 30 + n])
            else:
                n = struct.unpack_from("<H", data, i + 28)[0]
                name = bytes(data[i + 46:i + 46 + n])
            if name == b"m.bin":
                struct.pack_into("<I", data, i + off, 10)
            i += 4
    with pytest.raises(LibraryError):
        read_upload("b.zip", bytes(data))
    assert z


def test_zip_windows_names():
    pkg = read_upload("w.zip", make_zip([("pkg\\lesson.html", HTML), ("pkg\\media\\a.png", b"1"),
                                          ("pkg\\..\\evil.txt", b"x"), ("C:/x.txt", b"x"), ("pkg/D:\\y.txt", b"y")]))
    assert pkg.files == {"media/a.png": b"1"}


# --- S10 / S11 -----------------------------------------------------------------------------------
def test_lexicon_hash_keys_round_trip(tmp_path):
    entries = {"#hash": "hesh", "#": "pound", "\\back": "b", "\\#both": "c", "plain": "p", "a#b": "d"}
    f = tmp_path / "lexicon.txt"
    write_lexicon(f, entries)
    assert read_lexicon(f) == entries
    f.write_text("# a comment\n#old = ignored\nword = x\n", encoding="utf-8")
    assert read_lexicon(f) == {"word": "x"}


def test_lexicon_api_keeps_hash_keys(make_client):
    c = make_client()
    lid, _ = new_lesson(c)
    r = c.put(f"/api/lexicon?lesson={lid}", json={"entries": {"#x": "y"}})
    assert r.status_code == 200
    assert c.get(f"/api/lexicon?lesson={lid}").json()["entries"] == {"#x": "y"}


def test_lexicon_keys_with_equals_round_trip(tmp_path):
    entries = {"E=mc²": "E equals m c squared", "a==b": "a is b", "=": "equals", "#=#": "h", "a\\=b": "y",
               "a\\#": "z", "x\\": "w", "C\\D": "cd", "a\\\\b": "q", "plain": "p"}
    f = tmp_path / "lexicon.txt"
    write_lexicon(f, entries)
    assert read_lexicon(f) == entries
    assert "E\\=mc² = E equals m c squared" in f.read_text(encoding="utf-8")
    # Files written before: a leading backslash escaped "#" or "\\", other backslashes were plain.
    f.write_text("\\#1 = number one\n\\\\x = b\nC\\D = cd\nSQL = sequel\nE\\=mc = e\n", encoding="utf-8")
    assert read_lexicon(f) == {"#1": "number one", "\\x": "b", "C\\D": "cd", "SQL": "sequel", "E=mc": "e"}


def test_lexicon_api_accepts_equals_and_speaks_it(make_client):
    c = make_client()
    lid, _ = new_lesson(c)
    r = c.put(f"/api/lexicon?lesson={lid}", json={"entries": {"E=mc²": "energy formula", "a = b": "x"}})
    assert r.status_code == 200, r.text
    assert c.get(f"/api/lexicon?lesson={lid}").json()["entries"] == {"E=mc²": "energy formula", "a = b": "x"}
    from slidesync.timeline import apply_lexicon

    assert apply_lexicon("So E=mc² holds.", {"E=mc²": "energy formula"})[0] == "So energy formula holds."


def test_slug_cuts_at_word_boundary():
    assert slugify("Euclid's proof that there are infinitely many primes") == "euclids-proof-that-there-are-infinitely-many"
    assert slugify("A" * 60) == "a" * 48
    assert slugify("Short title") == "short-title"
    assert slugify("") == "lesson"
    assert len(slugify("word " * 30)) <= 48 and not slugify("word " * 30).endswith("-")


# --- F (format #5): invalid effect names never reach a video ---------------------------------------
@pytest.mark.parametrize("attr, word", [('data-enter="spin"', "unknown effect"), ('data-mark="zigzag"', "unknown mark")])
def test_render_refuses_unknown_effects_and_marks(make_client, attr, word):
    c = make_client()
    lid, _ = new_lesson(c, lesson_html(f'<h1 id="t" data-step="1" {attr}>Hi</h1>'
                                       '<aside data-narration>Hello [click] there.</aside>'))
    issues = c.get(f"/api/lessons/{lid}").json()["issues"]  # Studio's error count and Check panel
    assert any(i["level"] == "error" and word in i["message"] for i in issues)
    r = c.post(f"/api/lessons/{lid}/render", json={})
    assert r.status_code == 422 and word in r.json()["detail"]
