from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app import db, mock as mockmod
from app.decisions.providers.base import RawSample
from app.pipeline import want
from app.slskd import _norm_response

REPO = Path(__file__).resolve().parent.parent


def _resp(username, files, free=True, queue=0, speed=1000, locked_count=0):
    return _norm_response({
        "username": username, "hasFreeUploadSlot": free, "queueLength": queue,
        "uploadSpeed": speed, "lockedFileCount": locked_count, "lockedFiles": [],
        "files": files,
    })


def _file(name, size=10_000_000, length=200, ext=None, locked=False):
    return {"filename": name, "size": size, "length": length,
            "extension": ext or name.rsplit(".", 1)[-1], "isLocked": locked}


class FakeSlskd:
    """Same surface as SlskdClient, canned per query."""

    def __init__(self, by_query=None, downloads=None):
        self.by_query = by_query or {}
        self.downloads = downloads or []
        self.enqueued: list[tuple[str, list]] = []

    def configured(self):
        return True

    async def search(self, text, poll_timeout_s=45.0):
        return {"search": {"id": "s", "state": "Completed"},
                "responses": self.by_query.get(text, [])}

    async def enqueue_downloads(self, username, files):
        self.enqueued.append((username, files))
        return {"enqueued": [{"id": "t1"}]}

    async def list_downloads(self):
        return self.downloads


def script_engine(engine, mock_provider, script):
    mock = mock_provider(script)
    engine.providers = {"chat": mock}
    return mock


def make_job(dbp, prompt="Test Artist Test Song album", state="planning"):
    source = f"/complete/incoming/want-{uuid.uuid4().hex[:8]}"
    job_id = db.insert_job(dbp, prompt[:60], source, {}, prompt=prompt, state=state)
    return job_id


# --- plan_queries ---------------------------------------------------------------

async def test_plan_queries_stage_stores_generative_variants(settings, rules, dbp, engine, mock_provider):
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, {"queries": ["Test Song Test Artist", "Test Song", "Test Artist"]}, 0.95, "variants")]],
    })
    job_id = make_job(dbp, "Test Artist - Test Song album")
    job = await want.plan_queries_stage(settings, rules, engine, dbp, db.get_job(dbp, job_id))
    assert job["state"] == "searching"
    plan = json.loads(job["query_plan_json"])
    assert plan["queries"] == ["Test Song Test Artist", "Test Song", "Test Artist"]
    assert plan["fallback"] is False
    dec = db.latest_decision(dbp, job_id, "plan_queries")
    assert dec and dec["task_type"] == "plan_queries"  # generative, not a fixed-choice decision


async def test_plan_queries_accepts_low_confidence_generative_plan(settings, rules, dbp, engine, mock_provider):
    # generative sample agreement is paraphrase variance, not correctness:
    # a parseable GENERATED payload is used even when status is "review"
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, {"queries": ["Test Song Test Artist", "Test Song"]}, 0.2, "spread")]],
    })
    job_id = make_job(dbp, "Test Artist - Test Song")
    job = await want.plan_queries_stage(settings, rules, engine, dbp, db.get_job(dbp, job_id))
    plan = json.loads(job["query_plan_json"])
    assert plan["fallback"] is False
    assert plan["queries"] == ["Test Song Test Artist", "Test Song"]


async def test_plan_queries_fallback_strips_trailing_clause(settings, rules, dbp, engine, mock_provider):
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, None, 0.0, "unparseable")]],
    })
    job_id = make_job(dbp, "I Don't Like Mondays by Groooovy, the album if it exists")
    job = await want.plan_queries_stage(settings, rules, engine, dbp, db.get_job(dbp, job_id))
    plan = json.loads(job["query_plan_json"])
    assert plan["queries"] == ["I Don't Like Mondays Groooovy"]


