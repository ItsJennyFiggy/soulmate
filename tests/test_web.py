from __future__ import annotations

import json
from pathlib import Path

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


async def test_preview_serves_audio_from_the_allowlist(client: AsyncClient, web_app, settings):
    complete = Path(settings.slskd_complete_dir)
    complete.mkdir(parents=True, exist_ok=True)
    track = complete / "album" / "01 - track.flac"
    track.parent.mkdir(parents=True, exist_ok=True)
    track.write_bytes(b"fLaC" + b"\x00" * 32)

    allowed = await client.get("/preview", params={"path": str(track)})
    assert allowed.status_code == 200
    assert allowed.headers["content-type"].startswith("audio/flac")
    assert allowed.headers["content-disposition"].startswith("inline")
    assert allowed.content.startswith(b"fLaC")

    staged = Path(settings.staging_dir) / "song.mp3"
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(b"ID3")
    staged_resp = await client.get("/preview", params={"path": str(staged)})
    assert staged_resp.status_code == 200
    assert staged_resp.headers["content-type"].startswith("audio/mpeg")


async def test_preview_refuses_paths_outside_the_allowlist(client: AsyncClient, settings):
    complete = Path(settings.slskd_complete_dir)
    complete.mkdir(parents=True, exist_ok=True)

    # a real audio file that lives outside both allowlisted roots
    escaped = Path(settings.data_dir) / "escaped.flac"
    escaped.parent.mkdir(parents=True, exist_ok=True)
    escaped.write_bytes(b"fLaC")
    assert (await client.get("/preview", params={"path": str(escaped)})).status_code == 404

    # traversal out of the allowlisted root
    traversal = f"{complete}/../../escaped.flac"
    assert (await client.get("/preview", params={"path": traversal})).status_code == 404

    # inside the allowlist, but not audio / not there
    note = complete / "notes.txt"
    note.write_text("nope")
    assert (await client.get("/preview", params={"path": str(note)})).status_code == 404
    assert (await client.get("/preview", params={"path": str(complete / "missing.flac")})).status_code == 404
    assert (await client.get("/preview", params={"path": ""})).status_code == 404
    assert (await client.get("/preview", params={"path": "/etc/passwd"})).status_code == 404


async def test_api_status_reports_queue_depth_in_mock(client: AsyncClient, web_app, monkeypatch):
    from app import mock as mockmod
    from app.slskd import queue_depth

    mockmod.set_enabled(True)
    try:
        data = (await client.get("/api/status")).json()
    finally:
        mockmod.set_enabled(False)
    # mock transfers: one InProgress, one Completed
    assert data["queue"]["active"] == 1 == queue_depth(mockmod.slskd_downloads())


async def test_api_status_queue_is_null_without_slskd(client: AsyncClient, web_app):
    data = (await client.get("/api/status")).json()
    assert data["queue"]["active"] is None  # not configured -> unknown, not zero


