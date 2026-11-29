"""Coverage: how much of India's scheme list is loaded, per state, and how good its rules are.

Proves the "all schemes" claim honestly: loaded, with checkable criteria, hand-verified, stale.
"""
from __future__ import annotations

import time
from collections import defaultdict
from typing import Any, Dict, List

from backend.rag.store import Store

CONDITION_KEYS = ["age", "gender", "occupation", "land_acres", "annual_income", "social_category",
                  "disability", "bpl", "marital_status", "residence", "minority"]
_cache: Dict[str, Any] = {}
TTL = 600


def has_rules(criteria: Dict[str, Any]) -> bool:
    c = criteria or {}
    states = c.get("states") or ["ALL"]
    return any(c.get(k) not in (None, [], {}, "any") for k in CONDITION_KEYS) or "ALL" not in states


def coverage(store: Store, official_total: int = 0) -> Dict[str, Any]:
    hit = _cache.get("v")
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    rows: Dict[str, Dict[str, int]] = defaultdict(lambda: {"schemes": 0, "with_rules": 0, "verified": 0,
                                                          "stale": 0, "with_amount": 0})
    for s in store.list_schemes():
        st = "Central" if (s.get("state") or "ALL") == "ALL" else s["state"]
        r = rows[st]
        r["schemes"] += 1
        r["with_rules"] += has_rules(s.get("criteria") or {})
        r["verified"] += s.get("verification") == "verified"
        r["stale"] += s.get("verification") == "stale"
        r["with_amount"] += bool(s.get("benefit_amount"))
    states: List[Dict[str, Any]] = [{"state": k, **v} for k, v in rows.items()]
    states.sort(key=lambda r: (r["state"] != "Central", -r["schemes"], r["state"]))
    total = {k: sum(r[k] for r in states) for k in ("schemes", "with_rules", "verified", "stale", "with_amount")}
    out = {"total": total, "states_covered": sum(1 for r in states if r["state"] != "Central"),
           "states": states, "official_total": official_total or None, "source": "myScheme.gov.in"}
    _cache["v"] = (time.time(), out)
    return out
