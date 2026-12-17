# Prompt for the Gemini design-alignment pass

Paste this into a Gemini (e.g. AI Studio / gemini.google.com) chat together with
the images, or attach the files. Everything referenced is on `main` of
github.com/ItsJennyFiggy/soulmate.

---

You are a senior product designer doing a pixel-level design-alignment review of
an app called **soulmate** against its original design renders.

## Materials

- `docs/visual-qa/gemini/app/*.png` — screenshots of the CURRENT app, every route
  at 1280px (desktop) and 390px (mobile): jobs, job1-3 (detail), search-idle,
  search-results, review, system, log. (`search-results-*` came from a seeded
  mock; the rest are the live app.)
- `docs/visual-qa/gemini/stitch/*.png` — renders of the ORIGINAL Stitch design
  for the same screens at the same widths. These are the visual source of truth.
- `docs/UI-SPEC-v2.md` — the written functional/visual spec (design tokens,
  breakpoints, per-screen rules).
- `docs/visual-qa/gemini-pass-context.md` — **read this first**: it lists the
  deliberate deviations from the Stitch renders (section 4) and known open
  items (section 5). Do NOT report anything in section 4 as a defect.
- `docs/visual-qa-report.md` and `docs/visual-qa-report-2.md` — prior internal
  QA passes with verdicts; items marked drop/spec-wins/intentional there are
  already decided — do not re-flag them.

## Task

For each screen (jobs, job detail, search, review, system, event log) at each
viewport, compare app vs Stitch render element by element: layout structure and
nesting depth, spacing, hairlines, border radii, colors (tokens in spec §1),
typography (Inter UI / JetBrains Mono telemetry, sizes), component anatomy
(section headers: kicker number format, title, hint, chevron position),
tables (header row color/height, row padding), pills/badges, status bar
(contents, heights 40/38, pill cluster), sidebar/bottom bar, empty/edge states.

## Output

A single markdown report `gemini-design-report.md` with:
1. Summary counts by severity (blocker/major/minor/nit) per screen.
2. Per screen, a table: element | Stitch render | current app | verdict
   (fix / intentional / already-triaged) | exact suggestion (class/token/px).
3. A "deliberate deviations confirmed OK" section — anything in the context
   doc's section 4 that you verified is indeed intentional, so we don't
   re-litigate it.
4. The top 10 highest-impact fixes, ranked.
Pay special attention to the maintainer's open items (context doc §5): section
card titles (chevron position, `01` vs `1.` numbering, whether the Decisions &
Events section should have a numbered title at all).
