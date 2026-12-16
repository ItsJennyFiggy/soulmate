from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod

import httpx

from app.decisions.schemas import ABSTAIN, DecisionRequest, RawSample

JUDGE_SYSTEM_PROMPT = """You are a decision component inside a deterministic pipeline.
You must choose EXACTLY ONE choice id from the provided list (or ABSTAIN if none fit).
Do not invent new options. Answer with JSON only:
{"choice": "<choice id>", "confidence": <0.0-1.0, your calibrated confidence>, "rationale": "<one sentence>"}
"""

GENERATIVE_SYSTEM_PROMPT = """You are a decision component inside a deterministic pipeline.
Produce a single JSON value that conforms to the provided JSON schema.
Do not wrap it in markdown. Do not add commentary. Answer with JSON only:
{"value": <json value matching schema>, "confidence": <0.0-1.0>, "rationale": "<one sentence>"}
"""


def build_prompt(req: DecisionRequest) -> dict:
    if req.choices is not None:
        return {
            "system": JUDGE_SYSTEM_PROMPT,
            "user": json.dumps(
                {
                    "question": f"task: {req.task_type}",
                    "choices": [c.as_dict() for c in req.with_abstain()],
                    "context": req.context,
                },
                ensure_ascii=False,
                indent=2,
            ),
        }
    return {
        "system": GENERATIVE_SYSTEM_PROMPT,
        "user": json.dumps(
            {
                "question": f"task: {req.task_type}",
                "schema": req.output_schema,
                "context": req.context,
            },
            ensure_ascii=False,
            indent=2,
        ),
    }


def parse_choice_answer(content: str, valid_ids: list[str]) -> RawSample:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return RawSample(None, None, 0.0, f"unparseable: {content[:200]}")
    choice = data.get("choice")
    if choice not in valid_ids:
        choice = None
    conf = data.get("confidence")
    try:
        conf = min(max(float(conf), 0.0), 1.0)
    except (TypeError, ValueError):
        conf = 0.0
    return RawSample(choice, None, conf, str(data.get("rationale", ""))[:500], raw=data)


def parse_generative_answer(content: str) -> RawSample:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return RawSample(None, None, 0.0, f"unparseable: {content[:200]}")
    conf = data.get("confidence")
    try:
        conf = min(max(float(conf), 0.0), 1.0)
    except (TypeError, ValueError):
        conf = 0.0
    return RawSample(None, data.get("value"), conf, str(data.get("rationale", ""))[:500], raw=data)


class Provider(ABC):
    name: str = "base"

    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    async def decide(
        self,
        req: DecisionRequest,
        *,
        model: str | None = None,
        reasoning: bool = False,
        samples: int = 1,
    ) -> tuple[list[RawSample], float, dict]:
        """Return (samples, cost_usd, usage_info)."""
        ...


class HttpProvider(Provider):
    def __init__(self, settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def _timed(self, coro):
        start = time.perf_counter()
        resp = await coro
        latency_ms = int((time.perf_counter() - start) * 1000)
        return resp, latency_ms
