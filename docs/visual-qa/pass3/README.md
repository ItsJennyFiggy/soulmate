# Job detail — pass 3 (maintainer complaints, measured against Stitch 42)

**Branch** `feat/job-detail-pass3` (off `origin/main` @ `596e618`)
**Date** 2026-12-16 (UTC-8)
**Reference** `docs/stitch/soulmate-job-detail-42-desktop.html` and
`docs/stitch/soulmate-job-detail-42-mobile-mobile.html` — section 3 of the
desktop export ("Decisions and event log", line ~463) is the sheet for items 1,
2 and 4; its `tailwind.config` block is the sheet for items 3 and 5.
**Spec** `docs/UI-SPEC-v2.md` §1 (palette + type), §2 (status bar 40/38px), §4B.

Every number below comes from `getComputedStyle` in a Chromium page, not from a
screenshot. Raw values, per element and per width, are in
`measurements.json`; shots are in `before/` and `after/`.

---

## 1. "Decisions and events card looks completely different"

It was a different component, not a different shade. The panel was a list of
`<details>` accordions whose summary packed a status badge, the task, the choice,
the confidence and three meta spans into one 36px flex line with no columns and
no header; the tab strip was an underline control. Stitch has a table.

| | Before (measured) | Stitch 42 §3 | After (measured) |
|---|---|---|---|
| Tab strip | 35px, `padding: 0 10px`, `align-items: stretch`, 2px gap | `px-gutter-md py-gutter-xs`, `items-center`, `gap-gutter-sm` | 35px, `padding: 4px 12px`, `align-items: center`, 8px gap |
| Tab pill | 34px, `background: transparent`, no border, `border-bottom: 2px` cyan, text `#38BDF8`, 11.5px/550 | `px-gutter-sm py-1 rounded bg-surface border border-outline text-on-surface` (label-md 12/16/500) | 26px, `background: #0F1115`, `border: 1px #262A34`, text `#E5E7EB`, 12px/500 |
| Tab count | `#6B7280` 10px | part of the label ("AI Decisions (5)") | inherits the tab colour, `.72` opacity |
| Decisions panel | `<details class="decision">` × N, no header row | `<table>`: `<thead>` Decision · Choice · Confidence · Status · Model & Cost | `<table class="decisions">` with the same five columns |
| Header row | none | `border-b border-outline bg-surface-container-high`, `th py-1.5 px-gutter-md`, label-sm 11px uppercase muted | 26.5px tall, `background: #1C2029`, `border-bottom: 1px #262A34`, 11px/500 uppercase `#9CA3AF` |
| Row rhythm | `padding: 4px 2px`, badge-led, columns never line up | `divide-y`, `td py-1.5 px-gutter-md` | `padding: 6px 12px`, `border-bottom: 1px rgba(38,42,52,.7)` |
| Row font sizes | task 12, choice 10.5, confidence 10.5, model/cost/latency 10 | 12 body-sm, mono-xs 10 for the other four columns | 12 / 10 / 10 / 10 / 10 |
| Status badge | 10.5px sans 600, `padding: 0 7px` | `px-1.5 py-0.5 rounded`, mono-xs | 10px mono 500, `padding: 0 6px`, 20px tall |
| Expanded body | nested `div.decision-body` inside the accordion | sibling `<tr>` with `colspan=5`, `border-l-2 border-primary`, `bg-surface` | sibling `<tr class="dc-detail">`, cyan 2px left edge, `#0F1115` fill |
| Event log header | `background: #12151B` (recessed), 10px, 30px | same language as the other headers | `background: #1C2029`, 11px/500 `#9CA3AF`, 26px |

The decisions table is now a real table: header row, one row per decision, the
distribution + rationale + JSON drawer in a full-width `<tr>` under its own row
(`data-decision-row` → `v2.js` toggles `aria-expanded` + `hidden`, keyboard
Enter/Space included). At 390px the header row is dropped and each row becomes
the two-line card the mobile export uses: task · confidence · status on line 1,
choice · cost on line 2.

Kept on purpose, and why:

- the row chevron — Stitch's first row is rendered already expanded, so it has no
  disclosure cue; ours opens, so it keeps one (it rotates on open, as the
  sections do).
- the tab pill is 26px at both widths. The desktop export's `py-1` + label-md
  16px line + 1px border is 26px; the mobile export uses label-sm and lands on
  24px. One component size was preferred over a 2px media query. That is below
  spec §1's 36–44px mobile touch target — the control stays a two-tab segmented
  strip with wide hit areas, but it is a departure worth flagging.
