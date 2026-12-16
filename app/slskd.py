from __future__ import annotations

import asyncio

import httpx
import structlog

from app.settings import Settings

log = structlog.get_logger("soulmate.slskd")

AUDIO_EXTS = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".wma", ".aac"}


class SlskdClient:
    def __init__(self, settings: Settings):
        headers = {"X-API-Key": settings.slskd_api_key or ""}
        self.client = httpx.AsyncClient(
            base_url=settings.slskd_base_url.rstrip("/") + "/api/v0",
            headers=headers,
            timeout=60.0,
        )
        self.settings = settings

    def configured(self) -> bool:
        return bool(self.settings.slskd_api_key)

    async def search(self, text: str, poll_timeout_s: float = 45.0) -> dict:
        resp = await self.client.post("/searches", json={"searchText": text})
        resp.raise_for_status()
        search_id = resp.json()["id"]
        deadline = asyncio.get_event_loop().time() + poll_timeout_s
        while asyncio.get_event_loop().time() < deadline:
            resp = await self.client.get(f"/searches/{search_id}")
            resp.raise_for_status()
            state = resp.json()
            if state.get("state") in ("Completed", "TimedOut", "NoResults"):
                break
            await asyncio.sleep(1.0)
        resp = await self.client.get(f"/searches/{search_id}/responses")
        resp.raise_for_status()
        return {"search": state, "responses": resp.json()}

    async def enqueue_downloads(self, username: str, files: list[dict]) -> dict:
        """files: [{name, size}] as reported by a search response."""
        resp = await self.client.post(
            "/transfers/downloads",
            json=[{"username": username, "files": files}],
        )
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    async def list_downloads(self) -> list[dict]:
        resp = await self.client.get("/transfers/downloads")
        resp.raise_for_status()
        return resp.json()

    async def close(self) -> None:
        await self.client.aclose()


def rank_results(responses: list[dict]) -> list[dict]:
    """Deterministic ranking used before any LLM ranking decision:
    prefer lossless, then completeness of folders, then bitrate, then free slots."""
    def score(resp: dict) -> tuple:
        files = resp.get("files", [])
        audio = [f for f in files if f.get("name", "").lower().endswith(tuple(AUDIO_EXTS))]
        lossless = sum(1 for f in audio if f["name"].lower().endswith((".flac", ".wav")))
        bitrate = max(((f.get("bitrate") or 0) for f in audio), default=0)
        return (lossless, len(audio), bitrate, resp.get("freeUploadSlots", 0), -resp.get("queueLength", 0))

    return sorted(responses, key=score, reverse=True)
