# Soulmate UI v2 — Visual QA, pass 2

**Branch** `feat/visual-qa-pass2` (off `origin/main` @ `03e685f`)
**Date** 2026-12-16 (UTC-8)
**Scope** second read-only pass over every v2 route at 1280×900 and 390×844 on the
deployed app, compared against `docs/UI-SPEC-v2.md` and the 12 Stitch renders in
`docs/stitch/`. Pass 1 is `docs/visual-qa-report.md`; its blockers/majors were fixed on
`feat/visual-qa-fixes` (merged) and this pass verifies the result, triages the 19 deferred
nits, and investigates the two issues the maintainer reported afterwards.

**No application code, templates, CSS or JS were modified.** The only additions are this
report and `docs/visual-qa/pass2/` (screenshots + measurement dump).

Verdicts used throughout:

| Verdict | Meaning |
|---|---|
| **fix** | clear drift from the Stitch render or the written spec, and cheap to correct |
| **intentional** | implementation deliberately diverged from Stitch; the spec or the workflow supports the divergence |
| **spec-wins** | the Stitch render (or a pass-1 claim about it) contradicts the written spec; the implementation is right, do not "fix" |
| **drop** | drift exists but is not worth changing |

---

## 1. Method

| Item | Value |
|---|---|
| Live app | `http://192.168.86.32:8091` (dry-run, slskd connected, `main` @ `03e685f`) |
| Data at capture | 9 jobs (3 imported, 2 needs review, 4 want jobs), 15 pending decisions, 275 events, 250 live search hits for `vaundy` (50 rendered) |
| Desktop | 1280×900, DPR 1, `colorScheme: dark` |
| Mobile | 390×844, DPR 1, `isMobile`, `hasTouch` |
| Interaction | Paseo browser tab `118fbbc0…` for live probes, plus the scripted Playwright pass that produced the PNG set (same recipe as pass 1) |
| Measurement | `getBoundingClientRect` / `getComputedStyle` probes written to `docs/visual-qa/pass2/measurements.json` (31 screen states), a pixel diff of the status bar across scroll offsets, and a 273-row reproduction of the maintainer's long-log case with classic (non-overlay) scrollbars |

Zero horizontal overflow anywhere: `scrollWidth − clientWidth = 0` in all 31 measured
states, including the open search drawer and the expanded 273-row event log. Inter and JetBrains Mono are now actually served
(`document.fonts.check` true; canvas width probe 144.53px for Inter vs 142.27px for
Geist/`ui-sans-serif`, 96.00px for JetBrains Mono vs 96.02px for generic `monospace`), so
the pass-1 typography failure is gone.

Shell geometry is unchanged and correct: 210px sidebar ≥900px, 56px bottom bar <900px, no
hamburger, 40px bar desktop / 38px mobile, 6px panels, tokens identical to spec §1.

---

## 2. Summary

| Verdict | Count |
|---|---|
| fix | 31 |
| intentional | 2 |
| spec-wins | 3 |
| drop | 9 |
| **Total remaining deltas** | **45** |

Plus **41 pass-1 findings verified fixed** (§5) and **1 functional gap** that is not visual
(§7). No blockers remain; nothing on any screen breaks its primary job. 28 of the 31 fixes
are one- or two-line changes; the exception is the System page's panel re-composition
(A-1/A-2/A-6), which is a single template change.

**Both maintainer-reported issues are addressed in §3 and §4.** Short version:

- **(a) System → Config & Budget**: real drift, **fix**. The page keeps Stitch's panel
  geometry but re-arranges its contents into five panels across three rows where Stitch has
  two panels plus a full-width routing table, and the budget meter renders as a 4px cyan
  stub (0.9% of 484px).
- **(b) Status bar on the long event log**: **the reported symptom does not reproduce**, and
  the geometry is pixel-identical at every scroll offset — but the *cause of the impression*
  is real and cheap to fix: the slskd pill is detached from the other three telemetry pills
  so the bar's contents spread across the full window instead of forming a contained
  cluster on the right.

Top items I marked **fix**, in priority order:

1. Budget meter is invisible at real spend — `system.html:60-62`, `.bar-lg` fill = 4.3px at
   `$0.23 / $25.00`. Add `% used`, a cap marker and a minimum visible fill.
2. Status-bar telemetry cluster is split — `_v2_statusbar.html:14-19` (slskd left of the
   spacer, everything else right).
