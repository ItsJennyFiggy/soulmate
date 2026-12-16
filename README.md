# Soulmate

A semi-deterministic organizer for music collected over Soulseek. It replaces
ad-hoc "download with slskd, tag with Picard, fetch lyrics, move to the NAS"
workflows with one pipeline: **search/download -> stage -> MusicBrainz metadata
-> romanization -> lyrics -> classify/route -> import**, where every
non-deterministic step is an explicit, audited **decision** with a fixed choice
set, a confidence score, and a human review queue for low-confidence outcomes.

The core is a deterministic state machine, not an agent. LLM calls are confined
to a `DecisionEngine` that can only pick from a provided choice list (plus an
always-present `ABSTAIN`), so a model can never invent a path, a command, or a
free-text action.

## Architecture

```
slskd API ──► Search (rank candidates / enqueue downloads)
                │
                ▼
        jobs table (planning → searching → decided → downloading)
                │
                ▼
/data/slskd/complete ──► Intake ──► Staging ──► Pipeline stages ──► Plan (dry-run preview)
                                                        │
                              ┌─────────────────────────┤
                              ▼                         ▼
                     DecisionEngine ◄──── rules.yaml   Review queue (UI)
                     (fixed choices, confidence,
                      sampling, cache, budget)
                              │
                              ▼
                         Importer ──► Library (/data/media/music, move by default)
                              │
                              ▼
                    Audit log (SQLite events + JSON stdout logs)
```

### Jobs and states

One `jobs` table drives the whole flow. A natural-language request starts at
`planning -> searching -> decided -> downloading` and joins the file pipeline at
`discovered`; a manual slskd grab enters at `discovered` (or is tracked as
`manual`). Then:

`discovered -> staged -> planned -> needs_review -> approved -> imported`
(with `quarantined` / `failed` exits). The job row is updated in place when a
download lands; there is no join-by-filename. Every job keeps its full trace in
the UI and in the `events` table.

### DecisionEngine

Each non-deterministic step calls `decide(task_type, choices, context)`:

- `choices` is a fixed list; `ABSTAIN` is always appended.
- The configured provider answers N sampled times; the empirical distribution
  over choices is the confidence (same mechanism decision models such as Jev use
  natively; for chat models we sample).
- If the top probability clears the per-task threshold, the decision is
  auto-accepted. Otherwise it escalates (optional stronger model / reasoning
  pass) and finally lands in the **review queue**, where a human can override.
- Every decision is cached by `hash(task, choices, context, rules_version, model)`
  and recorded with provider, model, distribution, cost, latency and rationale.
- A monthly budget cap stops provider calls and routes everything to review.

Providers (all optional except one):

| Provider | Class | Config |
|---|---|---|
| `chat` | any OpenAI-compatible `/chat/completions` endpoint (Mistral + DeepSeek by default, Google AI Studio, local) | `SOULMATE_CHAT_API_KEY` (+ `SOULMATE_CHAT_BASE_URL` / `SOULMATE_CHAT_MODEL`) |
| `systemone` | any `/v1/systemone` endpoint, local or remote (Kev, Lev, LM Studio, Ollama, ...) | `SOULMATE_SYSTEMONE_BASE_URL` + `SOULMATE_SYSTEMONE_MODEL` |
| `jev` | hosted TypeSafe Jev | `SOULMATE_JEV_API_KEY` |

Soulmate never hosts or manages a model itself; local models are just another
API endpoint you point at.

## Safety

- **Dry-run by default** (`SOULMATE_DRY_RUN=true`): plans are computed and shown
  as a diff preview, but nothing is moved or written to the library.
- **Path allowlist**: the importer only writes under the configured library
  root, staging and quarantine dirs; all path components are sanitized and
  resolved before use.
- **No destructive deletes**: conflicts go to quarantine.
- **Audit everything**: every stage transition, decision (with distribution,
  cost, latency, rationale), and file operation is recorded.

## Observability

- **UI Event Log** (`/system/log`): filterable event stream (level / stage /
  job / text), each row expandable to full JSON — prompts included when
  `SOULMATE_DEBUG=true` (otherwise only hashes are stored).
- **Live tail** (`/api/events?after_id=N`): cheap JSON polling for the log view.
- **Status bar** (`/api/status`): dry-run flag, slskd connectivity
  (`/api/v0/application` ping), budget ledger spend vs cap, active
  provider + model, debug flag, version.
- **Per-job trace** (`/jobs/{id}`): the full lifecycle of one job.
- **Structured JSON logs on stdout** (visible via `docker logs` / Dozzle):
  one line per event with item id, stage, decision id, latency, cost.
- **Decision ledger**: every LLM call is a row in the `decisions` table with
  its cache key, so re-runs are free and reproducible.

## Quickstart

```bash
cp .env.example .env   # fill in keys and paths
docker compose up -d --build
# open http://localhost:8091
```

To run alongside slskd in an existing compose stack, either:

- **local build (fast iteration)**: copy the `soulmate` service from
  `docker-compose.yml` into that stack with `build: context: <path to this
  repo on the docker host>`, join the network that contains slskd, and set
  `SOULMATE_SLSKD_BASE_URL=http://slskd:5030`, or
- **registry image (stable)**: tag a release (`v*`) — the `release-ghcr.yml`
  workflow builds and pushes `ghcr.io/<owner>/soulmate:<tag>` and `:latest` —
  then use `image: ghcr.io/<owner>/soulmate:latest` with no build context.

Either way, create a dedicated readwrite API key in slskd (scoped by CIDR to
your docker networks) and put it in `SOULMATE_SLSKD_API_KEY`.

Local development:

```bash
uv sync --extra dev
uv run pytest
uv run soulmate serve        # web UI
uv run soulmate scan         # intake new downloads
uv run soulmate run --all    # build dry-run plans for staged items
```

## Configuration

All behavior policy lives in `config/rules.yaml` (see
`config/rules.example.yaml`): routing rules and destination directory
templates (game soundtracks vs anime vs artist/album), `import_mode`
(`move` | `hardlink` | `copy`, default `move`), romanization policy, lyrics
provider, per-task decision thresholds/sampling, provider fallback order, and
the monthly budget.

Human overrides in the review queue are recorded in `decision_overrides` and
exportable as a JSONL eval set from `/api/eval/export`.

## Roadmap

- [x] deterministic pipeline + dry-run plans
- [x] DecisionEngine with sampling-based confidence, cache, budget
- [x] chat (OpenAI-compatible) / systemone / jev providers
- [x] slskd search + download queue with album-first preference, quality/trust
      ranking and a `rank_search` decision
- [ ] natural-language "want" flow: `plan_queries` → multi-query search
      (incl. romanized/Japanese variants) → merged candidates → `pick_download`
      (album vs single vs collection vs manual)
- [ ] golden-set evaluation of provider accuracy/calibration (seeded from
      human-approved decisions in the review queue)
- [ ] optional fine-tuning data export for small local decision models

## License

MIT
