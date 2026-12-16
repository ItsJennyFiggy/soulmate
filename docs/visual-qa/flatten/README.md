# Job detail — flatten to one panel (before/after)

**Branch** `feat/job-detail-flatten` (off `origin/main` @ `e5aecbc`)
**Date** 2026-12-16 (UTC-8)
**Reference** `docs/stitch/soulmate-job-detail-42-desktop.html` and
`docs/stitch/soulmate-job-detail-42-mobile-mobile.html`

The job-detail page was cards-within-cards: the plan strip rendered as a bordered
recessed card, the routing override as another bordered box, the file plan as a
third. Stitch has one section panel per section and nothing else — hairlines only.

The rule this branch enforces mechanically, in every section body and in the page
header:

> no descendant element may have computed `border-width > 0` **and**
> `border-radius > 0` **and** a non-transparent background.

The section panel is not its own descendant, so it stays.

## 1. Structure

| Element | Before | After |
|---|---|---|
| Page header | breadcrumb / title+actions / meta as separate blocks, then a bordered pipeline panel | one `header.detail-head` column closed by a single `border-bottom`: breadcrumb → title + state pill + actions → labelled meta → pipeline line |
| 4-column KV strip (`.kv-grid`) | `border: 1px` + `radius` + `background: var(--recessed)` | `grid-cols-4` with `divide-x` hairlines and one `border-bottom`; no border box, no radius, no fill |
| Routing override (`.override-bar`) | `margin`, `border: 1px`, `radius`, recessed fill, stacked labels | full-width tinted row (`--panel-high`) with inline labels, closed by `border-bottom`; no radius, no border box |
| File plan | `<div class="file-plan">` bordered rounded grid, two columns, recessed header | `<table class="file-plan">` (`table-fixed`, `border-collapse`) with `<thead>` (Source file · → · Destination filename · Tags · Lyrics), `<tbody>` rows separated by hairlines, footer row for the truncation note |
| Mode line | `.mode-line` block at the top of the body | in the section summary's right side (`.section-mode`), long form on desktop, short form at 390px; the body starts with the KV strip |
| Acquisition body | `.kv` rows plus a `.kv-row` block | padded flex column (`.acq-body`) whose rows are separated by `border-top` hairlines; prompt, planned queries (chips), source selection, download progress |
| Query chips (`.variant`) | border + radius + recessed fill | border + radius, no fill — a chip, not a box |
| Decisions & Events | `tablist` on a recessed strip, events log as a bordered `.table` panel inside the section | `tablist` on `--panel-high` with a `border-bottom`, tabpanels flat: decision rows keep hairlines, the job event log drops its panel box at both widths |
| Controls inside a section | bordered, filled | shape kept (radius, tint, icon), painted border or fill dropped: badges, the primary CTA, the danger CTA, the delete popover, play buttons, inputs/selects in the override row, JSON `<pre>` and its copy button |

Not touched, on purpose: review cards, the search result drawer, System panels,
the jobs list rows, and every other route's markup — the shared controls are
scoped with `body[data-page="job"]`, which only the job-detail route sets.

## 2. Probe results

`page.evaluate` walks every descendant of `.section-body` and `header.detail-head`
and counts matches for the rule above.

Mock preview (`SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099`),
before → after:

| State | Before | After | Elements scanned |
|---|---|---|---|
| `/jobs/1` 1280×900 | 18 | **0** | 212 |
| `/jobs/3` 1280×900 | 23 | **0** | 233 |
| `/jobs/6` 1280×900 | 16 | **0** | 166 |
| `/jobs/10` 1280×900 | 33 | **0** | 429 |
| `/jobs/1` 390×844 | 20 | **0** | 212 |
| `/jobs/3` 390×844 | 24 | **0** | 233 |
| `/jobs/6` 390×844 | 16 | **0** | 166 |
| `/jobs/10` 390×844 | 40 | **0** | 429 |

Live host `http://192.168.86.32:8091` (jobs 1–5): the host serves the deployed
build, so the full structural fix cannot be measured there until this branch is
deployed. Two numbers are recorded instead — the deployed page as it stands, and
the same live markup and data with this branch's `v2.css` served in its place
(CSS half only, no template change):

