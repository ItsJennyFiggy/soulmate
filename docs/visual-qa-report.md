# Soulmate UI v2 — Visual QA report

**Branch** `feat/visual-qa-report` (off `origin/main` @ `ee70578`)
**Date** 2026-12-16 (UTC-8)
**Scope** read-only inspection of every v2 route at 1280×900 and 390×844, compared
against `docs/UI-SPEC-v2.md` and the 12 exported Stitch renders in `docs/stitch/`.
**No application code, templates or styles were modified.** The only additions are
this report and `docs/visual-qa/` (screenshots).

---

## 1. Environment & method

| Item | Value |
|---|---|
| Live app | `http://192.168.86.32:8091` (dry-run, real seeded jobs, slskd connected) |
| Data at capture | 5 jobs, 12 pending decisions, 216 events, 250 live search results for `vaundy` |
| Desktop viewport | 1280×900, DPR 1 |
| Mobile viewport | 390×844, DPR 1, `isMobile`, touch |
| Interaction | Paseo browser tab `1eba0f5b…` (row-click probes, live-tail toggle, log toggle); scripted Playwright pass for the deterministic state matrix and the PNG set |
| Measurement | DOM probes via `getComputedStyle` / `getBoundingClientRect`; fonts probed by canvas width comparison |

Zero horizontal overflow was measured on every route at 390px
(`documentElement.scrollWidth − clientWidth = 0` on all six screens). The shell
geometry is correct: 210px sidebar ≥900px, 56px bottom bar <900px, no hamburger,
40px status bar desktop / 38px mobile, panels 6px radius, canvas `#0F1115`,
panels `#161920`/`#12151B`, hairline `#262A34`.

Severity legend — **blocker**: the screen's primary job is not possible or a hard
spec rule is broken on a core surface. **major**: user-visible drift that impairs
scanning or decision quality, or removes a named spec element. **minor**:
noticeable visual/structural drift. **nit**: polish.

Rows marked *spec-wins* document places where the Stitch render contradicts the
written spec and the implementation correctly follows the spec (do not "fix" these).
See §11.

---

## 2. Summary

| Severity | Count |
|---|---|
| Blocker | 2 |
| Major | 12 |
| Minor | 26 |
| Nit | 32 |
| **Total** | **72** |

Counts are unique issues. The per-viewport tables hold 77 rows because five issues
(`J-7`, `J-8`, `D-1`, `S-2`, `L-1`) appear under both desktop and mobile. The two
blockers share one root cause (`_v2_log_item.html` + `.log-json` CSS) but are counted
separately because `/system/log` and the job-detail Event Log tab are separate surfaces
and both need the fix.

### Top 10 issues

1. **Blockers — Event log JSON is visible by default and is a sibling of the row, not nested.**
   Every event renders a 211px pretty-printed payload; `_v2_log_item.html:13,17` ships
   `aria-expanded="true"` / label `Hide`, `.log-json` has no default-hidden rule, and the
   `<pre>` is outside `.log-row`. 216 events → a 33,303px page. Verified by clicking a row
   (nothing toggles) and by the toggle button (works, but only inverted).
2. **Same defect on job detail → Event Log tab.** 39 events × 156px inside the panel
   (`job.html:255–271`, included via `_v2_log_item.html`).
3. **Log rows are not expandable.** `.log-row { cursor: pointer }` (`v2.css:313`) but only
   the `Hide`/`Copy` buttons have handlers (`v2.js:385–394`). Verified: dispatching a click
   on `.log-row` leaves the JSON visible.
4. **`/system/log` has no `limit`** (`app.py:298` calls `db.list_events(...)` bare, while the
   job detail caps at `limit=200`, `app.py:192`) → every event is rendered.
5. **Review options are indistinguishable.** Job #3's Metadata match card renders two options
   with the same label and the same destination path (`_v2_review_card.html:90,98`); only the
   40% / 60% bars differ. The decision cannot be made from the card.
6. **Raw identifiers leak into AI Decisions.** The choice column prints `artist_album`,
   `match_2`, `match_0` and a 36-char UUID (`job.html:215`). Spec §3 restricts raw
   snake_case/ids to expandable JSON; `/review` already resolves these to human labels.
7. **Search file drawer is a separate full-width strip** under each result
   (`_v2_search_result.html:70–76`, `.drawer-summary` 28px, `v2.css:1089`), so every result is
   two visual rows (50px + 34px). Spec §4D makes the *path cell* the expand affordance; Stitch
   puts the chevron in the path cell and `Collapse` in ACTION.
8. **250 search results render unbounded** (20,379px page, all 250 with a cyan `Download (N)`
   primary button). No cap or pagination anywhere in `search.html:62–66`.
