"""UI v2 router: the four-tab shell rendered from the `items`/`jobs` DB.

This module is deliberately self-contained so it can be mounted on a fresh
FastAPI app (see ``scripts/preview_ui.py``) before it replaces the v1 routes in
``app/web/app.py``. It never mutates state: every POST-shaped control in the
templates is a preview stub, and all data comes from ``app.db``.

Mock mode (``SOULMATE_MOCK=1``) makes the screens deterministic and offline:
search results come from ``app.mock.MOCK_SEARCHES`` and a seeded DB supplies
jobs, review decisions and events.

Layout/design source of truth: docs/UI-SPEC-v2.md.
Backend contract: docs/BACKEND-ALIGNMENT.md.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import yaml
from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app import __version__, db, mock as mockmod
from app.rules import Rules, load_rules
from app.settings import Settings, get_settings
from app.slskd import rank_results
from app.trust import user_trust

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"

templates = Jinja2Templates(directory=TEMPLATES_DIR)
router = APIRouter()

# Canonical task labels (docs/BACKEND-ALIGNMENT.md §4).
# app/labels.py exists on main but not yet on this branch: import it when
# present so the merged app shares one map, and keep a local fallback until then.
try:
    from app.labels import TASK_LABELS as LABELS
except ImportError:  # pragma: no cover - replaced by the import after merge
    LABELS = {
        "rank_search": "Search pick",
        "pick_download": "Source selection",
        "pick_release": "Metadata match",
        "classify": "Folder rule",
        "name_entity": "Folder name",
        "romanize": "Romanization",
        "lyrics_match": "Lyrics match",
    }

STATE_LABELS = {
    "planning": "Planning",
    "searching": "Searching",
    "decided": "Decided",
    "downloading": "Downloading",
    "discovered": "Discovered",
    "staged": "Staged",
    "planned": "Planned",
    "needs_review": "Needs Review",
    "approved": "Approved",
    "imported": "Imported",
    "quarantined": "Quarantined",
    "failed": "Failed",
    "manual": "Manual",
}

STATE_TONES = {
    "imported": "ok",
    "approved": "info",
    "planned": "info",
    "needs_review": "warn",
    "failed": "bad",
    "quarantined": "bad",
    "planning": "info",
    "searching": "info",
    "decided": "info",
    "downloading": "info",
    "staged": "info",
    "discovered": "muted",
    "manual": "muted",
}

# Jobs filter buckets: state groups from docs/BACKEND-ALIGNMENT.md §1.
BUCKETS: list[tuple[str, set[str] | None]] = [
    ("All", None),
    ("Acquiring", {"planning", "searching", "decided", "downloading", "discovered", "staged", "manual"}),
    ("Needs Review", {"needs_review"}),
    ("Ready to Import", {"planned", "approved"}),
    ("Failed", {"failed", "quarantined"}),
    ("Imported", {"imported"}),
]


# --- request plumbing ---------------------------------------------------------


def _settings_for(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if isinstance(settings, Settings) else get_settings()


def _rules_for(request: Request, settings: Settings) -> Rules:
    rules = getattr(request.app.state, "rules", None)
    if isinstance(rules, Rules):
        return rules
    path = settings.rules_path if settings.rules_path.exists() else ROOT / "config" / "rules.example.yaml"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    return _load_rules(str(path), mtime)


@lru_cache(maxsize=4)
def _load_rules(path: str, _mtime: float) -> Rules:
    return load_rules(Path(path))


def _is_mock(settings: Settings) -> bool:
    return bool(settings.mock or mockmod.enabled())


# --- small value helpers ------------------------------------------------------


def _json(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _truncate(text: str | None, length: int = 64) -> str:
    text = (text or "").strip()
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def _basename(value: str | None) -> str:
    return (value or "").rstrip("/").split("/")[-1]


def _clean_name(name: str) -> str:
    cleaned = re.sub(r"[\[{][^\]}]*[\]}]", " ", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_")
    return cleaned or (name or "Untitled")


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _clock(value: str | None) -> str:
    parsed = _parse_ts(value)
    return parsed.strftime("%m-%d %H:%M:%S") if parsed else (value or "")[5:19]


def _ago(value: str | None) -> str:
    parsed = _parse_ts(value)
    if not parsed:
        return "—"
    seconds = max(0, int((datetime.now(timezone.utc) - parsed).total_seconds()))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _state_label(state: str) -> str:
    return STATE_LABELS.get(state, (state or "unknown").replace("_", " ").title())


def _state_tone(state: str) -> str:
    return STATE_TONES.get(state, "muted")


def _task_label(task: str) -> str:
    return LABELS.get(task, (task or "decision").replace("_", " ").title())


def _bucket_for(state: str) -> str:
    for name, states in BUCKETS:
        if states and state in states:
            return name
    return "All"


# --- pipeline ----------------------------------------------------------------


def _pipeline_steps(state: str) -> list[dict]:
    """Acq · Enr · Imp dots for one job row."""
    acq = "pending"
    if state in {"planning", "searching", "decided", "downloading"}:
        acq = "active"
    elif state in {"staged", "planned", "needs_review", "approved", "imported", "failed", "quarantined"}:
        acq = "done"
    elif state in {"discovered", "manual"}:
        acq = "dim"

    enr, imp = "pending", "pending"
    if state == "staged":
        enr = "active"
    elif state in {"planned", "approved"}:
        enr, imp = "done", "ready"
    elif state == "needs_review":
        enr = "review"
    elif state == "imported":
        enr, imp = "done", "done"
    elif state in {"failed", "quarantined"}:
        enr = "failed"

    titles = {
        "done": "complete",
        "active": "in progress",
        "review": "needs review",
        "failed": "failed",
        "ready": "ready to import",
        "dim": "not tracked",
        "pending": "pending",
    }
    tones = {
        "done": "ok",
        "active": "info",
        "review": "warn",
        "failed": "bad",
        "ready": "info",
        "dim": "muted",
        "pending": "muted",
    }
    return [
        {"key": "acq", "label": "Acq", "status": status, "tone": tones[status],
         "title": f"Acquisition: {titles[status]}"}
        for status in (acq,)
    ] + [
        {"key": "enr", "label": "Enr", "status": status, "tone": tones[status],
         "title": f"Enrichment: {titles[status]}"}
        for status in (enr,)
    ] + [
        {"key": "imp", "label": "Imp", "status": status, "tone": tones[status],
         "title": f"Import: {titles[status]}"}
        for status in (imp,)
    ]


# --- job view models ----------------------------------------------------------


def _plan_parts(row: dict) -> tuple[dict, dict]:
    hints = _json(row.get("hints_json"), {}) or {}
    plan = _json(row.get("plan_json"), {}) or {}
    return (hints if isinstance(hints, dict) else {}, plan if isinstance(plan, dict) else {})


def _job_title(row: dict, plan: dict) -> str:
    release = ((plan.get("metadata") or {}).get("release") or {}) if isinstance(plan.get("metadata"), dict) else {}
    entity = (plan.get("entity") or {}).get("entity") if isinstance(plan.get("entity"), dict) else None
    title = release.get("title") or entity or _basename(plan.get("destination_rel")) or plan.get("destination_dir")
    if title:
        return str(title)
    return _truncate(_clean_name(row.get("name", "")), 72)


def _job_subtitle(row: dict, plan: dict, tracks: int) -> str:
    bits: list[str] = []
    if tracks:
        bits.append(f"{tracks} track" + ("" if tracks == 1 else "s"))
    elif plan:
        bits.append("no files planned")
    else:
        bits.append("no plan")

    prompt = row.get("prompt")
    if prompt:
        bits.append(f'from "{_truncate(prompt, 44)}"')
    else:
        origin = _basename(row.get("source_path"))
        bits.append(f'from "{_truncate(origin, 44)}"')
    hints = _json(row.get("hints_json"), {}) or {}
    peer = hints.get("peer") if isinstance(hints, dict) else None
    if peer:
        bits.append(f"peer: {peer}")
    return " · ".join(bits)


def _job_view(row: dict, settings: Settings, rules: Rules) -> dict:
    hints, plan = _plan_parts(row)
    state = (row.get("state") or "").lower()
    files = plan.get("files") or []
    tracks = len(files) if isinstance(files, list) else 0
    metadata = plan.get("metadata") if isinstance(plan.get("metadata"), dict) else {}
    release = (metadata.get("release") or {}) if isinstance(metadata.get("release"), dict) else {}
    facts = [
        str(value)
        for value in (hints.get("catalog"), hints.get("year"), hints.get("format"), _basename(row.get("source_path")))
        if value
    ]
    if release.get("date"):
        facts.insert(2 if len(facts) > 2 else len(facts), str(release["date"])[:4])
    action = None
    if state == "needs_review":
        action = {"kind": "review", "label": "Review"}
    elif state in {"planned", "approved"}:
        action = {"kind": "import", "label": "Preview Import" if settings.dry_run else "Import"}
    elif state in {"failed", "quarantined"}:
        action = {"kind": "retry", "label": "Retry"}
    return {
        "id": row["id"],
        "name": row.get("name") or "",
        "state": state,
        "state_label": _state_label(state),
        "state_tone": _state_tone(state),
        "bucket": _bucket_for(state),
        "title": _job_title(row, plan),
        "subtitle": _job_subtitle(row, plan, tracks),
        "facts": " · ".join(dict.fromkeys(facts)),
        "tracks": tracks,
        "pipeline": _pipeline_steps(state),
        "updated": _ago(row.get("updated_at")),
        "error": row.get("error"),
        "action": action,
        "prompt": row.get("prompt"),
        "source_path": row.get("source_path"),
        "has_plan": bool(plan),
    }


def _routing_fields(row: dict, plan: dict) -> dict[str, str]:
    hints, _ = _plan_parts(row)
    metadata = plan.get("metadata") if isinstance(plan.get("metadata"), dict) else {}
    release = (metadata.get("release") or {}) if isinstance(metadata.get("release"), dict) else {}
    files = plan.get("files") if isinstance(plan.get("files"), list) else []
    tags = (files[0].get("tags") or {}) if files and isinstance(files[0], dict) else {}
    entity = (plan.get("entity") or {}).get("entity") if isinstance(plan.get("entity"), dict) else None
    values = {
        "artist": tags.get("artist") or "",
        "album": release.get("title") or tags.get("album") or "",
        "title": tags.get("title") or "",
        "game_title": entity or "",
        "series": entity or "",
        "year": str(hints.get("year") or (release.get("date") or "")[:4] or ""),
        "catalog": str(hints.get("catalog") or ""),
        "format": str(hints.get("format") or ""),
    }
    return {key: str(value) for key, value in values.items() if value}


class _SafeFields(dict):
    def __missing__(self, key: str) -> str:  # keep unknown placeholders visible
        return "{" + key + "}"


def _render_dir(pattern: str, fields: dict[str, str]) -> str:
    try:
        return pattern.format_map(_SafeFields(fields))
    except (KeyError, IndexError, ValueError):
        return pattern


# --- decisions ----------------------------------------------------------------


def _decision_view(row: dict, samples: int) -> dict:
    choices = _json(row.get("choices_json"), []) or []
    distribution = _json(row.get("distribution_json"), {}) or {}
    result = _json(row.get("result_json"), {}) or {}
    raw_samples = result.get("samples") if isinstance(result, dict) else None
    total = max(int(samples or 0), len(raw_samples or []), 1)

    options: list[dict] = []
    for choice in choices:
        cid = choice.get("id") if isinstance(choice, dict) else str(choice)
        label = (choice.get("label") if isinstance(choice, dict) else str(choice)) or cid
        if not cid or str(cid).upper() == "ABSTAIN":
            continue
        options.append(_option_view(str(cid), str(label), distribution, total))
    for cid, pct in distribution.items():
        if str(cid).upper() == "ABSTAIN" or any(o["id"] == cid for o in options):
            continue
        options.append(_option_view(str(cid), str(cid), distribution, total))
    options.sort(key=lambda o: (-o["pct"], o["label"]))

    abstain_pct = sum(float(pct or 0) for cid, pct in distribution.items() if str(cid).upper() == "ABSTAIN")
    if not abstain_pct and str(row.get("choice", "")).upper() == "ABSTAIN":
        abstain_pct = 1.0
    abstain = None
    if abstain_pct > 0:
        abstain = {
            "pct": abstain_pct,
            "pct_label": f"{round(abstain_pct * 100)}%",
            "votes": f"{round(abstain_pct * total)}/{total}",
            "bar_pct": max(1, min(100, round(abstain_pct * 100))),
        }

    rationale = ""
    if isinstance(result, dict):
        rationale = str(result.get("rationale") or "")
        for sample in raw_samples or []:
            if isinstance(sample, dict) and sample.get("rationale"):
                rationale = rationale or str(sample["rationale"])
                break

    detail = {
        "id": row.get("id"),
        "task_type": row.get("task_type"),
        "choice": row.get("choice"),
        "confidence": row.get("confidence"),
        "status": row.get("status"),
        "provider": row.get("provider"),
        "model": row.get("model"),
        "distribution": distribution,
        "rationale": rationale,
        "cost_usd": row.get("cost_usd"),
        "latency_ms": row.get("latency_ms"),
        "cached": bool(row.get("cached")),
    }
    raw_choice = str(row.get("choice") or "")
    return {
        "id": row.get("id"),
        "task": row.get("task_type") or "",
        "task_label": _task_label(row.get("task_type") or ""),
        "choice": "Unsure" if raw_choice.upper() == "ABSTAIN" else raw_choice,
        "confidence": float(row.get("confidence") or 0.0),
        "confidence_pct": f"{round(float(row.get('confidence') or 0.0) * 100)}%",
        "status": row.get("status"),
        "provider": row.get("provider"),
        "model": row.get("model"),
        "cost": f"${float(row.get('cost_usd') or 0):.4f}",
        "latency": f"{int(row.get('latency_ms') or 0)} ms",
        "cached": bool(row.get("cached")),
        "samples": total,
        "rationale": rationale,
        "options": options,
        "abstain": abstain,
        "created": _ago(row.get("created_at")),
        "json": json.dumps(detail, indent=2, ensure_ascii=False),
    }


def _option_view(cid: str, label: str, distribution: dict, total: int) -> dict:
    pct = float(distribution.get(cid, 0.0) or 0.0)
    return {
        "id": cid,
        "label": label or cid,
        "pct": pct,
        "pct_label": f"{round(pct * 100)}%",
        "votes": f"{round(pct * total)}/{total}",
        "bar_pct": max(1, min(100, round(pct * 100))),
        "path": "",
    }


def _all_decisions(db_path: Path, item_id: int | None = None, limit: int = 500) -> list[dict]:
    if not db_path.exists():
        return []
    return db.list_decisions(db_path, item_id=item_id, limit=limit)


# --- shell context ------------------------------------------------------------


def _review_rows(db_path: Path) -> list[dict]:
    return [d for d in _all_decisions(db_path) if d.get("status") == "review"]


def _model_pill(settings: Settings, rules: Rules, mock: bool) -> str:
    if mock:
        return "mock-model"
    provider = (rules.provider_order() or ["mistral_chat"])[0]
    return {
        "mistral_chat": settings.mistral_model,
        "systemone": settings.systemone_model or "systemone",
        "jev": settings.jev_model,
    }.get(provider) or "unconfigured"


def _shell(request: Request) -> dict:
    settings = _settings_for(request)
    rules = _rules_for(request, settings)
    mock = _is_mock(settings)
    spend = db.month_spend_usd(settings.db_path) if settings.db_path.exists() else 0.0
    cap = float(rules.budget_usd_monthly or settings.budget_usd_monthly or 0.0)
    review_rows = _review_rows(settings.db_path)
    enqueues = db.list_enqueues(settings.db_path) if settings.db_path.exists() else []
    if mock:
        slskd_state, slskd_label = "mock", "mock"
    elif settings.slskd_api_key:
        slskd_state, slskd_label = "configured", "configured"
    else:
        slskd_state, slskd_label = "unreachable", "unreachable"
    return {
        "settings": settings,
        "rules": rules,
        "mock": mock,
        "dry_run": settings.dry_run,
        "spend": spend,
        "spend_label": _money(spend),
        "cap": cap,
        "cap_label": _money(cap),
        "model": _model_pill(settings, rules, mock),
        "review_count": len(review_rows),
        "queue_count": len(enqueues),
        "version": __version__,
        "slskd_state": slskd_state,
        "slskd_label": slskd_label,
    }


def _nav(page: str, review_count: int) -> list[dict]:
    items = [
        ("jobs", "Jobs", "/", "jobs"),
        ("search", "Search", "/search", "search"),
        ("review", "Review", "/review", "review"),
        ("system", "System", "/system", "system"),
    ]
    nav = []
    for key, label, href, icon in items:
        active = page == key or (key == "system" and page == "system-log")
        nav.append({
            "key": key,
            "label": label,
            "href": href,
            "icon": icon,
            "active": active,
            "badge": review_count if key == "review" and review_count else None,
        })
    return nav


def _render(request: Request, template: str, *, page: str, title: str,
            status_code: int = 200, **extra: Any) -> HTMLResponse:
    context = _shell(request)
    context.update(page=page, page_title=title, nav_items=_nav(page, context["review_count"]))
    context.update(extra)
    return templates.TemplateResponse(request, template, context, status_code=status_code)


# --- jobs ---------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse, name="v2_jobs")
async def jobs_page(
    request: Request,
    state: str | None = Query(None),
) -> HTMLResponse:
    shell = _shell(request)
    settings = shell["settings"]
    rules = shell["rules"]
    rows = db.list_items(settings.db_path) if settings.db_path.exists() else []
    jobs = [_job_view(row, settings, rules) for row in rows]
    counts = {name: len(jobs) if states is None else sum(1 for job in jobs if job["state"] in states)
              for name, states in BUCKETS}
    active = state if state in counts else "All"
    visible = jobs if active == "All" else [job for job in jobs if job["bucket"] == active]
    filters = [
        {"name": name, "count": counts[name], "active": name == active, "href": "/" if name == "All" else f"/?state={name.replace(' ', '%20')}"}
        for name, _states in BUCKETS
    ]
    return _render(
        request, "v2/jobs.html", page="jobs", title="Jobs",
        jobs=visible, total=len(jobs), filters=filters, active_filter=active,
    )


@router.get("/jobs/{job_id}", response_class=HTMLResponse, name="v2_job_detail")
async def job_detail(request: Request, job_id: int) -> HTMLResponse:
    shell = _shell(request)
    settings = shell["settings"]
    rules = shell["rules"]
    row = db.get_item(settings.db_path, job_id) if settings.db_path.exists() else None
    if not row:
        return _render(request, "v2/not_found.html", page="jobs", title="Job not found", status_code=404)

    job = _job_view(row, settings, rules)
    hints, plan = _plan_parts(row)
    files = plan.get("files") if isinstance(plan.get("files"), list) else []
    metadata = plan.get("metadata") if isinstance(plan.get("metadata"), dict) else {}
    release = (metadata.get("release") or {}) if isinstance(metadata.get("release"), dict) else {}
    overrides = _json(row.get("overrides_json"), {}) or {}

    acquisition = _acquisition_view(row, plan, settings)
    enrich = {
        "import_mode": str(rules.raw.get("import_mode") or "move"),
        "dry_run": settings.dry_run,
        "metadata": {
            "title": release.get("title") or "—",
            "id": release.get("id") or "—",
            "date": release.get("date") or "—",
        } if release else None,
        "romanization": plan.get("romanized") if isinstance(plan.get("romanized"), dict) else None,
        "lyrics": _lyrics_summary(plan, files),
        "destination": plan.get("destination_dir") or plan.get("destination_rel") or "",
        "rule": overrides.get("classify") or plan.get("rule") or "",
        "folder_name": _basename(plan.get("destination_rel")) or _basename(plan.get("destination_dir")),
        "overrides": overrides,
        "files": _file_rows(files),
        "file_overflow": max(0, len(files) - 120),
        "routing_options": [{"id": r.id, "dir": r.dir, "description": r.description} for r in rules.routing],
    }
    decisions = [_decision_view(d, settings.samples) for d in _all_decisions(settings.db_path, item_id=job_id)]
    events = [_event_view(e) for e in db.list_events(settings.db_path, item_id=job_id, limit=200)]
    events.reverse()

    return _render(
        request, "v2/job_detail.html", page="jobs", title=job["title"],
        job=job, hints=hints, acquisition=acquisition, enrich=enrich,
        decisions=decisions, events=events,
    )


def _acquisition_view(row: dict, plan: dict, settings: Settings) -> dict:
    prompt = row.get("prompt")
    query_plan = _json(row.get("query_plan_json"), None) or plan.get("query_plan") or plan.get("queries")
    variants: list[dict] = []
    derived = False
    if isinstance(query_plan, list):
        for item in query_plan:
            if isinstance(item, dict):
                variants.append({
                    "query": item.get("query") or item.get("q") or str(item),
                    "hits": item.get("hits"),
                })
            else:
                variants.append({"query": str(item), "hits": None})
    elif _is_mock(settings) and not prompt:
        derived = True
        variants = [{"query": value, "hits": None} for value in _query_variants(row.get("name") or "")]
    return {
        "prompt": prompt,
        "manual": not prompt,
        "variants": variants,
        "derived": derived,
        "source": None,
        "source_note": "No source-selection decision recorded for this job.",
    }


def _query_variants(name: str) -> list[str]:
    cleaned = re.sub(r"[\[{][^\]}]*[\]}]", " ", name)
    cleaned = re.sub(r"\(\s*(19|20)\d{2}([.\-/]\d{1,2}){0,2}\s*\)", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_")
    words = cleaned.split()
    candidates = [cleaned, " ".join(words[:4]), " ".join(words[:2])]
    seen: list[str] = []
    for candidate in candidates:
        candidate = candidate.strip()
        if candidate and candidate not in seen:
            seen.append(candidate)
    return seen[:3]


def _lyrics_summary(plan: dict, files: list) -> dict | None:
    matched = sum(1 for f in files if isinstance(f, dict) and f.get("has_lyrics"))
    lyrics = plan.get("lyrics") if isinstance(plan.get("lyrics"), dict) else {}
    if not files and not lyrics:
        return None
    return {
        "matched": matched,
        "total": len(files),
        "label": f"{matched} of {len(files)} tracks" if files else "—",
        "entries": len(lyrics),
    }


def _file_rows(files: list) -> list[dict]:
    rows = []
    for file in files[:120]:
        if not isinstance(file, dict):
            continue
        src = str(file.get("src") or "")
        dst = str(file.get("dst") or file.get("dst_rel") or "")
        rows.append({
            "src": src,
            "dst": dst,
            "src_name": _basename(src),
            "dst_rel": file.get("dst_rel") or dst,
            "tags": file.get("tags") or {},
            "has_lyrics": bool(file.get("has_lyrics")),
        })
    return rows


def _event_view(row: dict) -> dict:
    data = _json(row.get("data_json"), {}) or {}
    if not isinstance(data, dict):
        data = {"value": data}
    level = str(row.get("level") or "INFO").upper()
    summary = ", ".join(f"{key}={_truncate(str(value), 28)}" for key, value in list(data.items())[:3])
    return {
        "id": row.get("id"),
        "ts": row.get("ts"),
        "time": _clock(row.get("ts")),
        "level": level,
        "level_tone": {"INFO": "info", "WARNING": "warn", "WARN": "warn", "ERROR": "bad", "DEBUG": "muted"}.get(level, "muted"),
        "stage": row.get("stage") or "—",
        "job": row.get("item_id"),
        "event": row.get("event") or "—",
        "summary": summary or "—",
        "json": json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True),
    }


# --- review -------------------------------------------------------------------


@router.get("/review", response_class=HTMLResponse, name="v2_review")
async def review_page(request: Request, task: str | None = Query(None)) -> HTMLResponse:
    shell = _shell(request)
    settings = shell["settings"]
    rules = shell["rules"]
    rows = _review_rows(settings.db_path)
    jobs_by_id: dict[int, dict] = {}
    for row in db.list_items(settings.db_path) if settings.db_path.exists() else []:
        jobs_by_id[row["id"]] = row

    counts: dict[str, int] = {}
    for decision in rows:
        counts[decision["task_type"]] = counts.get(decision["task_type"], 0) + 1

    active_task = task if task in counts else "All"
    visible = rows if active_task == "All" else [d for d in rows if d["task_type"] == active_task]
    cards = [
        _review_card(decision, jobs_by_id.get(decision.get("item_id")), settings, rules, shell["spend"], shell["cap"])
        for decision in visible
    ]
    filters = [{"value": "All", "label": "All decisions", "count": len(rows), "active": active_task == "All"}]
    for value in LABELS:
        if counts.get(value):
            filters.append({"value": value, "label": LABELS[value], "count": counts[value], "active": active_task == value})

    return _render(
        request, "v2/review.html", page="review", title="Review",
        cards=cards, filters=filters, active_task=active_task, total=len(rows),
    )


def _review_card(row: dict, job_row: dict | None, settings: Settings, rules: Rules,
                 spend: float, cap: float) -> dict:
    decision = _decision_view(row, settings.samples)
    plan = _plan_parts(job_row)[1] if job_row else {}
    fields = _routing_fields(job_row, plan) if job_row else {}
    for option in decision["options"]:
        rule = next((r for r in rules.routing if r.id == option["id"]), None)
        if rule:
            option["path"] = _render_dir(rule.dir, fields)
        elif row.get("task_type") == "name_entity":
            option["path"] = option["label"]
        for choice in _json(row.get("choices_json"), []) or []:
            if isinstance(choice, dict) and choice.get("id") == option["id"] and choice.get("destination"):
                option["path"] = str(choice["destination"])

    threshold = rules.task_policy(str(row.get("task_type") or ""), settings.samples).threshold
    confidence = float(row.get("confidence") or 0.0)
    if cap > 0 and spend >= cap:
        reason, tone = "Budget cap", "bad"
    elif str(row.get("choice") or "").upper() == "ABSTAIN":
        reason, tone = "Model unsure", "warn"
    elif confidence < threshold:
        reason, tone = "Below threshold", "warn"
    else:
        reason, tone = "Flagged for review", "info"

    job_view = _job_view(job_row, settings, rules) if job_row else None
    return {
        **decision,
        "reason": reason,
        "reason_tone": tone,
        "job_id": row.get("item_id"),
        "job_title": job_view["title"] if job_view else "Unlinked decision",
        "job_facts": job_view["facts"] if job_view else "",
        "job_href": f"/jobs/{row.get('item_id')}" if row.get("item_id") else "",
        "threshold_pct": f"{round(threshold * 100)}%",
        "show_mark_manual": row.get("task_type") == "pick_download",
    }


# --- search -------------------------------------------------------------------


@router.get("/search", response_class=HTMLResponse, name="v2_search")
async def search_page(
    request: Request,
    q: str | None = Query(None),
    flac_only: int = Query(0),
) -> HTMLResponse:
    shell = _shell(request)
    settings = shell["settings"]
    rules = shell["rules"]
    results: list[dict] = []
    progress = None
    notice = None

    query = (q or "").strip()
    if query:
        if _is_mock(settings):
            raw = mockmod.slskd_search(query)
            responses = [_normalize_mock(response) for response in raw.get("responses", [])]
            trust = user_trust(settings.db_path, settings.slskd_complete_dir)
            cfg = rules.search_cfg()
            ranked = rank_results(
                responses,
                weights=cfg.get("weights"),
                trust=trust,
                min_mp3_kbps=int(cfg.get("min_mp3_kbps", 320)),
            )
            results = [
                _search_result_view(index + 1, response, rules, trust)
                for index, response in enumerate(ranked)
            ]
            if flac_only:
                results = [r for r in results if r["format"] == "FLAC"]
                for index, result in enumerate(results, start=1):
                    result["rank"] = index
                    result["ai_pick"] = index == 1
            progress = {
                "peers": len(ranked),
                "files": sum(len(r["files"]) for r in results),
                "mode": "mock mode · deterministic",
            }
        else:
            notice = "Live slskd search is not wired in this branch. Run with SOULMATE_MOCK=1 to preview."

    return _render(
        request, "v2/search.html", page="search", title="Search",
        query=query, results=results, progress=progress, notice=notice,
        flac_only=bool(flac_only), album_pref=True,
    )


def _normalize_mock(response: dict) -> dict:
    locked_names = {
        str(item.get("filename") or item.get("name") or "")
        for item in response.get("lockedFiles", [])
    }
    audio_exts = {"flac", "mp3", "ogg", "opus", "m4a", "wav", "wma", "aac"}
    files = []
    for raw in response.get("files", []):
        name = str(raw.get("filename") or raw.get("name") or "")
        if not name:
            continue
        ext = str(raw.get("extension") or (name.rsplit(".", 1)[-1] if "." in name else "")).lower().lstrip(".")
        if ext not in audio_exts:
            continue
        size = int(raw.get("size") or 0)
        length = int(raw.get("length") or 0)
        files.append({
            "name": name,
            "basename": name.replace("\\", "/").split("/")[-1],
            "ext": ext,
            "size": size,
            "size_mb": round(size / 1_000_000, 1),
            "kbps": round(size * 8 / length / 1000) if length else 0,
            "locked": bool(raw.get("isLocked")) or name in locked_names,
        })
    return {
        "username": response.get("username") or "unknown",
        "free_upload_slot": bool(response.get("hasFreeUploadSlot")),
        "queue_length": int(response.get("queueLength") or 0),
        "locked_file_count": int(response.get("lockedFileCount") or 0),
        "upload_speed_kbps": int(response.get("uploadSpeed") or 0),
        "files": files,
    }


def _search_result_view(rank: int, response: dict, rules: Rules, trust: dict) -> dict:
    cfg = rules.search_cfg()
    files = response.get("files") or []
    usable = [f for f in files if not f["locked"]]
    lossless = bool(usable) and all(f["ext"] in {"flac", "wav"} for f in usable)
    avg_kbps = round(sum(f["kbps"] for f in usable) / len(usable)) if usable else 0
    suspect = any(f["ext"] == "flac" and 0 < f["kbps"] < int(cfg.get("suspect_flac_kbps", 500)) for f in usable)
    low_mp3 = any(f["ext"] == "mp3" and f["kbps"] < int(cfg.get("min_mp3_kbps", 320)) for f in usable)
    locked = sum(1 for f in files if f["locked"])
    exts = {f["ext"] for f in files}
    if exts and exts <= {"flac", "wav"}:
        fmt = "FLAC"
    elif exts == {"mp3"}:
        fmt = "MP3"
    elif exts:
        fmt = "Mixed"
    else:
        fmt = "—"
    total_mb = round(sum(f["size_mb"] for f in files), 1)
    folder = _common_folder([f["name"] for f in files])
    peer_trust = trust.get(response["username"], {})
    return {
        "rank": rank,
        "username": response["username"],
        "free_slot": response["free_upload_slot"],
        "queue": response["queue_length"],
        "speed_kbps": response["upload_speed_kbps"],
        "trust": peer_trust,
        "trust_pct": round(float(peer_trust.get("score", 0.0)) * 100),
        "files": files,
        "audio_count": len(files),
        "usable_count": len(usable),
        "size_mb": total_mb,
        "folder": folder,
        "lossless": lossless,
        "format": fmt,
        "avg_kbps": avg_kbps,
        "locked": locked,
        "suspect": suspect,
        "low_mp3": low_mp3,
        "min_mp3_kbps": int(cfg.get("min_mp3_kbps", 320)),
        "ai_pick": rank == 1,
    }


def _common_folder(names: list[str]) -> str:
    folders = []
    for name in names:
        parts = name.replace("/", "\\").split("\\")
        folders.append("\\".join(parts[:-1]))
    if not folders:
        return ""
    common = folders[0].split("\\")
    for folder in folders[1:]:
        pieces = folder.split("\\")
        length = 0
        while length < min(len(common), len(pieces)) and common[length] == pieces[length]:
            length += 1
        common = common[:length]
    return "\\".join(common) or folders[0]


# --- system -------------------------------------------------------------------


@router.get("/system", response_class=HTMLResponse, name="v2_system")
async def system_page(request: Request) -> HTMLResponse:
    shell = _shell(request)
    settings = shell["settings"]
    rules = shell["rules"]
    mock = shell["mock"]

    providers = []
    for name in rules.provider_order():
        providers.append(_provider_row(name, settings, mock))
    if not any(p["name"] == "systemone" for p in providers):
        providers.append(_provider_row("systemone", settings, mock))

    overrides = _table_count(settings.db_path, "decision_overrides")
    return _render(
        request, "v2/system.html", page="system", title="System",
        info={
            "version": __version__,
            "rules_version": rules.version,
            "import_mode": str(rules.raw.get("import_mode") or "move"),
            "dry_run": settings.dry_run,
            "debug": settings.debug,
            "samples": int((rules.decisions or {}).get("samples") or settings.samples),
            "slskd_state": shell["slskd_state"],
            "slskd_label": shell["slskd_label"],
            "slskd_latency": "mock · no network" if mock else "not probed",
            "slskd_base_url": settings.slskd_base_url,
            "spend": shell["spend"],
            "spend_label": shell["spend_label"],
            "cap": shell["cap"],
            "cap_label": shell["cap_label"],
            "remaining_label": _money(max(0.0, shell["cap"] - shell["spend"])),
            "budget_pct": max(0.0, min(100.0, (shell["spend"] / shell["cap"] * 100) if shell["cap"] else 0.0)),
            "providers": providers,
            "routing": [{"id": r.id, "dir": r.dir, "description": r.description} for r in rules.routing],
            "paths": [
                {"label": "Library root", "value": rules.library_root},
                {"label": "slskd complete", "value": str(settings.slskd_complete_dir)},
                {"label": "Staging", "value": str(settings.staging_dir)},
                {"label": "Quarantine", "value": str(settings.quarantine_dir)},
                {"label": "Rules file", "value": str(settings.rules_path)},
            ],
            "allowlist": rules.path_allowlist,
            "overrides": overrides,
            "raw_yaml": yaml.safe_dump(rules.raw, sort_keys=False, allow_unicode=True),
            "mock": mock,
        },
    )


def _provider_row(name: str, settings: Settings, mock: bool) -> dict:
    mapping = {
        "mistral_chat": {
            "role": "Primary chat",
            "model": settings.mistral_model,
            "base_url": settings.mistral_base_url,
            "configured": bool(settings.mistral_api_key),
        },
        "systemone": {
            "role": "Local slot",
            "model": settings.systemone_model or "unset",
            "base_url": settings.systemone_base_url or "local /v1/systemone",
            "configured": bool(settings.systemone_base_url),
        },
        "jev": {
            "role": "Hosted judge",
            "model": settings.jev_model,
            "base_url": settings.jev_base_url,
            "configured": bool(settings.jev_api_key),
        },
    }
    row = mapping.get(name, {"role": "Custom", "model": "—", "base_url": "—", "configured": False})
    configured = row["configured"] or mock
    return {
        "name": name,
        "role": row["role"],
        "model": "mock-model" if mock else row["model"],
        "base_url": row["base_url"],
        "configured": configured,
        "state_label": "mock" if mock else ("configured" if row["configured"] else "missing key"),
    }


def _table_count(db_path: Path, table: str) -> int:
    if not db_path.exists():
        return 0
    try:
        with db.connect(db_path) as conn:
            row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
            return int(row["n"]) if row else 0
    except sqlite3.Error:
        return 0


@router.get("/system/log", response_class=HTMLResponse, name="v2_system_log")
async def system_log(
    request: Request,
    level: str | None = Query(None),
    stage: str | None = Query(None),
    job: int | None = Query(None),
    q: str | None = Query(None),
) -> HTMLResponse:
    shell = _shell(request)
    settings = shell["settings"]
    level = (level or "").upper() or None
    if level == "WARN":
        level = "WARNING"
    db_path = settings.db_path
    rows = db.list_events(db_path, level=level, stage=stage or None, item_id=job, q=q) if db_path.exists() else []
    events = [_event_view(row) for row in rows]

    all_rows = db.list_events(db_path, limit=500) if db_path.exists() else []
    stage_options = sorted({str(row.get("stage")) for row in all_rows if row.get("stage")})
    level_counts: dict[str, int] = {}
    for row in all_rows:
        key = str(row.get("level") or "INFO").upper()
        level_counts[key] = level_counts.get(key, 0) + 1

    filters = {"level": level or "", "stage": stage or "", "job": job or "", "q": q or ""}

    def chip_href(value: str) -> str:
        params: dict[str, Any] = {}
        if value:
            params["level"] = value
        if filters["stage"]:
            params["stage"] = filters["stage"]
        if filters["job"]:
            params["job"] = filters["job"]
        if filters["q"]:
            params["q"] = filters["q"]
        return "/system/log" + (f"?{urlencode(params)}" if params else "")

    chips = [{"label": "All", "value": "", "count": len(all_rows), "active": not level,
              "href": chip_href("")}]
    for value, label in (("INFO", "Info"), ("WARNING", "Warn"), ("ERROR", "Error")):
        chips.append({
            "label": label,
            "value": value,
            "count": level_counts.get(value, 0),
            "active": level == value,
            "href": chip_href(value),
        })
    return _render(
        request, "v2/system_log.html", page="system-log", title="Event Log",
        events=events, filters=filters, chips=chips, stage_options=stage_options,
        max_event_id=max((e["id"] for e in events), default=0),
    )


@router.get("/api/v2/events", name="v2_events_feed")
async def events_feed(
    request: Request,
    after_id: int = Query(0),
    level: str | None = Query(None),
    stage: str | None = Query(None),
    job: int | None = Query(None),
    q: str | None = Query(None),
) -> JSONResponse:
    """Cheap poll endpoint backing the Event Log "Live tail" toggle."""
    settings = _settings_for(request)
    level = (level or "").upper() or None
    if level == "WARN":
        level = "WARNING"
    rows = db.list_events(settings.db_path, level=level, stage=stage or None, item_id=job, q=q, limit=200) \
        if settings.db_path.exists() else []
    new_rows = sorted((row for row in rows if int(row["id"]) > after_id), key=lambda row: row["id"])
    return JSONResponse({
        "events": [_event_view(row) for row in new_rows],
        "next_id": max((int(row["id"]) for row in new_rows), default=after_id),
    })
