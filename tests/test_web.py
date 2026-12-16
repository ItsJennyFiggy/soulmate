from __future__ import annotations

import json

import pytest
from httpx import ASGITransport, AsyncClient

from app import db


@pytest.fixture
def web_app(settings, dbp, monkeypatch):
    from app.web import app as webapp

    monkeypatch.setattr(webapp, "get_settings", lambda: settings)
    return webapp.create_app()


@pytest.fixture
async def client(web_app):
    transport = ASGITransport(app=web_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_web_app_serves_pages(client: AsyncClient):
    for path in ["/", "/health", "/review", "/search", "/system", "/system/log"]:
        resp = await client.get(path)
        assert resp.status_code == 200, f"{path}: {resp.status_code}\n{resp.text[:500]}"
    assert (await client.get("/jobs/999")).status_code == 404


async def test_legacy_routes_redirect(client: AsyncClient):
    for old, new in [("/log", "/system/log"), ("/settings", "/system"),
                     ("/queue", "/search"), ("/items/1", "/jobs/1")]:
        resp = await client.get(old, follow_redirects=False)
        assert resp.status_code == 307, old
        assert resp.headers["location"].startswith(new), old
    resp = await client.get("/queue?q=vaundy", follow_redirects=False)
    assert resp.headers["location"] == "/search?q=vaundy"


async def test_api_status_payload(client: AsyncClient, web_app):
    data = (await client.get("/api/status")).json()
    rules = web_app.state.rules
    settings = web_app.state.settings
    assert data["dry_run"] is settings.dry_run
    assert data["debug"] is settings.debug
    assert data["version"]
    assert data["import_mode"] == rules.import_mode
    assert data["slskd"]["configured"] is web_app.state.slskd.configured()
    assert data["slskd"]["connected"] is False  # no API key in the test env
    assert data["budget"]["cap_usd"] == rules.budget_usd_monthly
    assert data["budget"]["spend_usd"] == 0.0
    assert data["budget"]["remaining_usd"] == rules.budget_usd_monthly
    assert data["provider"]["name"] == "chat"  # fixture settings carry a test key
    assert data["provider"]["model"] == settings.chat_model
    assert (data["provider"]["name"], data["provider"]["model"]) == web_app.state.engine.active_provider()


async def test_api_events_pagination(client: AsyncClient, dbp):
    ids = [db.insert_event(dbp, None, "test", "INFO", f"event-{i}", {"i": i}) for i in range(5)]

    page = (await client.get("/api/events?after_id=0&limit=2")).json()
    assert [e["id"] for e in page["events"]] == ids[:2]
    assert page["count"] == 2 and page["last_id"] == ids[1]
    assert page["events"][0]["data"] == {"i": 0}

    rest = (await client.get(f"/api/events?after_id={ids[1]}&limit=10")).json()
    assert [e["id"] for e in rest["events"]] == ids[2:]
    assert rest["last_id"] == ids[-1]

    empty = (await client.get(f"/api/events?after_id={ids[-1]}")).json()
    assert empty["events"] == [] and empty["last_id"] == ids[-1]


async def test_api_events_rejects_bad_limit(client: AsyncClient):
    assert (await client.get("/api/events?limit=0")).status_code == 422
    assert (await client.get("/api/events?after_id=-1")).status_code == 422


async def test_review_payload_renders_choice_destinations(client: AsyncClient, dbp):
    job_id = db.insert_job(dbp, "Some Album", str(dbp.parent / "some-album"), {"year": "2007"})
    db.update_job(dbp, job_id, plan_json=json.dumps({
        "rule": "artist_album",
        "destination_dir": "/data/media/music/Some Album",
        "files": [{"src": "/x/01.flac", "dst_rel": "a/01.flac", "tags": {"artist": "Akiko", "album": "Vida"}}],
        "metadata": {"release": {"title": "Vida", "artist": "Akiko", "date": "2007-04-25"}},
    }))
    db.insert_decision(dbp, {
        "cache_key": "review-classify-1", "task_type": "classify", "item_id": job_id,
        "choices": [{"id": "artist_album", "label": "artist_album -> {artist}/{album}"},
                    {"id": "anime", "label": "anime -> Anime/{series}"}],
        "context": {"item_name": "Some Album"}, "result": {"choice": "ABSTAIN", "status": "review", "samples": []},
        "distribution": {"artist_album": 0.4, "anime": 0.2, "ABSTAIN": 0.4},
        "provider": "chat", "model": "deepseek", "choice": "ABSTAIN", "confidence": 1.0,
        "status": "review", "cached": False, "cost_usd": 0.001, "latency_ms": 120,
    })

    pending = (await client.get("/api/review")).json()["pending"]
    assert len(pending) == 1
    card = pending[0]
    assert card["task_type"] == "classify"
    assert card["task_label"] == "Folder rule"
    assert card["reason"] == "model_abstain"
    assert card["job"]["id"] == job_id
    assert card["abstain_probability"] == 0.4
    assert [c["id"] for c in card["choices"]] == ["artist_album", "anime"]  # ABSTAIN is never a row
    by_id = {c["id"]: c for c in card["choices"]}
    assert by_id["artist_album"]["destination"].endswith("/Akiko/Vida")
    assert by_id["anime"]["destination"].endswith("/Anime/Some Album")
    assert by_id["artist_album"]["probability"] == 0.4

    page = await client.get("/review")
    assert page.status_code == 200


async def test_override_records_and_exports(client: AsyncClient, dbp):
    job_id = db.insert_job(dbp, "Some Album", str(dbp.parent / "some-album"), {})
    decision_id = db.insert_decision(dbp, {
        "cache_key": "review-classify-2", "task_type": "classify", "item_id": job_id,
        "choices": [{"id": "artist_album", "label": "artist_album"}],
        "context": {"item_name": "Some Album"}, "result": {"choice": "ABSTAIN", "status": "review", "samples": []},
        "distribution": {"artist_album": 0.5, "ABSTAIN": 0.5},
        "provider": "chat", "model": "deepseek", "choice": "ABSTAIN", "confidence": 1.0,
        "status": "review", "cached": False, "cost_usd": 0.001, "latency_ms": 120,
    })

    resp = await client.post(f"/api/decisions/{decision_id}/override", json={"choice": "anime"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["original_choice"] == "ABSTAIN"

    overrides = db.list_overrides(dbp)
    assert len(overrides) == 1
    ov = overrides[0]
    assert (ov["decision_id"], ov["job_id"], ov["task_type"]) == (decision_id, job_id, "classify")
    assert (ov["original_choice"], ov["override"]) == ("ABSTAIN", "anime")
    assert ov["created_at"]
    # human choice applied to the job and the decision is no longer pending
    assert json.loads(db.get_job(dbp, job_id)["overrides_json"]) == {"classify": "anime"}
    assert db.get_decision(dbp, decision_id)["status"] == "overridden"
    assert (await client.get("/api/review")).json()["pending"] == []

    export = await client.get("/api/eval/export")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(line) for line in export.text.splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0]["task_type"] == "classify"
    assert lines[0]["task_label"] == "Folder rule"
    assert lines[0]["override"] == "anime"
    assert lines[0]["decision"]["choices"][0]["id"] == "artist_album"

    bad = await client.post(f"/api/decisions/{decision_id}/override", json={"choice": "ABSTAIN"})
    assert bad.status_code == 400
    missing = await client.post("/api/decisions/9999/override", json={"choice": "anime"})
    assert missing.status_code == 404


async def test_force_rule_records_override(client: AsyncClient, dbp, tmp_path):
    source = tmp_path / "Some Album"
    source.mkdir()
    job_id = db.insert_job(dbp, "Some Album", str(source), {})
    resp = await client.post(f"/jobs/{job_id}/force_rule", data={"rule": "anime"}, follow_redirects=False)
    assert resp.status_code == 303
    overrides = [o for o in db.list_overrides(dbp) if o["job_id"] == job_id]
    assert overrides and overrides[0]["override"] == "anime"
    assert overrides[0]["task_type"] == "classify"
