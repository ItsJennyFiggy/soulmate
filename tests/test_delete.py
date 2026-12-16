"""Job delete flow: cascading DB delete, the HTML route and the two-step UI.

Destructive actions are guarded in the UI (row ⋯ menu / detail button, both
two-step) and the backend only removes database rows — files stay on disk.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app import db, labels

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def web_app(settings, dbp, monkeypatch):
    from app import mock as mockmod
    from app.web import app as webapp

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


def _seed_job(db_path: Path, name: str, source: str, files: list[Path] | None = None) -> int:
    job_id = db.insert_job(db_path, name, source, {"format": "FLAC"}, state="needs_review")
    db.insert_decision(db_path, {
        "cache_key": f"delete-{job_id}-classify", "task_type": "classify", "item_id": job_id,
        "choices": [{"id": "artist_album", "label": "artist_album"}], "context": {},
        "result": {"choice": "artist_album", "status": "review", "samples": []},
        "distribution": {"artist_album": 1.0}, "provider": "chat", "model": "m",
        "choice": "artist_album", "confidence": 1.0, "status": "review",
        "cached": False, "cost_usd": 0.0, "latency_ms": 5,
    })
    db.insert_override(db_path, decision_id=None, job_id=job_id, task_type="classify",
                       original_choice="game_other", override="artist_album")
    db.insert_event(db_path, job_id, "intake", "INFO", "job_discovered", {"mock": True})
    db.insert_enqueue(db_path, "q", "peer", [{"filename": f"{name}.flac"}], job_id=job_id)
    return job_id


def _counts(db_path: Path, job_id: int) -> dict[str, int]:
    with db.connect(db_path) as conn:
        return {
            "jobs": conn.execute("SELECT COUNT(*) n FROM jobs WHERE id=?", (job_id,)).fetchone()["n"],
            "decisions": conn.execute("SELECT COUNT(*) n FROM decisions WHERE item_id=?", (job_id,)).fetchone()["n"],
            "overrides": conn.execute("SELECT COUNT(*) n FROM decision_overrides WHERE job_id=?", (job_id,)).fetchone()["n"],
            "events": conn.execute("SELECT COUNT(*) n FROM events WHERE item_id=?", (job_id,)).fetchone()["n"],
            "enqueues": conn.execute("SELECT COUNT(*) n FROM enqueues WHERE job_id=?", (job_id,)).fetchone()["n"],
        }


def test_delete_job_cascades_and_leaves_other_jobs_and_files(dbp, settings):
    keep = _seed_job(dbp, "keep-album", "/complete/keep")
    drop = _seed_job(dbp, "drop-album", "/complete/drop")

    # files that must survive the delete: staging + quarantine
    staged = settings.staging_dir / "drop-album" / "01.flac"
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(b"audio")
    quarantined = settings.quarantine_dir / "drop-album" / "01.flac"
    quarantined.parent.mkdir(parents=True, exist_ok=True)
    quarantined.write_bytes(b"audio")

    before = _counts(dbp, drop)
    assert before == {"jobs": 1, "decisions": 1, "overrides": 1, "events": 1, "enqueues": 1}
    keep_before = _counts(dbp, keep)

    counts = db.delete_job(dbp, drop)
    assert counts == {"decision_overrides": 1, "decisions": 1, "events": 1, "enqueues": 1}

    assert _counts(dbp, drop) == {"jobs": 0, "decisions": 0, "overrides": 0, "events": 0, "enqueues": 0}
    assert _counts(dbp, keep) == keep_before
    # files on disk are never touched
    assert staged.read_bytes() == b"audio"
    assert quarantined.read_bytes() == b"audio"


def test_delete_job_is_a_no_op_for_an_unknown_id(dbp):
    assert db.delete_job(dbp, 4242) == {}
    assert db.get_job(dbp, 4242) is None


async def test_delete_route_redirects_with_a_toast_and_404s_unknown(client: AsyncClient, dbp):
    job_id = _seed_job(dbp, "drop-album", "/complete/drop")

    resp = await client.post(f"/jobs/{job_id}/delete", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/?deleted={job_id}"
    assert db.get_job(dbp, job_id) is None
    assert _counts(dbp, job_id)["decisions"] == 0

    # the toast text is wired in v2.js and the deletion itself is audited
    js = (await client.get("/static/v2.js")).text
    assert "deleted — files were kept" in js
    events = [e for e in db.list_events(dbp, q="job_deleted", limit=10)]
    assert events and events[0]["item_id"] is None
    assert json.loads(events[0]["data_json"])["job"] == job_id

    assert (await client.post("/jobs/9999/delete", follow_redirects=False)).status_code == 404


async def test_delete_is_a_two_step_affordance(client: AsyncClient, dbp):
    """Both surfaces render a details-based confirm, never a bare delete form."""
    listed = _seed_job(dbp, "drop-album", "/complete/drop")

    jobs_html = (await client.get("/")).text
    menu = jobs_html.split('class="row-menu"', 1)[1].split("</details>", 1)[0]
    assert f'action="/jobs/{listed}/delete"' in menu
    assert "Files already on disk are kept" in menu
    assert "<summary" in menu            # the first deliberate click

    detail = (await client.get(f"/jobs/{listed}")).text
    assert 'class="detail-delete"' in detail
    assert f'action="/jobs/{listed}/delete"' in detail
    assert "Files already in staging or quarantine are kept" in detail
    # the delete form always sits inside a <details> confirm, not next to Re-plan
    assert detail.index('class="detail-delete"') < detail.index(f'action="/jobs/{listed}/delete"')
    assert labels.decision_status_label("auto") == "Auto-applied"


def test_mock_seed_has_no_delete_side_effects(tmp_path):
    """The seed script is untouched: a seeded run still produces every state."""
    from scripts.seed_mock import seed

    dbp = tmp_path / "seed.db"
    seed(dbp)
    jobs = db.list_jobs(dbp)
    assert {j["state"] for j in jobs} >= {"imported", "planned", "needs_review", "failed", "discovered"}
