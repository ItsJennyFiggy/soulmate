from __future__ import annotations

import httpx
import structlog

log = structlog.get_logger("soulmate.lyrics")

LRCLIB = "https://lrclib.net/api"


class LyricsClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(
            base_url=LRCLIB,
            timeout=30.0,
            headers={"User-Agent": "soulmate v0.1.0 (https://lrclib.net)"},
        )

    async def search(self, *, artist: str, track: str, album: str | None = None,
                     duration_s: float | None = None) -> list[dict]:
        from app import mock as mockmod

        if mockmod.enabled():
            return [] if "akiko" in artist.lower() else mockmod.MOCK_LYRICS
        params = {"artist_name": artist, "track_name": track}
        if album:
            params["album_name"] = album
        if duration_s:
            params["duration"] = int(round(duration_s))
        try:
            resp = await self.client.get("/search", params=params)
            resp.raise_for_status()
            data = resp.json()
            if not data and artist:
                # strict artist+track often misses; fall back to track-only and
                # let the lyrics_match decision pick the right candidate
                resp = await self.client.get("/search", params={"track_name": track})
                resp.raise_for_status()
                data = resp.json()[:25]
            out = []
            for r in data:
                out.append({
                    "id": r.get("id"),
                    "track": r.get("trackName"),
                    "artist": r.get("artistName"),
                    "album": r.get("albumName"),
                    "duration": r.get("duration"),
                    "synced": bool(r.get("syncedLyrics")),
                    "syncedLyrics": r.get("syncedLyrics"),
                    "plainLyrics": r.get("plainLyrics"),
                })
            return out
        except httpx.HTTPError as exc:
            log.warning("lrclib_search_failed", error=repr(exc))
            return []

    async def close(self) -> None:
        await self.client.aclose()
