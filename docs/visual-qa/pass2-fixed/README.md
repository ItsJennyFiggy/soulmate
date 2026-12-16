# Visual QA pass 2 — fixes (before/after)

**Branch** `feat/visual-qa-pass2-fixes` (off `origin/main` @ `1241331`)
**Date** 2026-12-16 (UTC-8)
**Scope** the 31 items marked **fix** in `docs/visual-qa-report-2.md`, plus the job
delete flow from its §7. `drop`, `spec-wins` and `intentional` verdicts were left
alone on purpose.

Both states were captured against the same recipe: mock preview
(`SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099`), Chromium at
1280×900 and 390×844 (DPR 1, `colorScheme: dark`, `isMobile`/`hasTouch` at 390).
`before/` is the branch as it stood before this pass; `after/` is this branch.

The mock database was reseeded between the two sets, so the *counts* in a chip or
the event table differ slightly (15 jobs in the before run; the after run was
reseeded clean to 10 and the delete-flow demo then removed one seeded want job, so
the final shots show 9). Every measured geometry below is independent of those
counts.

`measurements.json` holds the after-state DOM probes for all 16 screen states;
the delete-flow screenshots were taken last, after the demo delete.

---

## 1. Zero horizontal overflow

`document.documentElement.scrollWidth − clientWidth` on every route, both widths:

| Route | 1280×900 | 390×844 |
|---|---|---|
| `/` | 0 | 0 |
| `/jobs/1`, `/jobs/3`, `/jobs/6` | 0 | 0 |
| `/search?q=vaundy` | 0 | 0 |
| `/review` | 0 | 0 |
| `/system` | 0 | 0 |
| `/system/log` | 0 | 0 |

All 16 states report `overflow: 0`. Where a row is intentionally scrollable (the
mobile filter chips) the document does not grow — the row scrolls in place.

The same probe at 950, 1024 and 1920 wide on `/`, `/jobs/3` and `/system` also
returns 0.

---

## 2. Measured deltas (before → after)

| Fix | Before | After |
|---|---|---|
| **SHELL-4** slskd chip | bare dot + `slskd connected`, no border, transparent background | chip 130×20 at x=704: `#0F1115` background, `#262A34` border, reads `slskd: Connected` |
| **SHELL-6** bar budget meter | none | 40×6 track immediately after `$0.03 / $25.00`, 2px visible fill at $0.0273 spend (0.1%) |
| **B-1** telemetry cluster | slskd at x=124 (over the sidebar), siblings at 879/955/1059 — spread across the bar | one right-hand cluster: chip 704, DRY RUN 841, budget 913, meter 1011, model 1059 (width 524) |
| **NEW-1** model pill title | `title="Active decision model"` | `title="deepseek-v4-1-flash-1017"` (the full value, also after `/api/status` refreshes) |
| **SHELL-9a** active filter chip | `#161920` background, count `#9CA3AF`; every inactive count `#6B7280` | `#1C2029` background, count `#38BDF8`; inactive counts `#F59E0B` (Needs Review), `#10B981` (Ready), `#F43F5E` (Failed), `#6B7280` (Acquiring/Imported) |
| **J-10** mobile chips | `flex-wrap: wrap`, three 34px rows | `flex-wrap: nowrap`, one 36px row, `scrollWidth 567 > clientWidth 390` → scrolls |
| **SHELL-7** mobile touch targets | `.btn-sm` 32, `.filter` 34, `.tab` 34, `.play-btn` 28 | `.btn-sm` 36, `.filter` 36, `.tab` 38, `.play-btn` 36 |
| **D-14** desktop play button | 20×20 | 24×24 |
| **A-1/A-2/A-6** System composition | 5 panels in 3 rows: budget 510×126, eval 510×126, providers 1030×178, paths 510×410, routing 510×410; header = h1 + subtitle + tabs | one bordered header row (h1 + pill tabs + `rules.example.yaml · v1 (cache key active)` on the right); budget+providers+eval-footer panel 510×346 at y=183, paths 510×346 beside it, routing 1030×410 full width below |
| **A-3** budget meter | 6px track, fill **0px** (0.4px at 0.1%), no `% used`, no cap marker | 8px track, fill **4px** (minimum visible), `0.1% used` in the panel head, cap marker at the track end, `$0.03 spent` / `$24.97 left of $25.00 / mo` |
| **A-4** runtime cells | two bare lines (`DRY RUN · move`, `4 ms`) | dot + coloured value + sub-label in every cell (`Dry-Run (preview only)` / `Import mode: move`, `Mock` / `no network calls`, `Off (prompt hashes only)` / `SOULMATE_DEBUG=false`, `N = 5 votes · Cache ON` / `Bumping rules v1 clears the cache`), 66px tall, value and sub-label wrap instead of clipping (390px and the 900–1100px band) |
| **A-5** sub-tabs | cyan underline tabs, 32px | pills 28px (36px at 390px), radius 4px, active = `rgba(56,189,248,.10)` fill + cyan border |
| **D-7** job-detail summary | two-column `label → value` rows | labelled 4-column grid (`250.5px ×4` at 1280), each cell key + value + sub-line, one column at 390px |
| **D-10** header meta | `2026 · [2026.04.12] fly away way out` (unlabelled), want jobs showed slug+hash | labelled pairs `YEAR 2026 · FORMAT FLAC · ORIGIN bt`; want jobs show `WANT <prompt>` |
| **NEW-3** decision badge | raw `auto` / `review` | `Auto-applied` (cyan), `Needs review` (amber), `Overridden` (muted) |
| **D-9** job Event Log | `JOB` column repeating `#3` | no JOB column; `--cols: 118px 60px 88px minmax(0,1fr) 64px` |
| **NEW-4 / L-4b** log row | text `Copy` button on all 100 rows, header `JSON` | icon-only Copy at `opacity: 0` until row hover/focus (always visible on touch), last column reads as a bare chevron, header `Expand` (sr-only) |
| **L-7** Live tail | checkbox + label | pill 92×32, radius 999, dot turns emerald with the label/border when polling |
| **S-8** search trust | every row `0% · new` + a 0px bar | `new peer` and no bar when there is no history; `0%` + bar only for a peer with history (1 of 3 mock rows) |
| **NEW-6** peer name | long names wrapped `% · new` to a second line | name ellipsizes; name+trust stay on one line (17px, trust y == name y), proved with a 46-character synthetic username |
| **NEW-7** mobile FILES | `quality files actions` on one grid row (~45px wide cell) | FILES gets its own line: `2 unlocked · 79.0 MB` on one line |
| **R-2** duplicate release options | `MBID 924a3c60` vs `MBID f053d79f` | differing attribute (`12 tracks` / `14 tracks`), falling back to `edition 1` / `edition 2`; no `MBID` anywhere in `/review` or the job-detail choice text |
| **NEW-8** review meta | four flex items, no separators | `60% confidence · mock/mock-model · $0.0033 · 420 ms` in text flow, 30px (2 lines) at 390px with the separators attached to their value |

