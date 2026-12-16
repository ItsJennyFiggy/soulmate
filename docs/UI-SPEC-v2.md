# Soulmate UI — Functional & Visual Specification (v2, DRAFT)

> Draft from the design session; not finalized. Backend contract is locked in
> `docs/BACKEND-ALIGNMENT.md`. Reference visuals: Stitch project
> "Soulmate Slskd Interface" (desktop 1280px + folded 390px, all 4 routes).
> When Stitch HTML/CSS exports land, they replace the hand-built templates.

## 1. Design system ("anti-slop" utilitarian dark mode)

- Precision-instrument homelab utility density (Sonarr v4 / Navidrome / Linear).
  No hero banners, shadows, gradients, floating widgets, donut charts, oversized cards.
- Colors: canvas `#0F1115`, panel `#161920`, recessed `#12151B`, hairline `1px #262A34`,
  text `#E5E7EB` / muted `#9CA3AF` / disabled `#6B7280`. Accents: cyan `#38BDF8` (CTA,
  active nav, AI pick), emerald `#10B981` (ok/connected/verified FLAC), amber `#F59E0B`
  (DRY RUN, pending review, ABSTAIN, suspect transcode), rose `#F43F5E` (failures, locked).
- Type: Inter/Geist for UI; JetBrains Mono for paths, bitrates, catalogs, counts, costs, JSON.
- Geometry: 4–6px radii, compact rows 34–48px, mobile touch targets 36–44px, no horizontal scroll.

## 2. Shell & nav (4 tabs, responsive)

| Tab | Route | Purpose |
|---|---|---|
| Jobs | `/` | unified release pipeline: plain-language request → download → enrich → import |
| Search | `/search` | ad-hoc slskd search, deterministic rank, AI pick, manual enqueue, "Track as Job" |
| Review `(N)` | `/review` | decision-level triage; badge counts pending decisions, not jobs |
| System | `/system` | sub-tabs Config & Budget (`/system`) and Event Log (`/system/log`) |

- Breakpoint 900px: ≥900px persistent 210px left sidebar (+ footer telemetry: slskd queue count, version);
  <900px fixed 56px bottom bar, 4 icon+label tabs, no hamburger.
- Pinned top status bar (40px/38px): slskd connected/unreachable, DRY RUN/LIVE badge (read-only),
  budget `$X.XX / $25.00`, active model pill.
- Safety: every mutating action is a deliberate click.

## 3. Terminology

- Nouns for metadata/badges; verbs for buttons (`Review (2)`, `Preview Import`, `Retry`,
  `Apply & Re-plan`, `Scan Complete Dir`).
- Human labels for decision types (raw snake_case only inside expandable JSON):
  `rank_search`→Search pick, `pick_download`→Source selection, `plan_queries`→Query planning,
  `pick_release`→Metadata match,
  `classify`→Folder rule, `name_entity`→Folder name, `romanize`→Romanization, `lyrics_match`→Lyrics match.
- "Event Log" (not "Trace"). Import wording follows configured `import_mode` (Move/Hardlink/Copy).

## 4. Screens

### A. Jobs `/`
- Pinned intake bar (Jobs only): plain-language input + cyan `+ New Job` + `Scan Complete Dir`.
- State-first filter bar with counts: All / Acquiring / Needs Review / Ready to Import / Failed / Imported.
- Job row = one release bundle; resolved album title + origin subtitle (`Album (24 tracks) • from "25 Hours a Day" • peer: lossless_jp`);
  manual slskd downloads enter at `discovered` with Acq dot dimmed.
- Pipeline dots `Acq · Enr · Imp`; row clickable → `/jobs/{id}`, chevron right.
- Desktop: action buttons only on actionable states (outline style). Mobile 390px: no inline buttons;
  uniform 3-line cards (title+pill+› / detail / dots).

### B. Job detail `/jobs/{id}`
- Header: breadcrumb, title, state pill (distinct from global DRY RUN), monospace metadata
  (catalog/year/format/origin), `Re-plan` + `Preview Import` (dry-run) / `Import` (live), pipeline strip.
- §1 ACQUISITION (collapsible, collapsed on mobile, omitted for manual grabs): original prompt,
  `plan_queries` variant pills with hit counts, Source selection result + confidence.
- §2 ENRICH & IMPORT PLAN (expanded by default): mode status line, key-value summary
  (Metadata match / Romanization when triggered / Lyrics match / Destination), routing override bar
  (`Folder rule` select + `Folder name` input + `Override & Re-plan`), per-file src→dst diff preview.
- §3 tabbed footer: AI Decisions (N) with distribution bars/rationale/model/cost/latency/cache;
  Event Log (N) chronological with expandable JSON.

### C. Review `/review`
- Decision-level cards: reason (Below threshold / Model ABSTAIN / Budget cap), type filter pills,
  option rows with choice text + rendered destination path + vote bar + `60% (3/5)`.
- No default pre-selection; `Apply & Re-plan` disabled until explicit choice.
- ABSTAIN never a radio; hidden at 0%, recessed diagnostic row when >0%.
- Each card links `Job #{id} ›`, shows hints + model rationale/cost; `Mark Manual` on Source selection.

### D. Search `/search`
- Input + `Search`, toggles (`Prefer Full Album`, `FLAC Only`), non-blocking progress telemetry,
  `Track as Job →` escape hatch.
- Desktop table: RANK rail, PEER & TRUST, SLOT & QUEUE, RELEASE/FOLDER PATH (expandable),
  QUALITY SIGNAL (FLAC 16/44 ~910 kbps, amber transcode warning, rose locked X/Y),
  FILES (12 unlocked / 325 MB), ACTION (`Download (N)`), AI PICK badge on picked row.
- Expanded file drawer: select All/None, per-file checkbox+bitrate+size, single cyan `Enqueue Selected (N)`.
- Mobile: stacked cards, inline drawer, no horizontal scroll.

### E. System `/system`
- Config & Budget: runtime strip (write mode+method, slskd API latency, debug mode, sampling N),
  LLM budget bar + cap policy + provider fallback table (incl. local /v1/systemone slot),
  `Export Eval Set (.jsonl)` with override count, paths & safety allowlist, routing rules table
  (read-only + View Raw YAML).
- Event Log `/system/log`: level pills, stage dropdown, job # filter, text search, Live tail toggle, Clear;
  dense table with expandable JSON drawer + Copy.
