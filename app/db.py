from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    source_path TEXT NOT NULL UNIQUE,
    staging_path TEXT,
    state TEXT NOT NULL DEFAULT 'discovered',
    prompt TEXT,                        -- natural-language request; null = manual slskd grab
    query_plan_json TEXT,               -- plan_queries output for acquisition stages
    pick_decision_id INTEGER,           -- decision that picked the download source
    hints_json TEXT NOT NULL DEFAULT '{}',
    overrides_json TEXT NOT NULL DEFAULT '{}',
    plan_json TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);

CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cache_key TEXT NOT NULL UNIQUE,
    task_type TEXT NOT NULL,
    item_id INTEGER REFERENCES jobs(id),
    choices_json TEXT NOT NULL,
    context_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    distribution_json TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    choice TEXT NOT NULL,
    confidence REAL NOT NULL,
    status TEXT NOT NULL,               -- auto | review | overridden
    cached INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    prompt_sha256 TEXT,
    prompt_json TEXT,                   -- only populated when debug=true
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_decisions_item ON decisions(item_id);
CREATE INDEX IF NOT EXISTS idx_decisions_task ON decisions(task_type);

CREATE TABLE IF NOT EXISTS decision_overrides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    decision_id INTEGER REFERENCES decisions(id),
    job_id INTEGER REFERENCES jobs(id),
    task_type TEXT NOT NULL,
    original_choice TEXT,
    override TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_overrides_job ON decision_overrides(job_id);
CREATE INDEX IF NOT EXISTS idx_overrides_task ON decision_overrides(task_type);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    item_id INTEGER REFERENCES jobs(id),
    stage TEXT NOT NULL,
    level TEXT NOT NULL,
    event TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_events_item ON events(item_id);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);

