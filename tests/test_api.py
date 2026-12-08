import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from slidesync.server.app import create_app
from slidesync.tts import FakeEngine

from conftest import EXAMPLE, lesson_html

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Thumbnails need a browser; the API tests don't. Slide pictures are written as tiny fake PNGs.
    monkeypatch.setattr("slidesync.server.app.snapshot", lambda *a, **k: None)

    def fake_snapshots(project, timeline, shots, width=640):
        for _, target in shots:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(PNG)
        return [t for _, t in shots]

    monkeypatch.setattr("slidesync.server.app.snapshots", fake_snapshots)
    app = create_app(tmp_path / "home", FakeEngine())
    with TestClient(app) as c:
        yield c


def wait_narrated(c, lid):
    for _ in range(100):
        st = c.get(f"/api/lessons/{lid}").json()
        if st["timeline"]:
            return st
        time.sleep(0.05)
    raise AssertionError("not narrated")


def example_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in EXAMPLE.rglob("*"):
            if f.is_file() and ".slidesync" not in f.parts:
                z.write(f, "Forklift/" + f.relative_to(EXAMPLE).as_posix())
        z.writestr("__MACOSX/._lesson.html", b"junk")
    return buf.getvalue()


def test_import_edit_undo_and_reupload(client):
    c = client
    assert c.get("/api/status").json()["tts"]["ok"]
    r = c.post("/api/lessons", files={"file": ("forklift.zip", example_zip(), "application/zip")})
    assert r.status_code == 200
    lid = r.json()["id"]
    assert lid == "forklift-safety-basics"
    st = wait_narrated(c, lid)
    assert len(st["timeline"]["slides"]) == 5
    assert not [i for i in st["issues"] if i["level"] == "error"]
    assert c.get("/api/lessons").json()[0]["slides"] == 5

    s2 = st["timeline"]["slides"][1]
    w = next(i for i, x in enumerate(s2["words"]) if x["text"] == "Look")
    r = c.post(f"/api/lessons/{lid}/edit", json={"op": "insertPause", "slide": 1, "word": w, "seconds": 0.8})
    assert r.status_code == 200, r.text
    after = r.json()["timeline"]["slides"][1]
    assert after["duration"] > s2["duration"]
    assert "[pause 0.8] Look" in c.get(f"/api/lessons/{lid}/source").text
    assert r.json()["history"] == {"undo": True, "redo": False}

    r = c.post(f"/api/lessons/{lid}/edit", json={"op": "moveCue", "slide": 1, "cue": 0, "word": 999})
    assert r.status_code == 422

    r = c.post(f"/api/lessons/{lid}/undo")
    assert r.status_code == 200 and "[pause 0.8]" not in c.get(f"/api/lessons/{lid}/source").text
    assert c.post(f"/api/lessons/{lid}/redo").status_code == 200
    assert "[pause 0.8]" in c.get(f"/api/lessons/{lid}/source").text

    hist = c.get(f"/api/lessons/{lid}/history").json()
    assert [e["kind"] for e in hist["entries"]] == ["upload", "edit"]
    assert c.post(f"/api/lessons/{lid}/history/1/restore").status_code == 200
    assert "[pause 0.8]" not in c.get(f"/api/lessons/{lid}/source").text

    new = c.get(f"/api/lessons/{lid}/source").text.replace("Welcome to forklift", "Hello and welcome to forklift")
    r = c.post(f"/api/lessons/{lid}/upload", files={"file": ("lesson.html", new.encode(), "text/html")})
    d = r.json()
    assert d["diff"]["slides"][0]["change"] == "changed"
    assert any(line.startswith("+ Hello") for line in d["diff"]["slides"][0]["narration"])
    assert c.post(f"/api/lessons/{lid}/upload/{d['token']}/apply").status_code == 200
    assert "Hello and welcome" in c.get(f"/api/lessons/{lid}/download").text

    z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/lessons/{lid}/download?zip=1").content))
    assert "lesson.html" in z.namelist() and not any(n.startswith(".slidesync") for n in z.namelist())