async def test_plan_queries_falls_back_to_title_only_on_abstain(settings, rules, dbp, engine, mock_provider):
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, None, 0.0, "unparseable answer")]],
    })
    job_id = make_job(dbp, "please get me Way Out by Vaundy")
    job = await want.plan_queries_stage(settings, rules, engine, dbp, db.get_job(dbp, job_id))
    plan = json.loads(job["query_plan_json"])
    assert plan["fallback"] is True
    assert plan["queries"] == ["Way Out Vaundy"]  # filler words stripped
    assert job["state"] == "searching"
    events = [e["event"] for e in db.list_events(dbp, item_id=job_id) if e["stage"] == "want"]
    assert "plan_queries_fallback" in events


async def test_plan_queries_falls_back_when_provider_errors(settings, rules, dbp, engine):
    class RaisingProvider:
        name = "chat"

        def configured(self):
            return True

        async def decide(self, *args, **kwargs):
            raise RuntimeError("provider down")

    engine.providers = {"chat": RaisingProvider()}
    job_id = make_job(dbp, "Way Out Vaundy")
    job = await want.plan_queries_stage(settings, rules, engine, dbp, db.get_job(dbp, job_id))
    plan = json.loads(job["query_plan_json"])
    assert plan["fallback"] is True
    assert plan["queries"] == ["Way Out Vaundy"]
    assert job["state"] == "searching"  # non-fatal: the flow continues


# --- search merge / dedupe --------------------------------------------------------

async def test_search_merges_and_dedupes_by_user_and_filename(settings, rules, dbp, engine, mock_provider):
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, {"queries": ["q1", "q2"]}, 0.95, "ok")]],
        "pick_download": [[RawSample("manual", None, 0.9, "user will search")]],
    })
    slskd = FakeSlskd(by_query={
        "q1": [_resp("u1", [_file("a\\f1.flac"), _file("a\\f2.flac")]),
               _resp("u2", [_file("b\\f1.flac")])],
        "q2": [_resp("u1", [_file("a\\f1.flac"), _file("a\\f3.flac")])],
    })
    job_id = make_job(dbp)
    job = await want.run_want_job(settings, rules, engine, slskd, dbp, job_id)
    plan = json.loads(job["query_plan_json"])
    assert plan["hits"] == {"q1": 3, "q2": 2}
    cands = {(c["username"], c["name"]): c for c in plan["candidates"]}
    assert len(cands) == 4  # (u1, f1) appears in both queries but is merged once
    assert sorted(cands[("u1", "f1.flac")]["queries"]) == ["q1", "q2"]
    assert plan["candidate_count"] == 4
    assert job["state"] == "manual"  # scripted pick chose manual
    assert job["pick_decision_id"] is not None


# --- pick_download choices + apply --------------------------------------------------

def test_build_pick_choices_offers_folder_file_and_manual():
    candidates = [
        {"username": "u1", "folder": "album", "filename": "a\\f1.flac", "name": "f1.flac",
         "size": 10, "bitrate": 1000, "extension": "flac", "locked": False,
         "free_upload_slot": True, "queue_length": 0},
        {"username": "u1", "folder": "album", "filename": "a\\f2.flac", "name": "f2.flac",
         "size": 10, "bitrate": 900, "extension": "flac", "locked": False,
         "free_upload_slot": True, "queue_length": 0},
        {"username": "u1", "folder": "album", "filename": "a\\f3.flac", "name": "f3.flac",
         "size": 10, "bitrate": 800, "extension": "flac", "locked": True,
         "free_upload_slot": True, "queue_length": 0},
        {"username": "u2", "folder": "x", "filename": "x\\g.mp3", "name": "g.mp3",
         "size": 5, "bitrate": 320, "extension": "mp3", "locked": False,
         "free_upload_slot": False, "queue_length": 4},
    ]
    choices = want.build_pick_choices(candidates, {})
    ids = [c.id for c in choices]
    assert ids[0] == "folder_0" and "manual" in ids and any(i.startswith("file_") for i in ids)
    folder = choices[0]
    assert folder.payload["kind"] == "folder" and folder.payload["username"] == "u1"
    # locked files are never offered for enqueue
    assert [f["name"] for f in folder.payload["files"]] == ["a\\f1.flac", "a\\f2.flac"]
    assert choices[-1].payload == {"kind": "manual"}