CREATE TABLE IF NOT EXISTS mb_cache (
    key TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS enqueues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    job_id INTEGER REFERENCES jobs(id),
    query TEXT,
    username TEXT NOT NULL,
    files_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_enqueues_user ON enqueues(username);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    dry_run INTEGER NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}'
);
"""

_write_lock = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        _rename_legacy_items_table(conn)
        conn.executescript(SCHEMA)
        _add_missing_columns(conn)


def _rename_legacy_items_table(conn: sqlite3.Connection) -> None:
    """Pre-jobs databases kept everything in `items`. Rename it in place so
    existing DBs keep working (no data copy, ids preserved)."""
    tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "jobs" in tables or "items" not in tables:
        return
    try:
        conn.execute("ALTER TABLE items RENAME TO jobs")
        conn.execute("DROP INDEX IF EXISTS idx_items_state")
    except sqlite3.OperationalError:
        return


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    """Tiny migration shim: add columns introduced after a DB was created."""
    wanted = {
        "jobs": {"prompt": "TEXT", "query_plan_json": "TEXT", "pick_decision_id": "INTEGER"},
        "enqueues": {"job_id": "INTEGER"},
    }
    for table, columns in wanted.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, decl in columns.items():
            if name in existing:
                continue
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
            except sqlite3.OperationalError:
                continue


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


# --- jobs -------------------------------------------------------------------

def insert_job(
    db_path: Path,
    name: str,
    source_path: str,
    hints: dict,
    *,
    prompt: str | None = None,
    state: str = "discovered",
) -> int | None:
    with _write_lock, connect(db_path) as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO jobs"
            " (name, source_path, state, prompt, hints_json, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (name, source_path, state, prompt, _dump(hints), now_iso(), now_iso()),
        )
        return cur.lastrowid if cur.rowcount else None


def list_jobs(db_path: Path, state: str | None = None) -> list[dict]:
    q = "SELECT * FROM jobs"
    args: tuple = ()
    if state:
        q += " WHERE state=?"
        args = (state,)
    q += " ORDER BY id DESC"
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(q, args)]


def get_job(db_path: Path, job_id: int) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None


def get_job_by_source(db_path: Path, source_path: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE source_path=?", (source_path,)).fetchone()
        return dict(row) if row else None


def update_job(db_path: Path, job_id: int, **fields: Any) -> None:
    fields["updated_at"] = now_iso()
    cols = ", ".join(f"{k}=?" for k in fields)
    with _write_lock, connect(db_path) as conn:
        conn.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), job_id))


def delete_job(db_path: Path, job_id: int) -> dict[str, int]:
    """Remove one job and everything that points at it, in one transaction.

    Deletes its decisions, decision_overrides, events and enqueue rows first,
    then the job. Files on disk are deliberately untouched: staging, quarantine
    and the library keep whatever already landed there (the UI says so).

    Returns the per-table row counts; an empty dict means the job did not exist.
    """
    with _write_lock, connect(db_path) as conn:
        row = conn.execute("SELECT id FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            return {}
        counts: dict[str, int] = {}
        for table, column in (
            ("decision_overrides", "job_id"),
            ("decisions", "item_id"),
            ("events", "item_id"),
            ("enqueues", "job_id"),
        ):
            cur = conn.execute(f"DELETE FROM {table} WHERE {column}=?", (job_id,))
            counts[table] = cur.rowcount if cur.rowcount > 0 else 0
        conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        # `with connect(...)` commits here; any exception rolls the whole set back
        return counts


# --- decisions ---------------------------------------------------------------

def get_decision(db_path: Path, decision_id: int) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM decisions WHERE id=?", (decision_id,)).fetchone()
        return dict(row) if row else None


def get_decision_by_cache(db_path: Path, cache_key: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM decisions WHERE cache_key=?", (cache_key,)).fetchone()
        return dict(row) if row else None


def latest_decision(db_path: Path, item_id: int, task_type: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM decisions WHERE item_id=? AND task_type=? ORDER BY id DESC LIMIT 1",
            (item_id, task_type),
        ).fetchone()
        return dict(row) if row else None


def set_decision_status(db_path: Path, decision_id: int, status: str) -> None:
    """auto | review | overridden (a human resolved it)."""
    with _write_lock, connect(db_path) as conn:
        conn.execute("UPDATE decisions SET status=? WHERE id=?", (status, decision_id))


def insert_decision(db_path: Path, rec: dict) -> int:
    with _write_lock, connect(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO decisions
               (cache_key, task_type, item_id, choices_json, context_json, result_json,
                distribution_json, provider, model, choice, confidence, status, cached,
                cost_usd, latency_ms, prompt_sha256, prompt_json, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rec["cache_key"], rec["task_type"], rec.get("item_id"),
                _dump(rec["choices"]), _dump(rec["context"]), _dump(rec["result"]),
                _dump(rec["distribution"]), rec["provider"], rec["model"], rec["choice"],
                rec["confidence"], rec["status"], int(rec.get("cached", False)),
                rec.get("cost_usd", 0.0), rec.get("latency_ms", 0),
                rec.get("prompt_sha256"), rec.get("prompt_json"), now_iso(),
            ),
        )
        return cur.lastrowid


def list_decisions(
    db_path: Path,
    item_id: int | None = None,
    limit: int = 200,
    status: str | None = None,
) -> list[dict]:
    q = "SELECT * FROM decisions"
    where, args = [], []
    if item_id is not None:
        where.append("item_id=?")
        args.append(item_id)
    if status:
        where.append("status=?")
        args.append(status)
    if where:
        q += " WHERE " + " AND ".join(where)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(q, args)]


def count_decisions(db_path: Path, status: str) -> int:
    with connect(db_path) as conn:
        row = conn.execute("SELECT COUNT(*) AS n FROM decisions WHERE status=?", (status,)).fetchone()
        return int(row["n"])


def month_spend_usd(db_path: Path) -> float:
    month = now_iso()[:7]
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(cost_usd),0) AS s FROM decisions WHERE substr(created_at,1,7)=?",
            (month,),
        ).fetchone()
        return float(row["s"])


# --- decision overrides (human corrections -> eval set) -----------------------

def insert_override(
    db_path: Path,
    *,
    decision_id: int | None,
    job_id: int | None,
    task_type: str,
    original_choice: str | None,
    override: str,
) -> int:
    with _write_lock, connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO decision_overrides"
            " (decision_id, job_id, task_type, original_choice, override, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (decision_id, job_id, task_type, original_choice, override, now_iso()),
        )
        return cur.lastrowid


def list_overrides(db_path: Path, limit: int = 1000) -> list[dict]:
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM decision_overrides ORDER BY id DESC LIMIT ?", (limit,)
        )]


def latest_override(db_path: Path, job_id: int, task_type: str) -> dict | None:
    """Most recent human override for this job + task: it wins on every re-plan."""
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM decision_overrides WHERE job_id=? AND task_type=?"
            " ORDER BY id DESC LIMIT 1",
            (job_id, task_type),
        ).fetchone()
        return dict(row) if row else None


# --- events (audit log) --------------------------------------------------------

def insert_event(db_path: Path, item_id: int | None, stage: str, level: str, event: str, data: dict) -> int:
    with _write_lock, connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO events (ts, item_id, stage, level, event, data_json) VALUES (?,?,?,?,?,?)",
            (now_iso(), item_id, stage, level, event, _dump(data)),
        )
        return cur.lastrowid


def _event_filters(level: str | None, stage: str | None, item_id: int | None,
                   q: str | None) -> tuple[str, list]:
    where, args = [], []
    if level:
        where.append("level=?")
        args.append(level.upper())
    if stage:
        where.append("stage=?")
        args.append(stage)
    if item_id is not None:
        where.append("item_id=?")
        args.append(item_id)
    if q:
        where.append("(event LIKE ? OR data_json LIKE ?)")
        args.extend([f"%{q}%", f"%{q}%"])
    return (" WHERE " + " AND ".join(where)) if where else "", args


def list_events(
    db_path: Path,
    level: str | None = None,
    stage: str | None = None,
    item_id: int | None = None,
    q: str | None = None,
    limit: int = 500,
) -> list[dict]:
    clause, args = _event_filters(level, stage, item_id, q)
    sql = "SELECT * FROM events" + clause + " ORDER BY id DESC LIMIT ?"
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, [*args, limit])]


def count_events(db_path: Path, level: str | None = None, stage: str | None = None,
                 item_id: int | None = None, q: str | None = None) -> int:
    """Total rows matching the filters, so the log can page a bounded slice."""
    clause, args = _event_filters(level, stage, item_id, q)
    with connect(db_path) as conn:
        row = conn.execute("SELECT COUNT(*) AS n FROM events" + clause, args).fetchone()
        return int(row["n"] if row else 0)


def event_level_counts(db_path: Path, stage: str | None = None, item_id: int | None = None,
                       q: str | None = None) -> dict[str, int]:
    """Per-level totals for the whole filtered set — stable as the level chip changes."""
    clause, args = _event_filters(None, stage, item_id, q)
    with connect(db_path) as conn:
        rows = conn.execute("SELECT level, COUNT(*) AS n FROM events" + clause
                            + " GROUP BY level", args).fetchall()
    return {str(r["level"] or "").upper(): int(r["n"]) for r in rows}


def event_stages(db_path: Path) -> list[str]:
    """Every stage the table has ever recorded, for the log's stage dropdown."""
    with connect(db_path) as conn:
        rows = conn.execute("SELECT DISTINCT stage FROM events WHERE stage IS NOT NULL"
                            " ORDER BY stage").fetchall()
    return [str(r["stage"]) for r in rows]


