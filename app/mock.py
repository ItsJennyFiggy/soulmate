"""Mock mode: fully offline demo/testing data.

Enable with SOULMATE_MOCK=1. When enabled:
- SlskdClient returns canned search/transfer responses (no Soulseek traffic)
- MusicBrainzClient / LyricsClient return canned payloads
- DecisionEngine uses a scripted MockProvider (no LLM spend)
- scripts/seed_mock.py populates the DB with jobs in every state
"""
from __future__ import annotations

_enabled = False


def set_enabled(v: bool) -> None:
    global _enabled
    _enabled = v


def enabled() -> bool:
    return _enabled


# --- canned slskd -------------------------------------------------------------

def _f(name, size, length, ext, locked=False):
    return {"filename": name, "size": size, "length": length, "extension": ext, "isLocked": locked}


MOCK_SEARCHES = {
    "default": [
        {"username": "lossless_jp", "hasFreeUploadSlot": True, "queueLength": 0,
         "uploadSpeed": 512000, "lockedFileCount": 0, "lockedFiles": [],
         "files": [
             _f("music\\Vaundy\\fly away - way out\\01 - Vaundy - fly away.flac", 38_000_000, 259, "flac"),
             _f("music\\Vaundy\\fly away - way out\\02 - yama - way out.flac", 41_000_000, 274, "flac"),
         ]},
        {"username": "mp3only99", "hasFreeUploadSlot": True, "queueLength": 3,
         "uploadSpeed": 128000, "lockedFileCount": 0, "lockedFiles": [],
         "files": [_f("mp3\\vaundy\\way out.mp3", 8_300_000, 259, "mp3")]},
        {"username": "folderlocker", "hasFreeUploadSlot": False, "queueLength": 12,
         "uploadSpeed": 64000, "lockedFileCount": 2,
         "lockedFiles": [_f("music\\Vaundy\\Strobo\\01.flac", 1, 1, "flac"),
                         _f("music\\Vaundy\\Strobo\\02.flac", 1, 1, "flac")],
         "files": [_f("music\\Vaundy\\Strobo\\01.flac", 40_000_000, 260, "flac", locked=True),
                   _f("music\\Vaundy\\Strobo\\02.flac", 39_000_000, 250, "flac", locked=True)]},
    ],
}


def slskd_search(text: str) -> dict:
    responses = MOCK_SEARCHES.get("default")
    return {"search": {"id": "mock-search", "state": "Completed"}, "responses": responses}


def slskd_downloads() -> list[dict]:
    return [
        {"username": "lossless_jp", "state": "InProgress",
         "files": [{"filename": "music\\Vaundy\\fly away - way out\\01 - Vaundy - fly away.flac",
                    "bytes_transferred": 24_000_000, "size": 38_000_000}]},
        {"username": "dukeepoo", "state": "Completed",
         "files": [{"filename": "media\\I Don't Like Mondays\\Groooovy (2026)\\01 - Groooovy.flac",
                    "bytes_transferred": 37_885_385, "size": 37_885_385}]},
    ]


# --- canned MusicBrainz / lyrics ----------------------------------------------

MOCK_MB_RELEASE = {
    "releases": [{
        "id": "mock-mbid-1", "title": "Vida", "date": "2007-04-25", "country": "JP",
        "barcode": "UCCJ-9080", "status": "Official", "artist-credit": [{"name": "Akiko"}],
        "label-info": [{"label": {"name": "Universal Jazz"}}],
        "release-group": {"type": "Album", "title": "Vida"},
    }]
}

MOCK_LYRICS = [
    {"id": 12345, "trackName": "fly away", "artistName": "Vaundy", "albumName": "fly away / way out",
     "duration": 259, "syncedLyrics": "[00:01.00] mock synced lyric line\n[00:05.00] second line\n",
     "plainLyrics": "mock plain lyric"},
]


# --- scripted decision provider ------------------------------------------------

class MockProvider:
    """Deterministic provider for offline demos: answers per task type."""

    name = "mock"

    def __init__(self):
        from app.decisions.providers.base import RawSample

        self._raw = RawSample

    def configured(self) -> bool:
        return True

    async def decide(self, req, *, model=None, reasoning=False, samples=1):
        from app.decisions.providers.base import RawSample

        n = max(samples, 1)
        if req.choices is not None:
            # pick the first non-ABSTAIN choice, except lyrics for unknown artists
            pick = req.choices[0].id
            if req.task_type == "lyrics_match" and "akiko" in str(req.context).lower():
                pick = "ABSTAIN"
            out = [RawSample(pick, None, 0.95, "mock provider answer")]
            return out * n, 0.0, {"mock": True}
        # generative: romanize / name_entity
        if req.task_type == "romanize":
            value = {"romanized_title": "Mock Title", "english_title": None,
                     "romanized_artist": "Mock Artist", "english_artist": None,
                     "romanized_album": "Mock Album"}
        else:
            value = {"entity": "MOCK ENTITY", "entity_en": None}
        out = [RawSample(None, value, 0.95, "mock generative")]
        return out * n, 0.0, {"mock": True}
