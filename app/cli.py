from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="soulmate", description="Semi-deterministic Soulseek music organizer")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("serve", help="run the web UI")

    sub.add_parser("scan", help="register new downloads from the slskd complete dir")

    run = sub.add_parser("run", help="build dry-run plans")
    run.add_argument("--all", action="store_true")
    run.add_argument("--job-id", "--item-id", dest="job_id", type=int, default=None)

    imp = sub.add_parser("import", help="apply an approved plan (respects SOULMATE_DRY_RUN)")
    imp.add_argument("--job-id", "--item-id", dest="job_id", type=int, required=True)

    args = parser.parse_args(argv)

    from app import db
    from app.decisions.engine import DecisionEngine
    from app.logging_setup import configure_logging
    from app.rules import load_rules
    from app.settings import get_settings

    settings = get_settings()
    logger = configure_logging(settings)
    db.init_db(settings.db_path)
    rules_path = settings.rules_path if settings.rules_path.exists() else Path("config/rules.example.yaml")
    rules = load_rules(rules_path)
    engine = DecisionEngine(settings, rules, settings.db_path)

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("app.web.app:create_app", factory=True, host="0.0.0.0", port=settings.port)
        return 0

    if args.cmd == "scan":
        from app.pipeline import intake

        new = intake.scan_source(settings, settings.db_path)
        print(f"registered {len(new)} new job(s): {new}")
        return 0

    if args.cmd == "run":
        from app.pipeline import runner, want
        from app.slskd import SlskdClient

        slskd = SlskdClient(settings)

        async def go():
            if args.job_id:
                job = db.get_job(settings.db_path, args.job_id)
                if job["state"] in want.ACQUISITION_STATES:
                    await want.run_want_job(settings, rules, engine, slskd, settings.db_path, job["id"])
                    return [{"item_id": job["id"],
                             "state": db.get_job(settings.db_path, job["id"])["state"]}]
                plans = [await runner.run_item(settings, rules, engine, settings.db_path, job)]
            else:
                plans = await runner.run_all(settings, rules, engine, settings.db_path)
            for p in plans:
                print(json.dumps({"job_id": p["item_id"], "destination": p.get("destination_dir"),
                                  "files": len(p.get("files") or []),
                                  "needs_review": p.get("needs_review")}, indent=2))

        try:
            asyncio.run(go())
        finally:
            asyncio.run(slskd.close())
        return 0

    if args.cmd == "import":
        from app.pipeline.importer import apply_plan, load_plan

        job = db.get_job(settings.db_path, args.job_id)
        plan = load_plan(job)
        result = apply_plan(settings, rules, settings.db_path, job, plan)
        print(json.dumps(result, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
