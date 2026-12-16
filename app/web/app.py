from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import db
from app.decisions.engine import DecisionEngine
from app.decisions.schemas import Choice
from app.logging_setup import configure_logging
from app.rules import load_rules
from app.settings import get_settings
from app.slskd import SlskdClient, rank_results
from app.pipeline import intake, runner
from app.pipeline.importer import apply_plan, load_plan
from app.trust import user_trust

TEMPLATES = Path(__file__).parent / "templates"
STATIC = Path(__file__).parent / "static"


def create_app() -> FastAPI:
    settings = get_settings()
    logger = configure_logging(settings)
    db.init_db(settings.db_path)
    rules_path = settings.rules_path if settings.rules_path.exists() else Path("config/rules.example.yaml")
    rules = load_rules(rules_path)
    engine = DecisionEngine(settings, rules, settings.db_path)
    slskd = SlskdClient(settings)

    app = FastAPI(title="soulmate")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    templates = Jinja2Templates(directory=TEMPLATES)
    app.state.settings = settings
    app.state.rules = rules
    app.state.engine = engine
    app.state.slskd = slskd
    app.state.logger = logger

    def ctx(**extra):
        base = {"rules": rules, "settings": settings, "engine": engine}
        base.update(extra)
        return base

    # --- inbox -------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def inbox(request: Request):
        items = db.list_items(settings.db_path)
        for it in items:
            it["hints"] = json.loads(it.get("hints_json") or "{}")
        return templates.TemplateResponse(request, "inbox.html", ctx(items=items, page="inbox"))

    @app.post("/scan")
    async def scan():
        new = intake.scan_source(settings, settings.db_path)
        return RedirectResponse(f"/?scanned={len(new)}", status_code=303)

    @app.post("/items/{item_id}/run")
    async def run(item_id: int):
        item = db.get_item(settings.db_path, item_id)
        await runner.run_item(settings, rules, engine, settings.db_path, item)
        return RedirectResponse(f"/items/{item_id}", status_code=303)

    @app.post("/items/{item_id}/import")
    async def import_item(item_id: int):
        item = db.get_item(settings.db_path, item_id)
        plan = load_plan(item)
        if not plan:
            return RedirectResponse(f"/items/{item_id}?error=no_plan", status_code=303)
        apply_plan(settings, rules, settings.db_path, item, plan)
        return RedirectResponse(f"/items/{item_id}", status_code=303)

    @app.post("/items/{item_id}/force_rule")
    async def force_rule(item_id: int, rule: str = Form(...)):
        item = db.get_item(settings.db_path, item_id)
        overrides = json.loads(item.get("overrides_json") or "{}")
        overrides["classify"] = rule
        db.update_item(settings.db_path, item_id, overrides_json=json.dumps(overrides))
        await runner.run_item(settings, rules, engine, settings.db_path, item)
        return RedirectResponse(f"/items/{item_id}", status_code=303)

    # --- item trace --------------------------------------------------------
    @app.get("/items/{item_id}", response_class=HTMLResponse)
    async def item_detail(request: Request, item_id: int):
        item = db.get_item(settings.db_path, item_id)
        if not item:
            return HTMLResponse("not found", status_code=404)
        item["hints"] = json.loads(item.get("hints_json") or "{}")
        plan = load_plan(item)
        events = db.list_events(settings.db_path, item_id=item_id, limit=200)
        decisions = db.list_decisions(settings.db_path, item_id=item_id)
        return templates.TemplateResponse(
            request, "item.html",
            ctx(item=item, plan=plan, events=events, decisions=decisions, page="item"),
        )

    # --- review ------------------------------------------------------------
    @app.get("/review", response_class=HTMLResponse)
    async def review(request: Request):
        items = [i for i in db.list_items(settings.db_path) if i["state"] == "needs_review"]
        decisions = [d for d in db.list_decisions(settings.db_path, limit=100) if d["status"] == "review"]
        return templates.TemplateResponse(
            request, "review.html", ctx(items=items, decisions=decisions, page="review")
        )

    # --- log ---------------------------------------------------------------
    @app.get("/log", response_class=HTMLResponse)
    async def log_page(
        request: Request,
        level: str | None = Query(None),
        stage: str | None = Query(None),
        item_id: int | None = Query(None),
        q: str | None = Query(None),
    ):
        events = db.list_events(settings.db_path, level=level, stage=stage, item_id=item_id, q=q)
        return templates.TemplateResponse(
            request, "log.html",
            ctx(events=events, page="log", f_level=level or "", f_stage=stage or "", f_q=q or "",
                f_item=item_id or ""),
        )

    # --- settings ----------------------------------------------------------
    @app.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request):
        spend = db.month_spend_usd(settings.db_path)
        info = {
            "rules_path": str(settings.rules_path),
            "rules_version": rules.version,
            "dry_run": settings.dry_run,
            "debug": settings.debug,
            "providers_configured": engine.configured_providers(),
            "provider_order": rules.provider_order(),
            "slskd_configured": slskd.configured(),
            "slskd_base_url": settings.slskd_base_url,
            "budget_usd_monthly": rules.budget_usd_monthly,
            "spend_usd_this_month": round(spend, 4),
            "budget_remaining_usd": round(rules.budget_usd_monthly - spend, 4),
            "library_root": rules.library_root,
            "routing": [{"id": r.id, "dir": r.dir} for r in rules.routing],
            "path_allowlist": rules.path_allowlist,
            "samples": settings.samples,
        }
        return templates.TemplateResponse(request, "settings.html", ctx(info=info, page="settings"))

    # --- queue (slskd search/download) --------------------------------------
    @app.get("/queue", response_class=HTMLResponse)
    async def queue(request: Request, q: str | None = Query(None)):
        results = None
        if q and slskd.configured():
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
                           "status": res.status, "provider": res.provider, "model": res.model}
                results = {"q": q, "responses": ranked, "chosen": chosen, "decision": dec,
                           "trust": {u: t["score"] for u, t in trust.items()}}
            except Exception as exc:
                results = {"q": q, "error": repr(exc)}
        return templates.TemplateResponse(request, "queue.html", ctx(results=results, page="queue"))

    @app.post("/queue/download")
    async def queue_download(request: Request, username: str = Form(...), files: str = Form(...),
                             q: str = Form("")):
        file_list = json.loads(files)
        try:
            await slskd.enqueue_downloads(username, file_list)
            db.insert_enqueue(settings.db_path, q or None, username, file_list)
            return RedirectResponse("/queue?ok=1", status_code=303)
        except Exception as exc:
            return RedirectResponse(f"/queue?error={exc}", status_code=303)

    @app.get("/health")
    async def health():
        return {"ok": True, "dry_run": settings.dry_run}

    return app


app = create_app()