3. System sub-tabs are underline tabs, Stitch uses pill tabs — `v2.css:1224-1242`.
4. System page composition (budget / eval / providers / paths / routing) — `system.html:47-190`.
5. Active filter chip is one contrast step (`--panel`) and counts are untinted —
   `v2.css:536-538` vs Stitch `surface-container-high` + bucket-coloured counts.
6. Want-job rows show the prompt twice and jobs #6/#7 are visually identical —
   `_v2_job_row.html:6-8`.
7. Every search peer renders `0% · new` with a zero-width trust bar — `_v2_search_result.html:42-44`.
8. Job-detail header meta is an unlabelled joined string (and for want jobs a slug + hash) —
   `job.html:16-19,33`.

---

## 3. Issue (a) — System → "Config & Budget" vs the Stitch render

![system desktop](visual-qa/pass2/system-desktop.png)
*`system-desktop.png` — 1280×900, `$0.23 / $25.00`, 5 panels.*

![system scrolled](visual-qa/pass2/system-desktop-bottom.png)
*`system-desktop-bottom.png` — paths & safety + routing rules.*

### 3.1 Measured panel boxes (1280×900, content column 210→1280)

| # | Live panel | Box (x, y, w×h) | Stitch equivalent |
|---|---|---|---|
| 1 | LLM budget | 230, 223.6, 510×126.3 | left half of `LLM BUDGET & PROVIDERS`, together with #2/#3 below |
| 2 | Eval set | 750, 223.6, 510×126.3 | a footer row *inside* the budget panel (`Export Eval Set`) |
| 3 | Provider fallback | 230, 359.9, 1030×178 | table *inside* the budget panel, with a `COST MTD` column |
| 4 | Paths & safety | 230, 537.9, 510×409.6 | right half of row 1 (`Paths and safety allowlist`) |
| 5 | Routing rules | 750, 537.9, 510×409.6 | full-width panel below the two-column row |

Stitch's own structure confirms it (`docs/stitch/soulmate-system-desktop.html:204-428`):
header at :204 (h1 + sub-tabs + meta on one 40px row, `border-b`), runtime strip at :222,
two-column row at :259 with the budget+providers panel at :262 and paths at :359, routing
full-width at :401. The live page keeps Stitch's 510/510 + 1030 grid rhythm but assigns
different content to it, which is exactly what reads as "off".

The header block is also three stacked rows rather than one:
`h1` 230,60 (18px/650), subtitle `Configuration, budget and audit`, then sub-tabs at
230,116.9 — a 34px gap and a 32px tab row where Stitch has a single bordered 40px row with
`rules.yaml · v4 (cache key active)` on the right (live meta is `rules v1`).

| ID | Delta | Where | Verdict |
|---|---|---|---|
| A-1 | Five panels in three rows instead of Stitch's budget+providers / paths / full-width routing | `system.html:47-190` | **fix** |
| A-2 | `Export Eval Set` promoted to a peer panel of the budget (Stitch: a footer inside it, with `47 review overrides recorded`) | `system.html:70-82` | **fix** |
| A-3 | Budget meter: 6px track, fill **4.3px** (0.9%), no `% used`, no cap marker, no `$ remaining of $cap / mo` phrasing | `v2.css:473-487`, `system.html:53-66` | **fix** |
| A-4 | Runtime cells are two bare lines (`DRY RUN · move`, `4 ms`, `off`, `5`); Stitch has a status dot + coloured value + a sub-line (`Import mode: Move`, `SOULMATE_DEBUG=false`, `N = 5 votes · Cache ON`) | `system.html:24-45`, `v2.css:1244-1258` | **fix** |
| A-5 | Sub-tabs are cyan-underline tabs; Stitch uses pill tabs (active = `primary-container` tint + cyan border) | `v2.css:1224-1242`, `system.html:19-22` | **fix** |
| A-6 | Page header is three stacked rows (h1 / subtitle / tabs); Stitch is one bordered row with the config meta on the right | `system.html:11-22` | **fix** (part of A-1) |
| A-7 | Provider table has `Endpoint` + `State` instead of Stitch's `COST MTD` | `system.html:91-97` | **drop** — needs a per-provider spend aggregate in the backend; an empty column is worse than none |
| A-8 | Routing table has 2 columns; Stitch has 4 (`RULE NAME`, `DESTINATION TEMPLATE`, `EXTRACTION`, `CONFIDENCE THRESHOLD`) | `system.html:170-184` | **drop** — the threshold is already in the panel head (`auto-apply ≥ 80%`, `system.html:168`) and `rules.yaml` carries no extraction column |
| A-9 | `View Raw YAML` is a footer `<details>`; Stitch puts it in the panel head | `system.html:185-188` | **drop** — Y-1's label fix landed; placement is cosmetic |

