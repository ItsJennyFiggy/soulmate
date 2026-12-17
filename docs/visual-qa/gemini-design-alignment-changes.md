# Frontend Design Alignment Changes (Stitch QA Pass)

**Repo:** `soulmate` (base commit `1a7e2ba` on `main`)  
**Scope:** Aligning the live UI v2 templates, route handlers, and `v2.css` with the Stitch design renders (`docs/visual-qa/gemini/stitch/*.png`) and the app's anti-slop utilitarian dark-mode goals.  
**Audience:** Main coding agent & reviewers — documents *what* changed, *why*, and which previously documented "deliberate deviations" in `docs/visual-qa/gemini-pass-context.md` §4 were reversed or refined.

---

## 1. Disposition of `gemini-pass-context.md` §4 Deliberate Deviations

Several items previously defended as deliberate deviations conflicted with the app's anti-slop principles (truncation, redundant chrome, visual clutter, or unstyled fallbacks). After review with Jenny, they were resolved as follows:

| Previous Deviation (§4) | Disposition | Reasoning |
| --- | --- | --- |
| **Desktop top-bar refresh icon button** | **Reversed** | Stray icon broke the Stitch telemetry cluster symmetry. Refresh functionality is preserved by making the `slskd` status chip itself a clickable `<button data-status-refresh>` with hover feedback. |
| **Mobile status bar hiding brand wordmark to cram truncated model pill (`openro…`)** | **Reversed** | Truncated telemetry (`openro…`) is noise, while dropping the `Soulmate` wordmark broke brand continuity. Mobile now keeps `[ring] Soulmate` + `[● slskd] [DRY RUN] [$0.00 / $25.00]` cleanly with zero ellipsis. |
| **Search & Event Log extra H1 title bars + subtitles** | **Reversed** | Neither Stitch render has a standalone `Search` or `Event Log` H1 hero. Search now opens directly with the unified search panel; Event Log now shares `.system-head` (`System` + `Config & Budget` / `Event Log` tabs + rules/count meta) with `system.html`. |
| **Job Detail `02 DECISIONS & EVENTS` collapsible wrapper** | **Reversed** | Added an unnecessary accordion chrome layer above the tabs. Replaced with `<section class="panel detail-tabs-panel">` starting directly with the `AI Decisions` / `Events` tab strip. |
| **Review Queue 2px left accent rails + multi-row card bloat** | **Reversed & Refined** | The 2px amber/rose left rails ("nails") clashed with the flat hairline aesthetic, and repeating full destination paths, middle rationale rows, telemetry rows, and `"Choose an option to apply."` filler made cards heavy. Removed the rails and redundant rows while **keeping** the high-value operational details (track durations, audio preview, and differing source track context on `lyrics_match`). |
| **Raw plain-white 404 on missing `/jobs/{job_id}`** | **Reversed** | Returning unstyled `HTMLResponse("not found", status_code=404)` broke the dark-mode shell. Added `not_found.html` rendered in-shell with HTTP `404`. |
| **Kept: Audio preview buttons, track durations, `Track as Job →`, Live tail pill, and `v2.css` accessibility floors** | **Retained** | Real operational value (auditioning tracks during lyrics/file review, promoting ad-hoc searches to jobs, live log polling, and ≥10px/≥11px legibility) without visual bloat. |

---

## 2. Changes by Screen & File

### Shell & Global Navigation
- **`app/web/templates/_v2_statusbar.html`**, **`app/web/static/v2.css`**
  - Replaced the filled cyan `s` badge with the Stitch hollow cyan ring + inner dot (`.brand-mark` + `::after`).
  - Removed `.status-sep` and the standalone desktop refresh `<button class="icon-btn">`.
  - Converted `.status-slskd` into `<button type="button" class="status-chip status-slskd" data-status-refresh>` and wrapped `: mock` / `: ok` in `.status-slskd-detail` so mobile can compact it cleanly to `● slskd`.
  - Styled `.status-item` (budget) and `.pill` / `.pill-model` with `border-radius: var(--radius-sm)` and `background: var(--canvas)` to match the uniform 20px bordered telemetry cluster.
  - Changed `.nav-badge` and mobile `.bottombar-badge` from `999px` pills to `var(--radius-sm)` (4px rounded squares) per Stitch.
  - Mobile (`<900px`): restored `.brand-word` (`display: inline`), hid `.status-slskd-detail` and `.pill-model`, eliminating truncated model text while keeping `--pill-h: 20px`.

