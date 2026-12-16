# Soulmate UI — functional feature spec

Audience: design agent. This describes *what the UI must do*, not how it looks.
The current server-rendered HTML in `app/web/templates/` is a working reference
implementation of every flow below.

## Global

- Persistent header: app name, nav (Inbox / Review / Queue / Log / Settings),
  and a **DRY-RUN / LIVE badge** reflecting `SOULMATE_DRY_RUN` — the single most
  important safety signal; it must be visible on every screen.
- Every destructive-capable action (import, override) is a deliberate click,
  never implicit.

## 1. Inbox (`/`)

- Table of all items: id, name, parsed hints (catalog/year/format badges), state
  pill (`discovered, staged, planned, needs_review, approved, imported,
  quarantined, failed`), per-row actions.
- Actions: **Scan** (register new downloads from the slskd complete dir),
  per-item **Plan** (run pipeline → build dry-run plan), per-item **Import**
  (apply approved plan; in dry-run shows preview only).
- Empty state explains what scanning does.

## 2. Item detail / trace (`/items/{id}`)

- Header: name, source path, state, hints, error if failed.
- **Plan card**: routing rule chosen, destination path, romanized/entity
  names, MusicBrainz release matched, per-file table (src → dst, tags,
  lyrics y/n). This is the diff preview before import.
- **Override control**: dropdown of routing rules + "override & re-plan"
  (human correction feeds the eval set).
- **Decisions table**: task, choice, confidence, status, provider/model,
  expandable distribution + samples.
- **Trace timeline**: every audit event for the item (stage, level, event,
  expandable JSON data) — the debugging surface.

## 3. Review (`/review`)

- Items in `needs_review` and all decisions with `status=review` (low
  confidence / ABSTAIN / budget-exceeded).
- Each decision card shows: choices with distribution bars, chosen value,
  confidence vs threshold, and a way to **override the choice** and re-plan.

## 4. Queue (`/queue`)

- Search box → live slskd search; results table per user: trust score, free
  slot, queue length, locked count, audio/total counts, expandable file list.
- Chosen row highlighted with the `rank_search` decision summary (choice,
  confidence, provider/model) and a **Download best match** button, plus
  per-row **Download folder** (only unlocked audio files are sent).

## 5. Log (`/log`)

- Filterable event stream: level, stage, item id, free-text search.
- Row expansion shows full JSON payload. This is the primary debugging UI.

## 6. Settings (`/settings`)

- Read-only view: dry-run flag, debug flag, rules file + version, library root,
  providers configured, provider order, slskd status, samples per decision,
  **monthly budget vs spent/remaining**, path allowlist, routing rules table.
- (Planned) inline editor for `rules.yaml` with version bump on save.

## Core flows to preserve

1. scan → plan → (review if needed) → approve/override → import
2. search → rank decision → download → (lands in slskd complete) → scan → …
3. any failure → item `failed`/`quarantined` with the error visible in trace
