from __future__ import annotations

import json
import re
from pathlib import Path

from app import db
from app.decisions.engine import DecisionEngine
from app.decisions.schemas import APPLIED_STATUSES
from app.events import audit
from app.pipeline import classify as classify_mod
from app.pipeline import lyrics_stage, metadata, romanize
from app.pipeline.intake import stage_item
from app.pipeline.state import (
    AUDIO_EXTS,
    MAX_COMPONENT,
    iter_audio_files,
    read_tags,
    safe_join,
    sanitize_component,
)

# destination names follow the library's existing Picard layout ("NN - Title.ext")
_TRACK_RE = re.compile(r"\s*(\d+)")


def _clean_name(name: str) -> str:
    name = re.sub(r"[\[\(]\d{4}(?:\.\d{2}){0,2}[\]\)]", "", name)
    name = re.sub(r"\{[^}]*\}", "", name)
    name = re.sub(r"\[(FLAC|MP3|WAV|OGG|AAC|M4A)\]", "", name, flags=re.IGNORECASE)
    return name.strip(" -_")


ENTITY_SCHEMA = {
    "type": "object",
    "properties": {
        "entity": {"type": "string",
                   "description": "short clean name for the series (anime) or game (OST)"},
        "entity_en": {"type": ["string", "null"],
                      "description": "english/romanized alias if the entity is non-latin"},
    },
    "required": ["entity"],
}


def _fields(name: str, hints: dict, tags: dict, release: dict, rom: dict, ent: str) -> dict:
    base = _clean_name(name)
    return {
        "artist": sanitize_component(rom.get("romanized_artist") or tags.get("albumartist") or tags.get("artist") or release.get("artist") or "Unknown Artist"),
        "album": sanitize_component(rom.get("romanized_album") or tags.get("album") or release.get("title") or base),
        "title": sanitize_component(rom.get("romanized_title") or tags.get("title") or base),
        "game_title": sanitize_component(ent or release.get("title") or base),
        "series": sanitize_component(ent or base),
        "year": hints.get("year") or (release.get("date") or "")[:4] or "",
        "catalog": hints.get("catalog") or release.get("barcode") or "",
        "format": hints.get("format", ""),
    }


def _dir_fields(item: dict, meta: dict, romanized: dict, cls: dict, entity: dict | None) -> dict:
    hints = json.loads(item.get("hints_json") or "{}")
    tags = next(iter(meta.get("tags_by_file", {}).values()), {})
    release = meta.get("release") or {}
    rom = romanized.get("romanized") or {}
    return _fields(item["name"], hints, tags, release, rom, (entity or {}).get("entity") or "")


def dir_fields_from_plan(job: dict, plan: dict | None, release: dict | None = None) -> dict:
    """Same fields as the pipeline used, reconstructed from a stored plan so
    destinations can be rendered without re-running metadata/romanization."""
    plan = plan or {}
    hints = json.loads(job.get("hints_json") or "{}")
    tags = next((f.get("tags") or {} for f in plan.get("files") or [] if f.get("tags")), {})
    rel = release if release is not None else ((plan.get("metadata") or {}).get("release") or {})
    entity = (plan.get("entity") or {}).get("entity") or ""
    return _fields(job["name"], hints, tags, rel or {}, plan.get("romanized") or {}, entity)


def _render_dir(template: str, fields: dict) -> str:
    out = template
    for k, v in fields.items():
        out = out.replace("{" + k + "}", str(v))
    return out.strip("/")


def _track_number(tags: dict) -> str:
    """Zero-padded track number from a tag value like "3", "03" or "3/12"."""
    m = _TRACK_RE.match(str(tags.get("tracknumber") or ""))
    if not m or int(m.group(1)) <= 0:
        return ""
    return f"{int(m.group(1)):02d}"


def _fit(stem: str, ext: str, dup: int = 1) -> str:
    """Assemble a filename that keeps its extension and collision suffix."""
    suffix = "" if dup < 2 else f" ({dup})"
    return f"{stem[: MAX_COMPONENT - len(suffix) - len(ext)].rstrip()}{suffix}{ext}"


def _name_parts(src: Path, tags: dict) -> tuple[str, str]:
    """Stem and extension for a destination file: "NN - Title" / ".flac"."""
    if src.suffix.lower() not in AUDIO_EXTS:
        return sanitize_component(src.name), ""  # covers, logs: name untouched
    side = _track_number(tags)
    raw_title = str(tags.get("title") or "").strip()
    if raw_title:
        title = sanitize_component(raw_title)
    else:
        # no title tag: fall back to the source stem, dropping a leading
        # "NN - "/"NN. " so the track number is not doubled ("07 - 07 - ...")
        stem = src.stem
        if side:
            stripped = re.sub(rf"^\s*{re.escape(side)}\s*[-.\u2013]\s*", "", stem)
            stem = stripped or stem
        title = sanitize_component(stem)
    return (f"{side} - {title}" if side else title), src.suffix


def destination_filename(src: Path, tags: dict) -> str:
    """Picard-style name from the file's own tags: "NN - Title.ext".

    Track number zero-padded to two digits, title only (the artist lives in the
    parent folder), source extension and case kept. Without a track number the
    name is "Title.ext"; without a title tag the sanitized source stem is used.
    """
    return _fit(*_name_parts(src, tags))