### Jobs List
- **`app/web/static/v2.css`**
  - Softened `.row-menu > summary` (`⋯`) to `opacity: 0.35` at rest, rising to `1` on row hover, keyboard focus, or when `[open]` so the action column stays visually quiet without losing discoverability.

### Job Detail
- **`app/web/templates/job.html`**, **`app/web/static/v2.css`**
  - Added leading `←` arrow to the `Jobs` breadcrumb (`← Jobs / #N`).
  - Added `white-space: nowrap; flex: none;` to `.meta-key` so `ORIGIN` never wraps mid-word (`ORI` / `GIN`) on 390px viewports.
  - Moved `<span class="chev">›</span>` to the **left** of `.section-kicker` and changed kickers from `01` / `02` to `1.` / `2.` on `Acquisition` and `Enrich & Import Plan`.
  - Removed duplicate visible `· import_mode: move` from `.mode-lg` while preserving `title="import_mode: {{ rules.import_mode }}"` on `.section-mode` (keeps tooltip context and satisfies `tests/test_ui_v2.py::test_job_detail_is_one_panel_deep`).
  - Updated `Folder rule` `<select>` options to display `{{ option.description or option.id }}` instead of raw rule IDs.
  - Hid `.fp-dst-dir` on desktop as well as mobile (the folder path is already shown in the `Destination` summary cell directly above the per-file table).
  - Rebuilt mobile `.file-plan` (`<900px`) as a 2-line CSS grid per row (Line 1: play button + source + duration; Line 2: `→` + destination filename + `.lrc` badge) instead of a cramped 2-column table that hid `.lrc`.
  - Removed the `02 DECISIONS & EVENTS` `<details class="section">` wrapper, replacing it with `<section class="panel detail-tabs-panel">` starting directly with `.tablist`.
  - Adjusted desktop `.decisions` column widths (`16% / 25% / 11% / 14% / 34%`) so `model · cost · latency` no longer clips latency values.

### Review Queue
- **`app/web/templates/review.html`**, **`app/web/templates/_v2_review_card.html`**, **`app/web/static/v2.css`**
  - Replaced the two-line `.page-head` with a compact single-row `.review-head` (`Review Queue` + `N pending decisions` on the left, `Overrides are recorded for local model evals` right-aligned) and uniform bordered `.review-filters` chips.
  - **Removed the 2px left border rails** (`border-left` and all `.decision-card[data-reason=...]` border-left rules) in favor of clean 1px `var(--hairline)` borders and a tinted `.decision-head` (`background: var(--recessed)`).
  - **Track-first context for `lyrics_match`**: replaced separate `decision-context` + `decision-file` rows with a single `.decision-file-context` strip containing play button + track filename + duration + short folder name + release hints. Non-lyrics cards use a single compact `Source:` line.
  - **Deduplicated option rows**: suppressed repeated `choice.destination` on `lyrics_match` (`{% if not is_lyrics and choice.destination %}`), keeping artist/track/album, track duration, and a 1-line clamped lyrics snippet.
  - **Neutralized non-leading vote bars**: leading option with `pct > 0` uses cyan (`info`), non-leading options use `muted`, and `ABSTAIN` stays `warn` (amber).
  - **Folded rationale + telemetry into the footer**: moved the 1-line clamped rationale and `provider/model · $cost · latency` (+ `cached` badge) into `.decision-foot-meta` inside `.decision-actions` (and `.decision-optionless`), removing two middle rows and the `"Choose an option to apply."` filler text. (`v2.js` guards `[data-choice-hint]` with `if (hint)`, so omitting it is safe.)

