# Testing & mock data strategy

Soulmate can run **fully offline** for UI work, demos, and tests — no Soulseek
traffic, no downloads from real users, no MusicBrainz/LRCLib/LLM calls.

## Mock mode

Set `SOULMATE_MOCK=1`:

- `SlskdClient` returns canned search responses / transfer states
  (`app/mock.py::MOCK_SEARCHES`) — no Soulseek network traffic, enqueue is a no-op 201;
  searches are keyed by query substring, so want-flow query variants get different
  canned responses and per-query hit counts
- `MusicBrainzClient` / `LyricsClient` return canned payloads
- `DecisionEngine` swaps in a scripted `MockProvider` (deterministic answers,
  zero cost) — including a scripted ABSTAIN case so the review queue is visible,
  a scripted `plan_queries` plan and a scripted `pick_download` (best folder wins)
- `scripts/seed_mock.py` populates the DB with jobs in every state
  (`imported`, `planned`, `needs_review`, `failed`, `discovered`, plus the
  acquisition stages `planning`/`searching`/`downloading` and a `manual` grab),
  decisions with distributions/costs, events, and an enqueue with trust history.
  It also seeds the review edge cases: a `lyrics_match` card with two candidate
  payloads (synced-lyrics snippets + durations) and a generative `romanize`
  decision with no choices, which renders without radios or an Apply button.
- `scripts/preview_ui.py` additionally runs one want job end-to-end through the
  want flow (planning → searching → decided → downloading → discovered), so the
  preview shows a complete acquisition lifecycle
- `/preview?path=…` returns 404 for everything outside
  `SOULMATE_SLSKD_COMPLETE_DIR` / `SOULMATE_STAGING_DIR`, so mock mode (no real
  files on disk) has no play buttons — that is the documented behaviour, not a
  bug.

## Run a demo instance

```bash
SOULMATE_MOCK=1 SOULMATE_DATA_DIR=./data-mock uv run python scripts/seed_mock.py
SOULMATE_MOCK=1 SOULMATE_DATA_DIR=./data-mock uv run soulmate serve
# open http://localhost:8091
```

## Visual testing against Stitch screens

The Stitch exports are committed under `docs/stitch/` (desktop 1280px + folded
390px, tailwind config in each file is the design-token source of truth).

```bash
uv run python scripts/preview_ui.py --data-dir ./data-mock-preview   # mock, :8099
uv pip install playwright && uv run playwright install chromium
uv run python scripts/shoot.py --out /tmp/soulmate-shots
```

`scripts/shoot.py` screenshots `/`, `/review`, `/jobs/1` and `/system/log` at
1280×900 and 390×844, and prints any element wider than the viewport so a
horizontal-overflow regression fails loudly. Compare the captures with the
Stitch screens and record deltas in the PR description.

## Unit/integration tests

`uv run python -m pytest` — 102 tests, no network (external clients are monkeypatched
in `tests/conftest.py`; add `tests/test_mock.py` coverage for mock mode itself).

Coverage worth knowing about:

- `tests/test_want_flow.py` — the want backend: generative `plan_queries` variants
  (and the non-fatal title-only fallback on provider error/ABSTAIN), per-query
  searches merged and deduped by (username, filename) with per-query hit counts,
  `pick_download` fixed choices (folder / single file / manual + mandatory ABSTAIN),
  enqueue with `enqueues.job_id`, download progress from `/transfers/downloads`,
  the landed-path update (including the `source_path` UNIQUE clash guard), the
  `POST /api/jobs` / `POST /jobs` creation routes, `GET /api/jobs/{id}`,
  Mark Manual / pick overrides, the folder-name override re-plan, and a full
  mock-mode end-to-end run (planning → searching → decided → downloading →
  discovered).

Coverage worth knowing about:

- `tests/test_overrides.py` — `decision_overrides` replay in `DecisionEngine`
  (latest override wins, per job + task, `none` = skip lyrics for
  `lyrics_match`, overrides survive a re-plan) and the MusicBrainz choice-label
  builder (no `(None, None, …)`, duplicate labels get an MBID hint).
- `tests/test_web.py` — `/preview` allowlist (allowed vs. escaped/traversal and
  non-audio paths) and the `/api/status` queue depth (`null` when slskd is
  unconfigured, counted from `/transfers/downloads` in mock).
- `tests/test_ui_v2.py` — shell alignment: optionless review cards render no
  Apply button, the lyrics card carries snippets + "No lyrics for this track",
  full job names wrap, the job-detail strip uses Acquire/Enrich/Import, the
  event-log JSON is pretty-printed and visible, and the sidebar footer shows
  the queue depth + version (no "Workspace" label, no "data live").