async def test_pick_download_enqueues_chosen_files_with_job_link(settings, rules, dbp, engine, mock_provider):
    settings.dry_run = False  # live mode: auto-enqueue allowed
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, {"queries": ["q1"]}, 0.95, "ok")]],
        "pick_download": [[RawSample("folder_0", None, 0.95, "best folder")]],
    })
    slskd = FakeSlskd(by_query={
        "q1": [_resp("u1", [_file("a\\f1.flac"), _file("a\\f2.flac"), _file("a\\f3.flac", locked=True)]),
               _resp("u2", [_file("x\\g.mp3", ext="mp3")], free=False, queue=4)],
    })
    job_id = make_job(dbp)
    job = await want.run_want_job(settings, rules, engine, slskd, dbp, job_id)

    assert job["state"] == "downloading"  # no transfers yet -> stays downloading
    assert slskd.enqueued == [("u1", [{"name": "a\\f1.flac", "size": 10_000_000},
                                       {"name": "a\\f2.flac", "size": 10_000_000}])]
    enq = [e for e in db.list_enqueues(dbp) if e["job_id"] == job_id]
    assert len(enq) == 1 and enq[0]["username"] == "u1"
    assert json.loads(enq[0]["files_json"])[0]["name"] == "a\\f1.flac"

    dec = db.get_decision(dbp, job["pick_decision_id"])
    assert dec["task_type"] == "pick_download"
    assert "ABSTAIN" in json.loads(dec["distribution_json"])  # mandatory ABSTAIN
    choice_ids = [c["id"] for c in json.loads(dec["choices_json"])]
    assert "folder_0" in choice_ids and "manual" in choice_ids


async def test_pick_download_dry_run_skips_enqueue_until_live(settings, rules, dbp, engine, mock_provider):
    assert settings.dry_run and not settings.mock
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, {"queries": ["q1"]}, 0.95, "ok")]],
        "pick_download": [[RawSample("folder_0", None, 0.95, "best folder")]],
    })
    slskd = FakeSlskd(by_query={"q1": [_resp("u1", [_file("a\\f1.flac"), _file("a\\f2.flac")])]})
    job_id = make_job(dbp)
    job = await want.run_want_job(settings, rules, engine, slskd, dbp, job_id)

    # dry-run: pick recorded, but nothing enqueued to slskd
    assert job["state"] == "decided"
    assert slskd.enqueued == []
    assert not [e for e in db.list_enqueues(dbp) if e["job_id"] == job_id]
    assert job["pick_decision_id"]

    # flipping to live and re-running applies the same pick and enqueues
    settings.dry_run = False
    job = await want.run_want_job(settings, rules, engine, slskd, dbp, job_id)
    assert job["state"] == "downloading"
    assert slskd.enqueued == [("u1", [{"name": "a\\f1.flac", "size": 10_000_000},
                                       {"name": "a\\f2.flac", "size": 10_000_000}])]


async def test_pick_below_threshold_goes_to_review(settings, rules, dbp, engine, mock_provider):
    script_engine(engine, mock_provider, {
        "plan_queries": [[RawSample(None, {"queries": ["q1"]}, 0.95, "ok")]],
        # split vote, twice (pick_download escalates once before review)
        "pick_download": [
            [RawSample("folder_0", None, 0.5, "a"), RawSample("file_0", None, 0.5, "b"),
             RawSample("manual", None, 0.5, "c")],
            [RawSample("folder_0", None, 0.5, "a"), RawSample("file_0", None, 0.5, "b"),
             RawSample("manual", None, 0.5, "c")],
        ],
    })
    slskd = FakeSlskd(by_query={
        "q1": [_resp("u1", [_file("a\\f1.flac"), _file("a\\f2.flac")])],
    })
    job_id = make_job(dbp)
    job = await want.run_want_job(settings, rules, engine, slskd, dbp, job_id)
    assert job["state"] == "needs_review"
    assert job["pick_decision_id"] is not None
    assert db.get_decision(dbp, job["pick_decision_id"])["status"] == "review"
    assert slskd.enqueued == []  # nothing enqueued


