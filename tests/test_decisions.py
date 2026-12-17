from __future__ import annotations

import pytest

from app import db
from app.decisions.providers.base import RawSample
from app.decisions.schemas import Choice

CHOICES = [Choice("a", "A"), Choice("b", "B")]


def script_engine(engine, mock_provider, script):
    mock = mock_provider(script)
    engine.providers = {"chat": mock}
    return mock


async def test_auto_accept_when_unanimous(engine, mock_provider):
    mock = script_engine(engine, mock_provider, {
        "lyrics_match": [[RawSample("a", None, 0.9, "clear")]],
    })
    res = await engine.decide("lyrics_match", CHOICES, {"x": 1})
    assert res.status == "auto"
    assert res.choice == "a"
    assert res.confidence == pytest.approx(1.0)
    assert mock.calls == 1
    # persisted
    rows = db.list_decisions(engine.db_path)
    assert len(rows) == 1 and rows[0]["status"] == "auto"


async def test_split_distribution_goes_to_review(engine, mock_provider):
    mock = script_engine(engine, mock_provider, {
        "lyrics_match": [[RawSample("a", None, 0.9, "x"), RawSample("b", None, 0.8, "y"),
                           RawSample("b", None, 0.8, "y")]],
    })
    res = await engine.decide("lyrics_match", CHOICES, {"x": 2})
    assert res.status == "review"
    assert res.choice == "b"
    assert res.confidence == pytest.approx(2 / 3)


async def test_abstain_never_auto_accepted(engine, mock_provider):
    script_engine(engine, mock_provider, {
        "lyrics_match": [[RawSample("ABSTAIN", None, 0.99, "unsure")]],
    })
    res = await engine.decide("lyrics_match", CHOICES, {"x": 3})
    assert res.status == "review"
    assert res.choice == "ABSTAIN"


async def test_cache_prevents_second_provider_call(engine, mock_provider):
    mock = script_engine(engine, mock_provider, {
        "lyrics_match": [[RawSample("a", None, 0.95, "clear")]],
    })
    r1 = await engine.decide("lyrics_match", CHOICES, {"x": 42})
    r2 = await engine.decide("lyrics_match", CHOICES, {"x": 42})
    assert mock.calls == 1
    assert r2.cached is True
    assert r1.status == r2.status == "auto"


async def test_insert_race_replays_stored_decision(engine, mock_provider, dbp, monkeypatch):
    # two rapid review applies can both miss the cache and race on the UNIQUE
    # cache_key: the loser must replay the stored row, not 500
    import sqlite3 as _sq
    from app import db as _db
    mock = script_engine(engine, mock_provider, {
        "lyrics_match": [[RawSample("a", None, 0.95, "clear")], [RawSample("a", None, 0.95, "clear")]],
    })
    await engine.decide("lyrics_match", CHOICES, {"x": 7})
    real_insert = _db.insert_decision
    def racing_insert(db_path, rec):
        raise _sq.IntegrityError("UNIQUE constraint failed: decisions.cache_key")
    monkeypatch.setattr(_db, "insert_decision", racing_insert)
    # engine references db.insert_decision via module attr, so patch there too
    import app.decisions.engine as eng
    monkeypatch.setattr(eng.db, "insert_decision", racing_insert)
    r = await engine.decide("lyrics_match", CHOICES, {"x": 7})
    assert r.cached is True and r.choice == "a" and r.status == "auto"
    assert mock.calls == 1  # no second provider call


async def test_cache_key_changes_with_context(engine, mock_provider):
    mock = script_engine(engine, mock_provider, {
        "lyrics_match": [[RawSample("a", None, 0.95, "clear")]] * 2,
    })
    await engine.decide("lyrics_match", CHOICES, {"x": 1})
    await engine.decide("lyrics_match", CHOICES, {"x": 2})
    assert mock.calls == 2


async def test_budget_cap_blocks_provider(engine, mock_provider, rules):
    mock = script_engine(engine, mock_provider, {
        "lyrics_match": [[RawSample("a", None, 0.95, "clear")]],
    })
    rules.budget_usd_monthly = 0.0
    res = await engine.decide("lyrics_match", CHOICES, {"x": 5})
    assert res.status == "review"
    assert res.choice == "ABSTAIN"
    assert mock.calls == 0


async def test_escalation_attempts_second_pass(engine, mock_provider):
    # classify has escalate=true: two provider calls when below threshold
    mock = script_engine(engine, mock_provider, {
        "classify": [
            [RawSample("a", None, 0.5, "meh"), RawSample("b", None, 0.5, "meh")],
            [RawSample("a", None, 0.5, "meh"), RawSample("b", None, 0.5, "meh")],
        ],
    })
    res = await engine.decide("classify", CHOICES, {"x": 6})
    assert res.status == "review"
    assert mock.calls == 2


async def test_generative_task(engine, mock_provider):
    script_engine(engine, mock_provider, {
        "romanize": [[RawSample(None, {"romanized_title": "Brazil"}, 0.95, "hepburn")]],
    })
    res = await engine.decide("romanize", None, {"title": "ブラジル"}, output_schema={"type": "object"})
    assert res.status == "auto"
    assert res.choice.startswith("GENERATED:")
    assert "Brazil" in res.choice