Everything else on the page is correct and matches spec §4E: runtime fields (write mode +
import method, slskd latency, debug, sampling N), `$0.23 of $25.00` + `$24.77 left` + `cap
policy: hard stop`, provider fallback incl. the local `/v1/systemone` slot, paths + write
allowlist (4 entries), routing rules read-only with the auto-apply threshold, `Export Eval
Set (.jsonl)` with the override count.

![system mobile](visual-qa/pass2/system-mobile.png)
*`system-mobile.png` — 390×844, 2×2 runtime strip, stacked panels, provider rows now keep
their `ROLE / MODEL / ENDPOINT` labels.*

---

## 4. Issue (b) — pinned status bar on a long event log

Reproduced exactly as reported: `/system/log` at 1280×900 with **273 events rendered**
(`?limit=273`, `scrollHeight` 8,865px) in a window with classic 15px scrollbars
(`clientWidth` 1,265).

![event log scrolled](visual-qa/pass2/event-log-1280x900-scroll900.png)
*`event-log-1280x900-scroll900.png` — 273 events, scrolled 900px.*

### 4.1 Measured geometry

| State | scrollY | Bar box | Content column | Bar item x (brand / slskd / DRY RUN / budget / model / refresh) |
|---|---|---|---|---|
| top | 0 | 0,0 **1265×40** | 210,40 **1055** wide | 14 / 123.9 / 864.4 / 940 / 1043.8 / 1225 |
| scrolled | 900 | 0,0 **1265×40** | 210,−860 **1055** wide | 14 / 123.9 / 864.4 / 940 / 1043.8 / 1225 |
| bottom | 7965 | 0,0 **1265×40** | 210,−7925 **1055** wide | 14 / 123.9 / 864.4 / 940 / 1043.8 / 1225 |
| 1920×1080 top | 0 | 0,0 **1905×40** | 210 **1280** wide | 14 / 123.9 / 1504.4 / 1580 / 1683.8 / 1865 |

`document.scrollWidth === clientWidth` in every state (no horizontal overflow), and a pixel
diff of the bar's region (y 0–40, full width) between `scrollY=0` and `scrollY=900` returns
**an empty bounding box** — the bar is byte-identical while scrolling.

So: **the bar does not expand and the status items do not move when the log scrolls.** The
premise of the report is not reproducible on `03e685f`; what *is* reproducible is the static
layout behind the impression:

| ID | Delta | Where | Verdict |
|---|---|---|---|
| B-1 | The slskd pill is detached from the other three telemetry pills: `brand · slskd · [616px spacer] · DRY RUN · budget · model`. Stitch groups all four pills into one right-hand cluster (`slskd: Connected`, `DRY RUN MODE`, `$4.12 / $25.00`, `haiku-3.5`). This is the "pushed leftward" item — slskd sits at x=124 over the sidebar while its siblings start at x=864, so the bar's contents span the whole window | `_v2_statusbar.html:14-19` (`status-spacer` at :19, after the slskd item) | **fix** |
| B-2 | The bar is window-width, not content-width: 1265 at 1280 (content 210→1265) and 1905 at 1920 (content 210→1490, so the telemetry cluster ends 364px right of the content column). Stitch does the same (`sticky top-0` header above the sidebar+main row), and spec §2 only asks for a pinned bar with those four facts | `v2.css:142-149`, `_v2_base.html:19` | **spec-wins** — full-bleed is the design; no change needed |
| B-3 | Nothing re-lays-out on scroll, no `position: fixed` height/width mutation, nothing added by JS (`v2.js` has no scroll listener) | `v2.css:142-149`, `v2.js` | — (evidence for B-1/B-2) |

If the maintainer wants the bar contained by the content column, that is a new design
decision (it would contradict the Stitch header and every other screen); B-1 is the cheap
change that removes the "spread across the page" look while staying Stitch-faithful.

---

## 5. Cleared since pass 1 (verified again on the live app)

