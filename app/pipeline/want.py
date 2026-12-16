"""Want flow: plain-language prompt -> query plan -> slskd search -> pick -> enqueue.

A "want" is a job with a prompt (jobs.prompt, null = manual slskd grab). Its
acquisition stages run ahead of the enrich/import pipeline in runner.py:

    planning -> searching -> decided -> downloading -> discovered -> ...

- planning:   the generative `plan_queries` task turns the prompt into slskd
              query variants (stored in jobs.query_plan_json). Provider failure
              is non-fatal: a deterministic title-only fallback is used.
- searching:  every query variant is searched through slskd; responses are
              merged and deduped by (username, filename); per-query hit counts
              are kept for the UI pills.
- decided:    the `pick_download` decision chooses one source (best album
              folder / best single file / another collection / manual) from
              fixed choices; jobs.pick_decision_id links the decision row.
              Below threshold or ABSTAIN -> needs_review (existing flow).
- downloading: chosen files are enqueued via slskd with enqueues.job_id set;
              progress is derived from slskd /transfers/downloads. When every
              enqueued file completed, the job is pointed at the landed
              path in the complete dir and continues as `discovered`.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from pathlib import Path

from app import db
from app.decisions.engine import DecisionEngine
from app.decisions.schemas import ABSTAIN, APPLIED_STATUSES, Choice
from app.events import audit
from app.pipeline.state import is_japanese, parse_folder_hints, sanitize_component
from app.slskd import AUDIO_EXTS, SlskdClient
from app.trust import user_trust

ACQUISITION_STATES = {"planning", "searching", "decided", "downloading", "manual"}

MAX_QUERIES = 6
MAX_CANDIDATES_STORED = 100
MAX_FOLDER_CHOICES = 3
MAX_FILE_CHOICES = 3

PLAN_QUERIES_SCHEMA = {
    "type": "object",
    "properties": {
        "queries": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": MAX_QUERIES,
            "description": (
                "slskd search query variants, most promising first: title+artist, "
                "title alone, album name, artist alone, romanized and original-script "
                "Japanese forms when relevant"
            ),
        },
        "notes": {"type": "string"},
    },
    "required": ["queries"],
}

# Filler words stripped by the deterministic title-only fallback.
_FILLER = {
    "the", "a", "an", "song", "album", "single", "track", "ep", "by", "please",
    "want", "get", "me", "find", "download", "flac", "lossless", "new", "if",
    "possible", "any", "of", "it", "exists", "there", "has", "have", "some",
    "also", "just", "available",
}


def fallback_queries(prompt: str) -> list[str]:
    """Deterministic title-only fallback when the generative plan is unavailable."""
    words = [w for w in re.split(r"\s+", (prompt or "").strip()) if w]
    kept = []
    for w in words:
        k = w.strip(".,!?:;\"'")
        if k and k.lower() not in _FILLER:
            kept.append(k)
    title = " ".join(kept).strip()
    return [title or (prompt or "").strip()]


def _clean_queries(raw, prompt: str) -> list[str]:
    if isinstance(raw, dict):
        raw = raw.get("queries")
    queries: list[str] = []
    if isinstance(raw, list):
        for q in raw:
            if isinstance(q, str) and q.strip() and q.strip() not in queries:
                queries.append(q.strip())
    if not queries:
        queries = fallback_queries(prompt)
    return queries[:MAX_QUERIES]


def _basename(filename: str) -> str:
    return (filename or "").replace("/", "\\").split("\\")[-1]


def _folder_of(filename: str) -> str:
    parts = (filename or "").replace("/", "\\").split("\\")
    return parts[-2] if len(parts) >= 2 else ""


# --- job creation ---------------------------------------------------------------

def create_want_job(settings, db_path: Path, prompt: str) -> dict:
    """Register a want as a job in `planning` state (source path is a placeholder
    under the slskd complete dir until the download lands)."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("prompt is required")
    slug = sanitize_component(re.sub(r"[^a-z0-9]+", "-", prompt.lower()).strip("-") or "want")[:40]
    source = str(Path(settings.slskd_complete_dir) / "incoming" / f"{slug}-{uuid.uuid4().hex[:8]}")
    job_id = db.insert_job(
        db_path, prompt[:120], source, parse_folder_hints(prompt), prompt=prompt, state="planning"
    )
    if not job_id:
        job_id = db.get_job_by_source(db_path, source)["id"]
    audit(db_path, "want", "job_created", item_id=job_id, prompt=prompt)
    return db.get_job(db_path, job_id)


