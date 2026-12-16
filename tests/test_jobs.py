from __future__ import annotations

import sqlite3

from app import db

# pre-jobs schema: one `items` table, no job columns, enqueues without job_id
LEGACY_SCHEMA = """
CREATE TABLE items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    source_path TEXT NOT NULL UNIQUE,
    staging_path TEXT,
    state TEXT NOT NULL DEFAULT 'discovered',
    hints_json TEXT NOT NULL DEFAULT '{}',
    overrides_json TEXT NOT NULL DEFAULT '{}',
    plan_json TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_items_state ON items(state);
CREATE TABLE decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cache_key TEXT NOT NULL UNIQUE,
    task_type TEXT NOT NULL,
    item_id INTEGER REFERENCES items(id),
    choices_json TEXT NOT NULL,
    context_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    distribution_json TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    choice TEXT NOT NULL,
    confidence REAL NOT NULL,
    status TEXT NOT NULL,
    cached INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    prompt_sha256 TEXT,
    prompt_json TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE enqueues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    query TEXT,
    username TEXT NOT NULL,
    files_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
"""


def _tables(path) -> set[str]:
    with sqlite3.connect(str(path)) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _columns(path, table: str) -> set[str]:
    with sqlite3.connect(str(path)) as conn:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def test_job_helpers_roundtrip(tmp_path):
    path = tmp_path / "s.db"
    db.init_db(path)

    job_id = db.insert_job(path, "Album", "/complete/album", {"year": "2007"},
                           prompt="the new album", state="planning")
    assert job_id
    assert db.insert_job(path, "Album again", "/complete/album", {}) is None  # source_path is unique

    job = db.get_job(path, job_id)
    assert job["name"] == "Album" and job["state"] == "planning"
    assert job["prompt"] == "the new album"
    assert job["query_plan_json"] is None and job["pick_decision_id"] is None
    assert db.get_job_by_source(path, "/complete/album")["id"] == job_id

    db.update_job(path, job_id, state="downloading", query_plan_json='{"queries": ["a"]}',
                  pick_decision_id=7)
    job = db.get_job(path, job_id)
    assert job["state"] == "downloading"
    assert job["query_plan_json"] == '{"queries": ["a"]}'
    assert job["pick_decision_id"] == 7
    assert job["updated_at"] >= job["created_at"]

    assert [j["id"] for j in db.list_jobs(path)] == [job_id]
    assert db.list_jobs(path, state="imported") == []
    assert db.get_job(path, 999) is None


def test_enqueues_carry_job_id(tmp_path):
    path = tmp_path / "s.db"
    db.init_db(path)
    job_id = db.insert_job(path, "Album", "/complete/album", {})

    db.insert_enqueue(path, "query", "user", [{"filename": "a\\b.flac"}], job_id=job_id)
    db.insert_enqueue(path, None, "manual-user", [])
    rows = db.list_enqueues(path)
    assert [r["job_id"] for r in rows] == [None, job_id]


def test_init_db_migrates_legacy_items_table(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(str(path)) as conn:
        conn.executescript(LEGACY_SCHEMA)
        conn.execute(
            "INSERT INTO items (name, source_path, state, created_at, updated_at)"
            " VALUES ('Old Album', '/complete/old', 'imported', '2024-01-01', '2024-01-01')"
        )
        conn.execute(
            "INSERT INTO decisions (cache_key, task_type, item_id, choices_json, context_json,"
            " result_json, distribution_json, provider, model, choice, confidence, status, created_at)"
            " VALUES ('k1', 'classify', 1, '[]', '{}', '{}', '{}', 'chat', 'm', 'artist_album', 1.0, 'auto', '2024-01-01')"
        )
        conn.execute(
            "INSERT INTO enqueues (ts, username, files_json, created_at)"
            " VALUES ('2024-01-01', 'user', '[]', '2024-01-01')"
        )

    db.init_db(path)

    assert "jobs" in _tables(path) and "items" not in _tables(path)
    assert {"prompt", "query_plan_json", "pick_decision_id"} <= _columns(path, "jobs")
    assert "job_id" in _columns(path, "enqueues")
    assert "decision_overrides" in _tables(path)

    job = db.get_job(path, 1)
    assert job["name"] == "Old Album" and job["state"] == "imported"
    # ids are preserved: the old decision row still points at the migrated job
    assert db.list_decisions(path)[0]["item_id"] == 1
    assert db.list_enqueues(path)[0]["job_id"] is None

    db.init_db(path)  # idempotent
    assert len(db.list_jobs(path)) == 1


def test_init_db_migration_survives_partial_schema(tmp_path):
    """A DB that already has some of the new columns must not fail on re-init."""
    path = tmp_path / "half.db"
    with sqlite3.connect(str(path)) as conn:
        conn.executescript(LEGACY_SCHEMA)
        conn.execute("ALTER TABLE enqueues ADD COLUMN job_id INTEGER")
        conn.execute("ALTER TABLE items ADD COLUMN prompt TEXT")
    db.init_db(path)
    assert "prompt" in _columns(path, "jobs")
    assert "job_id" in _columns(path, "enqueues")
