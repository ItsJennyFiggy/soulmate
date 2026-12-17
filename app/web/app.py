from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import __version__, db, labels, media, review
from app.decisions.engine import DecisionEngine
from app.decisions.schemas import ABSTAIN, Choice
from app.events import audit
from app.logging_setup import configure_logging
from app.pipeline import intake, runner, want
from app.pipeline.importer import apply_plan, load_plan
from app.rules import load_rules
from app.settings import get_settings
from app.slskd import SlskdClient, queue_depth, rank_results
from app.trust import user_trust

TEMPLATES = Path(__file__).parent / "templates"
STATIC = Path(__file__).parent / "static"

# /system/log renders one page of events at a time; the longest table the page
# will ever render is LOG_MAX_ROWS (the job-detail Event Log tab caps at 200).
LOG_PAGE_SIZE = 100
LOG_MAX_ROWS = 1000

# /search renders the ranked working set: the AI pick is always inside it (top_n
# is 8), and the rest of a 250-peer response is not a table anyone reads.
SEARCH_MAX_ROWS = 50


def create_app() -> FastAPI:
    settings = get_settings()
    logger = configure_logging(settings)
    db.init_db(settings.db_path)
    rules_path = settings.rules_path if settings.rules_path.exists() else Path("config/rules.example.yaml")
    rules = load_rules(rules_path)
    engine = DecisionEngine(settings, rules, settings.db_path)
    slskd = SlskdClient(settings)

    app = FastAPI(title="soulmate")
    if STATIC.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC), name="static")
    templates = Jinja2Templates(directory=TEMPLATES)
    templates.env.globals.update(task_label=labels.task_label, task_labels=labels.TASK_LABELS,
                                 job_bucket=labels.job_bucket, buckets=labels.BUCKETS,
                                 decision_status_label=labels.decision_status_label,
                                 # job detail pipeline strip (Acquire / Enrich / Import)
                                 pipeline_status=labels.pipeline_status,
                                 pipeline_words=labels.PIPELINE_WORDS,
                                 pipeline_tones=labels.PIPELINE_TONES)
    # durations: tags length_s and slskd length are both plain seconds
    templates.env.filters["mmss"] = media.format_mmss
    # event log JSON is pretty-printed server-side, then coloured by v2.js
    templates.env.filters["pretty_json"] = media.pretty_json
    app.state.settings = settings
    app.state.rules = rules
    app.state.engine = engine
    app.state.slskd = slskd
    app.state.logger = logger

    # background want-flow tasks (POST /jobs kicks these; kept referenced so the
    # event loop does not garbage-collect them mid-run)
    _bg_tasks: set[asyncio.Task] = set()

    def kick_want_job(job_id: int) -> None:
        async def _run() -> None:
            try:
                await want.run_want_job(settings, rules, engine, slskd, settings.db_path, job_id)
            except Exception as exc:
                audit(settings.db_path, "want", "want_bg_failed", item_id=job_id,
                      level="error", error=repr(exc))
        task = asyncio.create_task(_run())
        _bg_tasks.add(task)
        task.add_done_callback(_bg_tasks.discard)

    def ctx(**extra):
        base = {
            "rules": rules,
            "settings": settings,
            "engine": engine,
            "version": __version__,
            "task_label": labels.task_label,
            "buckets": labels.BUCKETS,
            # Review nav badge counts pending decisions, not jobs.
            "pending_count": db.count_decisions(settings.db_path, "review"),
        }
        base.update(extra)
        return base

    async def render(request: Request, page: str, names: tuple[str, ...], status_code: int = 200, **extra) -> HTMLResponse:
        """Render the first template that exists: v2 screens keep their route
        names, the pre-v2 templates still render until the UI lands."""
        queue = await queue_active()
        for name in names:
            if (TEMPLATES / name).exists():
                return templates.TemplateResponse(
                    request, name, ctx(page=page, queue_active=queue, **extra),
                    status_code=status_code)
        raise HTTPException(status_code=500, detail=f"no template for {page}")

    _queue_cache: dict[str, float | int | None] = {"at": -600.0, "value": None}

    async def queue_active() -> int | None:
        """slskd download queue depth for the sidebar footer.

        Cached for 5s and capped at 2s so a hanging daemon never blocks a page
        render; any failure falls back to the last known value (or None).
        """
        if not slskd.configured():
            return None
        now = time.monotonic()
        cached = _queue_cache["value"]
        if cached is not None and now - float(_queue_cache["at"] or 0.0) < 5.0:
            return int(cached)
        try:
            downloads = await asyncio.wait_for(slskd.list_downloads(), timeout=2.0)
            value = queue_depth(downloads)
        except Exception:
            return None if cached is None else int(cached)
        _queue_cache.update(at=now, value=value)
        return value

    def legacy(request: Request, path: str, status_code: int = 307) -> RedirectResponse:
        query = request.url.query
        return RedirectResponse(f"{path}?{query}" if query else path, status_code=status_code)

    def job_payload(job: dict) -> dict:
        job["hints"] = json.loads(job.get("hints_json") or "{}")
        job["bucket"] = labels.job_bucket(job["state"])
        return job

    def decision_payload(decision: dict) -> dict:
        decision["task_label"] = labels.task_label(decision["task_type"])
        decision["choices"] = json.loads(decision.get("choices_json") or "[]")
        decision["distribution"] = json.loads(decision.get("distribution_json") or "{}")
        try:
            result = json.loads(decision.get("result_json") or "{}")
        except json.JSONDecodeError:
            result = {}
        decision["rationale"] = result.get("rationale") or ""
        # human label for the stored choice; the raw id stays in the JSON drawer
        decision["choice_label"] = labels.decision_choice_label(
            decision["task_type"], decision.get("choice"), decision["choices"], rules)
        return decision

    async def request_payload(request: Request) -> dict:
        if request.headers.get("content-type", "").startswith("application/json"):
            return await request.json()
        return dict(await request.form())

    # --- jobs ---------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def jobs_page(request: Request):
        jobs = [job_payload(j) for j in db.list_jobs(settings.db_path)]
        counts = {b["id"]: 0 for b in labels.BUCKETS}
        for job in jobs:
            counts[job["bucket"]] += 1
        counts["all"] = len(jobs)
        # download progress for acquiring jobs, from one slskd transfers call
        progress: dict[int, dict] = {}
        if slskd.configured() and any(j["state"] in ("decided", "downloading") for j in jobs):
            try:
                downloads = await slskd.list_downloads()
                for job in jobs:
                    p = want.compute_progress(settings.db_path, downloads, job)
                    if p:
                        progress[job["id"]] = p
            except Exception:
                progress = {}
        return await render(request, "jobs", ("jobs.html", "inbox.html"),
                            jobs=jobs, items=jobs, counts=counts, progress=progress)

    @app.post("/scan")
    async def scan():
        new = intake.scan_source(settings, settings.db_path)
        return RedirectResponse(f"/?scanned={len(new)}", status_code=303)

    # --- want flow: create a job from a plain-language prompt ---------------
    @app.post("/api/jobs")
    async def api_create_job(request: Request, wait: bool = Query(False)):
        """Create a want job from {prompt} and kick the pipeline
        (planning -> searching -> decided -> downloading). `wait=1` runs it inline
        (used by tests and the mock preview); otherwise it runs in the background."""
        data = await request_payload(request)
        prompt = str(data.get("prompt") or "").strip()
        if not prompt:
            raise HTTPException(status_code=400, detail="prompt is required")
        job = want.create_want_job(settings, settings.db_path, prompt)
        if wait:
            job = await want.run_want_job(settings, rules, engine, slskd, settings.db_path, job["id"])
        else:
            kick_want_job(job["id"])
        return JSONResponse(status_code=201, content={"ok": True, "job": job_payload(job)})

    @app.post("/jobs")
    async def create_job_form(prompt: str = Form(...), wait: bool = Form(False)):
        """HTML intake (+ New Job on Jobs, Track as Job on Search)."""
        prompt = (prompt or "").strip()
        if not prompt:
            return RedirectResponse("/search?error=empty+prompt", status_code=303)
        job = want.create_want_job(settings, settings.db_path, prompt)
        if wait:
            await want.run_want_job(settings, rules, engine, slskd, settings.db_path, job["id"])
        else:
            kick_want_job(job["id"])
        return RedirectResponse(f"/jobs/{job['id']}", status_code=303)

    @app.get("/api/jobs/{job_id}")
    async def api_job(job_id: int):
        """Job detail payload for the want flow: query plan pills, merged
        candidates, pick decision and slskd download progress."""
        job = db.get_job(settings.db_path, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        job = job_payload(job)
        plan = json.loads(job.get("query_plan_json") or "{}")
        progress = await want.download_progress(settings, slskd, settings.db_path, job)
        pick = None
        if job.get("pick_decision_id"):
            d = db.get_decision(settings.db_path, job["pick_decision_id"])
            if d:
                pick = decision_payload(d)
        return {
            "job": job,
            "query_plan": plan,
            "candidates": plan.get("candidates", []),
            "progress": progress,
            "pick_decision": pick,
        }

    @app.post("/jobs/{job_id}/run")
    async def run_job(job_id: int):
        job = db.get_job(settings.db_path, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        if job["state"] in want.ACQUISITION_STATES:
            await want.run_want_job(settings, rules, engine, slskd, settings.db_path, job_id)
        else:
            await runner.run_item(settings, rules, engine, settings.db_path, job)
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/jobs/{job_id}/delete")
    async def delete_job(job_id: int):
        """Destructive: drop the job and its decision/history rows.

        A plain form post (no DELETE verb needed for HTML) behind a two-step
        confirm in the UI. Files already on disk are kept — staging, quarantine
        and the library are never touched here.
        """
        job = db.get_job(settings.db_path, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        counts = db.delete_job(settings.db_path, job_id)
        # written after the cascade, with no item_id: the job no longer exists,
        # but the deletion itself stays auditable
        audit(settings.db_path, "jobs", "job_deleted", item_id=None,
              job=job_id, name=job["name"], **counts)
        return RedirectResponse(f"/?deleted={job_id}", status_code=303)

    @app.post("/jobs/{job_id}/import")
    async def import_job(job_id: int):
        job = db.get_job(settings.db_path, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        plan = load_plan(job)
        if not plan:
            return RedirectResponse(f"/jobs/{job_id}?error=no_plan", status_code=303)
        result = apply_plan(settings, rules, settings.db_path, job, plan)
        if result.get("dry_run"):
            # dry-run writes nothing and must not look like an import: flag the
            # preview so the detail page can say so explicitly
            return RedirectResponse(f"/jobs/{job_id}?previewed={result.get('files', 0)}", status_code=303)
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/jobs/{job_id}/force_rule")
    async def force_rule(job_id: int, rule: str = Form(...), name: str = Form("")):
        job = db.get_job(settings.db_path, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        overrides = json.loads(job.get("overrides_json") or "{}")
        overrides["classify"] = rule
        db.update_job(settings.db_path, job_id, overrides_json=json.dumps(overrides))
        # every human override feeds the eval set
        previous = db.latest_decision(settings.db_path, job_id, "classify")
        db.insert_override(
            settings.db_path,
            decision_id=previous["id"] if previous else None,
            job_id=job_id,
            task_type="classify",
            original_choice=previous["choice"] if previous else None,
            override=rule,
        )
        if previous:
            db.set_decision_status(settings.db_path, previous["id"], "overridden")
        # the "Folder name" input overrides the name_entity decision; the engine
        # replays it on re-plan instead of asking the provider again
        name = (name or "").strip()
        if name:
            prev_entity = db.latest_decision(settings.db_path, job_id, "name_entity")
            db.insert_override(
                settings.db_path,
                decision_id=prev_entity["id"] if prev_entity else None,
                job_id=job_id,
                task_type="name_entity",
                original_choice=prev_entity["choice"] if prev_entity else None,
                override=name,
            )
            if prev_entity:
                db.set_decision_status(settings.db_path, prev_entity["id"], "overridden")
        await runner.run_item(settings, rules, engine, settings.db_path, db.get_job(settings.db_path, job_id))
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    # --- job detail ---------------------------------------------------------
    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    async def job_detail(request: Request, job_id: int):
        job = db.get_job(settings.db_path, job_id)
        if not job:
            return await render(request, "job", ("not_found.html",), status_code=404, job_id=job_id)
        job = job_payload(job)
        plan = load_plan(job)
        for entry in (plan or {}).get("files") or []:
            # play button targets: only real files under the stream allowlist
            entry["preview"] = media.previewable(settings, entry.get("src"))
        events = db.list_events(settings.db_path, item_id=job_id, limit=200)
        decisions = [decision_payload(d) for d in db.list_decisions(settings.db_path, item_id=job_id)]
        query_plan = json.loads(job.get("query_plan_json") or "{}")
        # the pill renderer (v2.js) only needs queries + hit counts
        query_plan_slim = {"queries": query_plan.get("queries", []), "hits": query_plan.get("hits", {})}
        progress = await want.download_progress(settings, slskd, settings.db_path, job)
        return await render(request, "job", ("job.html", "item.html"),
                            job=job, item=job, plan=plan, events=events, decisions=decisions,
                            query_plan=query_plan, query_plan_slim=query_plan_slim,
                            progress=progress)

    # --- review -------------------------------------------------------------
    @app.get("/review", response_class=HTMLResponse)
    async def review_page(request: Request):
        pending = review.pending_decisions(rules, settings.db_path, settings=settings)
        jobs = [job_payload(j) for j in db.list_jobs(settings.db_path, state="needs_review")]
        decisions = [decision_payload(d) for d in db.list_decisions(
            settings.db_path, limit=100, status="review")]
        return await render(request, "review", ("review.html",),
                            pending=pending, decisions=decisions, items=jobs, jobs=jobs)

    @app.get("/api/review")
    async def api_review():
        return {"pending": review.pending_decisions(rules, settings.db_path, settings=settings)}

    @app.post("/api/decisions/{decision_id}/override")
    async def api_override(decision_id: int, request: Request):
        data = await request_payload(request)
        decision = db.get_decision(settings.db_path, decision_id)
        if not decision:
            raise HTTPException(status_code=404, detail="unknown decision")
        choice = str(data.get("choice") or data.get("override") or "").strip()
        # "Mark Manual" on a Source selection card posts mark_manual=1
        if not choice and str(data.get("mark_manual") or "").lower() in {"1", "true", "yes", "on"}:
            choice = "manual"
        if not choice:
            raise HTTPException(status_code=400, detail="choice is required")
        if choice == ABSTAIN:
            raise HTTPException(status_code=400, detail="ABSTAIN is not selectable")

        job_id = decision.get("item_id")
        override_id = db.insert_override(
            settings.db_path,
            decision_id=decision_id,
            job_id=job_id,
            task_type=decision["task_type"],
            original_choice=decision["choice"],
            override=choice,
        )
        db.set_decision_status(settings.db_path, decision_id, "overridden")
        job = db.get_job(settings.db_path, job_id) if job_id else None
        if job and decision["task_type"] == "classify":
            overrides = json.loads(job.get("overrides_json") or "{}")
            overrides["classify"] = choice
            db.update_job(settings.db_path, job_id, overrides_json=json.dumps(overrides))
            job = db.get_job(settings.db_path, job_id)
        if job and decision["task_type"] == "pick_download":
            # apply the human source choice: enqueue it (job-linked) or go manual
            await want.apply_pick(settings, slskd, settings.db_path, job, decision, choice)
        elif job and str(data.get("replan") or "").lower() in {"1", "true", "yes", "on"}:
            await runner.run_item(settings, rules, engine, settings.db_path, job)
        if str(data.get("redirect") or "").lower() in {"1", "true", "yes", "on"}:
            target = f"/jobs/{job_id}" if str(data.get("redirect_to")) == "job" and job_id else "/review"
            return RedirectResponse(target, status_code=303)
        return {
            "ok": True,
            "override_id": override_id,
            "decision_id": decision_id,
            "job_id": job_id,
            "task_type": decision["task_type"],
            "original_choice": decision["choice"],
            "override": choice,
        }

    # --- system -------------------------------------------------------------
    @app.get("/system", response_class=HTMLResponse)
    async def system_page(request: Request):
        spend = db.month_spend_usd(settings.db_path)
        health = await slskd.ping() if slskd.configured() else {
            "connected": False, "error": "not configured", "latency_ms": None}
        provider, model = engine.active_provider()
        info = {
            "rules_path": str(rules_path),
            # the routing panel offers "View Raw YAML" (spec §4E): the file as written
            "rules_file": rules_path.name,
            "rules_text": rules_path.read_text() if rules_path.exists() else '',
            "classify_threshold": rules.task_policy("classify", settings.samples).threshold,
            "rules_version": rules.version,
            "version": __version__,
            "dry_run": settings.dry_run,
            "debug": settings.debug,
            "mock": settings.mock,
            "import_mode": rules.import_mode,
            "providers_configured": engine.configured_providers(),
            "provider_order": rules.provider_order(),
            "active_provider": provider,
            "active_model": model,
            "chat_base_url": settings.chat_base_url,
            "chat_model": settings.chat_model,
            "slskd": health,
            "slskd_configured": slskd.configured(),
            "slskd_connected": health.get("connected", False),
            "slskd_base_url": settings.slskd_base_url,
            "budget_usd_monthly": rules.budget_usd_monthly,
            "spend_usd_this_month": round(spend, 4),
            "budget_remaining_usd": round(rules.budget_usd_monthly - spend, 4),
            "library_root": rules.library_root,
            "routing": [{"id": r.id, "dir": r.dir} for r in rules.routing],
            "path_allowlist": rules.path_allowlist,
            "samples": settings.samples,
            "override_count": len(db.list_overrides(settings.db_path)),
        }
        return await render(request, "system", ("system.html", "settings.html"), info=info)

    @app.get("/system/log", response_class=HTMLResponse)
    async def log_page(
        request: Request,
        level: str | None = Query(None),
        stage: str | None = Query(None),
        item_id: int | None = Query(None),
        q: str | None = Query(None),
        limit: int = Query(LOG_PAGE_SIZE, ge=LOG_PAGE_SIZE, le=LOG_MAX_ROWS),
    ):
        # the query is bounded like the job-detail Event Log tab: one page of the
        # newest rows, "Load more" grows the window instead of rendering the table
        events = db.list_events(settings.db_path, level=level, stage=stage, item_id=item_id,
                                q=q, limit=limit)
        total = db.count_events(settings.db_path, level=level, stage=stage, item_id=item_id, q=q)
        level_counts = db.event_level_counts(settings.db_path, stage=stage, item_id=item_id, q=q)
        level_counts["ALL"] = sum(level_counts.values())
        return await render(request, "log", ("log.html",),
                            events=events, f_level=level or "", f_stage=stage or "", f_q=q or "",
                            f_item=item_id or "", total=total, level_counts=level_counts,
                            stage_options=db.event_stages(settings.db_path),
                            rules_file=rules_path.name, rules_version=rules.version,
                            limit=limit, page_size=LOG_PAGE_SIZE, max_rows=LOG_MAX_ROWS)

    # --- search (slskd search + download) -----------------------------------
    @app.get("/search", response_class=HTMLResponse)
    async def search_page(request: Request, q: str | None = Query(None)):
        results = None
        if q and slskd.configured():
            started = time.monotonic()
            try:
                raw = await slskd.search(q)
                flat = []
                for resp in raw.get("responses", []):
                    files = resp.get("files", [])
                    audio = [f for f in files
                             if f.get("extension", "").lstrip(".") in
                             {"flac", "mp3", "ogg", "opus", "m4a", "wav", "wma", "aac"}
                             and not f.get("locked")]
                    flat.append({
                        "username": resp.get("username"),
                        "free_upload_slot": resp.get("free_upload_slot"),
                        "queue_length": resp.get("queue_length"),
                        "locked_file_count": resp.get("locked_file_count", 0),
                        "files": files,
                        "audio_count": len(audio),
                        "files_json": json.dumps([{"filename": f["name"], "size": f.get("size", 0)} for f in audio]),
                    })
                scfg = rules.search_cfg()
                trust = user_trust(settings.db_path, Path(settings.slskd_complete_dir))
                ranked = rank_results(
                    flat,
                    weights=scfg.get("weights"),
                    trust=trust,
                    min_mp3_kbps=int(scfg.get("min_mp3_kbps", 320)),
                )
                # decision-driven pick among the top candidates; the LLM sees the
                # same features the deterministic score uses plus user prefs
                chosen, dec = 0, None
                top = ranked[: int(scfg.get("top_n", 8))]
                if top:
                    def summary(i, r):
                        folders = sorted({f["name"].split("\\")[-2] for f in r["files"] if "\\" in f["name"]})
                        files = [
                            {
                                "name": f["name"].split("\\")[-1],
                                "ext": f.get("extension"),
                                "kbps": f.get("bitrate", 0),
                                "size_mb": round(f.get("size", 0) / 1e6, 1),
                                "locked": bool(f.get("locked")),
                                "suspect_transcode": (
                                    f.get("extension") == "flac"
                                    and 0 < (f.get("bitrate") or 0) < int(scfg.get("suspect_flac_kbps", 500))
                                ),
                            }
                            for f in r["files"]
                            if f.get("extension", "").lstrip(".") in
                            {"flac", "mp3", "ogg", "opus", "m4a", "wav", "wma", "aac"}
                        ]
                        return {
                            "username": r["username"],
                            "free_slot": r["free_upload_slot"],
                            "upload_speed_kbps": r.get("upload_speed_kbps", 0),
                            "queue_length": r["queue_length"],
                            "locked_files": r["locked_file_count"],
                            "trust": trust.get(r["username"]),
                            "folders": folders[:5],
                            "files": files[:10],
                        }
                    choices = [Choice(f"r{i}", f"{r['username']}: {r['audio_count']} audio, "
                                            f"{r['locked_file_count']} locked", {"index": i})
                               for i, r in enumerate(top)]
                    res = await engine.decide(
                        "rank_search", choices,
                        {
                            "query": q,
                            "preferences": {
                                "album_preferred": bool(scfg.get("album_preferred", True)),
                                "prefer_lossless": bool(scfg.get("prefer_lossless", True)),
                                "min_mp3_kbps": int(scfg.get("min_mp3_kbps", 320)),
                                "suspect_flac_kbps_below": int(scfg.get("suspect_flac_kbps", 500)),
                                "trusted_users": {u: t["score"] for u, t in trust.items() if t["score"] > 0},
                            },
                            "candidates": [summary(i, r) for i, r in enumerate(top)],
                        },
                    )
                    if res.status == "auto" and res.choice.startswith("r"):
                        chosen = int(res.choice[1:])
                    dec = {"choice": res.choice, "confidence": round(res.confidence, 3),
                           "status": res.status, "provider": res.provider, "model": res.model,
                           "task_type": res.task_type, "task_label": labels.task_label(res.task_type)}
                # render the working set only: 250 peers x a 50px row is not a
                # table anyone scans, and every row carried a CTA (spec §4D)
                shown = ranked[:SEARCH_MAX_ROWS]
                results = {"q": q, "responses": shown, "chosen": chosen, "decision": dec,
                           "total": len(ranked), "limit": SEARCH_MAX_ROWS,
                           "elapsed_s": round(time.monotonic() - started, 1),
                           "picked": (ranked[chosen]["username"] if ranked else None),
                           "trust": {u: t["score"] for u, t in trust.items()}}
            except Exception as exc:
                results = {"q": q, "error": repr(exc)}
        return await render(request, "search", ("search.html", "queue.html"), results=results)

    @app.post("/search/download")
    async def search_download(request: Request, username: str = Form(...), files: str = Form(...),
                              q: str = Form(""), job_id: int | None = Form(None)):
        file_list = json.loads(files)
        try:
            await slskd.enqueue_downloads(username, file_list)
            db.insert_enqueue(settings.db_path, q or None, username, file_list, job_id=job_id)
            return RedirectResponse("/search?ok=1", status_code=303)
        except Exception as exc:
            return RedirectResponse(f"/search?error={exc}", status_code=303)

    # --- audio preview -------------------------------------------------------
    @app.get("/preview")
    async def preview(path: str = Query("")):
        """Stream one audio file, but only from the slskd complete dir or staging.

        Hard allowlist: anything outside those roots — or any non-audio file
        inside them — is a 404, never a 403 that confirms the file exists.
        Mock mode has no real files on disk, so it simply 404s.
        """
        resolved = media.previewable(settings, path)
        mime = media.mime_for(path)
        if not resolved or not mime:
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(resolved, media_type=mime, filename=Path(resolved).name,
                            content_disposition_type="inline")

    # --- status & live tail --------------------------------------------------
    @app.get("/api/status")
    async def api_status():
        health = await slskd.ping() if slskd.configured() else {
            "connected": False, "error": "not configured", "latency_ms": None}
        spend = db.month_spend_usd(settings.db_path)
        provider, model = engine.active_provider()
        return {
            "version": __version__,
            "queue": {"active": await queue_active()},
            "dry_run": settings.dry_run,
            "debug": settings.debug,
            "mock": settings.mock,
            "import_mode": rules.import_mode,
            "slskd": {
                "base_url": settings.slskd_base_url,
                "configured": slskd.configured(),
                **health,
            },
            "budget": {
                "cap_usd": rules.budget_usd_monthly,
                "spend_usd": round(spend, 4),
                "remaining_usd": round(rules.budget_usd_monthly - spend, 4),
                "month": db.now_iso()[:7],
            },
            "provider": {"name": provider, "model": model},
        }

    @app.get("/api/events")
    async def api_events(after_id: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=1000)):
        events = db.list_events_after(settings.db_path, after_id=after_id, limit=limit)
        for event in events:
            event["data"] = json.loads(event.get("data_json") or "{}")
        return {
            "events": events,
            "count": len(events),
            "last_id": events[-1]["id"] if events else after_id,
        }

    @app.get("/api/eval/export")
    async def api_eval_export():
        records = review.eval_records(settings.db_path)
        body = "".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in records)
        return Response(
            content=body,
            media_type="application/x-ndjson",
            headers={"Content-Disposition": 'attachment; filename="soulmate-eval.jsonl"'},
        )

    @app.get("/health")
    async def health():
        return {"ok": True, "dry_run": settings.dry_run}

    # --- legacy routes (redirects) ------------------------------------------
    @app.get("/items/{job_id}")
    async def legacy_job_detail(request: Request, job_id: int):
        return legacy(request, f"/jobs/{job_id}")

    @app.post("/items/{job_id}/run")
    async def legacy_job_run(request: Request, job_id: int):
        return legacy(request, f"/jobs/{job_id}/run")

    @app.post("/items/{job_id}/import")
    async def legacy_job_import(request: Request, job_id: int):
        return legacy(request, f"/jobs/{job_id}/import")

    @app.post("/items/{job_id}/force_rule")
    async def legacy_force_rule(request: Request, job_id: int):
        return legacy(request, f"/jobs/{job_id}/force_rule")

    @app.get("/queue")
    async def legacy_queue(request: Request):
        return legacy(request, "/search")

    @app.post("/queue/download")
    async def legacy_queue_download(request: Request):
        return legacy(request, "/search/download")

    @app.get("/settings")
    async def legacy_settings(request: Request):
        return legacy(request, "/system")

    @app.get("/log")
    async def legacy_log(request: Request):
        return legacy(request, "/system/log")

    return app


app = create_app()
