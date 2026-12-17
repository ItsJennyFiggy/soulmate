# Soulmate — user stories

Primary actor: **the collector** — a single user running soulmate next to slskd
on a homelab, downloading music from Soulseek and filing it into a NAS library.
Secondary actor: **a future open-source user** deploying soulmate themselves.

Format: *As a …, I want …, so that …* with acceptance criteria. Failure modes are
first-class stories (epic 4), not afterthoughts.

## Epic 1 — Find and acquire music

1. **As a collector, I want to search Soulseek from soulmate by song title,** so that I
   don't context-switch to the slskd UI.
   - AC: search box returns slskd results within ~45s; each result shows user,
     free slot, queue length, locked-file count, audio file count.
   - AC: results are ranked deterministically (free slot, unlocked folder, lossless,
     avg kbps, trust, queue) and the LLM `rank_search` pick is highlighted with its
     confidence; I can always download any row manually.

2. **As a collector, I want the album when the song is part of one,** so that I
   gather whole albums instead of singles.
   - AC: candidate context includes folder names per user; `album_preferred` is a
     config flag; locked folders are flagged and only unlocked files are enqueued.
   - AC: if the best user locks folders, the single file or another user is chosen.

3. **As a collector, I want quality signals before downloading,** so that I don't
   grab mp3-transcodes or 128kbps files.
   - AC: per-file extension/kbps/size shown; FLAC preferred; FLAC under
     `suspect_flac_kbps` (~500) flagged as possible transcode; mp3 below
     `min_mp3_kbps` (320) scores zero.

4. **As a collector, I want trusted users boosted,** so that peers I've had good
   downloads from surface first.
   - AC: trust score per user = completed/enqueued from soulmate's own history,
     shown in the results table and fed to ranking + the LLM decision.

5. **As a collector, I want to state what I want in plain language** — "song X by
   Y, album if it exists" — and let soulmate figure out how to search for it.
   - AC: a **want** is a first-class object with its own page and lifecycle:
     `planning → searching → decided → downloading → done` (or `manual`).
   - AC: the `plan_queries` LLM decision turns the want into query variants —
     title-only, artist+title, artist-only, romanized title, Japanese-script title —
     each shown on the want page with its result count.

6. **As a collector, I want hard-to-find songs to still work** — Japanese titles I
   can't type, songs findable only by artist.
   - AC: all query variants are searched and results merged/deduped by
     (user, filename); transliteration goes both ways (romanized ↔ Japanese script).

7. **As a collector, I want a single download decision, not ten micro-decisions:**
   album folder vs single file vs another collection vs "not available".
   - AC: the `pick_download` decision gets folder trees per user, per-file quality
     features, trust, and my prefs (`album_preferred`, bitrate thresholds); its choice
     is one click to enqueue; ABSTAIN/low-confidence → the want goes to review.
   - AC: if nothing clears the bar, the want is marked `manual` — I search slskd
     myself, and soulmate still organizes whatever lands in the complete dir.

## Epic 2 — Import and organize

8. **As a collector, I want new slskd downloads detected automatically,** so that
   nothing sits unprocessed in the complete dir.
   - AC: Scan registers new entries; folder names parsed for catalog no./year/format
     (`{UCCJ-9080}`, `[FLAC]`, dates); re-scan is idempotent.

9. **As a collector, I want metadata normalized via MusicBrainz,** so that tags are
   consistent.
   - AC: barcode/catalog lookup first, then artist+release search; candidates go through
     the `pick_release` decision; ambiguous or low-confidence → review with override.

10. **As a collector, I want Japanese titles romanized (Hepburn) with the original
   kept in tags,** so that my library is searchable.
   - AC: romanization decision fires when Japanese script detected; romanized form used
   for title/dir names, original preserved; English alias when one exists.

11. **As a collector, I want lyrics applied where available,** so that players show
   them.
   - AC: LRCLib search per track (strict artist+track, track-only fallback); the
   `lyrics_match` decision picks the candidate; accepted lyrics written as
   `<track>.lrc` sidecar; no match → skipped gracefully, never blocks import.

