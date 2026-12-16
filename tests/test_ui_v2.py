from __future__ import annotations

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.seed_mock import seed  # noqa: E402


@pytest.fixture
def web_app(settings, dbp, monkeypatch):
    """The merged app, with mock clients and the v2 templates picked up."""
    from app import mock as mockmod
    from app.web import app as webapp

    seed(dbp)
    settings.mock = True
    mockmod.set_enabled(True)
    monkeypatch.setattr(webapp, "get_settings", lambda: settings)
    app = webapp.create_app()
    yield app
    mockmod.set_enabled(False)


@pytest.fixture
async def client(web_app):
    transport = ASGITransport(app=web_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_v2_routes_render(client: AsyncClient):
    for path in ["/", "/jobs/1", "/search", "/review", "/system", "/system/log"]:
        response = await client.get(path)
        assert response.status_code == 200, f"{path}: {response.status_code}\n{response.text[:800]}"

    jobs = await client.get("/")
    assert "jobs-table" in jobs.text
    for name in ("Vida", "Super Mario Galaxy", "BLACK TORCH", "Sherbert Island", "Vaundy"):
        assert name in jobs.text, f"missing seeded job {name!r}"
    assert "Needs Review" in jobs.text
    assert "data-bucket-filter" in jobs.text

    detail = await client.get("/jobs/6")
    assert "Vaundy - way out" in detail.text or "way out" in detail.text
    assert "Enrich &amp; Import Plan" in detail.text
    assert "Query plan JSON" in detail.text

    review = await client.get("/review")
    assert "Unsure — sent to review" in review.text
    assert "ABSTAIN" not in review.text
    assert 'name="choice"' in review.text
    assert "Apply &amp; Re-plan" in review.text

    search = await client.get("/search?q=vaundy")
    assert search.status_code == 200
    assert "lossless_jp" in search.text
    assert "AI PICK" in search.text
    assert "data-file-drawer" in search.text
    assert "Enqueue Selected (0)" in search.text

    system = await client.get("/system")
    assert "Export Eval Set" in system.text
    assert "systemone" in system.text

    log = await client.get("/system/log?level=ERROR&item_id=4")
    assert "run_failed" in log.text
    assert (await client.get("/jobs/999")).status_code == 404

    css = await client.get("/static/v2.css")
    assert css.status_code == 200
    assert "--canvas: #0F1115" in css.text
    js = await client.get("/static/v2.js")
    assert js.status_code == 200


async def test_v2_review_has_no_preselected_choice(client: AsyncClient):
    review = await client.get("/review")
    assert "checked" not in review.text
    assert "data-apply disabled" in review.text


def test_v2_templates_are_in_place():
    templates = REPO / "app" / "web" / "templates"
    for name in ("jobs.html", "job.html", "search.html", "review.html", "system.html", "log.html"):
        assert (templates / name).is_file(), name
    assert (REPO / "app" / "web" / "static" / "v2.css").is_file()
