from __future__ import annotations

import asyncio
import time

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
        "length": length,
        "bitrate": bitrate,
        "extension": ext,
        "locked": bool(f.get("isLocked")),
        # lossless detail, when slskd reports it: "FLAC 16/44" in the quality cell
        "bit_depth": f.get("bitDepth") or 0,
        "sample_rate": f.get("sampleRate") or 0,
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
        "upload_speed_kbps": r.get("uploadSpeed", 0),
        "queue_length": r.get("queueLength", 0),
        "locked_file_count": r.get("lockedFileCount", 0),
        "files": files,
    }


# Transfer states that still occupy the download queue.
QUEUE_STATES = {"InProgress", "Queued"}


def queue_depth(downloads: list[dict] | None) -> int:
    """Count active + queued transfers in a /transfers/downloads payload.

    slskd nests transfers per user (`[{username, files: [{state, ...}]}]`); the
    mock payload also carries a user-level `state`. Both shapes are counted.
    """
    active = 0
    for entry in downloads or []:
        files = entry.get("files") or []
        if not files:
            if entry.get("state") in QUEUE_STATES:
                active += 1
            continue
        for f in files:
            state = f.get("state") or entry.get("state")
            if state in QUEUE_STATES:
                active += 1
    return active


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
        from app import mock as mockmod

        return bool(self.settings.slskd_api_key) or mockmod.enabled()

    async def ping(self) -> dict:
        """Connectivity check for the status bar: GET /api/v0/application."""
        from app import mock as mockmod

        start = time.perf_counter()
        if mockmod.enabled():
            return {"connected": True, "version": "mock", "latency_ms": 0}
        try:
            resp = await self.client.get("/application")
            resp.raise_for_status()
            data = resp.json() if resp.content else {}
            return {
                "connected": True,
                "version": data.get("version"),
                "latency_ms": int((time.perf_counter() - start) * 1000),
            }
        except Exception as exc:
            return {
                "connected": False,
                "error": repr(exc),
                "latency_ms": int((time.perf_counter() - start) * 1000),
            }

    async def search(self, text: str, poll_timeout_s: float = 45.0) -> dict:
        from app import mock as mockmod

        if mockmod.enabled():
            canned = mockmod.slskd_search(text)
            # same shape as the live path, so the UI never sees two schemas
            return {**canned, "responses": [_norm_response(r) for r in canned.get("responses", [])]}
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
        from app import mock as mockmod

        if mockmod.enabled():
            return {"enqueued": [{"id": "mock-" + username, "username": username,
                                 "direction": "Download",
                                 "filename": (files[0].get("name") or files[0].get("filename")) if files else ""}]}
        payload = [{"filename": f.get("name") or f.get("filename"), "size": f.get("size", 0)} for f in files]
        resp = await self.client.post(f"/transfers/downloads/{username}", json=payload)
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    async def list_downloads(self) -> list[dict]:
        from app import mock as mockmod

        if mockmod.enabled():
            return mockmod.slskd_downloads()
        resp = await self.client.get("/transfers/downloads")
        resp.raise_for_status()
        return resp.json()

    async def close(self) -> None:
        await self.client.aclose()


DEFAULT_WEIGHTS = {
    "free_slot": 3, "unlocked": 2, "lossless": 2,
    "avg_kbps": 0.002, "trusted": 2, "queue_penalty": 0.01,
}


def rank_results(responses: list[dict], weights: dict | None = None,
                 trust: dict | None = None, min_mp3_kbps: int = 320) -> list[dict]:
    """Deterministic ranking over normalized responses.

    Score = weighted sum of: free upload slot, folder not locked, lossless
    share, average kbps of usable audio (mp3 below min_mp3_kbps counts as 0),
    trusted-user bonus, queue-length penalty.
    """
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    trust = trust or {}
    audio_exts = {e.lstrip(".") for e in AUDIO_EXTS}
    lossless_exts = {e.lstrip(".") for e in LOSSLESS_EXTS}

    def score(r: dict) -> float:
        audio = [f for f in r.get("files", []) if f.get("extension", "").lstrip(".") in audio_exts]
        usable = [f for f in audio if not f.get("locked")]
        if not audio:
            return -1e9
        all_locked = not usable
        exts = {f.get("extension", "").lstrip(".") for f in usable}
        lossless = 1.0 if exts and exts <= lossless_exts else 0.0
        kbps_vals = []
        for f in usable:
            k = f.get("bitrate") or 0
            if f.get("extension", "").lstrip(".") == "mp3" and k < min_mp3_kbps:
                k = 0  # low-bitrate mp3 counts for nothing
            kbps_vals.append(k)
        avg_kbps = sum(kbps_vals) / len(kbps_vals) if kbps_vals else 0
        t = trust.get(r.get("username") or "", {})
        trusted = float(t.get("score", 0.0))
        return (
            w["free_slot"] * (1 if r.get("free_upload_slot") else 0)
            + w["unlocked"] * (0 if all_locked else 1)
            + w["lossless"] * lossless
            + w["avg_kbps"] * avg_kbps
            + w["trusted"] * trusted
            - w["queue_penalty"] * int(r.get("queue_length") or 0)
        )

    return sorted(responses, key=score, reverse=True)
