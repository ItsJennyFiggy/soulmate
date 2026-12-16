from __future__ import annotations

import json

from app import db
from app.decisions.providers.base import RawSample
from app.pipeline import lyrics_stage, metadata, runner
from app.pipeline.lyrics_stage import NO_LYRICS
from tests.conftest import make_wav


def script_engine(engine, mock_provider, script):
    mock = mock_provider(script)
    engine.providers = {"chat": mock}
    return mock


# --- override application (decision_overrides win over the cached answer) -----

async def test_engine_applies_recorded_override(engine, mock_provider, dbp):
    mock = script_engine(engine, mock_provider, {
        "classify": [[RawSample("artist_album", None, 0.95, "regular album")]],
    })
    job_id = db.insert_job(dbp, "Some Album", str(dbp.parent / "some-album"), {})

    first = await engine.decide("classify", [metadata.Choice("artist_album", "a"),
                                             metadata.Choice("anime", "b")], {}, item_id=job_id)
    assert first.status == "auto" and first.choice == "artist_album"

    db.insert_override(dbp, decision_id=None, job_id=job_id, task_type="classify",
                       original_choice="artist_album", override="anime")

    calls_before = mock.calls
    replayed = await engine.decide("classify", [metadata.Choice("artist_album", "a"),
                                                metadata.Choice("anime", "b")], {}, item_id=job_id)
    assert replayed.status == "overridden"
    assert replayed.choice == "anime"
    assert replayed.provider == "human"
    assert replayed.distribution == {"anime": 1.0}
    assert replayed.cost_usd == 0.0
    assert mock.calls == calls_before  # the provider is never asked again


async def test_latest_override_wins(engine, mock_provider, dbp):
    script_engine(engine, mock_provider, {
        "classify": [[RawSample("artist_album", None, 0.95, "regular album")]],
    })
    job_id = db.insert_job(dbp, "Some Album", str(dbp.parent / "some-album"), {})
    for choice in ("anime", "game_other"):
        db.insert_override(dbp, decision_id=None, job_id=job_id, task_type="classify",
                           original_choice=None, override=choice)
    res = await engine.decide("classify", [metadata.Choice("artist_album", "a")], {}, item_id=job_id)
    assert res.choice == "game_other"
    assert db.latest_override(dbp, job_id, "classify")["override"] == "game_other"


async def test_override_is_per_job_and_per_task(engine, mock_provider, dbp):
    script_engine(engine, mock_provider, {
        "classify": [[RawSample("artist_album", None, 0.95, "regular album")]] * 2,
        "pick_release": [[RawSample("mbid-1", None, 0.95, "match")]],
    })
    job_a = db.insert_job(dbp, "A", str(dbp.parent / "a"), {})
    job_b = db.insert_job(dbp, "B", str(dbp.parent / "b"), {})
    db.insert_override(dbp, decision_id=None, job_id=job_a, task_type="classify",
                       original_choice="artist_album", override="anime")

    other_job = await engine.decide("classify", [metadata.Choice("artist_album", "a")], {}, item_id=job_b)
    assert other_job.status == "auto"
    other_task = await engine.decide("pick_release", [metadata.Choice("mbid-1", "a")], {}, item_id=job_a)
    assert other_task.status == "auto"