# --- planning -------------------------------------------------------------------

async def plan_queries_stage(settings, rules, engine: DecisionEngine, db_path: Path, job: dict) -> dict:
    """Turn the prompt into slskd query variants via the generative chat provider
    (choices=None, so it is NOT a fixed-choice decision). Stored in query_plan_json."""
    prompt = (job.get("prompt") or job["name"] or "").strip()
    scfg = rules.search_cfg()
    context = {
        "prompt": prompt,
        "japanese": is_japanese(prompt),
        "max_queries": MAX_QUERIES,
        "preferences": {
            "album_preferred": bool(scfg.get("album_preferred", True)),
            "prefer_lossless": bool(scfg.get("prefer_lossless", True)),
        },
    }
    res = await engine.decide(
        "plan_queries", None, context, item_id=job["id"], output_schema=PLAN_QUERIES_SCHEMA
    )
    queries: list[str] = []
    planned = False
    # Generative output: sample agreement is not a correctness signal (paraphrase
    # variance keeps it low), so accept any parseable GENERATED payload regardless
    # of status; fall back only on provider error / budget cap / ABSTAIN / garbage.
    if res.choice.startswith("GENERATED:"):
        try:
            value = json.loads(res.choice[len("GENERATED:"):])
        except json.JSONDecodeError:
            value = None
        raw = value.get("queries") if isinstance(value, dict) else value
        if isinstance(raw, list) and any(isinstance(q, str) and q.strip() for q in raw):
            queries = _clean_queries(value, prompt)
            planned = True
    if not planned:
        # provider error / budget cap / low confidence: non-fatal title-only fallback
        queries = fallback_queries(prompt)
        audit(db_path, "want", "plan_queries_fallback", item_id=job["id"], level="warning",
              provider=res.provider, status=res.status, queries=queries,
              note="generative plan unavailable; using title-only fallback")
    else:
        audit(db_path, "want", "plan_queries", item_id=job["id"], queries=queries,
              confidence=round(res.confidence, 3), provider=res.provider, model=res.model)
    plan = {"prompt": prompt, "queries": queries, "hits": {}, "fallback": not planned}
    db.update_job(db_path, job["id"], state="searching",
                  query_plan_json=json.dumps(plan, ensure_ascii=False))
    return db.get_job(db_path, job["id"])


# --- searching: run every variant, merge + dedupe by (username, filename) ------

_AUDIO = {e.lstrip(".") for e in AUDIO_EXTS}


async def search_stage(settings, rules, slskd: SlskdClient, engine: DecisionEngine,
                       db_path: Path, job: dict) -> dict:
    plan = json.loads(job.get("query_plan_json") or "{}")
    queries = plan.get("queries") or fallback_queries(plan.get("prompt") or job["name"])
    merged: dict[tuple[str, str], dict] = {}
    hits: dict[str, int] = {}

    sem = asyncio.Semaphore(3)  # slskd throttles bursts of parallel searches

    async def _one(q: str):
        for attempt in (1, 2):
            try:
                async with sem:
                    raw = await slskd.search(q)
                responses = raw.get("responses", [])
                return q, sum(len(r.get("files", [])) for r in responses), responses
            except Exception as exc:
                if attempt == 2:
                    audit(db_path, "want", "search_failed", item_id=job["id"], level="warning",
                          query=q, error=repr(exc))
                    return q, 0, []
                await asyncio.sleep(2.0)

    # queries run concurrently: sequential 45s polls would make a 6-query plan
    # take minutes
    for q, n, responses in await asyncio.gather(*[_one(q) for q in queries]):
        hits[q] = n
        for resp in responses:
            user = resp.get("username") or ""
            for f in resp.get("files", []):
                if (f.get("extension") or "").lstrip(".") not in _AUDIO:
                    continue
                key = (user, f.get("name") or "")
                cand = merged.get(key)
                if cand is None:
                    merged[key] = {
                        "username": user,
                        "filename": f.get("name") or "",
                        "name": _basename(f.get("name") or ""),
                        "folder": _folder_of(f.get("name") or ""),
                        "size": f.get("size", 0),
                        "length": f.get("length", 0),
                        "bitrate": f.get("bitrate", 0),
                        "extension": f.get("extension", ""),
                        "locked": bool(f.get("locked")),
                        "free_upload_slot": bool(resp.get("free_upload_slot")),
                        "upload_speed_kbps": resp.get("upload_speed_kbps", 0),
                        "queue_length": resp.get("queue_length", 0),
                        "locked_file_count": resp.get("locked_file_count", 0),
                        "queries": [q],
                    }
                elif q not in cand["queries"]:
                    cand["queries"].append(q)
    candidates = sorted(merged.values(), key=lambda c: (c["username"], c["filename"]))
    plan["hits"] = hits
    plan["candidate_count"] = len(candidates)
    plan["candidates"] = candidates[:MAX_CANDIDATES_STORED]
    db.update_job(db_path, job["id"], state="searching",
                  query_plan_json=json.dumps(plan, ensure_ascii=False))
    audit(db_path, "want", "search_completed", item_id=job["id"], queries=len(queries),
          hits=hits, candidates=len(candidates))
    return await pick_stage(settings, rules, slskd, engine, db_path, db.get_job(db_path, job["id"]))


