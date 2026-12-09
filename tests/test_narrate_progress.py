import re
import threading
import time

from fastapi.testclient import TestClient

from slidesync.project import Project
from slidesync.server.app import create_app
from slidesync.tts import FakeEngine, SpeechRate

from conftest import lesson_html


def _edit_first_word(p: Project) -> None:
    s = p.source()
    m = re.search(r"data-narration[^>]*>\s*(\w+)", s)
    p.save_source(s[:m.start(1)] + m.group(1) + "x" + s[m.end(1):])


def test_progress_counts_only_the_passages_that_changed(example, tmp_path):
    p = Project.for_file(example / "lesson.html", speech_rate=SpeechRate(tmp_path / "rate.json"))
    first = []
    p.narrate(FakeEngine(), lambda st: first.append((st.passages, st.total, st.message)))
    passages, total, msg = first[0]
    assert passages == total > 1 and msg.startswith("Speaking passage 1 of")

    _edit_first_word(p)
    seen = []
    tl = p.narrate(FakeEngine(), lambda st: seen.append((st.passages, st.slides, st.message, st.done, st.eta)))
    assert tl["synthesized"] == 1
    assert seen[0][:3] == (1, [1], "Speaking 1 changed passage")
    assert seen[1][2] == "Speaking 1 changed passage (slide 1)"
    assert seen[-1][2:4] == ("Narration updated", True)
    # the first run measured Kokoro's speed, so the estimate is there from the start
    assert seen[0][4] is not None and (tmp_path / "rate.json").is_file()


def test_nothing_to_speak_says_so(example, tmp_path):
    p = Project.for_file(example / "lesson.html", speech_rate=SpeechRate(tmp_path / "rate.json"))
    p.narrate(FakeEngine())
    (p.state / "timeline.json").unlink()  # timeline out of date, audio all cached
    seen = []
    p.narrate(FakeEngine(), lambda st: seen.append(st.message))
    assert seen[0] == "Nothing new to speak, updating the timeline"


def test_speech_rate_is_remembered(tmp_path):
    r = SpeechRate(tmp_path / "rate.json")
    assert r.seconds_per_char is None
    r.record(100, 5.0)
    assert SpeechRate(tmp_path / "rate.json").seconds_per_char == 0.05


def test_prepare_is_excluded_from_speech_rate(example, tmp_path):
    class SlowLoadEngine(FakeEngine):
        def __init__(self):
            self.prepared = False

        def prepare(self, voice="af_heart"):
            time.sleep(0.15)
            self.prepared = True

    eng = SlowLoadEngine()
    rate = SpeechRate(tmp_path / "rate.json")
    p = Project.for_file(example / "lesson.html", speech_rate=rate)
    p.narrate(eng)
    assert eng.prepared is True
    # Model load took 0.15s, but FakeEngine synthesis is sub-millisecond per passage.
    assert rate.seconds_per_char is not None and rate.seconds_per_char < 0.001


def test_batch_synthesis_caches_and_reports_progress(example, tmp_path):
    class BatchEngine(FakeEngine):
        def __init__(self):
            self.batch_calls = 0

        def synthesize_batch(self, items, on_done=None, cancel=None):
            self.batch_calls += 1
            out = []
            for i, (text, voice, speed) in enumerate(items):
                syn = self.synthesize(text, voice, speed)
                out.append(syn)
                if on_done:
                    on_done(i, syn)
            return out

    eng = BatchEngine()
    p = Project.for_file(example / "lesson.html", speech_rate=SpeechRate(tmp_path / "rate.json"))
    seen = []
    tl = p.narrate(eng, lambda st: seen.append((st.spoken, st.passages, st.done)))
    assert eng.batch_calls == 1
    assert tl["synthesized"] == seen[0][1] > 1
    assert seen[-1][2] is True


def test_reload_during_inline_edit_keeps_stale_timeline_and_avoids_duplicate_job(tmp_path, monkeypatch):
    monkeypatch.setattr("slidesync.server.app.snapshot", lambda *a, **k: None)
    monkeypatch.setattr("slidesync.server.app.snapshots", lambda *a, **k: [])

    started = threading.Event()
    release = threading.Event()

    class GatedEngine(FakeEngine):
        def synthesize(self, text, voice, speed):
            if "UPDATED" in text:
                started.set()
                release.wait(10)
            return super().synthesize(text, voice, speed)

    app = create_app(tmp_path / "home", GatedEngine())
    src = lesson_html("<h1>One</h1><aside data-narration>Initial line.</aside>")
    with TestClient(app) as c:
        lid = c.post("/api/lessons", files={"file": ("l.html", src.encode(), "text/html")}).json()["id"]
        for _ in range(100):
            if c.get(f"/api/lessons/{lid}").json()["timeline"]:
                break
            time.sleep(0.05)

        jobs_before = len(c.get(f"/api/jobs?lesson={lid}").json())
        result = {}

        def do_edit():
            result["r"] = c.post(f"/api/lessons/{lid}/edit", json={"op": "setNarration", "slide": 0, "text": "UPDATED line."})

        t = threading.Thread(target=do_edit)
        t.start()
        assert started.wait(5), "edit never reached synthesis"

        # Simulate reloading the page mid-narration:
        reloaded = c.get(f"/api/lessons/{lid}").json()
        assert reloaded["timeline"] is None
        assert reloaded["staleTimeline"] is not None
        assert reloaded["narrating"] is not None
        assert reloaded["narrating"]["elapsed"] is not None
        # Must NOT have spawned a duplicate narrate job while inline edit is running:
        assert len(c.get(f"/api/jobs?lesson={lid}").json()) == jobs_before

        release.set()
        t.join(timeout=10)
        assert result["r"].status_code == 200
        after = c.get(f"/api/lessons/{lid}").json()
        assert after["timeline"] is not None
        assert after["staleTimeline"] is None
        assert after["narrating"] is None
