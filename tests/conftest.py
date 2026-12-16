from __future__ import annotations

import wave
from pathlib import Path

import pytest

from app import db
from app.decisions.engine import DecisionEngine
from app.decisions.providers.base import Provider, RawSample
from app.rules import load_rules
from app.settings import Settings

REPO = Path(__file__).resolve().parent.parent


class MockProvider(Provider):
    """Scripted provider: each decide() call shifts one list of RawSamples."""

    name = "mistral_chat"

    def __init__(self, script: dict[str, list[list[RawSample]]]):
        self.script = script
        self.calls = 0

    def configured(self) -> bool:
        return True

    async def decide(self, req, *, model=None, reasoning=False, samples=1):
        self.calls += 1
        queue = self.script.get(req.task_type) or []
        batch = queue.pop(0) if queue else [RawSample("ABSTAIN", None, 0.0, "empty script")]
        # repeat the batch to fill requested sample count
        out = (batch * ((samples // max(len(batch), 1)) + 1))[:samples]
        return out, 0.001, {"mock": True}


class FakeMB:
    def __init__(self, db_path):
        pass

    async def find_by_barcode(self, barcode):
        return [{
            "id": "mbid-1", "title": "Test Album", "date": "2007-04-25", "country": "JP",
            "barcode": barcode, "status": "Official", "artist": "Test Artist",
            "label": "Test Label", "release_group_type": "Album", "release_group_title": "Test Album",
        }]

    async def search_release(self, artist, title, limit=10):
        return await self.find_by_barcode("TEST-0001")


class FakeLyrics:
    async def search(self, **kwargs):
        return []

    async def close(self):
        pass


@pytest.fixture
def settings(tmp_path):
    s = Settings(
        data_dir=tmp_path / "data",
        rules_path=REPO / "config" / "rules.example.yaml",
        slskd_complete_dir=tmp_path / "slskd_complete",
        staging_dir=tmp_path / "staging",
        quarantine_dir=tmp_path / "quarantine",
        library_dir=tmp_path / "library",
        dry_run=True,
        mistral_api_key="test-key",
        samples=3,
    )
    s.ensure_dirs()
    s.slskd_complete_dir.mkdir(parents=True, exist_ok=True)
    s.library_dir.mkdir(parents=True, exist_ok=True)
    return s


@pytest.fixture
def dbp(settings):
    db.init_db(settings.db_path)
    return settings.db_path


@pytest.fixture
def rules(settings):
    r = load_rules(settings.rules_path)
    r.library_root = str(settings.library_dir)
    r.path_allowlist = [
        str(settings.slskd_complete_dir), str(settings.staging_dir),
        str(settings.quarantine_dir), str(settings.library_dir),
    ]
    r.budget_usd_monthly = 25.0
    return r


@pytest.fixture
def mock_provider():
    return MockProvider


@pytest.fixture
def engine(settings, rules, dbp):
    return DecisionEngine(settings, rules, dbp)


@pytest.fixture(autouse=True)
def no_external_http(monkeypatch):
    monkeypatch.setattr("app.pipeline.metadata.MusicBrainzClient", FakeMB)
    monkeypatch.setattr("app.pipeline.lyrics_stage.LyricsClient", FakeLyrics)


def make_wav(path: Path, seconds: float = 0.1) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))


@pytest.fixture
def album_dir(settings):
    d = settings.slskd_complete_dir / "Test Artist (2007.04.25) Test Album [FLAC] {TEST-0001}"
    d.mkdir(parents=True)
    make_wav(d / "01 - First Song.wav")
    make_wav(d / "02 - Second Song.wav")
    return d