# --- progress + landing -------------------------------------------------------------

async def test_progress_and_landing_update_job_in_place(settings, dbp):
    job_id = make_job(dbp, state="downloading")
    db.insert_enqueue(dbp, "p", "u1", [{"name": "a\\f1.flac", "size": 100}], job_id=job_id)
    db.insert_enqueue(dbp, "p", "u1", [{"name": "a\\f2.flac", "size": 100}], job_id=job_id)
    downloads = [{"username": "u1", "files": [
        {"filename": "a\\f1.flac", "state": "Completed", "bytes_transferred": 100, "size": 100},
        {"filename": "a\\f2.flac", "state": "InProgress", "bytes_transferred": 40, "size": 100},
    ]}]
    job = db.get_job(dbp, job_id)
    p = want.compute_progress(dbp, downloads, job)
    assert p["files"] == 2 and p["completed"] == 1 and p["pct"] == 0.5
    assert p["transferred"] == 140 and p["total"] == 200

    slskd = FakeSlskd(downloads=downloads)
    job = await want.refresh_download_state(settings, slskd, dbp, job)
    assert job["state"] == "downloading"  # not all complete yet

    downloads[0]["files"][1].update(state="Completed", bytes_transferred=100)
    job = await want.refresh_download_state(settings, slskd, dbp, job)
    assert job["state"] == "discovered"
    assert job["source_path"].replace("\\", "/").endswith("/a")  # landed folder, updated in place


async def test_landing_with_source_path_clash_keeps_placeholder(settings, dbp):
    """jobs.source_path is UNIQUE: if another job already tracks the landed path,
    the want still lands (state discovered) without clobbering the unique column."""
    other_id = make_job(dbp, prompt="other", state="discovered")
    db.update_job(dbp, other_id, source_path=str(Path(settings.slskd_complete_dir) / "a"))
    job_id = make_job(dbp, state="downloading")
    db.insert_enqueue(dbp, "p", "u1", [{"name": "a\\f1.flac", "size": 100}], job_id=job_id)
    downloads = [{"username": "u1", "files": [
        {"filename": "a\\f1.flac", "state": "Completed", "bytes_transferred": 100, "size": 100}]}]
    slskd = FakeSlskd(downloads=downloads)
    job = await want.refresh_download_state(settings, slskd, dbp, db.get_job(dbp, job_id))
    assert job["state"] == "discovered"
    assert job["source_path"].endswith("want-") or "/incoming/" in job["source_path"]  # unchanged placeholder
    assert db.get_job(dbp, other_id)["source_path"].endswith("/a")


# --- mock mode end-to-end ------------------------------------------------------------

