from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from httpx import ASGITransport, AsyncClient

from app.rules import load_rules
from app.settings import get_settings
from app.web import v2

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.seed_mock import seed  # noqa: E402


@pytest.fixture
def v2_app(tmp_path, monkeypatch):
    monkeypatch.setenv("SOULMATE_MOCK", "1")
    monkeypatch.setenv("SOULMATE_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()

    from app import mock as mockmod

    mockmod.set_enabled(True)
    settings = get_settings()
    seed(settings.db_path)

    app = FastAPI()
    app.state.settings = settings
    app.state.rules = load_rules(REPO / "config" / "rules.example.yaml")
    app.mount("/static", StaticFiles(directory=v2.STATIC_DIR), name="v2-static")
    app.include_router(v2.router)

    yield app

    get_settings.cache_clear()
    mockmod.set_enabled(False)


async def test_v2_routes_render(v2_app):
    transport = ASGITransport(app=v2_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for path in ["/", "/jobs/1", "/search", "/review", "/system", "/system/log"]:
            response = await client.get(path)
            assert response.status_code == 200, f"{path}: {response.status_code}\n{response.text[:800]}"

        jobs = await client.get("/")
        assert "jobs-table" in jobs.text
        for title in ("Vida", "Super Mario Galaxy", "Groooovy", "Sherbert Island"):
            assert title in jobs.text, f"missing seeded job {title!r}"
        assert "Needs Review" in jobs.text

        detail = await client.get("/jobs/3")
        assert "Groooovy" in detail.text
        assert "Enrich &amp; Import Plan" in detail.text

        review = await client.get("/review")
        assert "Unsure — sent to review" in review.text
        assert "ABSTAIN" not in review.text
        assert "Apply &amp; Re-plan" in review.text

        search = await client.get("/search?q=vaundy")
        assert "lossless_jp" in search.text
        assert "AI PICK" in search.text

        log = await client.get("/system/log?level=ERROR")
        assert "run_failed" in log.text

        missing = await client.get("/jobs/999")
        assert missing.status_code == 404
        assert "Job not found" in missing.text

        css = await client.get("/static/v2.css")
        assert css.status_code == 200
        assert "--canvas: #0F1115" in css.text


async def test_v2_review_has_no_preselected_choice(v2_app):
    transport = ASGITransport(app=v2_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        review = await client.get("/review")
        assert "checked" not in review.text
        assert "data-apply disabled" in review.text


def test_v2_router_is_importable_without_mounting():
    assert v2.router is not None
    paths = {route.path for route in v2.router.routes}
    assert {"/", "/jobs/{job_id}", "/search", "/review", "/system", "/system/log"}.issubset(paths)
