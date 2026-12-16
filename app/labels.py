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


# Decision status: the stored word is a machine value (auto | review |
# overridden); the UI shows a human label (spec §3).
DECISION_STATUS_LABELS = {
    "auto": "Auto-applied",
    "review": "Needs review",
    "overridden": "Overridden",
}


def decision_status_label(status: str | None) -> str:
    if not status:
        return ""
    return DECISION_STATUS_LABELS.get(status, status.replace("_", " ").capitalize())


# --- MusicBrainz release labels ----------------------------------------------
# Fields rendered after the release title, in this order, and only when set.
RELEASE_LABEL_FIELDS = ("date", "country", "label", "barcode")


def release_label(candidate: dict) -> str:
    """Human label for one MusicBrainz release candidate.

    Only fields that actually exist are rendered, so a sparse release reads
    "Vida (2007-04-25)" or just "Vida" — never "(None, None, None, None)".
    """
    title = str(candidate.get("title") or "Unknown release").strip()
    extra = [str(candidate[f]).strip() for f in RELEASE_LABEL_FIELDS if candidate.get(f)]
    return f"{title} ({' · '.join(extra)})" if extra else title


# Releases whose label renders identically are told apart by a real attribute —
# track count, release date, and so on. Ids never reach a label (spec §3 keeps
# them inside expandable JSON), so no MBID fragment is shown (R-2).
RELEASE_DISAMBIGUATORS = (
    ("track_count", lambda v: f"{v} tracks"),
    ("date", lambda v: f"released {v}"),
    ("country", lambda v: f"{v} release"),
    ("label", lambda v: f"{v}"),
    ("barcode", lambda v: f"barcode {v}"),
)


def release_disambiguator(candidate: dict, peers: list[dict]) -> str | None:
    """Human detail that separates one release from peers with the same label.

    Picks the first field that every peer carries and where every peer has a
    distinct value, so the label itself distinguishes the options. None when the
    releases carry nothing that differs — the caller falls back to an edition
    number.
    """
    for field, render in RELEASE_DISAMBIGUATORS:
        values = [str((p or {}).get(field) or "").strip() for p in peers]
        mine = str((candidate or {}).get(field) or "").strip()
        if mine and all(values) and len(set(values)) == len(values):
            return render(mine)
    return None


def release_choice_labels(candidates: list[dict]) -> list[str]:
    """One label per candidate; identical labels get a disambiguating hint."""
    plain = [release_label(c) for c in candidates]
    groups: dict[str, list[int]] = {}
    for i, label in enumerate(plain):
        groups.setdefault(label, []).append(i)
    out = list(plain)
    for i, candidate in enumerate(candidates):
        group = groups[plain[i]]
        if len(group) < 2:
            continue
        hint = release_disambiguator(candidate, [candidates[j] for j in group])
        if not hint:
            hint = f"edition {group.index(i) + 1}"
        out[i] = f"{plain[i]} · {hint}"
    return out


def routing_description(rules, rule_id: str | None) -> str | None:
    """Human description of a routing rule id (`artist_album` → "Artist / Album")."""
    if not rule_id:
        return None
    for rule in getattr(rules, "routing", None) or []:
        if getattr(rule, "id", None) == rule_id:
            return getattr(rule, "description", None) or rule_id
    return None


def decision_choice_label(task_type: str | None, choice: str | None, choices=None,
                          rules=None) -> str:
    """Human label for one stored decision choice (spec §3: raw ids stay in JSON).

    `choices` is the decision's own `choices_json` list, so the label the engine
    recorded is reused; ids that are not human on their own (routing rule ids,
    lyrics `match_N`, MusicBrainz release ids) are translated here.
    """
    value = str(choice or "")
    if not value:
        return ""
    if value.upper() == "ABSTAIN":
        return "Unsure"
    records = [c for c in (choices or []) if isinstance(c, dict)]
    record = next((c for c in records if str(c.get("id")) == value), None)
    payload = (record or {}).get("payload") or {}
    label = str((record or {}).get("label") or "").strip()

    if task_type == "classify":
        return routing_description(rules, value) or label or value.replace("_", " ").title()
    if task_type == "pick_release" and payload.get("title"):
        # same order as the review card, so both surfaces match
        payloads = [c.get("payload") or {} for c in records]
        for candidate, text in zip(records, release_choice_labels(payloads)):
            if str(candidate.get("id")) == value:
                return text
    if task_type == "lyrics_match":
        tail = value.split("_")[-1]
        if tail.isdigit() and (not label or label.startswith("match_")):
            return f"Lyrics candidate {int(tail) + 1}"
    return label or value


def job_bucket(state: str | None) -> str:
    return STATE_BUCKETS.get(state or "", "acquiring")