# --- pick_download: fixed choices from the merged candidates ----------------------

def build_pick_choices(candidates: list[dict], trust: dict) -> list[Choice]:
    """Best album folder / best single file / other collections / manual.

    ABSTAIN is always added by the engine (mandatory, never selectable in the UI).
    """
    choices: list[Choice] = []
    groups: dict[tuple[str, str], list[dict]] = {}
    for c in candidates:
        groups.setdefault((c["username"], c["folder"]), []).append(c)
    folder_groups = [
        (k, files) for k, files in groups.items()
        if sum(1 for c in files if not c["locked"]) >= 2
    ]

    def group_score(kv) -> float:
        (user, _folder), files = kv
        unlocked = [c for c in files if not c["locked"]]
        if not unlocked:
            return -1e9
        exts = {c["extension"] for c in unlocked}
        lossless = 1.0 if exts and exts <= {"flac", "wav"} else 0.0
        avg_kbps = sum(c["bitrate"] for c in unlocked) / len(unlocked)
        t = float((trust.get(user) or {}).get("score", 0.0))
        head = files[0]
        return (
            3 * (1 if head["free_upload_slot"] else 0)
            + 2 * lossless
            + 0.002 * avg_kbps
            + 2 * t
            - 0.01 * head["queue_length"]
            + 0.5 * len(unlocked)
        )

    folder_groups.sort(key=group_score, reverse=True)
    for i, ((user, folder), files) in enumerate(folder_groups[:MAX_FOLDER_CHOICES]):
        unlocked = [c for c in files if not c["locked"]]
        exts = {c["extension"] for c in unlocked}
        lossless = "FLAC" if exts and exts <= {"flac", "wav"} else "lossy"
        avg = int(sum(c["bitrate"] for c in unlocked) / len(unlocked))
        label = f"{user}: folder \"{folder}\" — {len(unlocked)} files, {lossless}, ~{avg} kbps"
        choices.append(Choice(f"folder_{i}", label, {
            "kind": "folder", "username": user, "folder": folder,
            "files": [{"name": c["filename"], "size": c["size"]} for c in unlocked],
        }))

    singles = sorted(
        (c for c in candidates if not c["locked"]),
        key=lambda c: (c["extension"] in ("flac", "wav"), c["bitrate"], c["size"]),
        reverse=True,
    )
    for i, c in enumerate(singles[:MAX_FILE_CHOICES]):
        label = f"{c['username']}: {c['name']} ({c['extension']}, {c['bitrate']} kbps)"
        choices.append(Choice(f"file_{i}", label, {
            "kind": "file", "username": c["username"],
            "files": [{"name": c["filename"], "size": c["size"]}],
        }))

    choices.append(Choice("manual", "Search slskd myself — mark this want manual", {"kind": "manual"}))
    return choices


