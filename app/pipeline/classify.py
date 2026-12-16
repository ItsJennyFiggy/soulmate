from __future__ import annotations

import json
from pathlib import Path

from app.decisions.engine import DecisionEngine
from app.decisions.schemas import APPLIED_STATUSES, Choice
from app.events import audit
from app.pipeline.state import is_japanese, parse_folder_hints


def library_top_levels(library_root: Path) -> list[str]:
    try:
        return sorted(p.name for p in library_root.iterdir() if p.is_dir())
    except FileNotFoundError:
        return []


def deterministic_hint(rules, name: str, tags: dict) -> str | None:
    haystack = " ".join([name, tags.get("album", ""), tags.get("artist", ""), tags.get("title", "")]).lower()
    for hint in rules.routing_hints:
        if any(k.lower() in haystack for k in hint.get("keywords", [])):
            return hint["rule"]
    return None


async def classify_item(
    settings, rules, engine: DecisionEngine, db_path, item: dict, meta: dict, romanized: dict
) -> dict:
    hints = json.loads(item.get("hints_json") or "{}")
    sample_tags = next(iter(meta.get("tags_by_file", {}).values()), {})
    release = meta.get("release") or {}

    det = deterministic_hint(rules, item["name"], sample_tags)
    if det:
        audit(db_path, "classify", "rule_hint_match", item_id=item["id"], rule=det)
        return {"rule": det, "method": "deterministic_hint"}

    overrides = json.loads(item.get("overrides_json") or "{}")
    if overrides.get("classify") in {r.id for r in rules.routing}:
        audit(db_path, "classify", "rule_override", item_id=item["id"], rule=overrides["classify"])
        return {"rule": overrides["classify"], "method": "human_override"}

    choices = [Choice(r.id, f"{r.id} -> {r.dir}", {"dir": r.dir}) for r in rules.routing]
    context = {
        "item_name": item["name"],
        "hints": hints,
        "tags": {k: v for k, v in sample_tags.items() if k in ("artist", "album", "title", "albumartist", "date")},
        "mb_release": {k: release.get(k) for k in ("title", "artist", "label", "release_group_type", "date", "country")},
        "japanese": is_japanese(item["name"]) or is_japanese(sample_tags.get("title", "")),
        "romanized": romanized.get("romanized"),
        "library_top_levels": library_top_levels(Path(rules.library_root)),
        "routing": [{"id": r.id, "dir": r.dir, "description": r.description} for r in rules.routing],
    }
    res = await engine.decide("classify", choices, context, item_id=item["id"])
    rule = res.choice if res.status in APPLIED_STATUSES else None
    audit(db_path, "classify", "classified", item_id=item["id"], rule=rule,
          confidence=round(res.confidence, 3), status=res.status,
          distribution={k: round(v, 3) for k, v in res.distribution.items()})
    out = {"rule": rule, "method": "decision", "decision": {
        "task_type": res.task_type, "choice": res.choice, "confidence": round(res.confidence, 3),
        "status": res.status, "distribution": res.distribution}}
    if res.status not in APPLIED_STATUSES:
        out["needs_review"] = True
    return out