| Pass-1 ID | Was | Now |
|---|---|---|
| SHELL-1 | Inter/JetBrains Mono not shipped | `@font-face` woff2 for 4 Inter + 3 JBM faces, both load (`v2.css:9-63`) |
| SHELL-3 | budget + model dropped below 900px | all four telemetry facts at 390px (`_v2_statusbar.html:24-29`, `v2.css:1445-1462`) |
| SHELL-8 | square `s` mark, lowercase wordmark | 18px cyan circle + `Soulmate` (`v2.css:169-180`) |
| J-1 | 50.8px rows | **44.8px** desktop (in the 34–48 band), 71.1/89.9px mobile cards |
| J-2 | `ACQ ENR IMP` | `Acq · Enr · Imp` (no `text-transform`, `v2.css:617`) |
| J-3 | all-neutral action buttons | `data-tone` per state: amber `Review`, cyan `Preview Import`, rose `Retry` (`_v2_job_row.html:21-32`) |
| J-9 | three stacked intake rows on mobile | one row: input + `+` 36×36 + scan 36×36 (`v2.css:1512-1520`) |
| L-1 / L-2 / D-4 | JSON visible by default, sibling of the row, rows inert | hidden by default, nested inside `.log-row`, click or chevron toggles (`_v2_log_item.html:9-20`, `v2.css:1343-1356`); expanded row measures 253.6px with a 1004×211 payload |
| L-3 | unbounded query (33,303px page) | `LOG_PAGE_SIZE = 100` + "Load 100 more" (`app.py:29-31,421-441`, `log.html:89-98`); 3,502px page |
| L-4 / L-6 | `JSON` header with `Hide`; counts from the filtered set | header `Expand` (sr-only), chevron in the cell; `?level=WARNING` → `All 276 / Info 244 / Warn 16 / Error 16` |
| L-5 | neutral level pills | `Info` cyan, `Warn` amber, `Error` rose (`v2.css:1372-1378`) |
| L-8 / L-10 | number spinner, 100px text field | `type="text" inputmode="numeric"`; text field takes its own row on mobile (`log.html:48-56`) |
| L-9 | stage hidden on mobile | stage shown, job # hidden (`v2.css:1712-1713`) |
| D-1 | §1 rendered for manual grabs | omitted entirely when `job.prompt` is empty (`job.html:51`); §2/§3 renumber to 01/02 |
| D-2 | raw `artist_album` / UUIDs in the choice column | `d.choice_label` (`job.html:234`) |
| D-3 | no rationale in AI Decisions | `.rationale` rendered at `job.html:243` |
| D-5 / D-12 | three pipeline cards, mid-chain wrap | one-line strip `Acquire (Complete) → Enrich (Needs review) → Import (Pending)`, 3-col grid on mobile |
| D-13 | model/latency dropped on mobile | kept at 9.5px (`v2.css:1573`) |
| S-1 | 250 rows, 20,379px | 50 of 250 + `showing 50 of 250 by rank` (`search.html:57`) |
| S-2 | drawer as a separate full-width strip | path cell is the toggle, drawer nested in the item (`_v2_search_result.html:49-55,81`) |
| S-3 / S-7 / S-10 | cyan Download on all rows, `01` rank, Track-as-Job in the page head | outline `Download`, `#1` rank, `Track as Job →` in the control strip (`search.html:23-39`) |
| S-4 / S-5 | no depth/rate, no elapsed/pick | `FLAC 24/96 · ~2262 kbps`, `250 peers matched · 1032 files · 46.2s · live slskd`, `Search pick · 100%` |
| S-14 | `TIME · SIZE` wrapped | fits on one line |
| R-1 | 12 cards = 7,988px | 15 cards = 7,700.8px (159–519px each); still long but content-driven |
| R-2 | identical options | options now differ by destination/hint, but only by a raw MBID when they are true near-duplicates; see R-2 in §6.5 |
| R-3 / R-4 / R-5 | `no pre-selection` meta, unlabelled threshold, `Model unsure` | `15 decisions pending · the badge counts decisions, not jobs`, `Below threshold: 60% < 70%`, `Model ABSTAIN 100%` (`_v2_review_card.html:9-17`) |
| R-6 | no per-reason rail | 2px rail, amber/rose/grey by reason (`v2.css:968-979`) |
| R-7 | disabled Apply looked like an empty field | `btn-primary:disabled` = panel-high + dashed edge (`v2.css:392`) |
| Y-1 | `View Raw Config (JSON)` | `View Raw YAML · rules.yaml` |
| Y-6 / Y-7 | panel head collision, unlabelled provider cells | head wraps to its own line; `ROLE / MODEL / ENDPOINT` labels (`v2.css:1665-1674,1678`) |

