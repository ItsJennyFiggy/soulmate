from __future__ import annotations

import httpx
import structlog

from app.decisions.providers.base import HttpProvider
from app.decisions.schemas import DecisionRequest, RawSample

log = structlog.get_logger("soulmate.provider.jev")


class JevProvider(HttpProvider):
    """Hosted TypeSafe Jev (System One). Native calibrated distributions."""

    name = "jev"

    def __init__(self, settings):
        headers = {"Content-Type": "application/json"}
        if settings.jev_api_key:
            headers["Authorization"] = f"Bearer {settings.jev_api_key}"
        super().__init__(
            settings,
            httpx.AsyncClient(
                base_url=settings.jev_base_url.rstrip("/"),
                headers=headers,
                timeout=settings.request_timeout_s,
            ),
        )

    def configured(self) -> bool:
        return bool(self.settings.jev_api_key)

    async def decide(
        self,
        req: DecisionRequest,
        *,
        model: str | None = None,
        reasoning: bool = False,
        samples: int = 1,
    ) -> tuple[list[RawSample], float, dict]:
        if req.choices is None:
            raise NotImplementedError("jev provider only supports fixed-choice tasks")
        model = model or self.settings.jev_model
        body = {
            "model": model,
            "question": f"task: {req.task_type}\ncontext: {req.context}",
            "choices": [c.as_dict() for c in req.with_abstain()],
        }
        resp = await self.client.post("/v1/systemone", json=body)
        resp.raise_for_status()
        data = resp.json()
        out = [
            RawSample(c["id"], None, float(c.get("probability", 0.0)), "native distribution")
            for c in data.get("choices", [])
        ]
        log.info("provider_call", provider=self.name, model=model, task=req.task_type, native=True)
        return out, 0.0, {"model": model, "native_distribution": True, "raw": data}
