from __future__ import annotations

import json
import re
from pathlib import Path

from app import db
from app.decisions.engine import DecisionEngine
from app.events import audit
from app.pipeline import classify as classify_mod
from app.pipeline import lyrics_stage, metadata, romanize
from app.pipeline.intake import stage_item
from app.pipeline.state import (
    iter_audio_files,
    read_tags,
    safe_join,
    sanitize_component,
)


def _clean_name(name: str) -> str:
    name = re.sub(r"[\[\(]\d{4}(?:\.\d{2}){0,2}[\]\)]", "", name)
    name = re.sub(r"\{[^}]*\}", "", name)
    name = re.sub(r"\[(FLAC|MP3|WAV|OGG|AAC|M4A)\]", "", name, flags=re.IGNORECASE)
    return name.strip(" -_")


def _dir_fields(item: dict, meta: dict, romanized: dict, cls: dict) -> dict:
    hints = json.loads(item.get("hints_json") or "{}")
    tags = next(iter(meta.get("tags_by_file", {}).values()), {})
    release = meta.get("release") or {}
    rom = romanized.get("romanized") or {}
    base = _clean_name(item["name"])
    return {
        "artist": sanitize_component(rom.get("romanized_artist") or tags.get("albumartist") or tags.get("artist") or release.get("artist") or "Unknown Artist"),
        "album": sanitize_component(tags.get("album") or release.get("title") or base),
        "title": sanitize_component(rom.get("romanized_title") or tags.get("title") or base),
        "game_title": sanitize_component(release.get("title") or base),
        "series": sanitize_component(base),
        "year": hints.get("year") or (release.get("date") or "")[:4] or "",
        "catalog": hints.get("catalog") or release.get("barcode") or "",
        "format": hints.get("format", ""),
    }


def _render_dir(template: str, fields: dict) -> str:
    out = template
    for k, v in fields.items():
        out = out.replace("{" + k + "}", str(v))
    return out.strip("/")


async def run_item(settings, rules, engine: DecisionEngine, db_path: Path, item: dict) -> dict:
    item_id = item["id"]
    audit(db_path, "pipeline", "run_started", item_id=item_id, name=item["name"], dry_run=settings.dry_run)
    try:
        work_path = Path(stage_item(settings, db_path, item))
        meta = await metadata.resolve_metadata(settings, rules, engine, db_path, item, work_path)
        rom = await romanize.romanize_titles(settings, rules, engine, db_path, item, meta)
        cls = await classify_mod.classify_item(settings, rules, engine, db_path, item, meta, rom)
        lyrics = await lyrics_stage.fetch_lyrics(settings, rules, engine, db_path, item, meta, work_path)

        fields = _dir_fields(item, meta, rom, cls)
        rule = cls.get("rule") or "artist_album"
        rule_dir = next((r.dir for r in rules.routing if r.id == rule), "{artist}/{album}")
        dest_rel = _render_dir(rule_dir, fields)

        files = []
        for src in iter_audio_files(work_path):
            tags = read_tags(src)
            dst_rel = f"{dest_rel}/{sanitize_component(src.name)}"
            files.append({
                "src": str(src),
                "dst": str(safe_join(Path(rules.library_root), dst_rel)),
                "dst_rel": dst_rel,
                "tags": tags,
                "has_lyrics": str(src) in lyrics,
            })

        needs_review = any(d.get("needs_review") for d in (meta, rom, cls) if isinstance(d, dict))
        plan = {
            "item_id": item_id,
            "dry_run": settings.dry_run,
            "rule": rule,
            "destination_dir": str(safe_join(Path(rules.library_root), dest_rel)),
            "destination_rel": dest_rel,
            "files": files,
            "lyrics": {k: {"source": v["source"], "confidence": v["confidence"], "lrc": v["lrc"]} for k, v in lyrics.items()},
            "metadata": {"release": meta.get("release")},
            "romanized": rom.get("romanized"),
            "decisions": [d["decision"] for d in (meta, rom, cls) if isinstance(d, dict) and "decision" in d],
            "needs_review": needs_review,
        }
        state = "needs_review" if needs_review else "planned"
        db.update_item(db_path, item_id, state=state, plan_json=json.dumps(plan, default=str))
        audit(db_path, "pipeline", "plan_built", item_id=item_id, state=state,
              destination=plan["destination_dir"], files=len(files), dry_run=settings.dry_run)
        return plan
    except Exception as exc:
        db.update_item(db_path, item_id, state="failed", error=repr(exc))
        audit(db_path, "pipeline", "run_failed", item_id=item_id, level="error", error=repr(exc))
        raise


async def run_all(settings, rules, engine: DecisionEngine, db_path: Path) -> list[dict]:
    plans = []
    for item in db.list_items(db_path):
        if item["state"] in ("discovered", "staged", "failed"):
            try:
                plans.append(await run_item(settings, rules, engine, db_path, item))
            except Exception as exc:
                audit(db_path, "pipeline", "run_all_item_failed", item_id=item["id"], level="error", error=repr(exc))
                plans.append({"item_id": item["id"], "error": repr(exc)})
    return plans
