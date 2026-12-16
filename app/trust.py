from __future__ import annotations

import os
from pathlib import Path

from app import db


def _complete_basenames(complete_dir: Path) -> set[str]:
    names: set[str] = set()
    if not complete_dir.is_dir():
        return names
    for dirpath, _dirnames, filenames in os.walk(complete_dir):
        for fn in filenames:
            names.add(fn)
        # keep it cheap: top two levels are enough for matching
        if dirpath.count(os.sep) > str(complete_dir.resolve()).count(os.sep) + 2:
            _dirnames[:] = []
    return names


def user_trust(db_path: Path, complete_dir: Path, min_score: float = 0.0) -> dict[str, dict]:
    """Trust per slskd username derived from our own history:
    how many enqueued downloads from this user completed vs were abandoned.

    score = completed / enqueued (1.0 = everything we took from them landed).
    """
    done = _complete_basenames(complete_dir)
    per_user: dict[str, dict] = {}
    for e in db.list_enqueues(db_path):
        u = e["username"]
        st = per_user.setdefault(u, {"enqueued": 0, "completed": 0, "score": 0.0})
        st["enqueued"] += 1
        import json

        for f in json.loads(e.get("files_json") or "[]"):
            name = (f.get("filename") or f.get("name") or "").split("\\")[-1]
            if name and name in done:
                st["completed"] += 1
                break
    for u, st in per_user.items():
        st["score"] = round(st["completed"] / st["enqueued"], 3) if st["enqueued"] else 0.0
    return {u: st for u, st in per_user.items() if st["score"] >= min_score or st["enqueued"]}
