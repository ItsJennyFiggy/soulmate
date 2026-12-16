"""Audio preview helpers shared by the web routes and the review payload.

Two concerns live here:

- which files may be streamed (`previewable`) — only real audio files under the
  slskd complete dir or our staging dir, using the same allowlist rule as the
  importer (`app.rules.path_under`), so a crafted `?path=` cannot read the DB,
  the rules file or anything else on the host;
- how durations and JSON payloads are displayed (`format_mmss`, `pretty_json`).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.rules import path_under

AUDIO_MIME = {
    ".flac": "audio/flac",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".wma": "audio/x-ms-wma",
}


def preview_roots(settings) -> list[Path]:
    """Directories the preview endpoint (and the play buttons) may serve."""
    return [Path(settings.slskd_complete_dir), Path(settings.staging_dir)]


def mime_for(path: str | Path | None) -> str | None:
    if not path:
        return None
    return AUDIO_MIME.get(Path(path).suffix.lower())


def previewable(settings, path: str | Path | None) -> str | None:
    """Resolved absolute path when it is a streamable audio file, else None."""
    if not path or not mime_for(path):
        return None
    roots = preview_roots(settings)
    if not path_under(path, roots):
        return None
    try:
        resolved = Path(path).resolve()
    except OSError:
        return None
    return str(resolved) if resolved.is_file() else None


def format_mmss(seconds: Any) -> str:
    """Track duration as m:ss ('' when unknown)."""
    try:
        total = round(float(seconds))
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    return f"{total // 60}:{total % 60:02d}"


def pretty_json(value: Any, indent: int = 2) -> str:
    """Pretty-printed JSON for <pre> blocks; falls back to the raw text."""
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except (json.JSONDecodeError, TypeError):
            return value
    try:
        return json.dumps(value, indent=indent, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)