def list_events_after(db_path: Path, after_id: int = 0, limit: int = 200) -> list[dict]:
    """Live-tail polling: events newer than after_id, oldest first."""
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM events WHERE id>? ORDER BY id ASC LIMIT ?", (after_id, limit)
        )]


# --- generic cache -------------------------------------------------------------

def cache_get(db_path: Path, key: str) -> Any | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT payload_json FROM mb_cache WHERE key=?", (key,)).fetchone()
        return json.loads(row["payload_json"]) if row else None


def cache_put(db_path: Path, key: str, payload: Any) -> None:
    with _write_lock, connect(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO mb_cache (key, payload_json, created_at) VALUES (?,?,?)",
            (key, _dump(payload), now_iso()),
        )


# --- enqueues (download provenance -> user trust) ------------------------------

def insert_enqueue(
    db_path: Path,
    query: str | None,
    username: str,
    files: list,
    job_id: int | None = None,
) -> int:
    with _write_lock, connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO enqueues (ts, job_id, query, username, files_json, created_at) VALUES (?,?,?,?,?,?)",
            (now_iso(), job_id, query, username, _dump(files), now_iso()),
        )
        return cur.lastrowid


def list_enqueues(db_path: Path, username: str | None = None) -> list[dict]:
    q = "SELECT * FROM enqueues"
    args: list = []
    if username:
        q += " WHERE username=?"
        args.append(username)
    q += " ORDER BY id DESC"
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(q, args)]


# --- runs ----------------------------------------------------------------------

def start_run(db_path: Path, dry_run: bool) -> int:
    with _write_lock, connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO runs (started_at, dry_run, summary_json) VALUES (?,?, '{}')",
            (now_iso(), int(dry_run)),
        )
        return cur.lastrowid


def finish_run(db_path: Path, run_id: int, summary: dict) -> None:
    with _write_lock, connect(db_path) as conn:
        conn.execute(
            "UPDATE runs SET finished_at=?, summary_json=? WHERE id=?",
            (now_iso(), _dump(summary), run_id),
        )
