from __future__ import annotations

import asyncio

import httpx
import structlog

from app.decisions.providers.base import (
    HttpProvider,
    build_prompt,
    parse_choice_answer,
    parse_generative_answer,
)
from app.decisions.schemas import DecisionRequest, RawSample

log = structlog.get_logger("soulmate.provider.chat")


class OpenAICompatProvider(HttpProvider):
    """Chat model behind any OpenAI-compatible `/chat/completions` endpoint.

    Base URL, key, model and token prices are configuration only, so Mistral
    (DeepSeek), Google AI Studio, or a local endpoint all plug in unchanged.
    Confidence is elicited, not native: we sample N times and build the
    empirical distribution over choices in the engine.
    """

    name = "chat"

    def __init__(self, settings, *, client: httpx.AsyncClient | None = None, name: str | None = None):
        if name:
            self.name = name
        headers = {"Content-Type": "application/json"}
        if settings.chat_api_key:
            headers["Authorization"] = f"Bearer {settings.chat_api_key}"
        super().__init__(
            settings,
            client or httpx.AsyncClient(
                base_url=(settings.chat_base_url or "").rstrip("/"),
                headers=headers,
                timeout=settings.request_timeout_s,
            ),
        )

    def configured(self) -> bool:
        return bool(self.settings.chat_api_key)

    async def decide(
        self,
        req: DecisionRequest,
        *,
        model: str | None = None,
        reasoning: bool = False,
        samples: int = 1,
    ) -> tuple[list[RawSample], float, dict]:
        model = model or self.settings.chat_model
        prompt = build_prompt(req)
        messages = [{"role": "system", "content": prompt["system"]}]
        if reasoning:
            messages.append(
                {
                    "role": "system",
                    "content": "Think step by step before answering. Your final message must still be JSON only.",
                }
            )
        messages.append({"role": "user", "content": prompt["user"]})

        valid_ids = [c.id for c in req.with_abstain()] if req.choices is not None else []

        async def one_sample() -> tuple[RawSample, float]:
            body = {
                "model": model,
                "messages": messages,
                "temperature": 0.2 if reasoning else 0.7,
                "max_tokens": 512,
                "response_format": {"type": "json_object"},
            }
            resp = await self.client.post("/chat/completions", json=body)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            cost = (
                usage.get("prompt_tokens", 0) * self.settings.chat_input_price_per_mtok
                + usage.get("completion_tokens", 0) * self.settings.chat_output_price_per_mtok
            ) / 1_000_000
            if req.choices is not None:
                sample = parse_choice_answer(content, valid_ids)
            else:
                sample = parse_generative_answer(content)
            return sample, cost

        results = await asyncio.gather(*(one_sample() for _ in range(max(samples, 1))))
        samples_out = [s for s, _ in results]
        cost = sum(c for _, c in results)
        usage = {"model": model, "reasoning": reasoning, "n": len(samples_out)}
        log.info(
            "provider_call",
            provider=self.name,
            model=model,
            task=req.task_type,
            samples=len(samples_out),
            cost_usd=round(cost, 6),
            reasoning=reasoning,
        )
        return samples_out, cost, usage