async def test_mock_want_flow_runs_end_to_end(tmp_path):
    from app.decisions.engine import DecisionEngine
    from app.rules import load_rules
    from app.settings import Settings
    from app.slskd import SlskdClient

    s = Settings(
        data_dir=tmp_path / "data",
        rules_path=REPO / "config" / "rules.example.yaml",
        slskd_complete_dir=tmp_path / "complete",
        mock=True,
    )
    s.ensure_dirs()
    mockmod.set_enabled(True)
    try:
        dbp = s.db_path
        db.init_db(dbp)
        rules = load_rules(s.rules_path)
        engine = DecisionEngine(s, rules, dbp)
        slskd = SlskdClient(s)

        job = want.create_want_job(s, dbp, "Vaundy fly away way out 2026 single")
        assert job["state"] == "planning" and job["prompt"]

        final = await want.run_want_job(s, rules, engine, slskd, dbp, job["id"])
        plan = json.loads(final["query_plan_json"])
        assert plan["queries"] == mockmod.mock_plan_queries("Vaundy fly away way out 2026 single")
        assert set(plan["hits"]) == set(plan["queries"])  # per-query hit counts kept
        assert plan["candidate_count"] >= 3
        # mock transfers report the enqueued files Completed -> job lands
        assert final["state"] == "discovered"
        assert final["pick_decision_id"]
        dec = db.get_decision(dbp, final["pick_decision_id"])
        assert dec["task_type"] == "pick_download"
        enq = [e for e in db.list_enqueues(dbp) if e["job_id"] == final["id"]]
        assert len(enq) == 1 and enq[0]["username"] == "lossless_jp"
        types = {d["task_type"] for d in db.list_decisions(dbp, item_id=final["id"])}
        assert {"plan_queries", "pick_download"} <= types
        # query pills for the UI come from the stored plan
        assert all(q in plan["hits"] for q in plan["queries"])
    finally:
        mockmod.set_enabled(False)


# --- web API ---------------------------------------------------------------------------

@pytest.fixture
def web_app(settings, dbp, monkeypatch):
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


async def test_create_job_api_runs_want_flow(client, dbp):
    resp = await client.post("/api/jobs?wait=1", json={"prompt": "Vaundy fly away way out 2026 single"})
    assert resp.status_code == 201, resp.text
    job = resp.json()["job"]
    assert job["prompt"] == "Vaundy fly away way out 2026 single"
    row = db.get_job(dbp, job["id"])
    assert row["state"] in ("discovered", "downloading", "manual", "needs_review")
    plan = json.loads(row["query_plan_json"])
    assert plan["queries"] and set(plan["hits"]) == set(plan["queries"])
    assert row["pick_decision_id"]


async def test_create_job_api_kicks_pipeline_in_background(client, dbp):
    resp = await client.post("/api/jobs", json={"prompt": "some want"})
    assert resp.status_code == 201
    job = resp.json()["job"]
    row = db.get_job(dbp, job["id"])
    assert row["prompt"] == "some want"
    assert row["state"] in want.ACQUISITION_STATES | {"discovered", "manual", "needs_review", "failed"}


async def test_create_job_requires_prompt(client):
    assert (await client.post("/api/jobs", json={"prompt": "   "})).status_code == 400
    assert (await client.post("/api/jobs", json={})).status_code == 400


async def test_create_job_form_redirects_to_job(client, dbp):
    resp = await client.post("/jobs", data={"prompt": "form want"}, follow_redirects=False)
    assert resp.status_code == 303
    job_id = int(resp.headers["location"].rsplit("/", 1)[-1])
    assert db.get_job(dbp, job_id)["prompt"] == "form want"


async def test_api_job_detail_serves_plan_candidates_and_pick(client, dbp):
    resp = await client.post("/api/jobs?wait=1", json={"prompt": "Vaundy fly away way out 2026 single"})
    job_id = resp.json()["job"]["id"]
    data = (await client.get(f"/api/jobs/{job_id}")).json()
    assert data["query_plan"]["queries"]
    assert data["candidates"]
    assert data["pick_decision"]["task_type"] == "pick_download"
    assert data["job"]["bucket"] == "acquiring"
    assert (await client.get("/api/jobs/999")).status_code == 404


