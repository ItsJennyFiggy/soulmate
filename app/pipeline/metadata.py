from __future__ import annotations

from pathlib import Path

from app import db
from app.decisions.engine import DecisionEngine
from app.decisions.schemas import Choice
from app.events import audit
from app.musicbrainz import MusicBrainzClient
from app.pipeline.state import iter_audio_files, read_tags


async def resolve_metadata(
    settings, rules, engine: DecisionEngine, db_path: Path, item: dict, work_path: Path
) -> dict:
    """Match the item against MusicBrainz. Returns chosen release + track tags."""
    hints = _hints(item)
    files = iter_audio_files(work_path)
    tags_list = [read_tags(f) for f in files]
    artist = next((t.get("albumartist") or t.get("artist") for t in tags_list if t.get("albumartist") or t.get("artist")), None)
    album = next((t.get("album") for t in tags_list if t.get("album")), None)
    title0 = next((t.get("title") for t in tags_list if t.get("title")), None)

    mb = MusicBrainzClient(db_path)
    candidates: list[dict] = []
    try:
        if hints.get("catalog"):
            audit(db_path, "metadata", "mb_lookup_barcode", item_id=item["id"], catalog=hints["catalog"])
            candidates = await mb.find_by_barcode(hints["catalog"])
        if not candidates and artist and (album or title0):
            audit(db_path, "metadata", "mb_lookup_search", item_id=item["id"], artist=artist, title=album or title0)
            candidates = await mb.search_release(artist, album or title0)
    except Exception as exc:
        audit(db_path, "metadata", "mb_lookup_failed", item_id=item["id"], level="warning", error=repr(exc))
        candidates = []

    if not candidates:
        audit(db_path, "metadata", "mb_no_candidates", item_id=item["id"], level="warning")
        return {"release": None, "tags_by_file": {str(f): t for f, t in zip(files, tags_list)}}

    choices = [
        Choice(c["id"], f'{c.get("title")} ({c.get("date")}, {c.get("country")}, {c.get("label")}, {c.get("barcode")})', c)
        for c in candidates[:8]
    ]
    context = {
        "hints": hints,
        "artist_tag": artist,
        "album_tag": album,
        "file_count": len(files),
        "candidates": [{k: c.get(k) for k in ("id", "title", "date", "artist", "label", "barcode", "release_group_type")} for c in candidates[:8]],
    }
    res = await engine.decide("pick_release", choices, context, item_id=item["id"])
    if res.status == "auto" and res.choice != "ABSTAIN":
        release = next((c for c in candidates if c["id"] == res.choice), candidates[0])
        audit(db_path, "metadata", "mb_release_chosen", item_id=item["id"], release=release.get("title"),
              mbid=release.get("id"), confidence=round(res.confidence, 3), decision_status=res.status)
        return {"release": release, "tags_by_file": {str(f): t for f, t in zip(files, tags_list)},
                "decision": _dec_summary(res)}
    audit(db_path, "metadata", "mb_release_needs_review", item_id=item["id"], confidence=round(res.confidence, 3),
          level="warning")
    return {"release": None, "tags_by_file": {str(f): t for f, t in zip(files, tags_list)},
            "decision": _dec_summary(res), "needs_review": True}


def _hints(item: dict) -> dict:
    import json

    return json.loads(item.get("hints_json") or "{}")


def _dec_summary(res) -> dict:
    return {"task_type": res.task_type, "choice": res.choice if not res.choice.startswith("GENERATED:") else "generated",
            "confidence": round(res.confidence, 3), "status": res.status, "provider": res.provider,
            "model": res.model, "cost_usd": round(res.cost_usd, 6)}
