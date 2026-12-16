from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient


async def test_web_app_serves_pages(settings, rules, dbp):
    from app.web.app import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for path in ["/", "/health", "/review", "/log", "/settings", "/queue"]:
            resp = await client.get(path)
            assert resp.status_code == 200, f"{path}: {resp.status_code}\n{resp.text[:500]}"
        resp = await client.get("/items/999")
        assert resp.status_code == 404