async def pick_stage(settings, rules, slskd: SlskdClient, engine: DecisionEngine,
                     db_path: Path, job: dict) -> dict:
    plan = json.loads(job.get("query_plan_json") or "{}")
    candidates = plan.get("candidates") or []
    scfg = rules.search_cfg()
    trust = user_trust(db_path, Path(settings.slskd_complete_dir))
    choices = build_pick_choices(candidates, trust)
    context = {
        "prompt": plan.get("prompt") or job.get("prompt"),
        "queries": plan.get("queries", []),
        "hit_counts": plan.get("hits", {}),
        "candidate_count": plan.get("candidate_count", len(candidates)),
        "preferences": {
            "album_preferred": bool(scfg.get("album_preferred", True)),
            "prefer_lossless": bool(scfg.get("prefer_lossless", True)),
            "min_mp3_kbps": int(scfg.get("min_mp3_kbps", 320)),
            "suspect_flac_kbps_below": int(scfg.get("suspect_flac_kbps", 500)),
        },
        "trust": {u: t["score"] for u, t in trust.items()},
        "choices": [
            {
                "id": c.id,
                "label": c.label,
                "username": c.payload.get("username"),
                "files": len(c.payload.get("files", [])),
                "kind": c.payload.get("kind"),
            }
            for c in choices
        ],
    }
    res = await engine.decide("pick_download", choices, context, item_id=job["id"])
    dec = db.latest_decision(db_path, job["id"], "pick_download")
    db.update_job(db_path, job["id"], pick_decision_id=dec["id"] if dec else None)
    audit(db_path, "want", "pick_download_decided", item_id=job["id"], choice=res.choice,
          confidence=round(res.confidence, 3), status=res.status,
          provider=res.provider, model=res.model)
    if res.status in APPLIED_STATUSES and res.choice != ABSTAIN:
        db.update_job(db_path, job["id"], state="decided")
        return await apply_pick(settings, slskd, db_path, db.get_job(db_path, job["id"]), dec, res.choice)
    db.update_job(db_path, job["id"], state="needs_review")
    audit(db_path, "want", "pick_needs_review", item_id=job["id"], level="warning",
          choice=res.choice, confidence=round(res.confidence, 3))
    return db.get_job(db_path, job["id"])


async def apply_pick(settings, slskd: SlskdClient, db_path: Path, job: dict,
                     decision: dict | None, choice_id: str) -> dict:
    """Apply a pick_download choice: enqueue the chosen files (job-linked) or go manual."""
    payload: dict = {}
    if decision:
        for c in json.loads(decision.get("choices_json") or "[]"):
            if c.get("id") == choice_id:
                payload = c.get("payload") or {}
                break
    if choice_id == "manual" or payload.get("kind") == "manual":
        db.update_job(db_path, job["id"], state="manual")
        audit(db_path, "want", "want_marked_manual", item_id=job["id"], choice=choice_id)
        return db.get_job(db_path, job["id"])

    files = [f for f in payload.get("files", []) if f.get("name")]
    if not files:
        # nothing enqueueable (e.g. every file locked): the want goes manual
        db.update_job(db_path, job["id"], state="manual")
        audit(db_path, "want", "pick_had_no_unlocked_files", item_id=job["id"],
              level="warning", choice=choice_id)
        return db.get_job(db_path, job["id"])

    username = payload.get("username") or ""
    if settings.dry_run and not settings.mock:
        # dry-run never starts real peer downloads on its own: the pick stays
        # "decided" and is enqueued once the app runs live (or via a deliberate
        # manual Download on /search)
        audit(db_path, "want", "enqueue_dry_run_skipped", item_id=job["id"],
              level="warning", username=username, files=len(files), choice=choice_id)
        return db.get_job(db_path, job["id"])
    try:
        await slskd.enqueue_downloads(username, files)
    except Exception as exc:
        db.update_job(db_path, job["id"], state="needs_review", error=repr(exc))
        audit(db_path, "want", "enqueue_failed", item_id=job["id"], level="error",
              username=username, error=repr(exc))
        return db.get_job(db_path, job["id"])

    plan = json.loads(job.get("query_plan_json") or "{}")
    db.insert_enqueue(db_path, plan.get("prompt") or job.get("prompt"), username, files,
                      job_id=job["id"])
    db.update_job(db_path, job["id"], state="downloading")
    audit(db_path, "want", "download_enqueued", item_id=job["id"], username=username,
          files=len(files), choice=choice_id, folder=payload.get("folder") or _folder_of(files[0]["name"]))
    return db.get_job(db_path, job["id"])


# --- download progress (derived from slskd /transfers/downloads) -------------------

def _job_enqueues(db_path: Path, job_id: int) -> list[dict]:
    out = []
    for e in db.list_enqueues(db_path):
        if e.get("job_id") == job_id:
            for f in json.loads(e.get("files_json") or "[]"):
                out.append({
                    "username": e["username"],
                    "filename": f.get("name") or f.get("filename") or "",
                    "size": f.get("size", 0),
                })
    return out


def _match_transfer(downloads: list[dict], username: str, filename: str) -> dict | None:
    base = _basename(filename)
    for entry in downloads or []:
        if username and entry.get("username") != username:
            continue
        for f in entry.get("files") or []:
            if _basename(f.get("filename") or "") == base:
                return {
                    "state": f.get("state") or entry.get("state") or "Unknown",
                    "bytes_transferred": f.get("bytes_transferred", 0) or 0,
                    "size": f.get("size", 0) or 0,
                }
    return None


