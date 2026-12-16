from __future__ import annotations

from collections import Counter

from app.decisions.schemas import ABSTAIN, RawSample


def empirical_distribution(samples: list[RawSample], valid_ids: list[str]) -> dict[str, float]:
    """Distribution over choice ids from N sampled answers.

    Invalid/unparseable answers count toward ABSTAIN, never silently dropped —
    a model that fails to follow the schema should lower confidence, not hide.
    """
    n = max(len(samples), 1)
    counts = Counter(s.choice_id if s.choice_id in valid_ids else ABSTAIN for s in samples)
    return {cid: counts.get(cid, 0) / n for cid in valid_ids}


def best_choice(distribution: dict[str, float]) -> tuple[str, float]:
    if not distribution:
        return ABSTAIN, 0.0
    cid = max(distribution, key=lambda k: distribution[k])
    return cid, distribution[cid]


def mean_self_confidence(samples: list[RawSample]) -> float:
    if not samples:
        return 0.0
    return sum(s.self_confidence for s in samples) / len(samples)


def modal_value(samples: list[RawSample]) -> tuple[object, float]:
    """For generative tasks: most common parsed value + its share of samples."""
    import json

    vals = [json.dumps(s.value, sort_keys=True, default=str) for s in samples if s.value is not None]
    if not vals:
        return None, 0.0
    counts = Counter(vals)
    top, n = counts.most_common(1)[0]
    return json.loads(top), n / len(samples)