- `Model & Cost` reads `model · $cost · latency` (Stitch: `haiku-3.5 • $0.004 •
  620ms`). The provider moved into the cell's `title`; at 390px the cell shows the
  cost alone, exactly as the mobile export does. Both widths measure 0 clipped
  cells.
- badge fills/borders stay on the shared `.badge` tones so `/review`, `/search`
  and `/system` keep their own badges: only the job table's badge metrics
  (mono 10px, 6px padding, 20px height) are scoped to `.dc-status`.

## 2. "Column headers in the enrich and import plans being the wrong color"

Measured: both were `rgb(107,114,128)` = `#6B7280`, the *disabled* token, at
9.5px. Stitch writes both as `text-on-surface-muted` `#9CA3AF`, label-sm 11px,
uppercase, `letter-spacing: .02em`.

| Element | Before | After |
|---|---|---|
| `.file-plan th` (SOURCE FILE / → DESTINATION FILENAME / TAGS / LYRICS) | `rgb(107,114,128)`, 9.5px/600, `.06em` | `rgb(156,163,175)`, 11px/500, `.02em` |
| `.kv-cell-key` (METADATA MATCH / ROMANIZATION / LYRICS MATCH / DESTINATION) | `rgb(107,114,128)`, 9.5px/600, `.07em` | `rgb(156,163,175)`, 11px/500, `.02em` |
| `.decisions th` (new) | — | `rgb(156,163,175)`, 11px/500 |
| `.meta-key` (CATALOG / YEAR / FORMAT / ORIGIN) | `rgb(107,114,128)`, 9.5px | `rgb(156,163,175)`, 11px |
| `.acq-key`, `.subhead` | `rgb(107,114,128)`, 9.5px / 10px | `rgb(156,163,175)`, 11px |

Heads now measure 26.5px tall instead of 28.4px: `line-height: 14px` is the
label-sm line box, so the header strip is `6 + 6 + 14` like Stitch's `py-1.5`
cells, not the 15.95px the inherited 1.45 body leading produced.

## 3. "Text generally too small"

Every text run on `/jobs/1,2,3,6` was enumerated with its computed size and
weight, then matched to the nearest Stitch token. Anything below the token was
raised; nothing was raised above it.

| Slot | Token | Before | After |
|---|---|---|---|
| `.file-plan th` | label-sm 11 | 9.5px | 11px |
| `.kv-cell-key` | label-sm 11 | 9.5px | 11px |
| `.meta-key` | label-sm 11 | 9.5px | 11px |
| `.acq-key` | label-sm 11 | 9.5px | 11px |
| `.subhead` | label-sm 11 | 10px | 11px |
| `.section-kicker` | mono-sm 11 | 10px | 11px |
| `.section-title` | label-md 12 | 11px | 12px |
| `.tab` | label-md 12 | 11.5px | 12px |
| `.decisions th` | label-sm 11 | — | 11px |
| `.log-time` (390px) | mono-xs 10 | 9.5px | 10px |
| `.log-stage` (390px) | mono-xs 10 | 9.5px | 10px |
| `.pipeline-card-label/-status` (390px) | mono-xs 10 | 9.5px | 10px |
| status bar chips (390px) | mono-xs 10 | 9px | 10px |

Already at or above token, left alone: `.kv-cell-val` 12 (body-sm), `.kv-cell-sub`
10, `.file-plan td` 11, `.decision-choice` 10.5 → now 10 mono, `.log-event` 11.5,
`.section-hint` 10.5, `.dist-pct` 10, `.badge` 10.5. The final census has no
job-detail run below its token at either width: everything under 11px is a
`mono-xs` slot (10px) and everything else is 11px or more. Two runs stay at 10.5px
by choice — the section hints and the shell's sidebar footer — because neither is
below its Stitch token and the footer belongs to every route, not this one.

## 4. "Title of the cards not matching in brightness"

| Element | Before | After | Stitch |
|---|---|---|---|
| `.section-title` ("ENRICH & IMPORT PLAN", "DECISIONS & EVENTS") | `rgb(156,163,175)` `#9CA3AF` — the *muted* token | `rgb(229,231,235)` `#E5E7EB` | `text-on-surface` #E5E7EB |
| `.section-kicker` ("01", "02") | `#6B7280` disabled | `#9CA3AF` muted | — |
| `.section-hint`, `.chev` | `#6B7280` disabled | `#9CA3AF` muted | `text-on-surface-muted` |
| `.page-title` | `rgb(229,231,235)` 18px/650 | unchanged | `text-on-surface` 18px (headline-md) |

