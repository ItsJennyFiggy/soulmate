"""Run the merged app with the v2 templates against a seeded mock database.

Usage:
    uv run python scripts/preview_ui.py            # http://127.0.0.1:8099
    uv run python scripts/preview_ui.py --data-dir ./data-mock

This mounts the real ``app.web.app.create_app`` (the routes now pick the v2
templates when present), forces mock mode and seeds a temp DB on first run.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview the soulmate v2 UI shell")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="SQLite dir (default: a stable temp dir, seeded on first run)",
    )
    args = parser.parse_args()

    data_dir = (args.data_dir or Path(tempfile.gettempdir()) / "soulmate-v2-preview").resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    # Mock mode must be on before settings are read (they are cached).
    os.environ["SOULMATE_MOCK"] = "1"
    os.environ["SOULMATE_DATA_DIR"] = str(data_dir)
    os.environ.setdefault("SOULMATE_DRY_RUN", "1")

    from app import db, mock as mockmod
    from app.settings import get_settings
    from app.web.app import create_app
    from scripts.seed_mock import seed

    settings = get_settings()
    settings.mock = True
    mockmod.set_enabled(True)
    db.init_db(settings.db_path)

    if not db.list_jobs(settings.db_path):
        seed(settings.db_path)

    # Demonstrate the full want lifecycle end-to-end in mock mode: create one
    # want job and run it through planning -> searching -> decided ->
    # downloading -> discovered (canned slskd transfers report Completed).
    import asyncio

    from app.decisions.engine import DecisionEngine
    from app.pipeline import want as want_mod
    from app.rules import load_rules
    from app.slskd import SlskdClient

    rules_path = settings.rules_path if settings.rules_path.exists() else Path("config/rules.example.yaml")
    rules = load_rules(rules_path)
    engine = DecisionEngine(settings, rules, settings.db_path)
    slskd = SlskdClient(settings)
    demo_prompt = "Vaundy fly away way out 2026 single"
    if not any(j.get("prompt") == demo_prompt for j in db.list_jobs(settings.db_path)):
        job_id = db.insert_job(
            settings.db_path, "Vaundy - fly away / way out (2026 single)",
            str(Path(settings.slskd_complete_dir) / "incoming" / "preview-want"),
            {}, prompt=demo_prompt, state="planning",
        )
        final = asyncio.run(want_mod.run_want_job(settings, rules, engine, slskd,
                                                   settings.db_path, job_id))
        print(f"  want demo: job #{job_id} ran planning -> ... -> {final['state']}")

    app = create_app()

    print("soulmate v2 preview — mock mode")
    print(f"  db:   {settings.db_path}")
    print(f"  open: http://{args.host}:{args.port}/")
    print("  routes: / · /jobs/1 · /search · /review · /system · /system/log")

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
