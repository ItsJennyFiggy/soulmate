from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app import db
from app.decisions.providers.base import RawSample
from app.pipeline import intake, runner
from app.pipeline.importer import apply_plan, load_plan


def wire_engine(engine, mock_provider):
    mock = mock_provider({
        "classify": [[RawSample("artist_album", None, 0.95, "regular album")]],
        "pick_release": [[RawSample("mbid-1", None, 0.9, "catalog match")]],
    })
    engine.providers = {"chat": mock}
    return mock


async def test_scan_and_plan_dry_run(settings, rules, dbp, engine, mock_provider, album_dir):
    wire_engine(engine, mock_provider)
    new = intake.scan_source(settings, dbp)
    assert len(new) == 1
    item = db.get_job(dbp, new[0])
    assert item["state"] == "discovered"
    assert item["hints_json"]  # parsed hints
    hints = json.loads(item["hints_json"])
    assert hints.get("catalog") == "TEST-0001"
    assert hints.get("format") == "FLAC"
    assert hints.get("year") == "2007"

    plan = await runner.run_item(settings, rules, engine, dbp, item)
    assert plan["rule"] == "artist_album"
    assert len(plan["files"]) == 2
    dest = Path(plan["destination_dir"])
    assert rules.library_root in str(dest)
    assert plan["destination_rel"].startswith("Test Artist/")
    # dry-run: nothing written to the library
    assert list(Path(settings.library_dir).rglob("*.wav")) == []
    item = db.get_job(dbp, item["id"])
    assert item["state"] == "planned"


async def test_import_hardlinks_files(settings, rules, dbp, engine, mock_provider, album_dir):
    wire_engine(engine, mock_provider)
    rules.import_mode = "hardlink"
    (item_id,) = intake.scan_source(settings, dbp)
    item = db.get_job(dbp, item_id)
    plan = await runner.run_item(settings, rules, engine, dbp, item)

    settings.dry_run = False
    result = apply_plan(settings, rules, dbp, item, plan)
    assert result["dry_run"] is False
    assert result["files"] == 2
    imported = list(Path(settings.library_dir).rglob("*.wav"))
    assert len(imported) == 2
    # hardlink: same inode as the source
    srcs = [Path(f["src"]) for f in plan["files"]]
    for s in srcs:
        matches = [p for p in imported if p.name == s.name]
        assert matches and os.stat(matches[0]).st_ino == os.stat(s).st_ino
    assert db.get_job(dbp, item_id)["state"] == "imported"


async def test_dry_run_import_writes_nothing(settings, rules, dbp, engine, mock_provider, album_dir):
    wire_engine(engine, mock_provider)
    (item_id,) = intake.scan_source(settings, dbp)
    item = db.get_job(dbp, item_id)
    plan = await runner.run_item(settings, rules, engine, dbp, item)
    result = apply_plan(settings, rules, dbp, item, plan)
    assert result["dry_run"] is True
    assert list(Path(settings.library_dir).rglob("*")) == []


async def test_classify_override_wins(settings, rules, dbp, engine, mock_provider, album_dir):
    wire_engine(engine, mock_provider)
    (item_id,) = intake.scan_source(settings, dbp)
    item = db.get_job(dbp, item_id)
    db.update_job(dbp, item_id, overrides_json=json.dumps({"classify": "game_other"}))
    item = db.get_job(dbp, item_id)
    plan = await runner.run_item(settings, rules, engine, dbp, item)
    assert plan["rule"] == "game_other"
    assert plan["destination_rel"].startswith("Game OSTs - Non-Nintendo/")


async def test_scan_is_idempotent(settings, dbp, album_dir):
    assert len(intake.scan_source(settings, dbp)) == 1
    assert intake.scan_source(settings, dbp) == []


async def test_entity_extraction_for_non_artist_rules(settings, rules, dbp, engine, mock_provider, album_dir):
    mock = mock_provider({
        "classify": [[RawSample("anime", None, 0.95, "anime ED single")]],
        "name_entity": [[RawSample(None, {"entity": "BLACK TORCH", "entity_en": None}, 0.95, "series name")]],
        "pick_release": [[RawSample("mbid-1", None, 0.9, "catalog match")]],
    })
    engine.providers = {"chat": mock}
    (item_id,) = intake.scan_source(settings, dbp)
    item = db.get_job(dbp, item_id)
    plan = await runner.run_item(settings, rules, engine, dbp, item)
    assert plan["rule"] == "anime"
    assert plan["destination_rel"].startswith("Anime/BLACK TORCH")
    assert plan["entity"] == {"entity": "BLACK TORCH", "entity_en": None}
