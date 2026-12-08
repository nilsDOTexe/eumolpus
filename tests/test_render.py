import subprocess

from slidesync.project import Project
from slidesync.render import RenderOptions, ffmpeg_exe, render, segment_hashes
from slidesync.tts import FakeEngine


def probe(path):
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    return r.stderr


def test_render_example_incrementally(example, tmp_path, chromium):
    p = Project(example)
    out = tmp_path / "out"
    res = render(p, FakeEngine(), out, RenderOptions(height=720))
    assert res.rendered_slides == 5 and res.cached_slides == 0
    info = probe(res.files["video"])
    assert "1280x720" in info and "Audio: aac" in info and "Chapter #0:4" in info
    for kind in ("srt", "vtt", "wav", "thumbnail"):
        assert res.files[kind].stat().st_size > 0

    again = render(p, FakeEngine(), out, RenderOptions(height=720))
    assert again.rendered_slides == 0 and again.cached_slides == 5

    p.save_source(p.source().replace("Thanks for watching, and drive safely.", "Thank you, and drive safely."))
    third = render(p, FakeEngine(), out, RenderOptions(height=720))
    assert third.rendered_slides == 1 and third.cached_slides == 4


def test_segment_hashes_depend_on_the_slide_and_its_transition(example):
    p = Project(example)
    tl = p.narrate(FakeEngine())
    a = segment_hashes(p, tl, 1080, 18)
    p.save_source(p.source().replace("four rules apply", "four simple rules apply"))
    b = segment_hashes(p, p.narrate(FakeEngine()), 1080, 18)
    # Slide 4 starts with a transition from slide 3, so it shows slide 3 for a moment.
    assert [x == y for x, y in zip(a, b)] == [True, True, False, False, True]


def test_runtime_seeks_deterministically(example, chromium):
    from playwright.sync_api import sync_playwright

    from slidesync.page import RUNTIME_DIR, build_page, csp, new_nonce

    p = Project(example)
    tl = p.narrate(FakeEngine())
    nonce = new_nonce()
    page_html = build_page(p.lesson(), tl, "render", nonce)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=0.25)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))

        def route(r):
            path = r.request.url.split("http://lesson.test/", 1)[1]
            if path == "":
                return r.fulfill(body=page_html, content_type="text/html", headers={"Content-Security-Policy": csp(nonce)})
            if path.startswith("_ss/"):
                return r.fulfill(path=str(RUNTIME_DIR / path[4:]))
            return r.abort()

        pg.route("http://lesson.test/**", route)
        pg.goto("http://lesson.test/")
        pg.evaluate("slidesync.ready")
        s2 = tl["slides"][1]
        c1 = s2["cues"][0]["time"]
        before = pg.evaluate("t => slidesync.seek(t)", c1 - 0.1)
        moving = pg.evaluate("t => slidesync.seek(t)", c1 + 0.2)
        settled = pg.evaluate("t => slidesync.seek(t)", c1 + 1.5)
        later = pg.evaluate("t => slidesync.seek(t)", c1 + 1.6)
        assert "|t" not in before and "|t" in moving and settled == later
        # The first card is hidden before its click and fully shown after it.
        op = "t => { slidesync.seek(t); return getComputedStyle(document.querySelector('[data-step=\"1\"]')).opacity }"
        assert float(pg.evaluate(op, c1 - 0.1)) == 0
        assert float(pg.evaluate(op, c1 + 2)) == 1
        assert float(pg.evaluate(op, c1 - 0.1)) == 0  # seeking backwards restores the state
        css = pg.evaluate("slidesync.cssAnimations()")
        assert css and css[0]["name"] == "pulse" and css[0]["duration"] is None
        assert pg.evaluate("slidesync.layoutReport()") == []

        # Transitions: both slides show while slide 4 pushes slide 3 out, then only slide 4.
        s4 = tl["slides"][3]
        visible = "() => [...document.querySelectorAll('[data-ss-slide]')].filter(e => !e.classList.contains('ss-off')).length"
        pg.evaluate("t => slidesync.seek(t)", s4["start"] + s4["transition"]["duration"] / 2)
        assert pg.evaluate(visible) == 2
        assert "translate(" in pg.evaluate("() => document.querySelector('[data-ss-slide=\"3\"]').style.transform")
        pg.evaluate("t => slidesync.seek(t)", s4["start"] + s4["transition"]["duration"] + 0.1)
        assert pg.evaluate(visible) == 1
        assert pg.evaluate("() => document.querySelector('[data-ss-slide=\"3\"]').style.transform") == ""

        # Marks: drawn after their cue, not before.
        m = tl["slides"][2]["marks"][0]
        dash = "() => getComputedStyle(document.querySelector('.ss-marks path')).strokeDashoffset"
        pg.evaluate("t => slidesync.seek(t)", m["start"] - 0.05)
        assert pg.evaluate("() => document.querySelector('.ss-marks g').getAttribute('opacity')") == "0"
        pg.evaluate("t => slidesync.seek(t)", m["start"] + m["in"] + 0.1)
        assert pg.evaluate(dash) in ("0", "0px")
        assert errors == []
        assert pg.evaluate("window.__evil === undefined")
        b.close()
    assert not errors, errors


class _SlowEngine(FakeEngine):
    """Fake voice that takes a while and cancels the render after its first passage."""

    cache_id = "slow-fake"

    def __init__(self, cancel):
        self.cancel, self.calls = cancel, 0

    def synthesize(self, text, voice, speed):
        self.calls += 1
        self.cancel.set()
        return super().synthesize(text, voice, speed)


def test_cancel_stops_during_narration(example, tmp_path):
    import threading

    import pytest

    from slidesync.render import Cancelled

    cancel = threading.Event()
    engine = _SlowEngine(cancel)
    with pytest.raises(Cancelled):
        render(Project(example), engine, tmp_path / "out", RenderOptions(height=720, cancel=cancel))
    assert engine.calls == 1  # stopped before the next passage, not after the whole lesson


def test_cancel_stops_a_running_ffmpeg(tmp_path):
    import threading
    import time

    import pytest

    from slidesync.render import Cancelled, _run

    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    t = time.monotonic()
    with pytest.raises(Cancelled):  # 60 s of video: far longer than the test waits
        _run(["-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30", "-t", "60", "-c:v", "libx264", "-preset", "slow",
              str(tmp_path / "x.mp4")], RenderOptions(cancel=cancel))
    assert time.monotonic() - t < 3


def test_every_output_path_refuses_unknown_effects_and_marks(tmp_path, capsys, monkeypatch):
    """Format audit #5: the timeline falls back to fade/underline only for the live preview; nothing that makes a
    video or a narration accepts the unknown name silently (Studio's render API: test_api_audit)."""
    import pytest
    from conftest import lesson_html
    from slidesync import cli
    from slidesync.render import RenderError
    monkeypatch.setenv("SLIDESYNC_FAKE_TTS", "1")
    for attr, word in (('data-enter="spin"', "unknown effect"), ('data-mark="zigzag"', "unknown mark")):
        f = tmp_path / attr[5:9] / "lesson.html"
        f.parent.mkdir()
        f.write_text(lesson_html(f'<h1 id="t" data-step="1" {attr}>Hi</h1><aside data-narration>Hi [click] there.</aside>'))
        for cmd in ("check", "narrate", "render"):
            assert cli.main([cmd, str(f)]) != 0
            assert word in capsys.readouterr().out
        with pytest.raises(RenderError, match=word):
            render(Project(f.parent), FakeEngine(), tmp_path / "out")