def destination_filenames(entries: list[tuple[Path, dict]]) -> list[str]:
    """Destination names for `entries` [(src, tags)], in the same order.

    Clashes get " (2)", " (3)", ... numbered by source name so the plan is
    stable across runs.
    """
    tags_by_src = dict(entries)
    taken: set[str] = set()
    names: dict[Path, str] = {}
    for src in sorted(tags_by_src, key=lambda p: (p.name, str(p))):
        stem, ext = _name_parts(src, tags_by_src[src])
        dup = 1
        name = _fit(stem, ext, dup)
        while name in taken:
            dup += 1
            name = _fit(stem, ext, dup)
        taken.add(name)
        names[src] = name
    return [names[src] for src, _tags in entries]


def render_rule_destination(
    rules, job: dict, plan: dict | None, rule_id: str, release: dict | None = None
) -> str | None:
    """Render the absolute destination for `rule_id` with the job's own fields
    (used by the review payload so every choice shows where it would land)."""
    template = next((r.dir for r in rules.routing if r.id == rule_id), None)
    if not template:
        return None
    try:
        rel = _render_dir(template, dir_fields_from_plan(job, plan, release=release))
        return str(safe_join(Path(rules.library_root), rel))
    except (ValueError, KeyError, TypeError):
        return None



async def run_item(settings, rules, engine: DecisionEngine, db_path: Path, item: dict) -> dict:
    item_id = item["id"]
    audit(db_path, "pipeline", "run_started", item_id=item_id, name=item["name"], dry_run=settings.dry_run)
    try:
        work_path = Path(stage_item(settings, db_path, item))
        meta = await metadata.resolve_metadata(settings, rules, engine, db_path, item, work_path)
        rom = await romanize.romanize_titles(settings, rules, engine, db_path, item, meta)
        cls = await classify_mod.classify_item(settings, rules, engine, db_path, item, meta, rom)

        # for non artist/album rules (anime, game OSTs) extract a clean entity
        # name (series / game title) instead of using the raw folder name
        entity = None
        entity_review = False
        if cls.get("rule") and cls["rule"] != "artist_album":
            sample_tags = next(iter(meta.get("tags_by_file", {}).values()), {})
            res = await engine.decide(
                "name_entity", None,
                {
                    "rule": cls["rule"],
                    "item_name": item["name"],
                    "tags": {k: v for k, v in sample_tags.items() if k in ("artist", "album", "title")},
                    "mb_release": {k: (meta.get("release") or {}).get(k)
                                   for k in ("title", "artist", "release_group_title")},
                },
                item_id=item_id, output_schema=ENTITY_SCHEMA,
            )
            if res.status in APPLIED_STATUSES and res.choice.startswith("GENERATED:"):
                entity = json.loads(res.choice[len("GENERATED:"):])
                audit(db_path, "pipeline", "entity_extracted", item_id=item_id,
                      rule=cls["rule"], entity=entity, confidence=round(res.confidence, 3))
            elif res.status == "overridden":
                # a human folder-name override replays as the raw value, not GENERATED:
                entity = {"entity": res.choice, "entity_en": None}
                audit(db_path, "pipeline", "entity_overridden", item_id=item_id,
                      rule=cls["rule"], entity=entity)
            else:
                entity_review = True
                audit(db_path, "pipeline", "entity_needs_review", item_id=item_id,
                      confidence=round(res.confidence, 3), level="warning")

        lyrics = await lyrics_stage.fetch_lyrics(settings, rules, engine, db_path, item, meta, work_path)

        fields = _dir_fields(item, meta, rom, cls, entity)
        rule = cls.get("rule") or "artist_album"
        rule_dir = next((r.dir for r in rules.routing if r.id == rule), "{artist}/{album}")
        dest_rel = _render_dir(rule_dir, fields)

        tagged = [(src, read_tags(src)) for src in iter_audio_files(work_path)]
        files = []
        for (src, tags), name in zip(tagged, destination_filenames(tagged)):
            dst_rel = f"{dest_rel}/{name}"
            files.append({
                "src": str(src),
                "dst": str(safe_join(Path(rules.library_root), dst_rel)),
                "dst_rel": dst_rel,
                "tags": tags,
                "has_lyrics": str(src) in lyrics,
            })

        needs_review = entity_review or any(
            d.get("needs_review") for d in (meta, rom, cls) if isinstance(d, dict)
        )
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
            "entity": entity,
            "decisions": [d["decision"] for d in (meta, rom, cls) if isinstance(d, dict) and "decision" in d],
            "needs_review": needs_review,
        }
        state = "needs_review" if needs_review else "planned"
        db.update_job(db_path, item_id, state=state, plan_json=json.dumps(plan, default=str))
        audit(db_path, "pipeline", "plan_built", item_id=item_id, state=state,
              destination=plan["destination_dir"], files=len(files), dry_run=settings.dry_run)
        return plan
    except Exception as exc:
        db.update_job(db_path, item_id, state="failed", error=repr(exc))
        audit(db_path, "pipeline", "run_failed", item_id=item_id, level="error", error=repr(exc))
        raise


async def run_all(settings, rules, engine: DecisionEngine, db_path: Path) -> list[dict]:
    plans = []
    for item in db.list_jobs(db_path):
        if item["state"] in ("discovered", "staged", "failed"):
            try:
                plans.append(await run_item(settings, rules, engine, db_path, item))
            except Exception as exc:
                audit(db_path, "pipeline", "run_all_item_failed", item_id=item["id"], level="error", error=repr(exc))
                plans.append({"item_id": item["id"], "error": repr(exc)})
    return plans
