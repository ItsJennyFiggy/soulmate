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

    def job(name, source, state, hints, plan=None, error=None, prompt=None,
            query_plan=None, pick_decision_id=None):
        jid = db.insert_job(db_path, name, source, hints, prompt=prompt)
        db.update_job(db_path, jid, state=state,
                      plan_json=json.dumps(plan) if plan else None, error=error,
                      query_plan_json=json.dumps(query_plan) if query_plan else None,
                      pick_decision_id=pick_decision_id)
        return jid

    plan_akiko = {
        "item_id": 1, "dry_run": True, "rule": "artist_album", "destination_rel": "Akiko/Vida",
        "destination_dir": "/data/media/music/Akiko/Vida", "needs_review": False,
        "files": [{"src": f"/data/slskd/complete/akiko/0{i}. Akiko - {title}.flac",
                   "dst_rel": f"Akiko/Vida/0{i} - {title}.flac",
                   "dst": f"/data/media/music/Akiko/Vida/0{i} - {title}.flac",
                   "tags": {"title": title, "tracknumber": str(i), "artist": "Akiko",
                            "album": "Vida", "length_s": 180 + i * 17}, "has_lyrics": False}
                  for i, title in enumerate(["Brazil", "Batucada", "Breathing Life"], start=1)],
        "lyrics": {}, "metadata": {"release": {"id": "mock-mbid-1", "title": "Vida", "date": "2007-04-25"}},
        "decisions": [{"task_type": "pick_release", "choice": "mock-mbid-1", "confidence": 1.0, "status": "auto"}],
    }
    j1 = job("Akiko (2007.04.25) (album) Vida [FLAC] {UCCJ-9080}", "/data/slskd/complete/akiko",
             "imported", {"catalog": "UCCJ-9080", "year": "2007", "format": "FLAC"}, plan_akiko)

    plan_mario = {
        "item_id": 2, "dry_run": True, "rule": "game_nintendo", "destination_rel": "Nintendo OSTs/Super Mario Galaxy",
        "destination_dir": "/data/media/music/Nintendo OSTs/Super Mario Galaxy", "needs_review": False,
        "entity": {"entity": "Super Mario Galaxy", "entity_en": None},
        "files": [{"src": "/data/slskd/complete/mario/01 - Super Mario Galaxy - Main Theme.flac",
                   "dst_rel": "Nintendo OSTs/Super Mario Galaxy/01 - Main Theme.flac",
                   "dst": "/data/media/music/Nintendo OSTs/Super Mario Galaxy/01 - Main Theme.flac",
                   "tags": {"title": "Main Theme", "tracknumber": "1", "length_s": 214},
                   "has_lyrics": False}],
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
                   "dst_rel": "Anime/BLACK TORCH/01 - Groooovy.flac",
                   "dst": "/data/media/music/Anime/BLACK TORCH/01 - Groooovy.flac",
                   "tags": {"title": "Groooovy", "tracknumber": "1",
                            "artist": "I Don't Like Mondays.", "length_s": 208},
                   "has_lyrics": False}],
        "lyrics": {}, "metadata": {"release": {"id": "b56970ea", "title": "Groooovy"}},
        "decisions": [{"task_type": "lyrics_match", "choice": "ABSTAIN", "confidence": 1.0, "status": "review"}],
    }
    j3 = job("[2026.07.03] BLACK TORCH ED Groooovy [FLAC 48kHz/24bit]", "/data/slskd/complete/bt",
             "needs_review", {"year": "2026", "format": "FLAC", "japanese": True}, plan_bt)

    j4 = job("Sherbert Island.mp3", "/data/slskd/complete/Sherbert Island.mp3", "failed",
             {"format": "MP3"}, error="HTTPStatusError: musicbrainz 503 after retries")
    j5 = job("[2026.04.12] fly away   way out", "/data/slskd/complete/vaundy", "discovered",
             {"year": "2026"}, prompt="Vaundy - fly away / way out, the 2026 single")

    # acquisition stages (natural-language request -> plan -> pick -> download)
    query_plan = {
        "prompt": "the new Vaundy album, lossless if possible",
        "queries": ["Vaundy fly away way out", "Vaundy way out FLAC", "Vaundy 2026"],
        "hits": {"Vaundy fly away way out": 42, "Vaundy way out FLAC": 17, "Vaundy 2026": 9},
        "fallback": False,
        "candidate_count": 5,
        "candidates": [
            {"username": "lossless_jp", "filename": "music\\Vaundy\\fly away - way out\\01 - Vaundy - fly away.flac",
             "name": "01 - Vaundy - fly away.flac", "folder": "fly away - way out", "size": 38_000_000,
             "length": 259, "bitrate": 1171, "extension": "flac", "locked": False,
             "free_upload_slot": True, "upload_speed_kbps": 512000, "queue_length": 0,
             "locked_file_count": 0, "queries": ["Vaundy fly away way out", "Vaundy way out FLAC"]},
            {"username": "lossless_jp", "filename": "music\\Vaundy\\fly away - way out\\02 - yama - way out.flac",
             "name": "02 - yama - way out.flac", "folder": "fly away - way out", "size": 41_000_000,
             "length": 274, "bitrate": 1198, "extension": "flac", "locked": False,
             "free_upload_slot": True, "upload_speed_kbps": 512000, "queue_length": 0,
             "locked_file_count": 0, "queries": ["Vaundy fly away way out"]},
            {"username": "mp3only99", "filename": "mp3\\vaundy\\way out.mp3",
             "name": "way out.mp3", "folder": "vaundy", "size": 8_300_000,
             "length": 259, "bitrate": 256, "extension": "mp3", "locked": False,
             "free_upload_slot": True, "upload_speed_kbps": 128000, "queue_length": 3,
             "locked_file_count": 0, "queries": ["Vaundy 2026"]},
            {"username": "folderlocker", "filename": "music\\Vaundy\\Strobo\\01.flac",
             "name": "01.flac", "folder": "Strobo", "size": 40_000_000,
             "length": 260, "bitrate": 1230, "extension": "flac", "locked": True,
             "free_upload_slot": False, "upload_speed_kbps": 64000, "queue_length": 12,
             "locked_file_count": 2, "queries": ["Vaundy way out FLAC"]},
            {"username": "folderlocker", "filename": "music\\Vaundy\\Strobo\\02.flac",
             "name": "02.flac", "folder": "Strobo", "size": 39_000_000,
             "length": 250, "bitrate": 1248, "extension": "flac", "locked": True,
             "free_upload_slot": False, "upload_speed_kbps": 64000, "queue_length": 12,
             "locked_file_count": 2, "queries": ["Vaundy 2026"]},
        ],
    }
    j6 = job("Vaundy - way out", "/data/slskd/complete/incoming/vaundy-way-out", "downloading",
             {"year": "2026", "format": "FLAC"}, prompt=query_plan["prompt"], query_plan=query_plan)
    j7 = job("Utada Hikaru - First Love", "/data/slskd/complete/incoming/utada", "planning",
             {"year": "1999"}, prompt="Utada Hikaru First Love remaster")
    j8 = job("Yasushi Ishii - Hellsing OST", "/data/slskd/complete/incoming/hellsing", "searching",
             {"format": "FLAC"}, prompt="Hellsing soundtrack by Yasushi Ishii")
    j9 = job("Boards of Canada - Music Has the Right to Children",
             "/data/slskd/complete/boc", "manual", {"year": "1998", "format": "FLAC"})

    # decisions with distributions
    def dec(task, item, choice, conf, status, dist, cost=0.003, choices=None, context=None):
        return db.insert_decision(db_path, {
            "cache_key": f"mock-{task}-{item}-{choice}", "task_type": task, "item_id": item,
            "choices": choices if choices is not None else [{"id": c, "label": c} for c in dist],
            "context": context or {"mock": True},
            "result": {"choice": choice, "status": status, "rationale": "mock rationale",
                       "samples": [{"choice": choice, "self_confidence": conf, "rationale": "mock"}]},
            "distribution": dist, "provider": "mock", "model": "mock-model", "choice": choice,
            "confidence": conf, "status": status, "cached": False, "cost_usd": cost, "latency_ms": 420,
            "prompt_sha256": "abc123",
        })

    dec("pick_release", j1, "mock-mbid-1", 1.0, "auto", {"mock-mbid-1": 1.0, "ABSTAIN": 0.0},
        choices=[{"id": "mock-mbid-1", "label": "Vida (2007-04-25)",
                  "payload": {"id": "mock-mbid-1", "title": "Vida", "date": "2007-04-25"}}])
    dec("classify", j2, "game_nintendo", 0.8, "auto",
        {"game_nintendo": 0.8, "game_other": 0.2, "ABSTAIN": 0.0})
    dec("name_entity", j2, "GENERATED", 0.8, "auto", {"generated": 0.8},
        choices=[{"id": "generated", "label": "generated", "payload": {}}])
    # generative decision in review: no fixed options, so no radios and no Apply
    dec("romanize", j3, "GENERATED", 0.4, "review", {"generated": 0.4}, choices=[])
    dec("classify", j3, "anime", 1.0, "auto",
        {"anime": 1.0, "artist_album": 0.0, "ABSTAIN": 0.0})
    # lyrics_match with real candidates: the card can show a synced-lyrics
    # snippet, the track duration and the "No lyrics for this track" opt-out.
    dec("lyrics_match", j3, "ABSTAIN", 1.0, "review",
        {"match_0": 0.0, "match_1": 0.2, "ABSTAIN": 0.8},
        choices=[
            {"id": "match_0", "label": "LRCLIB — I Don't Like Mondays. — Groooovy",
             "payload": {"id": 88011, "artist": "I Don't Like Mondays.", "track": "Groooovy",
                         "album": "BLACK TORCH ED", "duration": 208,
                         "syncedLyrics": "[00:12.40] mock synced lyric line\n[00:16.80] second line\n"}},
            {"id": "match_1", "label": "LRCLIB — I Don't Like Mondays. — Groooovy (live)",
             "payload": {"id": 88042, "artist": "I Don't Like Mondays.", "track": "Groooovy",
                         "album": "BLACK TORCH ED (live)", "duration": 214,
                         "syncedLyrics": "[00:11.02] live take, different words\n[00:15.66] second live line\n"}},
        ],
        context={"file": "01. Groooovy.flac", "artist": "I Don't Like Mondays.",
                 "title": "Groooovy", "duration_s": 208})
    dec("classify", j4, "ABSTAIN", 0.6, "review",
        {"artist_album": 0.4, "ABSTAIN": 0.6}, cost=0.0033)
    pick = dec("pick_download", j6, "r0", 0.9, "auto", {"r0": 0.9, "r1": 0.1, "ABSTAIN": 0.0})
    db.update_job(db_path, j6, pick_decision_id=pick)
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
        (j6, "intake", "job_discovered", "info"),
        (j7, "intake", "job_discovered", "info"),
        (j8, "intake", "job_discovered", "info"),
        (j9, "intake", "job_discovered", "info"),
    ]:
        db.insert_event(db_path, iid, stage, level.upper(), event, {"mock": True})

    db.insert_enqueue(db_path, "vaundy way out", "lossless_jp",
                      [{"filename": "music\\Vaundy\\fly away - way out\\01 - Vaundy - fly away.flac"}],
                      job_id=j6)

    jobs = db.list_jobs(db_path)
    print(f"seeded mock db at {db_path}: {len(jobs)} jobs, "
          f"{len(db.list_decisions(db_path))} decisions, "
          f"{len(db.list_events(db_path, limit=1000))} events, 1 enqueue")


if __name__ == "__main__":
    s = get_settings()
    seed(s.db_path)
