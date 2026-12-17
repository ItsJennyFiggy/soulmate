# Soulmate UI v2 — mechanical visual-conformance sweep (all routes)

Six DOM probes, one `browser_evaluate` per check, on every route at 1280×900 and
390×844. Raw numbers: [`measurements-before.json`](measurements-before.json) /
[`measurements-after.json`](measurements-after.json); roll-ups in
`summary-before.json` / `summary-after.json`; full-page PNGs in `before/` and
`after/`.

Branch `feat/visual-sweep-rebased`, rebased off `origin/main` @ `bcffe8d` (the
merge of `feat/job-detail-pass3`); the original run below was taken on
`feat/visual-sweep-all-routes` off `origin/main` @ `596e618`. Mock mode:
`SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8101`. Routes: `/`,
`/jobs/1`…`/jobs/5`, `/search`, `/search?q=vaundy`, `/review`, `/system`,
`/system/log` — 11 routes × 2 viewports = 22 states per run.

## Rebased onto post-pass3 main

Pass 3 (`bcffe8d`) reworked the same ground this branch covers, so the three
sweep commits replay through 18 conflict hunks — 17 in `app/web/static/v2.css`,
1 in `tests/test_ui_v2.py`.

Resolved per hunk: **pass 3 keeps** what it changed structurally — the
decisions/events table markup and its `dc-*` classes, `.section-title` /
`.section-kicker` / `.section-hint`, `.kv-cell-key` and the other label blocks,
the shared `--pill-h` telemetry heights, the statusbar, the pill tabs and the
label tokens (muted labels, text titles/values). **This branch keeps** its
palette corrections (`--panel-high` instead of the `#181C24` hover, the
on-primary/on-warning inks, `--hairline` borders), the type floor and its 36px
touch bands. Where both sides set the same property, the larger size and the
token over the raw hex win — which is why pass 3's `.dc-choice` / `.dc-conf` /
`.dc-meta` cells now sit at the Inter 11px floor rather than 10px, and why
`.section-hint` / `.ov-label` / `.file-plan-foot` / `.file-dur` / `.dist-pct` are
muted at 11px. Both sides' new tests are kept.

Re-verified on the rebased tree (fresh mock seed, 22 states): overflowX 0,
box-in-box 0, off-palette 0, sub-floor text 0, mobile taps < 36px 0, labels off
muted 0, smallest type Inter 11 / JetBrains Mono 10. 141 tests pass (138 + the 3
below).

Two numbers further down are pre-rebase and no longer hold: the telemetry pills
are 20px at 390px as well now (pass-3 `--pill-h`, not 18/17px), and the tabs are
26px pills that take their 36px touch floor from a pseudo-element band in the
`@media (max-width: 899px)` touch block — pass 3 dropped the old mobile
`.tab { height: 38px }`.

## Probes