async def test_lyrics_none_override_clears_the_card(client: AsyncClient, dbp):
    job_id = db.insert_job(dbp, "Some Track", str(dbp.parent / "some-track"), {})
    decision_id = db.insert_decision(dbp, {
        "cache_key": "review-lyrics-1", "task_type": "lyrics_match", "item_id": job_id,
        "choices": [{"id": "match_0", "label": "LRCLIB — A — B", "payload": {"duration": 208}},
                    {"id": "ABSTAIN", "label": "ABSTAIN"}],
        "context": {"file": "01 - track.flac"}, "result": {"choice": "ABSTAIN", "status": "review",
                                                           "samples": []},
        "distribution": {"match_0": 0.2, "ABSTAIN": 0.8},
        "provider": "chat", "model": "deepseek", "choice": "ABSTAIN", "confidence": 1.0,
        "status": "review", "cached": False, "cost_usd": 0.001, "latency_ms": 120,
    })
    assert any(c["decision_id"] == decision_id
               for c in (await client.get("/api/review")).json()["pending"])

    resp = await client.post(f"/api/decisions/{decision_id}/override", json={"choice": "none"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["override"] == "none"
    assert db.get_decision(dbp, decision_id)["status"] == "overridden"
    assert db.latest_override(dbp, job_id, "lyrics_match")["override"] == "none"
    remaining = (await client.get("/api/review")).json()["pending"]
    assert all(c["decision_id"] != decision_id for c in remaining)



def test_legacy_release_labels_rebuilt_from_payload(tmp_path):
    from app import db
    from app.review import pending_decisions
    from app.rules import load_rules

    dbp = tmp_path / "t.db"
    db.init_db(dbp)
    rules = load_rules("config/rules.example.yaml")
    db.insert_decision(dbp, {
        "cache_key": "legacy-1", "task_type": "pick_release", "item_id": None,
        "choices": [{"id": "mbid-a", "label": "fly away / way out (None, None, None, None)",
                     "payload": {"title": "fly away / way out", "date": None, "country": None}}],
        "context": {}, "result": {"choice": "mbid-a", "status": "review", "samples": []},
        "distribution": {"mbid-a": 0.6, "ABSTAIN": 0.4}, "provider": "chat", "model": "m",
        "choice": "mbid-a", "confidence": 0.6, "status": "review", "cached": False,
        "cost_usd": 0.0, "latency_ms": 1, "prompt_sha256": "x",
    })
    rows = pending_decisions(rules, dbp)
    assert rows and "None" not in rows[0]["choices"][0]["label"]


async def test_review_release_options_are_disambiguated(client: AsyncClient, dbp):
    """R-2: duplicate editions differ by a real attribute, never by an MBID."""
    job_id = db.insert_job(dbp, "fly away / way out", str(dbp.parent / "vaundy"), {})
    db.update_job(dbp, job_id, plan_json=json.dumps({
        "rule": "artist_album",
        "destination_dir": "/data/media/music/Vaundy/fly away - way out",
        "files": [{"src": "/x/01.flac", "dst_rel": "a/01.flac", "tags": {"artist": "Vaundy"}}],
    }))
    same_title = {"title": "fly away / way out", "date": None, "country": None}
    db.insert_decision(dbp, {
        "cache_key": "release-dupes-1", "task_type": "pick_release", "item_id": job_id,
        "choices": [
            {"id": "aaaaaaaa-0000-0000-0000-000000000000", "label": same_title["title"],
             "payload": {"id": "aaaaaaaa-0000-0000-0000-000000000000", **same_title,
                         "track_count": 12}},
            {"id": "bbbbbbbb-0000-0000-0000-000000000000", "label": same_title["title"],
             "payload": {"id": "bbbbbbbb-0000-0000-0000-000000000000", **same_title,
                         "track_count": 14}},
        ],
        "context": {"artist": "Vaundy"},
        "result": {"choice": "aaaaaaaa-0000-0000-0000-000000000000", "status": "review", "samples": []},
        "distribution": {"aaaaaaaa-0000-0000-0000-000000000000": 0.4,
                         "bbbbbbbb-0000-0000-0000-000000000000": 0.2, "ABSTAIN": 0.4},
        "provider": "chat", "model": "m", "choice": "aaaaaaaa-0000-0000-0000-000000000000",
        "confidence": 0.4,
        "status": "review", "cached": False, "cost_usd": 0.0, "latency_ms": 5,
    })

    card = (await client.get("/api/review")).json()["pending"][0]
    hints = {c["id"]: c["hint"] for c in card["choices"]}
    assert hints["aaaaaaaa-0000-0000-0000-000000000000"] == "12 tracks"
    assert hints["bbbbbbbb-0000-0000-0000-000000000000"] == "14 tracks"
    assert {c["label"] for c in card["choices"]} == {"fly away / way out"}
    page = (await client.get("/review")).text
    assert "12 tracks" in page and "14 tracks" in page
    # ids stay inside the JSON drawer (spec §3): no MBID fragment in the label
    assert "MBID" not in page

    # the job-detail choice text uses the same label, so no fragment leaks there
    detail = (await client.get(f"/jobs/{job_id}")).text
    choice_text = detail.split('class="dc-choice mono"', 1)[1].split(">", 1)[1].split("</td>", 1)[0]
    assert choice_text == "fly away / way out · 12 tracks"


async def test_review_release_options_fall_back_to_edition_numbers(client: AsyncClient, dbp):
    """R-2 fallback: releases that differ in nothing human get edition numbers."""
    same = {"title": "Untitled", "date": None, "country": None}
    db.insert_decision(dbp, {
        "cache_key": "release-dupes-2", "task_type": "pick_release", "item_id": None,
        "choices": [
            {"id": "cccccccc-0000-0000-0000-000000000000", "label": "Untitled",
             "payload": {"id": "cccccccc-0000-0000-0000-000000000000", **same}},
            {"id": "dddddddd-0000-0000-0000-000000000000", "label": "Untitled",
             "payload": {"id": "dddddddd-0000-0000-0000-000000000000", **same}},
        ],
        "context": {}, "result": {"choice": "ABSTAIN", "status": "review", "samples": []},
        "distribution": {"cccccccc-0000-0000-0000-000000000000": 0.5,
                         "dddddddd-0000-0000-0000-000000000000": 0.5},
        "provider": "chat", "model": "m", "choice": "ABSTAIN", "confidence": 1.0,
        "status": "review", "cached": False, "cost_usd": 0.0, "latency_ms": 5,
    })

    card = (await client.get("/api/review")).json()["pending"][0]
    hints = sorted(c["hint"] for c in card["choices"])
    assert hints == ["edition 1", "edition 2"]
    assert "MBID" not in (await client.get("/review")).text


async def test_job_detail_decisions_use_human_labels_and_rationale(client: AsyncClient, dbp):
    """D-2/D-3: no raw routing id in the choice cell, rationale rendered in the panel."""
    job_id = db.insert_job(dbp, "Some Album", str(dbp.parent / "some-album"), {})
    db.insert_decision(dbp, {
        "cache_key": "classify-labels-1", "task_type": "classify", "item_id": job_id,
        "choices": [{"id": "game_nintendo", "label": "game_nintendo -> Nintendo OSTs/{entity}"}],
        "context": {}, "result": {"choice": "game_nintendo", "status": "auto",
                                  "rationale": "Nintendo catalogue number matched", "samples": []},
        "distribution": {"game_nintendo": 1.0, "ABSTAIN": 0.0},
        "provider": "chat", "model": "m", "choice": "game_nintendo", "confidence": 0.9,
        "status": "auto", "cached": False, "cost_usd": 0.0, "latency_ms": 5,
    })

    html = (await client.get(f"/jobs/{job_id}")).text
    assert "Game soundtrack published by Nintendo" in html
    assert '<span class="decision-choice">game_nintendo</span>' not in html
    assert "Nintendo catalogue number matched" in html


async def test_dry_run_import_marks_preview_not_imported(client, dbp):
    job_id = db.insert_job(dbp, "Test Album", "/tmp/src-album", {}, state="planned")
    db.update_job(dbp, job_id, plan_json=json.dumps({
        "destination_dir": "/lib/Test Album", "destination_rel": "Test Album",
        "files": [{"src": "/tmp/src-album/01 - a.flac", "dst": "/lib/Test Album/01 - a.flac",
                   "dst_rel": "Test Album/01 - a.flac", "tags": {}}],
    }))
    resp = await client.post(f"/jobs/{job_id}/import", follow_redirects=False)
    assert resp.status_code == 303
    assert "previewed=1" in resp.headers["location"]
    # state must NOT become imported in dry-run
    assert db.get_job(dbp, job_id)["state"] == "planned"
    page = await client.get(f"/jobs/{job_id}?previewed=1")
    assert "Dry-run preview" in page.text and "no files were written" in page.text
