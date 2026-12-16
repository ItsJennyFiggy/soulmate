from __future__ import annotations

import shutil
from pathlib import Path

from app import db
from app.events import audit
from app.pipeline.state import parse_folder_hints


def scan_source(settings, db_path: Path) -> list[int]:
    """Register new entries in the slskd complete dir as items. Returns new item ids."""
    complete = Path(settings.slskd_complete_dir)
    if not complete.is_dir():
        audit(db_path, "intake", "source_dir_missing", level="error", path=str(complete))
        return []
    new_ids: list[int] = []
    for entry in sorted(complete.iterdir()):
        if entry.name.startswith("."):
            continue
        existing = db.get_item_by_source(db_path, str(entry))
        if existing:
            continue
        hints = parse_folder_hints(entry.name)
        item_id = db.insert_item(db_path, entry.name, str(entry), hints)
        if item_id:
            audit(db_path, "intake", "item_discovered", item_id=item_id, name=entry.name, hints=hints)
            new_ids.append(item_id)
    if not new_ids:
        audit(db_path, "intake", "scan_no_new_items", path=str(complete))
    return new_ids


def stage_item(settings, db_path: Path, item: dict) -> str:
    """Move the item into staging. In dry-run mode the source path is used as-is."""
    src = Path(item["source_path"])
    if settings.dry_run:
        db.update_item(db_path, item["id"], state="staged", staging_path=str(src))
        audit(db_path, "intake", "item_staged_dry_run", item_id=item["id"], src=str(src))
        return str(src)
    staging_root = Path(settings.staging_dir)
    staging_root.mkdir(parents=True, exist_ok=True)
    dst = staging_root / src.name
    if dst.exists():
        shutil.rmtree(dst) if dst.is_dir() else dst.unlink()
    shutil.move(str(src), str(dst))
    db.update_item(db_path, item["id"], state="staged", staging_path=str(dst))
    audit(db_path, "intake", "item_staged", item_id=item["id"], src=str(src), dst=str(dst))
    return str(dst)
