from __future__ import annotations

from pathlib import Path

from app.decisions.engine import DecisionEngine
from app.decisions.schemas import APPLIED_STATUSES, Choice
from app.events import audit
from app.lyrics import LyricsClient

# Override value that means "this track has no lyrics worth attaching".
NO_LYRICS = "none"


async def fetch_lyrics(
    settings, rules, engine: DecisionEngine, db_path, item: dict, meta: dict, work_path: Path
) -> dict:
    """For each audio file, search LRCLib and pick the best match via a decision.
    Returns {file_path: {lrc_text, source_id, decision}} for accepted matches."""
    from app.pipeline.state import iter_audio_files, read_tags

    out: dict = {}
    client = LyricsClient()
    try:
        for f in iter_audio_files(work_path):
            tags = read_tags(f)
            artist = tags.get("artist") or tags.get("albumartist")
            title = tags.get("title") or f.stem
            if not artist:
                continue
            results = await client.search(
                artist=artist, track=title, album=tags.get("album"),
                duration_s=tags.get("length_s"),
            )
            if not results:
                audit(db_path, "lyrics", "no_match", item_id=item["id"], file=f.name, track=title)
                continue
            candidates = [r for r in results if r.get("syncedLyrics")][:5]
            if not candidates:
                audit(db_path, "lyrics", "no_synced_match", item_id=item["id"], file=f.name, track=title)
                continue
            choices = [
                Choice(f"match_{i}", f'{c["artist"]} - {c["track"]} ({c["album"]}, {c["duration"]}s)', c)
                for i, c in enumerate(candidates)
            ]
            context = {"file": f.name, "artist": artist, "title": title,
                       "duration_s": tags.get("length_s"),
                       "candidates": [{k: c[k] for k in ("track", "artist", "album", "duration")} for c in candidates]}
            res = await engine.decide("lyrics_match", choices, context, item_id=item["id"])
            if res.status in APPLIED_STATUSES and res.choice.startswith("match_"):
                c = candidates[int(res.choice.split("_")[1])]
                out[str(f)] = {"lrc": c["syncedLyrics"], "source": f"lrclib:{c['id']}",
                               "confidence": round(res.confidence, 3)}
                audit(db_path, "lyrics", "lyrics_accepted", item_id=item["id"], file=f.name,
                      source=f"lrclib:{c['id']}", confidence=round(res.confidence, 3),
                      status=res.status)
            elif res.status == "overridden" and res.choice == NO_LYRICS:
                audit(db_path, "lyrics", "lyrics_skipped", item_id=item["id"], file=f.name,
                      reason="human override: no lyrics for this track")
            else:
                audit(db_path, "lyrics", "lyrics_skipped", item_id=item["id"], file=f.name,
                      confidence=round(res.confidence, 3))
    finally:
        await client.close()
    return out
