from __future__ import annotations

import httpx
import structlog

from app.decisions.providers.base import HttpProvider
from app.decisions.schemas import ABSTAIN, DecisionRequest, RawSample

log = structlog.get_logger("soulmate.provider.systemone")


class SystemOneProvider(HttpProvider):
    """Any System One class decision-model endpoint (Kev, Lev, LM Studio,
    Ollama, hosted reproductions) reachable over HTTP.

    Speaks the /v1/systemone shape: {model, question, choices:[{id,label}]}
    -> {choices:[{id, probability}], ...}. Falls back to chat completions if the
    endpoint does not implement /v1/systemone.
    """

    name = "systemone"

    def __init__(self, settings):
        super().__init__(
            settings,
            httpx.AsyncClient(
                base_url=(settings.systemone_base_url or "").rstrip("/"),
                timeout=settings.request_timeout_s,
                headers={"Content-Type": "application/json"},
            ),
        )

    def configured(self) -> bool:
        return bool(self.settings.systemone_base_url and self.settings.systemone_model)

    async def decide(
        self,
        req: DecisionRequest,
        *,
        model: str | None = None,
        reasoning: bool = False,
        samples: int = 1,
    ) -> tuple[list[RawSample], float, dict]:
        if req.choices is None:
            raise NotImplementedError("systemone provider only supports fixed-choice tasks")
        model = model or self.settings.systemone_model
        choices = [c.as_dict() for c in req.with_abstain()]
        body = {
            "model": model,
            "question": f"task: {req.task_type}\ncontext: {req.context}",
            "choices": choices,
        }
        try:
            resp = await self.client.post("/v1/systemone", json=body)
            resp.raise_for_status()
            data = resp.json()
            dist = {c["id"]: float(c.get("probability", 0.0)) for c in data.get("choices", [])}
            # expand the distribution into pseudo-samples (deterministic endpoint)
            n = max(samples, 1)
            out: list[RawSample] = []
            for cid, p in dist.items():
                out.append(RawSample(cid, None, p, "native distribution"))
            usage = {"model": model, "native_distribution": True, "raw": data}
            log.info("provider_call", provider=self.name, model=model, task=req.task_type, native=True)
            return out, 0.0, usage
        except httpx.HTTPStatusError:
            # fall back to chat-completions style sampling
            from app.decisions.providers.mistral import MistralChatProvider  # local import, same shape

            log.info("systemone fallback to chat completions", base_url=self.settings.systemone_base_url)
            delegate = MistralChatProvider(self.settings)
            delegate.client = self.client
            return await delegate.decide(req, model=model, reasoning=reasoning, samples=samples)
