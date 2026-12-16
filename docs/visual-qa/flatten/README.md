# Job detail — flatten to one panel (before/after)

**Branch** `feat/job-detail-flatten` (off `origin/main` @ `e5aecbc`)
**Date** 2026-12-16 (UTC-8)
**Reference** `docs/stitch/soulmate-job-detail-42-desktop.html` and
`docs/stitch/soulmate-job-detail-42-mobile-mobile.html`

The job-detail page was cards-within-cards: the plan strip rendered as a bordered
recessed card, the routing override as another bordered box, the file plan as a
third. Stitch has one section panel per section and nothing else — hairlines only.

## 1. The rule

> Inside every `.section-body`, no **layout container** may have computed
> `border-width > 0` **and** `border-radius > 0` **and** a non-transparent
> background.

Layout containers are `div` / `section` / `table` elements, plus anything that is
a direct child of `.section-body`. Content and controls are never counted and are
left alone: `input`, `select`, `textarea`, `button`, `pre`, `.btn`, `.badge`,
`.play-btn`, `.json`. The section panel is not its own descendant, so it stays.
`header.detail-head` is scanned with the same filter and reported separately.

Baseline on the live app (`http://192.168.86.32:8091/jobs/3`, 1280×900, deployed
`e5aecbc`) — the whole-match list, split by what the rule now targets:

| Match | Kind | Action |
|---|---|---|
| `.kv-grid` | layout box | flattened to a divided strip |
| `.override-bar` | layout box | flattened to a tinted hairline row |
| `div.table.log-table` (job events) | layout box | flattened to a plain table |
| `div.log-item` at 390px | layout box | flattened to hairline rows |
| `.badge`, `.select`, `input.mono`, `.play-btn` | controls | unchanged |
| `.json.mono`, `.btn.btn-sm` | content | unchanged |

`.file-plan` was checked too: the old grid had a border and a radius but no fill,
so it never matched the rule — it is now a table because Stitch has one, not
because the probe asked for it.

## 2. Structure

| Element | Before | After |
|---|---|---|
| Page header | breadcrumb / title+actions / meta as separate blocks, then a bordered pipeline panel | one `header.detail-head` column closed by a single `border-bottom`: breadcrumb → title + state pill + actions → labelled meta → pipeline line |
| 4-column KV strip (`.kv-grid`) | `border: 1px` + `radius` + `background: var(--recessed)` | `grid-cols-4` with `divide-x` hairlines and one `border-bottom`; no border box, no radius, no fill; stacks with `border-top` hairlines at 390px |
| Routing override (`.override-bar`) | `margin`, `border: 1px`, `radius`, recessed fill, stacked labels | full-width tinted row (`--panel-high`) with inline labels, closed by `border-bottom`; no radius, no border box |
| File plan | `<div class="file-plan">` bordered rounded grid, two columns, recessed header | `<table class="file-plan">` (`table-fixed`, `border-collapse`) with `<thead>` (Source file · → · Destination filename · Tags · Lyrics), `<tbody>` rows separated by hairlines, footer row for the truncation note |
| Mode line | `.mode-line` block at the top of the body | in the section summary's right side (`.section-mode`), long form on desktop, short form at 390px; the body starts with the KV strip |
| Acquisition body | `.kv` rows plus a `.kv-row` block | padded flex column (`.acq-body`) whose rows are separated by `border-top` hairlines; prompt, planned queries, source selection, download progress |
| Decisions & Events | `tablist` on a recessed strip, events log as a bordered `.table` panel inside the section | `tablist` on `--panel-high` with a `border-bottom`; the job event log drops its panel box at both widths and the 390px `log-item` cards become hairline rows |
| Delete confirm | bordered popover | borderless floating menu (shadow + raised fill) so the header has no box either |

Untouched, on purpose: badges, buttons, the primary CTA, play buttons, the
override inputs and the JSON drawers all keep their own borders, fills and
radiuses. So do review cards, the search result drawer, System panels and the
jobs list rows — the container rules are scoped with `body[data-page="job"]`,
which only the job-detail route sets.

## 3. Probe results

Mock preview, baseline worktree at `e5aecbc` (`:8098`) → this branch (`:8099`),
counting only layout containers:

| State | Before | After | Containers scanned |
|---|---|---|---|
| `/jobs/1` 1280×900 | 3 | **0** | 26 |
| `/jobs/3` 1280×900 | 3 | **0** | 33 |
| `/jobs/6` 1280×900 | 3 | **0** | 29 |
| `/jobs/10` 1280×900 | 3 | **0** | 55 |
| `/jobs/1` 390×844 | 5 | **0** | 26 |
| `/jobs/3` 390×844 | 4 | **0** | 33 |
| `/jobs/6` 390×844 | 3 | **0** | 29 |
| `/jobs/10` 390×844 | 10 | **0** | 55 |

Before, per section: Enrich & Import Plan 2 (`.kv-grid`, `.override-bar`),
Decisions & Events 1 desktop (`div.table.log-table.job-events`) or 2–9 mobile
(`div.log-item`, one per event row). Header: 1 (the closed delete-confirm
popover), 0 after.

