from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class RoutingRule:
    id: str
    dir: str
    description: str = ""


@dataclass
class TaskPolicy:
    threshold: float = 0.8
    escalate: bool = True
    samples: int | None = None


@dataclass
class Rules:
    version: int
    library_root: str
    routing: list[RoutingRule]
    routing_hints: list[dict]
    romanization: dict
    lyrics: dict
    decisions: dict
    providers: dict
    search: dict
    budget_usd_monthly: float
    path_allowlist: list[str]
    import_mode: str = "move"          # move | hardlink | copy
    raw: dict = field(default_factory=dict)

    def search_cfg(self) -> dict:
        return dict(self.raw.get("search", {}))

    def routing_choices(self) -> list[dict]:
        return [{"id": r.id, "label": f"{r.id} -> {r.dir}"} for r in self.routing]

    def task_policy(self, task_type: str, default_samples: int) -> TaskPolicy:
        t = (self.decisions.get("tasks") or {}).get(task_type, {})
        base = self.decisions.get("default_threshold", 0.8)
        return TaskPolicy(
            threshold=float(t.get("threshold", base)),
            escalate=bool(t.get("escalate", True)),
            samples=int(t["samples"]) if t.get("samples") else None or default_samples,
        )

    def provider_order(self) -> list[str]:
        return list(self.providers.get("fallback_order") or ["chat"])


IMPORT_MODES = {"move", "hardlink", "copy"}


def path_under(path: str | Path | None, roots: list[str | Path] | tuple[str | Path, ...]) -> bool:
    """True when `path` resolves to a root or sits inside one.

    The one allowlist rule shared by the importer (where a file may land) and
    the audio preview endpoint (which files may be streamed).
    """
    if not path:
        return False
    try:
        resolved = Path(path).resolve()
    except OSError:
        return False
    for root in roots:
        if not root:
            continue
        try:
            base = Path(root).resolve()
        except OSError:
            continue
        if resolved == base or base in resolved.parents:
            return True
    return False


def load_rules(path: Path) -> Rules:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    import_mode = str(data.get("import_mode", "move")).lower()
    if import_mode not in IMPORT_MODES:
        raise ValueError(f"import_mode must be one of {sorted(IMPORT_MODES)}, got {import_mode!r}")
    routing = [RoutingRule(id=r["id"], dir=r["dir"], description=r.get("description", ""))
               for r in data.get("routing", [])]
    return Rules(
        version=int(data.get("version", 1)),
        library_root=str(data.get("library_root", "/data/media/music")),
        routing=routing,
        routing_hints=list(data.get("routing_hints", [])),
        romanization=dict(data.get("romanization", {})),
        lyrics=dict(data.get("lyrics", {})),
        decisions=dict(data.get("decisions", {})),
        providers=dict(data.get("providers", {})),
        search=dict(data.get("search", {})),
        budget_usd_monthly=float(data.get("budget_usd_monthly", 25.0)),
        path_allowlist=[str(p) for p in data.get("path_allowlist", [])],
        import_mode=import_mode,
        raw=data,
    )
