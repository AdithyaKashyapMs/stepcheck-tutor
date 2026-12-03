"""Loads data/misconceptions.json: the buggy rules the checker can recognise."""
import json
from functools import lru_cache

from .config import DATA_DIR


@lru_cache(maxsize=1)
def _load() -> dict:
    data = json.loads((DATA_DIR / "misconceptions.json").read_text(encoding="utf-8"))
    rules = {r["id"]: r for r in data["rules"]}
    rules["unknown"] = data["unknown"]
    return rules


RULES = _load()


def rule(rule_id: str) -> dict:
    return RULES.get(rule_id, RULES["unknown"])


def chips_for(rule_id: str, n: int = 4) -> list[dict]:
    """3–4 option chips: the detected rule, related distractors, and 'not sure'."""
    r = rule(rule_id)
    ids = ([rule_id] if rule_id != "unknown" else []) + [f for f in r["family"] if f != rule_id]
    ids = ids[: n - 1]
    # stable but not always first: order by id so the right answer isn't always the top chip
    ids = sorted(ids)
    return [{"id": i, "label": RULES[i]["chip"]} for i in ids] + [{"id": "unknown", "label": RULES["unknown"]["chip"]}]
