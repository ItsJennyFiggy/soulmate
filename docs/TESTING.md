# Testing & mock data strategy

Soulmate can run **fully offline** for UI work, demos, and tests — no Soulseek
traffic, no downloads from real users, no MusicBrainz/LRCLib/LLM calls.

## Mock mode

Set `SOULMATE_MOCK=1`:

- `SlskdClient` returns canned search responses / transfer states
  (`app/mock.py::MOCK_SEARCHES`) — no Soulseek network traffic, enqueue is a no-op 201
- `MusicBrainzClient` / `LyricsClient` return canned payloads
- `DecisionEngine` swaps in a scripted `MockProvider` (deterministic answers,
  zero cost) — including a scripted ABSTAIN case so the review queue is visible
- `scripts/seed_mock.py` populates the DB with jobs in every state
  (`imported`, `planned`, `needs_review`, `failed`, `discovered`, plus the
  acquisition stages `planning`/`searching`/`downloading` and a `manual` grab),
  decisions with distributions/costs, events, and an enqueue with trust history

## Run a demo instance

```bash
SOULMATE_MOCK=1 SOULMATE_DATA_DIR=./data-mock uv run python scripts/seed_mock.py
SOULMATE_MOCK=1 SOULMATE_DATA_DIR=./data-mock uv run soulmate serve
# open http://localhost:8091
```

## Visual testing against Stitch screens

1. Export the Stitch screens (desktop 1280px + folded 390px) from the design
   session into `docs/stitch/` (not committed if large — reference locally).
2. Run the mock instance, screenshot each route at both widths.
3. Compare against the Stitch exports; record deltas in the PR description.

## Unit/integration tests

`uv run python -m pytest` — 54 tests, no network (external clients are monkeypatched
in `tests/conftest.py`; add `tests/test_mock.py` coverage for mock mode itself).