| State | Deployed | Deployed + this CSS |
|---|---|---|
| job 1, desktop / mobile | 244 / 341 | **0 / 0** |
| job 2, desktop / mobile | 47 / 61 | **0 / 0** |
| job 3, desktop / mobile | 108 / 146 | **0 / 0** |
| job 4, desktop / mobile | 67 / 90 | **0 / 0** |
| job 5, desktop / mobile | 91 / 120 | **0 / 0** |

Job 1 alone is 3020 elements inside the section bodies; the CSS substitution
clears every one of them without touching the markup, which is what the rule is
supposed to mean.

## 3. Overflow

`document.documentElement.scrollWidth` on every measured state is 0 over the
viewport: 1280/1280 at desktop and 390/390 at 390×844, on the mock and on the
live host. The five-column file table becomes two columns at 390px (source,
destination basename) — the folder is already in the DESTINATION cell above it —
and the hidden columns lose their `col` widths, otherwise `table-fixed` keeps
reserving them and the destination squeezes to one character per line.

## 4. Interactions still work

Checked on the mock at both widths: sections collapse and expand (the body
reports `checkVisibility() === false` when closed), the Acquisition section is
still collapsed by default at 390px and open at desktop, the AI Decisions /
Event Log tabs switch panels both ways, the routing form still posts to
`/jobs/{id}/force_rule` with its submit disabled until a rule is chosen, and the
play buttons still render on jobs that carry a preview.

## 5. Files

- `app/web/templates/job.html` — header, acquisition, enrich and decisions
  markup; the file plan is now a table.
- `app/web/static/v2.css` — the job-detail rules above plus the scoped control
  block and the 390px column rules.
- `tests/test_ui_v2.py` — `test_job_detail_is_one_panel_deep` pins the markup
  half of the rule (table + thead, mode line in the summary, body starts with
  the strip); `test_job_detail_query_plan_attribute_is_valid_json` covers the
  `data-query-plan` attribute, which used to truncate at the first `"` and left
  the query chips permanently empty.

`uv run python -m pytest -q` → **122 passed** (120 before this branch).

## 6. Reproduce

```bash
SOULMATE_MOCK=1 uv run python scripts/preview_ui.py --port 8099

uv run --with playwright python - <<'PY'
import asyncio
from playwright.async_api import async_playwright

RULE = """() => {
  const px = (v) => parseFloat(v) || 0;
  const roots = [...document.querySelectorAll('.section-body')];
  const head = document.querySelector('header.detail-head');
  if (head) roots.push(head);
  let scanned = 0;
  const offenders = [];
  roots.forEach((root) => root.querySelectorAll('*').forEach((el) => {
    scanned += 1;
    const cs = getComputedStyle(el);
    const bw = Math.max(px(cs.borderTopWidth), px(cs.borderRightWidth),
                        px(cs.borderBottomWidth), px(cs.borderLeftWidth));
    const radius = Math.max(px(cs.borderTopLeftRadius), px(cs.borderTopRightRadius),
                           px(cs.borderBottomLeftRadius), px(cs.borderBottomRightRadius));
    const bg = cs.backgroundColor;
    const painted = bg !== 'transparent' && !/rgba\\([^)]*,\\s*0\\)$/.test(bg);
    if (bw > 0 && radius > 0 && painted) offenders.push({ cls: String(el.className), bw, radius, bg });
  }));
  const doc = document.documentElement;
  return { scanned, offenders, overflow: doc.scrollWidth > window.innerWidth + 1 };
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
                print(width, job, res["scanned"], len(res["offenders"]), res["overflow"])
            await page.close()
        await browser.close()

asyncio.run(main())
PY
```

Expected: `0` offenders and `False` overflow on every line. `before/mock` was
captured at `e5aecbc` with the same probe, and reported the counts in §2's first
table. The left column of the live table in §2 came from the same page with no
interception; the right column used Playwright's `page.route("**/static/v2.css*")`
to fulfil the request with this branch's stylesheet.

## 7. Shots

- `before/mock/job-{1,3,6,10}-{desktop,mobile}.png` — mock preview before this branch.
- `after/mock/job-{1,3,6,10}-{desktop,mobile}.png` — the same states after it.
- `before/live/job-{1,3,5}-{desktop,mobile}.png` — the deployed live page, which
  still renders the nested boxes (244 matches on job 1 alone).