The page title was already correct — 18px `#E5E7EB` at 1280, 16px at 390 — so the
brightness gap the maintainer saw was entirely the section titles, which were the
only "title" in the page wearing the muted token. Stitch's palette has no
`#6B7280` text at all; the job route no longer uses it for labels.

## 5. "Container for slskd and mode status not matching in height"

The bar itself was already spec-correct (40px desktop, 38px mobile) — the four
things inside it were not.

| | Spec / Stitch | Before 1280 | After 1280 | Before 390 | After 390 |
|---|---|---|---|---|---|
| `.statusbar` | 40 / 38 | 40 | 40 | 38 | 38 |
| `.status-chip` (slskd) | 20 | 20 | 20 | **18** | 20 |
| `.badge-mode` (DRY RUN / LIVE) | 20 | **18** | 20 | **17** | 20 |
| `.status-item.budget` | 20 | **15.9** | 20 | **13.8** | 20 |
| `.pill-model` | 20 | 20 | 20 | **18** | 20 |

Before, four pills had four heights (20 / 18 / 15.9 / 20 on desktop, 18 / 17 /
13.8 / 18 at 390). They now share one `--pill-h: 20px` — Stitch's pill maths is
`mono-xs` 14px line + `py-0.5` 4px + 1px border, and the desktop export's DRY
RUN badge is only shorter because it is the one pill with no border, which reads
as a 2px step in a row of four. The bar keeps 40/38 as the spec says.

Mobile needed one concession to keep that height: `.pill-model` max-width drops
from 76px to 64px so the 20px cluster still ends inside the 10px gutter at 390px
(cluster right edge 380 = content-box right edge, `scrollWidth` 390).

The status bar is shared, so it is also measured on the live host — the deployed
build with this branch's stylesheet substituted (`page.route` on
`**/static/v2.css*`):

| Live `/jobs/{1,3}` | Deployed | + this CSS |
|---|---|---|
| 1280 bar / chip / mode / budget / model | 40 / 20 / 20 / **15.9** / 20 | 40 / 20 / 20 / 20 / 20 |
| 390 bar / chip / mode / budget / model | 38 / **18** / **17** / **13.8** / **18** | 38 / 20 / 20 / 20 / 20 |

## 6. Flatten rule and overflow (unchanged)

The pass-2 flatten rule still holds — insertions were counted on every state:

> Inside every `.section-body`, no layout container may have computed
> `border-width > 0` **and** `border-radius > 0` **and** a non-transparent
> background. Controls and content (`input`, `select`, `button`, `pre`, `.btn`,
> `.badge`, `.play-btn`, `.json`) are excluded.

| State | Layout boxes | Containers scanned | `scrollWidth` / viewport |
|---|---|---|---|
| `/jobs/1` 1280×900 | 0 | 26 | 1280 / 1280 |
| `/jobs/2` 1280×900 | 0 | 24 | 1280 / 1280 |
| `/jobs/3` 1280×900 | 0 | 65 | 1280 / 1280 |
| `/jobs/6` 1280×900 | 0 | 29 | 1280 / 1280 |
| `/jobs/1` 390×844 | 0 | 26 | 390 / 390 |
| `/jobs/2` 390×844 | 0 | 24 | 390 / 390 |
| `/jobs/3` 390×844 | 0 | 65 | 390 / 390 |
| `/jobs/6` 390×844 | 0 | 29 | 390 / 390 |

`job3` scans 65 containers where pass 2 scanned 33 because the five decision
rows now carry a header row and a sibling detail row each. The new
`tr.dc-detail` paints a fill and a left edge but no radius, and a `<td>` is not a
layout container under the rule.

## 7. Behaviours still correct

Checked on the mock at both widths: sections collapse/expand, the AI Decisions /
Event Log tabs switch both ways, a decision row opens with click, Enter and Space
and closes again, the routing form still posts to `/jobs/{id}/force_rule` with
submit disabled until a rule is picked, `data-query-plan` still parses, and the
decision JSON drawer still pretty-prints.

## 8. Files

- `app/web/templates/job.html` — decisions panel is a `<table class="decisions">`
  with a header row and `tr.dc-row` + `tr.dc-detail` per decision; the model cell
  carries a mobile-only `.dc-cost` span.
- `app/web/static/v2.css` — `--pill-h`; the four telemetry pills; tab pills;
  `.decisions`/`.dc-*`; label colour+size on `.file-plan th`, `.kv-cell-key`,
  `.meta-key`, `.acq-key`, `.subhead`; `.section-title` to `--text`; the 390px
  decision-row grid and the mobile type bumps.
