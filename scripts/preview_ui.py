"""Run the v2 UI shell against a fully offline, seeded mock database.

Usage:
    uv run python scripts/preview_ui.py            # http://127.0.0.1:8099
    uv run python scripts/preview_ui.py --port 8099 --data-dir ./data-mock

The router is mounted on a fresh FastAPI app (not the v1 ``create_app``), so the
preview exercises only the files added on this branch. The DB lives in a temp
dir and is seeded on first run; delete the dir to start over.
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

    from fastapi import FastAPI
    from fastapi.staticfiles import StaticFiles

    from app import db, mock as mockmod
    from app.rules import load_rules
    from app.settings import get_settings
    from app.web import v2
    from scripts.seed_mock import seed

    settings = get_settings()
    settings.mock = True
    settings.ensure_dirs()
    mockmod.set_enabled(True)
    db.init_db(settings.db_path)

    if not db.list_items(settings.db_path):
        seed(settings.db_path)

    rules_path = settings.rules_path if settings.rules_path.exists() else REPO / "config" / "rules.example.yaml"
    rules = load_rules(rules_path)

    app = FastAPI(title="soulmate v2 preview")
    app.state.settings = settings
    app.state.rules = rules
    app.mount("/static", StaticFiles(directory=v2.STATIC_DIR), name="v2-static")
    app.include_router(v2.router)

    print("soulmate v2 preview — mock mode")
    print(f"  db:   {settings.db_path}")
    print(f"  open: http://{args.host}:{args.port}/")
    print("  routes: / · /jobs/1 · /search · /review · /system · /system/log")

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