def test_preview_page_is_sandboxed(client):
    c = client
    lid = c.post("/api/lessons", files={"file": ("l.html", lesson_html("<h1 id='x'>Hi</h1><aside data-narration>Hello.</aside>",
                                                                        head="<script>evil()</script>").encode())}).json()["id"]
    wait_narrated(c, lid)
    r = c.get(f"/lessons/{lid}/view/")
    csp = r.headers["content-security-policy"]
    assert "script-src 'nonce-" in csp
    assert 'data-ss-slide="0"' in r.text and 'data-ss-el="0"' in r.text
    assert c.get("/_ss/runtime.js").status_code == 200
    assert c.get(f"/lessons/{lid}/view/.slidesync/timeline.json").status_code == 404
    assert c.get(f"/lessons/{lid}/view/%2e%2e/%2e%2e/settings.json").status_code == 404


def test_bad_uploads(client):
    c = client
    assert c.post("/api/lessons", files={"file": ("x.pdf", b"%PDF", "application/pdf")}).status_code == 400
    assert c.post("/api/lessons", files={"file": ("x.html", b"<p>no slides</p>", "text/html")}).status_code == 400
    assert c.post("/api/lessons", files={"file": ("x.zip", b"not a zip", "application/zip")}).status_code == 400
    assert c.get("/api/lessons/does-not-exist").status_code == 404
    assert c.get("/api/lessons/..%2f..%2fetc").status_code == 404


def test_settings_lexicon_and_listen(client):
    c = client
    assert c.put("/api/settings", json={"voice": "bm_george", "speed": 1.1}).json() == {"voice": "bm_george", "speed": 1.1}
    assert c.put("/api/settings", json={"voice": "nobody"}).status_code == 400
    assert c.put("/api/lexicon", json={"entries": {"SQL": "sequel"}}).json() == {"entries": {"SQL": "sequel"}}
    assert c.get("/api/lexicon").json()["entries"] == {"SQL": "sequel"}
    r = c.post("/api/listen", json={"text": "SQL is fun"})
    assert r.status_code == 200 and r.content[:4] == b"RIFF"
    assert len(c.get("/api/voices").json()) == 28


def test_render_job_reports_failure_without_a_browser(client, monkeypatch):
    c = client
    lid = c.post("/api/lessons", files={"file": ("l.html", lesson_html('<p data-step="1">x</p><aside data-narration>Hi.</aside>').encode())}).json()["id"]
    wait_narrated(c, lid)
    r = c.post(f"/api/lessons/{lid}/render", json={"height": 720})
    assert r.status_code == 422  # one data-step but no [click]
    assert c.post(f"/api/lessons/{lid}/render", json={"height": 333}).status_code in (400, 422)


def test_terms_list_acronyms_and_decisions_clear_the_warning(client):
    src = lesson_html("<aside data-narration>Open SAP and check every KPI in the SQL report.</aside>")
    lid = client.post("/api/lessons", files={"file": ("t.html", src.encode(), "text/html")}).json()["id"]
    st = wait_narrated(client, lid)
    warn = next(i for i in st["issues"] if i.get("kind") == "terms")
    assert warn["message"].startswith("3 acronym(s)") and "SAP" in warn["message"]
    terms = {t["text"]: t for t in client.get(f"/api/lessons/{lid}/terms").json()["terms"]}
    assert set(terms) == {"SAP", "KPI", "SQL"} and terms["SQL"]["example"].startswith("Open SAP")
    assert all(t["entry"] is None for t in terms.values())
    # A decision for all lessons (global list) and one for this lesson only.
    client.put("/api/lexicon", json={"entries": {"SAP": "S A P", "KPI": "KPI"}})
    client.put(f"/api/lexicon?lesson={lid}", json={"entries": {"SQL": "sequel"}})
    terms = {t["text"]: t for t in client.get(f"/api/lessons/{lid}/terms").json()["terms"]}
    assert terms["SAP"]["entry"] == {"scope": "all", "value": "S A P"}
    assert terms["SQL"]["entry"] == {"scope": "lesson", "value": "sequel"}
    st = client.get(f"/api/lessons/{lid}").json()
    assert not any(i.get("kind") == "terms" for i in st["issues"])
    assert st["hasFiles"] is False