| # | Probe | Pass condition |
|---|---|---|
| 1 | `documentElement.scrollWidth − clientWidth` | exactly `0` |
| 2 | box-in-box: a `div/section/table` with border + radius + fill inside another one (controls excluded, `.btn/.badge/.play-btn/.json/.chip/.pill` → top-level route panels are single-level) | `0` per route |
| 3 | token colours: every painted `color` / `background-color` / border colour must be a §1 token (or an `on-*` ink), scanned over every visible element | `0` off-palette |
| 4 | type scale: Inter ≥ 11px (label-sm), JetBrains Mono ≥ 10px (mono-xs) — the smallest tokens in the Stitch config | `0` too small |
| 5 | geometry: status bar 40/38, sidebar 210, bottom bar 56, section summary 38, budget meter 40×6; mobile touch targets 36–44px measured as the **effective hit band** (`elementFromPoint`, so a `::after` expansion counts and a checkbox inside its label does not) | `0` under 36px at 390px |
| 6 | uppercase labels paint `--muted` (#9CA3AF); values paint `--text`. Values and status words (`meta-val`, `kv-cell-val`, `slot-state`, badges, chips, pills) are excluded — they are audited by probe 3 | `0` labels off muted |

### Cross-check against the live app

The same probe ran against the deployed app (`http://192.168.86.32:8091`, which
serves `main`, i.e. the *unfixed* stylesheet) on 9 of the routes — `/jobs/2` is
404 there and `/search?q=vaundy` exceeds the request timeout, so those two are
mock-only. Real data reproduces the same drift: off-palette 6–87 per state,
sub-floor text 2–113, mobile taps 1–101, labels off muted 0–9. The 30–40px row
rhythm, 40/38px bar, 210px sidebar and zero overflow also reproduce, so none of
the fixed findings is a mock artifact.

## Before → after

| state | overflowX | box-in-box | off-palette | sub-floor text | mobile taps <36 | labels not muted |
|---|---|---|---|---|---|---|
| `jobs-desktop` | 0 | 0 | 8 → 0 | 47 → 0 | n/a | 4 → 0 |
| `job1-desktop` | 0 | 0 | 10 → 0 | 19 → 0 | n/a | 12 → 0 |
| `job2-desktop` | 0 | 0 | 11 → 0 | 19 → 0 | n/a | 10 → 0 |
| `job3-desktop` | 0 | 0 | 11 → 0 | 22 → 0 | n/a | 11 → 0 |
| `job4-desktop` | 0 | 0 | 10 → 0 | 12 → 0 | n/a | 6 → 0 |
| `job5-desktop` | 0 | 0 | 10 → 0 | 13 → 0 | n/a | 9 → 0 |
| `search-idle-desktop` | 0 | 0 | 7 → 0 | 3 → 0 | n/a | 0 |
| `search-vaundy-desktop` | 0 | 0 | 18 → 0 | 21 → 0 | n/a | 7 → 0 |
| `review-desktop` | 0 | 0 | 30 → 0 | 9 → 0 | n/a | 0 |
| `system-desktop` | 0 | 0 | 6 → 0 | 23 → 0 | n/a | 7 → 0 |
| `log-desktop` | 0 | 0 | 6 → 0 | 51 → 0 | n/a | 9 → 0 |
| `jobs-mobile` | 0 | 0 | 11 → 0 | 62 → 0 | 1 → 0 | 0 |
| `job1-mobile` | 0 | 0 | 11 → 0 | 34 → 0 | 2 → 0 | 10 → 0 |
| `job2-mobile` | 0 | 0 | 12 → 0 | 37 → 0 | 2 → 0 | 8 → 0 |
| `job3-mobile` | 0 | 0 | 12 → 0 | 43 → 0 | 2 → 0 | 9 → 0 |
| `job4-mobile` | 0 | 0 | 11 → 0 | 30 → 0 | 2 → 0 | 6 → 0 |
| `job5-mobile` | 0 | 0 | 11 → 0 | 25 → 0 | 2 → 0 | 6 → 0 |
| `search-idle-mobile` | 0 | 0 | 8 → 0 | 12 → 0 | 1 → 0 | 0 |
| `search-vaundy-mobile` | 0 | 0 | 19 → 0 | 23 → 0 | 4 → 0 | 0 |
| `review-mobile` | 0 | 0 | 31 → 0 | 24 → 0 | 5 → 0 | 0 |
| `system-mobile` | 0 | 0 | 7 → 0 | 32 → 0 | 2 → 0 | 5 → 0 |
| `log-mobile` | 0 | 0 | 7 → 0 | 135 → 0 | 41 → 0 | 3 → 0 |

Probes 1 and 2 were already clean on `596e618` and stay clean. Shell geometry is
unchanged: 40px/38px bar, 210px sidebar, 56px bottom bar, 38px section summary,
40×6px budget meter, 20px status pills (18px at 390px on this run; post-pass-3
they are 20px at both widths — see the rebase note above).

Desktop `mobile taps <36` is `n/a` on purpose: the 36–44px floor is a touch rule
(spec §1) and desktop rows are the 28–34px dense controls the spec asks for. The
probe still records them — see `probe5.under36` in the JSON.

## Test guard

`tests/test_ui_v2.py` now pins probes 3, 4 and 6 against the stylesheet without a
browser: no off-palette hex, no font below the token floor, labels at label-sm and
muted. 126 tests passed on the original branch; 141 after the rebase onto
post-pass-3 main (38 more came with pass 3, and both sides' new tests are kept).

## Reproduce

```bash
SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8101   # mock app
# probe.py drives Playwright over the 22 states, writes measurements-<tag>.json
python probe.py --base http://127.0.0.1:8101 --out docs/visual-qa/sweep --tag after
```

## Fixes

All changes are in `app/web/static/v2.css` (plus the test guard); no template or
backend change was needed. Line numbers are post-change.

**Probe 3 — token colours**

| Line | Before | After |
|---|---|---|
| `v2.css:441` | `.btn:hover` `#181C24` / `#374151` | `--panel-high` / `rgba(56,189,248,.5)` (Stitch `hover:border-primary/50`) |
| `v2.css:444` | `.btn-primary` ink `#06121A` | `#001E2C` (Stitch `on-primary`) |
| `v2.css:447` | `.btn-primary:disabled` edge `#374151` | `--disabled` (dashes kept — pass-2 R-7) |
| `v2.css:448` | `.btn-primary:hover` `#5CC9FA` | `opacity: .9` (Stitch `hover:opacity-90`) |
| `v2.css:449` | `.btn-outline` border `#334155` | `--hairline` (Stitch `border-outline`) |
| `v2.css:170,133` | brand mark / skip link ink `#08131B`, `#06121a` | `#001E2C` |
| `v2.css:118` | `::selection` `#fff` | `--text` |
| `v2.css:663,935,1074,1325,1709` | row/option/section/file-plan/log hover `#181C24` | `--panel-high` |
| `v2.css:1275` | `.meta-sep` `#374151` | `--disabled` |
| `v2.css:1802` | `.toast` `#1B1F27` | `--panel-high` |
| `v2.css:1893` | `.bottombar-badge` ink `#1A1206` | `#2A1700` (Stitch `on-warning`) |

**Probe 4 — type floor (Inter ≥ 11px, mono ≥ 10px)**

`.table-head` 647, `.field-label` 485, `.subhead` 835, `.meta-key` 869,
`.kv-cell-key` 985, `.kv-cell-sub` 993, `.acq-key` 1021, `.variant-hits` 1012,
`.ov-label` 1043, `.file-plan th` 1054, `.file-plan-foot` 1075, `.file-dur` 1083,
`.tab-count` 1137, `.section-hint` 944, `.section-mode` 946, `.decision-choice` 1183,
`.decision-conf` 1184, `.decision-job` 1261, `.decision-reason` 1263,
`.decision-context` 1266, `.decision-meta` 1276, `.option-album` 1329,
`.option-path` 1330, `.option-hint` 1331, `.option-note` 1332, `.vote-label` 1338,
`.abstain-pct` 1353, `.file-head` 1468, `.system-meta` 1505, `.runtime-key` 1550,
`.budget-meta` 1577, `.provider-role` 1607, `.provider-detail` 1609,
`.allowlist` 1623, `.rule-desc` 1630, `.log-stage` 1710, `.log-job` 1711,
`.log-more` 1756, `.row-menu-note` 763, `.badge` 510, `.pill` 263,
`.telemetry-row` 363, `.json-copy` 1222, `.dist-pct` 1193; mono cases:
`.pipeline-label` 714, `.status-chip` 218, `.badge-mode` 261 (Inter → `mono-xs`),
`.pill-model` 275, `.peer-trust` 1407, `.path-meta` 1435, `.quality-main` 1439,
`.quality-badge` 1440, `.files` 1448, `.files .muted` 1449, `.slot` 1410,
`.log-time` 1709 (Inter 10 → `mono-sm` 11, Stitch's time cell), `.bottombar-item` 1879,
`.bottombar-badge` 1893. The 9/9.5px overrides inside the `@media (max-width: 899px)`
block (1825) were raised to the same floors or dropped where the base rule now carries
the right size (`.section-mode`, `.dist-pct`, `.vote-label`, `.log-time`, `.log-stage`,
`.status-chip`, `.badge-mode`).

**Probe 5 — geometry and touch**

| Line | Change |
|---|---|
| `v2.css:211` | `.status-cluster` `flex: none` → `0 1 auto` — the mono-xs pills were 1px wider than the viewport at 390px, which is the only probe-1 failure the sweep created and then fixed |
| `v2.css:2156-2161` | 36px tap bands via `::after` for `.breadcrumb a`, `.decision-job`, `.brand`, `.log-copy`, `.path-toggle` on touch layouts, so the painted box keeps the dense row height |
| `v2.css:2023` | `.decision-name` 9px padding + matching negative margin → 36px band on the review card title (`overflow: hidden` clips a pseudo-element) |
| `v2.css:1632` | `.raw-yaml > summary` 31.9px → 36px on touch |
| `v2.css:1418,1428` | `.path-toggle` `position: relative` and `color: inherit` — the button was inheriting the UA `buttontext` ink (`#ffffff`) |

Heights verified unchanged: bar 40/38, sidebar 210, bottom bar 56, section summary 38,
budget meter 40×6, status pills 20/18 (20/20 after the rebase — pass-3 `--pill-h`).
Desktop rows stay 40 (jobs), 30 (log), 34 (nav).

**Probe 6 — label colour**

`.table-head` 647, `.field-label` 485, `.subhead` 835, `.meta-key` 869,
`.kv-cell-key` 985, `.acq-key` 1021, `.runtime-key` 1550, `.file-plan th` 1054,
`.file-head` 1468 now paint `--muted` (#9CA3AF) instead of `--disabled` (#6B7280), and
`.meta-val` 875 paints `--text` instead of inheriting the muted meta line.

## Left alone

| Item | Why |
|---|---|
| SHELL-2, SHELL-9b, B-2, SHELL-5, J-4, A-7, A-8, A-9, D-6, R-1, NEW-9, NEW-10, pass-1 §11 | verdicts in `docs/visual-qa-report-2.md` (do-not-touch) |
| `.section-kicker` 10px mono, `.json` 10.5px mono, `.json-block > summary` 10px mono | at or above the mono-xs floor; D-6 says leave the kickers |
| Mobile status pills 18px / mode badge 17px (Stitch mobile: 20px inside a 40px bar) | the bar is 38px per spec §2 and all four telemetry facts + brand stay at 390px (SHELL-3 verified); pass 3 has since taken the Stitch 20px pill at 390px too, which the rebase keeps |
| Desktop controls 24–34px | the 36–44px floor is a touch rule; desktop rows are the 28–34px dense controls spec §1 asks for |
| `.file-dst` muted at 390px | deliberate de-emphasis once the destination dir is hidden on mobile |
| Uppercase *values* (`FLAC`, `BLACK TORCH`, `UCCJ-9080`) and status words (`FREE · Q:0`, `DRY RUN`) | they are values/tones, not labels; probe 6 excludes them and probe 3 covers their colour |