def compute_progress(db_path: Path, downloads: list[dict], job: dict) -> dict | None:
    """Progress for a decided/downloading job, joined via enqueues.job_id."""
    if job.get("state") not in ("decided", "downloading"):
        return None
    enq = _job_enqueues(db_path, job["id"])
    if not enq:
        return None
    rows, completed, transferred = [], 0, 0
    total = sum(f["size"] for f in enq)
    for f in enq:
        m = _match_transfer(downloads, f["username"], f["filename"]) or {}
        state = m.get("state", "Unknown")
        if state == "Completed":
            completed += 1
        transferred += m.get("bytes_transferred", 0)
        rows.append({"filename": f["filename"], "state": state,
                     "bytes_transferred": m.get("bytes_transferred", 0)})
    return {
        "files": len(enq),
        "completed": completed,
        "pct": round(completed / len(enq), 3) if enq else 0.0,
        "transferred": transferred,
        "total": total,
        "rows": rows,
    }


async def download_progress(settings, slskd: SlskdClient, db_path: Path, job: dict) -> dict | None:
    if job.get("state") not in ("decided", "downloading"):
        return None
    try:
        downloads = await slskd.list_downloads()
    except Exception as exc:
        return {"files": len(_job_enqueues(db_path, job["id"])), "completed": 0, "pct": 0.0,
                "transferred": 0, "total": 0, "rows": [], "error": repr(exc)}
    return compute_progress(db_path, downloads, job)


async def refresh_download_state(settings, slskd: SlskdClient, db_path: Path, job: dict) -> dict:
    """When every enqueued file completed, point the job at the landed download
    (updated in place — no join-by-filename across tables) and continue as discovered."""
    if job.get("state") != "downloading":
        return job
    progress = await download_progress(settings, slskd, db_path, job)
    if not progress or progress.get("error"):
        return job
    if not progress["files"] or progress["completed"] != progress["files"]:
        return job
    complete = Path(settings.slskd_complete_dir)
    enq = _job_enqueues(db_path, job["id"])
    landed = [complete / f["filename"].replace("\\", "/") for f in enq]
    existing = [p for p in landed if p.exists()]
    if existing:
        common = Path(os.path.commonpath([str(p) for p in existing]))
        source = common if common.is_dir() else (common if len(existing) == 1 else common.parent)
    else:
        # mock mode has no real files on disk: use where slskd will place them
        source = (complete / enq[0]["filename"].replace("\\", "/")).parent
    source = str(source)
    # source_path is UNIQUE: if another job already tracks this landed path
    # (e.g. two wants grabbed the same folder), keep our own placeholder path
    clash = db.get_job_by_source(db_path, source)
    if clash and clash["id"] != job["id"]:
        db.update_job(db_path, job["id"], state="discovered")
        audit(db_path, "want", "download_landed", item_id=job["id"], source=source,
              files=len(enq), note="source_path already tracked by another job")
    else:
        db.update_job(db_path, job["id"], state="discovered", source_path=source)
        audit(db_path, "want", "download_landed", item_id=job["id"], source=source,
              files=len(enq))
    return db.get_job(db_path, job["id"])


# --- dispatcher -------------------------------------------------------------------

async def run_want_job(settings, rules, engine: DecisionEngine, slskd: SlskdClient,
                       db_path: Path, job_id: int) -> dict:
    """Advance a want job through the acquisition stages it is currently in."""
    job = db.get_job(db_path, job_id)
    if not job:
        raise ValueError(f"unknown job {job_id}")
    audit(db_path, "want", "want_run_started", item_id=job_id, state=job["state"])
    try:
        if job["state"] == "planning":
            job = await plan_queries_stage(settings, rules, engine, db_path, job)
        if job["state"] == "searching":
            job = await search_stage(settings, rules, slskd, engine, db_path, job)
        if job["state"] == "decided" and (settings.mock or not settings.dry_run):
            # a pick was applied while dry-run (enqueue skipped): apply it now
            dec = None
            if job.get("pick_decision_id"):
                dec = db.get_decision(db_path, job["pick_decision_id"])
            if dec:
                job = await apply_pick(settings, slskd, db_path,
                                       db.get_job(db_path, job_id), dec, dec["choice"])
        if job["state"] in ("decided", "downloading"):
            job = await refresh_download_state(settings, slskd, db_path, job)
    except Exception as exc:
        db.update_job(db_path, job_id, state="failed", error=repr(exc))
        audit(db_path, "want", "want_run_failed", item_id=job_id, level="error", error=repr(exc))
        raise
    return db.get_job(db_path, job_id)