def wait_for(fn, what="condition"):
    for _ in range(100):
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def test_slide_pictures_follow_visual_changes_only(client):
    c = client
    src = lesson_html("<h1>One</h1><aside data-narration>First slide.</aside>",
                      "<h1>Two</h1><aside data-narration>Second slide.</aside>")
    lid = c.post("/api/lessons", files={"file": ("p.html", src.encode(), "text/html")}).json()["id"]
    wait_narrated(c, lid)
    v1 = wait_for(lambda: c.get(f"/api/lessons/{lid}").json()["slideThumbs"], "slide pictures")
    r = c.get(f"/api/lessons/{lid}/slides/2.png")
    assert r.status_code == 200 and r.content == PNG
    assert c.get(f"/api/lessons/{lid}/slides/3.png").status_code == 404

    # A narration edit keeps the pictures: nothing visual changed.
    r = c.post(f"/api/lessons/{lid}/edit", json={"op": "setNarration", "slide": 0, "text": "The first slide."})
    assert r.status_code == 200 and r.json()["slideThumbs"] == v1
    assert not [j for j in c.get(f"/api/jobs?lesson={lid}").json() if j["kind"] == "thumbs"]

    # A new version with a different slide does make new pictures.
    new = c.get(f"/api/lessons/{lid}/source").text.replace("<h1>Two</h1>", "<h1>Two, changed</h1>")
    d = c.post(f"/api/lessons/{lid}/upload", files={"file": ("p.html", new.encode(), "text/html")}).json()
    assert c.post(f"/api/lessons/{lid}/upload/{d['token']}/apply").status_code == 200
    wait_narrated(c, lid)
    wait_for(lambda: (c.get(f"/api/lessons/{lid}").json()["slideThumbs"] or 0) > v1, "new slide pictures")


def test_visual_key_ignores_narration_and_timing():
    from slidesync.server.app import visual_key

    a = '<section data-slide data-lead-in="1"><h1 data-enter="fade">Hi</h1><aside data-narration>Hello [click] there.</aside></section>'
    b = '<section data-slide data-lead-in="2.5"><h1 data-enter="zoom" data-duration="0.4">Hi</h1><aside data-narration>Hi [pause 1] you.</aside></section>'
    c = '<section data-slide><h1>Hello</h1></section>'
    assert visual_key(a) == visual_key(b)
    assert visual_key(a) != visual_key(c)


def test_an_edit_reports_what_kokoro_speaks_and_narrate_jobs_estimate_time(client):
    c = client
    src = lesson_html("<h1>One</h1><aside data-narration>First slide. [pause] Still the first.</aside>",
                      "<h1>Two</h1><aside data-narration>Second slide.</aside>")
    lid = c.post("/api/lessons", files={"file": ("p.html", src.encode(), "text/html")}).json()["id"]
    wait_narrated(c, lid)
    job = [j for j in c.get(f"/api/jobs?lesson={lid}").json() if j["kind"] == "narrate"][0]
    assert "eta" in job

    events = []
    unsubscribe = c.app.state.bus.subscribe(events.append)
    try:
        r = c.post(f"/api/lessons/{lid}/edit", json={"op": "setNarration", "slide": 1, "text": "The second slide."})
    finally:
        unsubscribe()
    assert r.status_code == 200
    speaking = [e for e in events if e["type"] == "speaking" and e["id"] == lid]
    assert speaking[0]["message"] == "Speaking 1 changed passage" and speaking[0]["slides"] == [2]
    assert speaking[-1]["done"] is True


def test_narration_does_not_wait_behind_a_render(client, monkeypatch):
    import threading

    gate = threading.Event()

    def slow_render(*a, **k):
        gate.wait(10)
        raise RuntimeError("stopped by the test")

    monkeypatch.setattr("slidesync.server.app.render", slow_render)
    c = client
    src = lesson_html("<h1>One</h1><aside data-narration>First slide.</aside>")
    lid = c.post("/api/lessons", files={"file": ("p.html", src.encode(), "text/html")}).json()["id"]
    wait_narrated(c, lid)
    job = c.post(f"/api/lessons/{lid}/render", json={"height": 720}).json()
    try:
        wait_for(lambda: c.get(f"/api/jobs?lesson={lid}").json()[0]["status"] == "running", "render running")
        c.put(f"/api/lexicon?lesson={lid}", json={"entries": {"slide": "slyde"}})
        wait_narrated(c, lid)  # while the render is still running
        assert c.post(f"/api/jobs/{job['id']}/cancel").status_code == 200
        r = [j for j in c.get(f"/api/jobs?lesson={lid}").json() if j["id"] == job["id"]][0]
        assert r["status"] == "running" and r["message"] == "Cancelling…"
    finally:
        gate.set()
