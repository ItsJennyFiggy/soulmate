from __future__ import annotations

from pathlib import Path

import structlog

from app import db

_log = structlog.get_logger("soulmate.audit")


def audit(
    db_path: Path,
    stage: str,
    event: str,
    *,
    item_id: int | None = None,
    level: str = "info",
    **data,
) -> None:
    """Record one audit event: JSON log line on stdout + row in the events table."""
    db.insert_event(db_path, item_id, stage, level.upper(), event, data)
    getattr(_log, level.lower(), _log.info)(event, stage=stage, item_id=item_id, **data)
