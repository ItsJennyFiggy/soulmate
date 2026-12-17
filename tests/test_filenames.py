from __future__ import annotations

from pathlib import Path

from app import db
from app.decisions.providers.base import RawSample
from app.pipeline import importer, intake, runner
from app.pipeline.importer import apply_plan
from tests.conftest import make_wav

# --- naming rule: "NN - Title.ext", Picard style -----------------------------


def test_happy_path_is_track_number_dash_title():
    src = Path("/x/01. Akiko - Brazil.flac")
    assert runner.destination_filename(src, {"title": "Brazil", "tracknumber": "1"}) == "01 - Brazil.flac"
    assert runner.destination_filename(src, {"title": "Batucada", "tracknumber": "12"}) == "12 - Batucada.flac"
    # title case and the extension are left alone
    assert runner.destination_filename(src, {"title": "BReathing Life", "tracknumber": "3"}) == \
        "03 - BReathing Life.flac"
    assert runner.destination_filename(Path("/x/a.APE.flac"), {"title": "T", "tracknumber": "4"}) == "04 - T.flac"


def test_track_number_forms():
    src = Path("/x/a.flac")
    assert runner.destination_filename(src, {"title": "T", "tracknumber": "3/12"}) == "03 - T.flac"
    assert runner.destination_filename(src, {"title": "T", "tracknumber": " 7 "}) == "07 - T.flac"
    assert runner.destination_filename(src, {"title": "T", "tracknumber": "9"}) == "09 - T.flac"
    # numbers already wide enough keep their digits, three-digit ones are not cut
    assert runner.destination_filename(src, {"title": "T", "tracknumber": "100"}) == "100 - T.flac"
    assert runner.destination_filename(src, {"title": "T", "tracknumber": "12a"}) == "12 - T.flac"


def test_missing_tracknumber_drops_the_prefix():
    assert runner.destination_filename(Path("/x/a.flac"), {"title": "Groooovy"}) == "Groooovy.flac"
    assert runner.destination_filename(Path("/x/a.flac"), {"title": "T", "tracknumber": ""}) == "T.flac"
    assert runner.destination_filename(Path("/x/a.flac"), {"title": "T", "tracknumber": "0"}) == "T.flac"
    assert runner.destination_filename(Path("/x/a.flac"), {"title": "T", "tracknumber": "side a"}) == "T.flac"


def test_missing_title_falls_back_to_the_sanitized_source_stem():
    assert runner.destination_filename(Path("/x/01. Groooovy - I Don't Like Mondays.flac"), {}) == \
        "01. Groooovy - I Don't Like Mondays.flac"
    # a track number alone still prefixes the fallback
    assert runner.destination_filename(Path("/x/track.flac"), {"tracknumber": "5"}) == "05 - track.flac"


def test_stem_fallback_does_not_double_track_number():
    # no title tag: "07 - Artist - Song.flac" with track 7 -> "07 - Artist - Song.flac", not "07 - 07 - ..."
    assert runner.destination_filename(Path("/x/07 - Artist - Song.flac"), {"tracknumber": "7"}) == "07 - Artist - Song.flac"
    assert runner.destination_filename(Path("/x/07. Artist - Song.flac"), {"tracknumber": "07"}) == "07 - Artist - Song.flac"
    # different number in stem is kept
    assert runner.destination_filename(Path("/x/03 - Song.flac"), {"tracknumber": "7"}) == "07 - 03 - Song.flac"


def test_non_audio_files_keep_their_source_name():
    assert runner.destination_filename(Path("/x/cover.jpg"), {"title": "T", "tracknumber": "1"}) == "cover.jpg"
    assert runner.destination_filename(Path("/x/disc.log"), {}) == "disc.log"
    # still sanitized: control characters and dot-only names cannot survive
    assert runner.destination_filename(Path("/x/co\x01ver.jpg"), {}) == "cover.jpg"
    assert runner.destination_filename(Path("/x/..."), {}) == "_"


def test_title_is_sanitized_and_length_capped():
    assert runner.destination_filename(Path("/x/a.flac"), {"title": "AC/DC - Live", "tracknumber": "2"}) == \
        "02 - AC-DC - Live.flac"
    assert runner.destination_filename(Path("/x/a.flac"), {"title": ".."}) == "_.flac"
    long = runner.destination_filename(Path("/x/a.flac"), {"title": "x" * 300, "tracknumber": "1"})
    assert len(long) == 120 and long.startswith("01 - x") and long.endswith(".flac")


def test_collisions_are_numbered_by_source_name():
    entries = [
        (Path("/x/b.flac"), {"title": "Same"}),
        (Path("/x/a.flac"), {"title": "Same"}),
        (Path("/x/c.flac"), {"title": "Same"}),
    ]
    names = runner.destination_filenames(entries)
    # order follows `entries`, numbering follows sorted source names
    assert names == ["Same (2).flac", "Same.flac", "Same (3).flac"]
    assert runner.destination_filenames(entries) == names  # stable run to run


