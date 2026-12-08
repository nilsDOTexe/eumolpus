"""The Studio audit fixes in a real browser (S1, S12-S17, the Check panel's Fix button). Needs the built web app
and Chromium; skipped otherwise. Voice: the fake engine, which fails on any text with BOOM in it."""

import socket
import threading
import time

import httpx
import pytest

from slidesync.server.app import STATIC, create_app
from slidesync.tts import FakeEngine

from conftest import EXAMPLE

pytestmark = pytest.mark.skipif(not (STATIC / "index.html").is_file(), reason="Studio is not built (cd studio && npm run build)")


class Flaky(FakeEngine):
    def synthesize(self, text, voice, speed):
        if "BOOM" in text:
            raise RuntimeError("kokoro exploded")
        return super().synthesize(text, voice, speed)


@pytest.fixture
def studio(tmp_path, chromium):
    import uvicorn
    from playwright.sync_api import sync_playwright

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    home = tmp_path / "home"
    server = uvicorn.Server(uvicorn.Config(create_app(home, Flaky()), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    api = httpx.Client(base_url=base, timeout=60)
    pw = sync_playwright().start()
    browser = pw.chromium.launch()

    def open_lesson(html: str, name="lesson.html"):
        lid = api.post("/api/lessons", files={"file": (name, html.encode())}).json()["id"]
        for _ in range(300):
            if api.get(f"/api/lessons/{lid}").json().get("timeline"):
                break
            time.sleep(0.1)
        pg = browser.new_page(viewport={"width": 1440, "height": 900})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.console_problems = []
        pg.on("console", lambda m: pg.console_problems.append(m.text) if m.type in ("error", "warning") else None)
        pg.goto(f"{base}/lesson/{lid}")
        pg.wait_for_selector(".tl-anim, .tl-slide", timeout=30000)
        return lid, pg

    yield api, home, open_lesson
    browser.close()
    pw.stop()
    server.should_exit = True
    t.join(timeout=10)


SMALL = ('<!DOCTYPE html><html><head><title>Audit</title></head><body><section data-slide><h2 id="h">Hello</h2>'
         '<p id="p" data-step="1">One</p><aside data-narration>Hello there. [click] One more thing.</aside></section>'
         '</body></html>')


def test_failed_narration_shows_the_error_and_retry_recovers(studio):  # S1
    api, home, open_lesson = studio
    lid, pg = open_lesson(SMALL)
    f = home / "lessons" / lid / "lesson.html"
    f.write_text(f.read_text().replace("Hello there.", "BOOM there."))  # an outside change the voice can't speak
    pg.reload()
    pg.wait_for_selector("text=Narration failed", timeout=30000)
    assert pg.locator("text=Retry").count() > 0
    f.write_text(f.read_text().replace("BOOM there.", "Hello there."))
    pg.locator("text=Retry").first.click()
    pg.wait_for_function("() => !document.body.innerText.includes('Narration failed')", timeout=30000)
    assert not pg.errors


def test_layout_at_1440x900(studio):  # S12-S16
    api, home, open_lesson = studio
    lid, pg = open_lesson((EXAMPLE / "lesson.html").read_text())
    inview = "el => { const r = el.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth; }"
    pg.locator(".tl-anim").first.click()
    apply = pg.get_by_role("button", name="Apply").first
    apply.wait_for()
    assert apply.evaluate(inview)  # S12
    clipped = pg.evaluate("""() => Array.from(document.querySelectorAll('header *, .topbar *')).filter(e => e.scrollWidth > e.clientWidth + 1
        && getComputedStyle(e).overflow !== 'visible' && getComputedStyle(e).textOverflow !== 'ellipsis').length""")
    assert clipped == 0  # S13: anything cut off ends in an ellipsis
    for _ in range(4):
        pg.locator("[aria-label='Zoom in'], [title='Zoom in']").first.click()
        time.sleep(0.15)
    assert pg.evaluate("""() => { const h = document.querySelector('.tl-playhead'); let sc = h && h.parentElement;
        while (sc && sc.scrollWidth <= sc.clientWidth + 1) sc = sc.parentElement; if (!sc || !h) return false;
        const a = sc.getBoundingClientRect(), r = h.getBoundingClientRect(); return r.left >= a.left && r.left <= a.right; }""")  # S14
    pg.get_by_text("Fit", exact=True).click()
    time.sleep(0.5)
    overlaps = pg.evaluate("""() => { const ls = Array.from(document.querySelectorAll('.tl-anim-label')).map(e => e.getBoundingClientRect())
        .filter(r => r.width > 0); let n = 0; for (let i = 0; i < ls.length; i++) for (let j = i + 1; j < ls.length; j++) {
        const a = ls[i], b = ls[j]; if (Math.abs(a.top - b.top) < 3 && Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5) n++; } return n; }""")
    assert overlaps == 0  # S15
    pg.get_by_role("button", name="Words").first.click()
    pg.wait_for_function("() => !document.body.innerText.includes('Looking for acronyms')", timeout=30000)
    pg.get_by_role("button", name="Edit").first.click()
    pg.get_by_role("button", name="Words").first.click()
    assert "Looking for acronyms" not in pg.inner_text("body")  # S16: the second open comes from the cache
    assert not pg.errors


def test_preview_is_sandboxed_without_console_warnings(studio):  # S17
    api, home, open_lesson = studio
    lid, pg = open_lesson(SMALL)
    time.sleep(1.5)
    assert pg.locator("iframe").first.get_attribute("sandbox") == "allow-scripts"
    assert not pg.errors and not [m for m in pg.console_problems if "sandbox" in m.lower()]


def test_check_panel_fix_button_rewrites_the_narration(studio):  # voice C1
    api, home, open_lesson = studio
    lid, pg = open_lesson(SMALL.replace("One more thing.", "It weighs 1,5 kg."))
    pg.get_by_role("button", name="Check").first.click()
    fix = pg.locator(".issue-fix").first
    fix.wait_for(timeout=15000)
    assert "1.5" in fix.inner_text()
    fix.click()
    for _ in range(100):
        if "1.5 kg" in api.get(f"/api/lessons/{lid}/source").text:
            break
        time.sleep(0.1)
    assert "It weighs 1.5 kg." in api.get(f"/api/lessons/{lid}/source").text
    assert not pg.errors
