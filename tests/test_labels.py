from __future__ import annotations

from app import labels
from app.pipeline.state import STATES


def test_task_labels_match_the_contract():
    assert labels.TASK_LABELS == {
        "rank_search": "Search pick",
        "pick_download": "Source selection",
        "pick_release": "Metadata match",
        "classify": "Folder rule",
        "name_entity": "Folder name",
        "romanize": "Romanization",
        "lyrics_match": "Lyrics match",
    }


def test_task_label_fallback():
    assert labels.task_label("classify") == "Folder rule"
    assert labels.task_label("some_new_task") == "Some new task"
    assert labels.task_label(None) == ""


def test_every_state_has_a_bucket():
    assert set(STATES) <= set(labels.STATE_BUCKETS)
    assert labels.job_bucket("planning") == "acquiring"
    assert labels.job_bucket("decided") == "acquiring"
    assert labels.job_bucket("downloading") == "acquiring"
    assert labels.job_bucket("needs_review") == "needs_review"
    assert labels.job_bucket("planned") == "ready"
    assert labels.job_bucket("approved") == "ready"
    assert labels.job_bucket("quarantined") == "failed"
    assert labels.job_bucket("imported") == "imported"
    assert labels.job_bucket(None) == "acquiring"


def test_bucket_order_matches_filter_bar():
    assert [b["id"] for b in labels.BUCKETS] == [
        "all", "acquiring", "needs_review", "ready", "failed", "imported",
    ]
    assert [b["label"] for b in labels.BUCKETS] == [
        "All", "Acquiring", "Needs Review", "Ready to Import", "Failed", "Imported",
    ]
