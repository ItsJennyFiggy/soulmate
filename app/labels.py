"""Canonical human labels for decisions and Jobs-screen buckets.

One map in code, used by the UI and by audit/JSON payloads
(docs/BACKEND-ALIGNMENT.md §1 and §4). Raw snake_case ids stay in JSON.
"""
from __future__ import annotations

TASK_LABELS = {
    "rank_search": "Search pick",
    "pick_download": "Source selection",
    "plan_queries": "Query planning",
    "pick_release": "Metadata match",
    "classify": "Folder rule",
    "name_entity": "Folder name",
    "romanize": "Romanization",
    "lyrics_match": "Lyrics match",
}

# Jobs screen filter bar: acquisition stages collapse into one bucket.
STATE_BUCKETS = {
    "planning": "acquiring",
    "searching": "acquiring",
    "decided": "acquiring",
    "downloading": "acquiring",
    "discovered": "acquiring",
    "staged": "acquiring",
    "manual": "acquiring",        # tracked by hand, files not landed yet
    "needs_review": "needs_review",
    "planned": "ready",
    "approved": "ready",
    "failed": "failed",
    "quarantined": "failed",
    "imported": "imported",
}

BUCKETS = [
    {"id": "all", "label": "All"},
    {"id": "acquiring", "label": "Acquiring"},
    {"id": "needs_review", "label": "Needs Review"},
    {"id": "ready", "label": "Ready to Import"},
    {"id": "failed", "label": "Failed"},
    {"id": "imported", "label": "Imported"},
]

# Review card reasons, matching the UI spec's decision-level cards.
REVIEW_REASONS = {
    "below_threshold": "Below threshold",
    "model_abstain": "Model ABSTAIN",
    "budget_cap": "Budget cap",
    "no_provider": "No provider",
}

# Pipeline strip (job detail + job rows): acquisition → enrich → import.
# One status per step; the templates turn them into dots and words.
PIPELINE_STATUS = {
    "planning": ("active", "pending", "pending"),
    "searching": ("active", "pending", "pending"),
    "decided": ("active", "pending", "pending"),
    "downloading": ("active", "pending", "pending"),
    "discovered": ("dim", "pending", "pending"),
    "manual": ("dim", "pending", "pending"),
    "staged": ("done", "active", "pending"),
    "needs_review": ("done", "review", "pending"),
    "planned": ("done", "done", "ready"),
    "approved": ("done", "done", "ready"),
    "imported": ("done", "done", "done"),
    "failed": ("done", "failed", "pending"),
    "quarantined": ("done", "failed", "pending"),
}

PIPELINE_TONES = {
    "done": "ok", "active": "info", "review": "warn", "failed": "bad",
    "ready": "info", "dim": "muted", "pending": "muted",
}

PIPELINE_WORDS = {
    "done": "Complete", "active": "In progress", "review": "Needs review",
    "failed": "Failed", "ready": "Ready to import", "dim": "Not tracked",
    "pending": "Pending",
}


def pipeline_status(state: str | None) -> dict[str, str]:
    """{"acq": status, "enr": status, "imp": status} for a job state."""
    acq, enr, imp = PIPELINE_STATUS.get(state or "", ("pending", "pending", "pending"))
    return {"acq": acq, "enr": enr, "imp": imp}


def task_label(task_type: str | None) -> str:
    if not task_type:
        return ""
    return TASK_LABELS.get(task_type, task_type.replace("_", " ").capitalize())


def job_bucket(state: str | None) -> str:
    return STATE_BUCKETS.get(state or "", "acquiring")