12. **As a collector, I want my library layout rules applied** — game soundtracks
    under `Nintendo OSTs/` vs `Game OSTs - Non-Nintendo/` named by game title,
    anime under `Anime/<series>`, compilations under `Compilations/`, else
    `Artist/Album/`.
    - AC: `classify` decision picks the rule; a `name_entity` decision extracts a clean
    series/game title (no raw folder names as dirs); I can override any routing in
    the item view and re-plan.
    - AC: destination filenames are normalized to the MusicBrainz Picard style the
    library already uses — `NN - Title.ext`, track number zero-padded, artist left to
    the parent folder, source filename never copied through; two tracks that would
    land on the same name get ` (2)`, ` (3)`; non-audio files keep their source name.

13. **As a collector, I want imports to be safe by default,** so that I never lose
    files or get surprised.
    - AC: `SOULMATE_DRY_RUN=true` default — plans are previews, nothing written;
    write paths restricted to the allowlist; path components sanitized (traversal
    blocked); destination conflicts quarantined, never overwritten/deleted; import
    uses hardlinks so slskd keeps sharing the files.

## Epic 3 — Decisions, review, budget

14. **As a collector, I want every AI decision visible and auditable,** so that I can
    trust the automation.
    - AC: fixed choice sets with mandatory ABSTAIN (a model cannot invent an action);
    N-sample empirical confidence (not self-reported); per-task thresholds; ABSTAIN
    or low confidence → review queue; every decision stored with distribution,
    rationale, provider, model, cost, latency, cache key.

15. **As a collector, I want to cap my LLM spend,** so that the $25/month credit is
    never exceeded by accident.
    - AC: monthly budget in rules; spend/remaining on Settings; past the cap, paid
    providers are skipped and decisions route to review.

16. **As a collector, I want re-runs to be free and deterministic,** so that debugging
    doesn't cost money.
    - AC: decisions cached by hash(task, choices, context, rules version, model);
    rules edits require a version bump to invalidate.

17. **As a collector, I want to correct mistakes and have the system learn,** so that
    my overrides improve future decisions.
    - AC: review queue allows overriding any decision; overrides re-plan the item and
    are recorded (seed for the golden eval set / future fine-tuning of local models).

## Epic 4 — Observability and failure modes

18. **As a collector, I want to see what happened when something goes wrong,** so
    that I can debug without reading code.
    - AC: `/log` filterable event stream (level/stage/item/text, expandable JSON);
    per-item trace page shows the full lifecycle; structured JSON on stdout for
    `docker logs`; `SOULMATE_DEBUG=true` stores full LLM prompts (else hashes only).

19. **As a collector, I want external-service failures to be non-fatal:**
    - MusicBrainz down/rate-limited → item plans without MB data, flagged, import
      can still proceed on tags; retried with backoff; responses cached.
    - slskd API down → queue page shows the error, intake/plan unaffected.
    - LLM provider error → next provider in fallback order, else review; the error
      is in the audit log with the item trace.
    - Malformed LLM answer → counts as ABSTAIN (lowers confidence, never crashes).
    - Path-escape attempt via crafted folder name → sanitized/rejected, event logged.
    - Download never completes → stays in slskd incomplete, never imported.
    - Whole-item failure → state `failed`, error in trace, item re-runnable.

## Epic 5 — Configuration and deployment (OSS user)

20. **As a user, I want all behavior policy in one editable file,** so that I don't
    patch code to change routing/quality/budget.
    - AC: `config/rules.yaml` (routing rules + dir templates, romanization, lyrics,
    search weights/thresholds, decision thresholds, provider order, budget, path
    allowlist); example file ships in repo; version bump invalidates caches.

21. **As an slskd user, I want to add soulmate next door with minimal setup,** so
    that adoption is one compose service.
    - AC: repo-root `docker-compose.yml` + `docs/DEPLOYMENT.md` with a copy-paste
    service block sharing slskd's storage volume; all config via `SOULMATE_*` env
    (`.env.example`); dedicated readwrite slskd API key; GHCR image on `v*` tags
    (`image: ghcr.io/<owner>/soulmate:latest`) or local build; dry-run default.

22. **As a user, I want to point at a local decision model later without code
    changes,** so that I can cut LLM cost once accuracy is proven.
    - AC: `SOULMATE_SYSTEMONE_BASE_URL`/`_MODEL` (any `/v1/systemone` endpoint, e.g.
    Ollama running Kev/Lev) plugs in as a provider; hosted Jev optional via
    `SOULMATE_JEV_API_KEY`; golden eval set exported from review history to measure
    provider accuracy; soulmate never hosts a model itself.
