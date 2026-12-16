from __future__ import annotations

import os
from pathlib import Path

import pytest

from app import db
from app.decisions.providers.base import RawSample
from app.pipeline import intake, runner
from app.pipeline.importer import apply_plan
from app.rules import load_rules

REPO = Path(__file__).resolve().parent.parent


def wire_engine(engine, mock_provider):
    engine.providers = {"chat": mock_provider({
        "classify": [[RawSample("artist_album", None, 0.95, "regular album")]],
        "pick_release": [[RawSample("mbid-1", None, 0.9, "catalog match")]],
    })}


async def plan_and_unset_dry_run(settings, rules, dbp, engine, mock_provider, album_dir):
    wire_engine(engine, mock_provider)
    (job_id,) = intake.scan_source(settings, dbp)
    job = db.get_job(dbp, job_id)
    plan = await runner.run_item(settings, rules, engine, dbp, job)
    settings.dry_run = False
    return db.get_job(dbp, job_id), plan


async def test_import_mode_move_is_default(settings, rules, dbp, engine, mock_provider, album_dir):
    job, plan = await plan_and_unset_dry_run(settings, rules, dbp, engine, mock_provider, album_dir)
    assert rules.import_mode == "move"

    result = apply_plan(settings, rules, dbp, job, plan)
    assert result == {"dry_run": False, "mode": "move", "destination": plan["destination_dir"], "files": 2}
    imported = sorted(Path(settings.library_dir).rglob("*.wav"))
    assert [p.name for p in imported] == ["01 - First Song.wav", "02 - Second Song.wav"]
    # move: nothing left in the slskd complete dir
    assert not any(Path(f["src"]).exists() for f in plan["files"])
    assert db.get_job(dbp, job["id"])["state"] == "imported"


async def test_import_mode_hardlink_keeps_source(settings, rules, dbp, engine, mock_provider, album_dir):
    rules.import_mode = "hardlink"
    job, plan = await plan_and_unset_dry_run(settings, rules, dbp, engine, mock_provider, album_dir)

    result = apply_plan(settings, rules, dbp, job, plan)
    assert result["mode"] == "hardlink"
    imported = {p.name: p for p in Path(settings.library_dir).rglob("*.wav")}
    for entry in plan["files"]:
        src = Path(entry["src"])
        assert src.exists()  # hardlink leaves the source in place
        assert os.stat(imported[src.name]).st_ino == os.stat(src).st_ino


async def test_import_mode_copy_keeps_source_and_inode(settings, rules, dbp, engine, mock_provider, album_dir):
    rules.import_mode = "copy"
    job, plan = await plan_and_unset_dry_run(settings, rules, dbp, engine, mock_provider, album_dir)

    result = apply_plan(settings, rules, dbp, job, plan)
    assert result["mode"] == "copy"
    imported = {p.name: p for p in Path(settings.library_dir).rglob("*.wav")}
    for entry in plan["files"]:
        src = Path(entry["src"])
        assert src.exists()
        assert os.stat(imported[src.name]).st_ino != os.stat(src).st_ino


async def test_dry_run_ignores_import_mode(settings, rules, dbp, engine, mock_provider, album_dir):
    rules.import_mode = "copy"
    wire_engine(engine, mock_provider)
    (job_id,) = intake.scan_source(settings, dbp)
    job = db.get_job(dbp, job_id)
    plan = await runner.run_item(settings, rules, engine, dbp, job)
    result = apply_plan(settings, rules, dbp, job, plan)
    assert result["dry_run"] is True
    assert result["mode"] == "copy"
    assert list(Path(settings.library_dir).rglob("*")) == []


def test_invalid_import_mode_rejected(tmp_path):
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text(
        (REPO / "config" / "rules.example.yaml").read_text().replace("import_mode: move", "import_mode: sideways"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="import_mode"):
        load_rules(rules_path)


def test_import_mode_defaults_to_move_when_absent(tmp_path):
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text("version: 1\nlibrary_root: /library\n", encoding="utf-8")
    assert load_rules(rules_path).import_mode == "move"