---

## 3. Job delete flow (§7)

| State | File |
|---|---|
| Row `⋯` menu with the consequence copy and the destructive item | `after/delete-row-menu.png` |
| Job-detail `Delete job` confirm panel | `after/delete-job-detail-confirm.png` |
| Redirect toast after the delete | `after/delete-toast.png` |

Exercised on the mock preview against a seeded want job (#5): the row menu opened,
`Delete job` submitted, the browser landed on `/?deleted=5`, the list went from 10
to 9 rows and the toast read `Job #5 deleted — files were kept.` No live app data
was deleted.

---

## 4. Live app spot-check

`http://192.168.86.32:8091` (deployed at `03e685f`, before this branch) was read
through the Paseo browser: the System page and the status bar still show the
pre-fix state — bare `slskd connected` dot on the left, no budget meter in the
bar, five panels in three rows with underline sub-tabs, and at `$0.23 / $25.00`
the budget fill is a single sub-pixel tick. That is the state described in
report §3 and §6.1, so the deltas fixed here match what the deployment renders.
No live job was deleted; the delete flow was exercised only on the mock preview.

## 5. Files

`before/` — jobs (desktop, mobile), job-1 (desktop), search (desktop, mobile),
review (mobile), system (desktop, mobile), event log (desktop, mobile).

`after/` — the same ten states plus `job-3-*`, `job-6-*`, `review-desktop` and the
three delete-flow shots.

`measurements.json` — DOM probes per state: overflow, status bar boxes + computed
colours, filter chips, touch targets, System panels/meter/runtime, job-detail grid
and meta, search cells, review meta, log row.

## 6. Reproduce

```bash
# mock preview (reseed the temp dir for the 10-job dataset)
rm -rf "$(python3 -c 'import tempfile,pathlib;print(pathlib.Path(tempfile.gettempdir())/"soulmate-v2-preview")')"
SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099

# screenshots + overflow report for the four routes scripts/shoot.py covers
uv run --with playwright python scripts/shoot.py --base http://127.0.0.1:8099 --out /tmp/shots

# every route from this pass, both widths, with the overflow and geometry probes:
#   uv run --with playwright python - <<'PY'
#   ...page.goto(route); page.evaluate("() => [document.documentElement.scrollWidth,
#      document.documentElement.clientWidth]")...
#   PY
# The probe fields are the ones recorded in measurements.json (statusbar, filters,
# touch, system, jobDetail, search, review, log).
```

The delete flow can be re-exercised in the mock preview without touching live data:
open the `⋯` menu on any row, choose `Delete job`, and check the toast plus the
shorter list.
