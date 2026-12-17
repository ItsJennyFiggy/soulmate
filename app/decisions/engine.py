from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import structlog

from app import db
from app.decisions import sampling
from app.decisions.providers.base import Provider, build_prompt
from app.decisions.providers.chat import OpenAICompatProvider
from app.decisions.providers.jev import JevProvider
from app.decisions.providers.systemone import SystemOneProvider
from app.decisions.schemas import (
    ABSTAIN,
    Choice,
    DecisionRequest,
    DecisionResult,
    cache_key_for,
    prompt_sha256,
)
from app.events import audit
from app.rules import Rules
from app.settings import Settings

log = structlog.get_logger("soulmate.decisions")


class DecisionEngine:
    def __init__(self, settings: Settings, rules: Rules, db_path: Path):
        self.settings = settings
        self.rules = rules
        self.db_path = db_path
        from app import mock as mockmod

        if mockmod.enabled():
            self.providers = {"chat": mockmod.MockProvider()}
        else:
            self.providers: dict[str, Provider] = {
                "chat": OpenAICompatProvider(settings),
                "systemone": SystemOneProvider(settings),
                "jev": JevProvider(settings),
            }

    def provider(self, name: str) -> Provider | None:
        p = self.providers.get(name)
        if p and p.configured():
            return p
        return None

    def configured_providers(self) -> list[str]:
        return [name for name, p in self.providers.items() if p.configured()]

    def active_provider(self) -> tuple[str, str]:
        """First configured provider in rules fallback order + its model."""
        for name in self.rules.provider_order():
            if self.provider(name):
                return name, self._model_for(name)
        return "none", ""

    def budget_remaining(self) -> float:
        return self.rules.budget_usd_monthly - db.month_spend_usd(self.db_path)

    def _model_for(self, pname: str) -> str:
        return {
            "chat": self.settings.chat_model or "",
            "systemone": self.settings.systemone_model or "",
            "jev": self.settings.jev_model,
        }.get(pname, "")

    async def decide(
        self,
        task_type: str,
        choices: list[Choice] | None,
        context: dict,
        *,
        item_id: int | None = None,
        output_schema: dict | None = None,
    ) -> DecisionResult:
        req = DecisionRequest(
            task_type=task_type,
            choices=choices,
            context=context,
            rules_version=self.rules.version,
            item_id=item_id,
            output_schema=output_schema,
        )
        # a human override always wins: re-plans must not re-ask the provider,
        # fall back on the cached answer, or get blocked by the budget gate.
        if item_id is not None:
            override = db.latest_override(self.db_path, item_id, task_type)
            if override:
                return self._overridden(req, override)

        policy = self.rules.task_policy(task_type, self.settings.samples)
        samples_n = policy.samples or self.settings.samples

        def review_result(reason: str) -> DecisionResult:
            return self._mk(req, ABSTAIN, {ABSTAIN: 1.0}, 1.0, "review", "none", reason, [], 0.0, 0,
                            cached=False, cache_key="", prompt=None, pkey="")

        # budget gate: never call a paid provider past the monthly cap
        if self.budget_remaining() <= 0:
            audit(self.db_path, "decisions", "budget_exceeded", item_id=item_id, level="warning",
                  task_type=task_type, budget_usd_monthly=self.rules.budget_usd_monthly)
            return review_result("budget-exceeded")

        order = [n for n in self.rules.provider_order() if self.provider(n)]
        if not order:
            audit(self.db_path, "decisions", "no_provider_configured", item_id=item_id, level="error",
                  task_type=task_type)
            return review_result("no-provider")

        prompt = build_prompt(req)
        pkey = prompt_sha256(prompt)

        for pname in order:
            provider = self.providers[pname]
            model = self._model_for(pname)
            result = await self._run_provider(req, provider, pname, model, samples_n, policy, prompt, pkey)
            if result is not None:
                return result

        audit(self.db_path, "decisions", "all_providers_failed", item_id=item_id, level="error",
              task_type=task_type)
        return review_result("provider-error")

    async def _run_provider(
        self, req: DecisionRequest, provider: Provider, pname: str, model: str,
        samples_n: int, policy, prompt: dict, pkey: str,
    ) -> DecisionResult | None:
        attempts = [False, True] if policy.escalate else [False]
        for attempt, reasoning in enumerate(attempts):
            use_model = model
            if reasoning and pname == "chat" and self.settings.chat_model_strong:
                use_model = self.settings.chat_model_strong
            ckey = cache_key_for(req, use_model, samples_n) + f"|r{int(reasoning)}"
            cached = db.get_decision_by_cache(self.db_path, ckey)
            if cached:
                audit(self.db_path, "decisions", "decision_cache_hit", item_id=req.item_id,
                      task_type=req.task_type, cache_key=ckey[:12])
                result_json = json.loads(cached["result_json"])
                return self._mk(
                    req, cached["choice"], json.loads(cached["distribution_json"]),
                    float(cached["confidence"]), cached["status"], pname, use_model,
                    result_json.get("samples", []), float(cached["cost_usd"]),
                    int(cached["latency_ms"]), cached=True, cache_key=ckey,
                    prompt=prompt if self.settings.debug else None, pkey=pkey,
                )
            try:
                start = time.perf_counter()
                raw_samples, cost, _usage = await provider.decide(
                    req, model=use_model, reasoning=reasoning, samples=samples_n
                )
                latency_ms = int((time.perf_counter() - start) * 1000)
            except Exception as exc:
                audit(self.db_path, "decisions", "provider_error", item_id=req.item_id,
                      level="error", task_type=req.task_type, provider=pname, error=repr(exc))
                log.warning("provider_error", provider=pname, task=req.task_type, error=repr(exc))
                return None  # try next provider in fallback order

            if req.choices is not None:
                valid_ids = [c.id for c in req.with_abstain()]
                dist = sampling.empirical_distribution(raw_samples, valid_ids)
                choice, conf = sampling.best_choice(dist)
                rationale = next((s.rationale for s in raw_samples if s.choice_id == choice), "")
                samples_out = [
                    {"choice": s.choice_id, "self_confidence": s.self_confidence, "rationale": s.rationale}
                    for s in raw_samples
                ]
            else:
                value, share = sampling.modal_value(raw_samples)
                choice = f"GENERATED:{json.dumps(value, default=str)}"
                conf = share
                dist = {"generated": share}
                rationale = next((s.rationale for s in raw_samples if s.value is not None), "")
                samples_out = [
                    {"value": s.value, "self_confidence": s.self_confidence, "rationale": s.rationale}
                    for s in raw_samples
                ]

            if req.choices is not None:
                status = "auto" if (conf >= policy.threshold and choice != ABSTAIN) else "review"
            else:
                status = "auto" if conf >= policy.threshold else "review"
            result = self._mk(req, choice, dist, conf, status, pname, use_model, samples_out,
                              cost, latency_ms, cached=False, cache_key=ckey,
                              prompt=prompt if self.settings.debug else None, pkey=pkey)
            result.rationale = rationale
            try:
                db.insert_decision(self.db_path, result.to_record())
            except sqlite3.IntegrityError:
                # a concurrent request (e.g. two rapid review applies) inserted the
                # same cache_key first: replay the stored row instead of failing
                existing = db.get_decision_by_cache(self.db_path, ckey)
                if not existing:
                    raise
                audit(self.db_path, "decisions", "decision_cache_hit", item_id=req.item_id,
                      task_type=req.task_type, cache_key=ckey[:12], note="insert race")
                result_json = json.loads(existing["result_json"])
                return self._mk(
                    req, existing["choice"], json.loads(existing["distribution_json"]),
                    float(existing["confidence"]), existing["status"], pname, use_model,
                    result_json.get("samples", []), float(existing["cost_usd"]),
                    int(existing["latency_ms"]), cached=True, cache_key=ckey,
                    prompt=prompt if self.settings.debug else None, pkey=pkey,
                )
            audit(self.db_path, "decisions", "decision",
                  item_id=req.item_id, task_type=req.task_type, provider=pname, model=use_model,
                  choice=choice if req.choices is not None else "generated",
                  confidence=round(conf, 3), status=status, cost_usd=round(cost, 6),
                  latency_ms=latency_ms, reasoning=reasoning, threshold=policy.threshold)
            if status == "auto" or attempt == len(attempts) - 1:
                return result
            audit(self.db_path, "decisions", "decision_escalate", item_id=req.item_id,
                  task_type=req.task_type, confidence=round(conf, 3), threshold=policy.threshold)
        return None

    def _overridden(self, req: DecisionRequest, override: dict) -> DecisionResult:
        """Replay a recorded human choice instead of asking the model."""
        choice = str(override["override"])
        audit(self.db_path, "decisions", "decision_override_applied", item_id=req.item_id,
              task_type=req.task_type, choice=choice,
              original_choice=override.get("original_choice"),
              override_id=override.get("id"))
        return DecisionResult(
            task_type=req.task_type,
            choice=choice,
            confidence=1.0,
            distribution={choice: 1.0},
            status="overridden",
            provider="human",
            model="",
            samples=[],
            rationale=f"Human override of {override.get('original_choice') or 'the model answer'}",
            cost_usd=0.0,
            latency_ms=0,
            cached=False,
            cache_key="",
            item_id=req.item_id,
            context=req.context,
            choices=[c.as_dict() for c in req.choices] if req.choices else [],
            prompt_sha256="",
            prompt=None,
        )

    def _mk(self, req, choice, dist, conf, status, provider, model, samples, cost, latency_ms,
            cached, cache_key, prompt, pkey) -> DecisionResult:
        return DecisionResult(
            task_type=req.task_type,
            choice=choice,
            confidence=conf,
            distribution=dist,
            status=status,
            provider=provider,
            model=model,
            samples=samples,
            rationale="",
            cost_usd=cost,
            latency_ms=latency_ms,
            cached=cached,
            cache_key=cache_key,
            item_id=req.item_id,
            context=req.context,
            choices=[c.as_dict() for c in req.choices] if req.choices else [],
            prompt_sha256=pkey,
            prompt=prompt,
        )
