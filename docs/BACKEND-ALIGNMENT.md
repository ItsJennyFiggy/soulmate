# Backend alignment decisions (locked)

Source of truth for design↔code alignment, agreed with the product owner.
Supersedes the `wants` + `items.want_id` sketch in UI spec v2 §5.

## 1. Schema: one `jobs` table — no `wants` table

- Rename `items` → `jobs`. Add nullable `prompt` (null = manual slskd download,
  enters at `discovered`), `query_plan_json`, `pick_decision_id`.
- Extend state enum with acquisition stages ahead of the existing pipeline:
  `planning → searching → decided → downloading → discovered → staged → planned →
  needs_review → approved → imported` (+ `quarantined`, `failed`, `manual`).
- `enqueues` gains `job_id`. No join-by-filename anywhere; the job row is
  updated in place when a download lands.
- Filter-bar buckets (Jobs screen): `planning/searching/decided/downloading/
  discovered/staged → Acquiring`, `needs_review → Needs Review`,
  `planned/approved → Ready to Import`, `failed/quarantined → Failed`,
  `imported → Imported`. Review nav badge counts pending **decisions**.

## 2. Import mode is configurable; default `move`

- `import_mode: move | hardlink | copy` in rules.yaml. **Default `move`** —
  slskd shares the *library* dir (`/data/media/music`), not the complete dir,
  so moving keeps the library organized for peers. Hardlink/copy code stays.
- Wording: `Preview Import` in dry-run, `Import` in live mode. Conflicts →
  quarantine, never overwrite. Dry-run remains the default posture.
- Destination **filenames** are normalized in the plan, never inherited from the
  slskd source name: `NN - Title.ext` — the library's MusicBrainz Picard layout
  (track number zero-padded to two digits, title only because the artist is the
  parent folder, source extension and case kept, `sanitize_component` applied).
  No track number → `Title.ext`; no title tag → sanitized source stem. Two files
  that would map to one name get ` (2)`, ` (3)`, numbered by source name so the
  plan is stable. Non-audio files (covers, logs) keep their source name. The
  importer writes plan `dst_rel` as before, so the dry-run file-plan diff and the
  live import show the same names.

## 3. Status bar & System (v1 scope)

- `/api/status`: `dry_run`, slskd connectivity (ping `/api/v0/application`),
  budget **ledger** spend vs cap + refresh button, active provider+model pill,
  debug mode.
- Budget source of truth is our own token-usage ledger (Mistral exposes no
  balance endpoint; provider-specific budget APIs are inconsistent — skip
  them). Cost per decision already recorded from `usage`.
- Live tail: `/api/events?after_id=N` polling endpoint (v1, cheap).
- Review payload: each choice row includes the **rendered destination path**
  (dir template rendered with the job's fields). ABSTAIN is never selectable;
  UI label "Unsure — sent to review" (amber), raw `ABSTAIN` only in JSON.

## 4. Canonical task labels (one map in code, used by UI + audit JSON)

| task_type | UI label | surface |
|---|---|---|
| `rank_search` | Search pick | ad-hoc `/search` |
| `pick_download` | Source selection | want/job acquisition |
| `pick_release` | Metadata match | job detail |
| `classify` | Folder rule | job detail / review |
| `name_entity` | Folder name | job detail |
| `romanize` | Romanization | job detail |
| `lyrics_match` | Lyrics match | job detail |

## 5. Evals / overrides

- New `decision_overrides` table: every human override recorded
  (decision_id, original choice, override, ts). Seed the golden eval set from
  these + legacy labeled JSON exports. `.jsonl` export endpoint is optional/v2.
- Purpose: measure per-task accuracy/calibration of each provider to decide when a
  local decision model clears the bar.

## 6. Providers become generic OpenAI-compatible

- Generalize the chat provider to `base_url + api_key + model + prices`, so
  Mistral (DeepSeek v4.1 Flash), Google AI Studio (Gemini decision models, free
  tier ~200 rpm / 10k rpd — for config testing), and local chat endpoints all
  plug in without code changes. `systemone` (/v1/systemone) and hosted `jev`
  unchanged.
