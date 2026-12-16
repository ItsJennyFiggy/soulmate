from __future__ import annotations

import pytest

from app import mock as mockmod
from app.settings import Settings


@pytest.fixture
def mock_on(monkeypatch, tmp_path):
    s = Settings(data_dir=tmp_path, mock=True)
    mockmod.set_enabled(True)
    yield s
    mockmod.set_enabled(False)


async def test_mock_slskd_ping_and_search(mock_on):
    from app.slskd import SlskdClient, rank_results

    c = SlskdClient(mock_on)
    assert c.configured() is True  # mock mode pretends slskd is reachable
    assert (await c.ping())["connected"] is True
    out = await c.search("anything")
    ranked = rank_results(out["responses"])
    assert ranked[0]["username"] == "lossless_jp"  # free slot + flac wins
    assert all("filename" in f or "name" in f for r in out["responses"] for f in r["files"])


async def test_mock_enqueue_no_network(mock_on):
    from app.slskd import SlskdClient

    c = SlskdClient(mock_on)
    out = await c.enqueue_downloads("lossless_jp", [{"filename": "a\\b.flac", "size": 1}])
    assert out["enqueued"][0]["username"] == "lossless_jp"


async def test_mock_engine_decides_offline(mock_on, rules, dbp):
    from app.decisions.engine import DecisionEngine
    from app.decisions.schemas import Choice

    engine = DecisionEngine(mock_on, rules, dbp)
    assert engine.configured_providers() == ["chat"]
    res = await engine.decide("classify", [Choice("artist_album"), Choice("anime")], {"x": 1})
    assert res.status == "auto"
    assert res.choice == "artist_album"
    assert res.cost_usd == 0.0


def test_seed_mock_populates(tmp_path):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    from seed_mock import seed
    from app import db

    seed(tmp_path / "soulmate.db")
    jobs = db.list_jobs(tmp_path / "soulmate.db")
    assert len(jobs) >= 5
    assert {j["state"] for j in jobs} >= {
        "imported", "planned", "needs_review", "failed", "discovered",
        "planning", "searching", "downloading", "manual",
    }
