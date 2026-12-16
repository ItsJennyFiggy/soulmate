from __future__ import annotations

from app.decisions.engine import DecisionEngine
from app.decisions.schemas import APPLIED_STATUSES
from app.events import audit
from app.pipeline.state import is_japanese, read_tags

ROMANIZE_SCHEMA = {
    "type": "object",
    "properties": {
        "romanized_title": {"type": "string"},
        "english_title": {"type": ["string", "null"]},
        "romanized_artist": {"type": ["string", "null"]},
        "english_artist": {"type": ["string", "null"]},
        "romanized_album": {"type": ["string", "null"]},
    },
    "required": ["romanized_title"],
}


async def romanize_titles(
    settings, rules, engine: DecisionEngine, db_path, item: dict, meta: dict
) -> dict:
    """Romanize Japanese titles/artists (Hepburn) + optional English alias.

    Only fires when Japanese script is present. Generative decision validated
    against ROMANIZE_SCHEMA; confidence = agreement across samples.
    """
    sample_tags = next(iter(meta.get("tags_by_file", {}).values()), {})
    title = sample_tags.get("title") or item["name"]
    artist = sample_tags.get("albumartist") or sample_tags.get("artist")
    album = sample_tags.get("album")
    if not (is_japanese(title) or is_japanese(artist or "") or is_japanese(album or "") or is_japanese(item["name"])):
        return {}
    context = {
        "style": rules.romanization.get("style", "hepburn"),
        "title": title,
        "artist": artist,
        "album": album,
        "item_name": item["name"],
    }
    res = await engine.decide(
        "romanize", None, context, item_id=item["id"], output_schema=ROMANIZE_SCHEMA
    )
    if res.status in APPLIED_STATUSES and res.choice.startswith("GENERATED:"):
        import json

        value = json.loads(res.choice[len("GENERATED:"):])
        audit(db_path, "romanize", "romanized", item_id=item["id"], value=value,
              confidence=round(res.confidence, 3))
        return {"romanized": value, "decision": {"task_type": "romanize", "confidence": round(res.confidence, 3), "status": res.status}}
    audit(db_path, "romanize", "romanize_needs_review", item_id=item["id"],
          confidence=round(res.confidence, 3), level="warning")
    return {"decision": {"task_type": "romanize", "confidence": round(res.confidence, 3), "status": res.status},
            "needs_review": True}
