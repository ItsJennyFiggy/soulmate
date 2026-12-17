from __future__ import annotations

import os
import re
from pathlib import Path

# acquisition stages come first, then the existing enrich/import pipeline.
# `manual` = a manual slskd grab that skipped acquisition planning.
STATES = [
    "planning", "searching", "decided", "downloading",
    "discovered", "staged", "planned", "needs_review", "approved", "imported",
    "quarantined", "failed", "manual",
]

AUDIO_EXTS = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".wma", ".aac"}
MAX_COMPONENT = 120  # longest single path component we write (dir name or file name)

_JAPANESE_RE = re.compile(r"[぀-ヿ一-鿿]")
_CATALOG_RE = re.compile(r"\{([A-Z0-9][A-Z0-9\-]{3,})\}")
_YEAR_RE = re.compile(r"(?:\[|\()((?:19|20)\d{2})(?:\.|\)|\])")
_FORMAT_RE = re.compile(r"\[(FLAC|MP3|WAV|OGG|AAC|M4A)\]", re.IGNORECASE)


def parse_folder_hints(name: str) -> dict:
    hints = {}
    m = _CATALOG_RE.search(name)
    if m:
        hints["catalog"] = m.group(1)
    m = _YEAR_RE.search(name)
    if m:
        hints["year"] = m.group(1)
    m = _FORMAT_RE.search(name)
    if m:
        hints["format"] = m.group(1).upper()
    if _JAPANESE_RE.search(name):
        hints["japanese"] = True
    return hints


def is_japanese(text: str) -> bool:
    return bool(_JAPANESE_RE.search(text or ""))


def sanitize_component(name: str) -> str:
    """Make a single path component safe: no separators, no traversal, no control chars."""
    name = name.replace("/", "-").replace("\\", "-")
    name = re.sub(r"[\x00-\x1f]", "", name)
    name = name.strip().strip(".")
    if name in ("", ".", ".."):
        name = "_"
    return name[:MAX_COMPONENT]


def safe_join(root: Path, rel: str) -> Path:
    """Join and verify the result stays under root (allowlist enforced by caller)."""
    root = root.resolve()
    p = (root / rel).resolve()
    if p != root and root not in p.parents:
        raise ValueError(f"path escapes root: {rel!r}")
    return p


def iter_audio_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.suffix.lower() in AUDIO_EXTS else []
    out = []
    for dirpath, _dirnames, filenames in os.walk(path):
        for fn in sorted(filenames):
            if Path(fn).suffix.lower() in AUDIO_EXTS:
                out.append(Path(dirpath) / fn)
    return sorted(out)


def read_tags(path: Path) -> dict:
    try:
        import mutagen

        f = mutagen.File(str(path), easy=True)
        if f is None:
            return {}
        tags = {}
        for key in ("title", "artist", "album", "albumartist", "date", "tracknumber", "catalognum"):
            v = f.tags.get(key) if f.tags else None
            if v:
                tags[key] = v[0] if isinstance(v, list) else str(v)
        info = getattr(f, "info", None)
        if info is not None:
            tags["length_s"] = round(getattr(info, "length", 0.0), 1)
            tags["bitrate"] = getattr(info, "bitrate", 0) or 0
        return tags
    except Exception:
        return {}


def write_tags(path: Path, tags: dict) -> None:
    import mutagen

    f = mutagen.File(str(path), easy=True)
    if f is None:
        return
    if f.tags is None:
        f.add_tags()
    for k, v in tags.items():
        if v:
            f.tags[k] = [str(v)]
    f.save()
