"""Studio in a real browser: import, slide strip, narration edit, undo, panels, element toolbar, theme, library.

Needs the built web app (cd studio && npm run build) and Chromium for Playwright; skipped otherwise.
The voice is the fake engine, so narration is instant; slide pictures are real screenshots.
"""

import io
import socket
import threading
import time
import zipfile

import pytest

from slidesync.server.app import STATIC, create_app
from slidesync.tts import FakeEngine

from conftest import EXAMPLE

pytestmark = pytest.mark.skipif(not (STATIC / "index.html").is_file(), reason="Studio is not built (cd studio && npm run build)")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def studio(tmp_path, chromium):
    import uvicorn

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(tmp_path / "home", FakeEngine()), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(timeout=10)


def example_zip(path) -> str:
    target = path / "forklift.zip"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in EXAMPLE.rglob("*"):
            if f.is_file() and ".slidesync" not in f.parts:
                z.write(f, "Forklift/" + f.relative_to(EXAMPLE).as_posix())
    target.write_bytes(buf.getvalue())
    return str(target)


def test_studio_end_to_end(studio, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, color_scheme="light")
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "404" not in m.text else None)
        expect.set_options(timeout=20_000)

        # Empty library, then import.
        page.goto(studio + "/")
        expect(page.get_by_text("No lessons yet")).to_be_visible()
        expect(page.locator(".import-tile")).to_be_visible()
        page.locator("input[type=file]").set_input_files(example_zip(tmp_path))
        page.wait_for_url("**/lesson/forklift-safety-basics")

        # Editor: slides in the strip and the timeline, then their pictures.
        expect(page.locator(".sl")).to_have_count(5)
        expect(page.locator(".minimap .mm-s")).to_have_count(5)  # the timeline itself only draws what is in view
        expect(page.locator(".sl img").first).to_be_visible()
        assert page.locator(".sl img").first.evaluate("img => img.complete && img.naturalWidth > 0")

        # The strip jumps to a slide and shows its settings.
        page.locator(".sl").nth(2).click()
        expect(page.locator(".crumb b")).to_have_text("3")
        expect(page.locator(".group-head h3", has_text="Slide 3")).to_be_visible()
        expect(page.locator(".sl.current .sl-n")).to_have_text("3")

        # Narration: edit, see the pending state, apply with Ctrl+Enter.
        area = page.get_by_label("Narration of slide 3")
        area.click()
        area.press("End")
        area.press_sequentially(" Thanks.")
        expect(page.locator(".apply-row.dirty")).to_be_visible()
        area.press("Control+Enter")
        expect(page.locator(".saved")).to_contain_text("Narration updated")
        expect(page.locator(".apply-row.dirty")).to_have_count(0)

        # Undo it again.
        page.get_by_role("button", name="Undo · Ctrl Z").click()
        expect(page.locator(".saved")).to_contain_text("Undid")

        # Voice and speed wait for Apply, then go in as one change (one narration, one undo step).
        group = page.locator(".group", has=page.locator(".group-head h3", has_text="Slide 3")).first
        voice = group.locator(".voice-row select")
        other = voice.evaluate("s => [...s.options].map(o => o.value).find(v => v !== s.value)")
        voice.select_option(other)
        group.get_by_role("radio", name="1.2×").click()
        expect(group.locator(".apply-row.dirty")).to_contain_text("Voice and speed not applied yet")
        expect(page.locator(".saved")).to_contain_text("Undid")  # nothing sent yet
        group.locator(".apply-row").get_by_role("button", name="Apply").click()
        expect(page.locator(".saved")).to_contain_text("Narration updated")
        expect(group.locator(".apply-row.dirty")).to_have_count(0)
        expect(voice).to_have_value(other)
        expect(group.get_by_role("radio", name="1.2×")).to_have_attribute("aria-checked", "true")

        # Element toolbar: click an animated element in the preview.
        frame = page.frame_locator(".preview-stage iframe").first
        rect = frame.locator("[data-ss-slide='2'] li").first.bounding_box()
        page.mouse.click(rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2)
        tools = page.locator(".el-tools")
        expect(tools).to_be_visible()
        tools.locator("select").first.select_option("zoom")
        expect(page.locator(".saved")).to_contain_text("Saved")
        expect(tools.locator("select").first).to_have_value("zoom")
        page.keyboard.press("Escape")
        expect(tools).to_have_count(0)

        # Panels.
        for name, heading in (("Words", "Words"), ("Check", "Check"), ("Videos", "Videos"), ("History", "History")):
            page.locator(".modes button", has_text=name).click()
            expect(page.locator(".pane-head h2", has_text=heading)).to_be_visible()
            if name == "Videos":
                expect(page.get_by_role("button", name="Render video")).to_be_enabled()
        expect(page.locator(".history li").first).to_contain_text("Set enter")
        expect(page.locator(".history li", has_text="Set voice, slide 3; Set speed, slide 3")).to_have_count(1)
        assert page.locator(".history li").count() >= 2

        # Theme: dark, and it stays after a reload.
        page.get_by_role("button", name="Dark mode").click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.reload()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.get_by_role("button", name="Light mode").click()

        # Library: card, continue card, search.
        page.get_by_role("button", name="All lessons").click()
        expect(page.locator(".card")).to_have_count(1)
        expect(page.locator(".resume h2")).to_have_text("Forklift safety basics")
        page.get_by_label("Search lessons").fill("nothing like this")
        expect(page.get_by_text("Nothing found")).to_be_visible()
        page.get_by_role("button", name="Show all lessons").click()
        expect(page.locator(".card")).to_have_count(1)

        browser.close()
        assert not errors, errors