### Search
- **`app/web/templates/search.html`**, **`app/web/templates/_v2_search_result.html`**, **`app/web/static/v2.css`**
  - Removed the extra `Search` H1 and subtitle; unified the search input (with leading search icon `.search-lead`), borderless inline toggles (`Prefer Full Album`, `FLAC Only`), inline `.search-telemetry` (`N peers · M files · Xs`), and cyan `.btn-link` `Track as Job →` inside a single `.panel.search-panel`.
  - Stacked `.peer-id` (username + trust) on line 1 and `.peer-pick` (`AI PICK · N%`) on line 2 so usernames like `lossless_jp` never truncate.
  - Moved `<span class="chev">›</span>` to the **left** of `.folder-path` inside `.path-toggle`.
  - Added `data-tone="ok"` on `.quality-main` for verified lossless FLAC (`color: var(--emerald)`).

### System & Event Log
- **`app/web/app.py`**, **`app/web/templates/system.html`**, **`app/web/templates/log.html`**, **`app/web/templates/_v2_log_item.html`**, **`app/web/static/v2.css`**
  - **System (`system.html`)**:
    - Removed duplicate `cap policy: hard stop` from `.budget-meta` (already in the panel header) and set `.budget-line { justify-content: space-between; }`.
    - Removed hardcoded `· ` prefix from `.provider-endpoint` and moved it to desktop CSS (`.provider-endpoint::before`), disabling it on mobile stacked rows so no stray leading dot appears.
    - Promoted `rule.description or rule.id` to primary `.rule-name` in Routing rules with `rule.id` as mono sub-label.
    - Mobile (`<900px`): styled `.system-head .subtabs` as a 50/50 segmented bar and `.runtime-strip` as a 1-column vertical key-value list.
  - **Event Log (`log.html`, `_v2_log_item.html`, `app.py`)**:
    - Passed `rules_file=rules_path.name, rules_version=rules.version` to `log.html`.
    - Replaced the standalone `Event Log` H1 + subtitle + `.subtabs` with `.system-head` matching `system.html`.
    - Consolidated level chips, stage select, job # input, text search, `Filter`, `Live tail`, and conditional `Clear` into a single `.log-toolbar` strip.
    - Normalized `WARNING` badge display text to `WARN`.

### 404 Page
- **`app/web/app.py`**, **`app/web/templates/not_found.html`**
  - Added `status_code: int = 200` parameter to `render()` and updated missing-job handling in `/jobs/{job_id}` to render `not_found.html` with `status_code=404` inside `_v2_base.html`.

---

## 3. Invariants Verified & Next Steps

### Static Checks Completed
- `py_compile` on `app/web/app.py`: **passed**.
- `v2.css` test invariants (matching `tests/test_ui_v2.py`):
  - Palette check: all 14 6-digit hexes strictly within the allowed `PALETTE` set.
  - Type scale floor: minimum `font-size` is `10.0px` (≥ `10px`); all 9 uppercase UI label selectors are `>= 11px` and use `var(--muted)`, never `var(--disabled)`.
  - Status bar pill height: `--pill-h: 20px;` intact with no mobile `18px`/`17px` overrides on `.status-chip` or `.badge-mode`.
  - CSS brace balance: 799 matched pairs.
- Jinja2 block balance (`if`/`endif`, `for`/`endfor`, `block`/`endblock`) across all 10 modified/created templates: **passed**.

### Recommended Local Verification (Main Agent / Developer)
The sandboxed shell cannot execute `.venv/bin/pytest` (stale shebang pointing to `needle/.venv` and symlink outside the repo boundary) and `uv` is not on the sandboxed PATH. Next steps locally:
1. Run `uv run pytest` (especially `tests/test_ui_v2.py`) to confirm all server-rendered HTML assertions and CSS checks pass end-to-end.
2. Re-capture desktop (`1280×800`) and mobile (`390×844`) mock-mode screenshots and spot-check against `docs/visual-qa/gemini/stitch/*.png` — particularly the redesigned Review Queue cards, Search panel, Job Detail tabs/file-plan mobile rows, and 390px status bar.
