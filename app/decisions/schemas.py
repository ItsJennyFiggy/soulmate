from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

ABSTAIN = "ABSTAIN"

# Statuses whose answer the pipeline applies: "auto" = the model cleared the
# threshold, "overridden" = a human picked the answer (always wins).
APPLIED_STATUSES = frozenset({"auto", "overridden"})


@dataclass
class Choice:
    id: str
    label: str = ""
    payload: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"id": self.id, "label": self.label or self.id, "payload": self.payload}


@dataclass
class DecisionRequest:
    task_type: str
    choices: list[Choice] | None          # None => generative task (validated free-form)
    context: dict
    rules_version: int = 1
    item_id: int | None = None
    output_schema: dict | None = None     # generative tasks only

    def with_abstain(self) -> list[Choice]:
        assert self.choices is not None
        if any(c.id == ABSTAIN for c in self.choices):
            return self.choices
        return [*self.choices, Choice(ABSTAIN, "none of the above / unsure")]


@dataclass
class RawSample:
    """One raw provider answer."""
    choice_id: str | None
    value: Any | None                        # generative tasks: parsed JSON value
    self_confidence: float                  # provider's own 0..1 confidence
    rationale: str
    raw: dict = field(default_factory=dict)


@dataclass
class DecisionResult:
    task_type: str
    choice: str                             # winning choice id, or "GENERATED:<json>" for generative
    confidence: float                         # empirical top probability
    distribution: dict[str, float]
    status: str                             # "auto" | "review"
    provider: str
    model: str
    samples: list[dict]
    rationale: str
    cost_usd: float = 0.0
    latency_ms: int = 0
    cached: bool = False
    cache_key: str = ""
    item_id: int | None = None
    context: dict = field(default_factory=dict)
    choices: list[dict] = field(default_factory=list)
    prompt_sha256: str = ""
    prompt: dict | None = None

    def to_record(self) -> dict:
        return {
            "cache_key": self.cache_key,
            "task_type": self.task_type,
            "item_id": self.item_id,
            "choices": self.choices,
            "context": self.context,
            "result": {
                "choice": self.choice,
                "status": self.status,
                "rationale": self.rationale,
                "samples": self.samples,
            },
            "distribution": self.distribution,
            "provider": self.provider,
            "model": self.model,
            "choice": self.choice if self.choice != "ABSTAIN" else "ABSTAIN",
            "confidence": self.confidence,
            "status": self.status,
            "cached": self.cached,
            "cost_usd": self.cost_usd,
            "latency_ms": self.latency_ms,
            "prompt_sha256": self.prompt_sha256,
            "prompt_json": json.dumps(self.prompt, default=str) if self.prompt is not None else None,
        }


def cache_key_for(req: DecisionRequest, model: str, samples: int) -> str:
    payload = {
        "task": req.task_type,
        "choices": [c.as_dict() for c in req.choices] if req.choices else None,
        "schema": req.output_schema,
        "context": req.context,
        "rules_version": req.rules_version,
        "model": model,
        "samples": samples,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def prompt_sha256(prompt: dict) -> str:
    blob = json.dumps(prompt, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