9. **Budget and active-model are dropped from the status bar below 900px**
   (`_v2_statusbar.html:22,26` + `.desktop-only`, `v2.css:1323,1333`). Spec §2 keeps
   `$X.XX / $25.00` in the pinned bar at every width; the Stitch mobile render keeps it too.
10. **Acquisition section is rendered for manual grabs.** Spec §4B says "omitted for manual
    grabs"; `/jobs/3` (no prompt) still shows `01 ACQUISITION → Manual grab — no natural-language
    prompt recorded` + two empty sub-blocks (`job.html:46–52`).

Next tier (also major): fonts not shipped (`v2.css:5–7`), rationale never rendered in job
detail (`job.html:223–248`), review card density (7,988px desktop / 12,699px mobile for 12
cards), mobile search cards interleave columns.

---

## 3. Design-token conformance

| Token | Spec | Measured | Verdict |
|---|---|---|---|
| Canvas | `#0F1115` | `rgb(15,17,21)` | pass |
| Panel / recessed | `#161920` / `#12151B` | `rgb(22,25,32)` / `rgb(18,21,27)` | pass |
| Hairline | `1px #262A34` | `1px rgb(38,42,52)` | pass |
| Radius | 4–6px | panels 6px, sm 4px | pass |
| Status bar | 40px / 38px | 40px desktop, 38px mobile | pass |
| Sidebar / bottom bar | 210px / 56px, no hamburger | 210px / 56px, 4 tabs | pass |
| Desktop rows | 34–48px | job rows **50.8px**, search rows 50px, log rows 40px, provider 36px | drift (J-1) |
| Mobile touch targets | 36–44px | bar items 98×55 ✓, but `.btn` 32px, `.btn-sm` 26px, `.filter` 28px, `.play-btn` 20×20 | drift (SHELL-7) |
| Accents | cyan/emerald/amber/rose | identical hex in `:root` | pass |
| Type: UI | Inter/Geist | **not installed** — Inter, Geist and `ui-sans-serif` all resolve to one fallback face (canvas width test: 150.2px for all three) | fail (SHELL-1) |
| Type: mono | JetBrains Mono | **not installed** — `"JetBrains Mono"` falls back to the default sans (150.2) while `monospace` measures 109.57 | fail (SHELL-1) |