def test_collision_suffix_survives_the_length_cap():
    entries = [(Path(f"/x/{i}.flac"), {"title": "y" * 300, "tracknumber": "1"}) for i in range(3)]
    first, second = runner.destination_filenames(entries)[:2]
    assert len(first) == 120 and first.endswith(".flac")
    assert len(second) == 120 and second.endswith(" (2).flac")


# --- plan + import -----------------------------------------------------------


def wire_engine(engine, mock_provider):
    engine.providers = {"chat": mock_provider({
        "classify": [[RawSample("artist_album", None, 0.95, "regular album")]],
        "pick_release": [[RawSample("mbid-1", None, 0.9, "catalog match")]],
    })}


AKIKO_TAGS = {
    "01. Akiko - Brazil.wav": {"title": "Brazil", "tracknumber": "1", "artist": "Akiko"},
    "02. Akiko - Batucada.wav": {"title": "Batucada", "tracknumber": "2", "artist": "Akiko"},
    "03. Akiko - Breathing Life.wav": {"title": "Breathing Life", "tracknumber": "3", "artist": "Akiko"},
    "cover.jpg": {},
}


def akiko_dir(settings, tags: dict | None = None) -> Path:
    """slskd-style download: every filename repeats the artist."""
    d = settings.slskd_complete_dir / "Akiko (2007.04.25) (album) Vida [FLAC] {UCCJ-9080}"
    d.mkdir(parents=True)
    for name in tags or AKIKO_TAGS:
        make_wav(d / name) if name.endswith(".wav") else (d / name).write_bytes(b"\xff\xd8\xff")
    return d


async def test_plan_renames_to_picard_convention(settings, rules, dbp, engine, mock_provider, monkeypatch):
    wire_engine(engine, mock_provider)
    monkeypatch.setattr(runner, "read_tags", lambda p: AKIKO_TAGS.get(Path(p).name, {}))
    akiko_dir(settings)
    (job_id,) = intake.scan_source(settings, dbp)
    job = db.get_job(dbp, job_id)

    plan = await runner.run_item(settings, rules, engine, dbp, job)
    names = [Path(f["dst_rel"]).name for f in plan["files"]]
    assert names == ["01 - Brazil.wav", "02 - Batucada.wav", "03 - Breathing Life.wav"]
    assert not any("Akiko" in n for n in names)  # artist stays in the folder
    assert {str(Path(f["dst_rel"]).parent) for f in plan["files"]} == {plan["destination_rel"]}

    # dry-run preview shows the names and writes nothing
    assert settings.dry_run is True
    assert apply_plan(settings, rules, dbp, job, plan)["dry_run"] is True
    assert list(Path(settings.library_dir).rglob("*")) == []


async def test_import_places_renamed_files_and_lyrics(settings, rules, dbp, engine, mock_provider, monkeypatch):
    wire_engine(engine, mock_provider)
    monkeypatch.setattr(runner, "read_tags", lambda p: AKIKO_TAGS.get(Path(p).name, {}))
    # mutagen cannot write easy tags into the WAV fixtures; tag writing is not under test
    monkeypatch.setattr(importer, "write_tags", lambda path, tags: None)
    akiko_dir(settings)
    settings.dry_run = False
    (job_id,) = intake.scan_source(settings, dbp)
    job = db.get_job(dbp, job_id)
    plan = await runner.run_item(settings, rules, engine, dbp, job)
    plan["lyrics"] = {plan["files"][0]["src"]: {"source": "lrclib", "confidence": 1.0,
                                                "lrc": "[00:01.00] line\n"}}

    result = apply_plan(settings, rules, dbp, job, plan)
    assert result["files"] == 3
    imported = sorted(p.name for p in Path(settings.library_dir).rglob("*") if p.is_file())
    # the .lrc sidecar follows the renamed track
    assert imported == ["01 - Brazil.lrc", "01 - Brazil.wav", "02 - Batucada.wav", "03 - Breathing Life.wav"]
    assert db.get_job(dbp, job_id)["state"] == "imported"


async def test_plan_collisions_are_numbered(settings, rules, dbp, engine, mock_provider, monkeypatch):
    wire_engine(engine, mock_provider)
    # a rip with no track numbers and one repeated title: numbered, never overwritten
    tags = {name: {"title": "Brazil", "artist": "Akiko"} for name in AKIKO_TAGS if name.endswith(".wav")}
    monkeypatch.setattr(runner, "read_tags", lambda p: tags.get(Path(p).name, {}))
    akiko_dir(settings)
    (job_id,) = intake.scan_source(settings, dbp)
    job = db.get_job(dbp, job_id)

    plan = await runner.run_item(settings, rules, engine, dbp, job)
    names = [Path(f["dst_rel"]).name for f in plan["files"]]
    assert names == ["Brazil.wav", "Brazil (2).wav", "Brazil (3).wav"]