---

## 6. Remaining deltas, per route

### 6.1 Shell and status bar (all routes)

![jobs desktop](visual-qa/pass2/jobs-desktop.png)

| ID | Delta | Where | Verdict |
|---|---|---|---|
| SHELL-2 | Active nav has no cyan left rail | `v2.css:280-284` | **spec-wins** — the Stitch nav item is `bg-surface-container-high border border-outline text-primary` with no rail (`docs/stitch/soulmate-system-desktop.html:186`); pass 1's "3px bar flush at x=0" is not in the render |
| SHELL-4 | slskd renders as a bare dot + lowercase `connected`; Stitch is a bordered chip reading `slskd: Connected` | `_v2_statusbar.html:14-18`, `v2.css:185-205` | **fix** |
| SHELL-5 | 26px refresh icon button, absent from Stitch | `_v2_statusbar.html:30-32` | **intentional** — it is the only way to re-poll `/api/status`; spec is silent |
| SHELL-6 | No budget meter in the bar (Stitch: 40×6px bar beside `$4.12 / $25.00`) | `_v2_statusbar.html:24-27` | **fix** |
| SHELL-7 | Mobile touch targets still under the 36–44px band: `.play-btn` 28×28, `.btn-sm` 32, `.tab` 34, `.filter` 34 | `v2.css:857,886-890,403,1438` | **fix** |
| SHELL-9a | Active filter chip sits one contrast step above canvas (`#161920`) with a grey count; Stitch uses `surface-container-high` (`#1C2029`) with the count in cyan and inactive counts tinted per bucket (amber/emerald/rose) | `v2.css:536-538` | **fix** |
| SHELL-9b | All six job buckets always render, including `Ready to Import 0` / `Failed 0` | `jobs.html:35-42` | **spec-wins** — spec §4A names all six states, and Stitch has no zero-count example to hide them by |
| NEW-1 | Model pill slides under 96px on mobile and is clipped to `deepseek-v4-1…`; `title="Active decision model"` hides the value entirely | `_v2_statusbar.html:28-29`, `v2.css:1451-1462` | **fix** (cheap: `title="{{ settings.chat_model }}"`) |

### 6.2 Jobs `/`

