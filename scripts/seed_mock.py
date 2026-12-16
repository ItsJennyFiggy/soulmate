"""Seed a demo database with jobs in every state, decisions, events, enqueues.

Usage:
    SOULMATE_DATA_DIR=./data-mock uv run python scripts/seed_mock.py

Then run the app fully offline:
    SOULMATE_MOCK=1 SOULMATE_DATA_DIR=./data-mock uv run soulmate serve
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db
from app.settings import get_settings


def seed(db_path: Path) -> None:
    db.init_db(db_path)

    def job(name, source, state, hints, plan=None, error=None):
        iid = db.insert_item(db_path, name, source, hints)
        db.update_item(db_path, iid, state=state, plan_json=json.dumps(plan) if plan else None, error=error)
        return iid

    plan_akiko = {
        "item_id": 1, "dry_run": True, "rule": "artist_album", "destination_rel": "Akiko/Vida",
        "destination_dir": "/data/media/music/Akiko/Vida", "needs_review": False,
        "files": [{"src": f"/data/slskd/complete/akiko/0{i} - track.flac",
                   "dst_rel": f"Akiko/Vida/0{i} - track.flac", "dst": f"/data/media/music/Akiko/Vida/0{i} - track.flac",
                   "tags": {"title": f"Track {i}", "artist": "Akiko", "album": "Vida"}, "has_lyrics": False}
                  for i in range(1, 4)],
        "lyrics": {}, "metadata": {"release": {"id": "mock-mbid-1", "title": "Vida", "date": "2007-04-25"}},
        "decisions": [{"task_type": "pick_release", "choice": "mock-mbid-1", "confidence": 1.0, "status": "auto"}],
    }
    j1 = job("Akiko (2007.04.25) (album) Vida [FLAC] {UCCJ-9080}", "/data/slskd/complete/akiko",
             "imported", {"catalog": "UCCJ-9080", "year": "2007", "format": "FLAC"}, plan_akiko)

    plan_mario = {
        "item_id": 2, "dry_run": True, "rule": "game_nintendo", "destination_rel": "Nintendo OSTs/Super Mario Galaxy",
        "destination_dir": "/data/media/music/Nintendo OSTs/Super Mario Galaxy", "needs_review": False,
        "entity": {"entity": "Super Mario Galaxy", "entity_en": None},
        "files": [{"src": "/data/slskd/complete/mario/01 - Main Theme.flac",
                   "dst_rel": "Nintendo OSTs/Super Mario Galaxy/01 - Main Theme.flac",
                   "dst": "/data/media/music/Nintendo OSTs/Super Mario Galaxy/01 - Main Theme.flac",
                   "tags": {"title": "Main Theme"}, "has_lyrics": False}],
        "lyrics": {}, "metadata": {"release": None},
        "decisions": [{"task_type": "classify", "choice": "game_nintendo", "confidence": 0.8, "status": "auto"}],
    }
    j2 = job("Super Mario Galaxy Original Soundtrack [FLAC]", "/data/slskd/complete/mario", "planned",
             {"format": "FLAC"}, plan_mario)

    plan_bt = {
        "item_id": 3, "dry_run": True, "rule": "anime", "destination_rel": "Anime/BLACK TORCH",
        "destination_dir": "/data/media/music/Anime/BLACK TORCH", "needs_review": True,
        "entity": {"entity": "BLACK TORCH", "entity_en": None},
        "romanized": {"romanized_title": "Groooovy", "english_title": "Groooovy",
                      "romanized_artist": "I Don't Like Mondays.", "english_artist": "I Don't Like Mondays.",
                      "romanized_album": "Groooovy"},
        "files": [{"src": "/data/slskd/complete/bt/01. Groooovy.flac",
                   "dst_rel": "Anime/BLACK TORCH/01. Groooovy.flac",
                   "dst": "/data/media/music/Anime/BLACK TORCH/01. Groooovy.flac",
                   "tags": {"title": "Groooovy", "artist": "I Don't Like Mondays."}, "has_lyrics": False}],
        "lyrics": {}, "metadata": {"release": {"id": "b56970ea", "title": "Groooovy"}},
        "decisions": [{"task_type": "lyrics_match", "choice": "ABSTAIN", "confidence": 1.0, "status": "review"}],
    }
    j3 = job("[2026.07.03] BLACK TORCH ED Groooovy [FLAC 48kHz/24bit]", "/data/slskd/complete/bt",
             "needs_review", {"year": "2026", "format": "FLAC", "japanese": True}, plan_bt)

    j4 = job("Sherbert Island.mp3", "/data/slskd/complete/Sherbert Island.mp3", "failed",
             {"format": "MP3"}, error="HTTPStatusError: musicbrainz 503 after retries")
    j5 = job("[2026.04.12] fly away   way out", "/data/slskd/complete/vaundy", "discovered",
             {"year": "2026"})

    # decisions with distributions
    def dec(task, item, choice, conf, status, dist, cost=0.003):
        db.insert_decision(db_path, {
            "cache_key": f"mock-{task}-{item}-{choice}", "task_type": task, "item_id": item,
            "choices": [{"id": c, "label": c} for c in dist], "context": {"mock": True},
            "result": {"choice": choice, "status": status, "rationale": "mock rationale",
                       "samples": [{"choice": choice, "self_confidence": conf, "rationale": "mock"}]},
            "distribution": dist, "provider": "mock", "model": "mock-model", "choice": choice,
            "confidence": conf, "status": status, "cached": False, "cost_usd": cost, "latency_ms": 420,
            "prompt_sha256": "abc123",
        })

    dec("pick_release", j1, "mock-mbid-1", 1.0, "auto", {"mock-mbid-1": 1.0, "ABSTAIN": 0.0})
    dec("classify", j2, "game_nintendo", 0.8, "auto",
        {"game_nintendo": 0.8, "game_other": 0.2, "ABSTAIN": 0.0})
    dec("name_entity", j2, "GENERATED", 0.8, "auto", {"generated": 0.8})
    dec("classify", j3, "anime", 1.0, "auto",
        {"anime": 1.0, "artist_album": 0.0, "ABSTAIN": 0.0})
    dec("lyrics_match", j3, "ABSTAIN", 1.0, "review",
        {"match_0": 0.0, "match_1": 0.2, "ABSTAIN": 0.8})
    dec("classify", j4, "ABSTAIN", 0.6, "review",
        {"artist_album": 0.4, "ABSTAIN": 0.6}, cost=0.0033)
    dec("rank_search", None, "r0", 1.0, "auto", {"r0": 1.0, "r1": 0.0, "ABSTAIN": 0.0})

    # events
    for iid, stage, event, level in [
        (j1, "intake", "item_discovered", "info"),
        (j1, "pipeline", "plan_built", "info"),
        (j1, "import", "item_imported", "info"),
        (j2, "pipeline", "plan_built", "info"),
        (j3, "decisions", "decision", "warning"),
        (j3, "lyrics", "lyrics_skipped", "info"),
        (j4, "pipeline", "run_failed", "error"),
        (j5, "intake", "item_discovered", "info"),
    ]:
        db.insert_event(db_path, iid, stage, level.upper(), event, {"mock": True})

    db.insert_enqueue(db_path, "vaundy way out", "lossless_jp",
                        [{"filename": "music\\Vaundy\\fly away - way out\\01 - Vaundy - fly away.flac"}])

    print(f"seeded mock db at {db_path}: 5 jobs, 7 decisions, 8 events, 1 enqueue")


if __name__ == "__main__":
    s = get_settings()
    seed(s.db_path)
