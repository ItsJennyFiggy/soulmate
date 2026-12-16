from __future__ import annotations

import asyncio
import time
from pathlib import Path

import httpx
import structlog

from app import db

log = structlog.get_logger("soulmate.musicbrainz")

MB_BASE = "https://musicbrainz.org/ws/2"
UA = "soulmate/0.1.0 (self-hosted music organizer; contact: root@localhost)"


def _track_count(release: dict) -> int | None:
    """Total tracks, so two editions with the same title can be told apart.

    MusicBrainz exposes `track-count` on the release and per medium; either is
    enough, and a release without media data simply returns None.
    """
    total = release.get("track-count")
    if total:
        return int(total)
    media = release.get("media") or []
    counts = [int(m.get("track-count") or len(m.get("tracks") or [])) for m in media]
    return sum(counts) if counts and all(counts) else None


class MusicBrainzClient:
    def __init__(self, db_path: Path, client: httpx.AsyncClient | None = None):
        self.db_path = db_path
        self.client = client or httpx.AsyncClient(
            base_url=MB_BASE, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30.0
        )
        self._last_call = 0.0

    async def _get(self, path: str, params: dict) -> dict:
        from app import mock as mockmod

        if mockmod.enabled() and path == "/release/":
            return mockmod.MOCK_MB_RELEASE
        key = f"{path}?{params}"
        cached = db.cache_get(self.db_path, key)
        if cached is not None:
            return cached
        # MusicBrainz rate limit: 1 req/s; retry 429/5xx with backoff
        for attempt in range(3):
            elapsed = time.monotonic() - self._last_call
            if elapsed < 1.05:
                await asyncio.sleep(1.05 - elapsed)
            self._last_call = time.monotonic()
            resp = await self.client.get(path, params={**params, "fmt": "json"})
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                await asyncio.sleep(2.0 * (attempt + 1))
                continue
            resp.raise_for_status()
            data = resp.json()
            db.cache_put(self.db_path, key, data)
            return data
        raise httpx.HTTPStatusError("musicbrainz unavailable after retries", request=resp.request, response=resp)

    async def find_by_barcode(self, barcode: str) -> list[dict]:
        data = await self._get("/release/", {"query": f'barcode:"{barcode}"', "limit": 10})
        return [self._flatten(r) for r in data.get("releases", [])]

    async def search_release(self, artist: str, title: str, limit: int = 10) -> list[dict]:
        q = f'artist:"{artist}" AND release:"{title}"'
        data = await self._get("/release/", {"query": q, "limit": limit})
        return [self._flatten(r) for r in data.get("releases", [])]

    async def release_recordings(self, mbid: str) -> list[dict]:
        data = await self._get(f"/release/{mbid}", {"inc": "recordings+artist-credits"})
        out = []
        for medium in data.get("media", []):
            for track in medium.get("tracks", []):
                rec = track.get("recording", {})
                out.append({
                    "recording_id": rec.get("id"),
                    "title": rec.get("title"),
                    "length_ms": rec.get("length"),
                    "track_number": track.get("number"),
                    "position": track.get("position"),
                })
        return out

    @staticmethod
    def _flatten(r: dict) -> dict:
        return {
            "id": r.get("id"),
            "title": r.get("title"),
            "date": r.get("date"),
            "country": r.get("country"),
            "barcode": r.get("barcode"),
            "status": r.get("status"),
            "artist": (r.get("artist-credit") or [{}])[0].get("name"),
            "label": (r.get("label-info") or [{}])[0].get("label", {}).get("name"),
            "release_group_type": (r.get("release-group") or {}).get("type"),
            "release_group_title": (r.get("release-group") or {}).get("title"),
            "track_count": _track_count(r),
        }