- `app/web/static/v2.js` — `[data-decision-row]` expand/collapse.
- `tests/test_ui_v2.py` — `test_job_detail_decisions_are_a_table`,
  `test_statusbar_shares_one_pill_height`, `test_job_detail_labels_use_the_muted_token`.
- `tests/test_web.py` — the release-disambiguation test reads the new
  `dc-choice` cell.

`uv run --extra dev python -m pytest -q` → **125 passed** (122 on the base of
this branch).

## 9. Reproduce

```bash
# before: the branch base, on its own port
git worktree add /tmp/sm-before ba4e8fe
(cd /tmp/sm-before && SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8098)

# after
SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099

uv run --with playwright python - <<'PY'
import asyncio
from playwright.async_api import async_playwright

JS = """() => {
  const px = (v) => parseFloat(v) || 0;
  const g = (s) => {
    const el = document.querySelector(s);
    if (!el) return null;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return {h: +r.height.toFixed(1), fs: cs.fontSize, color: cs.color,
            bg: cs.backgroundColor, bdb: cs.borderBottomWidth, tt: cs.textTransform};
  };
  const out = {};
  for (const s of ['.statusbar', '.status-chip', '.badge-mode', '.status-item.budget',
                   '.pill-model', '.tablist', '.tab', '.decisions th', '.dc-row',
                   '.dc-choice', '.dc-status .badge', '.kv-cell-key', '.file-plan th',
                   '.section-title', '.page-title', '.table-head', '.log-time'])
    out[s] = g(s);
  const CONTROLS = 'input, select, textarea, button, pre, .btn, .badge, .play-btn, .json';
  const isLayout = (el, root) =>
    ['DIV', 'SECTION', 'TABLE'].includes(el.tagName) || el.parentElement === root;
  let scanned = 0; const offenders = [];
  document.querySelectorAll('.section-body').forEach((root) => {
    root.querySelectorAll('*').forEach((el) => {
      if (el.matches(CONTROLS) || !isLayout(el, root)) return;
      scanned += 1;
      const cs = getComputedStyle(el);
      const bw = Math.max(px(cs.borderTopWidth), px(cs.borderRightWidth),
                          px(cs.borderBottomWidth), px(cs.borderLeftWidth));
      const rad = Math.max(px(cs.borderTopLeftRadius), px(cs.borderTopRightRadius),
                           px(cs.borderBottomLeftRadius), px(cs.borderBottomRightRadius));
      const bg = cs.backgroundColor;
      const painted = bg !== 'transparent' && !/rgba\\([^)]*,\\s*0\\)$/.test(bg);
      if (bw > 0 && rad > 0 && painted) offenders.push(String(el.className || el.tagName));
    });
  });
  return {styles: out, scanned, offenders,
          overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
          scrollWidth: document.documentElement.scrollWidth, viewport: window.innerWidth};
}"""

async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        for width, height in ((1280, 900), (390, 844)):
            page = await browser.new_page(viewport={"width": width, "height": height})
            for job in (1, 2, 3, 6):
                for port in (8098, 8099):
                    await page.goto(f"http://127.0.0.1:{port}/jobs/{job}", wait_until="load")
                    await page.wait_for_timeout(450)
                    await page.evaluate(
                        "() => document.querySelectorAll('details.section').forEach(d => d.open = true)")
                    await page.wait_for_timeout(200)
                    r = await page.evaluate(JS)
                    print(width, job, port, "boxes", len(r["offenders"]),
                          "scanned", r["scanned"], "overflow", r["overflow"])
            await page.close()
        await browser.close()

asyncio.run(main())
PY
```

The live column in §5 is the same probe with
`page.route("**/static/v2.css*", …)` fulfilling the request with this branch's
`v2.css`.

## 10. Shots

`before/` is the branch base (`ba4e8fe`, port 8098), `after/` is this branch
(port 8099), both at 1280×900 and 390×844 on `/jobs/{1,2,3}`:

- `job-N-{desktop,mobile}.png` — default state.
- `job-N-{desktop,mobile}-all-open.png` — every section expanded.
- `job-N-{desktop,mobile}-events.png` — the Event Log tab.
- `job-N-{desktop,mobile}-decision-open.png` — after only: first decision row
  expanded.

Full-page captures are taken from scroll 0 with the 390px bottom bar un-fixed
(`position: static` on `.bottombar`): a full-page shot otherwise bakes the
fixed bottom bar and the sticky status bar in at whatever scroll offset the last
interaction left the page at, painting them over the content below.
