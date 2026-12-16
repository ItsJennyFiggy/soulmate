from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.state import safe_join, sanitize_component
from app.rules import load_rules

REPO = Path(__file__).resolve().parent.parent


def test_example_rules_load():
    rules = load_rules(REPO / "config" / "rules.example.yaml")
    ids = [r.id for r in rules.routing]
    assert "artist_album" in ids
    assert any("Nintendo" in r.dir for r in rules.routing)
    assert rules.task_policy("classify", 5).threshold == 0.8
    assert rules.task_policy("rank_search", 5).escalate is True
    assert rules.search_cfg()["min_mp3_kbps"] == 320
    assert rules.provider_order()[0] == "chat"
    assert rules.import_mode == "move"


def test_sanitize_component():
    assert sanitize_component("../etc/passwd") not in ("", ".", "..")
    assert "/" not in sanitize_component("a/b")
    assert sanitize_component("...") == "_"


def test_safe_join_blocks_escape(tmp_path):
    with pytest.raises(ValueError):
        safe_join(tmp_path, "../outside")
    p = safe_join(tmp_path, "a/b")
    assert str(p).startswith(str(tmp_path.resolve()))
