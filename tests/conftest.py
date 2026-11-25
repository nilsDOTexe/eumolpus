from __future__ import annotations

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "forklift-safety"


def lesson_html(*slides: str, head: str = "", attrs: str = "") -> str:
    body = "\n".join(f"<section data-slide>{s}</section>" for s in slides)
    return f"<!DOCTYPE html>\n<html{attrs}><head><title>T</title>{head}</head><body>\n{body}\n</body></html>\n"


@pytest.fixture
def example(tmp_path) -> Path:
    """A copy of the example lesson folder."""
    d = tmp_path / "lesson"
    shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns(".slidesync"))
    return d


def _chromium() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


_HAS_CHROMIUM = None


@pytest.fixture
def chromium():
    global _HAS_CHROMIUM
    if _HAS_CHROMIUM is None:
        _HAS_CHROMIUM = _chromium()
    if not _HAS_CHROMIUM:
        pytest.skip("Chromium for Playwright is not installed")
