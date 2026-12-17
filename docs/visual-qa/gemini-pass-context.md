# Context for the Gemini design-alignment pass

Purpose: give an external reviewer (Gemini) the full picture before it compares
app screenshots against the Stitch renders. Sections 1-3 are the comparison inputs;
section 4 is the list of **deliberate deviations** — do not report these as bugs.

## 1. Inputs

- App screenshots: `docs/visual-qa/gemini/app/*.png` — every route at 1280x900
  (desktop) and 390x844 (mobile), captured from the live app by
  `scripts/shoot_screens.py`.
- Stitch design renders (source of truth for look): `docs/stitch/*.html`
  rendered to `docs/visual-qa/gemini/stitch/*.png` by the same script
  (desktop + mobile for jobs, job detail, search, review, system, event log).
- Written spec: `docs/UI-SPEC-v2.md` (tokens, breakpoints, per-screen rules).
- Prior QA reports (what was already found/fixed): `docs/visual-qa-report.md`,
  `docs/visual-qa-report-2.md`, and evidence under `docs/visual-qa/`.

## 2. What the app is

Soulmate: single-user Soulseek music organizer. Pipeline per release "job":
Acquire (NL prompt -> query variants -> slskd search -> pick source -> download)
-> Enrich (MusicBrainz metadata, Hepburn romanization, LRCLib lyrics)
-> Import plan (routing rules -> destination in the NAS library, dry-run by
default). LLM makes fixed-choice "decisions" with sampled confidence; low
confidence / ABSTAIN goes to the Review queue where a human can override
(overrides replay on re-plan). 4-tab UI: Jobs `/`, Search `/search`,
Review `/review` (badge = pending decisions), System `/system` + `/system/log`.

## 3. Screens and what each shows

- `/` Jobs: intake bar (+ New Job, Scan Complete Dir), state filter chips,
  one row per release bundle with pipeline dots (Acq/Enr/Imp), state pill,
  row menu (delete), chevron to detail.
- `/jobs/{id}`: header (title, meta, Re-plan / Preview Import / Delete),
  pipeline strip, collapsible sections: Acquisition (want jobs only),
  Enrich & Import Plan (KV strip, routing override, file diff table),
  Decisions & Events (tabs: AI Decisions table, Event Log).
- `/search`: query box + toggles, telemetry line, ranked result table with
  per-row expandable file drawer, Download / Enqueue Selected, Track as Job.
- `/review`: decision cards with options (radios, vote bars, rendered
  destination), ABSTAIN as non-selectable diagnostic, Apply & Re-plan.
- `/system`: runtime strip, LLM budget & providers, paths & allowlist,
  routing rules (read-only); `/system/log`: filterable event log, JSON
  payloads hidden until row click.

## 4. Deliberate deviations from the Stitch renders (do NOT flag)

1. **Unified Jobs model**: a want and its downloaded item are one row (design
   agent's Option B, agreed). Stitch shows separate Wants/Inbox concepts.
2. **ABSTAIN is never a radio button** — hidden at 0% votes, recessed
   diagnostic row when >0% (spec §4C; Stitch shows a radio). Spec wins.
3. **Dry-run badge wording**: `DRY RUN` / `LIVE`; import button is
   `Preview Import` in dry-run (spec) vs Stitch's `Simulate Import`.
4. **Status bar is full window width** (Stitch header is also full-bleed above
   the sidebar+content row) and carries 4 telemetry pills: slskd, mode,
   budget, model — at all widths incl. 390px (spec §2).
5. **Refresh icon** in the status bar (re-polls /api/status) — not in Stitch,
   intentionally kept.
6. **Delete job** affordances (row ⋯ menu on desktop, header button on detail)
   — new feature added after the Stitch pass (no delete flow existed).
7. **Play buttons + duration** on file rows and a `/preview` audio endpoint —
   requested during review UX; not in Stitch.
8. **Review cards show rendered destination path per option** and track
   durations/lyrics snippets — requested; Stitch shows choice text only.
9. **Search caps rendered results at 50** ("showing 50 of N") — Stitch shows
   all; unbounded 250-row pages were a real defect.
10. **Event-log JSON hidden by default, revealed per row** — requested; density.
11. **Section kickers are mono `01`/`02`** rather than Stitch's `1.`/`2.`
    numerals — a density choice; flag only if it reads wrong.
12. **Want-flow UI** (intake bar, Track as Job, query-plan pills, Source
    selection cards with Mark Manual) — newer than the Stitch renders; judge
    against spec §4A/§4C, not against Stitch.
13. **Pass-2 triage verdicts** (drop/spec-wins/intentional) in
    `docs/visual-qa-report-2.md` §6 — already decided; do not re-flag.
14. Fonts: Inter + JetBrains Mono are shipped as woff2 (OFL) — matches spec.

## 5. Known open items at capture time (fix in flight, may appear in shots)

- Section titles/numbers/chevron placement on collapsible job-detail
  sections (maintainer-observed: chevron spot, `01` vs `1.`, Decisions &
  Events section header may not belong per design) — under review.
- The whole-app probe sweep (tokens, type floors, touch targets) may or may
  not be merged at capture time; check `git log` for feat/visual-sweep-*.