| ID | Delta | Where | Verdict |
|---|---|---|---|
| J-4 | Second column is `STATE` with one badge; Stitch has `STAGE & DETAIL` (candidate/peer/decision summary) | `jobs.html:47`, `_v2_job_row.html:15-17` | **intentional** — spec §4A defines the row as title + origin subtitle + dots and the filter bar is state-first; a second detail column would duplicate `job-sub` |
| J-5 | Headers `JOB / STATE / PIPELINE / ACTIONS` vs Stitch `JOB / RELEASE · STAGE & DETAIL · PIPELINE · ACTION` | `jobs.html:46-49` | **drop** — headers describe the columns accurately; plural is a style choice |
| J-6 | Desktop intake shows no leading icon (`.intake-icon` is `display:none`); Stitch has a pencil in the field | `v2.css:512`, `jobs.html:10-21` | **fix** (nit) |
| J-7 | For plan-less want jobs the title *is* the prompt and the subtitle repeats it: `Sherbert Island Mario Kart 64 ost` / `no plan · from "Sherbert Island Mario Kart 64 ost"` (same for #8, #2 and `Sherbert Island.mp3`) | `_v2_macros.html:114-120`, `_v2_job_row.html:6-8` | **fix** |
| NEW-2 | Consequence of J-7: jobs **#7 and #6 render as identical rows** (`I Don't Like Mondays by Groooovy, the album if it exists`, both `Manual`, both 89.9px on mobile) — the list looks duplicated | `_v2_job_row.html:6-8` | **fix** (same change: show `want · no plan yet` as the subtitle) |
| J-8 | Page heading block (`Jobs` + `Release pipeline · …` + `9 jobs`) sits between intake and filters; Stitch goes straight to the filter bar | `jobs.html:27-33` | **fix** |
| J-10 | Mobile chips wrap to three rows (`All 9 / Acquiring 4 / Needs Review 2` then `Ready to Import 0 / Failed 0 / Imported 3`) | `v2.css:1546-1548`, `jobs.html:35-42` | **fix** (one horizontally scrollable row, as Stitch) |

Row/pipeline/action behaviour all match spec §4A; the desktop mobile split (no inline
buttons on mobile, chevron everywhere) is correct.

### 6.3 Job detail `/jobs/{id}`

![job detail](visual-qa/pass2/job-3-desktop.png)
![job detail events](visual-qa/pass2/job-3-desktop-events.png)

| ID | Delta | Where | Verdict |
|---|---|---|---|
| D-6 | Section kickers are mono `01 / 02 / 03`; Stitch numbers them `1.` `2.` `3.` | `job.html:54,106,216` | **drop** — same information, the mono kicker suits the dense style |
| D-7 | Key-value summary is two-column `label → value`; Stitch is a labelled 4-column grid (Metadata match / Romanization / Lyrics match / Destination) | `job.html:120-155`, `v2.css:775-783` | **fix** |
| D-9 | Job-scoped Event Log repeats `#3` in a `JOB` column on all 39 rows | `job.html:282` | **fix** (drop the column on this tab) |
| D-10 | Header meta is one unlabelled joined string: `2026 · [2026.04.12] fly away way out`, and for want jobs a slug + hash (`i-don-t-like-mondays-by-groooovy-the-alb-8559fa58`) | `job.html:16-19,33` | **fix** |
| D-14 | `.play-btn` 20×20 desktop / 28×28 mobile on every file row | `v2.css:857,1440` | **fix** |
| NEW-3 | Decision status badge prints the raw machine word `auto` / `review` | `job.html:233` | **fix** |
| NEW-4 | Job-detail Event Log header still says `JSON` while `/system/log` says `Expand`, and each row carries a text `Copy` button | `job.html:284`, `_v2_log_item.html:14` | **fix** (use the `/system/log` treatment in both places) |
| NEW-5 | A want job whose planning found nothing renders `PLANNED QUERIES 0 candidates` followed by an empty `› Query plan JSON` drawer | `job.html:73-85` | **fix** (hide the drawer when the plan has no variants) |

Tabs, tab counts, distribution bars, rationale, routing override bar (`Folder rule` select,
read-only `Folder name`, `Override & Re-plan` disabled until a rule is chosen), file plan
(`Source → Destination`, per-file play, tags) and the dry-run wording all match spec §4B.

### 6.4 Search `/search`

![search desktop](visual-qa/pass2/search-desktop.png)
![search drawer](visual-qa/pass2/search-desktop-drawer.png)
![search mobile](visual-qa/pass2/search-mobile.png)

| ID | Delta | Where | Verdict |
|---|---|---|---|
| S-8 | Every one of the 50 rows shows `0% · new` with a 0px-wide trust bar — trust is visually absent on the whole table | `_v2_search_result.html:42-44` | **fix** (render `new peer` and no bar when there is no history) |
| NEW-6 | Peer name does not ellipsize, so `% · new` wraps to a second line on 4 of 50 rows (44.5px and 58.3px vs 40px) | `_v2_search_result.html:39-44` | **fix** |
| NEW-7 | At 390px the `FILES` cell is squeezed to ~45px and wraps `5 unlocked` / `299.7 MB` into four lines (`grid-area` row `quality files actions`) | `v2.css:1613-1641` | **fix** |
| S-9 | `Files` cell is two lines (`5 unlocked` / `299.7 MB`) instead of the spec's `5 unlocked / 299.7 MB` | `_v2_search_result.html:62-65` | **drop** — Stitch stacks the same two values |

Telemetry, rank rail, AI PICK badge with confidence, quality badges (depth/rate/suspect/
locked), path-cell drawer with `All`/`None`, `N selected` and `Enqueue Selected (N)` all
match spec §4D.

### 6.5 Review `/review`

![review desktop](visual-qa/pass2/review-desktop.png)
![review mobile](visual-qa/pass2/review-mobile.png)

| ID | Delta | Where | Verdict |
|---|---|---|---|
| R-1 | 15 cards still total 7,700.8px desktop / 10,874.8px mobile (page 8,016 / 11,244); six-option `classify` cards are 519px / 764px | `_v2_review_card.html:82-110` | **drop** — the length is now driven by real option sets, not by padding |
| R-2 | Duplicate `Metadata match` options are distinguished only by a raw MBID hint (`MBID 924a3c60` vs `MBID f053d79f`); the same fragment leaks into the job-detail choice text (`fly away / way out · f053d79f`) | `_v2_review_card.html:103`, `job.html:234` | **fix** — spec §3 confines ids to expandable JSON; show the differing attribute (track count / release date) instead |
| NEW-8 | Card meta line (`60% confidence  mistral_chat/…  $0.0015  947 ms`) fits one line on desktop but wraps to two at 390px with no separator to delimit the values | `_v2_review_card.html:61-67`, `v2.css:1014-1022` | **fix** |
| NEW-9 | `Source:` path takes two mono lines at 390px | `_v2_review_card.html:42-46` | **drop** — the full path is genuinely useful and there is nothing to shorten |

Spec §4C is otherwise satisfied: no default pre-selection (0 of 62 radios checked, 11 of 11
`Apply & Re-plan` disabled), ABSTAIN never a radio (10 recessed diagnostic rows), reason
detail stated numerically, `Job #N ›` on every card, `Mark Manual` on Source selection,
type filters that sum to the card count.

### 6.6 System `/system`

See §3 for the whole-page analysis and A-1…A-9. Cross-reference to the deferred list:
Y-2 = A-5, Y-4 = A-4, Y-5 = A-3, Y-8 = A-7, Y-3 = A-8, Y-1 = A-9.

### 6.7 Event log `/system/log`

![event log](visual-qa/pass2/event-log-desktop.png)
![event log expanded](visual-qa/pass2/event-log-desktop-expanded.png)
![event log mobile](visual-qa/pass2/event-log-mobile.png)

| ID | Delta | Where | Verdict |
|---|---|---|---|
| L-4b | Every one of the 100 rows carries a text `Copy` button next to the chevron; Stitch's last column is a bare chevron | `_v2_log_item.html:14` | **fix** (icon-only or hover-revealed) |
| L-7 | `Live tail` is a checkbox + label; Stitch renders it as a status pill | `log.html:59-62` | **fix** (nit) |
| NEW-10 | The filter block does not stick, so on a 3,502px page the level pills/stage/job/text controls are gone after one screen | `log.html:25-64` | **drop** — Stitch does not pin them either, and the `Clear` link is in reach at the bottom |

Everything else matches: dense 30px rows, payload hidden and nested, chevron rotates,
`Copy` works, level pills coloured, counts stable, `Load 100 more` at the bottom, `Live
tail` polls `/api/events` with the `New events — reload` banner, mobile rows are two lines
(55.7px) with the stage kept.

---

## 7. Functional gap (not visual): there is no way to delete a job

There is no delete affordance anywhere in the UI and no route to call:

- `app/web/app.py` exposes `POST /scan`, `POST /jobs`, `POST /jobs/{id}/run`,
  `POST /jobs/{id}/import`, `POST /jobs/{id}/force_rule`, `POST /search/download`,
  `POST /api/decisions/{id}/override` — and no `DELETE`/`POST …/delete` of any kind
  (`app.py:157-651`).
- `_v2_job_row.html:21-32` and `job.html:34-44` render only `Review`, `Preview
  Import`/`Import`, `Retry`, `Re-plan`.
- The only `delete` in the web layer is `url.searchParams.delete("bucket")` in `v2.js:122`.

Consequence on the live data: the four **want** jobs (`#6`–`#9`) are stuck. `#6`/`#7` are
`Manual` (marked manual, no plan, nothing to review, nothing to import) and `#8`/`#9` are
`Decided` with no plan; none of them can leave the Jobs list, and two of them are visually
indistinguishable (§6.2 NEW-2). Jobs in that state currently occupy the pipeline list
forever.

Suggested shape (for the implementation pass, not this one): a row-level `⋯` menu on the
Jobs row plus a destructive `Delete job` button in the job-detail header, both behind a
confirm, `POST /jobs/{id}/delete` → redirect `/` with a toast; the store needs a cascading
delete for the job's decisions/events. Until then the only removal path is direct DB access.

---

## 8. Spec deltas noticed while comparing (docs only, no UI change required)

1. **`Query planning` decision type** — the want flow emits `plan_queries`
   decisions, `Query planning` cards and a `Query planning` filter pill, but spec §3's label map stops at
   `lyrics_match`. The UI's human label is correct; the spec table is out of date.
2. **Row anatomy** — spec §4A says "job row = one release bundle; resolved album title +
   origin subtitle … pipeline dots" and never mentions a state column, so §6.2 J-4 cannot be
   judged from the spec alone (Stitch has `STAGE & DETAIL`, the implementation has `STATE`).
3. **Event Log rows** — spec §4E says "dense table with expandable JSON drawer + Copy", which
   is satisfied, but it does not say where `Copy` lives; that is why L-4b is a judgement call.
4. **Status bar width** — spec §2 pins the bar and lists its contents but is silent on
   containment; §4 B-2 therefore rests on the Stitch render, not the spec text.

---

## 9. Coverage

| Route | 1280×900 | 390×844 | Interactions exercised |
|---|---|---|---|
| `/` | ✓ top, `Needs Review` filter, scrolled 420px | ✓ top, scrolled | filter chips, row links, sticky intake |
| `/jobs/1` (imported, 12 files) | ✓ | — | file plan, tabs |
| `/jobs/2` (needs review, 1 track) | ✓ | — | title fallback (J-7) |
| `/jobs/3` (needs review, manual grab) | ✓ + events tab + decision expanded | ✓ + events tab | tab switch, decision expand, AD tab counts |
| `/jobs/6` (want, manual, no plan) | ✓ | ✓ | §1 present, empty plan states |
| `/search` | ✓ idle | — | intro state |
| `/search?q=vaundy` | ✓ + drawer + `All` selection | ✓ + drawer | drawer toggle, per-file select |
| `/review` | ✓ + radio picked + scrolled | ✓ + radio picked + scrolled | option pick enables one Apply |
| `/system` | ✓ + bottom | ✓ + scrolled | sub-tabs |
| `/system/log` | ✓ + row expanded + scrolled 900/3000 + `?level=WARNING` | ✓ + scrolled | row toggle, level filter, 273-row repro |

Not covered: keyboard-only traversal, screen-reader announcements, the 900–1024px band,
hover/focus states beyond default, and the three surfaces that are still stubs on `main`
(`+ New Job`, `Track as Job →`, `Mark Manual`).

### Files in `docs/visual-qa/pass2/`

`jobs-desktop`, `jobs-desktop-needs-review`, `jobs-desktop-scrolled`, `job-1-desktop`,
`job-2-desktop`, `job-3-desktop`, `job-3-desktop-decisions`, `job-3-desktop-events`,
`job-6-desktop`, `search-desktop`, `search-desktop-drawer`, `search-desktop-idle`,
`review-desktop`, `review-desktop-picked`, `review-desktop-scrolled`, `system-desktop`,
`system-desktop-bottom`, `event-log-desktop`, `event-log-desktop-expanded`,
`event-log-desktop-scrolled`, `event-log-desktop-scrolled-bottom`, `event-log-desktop-warn`,
`event-log-1280x900-scroll0`, `event-log-1280x900-scroll900`,
`event-log-1280x900-scrollBottom`, `event-log-1920x1080-scroll0`,
`event-log-1920x1080-scroll900`, `event-log-1920x1080-scrollBottom`, `jobs-mobile`,
`jobs-mobile-scrolled`, `job-3-mobile`, `job-3-mobile-events`, `job-6-mobile`,
`search-mobile`, `search-mobile-drawer`, `review-mobile`, `review-mobile-picked`,
`review-mobile-scrolled`, `system-mobile`, `system-mobile-scrolled`, `event-log-mobile`,
`event-log-mobile-scrolled` — plus `measurements.json` (31 states).

### Reproduce

```bash
curl -s http://192.168.86.32:8091/system/log?limit=273 | grep -c 'class="log-item"'   # 273

# the exact (b) reproduction: 1280x900 with classic scrollbars, 273 rows
# (Playwright, chromium launched with ignore_default_args=["--hide-scrollbars"])
#   goto /system/log?limit=273 ; measure .statusbar at scrollY 0 / 900 / bottom
#   pixel diff of y 0..40 between the two full-viewport screenshots

# deterministic alternative (mock mode, seeded DB)
SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099
```

Measurements quoted above come from DOM probes at capture time; the live app keeps
ingesting events and search results (275 events and 250 peers during this pass), so counts
inside a screenshot can differ by a few from the figure quoted beside it. Structural
findings do not depend on those counts.
