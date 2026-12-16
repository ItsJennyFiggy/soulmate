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
    run.add_argument("--item-id", type=int, default=None)

    imp = sub.add_parser("import", help="apply an approved plan (respects SOULMATE_DRY_RUN)")
    imp.add_argument("--item-id", type=int, required=True)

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
        print(f"registered {len(new)} new item(s): {new}")
        return 0

    if args.cmd == "run":
        from app.pipeline import runner

        async def go():
            if args.item_id:
                item = db.get_item(settings.db_path, args.item_id)
                plans = [await runner.run_item(settings, rules, engine, settings.db_path, item)]
            else:
                plans = await runner.run_all(settings, rules, engine, settings.db_path)
            for p in plans:
                print(json.dumps({"item_id": p["item_id"], "destination": p["destination_dir"],
                                  "files": len(p["files"]), "needs_review": p["needs_review"]}, indent=2))

        asyncio.run(go())
        return 0

    if args.cmd == "import":
        from app.pipeline.importer import apply_plan, load_plan

        item = db.get_item(settings.db_path, args.item_id)
        plan = load_plan(item)
        result = apply_plan(settings, rules, settings.db_path, item, plan)
        print(json.dumps(result, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
