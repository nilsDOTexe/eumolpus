"""Server side of three features: spoken subtitles (render option), the sandboxed preview bridge
(no allow-same-origin, postMessage only) and lexicon keys with "=" (see test_api_audit.py for the file format)."""

import json
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from slidesync.project import Project
from slidesync.render import RenderOptions, RenderResult, render
from slidesync.server.app import PREVIEW_BRIDGE, create_app, with_bridge
from slidesync.tts import FakeEngine

from conftest import ROOT, lesson_html
from test_api import PNG, wait_narrated

FONT = ROOT / "studio" / "src" / "fonts" / "Geist.woff2"
HTML = lesson_html(
    '<h1>Odds</h1><ul><li id="a" data-step="1">Stay</li><li id="b" data-step="2">Switch</li></ul>'
    "<aside data-narration>Staying wins 1/3 [click] of the time, switching 2/3 [click] and x² grows.</aside>",
    head="<style>@font-face { font-family: Geist; src: url(Geist.woff2); } h1 { font-family: Geist; }"
         " li { font-size: 60px; }</style>")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("slidesync.server.app.snapshot", lambda *a, **k: None)

    def fake_snapshots(project, timeline, shots, width=640):
        for _, target in shots:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(PNG)
        return [t for _, t in shots]

    monkeypatch.setattr("slidesync.server.app.snapshots", fake_snapshots)
    with TestClient(create_app(tmp_path / "home", FakeEngine())) as c:
        yield c


def new_lesson(c) -> str:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("lesson.html", HTML)
        z.write(FONT, "Geist.woff2")
    lid = c.post("/api/lessons", files={"file": ("l.zip", buf.getvalue())}).json()["id"]
    wait_narrated(c, lid)
    return lid


# --- spoken subtitles --------------------------------------------------------------------------
def test_render_api_takes_the_subtitle_form(client, monkeypatch):
    seen = []

    def fake_render(project, engine, out, opts):
        seen.append(opts.subtitles)
        out.mkdir(parents=True, exist_ok=True)
        res = RenderResult(duration=1.0)
        for kind, name in (("video", "l.mp4"), ("srt", "l.srt"), ("thumbnail", "l.png")):
            res.files[kind] = out / name
            res.files[kind].write_bytes(PNG)
        return res

    monkeypatch.setattr("slidesync.server.app.render", fake_render)
    lid = new_lesson(client)
    assert client.post(f"/api/lessons/{lid}/render", json={"subtitles": "loud"}).status_code == 400
    assert client.post(f"/api/lessons/{lid}/render", json={"subtitles": ["spoken"]}).status_code == 400
    for n, form in enumerate(("spoken", None), 1):
        job = client.post(f"/api/lessons/{lid}/render", json={"height": 720} | ({"subtitles": form} if form else {}))
        assert job.status_code == 200, job.text
        for _ in range(200):
            if len(client.get(f"/api/lessons/{lid}/renders").json()) == n:
                break
            time.sleep(0.05)
        time.sleep(1.1)  # render ids are per second
    assert seen == ["spoken", "written"]
    assert [r["subtitles"] for r in client.get(f"/api/lessons/{lid}/renders").json()] == ["written", "spoken"]


def test_spoken_subtitles_do_not_render_the_video_again(tmp_path, chromium):
    (tmp_path / "l").mkdir()
    (tmp_path / "l" / "lesson.html").write_text(HTML, encoding="utf-8")
    shutil.copy(FONT, tmp_path / "l" / "Geist.woff2")
    p = Project(tmp_path / "l")
    a = render(p, FakeEngine(), tmp_path / "a", RenderOptions(height=720))
    b = render(p, FakeEngine(), tmp_path / "b", RenderOptions(height=720, subtitles="spoken"))
    assert a.rendered_slides == 1 and b.rendered_slides == 0 and b.cached_slides == 1
    srt_a, srt_b = a.files["srt"].read_text(), b.files["srt"].read_text()
    assert "1/3" in srt_a and "1/3" not in srt_b and "one third" in srt_b and "x squared" in srt_b.replace("\n", " ")
    times = lambda s: [line for line in s.splitlines() if "-->" in line]  # noqa: E731
    assert times(srt_a) == times(srt_b)
    with pytest.raises(Exception):
        render(p, FakeEngine(), tmp_path / "c", RenderOptions(height=720, subtitles="sung"))


def test_cli_render_has_a_subtitles_option(tmp_path, monkeypatch):
    from slidesync import cli

    seen = {}

    def fake_render(project, engine, out, opts):
        seen["subtitles"] = opts.subtitles
        return RenderResult()

    monkeypatch.setattr("slidesync.render.render", fake_render)
    monkeypatch.setenv("SLIDESYNC_FAKE_TTS", "1")
    (tmp_path / "lesson.html").write_text(HTML, encoding="utf-8")
    assert cli.main(["render", str(tmp_path / "lesson.html"), "--subtitles", "spoken", "-o", str(tmp_path / "o")]) == 0
    assert seen == {"subtitles": "spoken"}
    assert cli.main(["render", str(tmp_path / "lesson.html"), "-o", str(tmp_path / "o")]) == 0
    assert seen == {"subtitles": "written"}


# --- sandboxed preview ---------------------------------------------------------------------------
def test_preview_page_carries_the_nonced_bridge(client):
    lid = new_lesson(client)
    r = client.get(f"/lessons/{lid}/view/")
    nonce = r.headers["content-security-policy"].split("'nonce-")[1].split("'")[0]
    page = r.text
    runtime = page.index(f'<script nonce="{nonce}" src="/_ss/runtime.js"></script>')
    bridge = page.index(f'<script nonce="{nonce}">{PREVIEW_BRIDGE}</script>')
    assert bridge > runtime
    assert with_bridge("<p>no runtime</p>", "n").endswith(f'<script nonce="n">{PREVIEW_BRIDGE}</script>')