async def test_lyrics_none_override_skips_lyrics(settings, rules, dbp, engine, mock_provider,
                                                tmp_path, monkeypatch):
    """The "No lyrics for this track" radio records choice "none"; a re-plan
    replays it and attaches no sidecar."""
    work = tmp_path / "work"
    work.mkdir()
    make_wav(work / "01 - First Song.wav")
    import app.pipeline.state as state_mod

    monkeypatch.setattr(state_mod, "read_tags", lambda p: {
        "artist": "Test Artist", "title": "First Song", "album": "Some Album", "length_s": 180.0,
    })
    job_id = db.insert_job(dbp, "Some Album", str(work), {})
    db.insert_override(dbp, decision_id=None, job_id=job_id, task_type="lyrics_match",
                       original_choice="match_0", override=NO_LYRICS)

    class OneLyrics:
        async def search(self, **kwargs):
            return [{"id": 1, "track": "First Song", "artist": "Test Artist",
                     "album": "Some Album", "duration": 180,
                     "syncedLyrics": "[00:01.00] a line\n", "plainLyrics": "a line"}]

        async def close(self):
            pass

    original = lyrics_stage.LyricsClient
    lyrics_stage.LyricsClient = OneLyrics
    try:
        item = db.get_job(dbp, job_id)
        out = await lyrics_stage.fetch_lyrics(settings, rules, engine, dbp, item, {}, work)
    finally:
        lyrics_stage.LyricsClient = original

    assert out == {}
    events = [e["event"] for e in db.list_events(dbp, item_id=job_id) if e["stage"] == "lyrics"]
    assert "lyrics_skipped" in events


async def test_override_carries_through_replan(settings, rules, dbp, engine, mock_provider,
                                               album_dir):
    """force_rule style overrides must survive run_item, not fall back to review."""
    script_engine(engine, mock_provider, {
        "pick_release": [[RawSample("mbid-1", None, 0.9, "catalog match")]],
        "classify": [[RawSample("ABSTAIN", None, 0.0, "unsure")]],
        "name_entity": [[RawSample(None, {"entity": "Mock Series"}, 0.95, "clean name")]],
    })
    from app.pipeline import intake

    (job_id,) = intake.scan_source(settings, dbp)
    db.insert_override(dbp, decision_id=None, job_id=job_id, task_type="classify",
                       original_choice="ABSTAIN", override="anime")
    plan = await runner.run_item(settings, rules, engine, dbp, db.get_job(dbp, job_id))

    assert plan["rule"] == "anime"
    assert db.get_job(dbp, job_id)["state"] == "planned"


# --- MusicBrainz choice labels ------------------------------------------------

def test_release_labels_skip_missing_fields():
    label = metadata.release_label({"title": "Vida", "date": "2007-04-25"})
    assert label == "Vida (2007-04-25)"
    assert "None" not in label


def test_release_label_title_only():
    assert metadata.release_label({"title": "Vida"}) == "Vida"
    assert metadata.release_label({}) == "Unknown release"


def test_release_labels_render_every_present_field():
    label = metadata.release_label({
        "title": "Vida", "date": "2007-04-25", "country": "JP",
        "label": "Universal Jazz", "barcode": "UCCJ-9080",
    })
    assert label == "Vida (2007-04-25 · JP · Universal Jazz · UCCJ-9080)"


def test_identical_release_labels_get_a_hint():
    candidates = [
        {"id": "aaaaaaaa-1", "title": "Vida", "date": "2007"},
        {"id": "bbbbbbbb-2", "title": "Vida", "date": "2007"},
        {"id": "cccccccc-3", "title": "Vida", "date": "2008"},
    ]
    labels = metadata.release_choice_labels(candidates)
    assert len(set(labels)) == len(labels)  # every row is distinguishable
    # R-2: nothing human differs, so the hint is an edition number, never an id
    assert labels[0].endswith("· edition 1")
    assert labels[1].endswith("· edition 2")
    assert labels[2] == "Vida (2008)"


async def test_metadata_choices_have_no_none_labels(settings, rules, dbp, engine, mock_provider,
                                                    album_dir):
    mock = script_engine(engine, mock_provider, {
        "pick_release": [[RawSample("mbid-1", None, 0.9, "catalog match")]],
    })
    from app.pipeline import intake

    (job_id,) = intake.scan_source(settings, dbp)
    item = db.get_job(dbp, job_id)
    await metadata.resolve_metadata(settings, rules, engine, dbp, item, album_dir)

    decisions = [d for d in db.list_decisions(dbp, item_id=job_id) if d["task_type"] == "pick_release"]
    assert decisions
    labels = [c["label"] for c in json.loads(decisions[0]["choices_json"])]
    assert any(label.startswith("Test Album") for label in labels)
    assert not any("None" in label for label in labels)
    assert mock.calls >= 1
