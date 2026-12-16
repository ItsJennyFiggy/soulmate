from __future__ import annotations

import asyncio

import httpx
import structlog

from app.settings import Settings

log = structlog.get_logger("soulmate.slskd")

AUDIO_EXTS = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".wma", ".aac"}
LOSSLESS_EXTS = {".flac", ".wav"}


def _norm_file(f: dict) -> dict:
    name = f.get("name") or f.get("filename") or ""
    size = f.get("size") or 0
    length = f.get("length") or 0
    bitrate = int(size * 8 / length / 1000) if length else 0
    ext = (f.get("extension") or (name.rsplit(".", 1)[-1] if "." in name else "")).lower()
    return {
        "name": name,
        "size": size,
        "bitrate": bitrate,
        "extension": ext,
        "locked": bool(f.get("isLocked")),
    }


def _norm_response(r: dict) -> dict:
    files = [_norm_file(f) for f in r.get("files", [])]
    locked_names = {(lf.get("filename") or lf.get("name") or "") for lf in r.get("lockedFiles", [])}
    for f in files:
        if f["name"] in locked_names:
            f["locked"] = True
    return {
        "username": r.get("username"),
        "free_upload_slot": bool(r.get("hasFreeUploadSlot")),
        "queue_length": r.get("queueLength", 0),
        "locked_file_count": r.get("lockedFileCount", 0),
        "files": files,
    }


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
        state = {}
        while asyncio.get_event_loop().time() < deadline:
            resp = await self.client.get(f"/searches/{search_id}")
            resp.raise_for_status()
            state = resp.json()
            if state.get("state") in ("Completed", "TimedOut", "NoResults"):
                break
            await asyncio.sleep(1.0)
        resp = await self.client.get(f"/searches/{search_id}/responses")
        resp.raise_for_status()
        return {
            "search": state,
            "responses": [_norm_response(r) for r in resp.json()],
        }

    async def enqueue_downloads(self, username: str, files: list[dict]) -> dict:
        """files: normalized [{name, size}] — only unlocked files should be passed.

        slskd enqueues per user: POST /api/v0/transfers/downloads/{username}
        with body [{"filename": ..., "size": ...}].
        """
        payload = [{"filename": f.get("name") or f.get("filename"), "size": f.get("size", 0)} for f in files]
        resp = await self.client.post(f"/transfers/downloads/{username}", json=payload)
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    async def list_downloads(self) -> list[dict]:
        resp = await self.client.get("/transfers/downloads")
        resp.raise_for_status()
        return resp.json()

    async def close(self) -> None:
        await self.client.aclose()


def rank_results(responses: list[dict]) -> list[dict]:
    """Deterministic ranking, album-first:
    free upload slot > folder not locked > lossless > more audio files > bitrate > shorter queue.
    """
    def score(r: dict) -> tuple:
        audio = [f for f in r.get("files", []) if f.get("extension", "").lstrip(".") in {e.lstrip(".") for e in AUDIO_EXTS}]
        usable = [f for f in audio if not f.get("locked")]
        all_locked = bool(audio) and not usable
        lossless = sum(1 for f in usable if f.get("extension", "").lstrip(".") in {e.lstrip(".") for e in LOSSLESS_EXTS})
        bitrate = max((f.get("bitrate") or 0 for f in usable), default=0)
        return (
            1 if r.get("free_upload_slot") else 0,
            0 if all_locked else 1,
            lossless,
            len(usable),
            bitrate,
            -int(r.get("queue_length") or 0),
        )

    return sorted(responses, key=score, reverse=True)
