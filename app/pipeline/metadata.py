from __future__ import annotations

from pathlib import Path

from app.decisions.engine import DecisionEngine
from app.decisions.schemas import ABSTAIN, APPLIED_STATUSES, Choice
from app.events import audit
from app.musicbrainz import MusicBrainzClient
from app.pipeline.state import iter_audio_files, read_tags

# Fields rendered after the release title, in this order, and only when set.
_RELEASE_LABEL_FIELDS = ("date", "country", "label", "barcode")


def release_label(candidate: dict) -> str:
    """Human label for one MusicBrainz release candidate.

    Only fields that actually exist are rendered, so a sparse release reads
    "Vida (2007-04-25)" or just "Vida" — never "(None, None, None, None)".
    """
    title = str(candidate.get("title") or "Unknown release").strip()
    extra = [str(candidate[f]).strip() for f in _RELEASE_LABEL_FIELDS if candidate.get(f)]
    return f"{title} ({' · '.join(extra)})" if extra else title


def release_choice_labels(candidates: list[dict]) -> list[str]:
    """One label per candidate; identical labels get a disambiguating hint."""
    labels = [release_label(c) for c in candidates]
    duplicates = {label for label in labels if labels.count(label) > 1}
    for i, candidate in enumerate(candidates):
        if labels[i] not in duplicates:
            continue
        hint = str(candidate.get("id") or "").strip()[:8] or f"edition {i + 1}"
        labels[i] = f"{labels[i]} · {hint}"
    return labels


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

    labels = release_choice_labels(candidates[:8])
    choices = [Choice(c["id"], label, c) for c, label in zip(candidates[:8], labels)]
    context = {
        "hints": hints,
        "artist_tag": artist,
        "album_tag": album,
        "file_count": len(files),
        "candidates": [{k: c.get(k) for k in ("id", "title", "date", "artist", "label", "barcode", "release_group_type")} for c in candidates[:8]],
    }
    res = await engine.decide("pick_release", choices, context, item_id=item["id"])
    if res.status in APPLIED_STATUSES and res.choice != ABSTAIN:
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
