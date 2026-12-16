"""Review queue payloads + eval export.

A pending decision becomes a review card with the job's context and, for every
choice, the destination path that choice would produce (rendered with the same
dir-template logic the pipeline uses).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from app import db, labels, media
from app.decisions.schemas import ABSTAIN
from app.pipeline.importer import load_plan
from app.pipeline.runner import dir_fields_from_plan, render_rule_destination


def _loads(value: str | None, default):
    try:
        return json.loads(value or "")
    except (json.JSONDecodeError, TypeError):
        return default


_LRC_TIME = re.compile(r"^\[\d{1,2}:\d{2}(?:\.\d+)?\]\s*")


def lyric_snippet(synced: str | None, lines: int = 2, width: int = 96) -> str:
    """First lyric lines with the timestamps stripped, for skimming in a card."""
    picked: list[str] = []
    for raw in (synced or "").splitlines():
        text = _LRC_TIME.sub("", raw.strip())
        if not text:
            continue
        picked.append(text)
        if len(picked) == lines:
            break
    joined = " · ".join(picked)
    return joined if len(joined) <= width else joined[: width - 1].rstrip() + "…"


def _lyrics_file(job: dict | None, plan: dict | None, context: dict, settings) -> dict | None:
    """The source file behind a lyrics_match decision: name, path, duration."""
    name = (context or {}).get("file")
    files = (plan or {}).get("files") or []
    entry = next((f for f in files if Path(str(f.get("src") or "")).name == name), None)
    src = (entry or {}).get("src")
    if not src and job:
        source = Path(str(job.get("source_path") or ""))
        src = str(source) if source.is_file() else None
    if not name and src:
        name = Path(src).name
    if not name and not src:
        return None
    return {
        "name": name,
        "path": src,
        "duration_s": ((entry or {}).get("tags") or {}).get("length_s"),
        "preview": media.previewable(settings, src) if settings else None,
    }


def _reason(decision: dict, result: dict) -> str:
    if decision["choice"] == ABSTAIN and decision["provider"] == "none":
        return "budget_cap" if result.get("rationale") == "budget-exceeded" else "no_provider"
    if decision["choice"] == ABSTAIN:
        return "model_abstain"
    return "below_threshold"


def destination_for_choice(rules, job: dict | None, plan: dict | None, task_type: str,
                           choice: dict) -> str | None:
    """Where this choice would land, or None when it does not move anything."""
    if not job:
        return None
    if task_type == "classify":
        return render_rule_destination(rules, job, plan, choice.get("id") or "")
    if task_type == "pick_release":
        rule = (plan or {}).get("rule") or "artist_album"
        return render_rule_destination(rules, job, plan, rule, release=choice.get("payload") or None)
    return (plan or {}).get("destination_dir")


def pending_decisions(rules, db_path: Path, limit: int = 200, settings=None) -> list[dict]:
    """Decisions waiting for a human, joined with their job + rendered choices."""
    out: list[dict] = []
    for d in db.list_decisions(db_path, limit=limit, status="review"):
        result = _loads(d.get("result_json"), {})
        distribution = _loads(d.get("distribution_json"), {})
        choices_raw = _loads(d.get("choices_json"), [])
        job = db.get_job(db_path, d["item_id"]) if d.get("item_id") else None
        plan = load_plan(job) if job else {}
        reason = _reason(d, result)
        is_lyrics = d["task_type"] == "lyrics_match"

        choices = [
            {
                "id": c.get("id"),
                # pick_release labels are rebuilt from the payload below
                "label": c.get("label") or c.get("id"),
                "payload": c.get("payload") or {},
                "probability": round(float(distribution.get(c.get("id"), 0.0)), 3),
                "destination": destination_for_choice(rules, job, plan, d["task_type"], c),
                # lyrics candidates are only verifiable against their own text
                "snippet": lyric_snippet((c.get("payload") or {}).get("syncedLyrics")) if is_lyrics else "",
                "duration_s": (c.get("payload") or {}).get("duration") if is_lyrics else None,
                "hint": "",
            }
            for c in choices_raw
            if c.get("id") != ABSTAIN
        ]
        if d["task_type"] == "pick_release":
            # Two MusicBrainz releases can share a title and render to the same
            # destination (spec §4C): the differing attribute — track count,
            # date, ... — separates them; ids stay in the JSON drawer (R-2).
            payloads = [c["payload"] for c in choices]
            plain = [labels.release_label(p) if p.get("title") else c["label"]
                     for p, c in zip(payloads, choices)]
            duplicated = {label for label in plain if plain.count(label) > 1}
            for i, choice in enumerate(choices):
                choice["label"] = plain[i]
                if plain[i] not in duplicated:
                    continue
                group = [j for j, label in enumerate(plain) if label == plain[i]]
                hint = labels.release_disambiguator(payloads[i], [payloads[j] for j in group])
                choice["hint"] = hint or f"edition {group.index(i) + 1}"
        context = _loads(d.get("context_json"), {})
        out.append({
            "decision_id": d["id"],
            "task_type": d["task_type"],
            "task_label": labels.task_label(d["task_type"]),
            "reason": reason,
            "reason_label": labels.REVIEW_REASONS.get(reason, ""),
            "status": d["status"],
            "choice": d["choice"],
            "confidence": round(float(d["confidence"]), 3),
            "distribution": distribution,
            "abstain_probability": round(float(distribution.get(ABSTAIN, 0.0)), 3),
            "provider": d["provider"],
            "model": d["model"],
            "cost_usd": d.get("cost_usd", 0.0),
            "latency_ms": d.get("latency_ms", 0),
            "cached": bool(d.get("cached")),
            "rationale": result.get("rationale") or "",
            "created_at": d["created_at"],
            "context": context,
            "choices": choices,
            "lyrics_file": _lyrics_file(job, plan, context, settings) if is_lyrics else None,
            "destination": (plan or {}).get("destination_dir"),
            "destination_fields": dir_fields_from_plan(job, plan) if job else None,
            "job": {
                "id": job["id"],
                "name": job["name"],
                "state": job["state"],
                "prompt": job.get("prompt"),
                "source_path": job["source_path"],
                "hints": _loads(job.get("hints_json"), {}),
                "track_count": len((plan or {}).get("files") or []),
                "error": job.get("error"),
            } if job else None,
        })
    return out


def eval_records(db_path: Path, limit: int = 1000) -> list[dict]:
    """One JSONL row per human override, with the decision it corrected."""
    records: list[dict] = []
    for o in db.list_overrides(db_path, limit=limit):
        decision = db.get_decision(db_path, o["decision_id"]) if o.get("decision_id") else None
        records.append({
            "kind": "override",
            "decision_id": o["decision_id"],
            "job_id": o["job_id"],
            "task_type": o["task_type"],
            "task_label": labels.task_label(o["task_type"]),
            "original_choice": o["original_choice"],
            "override": o["override"],
            "created_at": o["created_at"],
            "decision": {
                "choices": _loads(decision.get("choices_json"), []),
                "context": _loads(decision.get("context_json"), {}),
                "distribution": _loads(decision.get("distribution_json"), {}),
                "choice": decision["choice"],
                "confidence": decision["confidence"],
                "status": decision["status"],
                "provider": decision["provider"],
                "model": decision["model"],
                "prompt_sha256": decision.get("prompt_sha256"),
            } if decision else None,
        })
    return records