`v2.css:5–7` documents the gap ("Drop woff2 files under `app/web/static/fonts/` and add
`@font-face`"), so the typography deviation is known — it is still visible on all six screens
and in every screenshot below (UI text renders in the system sans; telemetry in Menlo).

---

## 4. Shell (all routes)

![Jobs desktop](visual-qa/jobs-desktop.png)
*`jobs-desktop.png` — 1280×900.*

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| SHELL-1 | Inter/Geist for UI, JetBrains Mono for telemetry (spec §1) | Neither family is shipped or loaded; all text falls back to system sans + Menlo. Measured via canvas: Inter = Geist = `ui-sans-serif` = 150.2px | major | `app/web/static/v2.css:5-7`, `:37-38` |
| SHELL-2 | Active nav tab has a cyan left accent rail (Stitch: 3px bar flush at x=0 plus `surface-container-high` fill) | Cyan text/icon + `#1C2029` fill, but the left rail is the plain hairline (`1px solid #262A34`); item is inset 10px so no flush rail | minor | `app/web/static/v2.css:230-234`, `_v2_sidebar.html:5-8` |
| SHELL-3 | Pinned status bar carries slskd state, DRY RUN/LIVE, `$X.XX / $25.00`, active model at every width (spec §2; Stitch mobile keeps `$4.12 / $25`) | Budget and model pill get `.desktop-only` and are `display:none !important` under 900px; mobile bar is brand + slskd + DRY RUN + refresh | major | `_v2_statusbar.html:22,26`; `v2.css:1323,1333` |
| SHELL-4 | slskd status is a bordered chip, label capitalised ("slskd: Connected") | Unboxed dot + lowercase `connected` | nit | `_v2_statusbar.html:12-16` |
| SHELL-5 | Status bar has no refresh control in Stitch | Extra 26px icon button at the far right | nit | `_v2_statusbar.html:28-30` |
| SHELL-6 | Budget has a thin progress bar beside the amount (Stitch) | Amount only | nit | `_v2_statusbar.html:22-25` |
| SHELL-7 | Mobile touch targets 36–44px (spec §1) | `.btn` 32px (`:324`), `.btn-sm` 26px (`:348`), `.filter` 28px (`:469`), `.play-btn` 20×20 (`:803`). Measured mobile intake buttons 344×32, filter chips 28px tall | minor | `app/web/static/v2.css:324,348,469,803` |
| SHELL-8 | Circular cyan brand mark + wordmark "Soulmate" (Stitch) | Square rounded `s` glyph + lowercase `soulmate` | nit | `_v2_statusbar.html:7-10` |
| SHELL-9 | State/level chips read as a control strip with an unmissable active state; Stitch never shows zero-count buckets | Active chip is `#161920` on `#0F1115` — 1 step of contrast — and all six job buckets always render, including `Acquiring 0`, `Ready to Import 0`, `Failed 0` | nit | `v2.css:480`; `jobs.html:28-33` |

Sidebar footer telemetry (queue count + version) matches the Stitch pattern and is correct
(`_v2_sidebar.html:23-32`); bottom bar is 4 icon+label tabs with the Review count badge and no
hamburger (`_v2_bottombar.html`) — pass.

---

## 5. Jobs `/`

![Jobs desktop](visual-qa/jobs-desktop.png)
![Jobs desktop filtered](visual-qa/jobs-desktop-filter-needs-review.png)
![Jobs empty bucket](visual-qa/jobs-desktop-empty-bucket.png)
![Jobs mobile](visual-qa/jobs-mobile.png)

Stitch reference: `visual-qa/stitch/jobs-desktop.png`, `visual-qa/stitch/jobs-mobile.png`.

### 5.1 Desktop 1280×900

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| J-1 | Compact rows 34–48px (spec §1) | Job rows measure **50.8px** — `min-height` is 40px but the two-line cell pushes past 48. (Stitch renders the same rows at 57px, so both are outside the spec band; ours is the closer one) | minor | `v2.css:509-510`, `:520` |
| J-2 | Pipeline dots labelled `Acq · Enr · Imp` (spec §4A) | Rendered uppercase `ACQ ENR IMP` (`text-transform:uppercase`) | minor | `v2.css:561`; `_v2_macros.html:60` |
| J-3 | Action buttons take the state colour (Stitch: `Review (2)` amber outline, `Preview Import` cyan, `Retry` rose) | All three are neutral `btn-outline` `#334155`, so state colour is lost in the one column meant to signal it | minor | `_v2_job_row.html:21,24,28` |
| J-4 | Second column is `STAGE & DETAIL` (Stitch: candidate/peer/decision summary line) | Column is `STATE` with a single badge; the origin subtitle is the only detail | nit | `jobs.html:39`; `_v2_job_row.html:13-15` |
| J-5 | Column headers `JOB / RELEASE`, `ACTION` | `JOB`, `STATE`, `PIPELINE`, `ACTIONS` (plural for a single action) | nit | `jobs.html:38-41` |
| J-6 | Intake is one strip: leading pencil icon, plain-language example placeholder, `+ New Job`, `Scan Complete Dir` (both iconed) | No icons; placeholder `Track or album title, artist if you know it` does not demonstrate plain language. Input 770px, buttons 87px / 134px | nit | `jobs.html:7-15` |
| J-7 | Row title is the resolved album title, subtitle the origin (spec §4A) | Correct when a plan exists; for plan-less jobs the title falls back to `job.name`, producing `Sherbert Island.mp3` over `from "Sherbert Island.mp3"` (title repeated as origin) | nit | `_v2_macros.html:110-116`; `_v2_job_row.html:5-7` |
| J-8 | Page content starts at the filter bar (Stitch has no page heading) | Extra `Jobs` H1 + `Release pipeline · …` subtitle + `5 jobs` meta block sits between the intake bar and the filters | nit | `jobs.html:19-25` |

Filters, counts, row chevron, stretched-link row click (`v2.css:532`) and desktop-only action
buttons all behave per spec. Empty-bucket state renders correctly
(`jobs-desktop-empty-bucket.png`).

### 5.2 Mobile 390×844

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| J-9 | Intake collapses to one row with icon-only actions (Stitch: input + `＋` + scan icons, 48px tall) | Stacks into **three** full-width rows: input 344×32, `+ New Job` 344×32, `Scan Complete Dir` 344×32 → 128px of chrome before the title | minor | `v2.css:1381-1382`; `jobs.html:5-17` |
| J-10 | Filter chips in one horizontally scrollable row (Stitch) | Wraps to two rows and keeps the three zero-count buckets | nit | `v2.css:1389-1390`; `jobs.html:28-33` |
| J-7 | (as above) | (as above) | nit | `_v2_macros.html:113-115` |
| J-8 | (as above) | H1 + subtitle still occupy two lines above the cards | nit | `jobs.html:19-25` |

Three-line cards (title+pill+› / detail / dots) at 71px, no inline buttons, bottom bar with
Review badge — all match spec §4A and the Stitch mobile render.

---

## 6. Job detail `/jobs/{id}`

Inspected `/jobs/3` (needs_review, manual grab, 2 files, 6 decisions, 39 events) and
`/jobs/1` (imported, 12 files).

![Job detail desktop](visual-qa/job-detail-3-desktop.png)
![Acquisition collapsed](visual-qa/job-detail-3-desktop-acquisition-collapsed.png)
![Event log tab](visual-qa/job-detail-3-desktop-events-tab.png)
![Decisions expanded](visual-qa/job-detail-3-desktop-decisions-expanded.png)
![Job 1 plan](visual-qa/job-detail-1-desktop.png)
![Job detail mobile](visual-qa/job-detail-3-mobile.png)

Stitch reference: `visual-qa/stitch/job-detail-desktop.png`, `visual-qa/stitch/job-detail-mobile.png`.

### 6.1 Desktop 1280×900

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| D-1 | §1 ACQUISITION is collapsible, "omitted for manual grabs" (spec §4B) | Always rendered. `/jobs/3` has no prompt yet shows the section with `Manual grab — no natural-language prompt recorded`, `No query plan recorded`, `No source-selection decision recorded` — three empty states in a header-level section | major | `job.html:46-52`; `:60-62,73-75,85` |
| D-2 | Human labels only; raw snake_case/ids confined to expandable JSON (spec §3) | The choice column prints raw values: `artist_album`, `match_2`, `match_0`, and a full 36-char UUID for Metadata match. `/review` resolves the same rows to "Artist / Album" style labels | major | `job.html:215` (vs `_v2_review_card.html:86-90`) |
| D-3 | AI Decisions rows show "distribution bars / **rationale** / model / cost / latency / cache" (spec §4B) | Body renders distribution rows + `Decision JSON` only; no rationale element exists in the panel. `/jobs/2` has 0 `.rationale` nodes while `/review` has 13 for the same decisions | major | `job.html:223-248` |
| D-4 | Event Log (N) chronological with **expandable** JSON (spec §4B) | Same defect as L-1: 39 rows, each 156px, payload visible by default, `Hide` label, `aria-expanded="true"` | blocker* | `job.html:266`; `_v2_log_item.html:13,17` |
| D-5 | Pipeline "strip" (spec §4B; Stitch: dots + words on one line) | Three bordered cards with `→` separators (`pipeline-card`) — reads as three buttons | nit | `v2.css:643-654`; `_v2_macros.html:80-83` |
| D-6 | Section numbering `1.` `2.` `3.` (Stitch) | Mono kicker `01` `02` `03` | nit | `job.html:48,81,157` |
| D-7 | Key-value summary as a labelled 4-column grid (Stitch) | Two-column `label → value` rows | nit | `job.html:135-153`; `v2.css:718-729` |
| D-8 | Decision summary is one calm line | Summary content overflows its cell by 4px at 1280 (`scrollWidth 1008` vs `clientWidth 1004`); on narrower desktops the chips squeeze or truncate | minor | `v2.css:851-866`; `job.html:212-221` |
| D-9 | Event Log rows are job-scoped | A `JOB` column repeats `#3` on all 39 rows | nit | `job.html:262` |
| D-10 | Header shows catalog / year / format / origin (spec §4B) | One mono line joining whatever hints exist (`2026 · [2026.04.12] fly away way out`); no labels, no origin/peer | nit | `job.html:16-19,31` |

The file plan itself is correct (`job-detail-1-desktop.png`): 35px rows, `Source → Destination`,
per-file play buttons, 12/12 files listed with no overflow.

Header, state pill, breadcrumb, `Re-plan` + `Preview Import` (dry-run wording), mode line,
routing override bar (`Folder rule` select, read-only `Folder name`, `Override & Re-plan`) and
the AI Decisions / Event Log tab strip all match spec §4B. Toggling §1 collapsed works; tab
switching works; `Override & Re-plan` is correctly disabled until a rule is chosen.

### 6.2 Mobile 390×844

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| D-1 | §1 collapsed on mobile (spec) and omitted for manual grabs | Collapsed on mobile ✓, but still present for the manual grab | major | `job.html:46` |
| D-12 | Pipeline strip stays on one line | Wraps mid-chain, leaving a dangling `→` at the end of line 1 (`Acquire (Complete) → Enrich (Needs review) →`) and `Import (Pending)` alone on line 2 | minor | `v2.css:643-654` |
| D-13 | Audit info visible on mobile | Decision rows drop model, latency and `cached`; only status / type / choice / % / cost survive | minor | `v2.css:1438`; `job.html:216-220` |
| D-14 | 36–44px touch targets | `.play-btn` 20×20 next to each file row and 32px `Re-plan` / `Override & Re-plan` buttons | minor | `v2.css:801-811`; `:324` |

§2 and §3 open by default on mobile, §1 collapsed, file plan and override bar stack cleanly —
pass. No horizontal overflow.

---

## 7. Search `/search`

![Search results desktop](visual-qa/search-results-desktop.png)
![Search drawer desktop](visual-qa/search-drawer-desktop.png)
![Search empty](visual-qa/search-empty-desktop.png)
![Search results mobile](visual-qa/search-results-mobile.png)
![Search drawer mobile](visual-qa/search-drawer-mobile.png)

Stitch reference: `visual-qa/stitch/search-desktop.png`, `visual-qa/stitch/search-mobile.png`.

### 7.1 Desktop 1280×900 (`q=vaundy`)

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| S-1 | Desktop table of ranked candidates; Stitch shows a working set of rows | All **250** live results rendered (3,489 files) → 20,379px page. No cap, no pagination, no "show more" | major | `search.html:62-66` |
| S-2 | Path cell is the expandable control; expansion happens in place (spec §4D "RELEASE/FOLDER PATH (expandable)", Stitch chevron in the cell + `Collapse` in ACTION) | The drawer is a separate full-width strip under each row (`Files (5) 299.7 MB ›`, 28px), so every candidate costs two rows — 50px + 34px — and the table loses its column rhythm | major | `_v2_search_result.html:70-76`; `v2.css:1089-1104` |
| S-3 | Cyan is reserved for the primary CTA / AI pick (spec §1) | Every row's `Download (N)` is `btn-primary` cyan: 250 cyan CTAs on one page. Stitch uses a neutral outline `Download` and reserves cyan for `Enqueue Selected` | minor | `_v2_search_result.html:62` |
| S-4 | `QUALITY SIGNAL` = `FLAC 16/44 ~910 kbps`, amber transcode badge, rose `locked X/Y` (spec §4D) | `FLAC · ~2173 kbps` — no bit depth / sample rate. Warnings are bare 9.5px coloured text, not badges; locked counts render as `N locked` only when >0 (0 rows in this data set) | minor | `_v2_search_result.html:47-50`; `v2.css:1078-1080` |
| S-5 | Telemetry: peers, elapsed, AI pick identity + confidence (Stitch `6 peers matched · 18.4s · AI Pick: #1 lossless_jp (94%)`) | `250 peers · 3489 files · live slskd` plus a separate pill `Search pick · 100%` and `chat/deepseek-v4-1-flash-1017`; no elapsed time, no picked peer, no rank | minor | `search.html:39-50` |
| S-6 | `AI PICK` badge with confidence | Badge renders correctly on the picked row with a 2px cyan inset rail, but carries no confidence | nit | `_v2_search_result.html:32`; `v2.css:1056` |
| S-7 | `RANK` rail reads `#1`, `#2` (Stitch) | Zero-padded `01`, `02` in a 42px grey cell | nit | `_v2_search_result.html:28`; `v2.css:1052,1060-1061` |
| S-8 | Trust shown as a percentage chip + bar (Stitch `[98%]`) | Every peer renders `0% trust · new peer` with a 0-width 64×2px bar → trust is visually absent on all 250 rows (may be a data-link gap, but it is the shipped render) | minor | `_v2_search_result.html:35-36`; `v2.css:1066` |
| S-9 | `FILES (12 unlocked / 325 MB)` | `5 unlocked` over `299.7 MB` on a second unlabelled line; the strip repeats `Files (5)` with a different label for the same number | nit | `_v2_search_result.html:52-55,72-74` |
| S-10 | `Track as Job →` is part of the search screen's escape hatch near the controls (spec §4D; Stitch: in the telemetry strip under the input) | Moved into the page head as a small outline button, above the search form and ~900px to its right | minor | `search.html:12-14` |

Selection semantics are correct: `All` / `None`, per-file checkboxes, `N selected`, disabled
`Enqueue Selected (0)` until selection, and the hidden payload is a valid JSON array
(`[{"filename":"…","size":54885348}]`) that updates the count and label. Zero-result branch
renders `No candidates / Try a broader query.` (`search-empty-desktop.png`).

### 7.2 Mobile 390×844

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| S-11 | Stacked cards with labelled facts (spec §4D) | Cells reflow into a 2-col grid that interleaves them (measured row 364×128): line 1 = rank `01` + peer/AI PICK + **quality signal** (`FLAC · ~2262 kbps`) at the right; line 2 = folder path; line 3 = `FREE queue 0` + `5 unlocked 299.7 MB` + `Download (5)`. Three different column meanings share a line with no separators or labels | major | `v2.css:1458-1490`; `_v2_search_result.html:26-67` |
| S-12 | Compact header + one-line telemetry | Subtitle wraps to 3 lines beside `Track as Job →`; telemetry wraps to 2 lines (`250 peers · 3581 files · live slskd` / `Search pick · 100% …`) | minor | `search.html:7-14,39-50` |
| S-13 | Single cyan CTA per drawer (spec §4D) | Disabled `Enqueue Selected (0)` is a full-width `panel-high` bar (`flex-basis:100%`) that reads as an empty field rather than a button | minor | `v2.css:1495`; `_v2_search_result.html:105` |
| S-14 | `TIME · SIZE` fits on one line | 84px column makes every value wrap (`3:23 · 93.5` / `MB`) | minor | `v2.css:1109` |
| S-2 | (as above) | Drawer strip still a separate full-width row | major | `_v2_search_result.html:70-76` |

No horizontal overflow at 390px in results or with a drawer open (measured 0).

---

## 8. Review `/review`

![Review desktop](visual-qa/review-desktop.png)
![Review option picked](visual-qa/review-desktop-option-picked.png)
![Review mobile](visual-qa/review-mobile.png)
![Review mobile picked](visual-qa/review-mobile-option-picked.png)

Stitch reference: `visual-qa/stitch/review-desktop.png`, `visual-qa/stitch/review-mobile.png`.

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| R-1 | Decision-level triage with compact cards (spec §4C; Stitch cards are 342–370px and two fit in 844px with the filters) | Card heights 201 / 328 / 559 / 559px; the 12-card page is 7,988px tall on desktop and 12,699px on mobile. The 559px cards stack three options + an ABSTAIN row + a rationale; the subject line alone runs 3–5 lines at 14px on mobile | major | `v2.css:910-949`; `_v2_review_card.html:31-49` |
| R-2 | Options carry choice text + rendered destination so they can be compared (spec §4C) | Job #3's two options both read `fly away / way out` with the identical path `/data/media/music/Vaundy/fly away - way out`; only the bars differ (40% / 60%) | major | `_v2_review_card.html:90,98` |
| R-3 | No spec text displayed as UI | Page meta reads `no pre-selection` — a design assertion rendered as metadata | nit | `review.html:12` |
| R-4 | Reason states the actual gap (Stitch `Below threshold: 60% < 80%`) | `Below threshold` pill + separate unlabelled `≥ 70% auto` chip | nit | `_v2_review_card.html:19-21` |
| R-5 | Reason wording `Model ABSTAIN` (spec §4C) | `Model unsure` (arguably better as human copy, but diverges from the spec term) | nit | `_v2_review_card.html:6-8` |
| R-6 | Card carries a per-reason accent rail (Stitch: amber left edge) | No accent; the reason lives only in the pill | nit | `v2.css:910-916` |
| R-7 | `Apply & Re-plan` is a primary button that enables on choice (spec §4C) | Logic is correct, but on mobile the disabled state is a full-width `panel-high` block identical to a disabled input, with the hint floating above it | minor | `v2.css:341,1028-1035` |
| R-8 | Meta line wraps cleanly | Wrapped second line begins with a dangling `·` separator (`· $0.0015 · 947 ms`) | nit | `_v2_review_card.html:54-58` |

Verified behaviour (all correct): 12 radios, **0 pre-checked**, all 11 `Apply & Re-plan`
disabled on load (`review-desktop.png`), first radio enables exactly one Apply and swaps the
hint to `Applies the chosen option to the job plan.` (`review-desktop-option-picked.png`).
ABSTAIN is a recessed `div` diagnostic row, never a radio (`abstain-row` count 10, radio count
0) — spec §4C satisfied. Optionless cards (`Romanization`) render `No fixed options — see job
detail` + `Open job #5` with no radios and no Apply. Type filters sum to 12
(`All 12 / Folder rule 2 / Lyrics match 8 / Metadata match 1 / Romanization 1`).

---

## 9. System `/system`

![System desktop](visual-qa/system-desktop.png)
![System scrolled](visual-qa/system-desktop-scrolled.png)
![System mobile](visual-qa/system-mobile.png)

Stitch reference: `visual-qa/stitch/system-desktop.png`, `visual-qa/stitch/system-mobile.png`.

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| Y-1 | Routing rules panel offers **View Raw YAML** (spec §4E); the file is `config/rules.yaml` | Summary reads `View Raw Config (JSON)` at the bottom of the panel and the payload is `tojson` output | minor | `system.html:186-188` |
| Y-2 | Sub-tabs are pill tabs (Stitch) | Underline tabs with a cyan 2px underline | nit | `v2.css:1151-1162`; `system.html:19-22` |
| Y-3 | Routing table exposes the rule, destination template and the threshold that decides auto-accept (Stitch 4 columns) | 2 columns (`Rule`, `Directory template`); the confidence threshold is never shown on this screen although it drives every review card | minor | `system.html:170-184` |
| Y-4 | Runtime cells show status dots and sub-labels (Stitch: `● Connected` / `http://slskd:5030 · 42ms`) | Plain `DRY RUN · move` / `3 ms` / `off` / `5` — the four spec §4E fields are present, nothing more | nit | `system.html:24-45` |
| Y-5 | Budget bar is a visible meter with a cap marker (Stitch) | 6px track (`bar-lg`), fill 3px at `$0.16 / $25.00`; no ticks, no cap marker, no percentage | nit | `v2.css:431`; `system.html:60-62` |
| Y-6 | Panel head stays on one line on mobile | `PROVIDER FALLBACK` wraps to two lines and collides line-for-line with its meta `3 slots · first configured / wins` | minor | `system.html:86-89`; `v2.css:588-600` |
| Y-7 | Provider table keeps its column labels when stacked (Stitch keeps ORDER / PROVIDER / STATUS / COST) | Mobile hides `.table-head` and stacks cells, so `Local slot`, `unset`, `local /v1/systemone` appear as three unlabelled lines | minor | `v2.css:1500-1512` |
| Y-8 | Provider spend is visible (Stitch `COST MTD`) | Column replaced by `Endpoint` + `State`; no per-provider spend | nit | `system.html:91-97` |

Correct per spec §4E: runtime strip fields (write mode + method, slskd latency, debug,
sampling N), `$0.16 of $25.00` + `$24.84 left` + `cap policy: hard stop`, provider fallback
including the local `/v1/systemone` slot (5 columns desktop → stacked mobile), `Export Eval Set
(.jsonl)` with `0` recorded overrides, paths + write allowlist. Layout is clean: the two
`grid-2` panels resolve to equal heights (410px / 410px at 1280; single column at 390).

---

## 10. Event Log `/system/log`

![Event log desktop](visual-qa/event-log-desktop.png)
![Event log collapsed](visual-qa/event-log-desktop-collapsed.png)
![Event log filtered warn](visual-qa/event-log-desktop-filter-warn.png)
![Event log mobile](visual-qa/event-log-mobile.png)

Stitch reference: `visual-qa/stitch/event-log-desktop.png`, `visual-qa/stitch/event-log-mobile.png`.

This is the highest-priority surface. The Stitch render is unambiguous: rows are single-line and
dense, the payload is **hidden**, only the expanded row shows a payload **nested inside the row**,
indented under the event summary, with a `▸`/`▾` chevron in the last column.

### 10.1 Desktop 1280×900

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| L-1 | JSON drawer hidden by default, nested **inside** the row, revealed when the row is clicked (spec §4E; Stitch) | Payload **visible by default** on every row: 211px tall, full table width, `<pre data-json>` is a **sibling of `.log-row`** (parent `.log-item`), toggle label `Hide`, `aria-expanded="true"`. 216 events → **33,303px** page (30px row + 211px payload each) | blocker | `_v2_log_item.html:3-4,13,17`; `v2.css:1260-1272` |
| L-2 | Clicking the row expands/collapses | Row is **not** wired: a dispatched click on `.log-row` leaves the payload visible, while `cursor: pointer` promises otherwise. Only the `Hide`/`Copy` buttons toggle (`pre.hidden = !pre.hidden`), so the first click is always a *collapse* | major | `v2.css:310-313`; `v2.js:385-394` |
| L-3 | Query is bounded (dense table, paged or capped) | `db.list_events(...)` is called with no `limit`; 216 rows render in one page (job detail caps at 200). Collapsing every payload still leaves a 7,056px page | major | `app/web/app.py:298` (cf. `:192`) |
| L-4 | Last column is an expand affordance (Stitch: bare chevron) | Header says `JSON`; the cell holds two bordered text buttons `Hide` and `Copy` | minor | `log.html:72`; `_v2_log_item.html:12-15` |
| L-5 | Level pills carry semantic colour (Stitch: `INFO` cyan, `WARN` amber, `ERROR` rose) | All four chips are neutral grey until active; level colour only appears on row badges | minor | `log.html:25-30`; `v2.css:465-483` |
| L-6 | Counts are stable totals per level | Counts are computed from the already-filtered set: `?level=WARNING` renders `All 7 / Info 0 / Warn 7 / Error 0`; `?level=ERROR&stage=decisions` renders `All 16 / Info 0 / Warn 0 / Error 16` | minor | `log.html:22-29` |
| L-7 | `Live tail` reads as a status pill (Stitch) | Checkbox + label; wiring is correct (`/api/events`, `after-id`, hidden `New events — reload` banner) | nit | `log.html:54-57` |
| L-8 | `Job #` input is a compact text field | `input[type=number]` with native spinners in a 32px control | nit | `log.html:45-46` |

Filters (stage select, job #, text search, `Filter`, `Clear`) all work and sit in one row at
1280. Level pill rendering on rows is correct (`INFO` cyan outline, `WARN` amber, `ERROR`
rose), 20px tall.

### 10.2 Mobile 390×844

| ID | Spec / Stitch expectation | Actual render | Sev | Where |
|---|---|---|---|---|
| L-1 | (as above) | Same: 202px payload per event → **40,747px** page | blocker | `_v2_log_item.html:17` |
| L-9 | Row keeps its stage so the event has context | `.log-stage` and `.log-job` are `display:none`; the row reads `12-16 21:27:19 · INFO · decision · [Hide][Copy]` with no stage | nit | `v2.css:1524-1545` |
| L-10 | Filter row stays legible | Text field collapses to ~100px (placeholder clipped: `event or JSON l…`), `Filter` sits tight against it, `Live tail` + `Clear` share the line | nit | `v2.css:1517-1519`; `log.html:48-58` |

No horizontal overflow at 390px.

---

## 11. Where Stitch and the spec disagree (implementation follows the spec — do not "fix")

| Item | Stitch render | Spec | Implementation |
|---|---|---|---|
| ABSTAIN option | Rendered as a radio row with an amber triangle | §4C: "ABSTAIN never a radio; hidden at 0%, recessed diagnostic row when >0%" | Recessed `div` row with `Unsure — sent to review N% (n/5)` ✓ |
| Review primary action | `Enqueue & Apply` / `Apply & Re-plan` | §4C: `Apply & Re-plan`, disabled until an explicit choice | Matches spec ✓ |
| Dry-run import button | `Simulate Import` | §4B/§3: `Preview Import` (dry-run) / `Import` (live) | `Preview Import` ✓ |
| File drawer selectors | All files pre-checked, no `All`/`None` | §4D: "select All/None … single cyan `Enqueue Selected (N)`" | `All` / `None` + disabled enqueue until selection ✓ |
| `Mark Manual` | Present on Source selection | §4C: `Mark Manual` on Source selection | Present, wired as a stub on this branch ✓ |

Three known-stub surfaces are visible in the UI copy but should be tracked separately from
visual QA: `+ New Job` (`data-stub-form`, `jobs.html:7`), `Track as Job →`
(`search.html:13`), `Mark Manual` (`_v2_review_card.html:133-134`). All display
`This action is not wired on this branch yet.` via the toast.

---

## 12. Coverage

| Route | 1280×900 | 390×844 | Notes |
|---|---|---|---|
| `/` | ✓ + 2 filter states | ✓ | intake, filters, rows, dots, empty bucket |
| `/jobs/3` | ✓ + acquisition collapsed + events tab + decisions expanded | ✓ | needs_review, manual grab |
| `/jobs/1` | ✓ | — | imported, 12-file plan |
| `/search?q=vaundy` | ✓ + drawer + selection | ✓ + drawer | 250 live results |
| `/search` (idle) | ✓ | — | intro state |
| `/search?q=<no hits>` | ✓ | — | `No candidates` empty state |
| `/review` | ✓ + option picked | ✓ + option picked | 12 cards, 1 optionless, 10 ABSTAIN |
| `/system` | ✓ + scrolled | ✓ | all five panels |
| `/system/log` | ✓ + collapsed + `?level=WARNING` | ✓ | 216 events, live tail toggle |

Not covered: keyboard-only traversal, screen-reader announcements, 900–1024px band, hover/focus
visual states beyond default, and the three stub actions (not wired on this branch).

---

## 13. Reproduce

```bash
# live app used for this report
curl -s http://192.168.86.32:8091/ | head

# deterministic alternative (mock mode, seeded DB)
SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099

# stitch references as rendered images
python3 -m http.server 8100 --bind 127.0.0.1     # repo root
# then open /docs/stitch/soulmate-*.html at 1280x900 / 390x844
```

Screenshots in `docs/visual-qa/` were captured with Chrome for Testing at DPR 1 with
`colorScheme: dark`; `visual-qa/stitch/` holds the 12 reference renders at their intended
viewport. `docs/visual-qa/manifest.json` lists the capture order.

Measurements quoted above come from DOM probes at capture time; the live app keeps ingesting
search results and events, so counts (250 peers, 216 events) will differ on a later visit while
the structural findings do not. The PNGs were captured over roughly ten minutes, during which
the event counter grew from 215 to 220 and the live result count moved between 250 and 251 —
a count shown inside a screenshot may therefore differ by a few from the measured value quoted
beside it.