def test_lesson_fonts_load_from_the_sandboxed_preview_only(client):
    lid = new_lesson(client)
    url = f"/lessons/{lid}/view/Geist.woff2"
    assert client.get(url, headers={"Sec-Fetch-Dest": "font"}).headers.get("access-control-allow-origin") == "*"
    assert "access-control-allow-origin" not in client.get(url, headers={"Sec-Fetch-Dest": "empty"}).headers
    assert "access-control-allow-origin" not in client.get(url).headers


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


HOST = """<!DOCTYPE html><body style="margin:0"><script>
window.got = [];
window.addEventListener('message', (e) => { window.got.push({ origin: e.origin, data: e.data }); });
const f = document.createElement('iframe');
f.sandbox = 'allow-scripts';
f.style = 'width:1920px;height:1080px;border:0;transform:scale(.5);transform-origin:0 0';
f.src = '%s';
f.onload = () => f.contentWindow.postMessage({ slidesync: 1, type: 'init', t: %s, key: null }, '*');
document.body.append(f);
window.post = (m) => f.contentWindow.postMessage({ slidesync: 1, ...m }, '*');
</script></body>"""


def test_preview_bridge_in_a_real_browser(tmp_path, monkeypatch, chromium):
    """The preview works sandboxed without allow-same-origin: ready + reports, seek, highlight, click to select,
    keys passed on, the lesson's font loads, and the browser prints no sandbox warning."""
    import uvicorn
    from playwright.sync_api import sync_playwright

    monkeypatch.setattr("slidesync.server.app.snapshots", lambda project, timeline, shots, width=640: [])
    monkeypatch.setattr("slidesync.server.app.snapshot", lambda *a, **k: None)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(tmp_path / "home", FakeEngine()), host="127.0.0.1", port=port,
                                           log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        with TestClient(create_app(tmp_path / "home", FakeEngine())) as c:  # same library, set up synchronously
            lid = new_lesson(c)
            tl = c.get(f"/api/lessons/{lid}").json()["timeline"]
        last = tl["slides"][0]["start"] + tl["slides"][0]["duration"] - 0.05  # both steps shown
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1000, "height": 600})
            logs: list[str] = []
            page.on("console", lambda m: logs.append(f"{m.type}: {m.text}"))
            page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
            page.goto(base + "/api/status")
            page.set_content(HOST % (f"/lessons/{lid}/view/?v=1", last))
            page.wait_for_function("window.got.some(m => m.data.type === 'ready')", timeout=20_000)
            ready = page.evaluate("window.got.find(m => m.data.type === 'ready')")
            assert ready["origin"] == "null"  # an opaque origin: the lesson can't reach Studio
            assert isinstance(ready["data"]["layout"], list) and isinstance(ready["data"]["css"], list)

            frame = page.frames[1]
            assert frame.evaluate("window.origin") == "null"
            # The lesson's font loaded (fonts load with CORS, and this frame's origin is opaque).
            assert frame.evaluate("document.fonts.ready.then(() => [...document.fonts].map((f) => f.status))") == ["loaded"]
            # The parent can't reach into the frame any more.
            assert page.evaluate("(() => { try { return !!document.querySelector('iframe').contentWindow.document; }"
                                 " catch (e) { return 'blocked'; } })()") == "blocked"

            # Click an element: the frame reports its key.
            key_b = next(e["key"] for e in tl["slides"][0]["elements"] if e.get("id") == "b")
            box = frame.locator("#b").bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.wait_for_function("window.got.some(m => m.data.type === 'select')")
            assert page.evaluate("window.got.find(m => m.data.type === 'select').data.key") == key_b

            # Highlight: the outline shows, and the frame answers with the element's rectangle.
            page.evaluate(f"window.post({{ type: 'highlight', key: {key_b} }})")
            page.wait_for_function("window.got.some(m => m.data.type === 'rect' && m.data.rect)")
            rect = page.evaluate("window.got.find(m => m.data.type === 'rect').data.rect")
            assert rect["w"] > 0 and rect["h"] > 0
            assert frame.evaluate("getComputedStyle(document.querySelector('.ss-outline')).display") != "none"

            # Seek back to the start: the second step is hidden again (the runtime really seeks).
            opacity = "Number(getComputedStyle(document.querySelector('#b')).opacity)"
            assert frame.evaluate(opacity) > 0.9
            page.evaluate("window.post({ type: 'seek', t: 0, key: null, measure: true })")
            page.wait_for_function("window.got.some(m => m.data.type === 'rect' && m.data.rect === null)")
            assert frame.evaluate(opacity) < 0.1

            # Keys pressed in the frame are passed on; Space does not scroll it.
            page.keyboard.press("Space")
            page.wait_for_function("window.got.some(m => m.data.type === 'key' && m.data.key === ' ')")

            # A message from anywhere but the parent at the Studio origin is ignored.
            n = page.evaluate("window.got.length")
            frame.evaluate("window.postMessage({ slidesync: 1, type: 'highlight', key: 0 }, '*')")
            page.wait_for_timeout(300)
            assert page.evaluate("window.got.length") == n
            browser.close()
        assert not [x for x in logs if "sandbox" in x.lower() or x.startswith(("error", "pageerror"))], logs
    finally:
        server.should_exit = True
        t.join(timeout=10)