Live host, jobs 1–5. The host serves the deployed build, so the full structural
fix cannot be measured there until this branch deploys. Two numbers are recorded:
the deployed page as it stands, and the same live markup and data with this
branch's `v2.css` served in its place (CSS half only, no template change):

| State | Deployed | Deployed + this CSS |
|---|---|---|
| job 1, desktop / mobile | 3 / 100 | **0 / 0** |
| job 2, desktop / mobile | 3 / 17 | **0 / 0** |
| job 3, desktop / mobile | 3 / 41 | **0 / 0** |
| job 4, desktop / mobile | 3 / 26 | **0 / 0** |
| job 5, desktop / mobile | 3 / 32 | **0 / 0** |

Job 1 is 403 containers inside its section bodies; the mobile counts are the
event-log rows, which the deployed stylesheet renders as per-row cards.

## 4. Overflow

`document.documentElement.scrollWidth` equals the viewport on every measured
state — 1280/1280 desktop, 390/390 at 390×844, on the branch and on the live host
with the substituted stylesheet. The five-column file table becomes two columns
at 390px (source, destination basename — the folder is in the DESTINATION cell
above it) and the hidden columns lose their `col` widths, otherwise
`table-fixed` keeps reserving them and the destination squeezes to one character
per line.

## 5. Interactions still work

Checked on the mock at both widths: sections collapse and expand (the body
reports `checkVisibility() === false` when closed), Acquisition is collapsed by
default at 390px and open on desktop, the AI Decisions / Event Log tabs switch
panels both ways, the routing form still posts to `/jobs/{id}/force_rule` with
its submit disabled until a rule is chosen, and play buttons still render on jobs
that carry a preview (12 of them on live job 1).

## 6. Files

- `app/web/templates/job.html` — header, acquisition, enrich and decisions
  markup; the file plan is now a table.
- `app/web/static/v2.css` — the job-detail rules above plus the 390px column
  rules; the container flattening is scoped to the job route.
- `tests/test_ui_v2.py` — `test_job_detail_is_one_panel_deep` pins the markup
  half of the rule (table + thead + header labels, mode line in the summary, body
  starts with the strip); `test_job_detail_query_plan_attribute_is_valid_json`
  covers the `data-query-plan` attribute, which used to truncate at the first `"`
  and left the query chips permanently empty.

`uv run python -m pytest -q` → **122 passed** (120 before this branch).

## 7. Reproduce

```bash
# baseline: the commit this branch starts from, on its own port
git worktree add /tmp/sm-before e5aecbc
(cd /tmp/sm-before && SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8098 --data-dir /tmp/sm-before-data)

# this branch
SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099

uv run --with playwright python - <<'PY'
import asyncio
from playwright.async_api import async_playwright

RULE = """() => {
  const px = (v) => parseFloat(v) || 0;
  const CONTROLS = 'input, select, textarea, button, pre, .btn, .badge, .play-btn, .json';
  const isLayout = (el, root) =>
    ['DIV', 'SECTION', 'TABLE'].includes(el.tagName) || el.parentElement === root;
  let scanned = 0;
  const offenders = [];
  document.querySelectorAll('.section-body').forEach((root) => {
    root.querySelectorAll('*').forEach((el) => {
      if (el.matches(CONTROLS) || !isLayout(el, root)) return;
      scanned += 1;
      const cs = getComputedStyle(el);
      const bw = Math.max(px(cs.borderTopWidth), px(cs.borderRightWidth),
                          px(cs.borderBottomWidth), px(cs.borderLeftWidth));
      const radius = Math.max(px(cs.borderTopLeftRadius), px(cs.borderTopRightRadius),
                             px(cs.borderBottomLeftRadius), px(cs.borderBottomRightRadius));
      const bg = cs.backgroundColor;
      const painted = bg !== 'transparent' && !/rgba\\([^)]*,\\s*0\\)$/.test(bg);
      if (bw > 0 && radius > 0 && painted) offenders.push(String(el.className || el.tagName));
    });
  });
  return { scanned, offenders, overflow: document.documentElement.scrollWidth > window.innerWidth + 1 };
}"""

async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        for width, height in ((1280, 900), (390, 844)):
            page = await browser.new_page(viewport={"width": width, "height": height})
            for job in (1, 3, 6, 10):
                await page.goto(f"http://127.0.0.1:8099/jobs/{job}", wait_until="load")
                await page.wait_for_timeout(600)
                res = await page.evaluate(RULE)
                print(width, job, res["scanned"], len(res["offenders"]), res["overflow"], res["offenders"])
            await page.close()
        await browser.close()

asyncio.run(main())
PY
```

Expected: `0` offenders and `False` overflow on every line. Point the same probe
at `:8098` for the before column (3 boxes per state on desktop, 3–10 at 390px).
The right-hand column of the live table used Playwright's
`page.route("**/static/v2.css*")` to fulfil the stylesheet request with this
branch's `v2.css`.

## 8. Shots

- `before/mock/job-{1,3,6,10}-{desktop,mobile}.png` — baseline worktree at `e5aecbc`.
- `after/mock/job-{1,3,6,10}-{desktop,mobile}.png` — this branch, same states.
- `before/live/job-{1,3,5}-{desktop,mobile}.png` — the deployed live page, which
  still renders the nested boxes.
