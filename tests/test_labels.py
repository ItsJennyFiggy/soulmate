from __future__ import annotations

from app import labels
from app.pipeline.state import STATES


def test_task_labels_match_the_contract():
    assert labels.TASK_LABELS == {
        "rank_search": "Search pick",
        "pick_download": "Source selection",
        "plan_queries": "Query planning",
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


def test_pipeline_status_uses_full_words_in_job_detail():
    assert labels.pipeline_status("imported") == {"acq": "done", "enr": "done", "imp": "done"}
    assert labels.pipeline_status("failed") == {"acq": "done", "enr": "failed", "imp": "pending"}
    assert labels.pipeline_status("discovered") == {"acq": "dim", "enr": "pending", "imp": "pending"}
    assert labels.pipeline_status("needs_review") == {"acq": "done", "enr": "review", "imp": "pending"}
    assert labels.pipeline_status(None) == {"acq": "pending", "enr": "pending", "imp": "pending"}
    assert labels.PIPELINE_WORDS["done"] == "Complete"
    assert labels.PIPELINE_WORDS["ready"] == "Ready to import"



def test_release_choice_labels_use_a_differing_attribute():
    """R-2: duplicate editions differ by track count, not by an MBID fragment."""
    same = {"title": "fly away / way out", "date": None, "country": None}
    labels_out = labels.release_choice_labels([
        {**same, "id": "aaaaaaaa-0000", "track_count": 12},
        {**same, "id": "bbbbbbbb-0000", "track_count": 14},
    ])
    assert labels_out == ["fly away / way out · 12 tracks", "fly away / way out · 14 tracks"]


def test_release_choice_labels_fall_back_to_edition_numbers():
    same = {"title": "Untitled", "date": None, "country": None}
    labels_out = labels.release_choice_labels([
        {**same, "id": "aaaaaaaa-0000"},
        {**same, "id": "bbbbbbbb-0000"},
    ])
    assert labels_out == ["Untitled · edition 1", "Untitled · edition 2"]
    assert not any("MBID" in label for label in labels_out)


def test_release_choice_labels_leave_distinct_labels_alone():
    assert labels.release_choice_labels([
        {"title": "Vida", "date": "2007-04-25"},
        {"title": "Vida", "date": "2011-11-02"},
    ]) == ["Vida (2007-04-25)", "Vida (2011-11-02)"]


def test_musicbrainz_flatten_carries_track_count():
    from app.musicbrainz import MusicBrainzClient

    flat = MusicBrainzClient._flatten({
        "id": "mbid", "title": "Vida",
        "media": [{"track-count": 6}, {"track-count": 4}],
    })
    assert flat["track_count"] == 10
    assert MusicBrainzClient._flatten({"id": "x", "title": "t"})["track_count"] is None
