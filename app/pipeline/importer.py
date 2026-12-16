from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from app import db
from app.events import audit
from app.pipeline.state import safe_join, write_tags


def _place(src: Path, dst: Path, mode: str) -> str:
    """Put a file at dst. Returns the transfer actually used."""
    if mode == "hardlink":
        try:
            os.link(src, dst)  # same filesystem: instant, no copy
            return "hardlink"
        except OSError:
            shutil.copy2(src, dst)  # cross-device: hardlinks cannot cross mounts
            return "copy"
    if mode == "copy":
        shutil.copy2(src, dst)
        return "copy"
    shutil.move(str(src), str(dst))  # default: slskd shares the library dir
    return "move"


def apply_plan(settings, rules, db_path: Path, item: dict, plan: dict) -> dict:
    """Apply an approved plan. In dry-run mode only a preview is logged."""
    item_id = item["id"]
    library_root = Path(rules.library_root)
    allow = [Path(p) for p in rules.path_allowlist] + [Path(settings.staging_dir), Path(settings.quarantine_dir)]

    def allowed(p: Path) -> bool:
        rp = p.resolve()
        return any(rp == a.resolve() or a.resolve() in rp.parents for a in allow)

    if settings.dry_run:
        audit(db_path, "import", "dry_run_preview", item_id=item_id, level="warning",
              destination=plan["destination_dir"], files=len(plan["files"]),
              note="SOULMATE_DRY_RUN=true: nothing written")
        return {"dry_run": True, "mode": getattr(rules, "import_mode", "move"),
                "destination": plan["destination_dir"], "files": len(plan["files"])}

    mode = getattr(rules, "import_mode", "move")
    written = []
    for entry in plan["files"]:
        src = Path(entry["src"])
        dst = Path(entry["dst"])
        if not allowed(dst):
            raise ValueError(f"destination not in allowlist: {dst}")
        dst = safe_join(library_root, plan["destination_rel"] + "/" + Path(entry["dst_rel"]).name)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            qdir = Path(settings.quarantine_dir) / str(item_id)
            qdir.mkdir(parents=True, exist_ok=True)
            qdst = qdir / src.name
            shutil.move(str(src), str(qdst))
            audit(db_path, "import", "conflict_quarantined", item_id=item_id, level="warning",
                  src=str(src), quarantined_to=str(qdst), conflicting=str(dst))
            continue
        _place(src, dst, mode)
        written.append(str(dst))
        # tags: keep existing + romanized overrides
        tags = dict(entry.get("tags") or {})
        rom = plan.get("romanized")
        if rom:
            if rom.get("romanized_title"):
                tags["title"] = rom["romanized_title"]
            if rom.get("romanized_artist"):
                tags["artist"] = rom["romanized_artist"]
        write_tags(dst, {k: v for k, v in tags.items() if k in ("title", "artist", "album", "albumartist", "date", "tracknumber", "catalognum")})
        audit(db_path, "import", "file_imported", item_id=item_id, src=str(src), dst=str(dst), mode=mode)

    # lyrics sidecars: <track basename>.lrc next to the imported audio file
    for src_str, lmeta in (plan.get("lyrics") or {}).items():
        src = Path(src_str)
        match = next((w for w in written if Path(w).name == src.name), None)
        if match and lmeta.get("lrc"):
            lrc_path = Path(match).with_suffix(".lrc")
            lrc_path.write_text(lmeta["lrc"], encoding="utf-8")
            audit(db_path, "import", "lyrics_written", item_id=item_id, path=str(lrc_path),
                  source=lmeta.get("source"))

    db.update_job(db_path, item_id, state="imported")
    audit(db_path, "import", "item_imported", item_id=item_id, files=len(written),
          destination=plan["destination_dir"])
    return {"dry_run": False, "mode": mode, "destination": plan["destination_dir"],
            "files": len(written)}


def load_plan(item: dict) -> dict:
    return json.loads(item.get("plan_json") or "{}")
