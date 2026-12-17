"""Studio API tests for PowerPoint/PDF import, Direction Pack downloads, and Copilot plan.json compilation."""

import io
import json
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from eumolpus.server.app import create_app
from eumolpus.tts import FakeEngine

from conftest import ROOT

DECK = ROOT / "tests" / "fixtures" / "features.pptx"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("eumolpus.server.app.snapshot", lambda *a, **k: None)

    def fake_snapshots(project, timeline, shots, width=640):
        for _, target in shots:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(PNG)
        return [t for _, t in shots]

    monkeypatch.setattr("eumolpus.server.app.snapshots", fake_snapshots)
    app = create_app(tmp_path / "home", FakeEngine())
    with TestClient(app) as c:
        yield c


def wait_narrated(c, lid):
    for _ in range(120):
        st = c.get(f"/api/lessons/{lid}").json()
        if st.get("timeline"):
            return st
        time.sleep(0.05)
    raise AssertionError("not narrated")


def test_import_deck_rejects_empty_and_legacy_ppt(client):
    r = client.post("/api/lessons/import-deck")
    assert r.status_code == 400
    r2 = client.post("/api/lessons/import-deck", files={"pptx": ("old.ppt", b"legacy", "application/vnd.ms-powerpoint")})
    assert r2.status_code == 400 and ".pptx" in r2.json()["detail"]


def test_import_pptx_direction_pack_and_apply_plan_roundtrip(client):
    # 1. Import PowerPoint deck
    with open(DECK, "rb") as f:
        r = client.post("/api/lessons/import-deck", files={"pptx": ("features.pptx", f, "application/octet-stream")})
    assert r.status_code == 200, r.text
    info = r.json()
    lid = info["id"]
    assert info["slides"] == 5 and info["sourceKind"] == "pptx"

    st = wait_narrated(client, lid)
    assert st["hasDirectionPack"] is True

    # 2. Fetch Direction Pack metadata & downloads
    pack = client.get(f"/api/lessons/{lid}/direction-pack").json()
    assert pack["available"] is True and len(pack["slides"]) == 5
    assert "direction-pack.zip" in pack["prompt"] or "deck-brief.json" in pack["prompt"]

    z_resp = client.get(f"/api/lessons/{lid}/direction-pack/download?file=zip")
    assert z_resp.status_code == 200
    names = set(zipfile.ZipFile(io.BytesIO(z_resp.content)).namelist())
    assert {"deck-brief.json", "starter-plan.json", "lesson-skeleton.html", "copilot-prompt.txt"} <= names

    brief_resp = client.get(f"/api/lessons/{lid}/direction-pack/download?file=brief")
    assert brief_resp.status_code == 200
    brief = brief_resp.json()
    assert len(brief["slides"]) == 5

    starter_resp = client.get(f"/api/lessons/{lid}/direction-pack/download?file=starter")
    assert starter_resp.status_code == 200
    starter_plan = starter_resp.json()

    if pack["hasOverview"]:
        map_resp = client.get(f"/api/lessons/{lid}/direction-pack/download?file=map")
        assert map_resp.status_code == 200 and map_resp.headers["content-type"] == "image/png"
        s1_map = client.get(f"/api/lessons/{lid}/direction-pack/download?slide=1")
        assert s1_map.status_code == 200 and s1_map.headers["content-type"] == "image/png"

    # 3. Stage starter plan via /apply-plan and confirm DESIGN KEPT + ORDER OK
    stage_r = client.post(f"/api/lessons/{lid}/apply-plan", json={"plan": starter_plan, "stage": True})
    assert stage_r.status_code == 200, stage_r.text
    staged = stage_r.json()
    assert staged["designKept"] is True and staged["orderIssues"] == [] and staged["token"]

    apply_r = client.post(f"/api/lessons/{lid}/upload/{staged['token']}/apply")
    assert apply_r.status_code == 200, apply_r.text
    wait_narrated(client, lid)

    # 4. Also verify uploading plan.json directly to /upload works!
    plan_bytes = json.dumps(starter_plan).encode("utf-8")
    up_r = client.post(f"/api/lessons/{lid}/upload", files={"file": ("plan.json", plan_bytes, "application/json")})
    assert up_r.status_code == 200, up_r.text
    up_data = up_r.json()
    assert up_data["designKept"] is True and up_data["orderIssues"] == []
    client.delete(f"/api/lessons/{lid}/upload/{up_data['token']}")

    # 5. Bad plan (trying to touch CSS style) is rejected cleanly with 400
    bad = {"slides": {"1": {"elements": {"s1-oval-2": {"style": "color:red"}}}}}
    bad_r = client.post(f"/api/lessons/{lid}/apply-plan", json={"plan": bad, "stage": True})
    assert bad_r.status_code == 400 and "data-*" in bad_r.json()["detail"]


def test_import_pdf_cinema_via_png_zip(client, tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in (1, 2):
            img_buf = io.BytesIO()
            Image.new("RGB", (640, 360), "#f4f6fa").save(img_buf, format="PNG")
            z.writestr(f"slide-{i:02d}.png", img_buf.getvalue())
    r = client.post(
        "/api/lessons/import-deck",
        files={"pdf": ("deck.zip", buf.getvalue(), "application/zip")},
        data={"mode": "pdf-cinema"},
    )
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["slides"] == 2 and info["sourceKind"] == "pdf" and info["pdfAttached"] is True
    wait_narrated(client, info["id"])
    pack = client.get(f"/api/lessons/{info['id']}/direction-pack").json()
    assert pack["available"] is True and pack["sourceKind"] == "pdf"