def _insert_pick_decision(dbp, job_id, choice="ABSTAIN", status="review"):
    return db.insert_decision(dbp, {
        "cache_key": f"pd-{uuid.uuid4().hex[:8]}", "task_type": "pick_download", "item_id": job_id,
        "choices": [
            {"id": "folder_0", "label": "u1: folder \"a\" — 2 files",
             "payload": {"kind": "folder", "username": "u1", "folder": "a",
                         "files": [{"name": "a\\f1.flac", "size": 10}]}},
            {"id": "manual", "label": "Search slskd myself", "payload": {"kind": "manual"}},
        ],
        "context": {"prompt": "want x"}, "result": {"choice": choice, "status": status, "samples": []},
        "distribution": {"folder_0": 0.4, "manual": 0.2, "ABSTAIN": 0.4},
        "provider": "chat", "model": "m", "choice": choice,
        "confidence": 0.4 if choice == "ABSTAIN" else 0.9,
        "status": status, "cached": False, "cost_usd": 0.0, "latency_ms": 1,
    })


async def test_mark_manual_override_marks_want_job_manual(client, dbp):
    job_id = make_job(dbp, prompt="want x", state="needs_review")
    dec_id = _insert_pick_decision(dbp, job_id)
    db.update_job(dbp, job_id, pick_decision_id=dec_id)

    resp = await client.post(f"/api/decisions/{dec_id}/override", json={"mark_manual": "1"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["override"] == "manual"
    assert db.get_job(dbp, job_id)["state"] == "manual"
    assert db.latest_override(dbp, job_id, "pick_download")["override"] == "manual"
    assert db.get_decision(dbp, dec_id)["status"] == "overridden"


async def test_pick_download_override_enqueues_choice_with_job_link(client, dbp, settings):
    settings.dry_run = False  # live mode: auto-enqueue allowed
    job_id = make_job(dbp, prompt="want x", state="needs_review")
    dec_id = _insert_pick_decision(dbp, job_id)
    db.update_job(dbp, job_id, pick_decision_id=dec_id)

    resp = await client.post(f"/api/decisions/{dec_id}/override", json={"choice": "folder_0"})
    assert resp.status_code == 200, resp.text
    job = db.get_job(dbp, job_id)
    assert job["state"] == "downloading"
    enq = [e for e in db.list_enqueues(dbp) if e["job_id"] == job_id]
    assert len(enq) == 1 and enq[0]["username"] == "u1"
    assert json.loads(enq[0]["files_json"]) == [{"name": "a\\f1.flac", "size": 10}]


async def test_force_rule_name_override_replans_destination(client, dbp, web_app, mock_provider, album_dir, settings):
    from app.pipeline import intake

    engine = web_app.state.engine
    script_engine(engine, mock_provider, {
        "classify": [[RawSample("anime", None, 0.95, "anime ed")]],
        "name_entity": [[RawSample(None, {"entity": "Orig Name"}, 0.95, "n")]],
        "pick_release": [[RawSample("mbid-1", None, 0.9, "mb")]],
    })
    (job_id,) = intake.scan_source(settings, dbp)
    resp = await client.post(f"/jobs/{job_id}/force_rule", data={"rule": "anime", "name": "Custom Name"},
                            follow_redirects=False)
    assert resp.status_code == 303
    ov = db.latest_override(dbp, job_id, "name_entity")
    assert ov and ov["override"] == "Custom Name"
    plan = json.loads(db.get_job(dbp, job_id)["plan_json"])
    assert plan["destination_rel"] == "Anime/Custom Name"


async def test_jobs_pages_render_with_want_flow(client, dbp):
    resp = await client.post("/api/jobs?wait=1", json={"prompt": "Vaundy fly away way out 2026 single"})
    job_id = resp.json()["job"]["id"]
    jobs_page = await client.get("/")
    assert jobs_page.status_code == 200
    assert "Vaundy fly away way out 2026 single" in jobs_page.text
    detail = await client.get(f"/jobs/{job_id}")
    assert detail.status_code == 200
    assert "Planned queries" in detail.text
    assert "Source selection" in detail.text
    search = await client.get("/search?q=vaundy")
    assert "Track as Job" in search.text
    assert 'action="/jobs"' in search.text
