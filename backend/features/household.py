"""Household view, helper (batch) mode, application deadlines.

    household(store, members=[{...}, {...}], shared={"state": "Bihar", "annual_income": 90000, "bpl": True})
    -> {"members": [{"label", "profile", "eligible": [...], "maybe": [...], "money"}], "money": {...}}

Shared fields (state, family income, BPL, rural/urban, category, minority) describe the family and are copied
into every member's profile, so a mother, a student and a grandfather are each checked against their own
age / gender / occupation but the same household facts. The household total counts each scheme once per
person (a pension for two elderly parents is two pensions), never the same person twice.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from backend.rag.store import Store
from backend.rules import evaluate

MONEY_CAP = 200_000   # ₹/year; bigger stated amounts are loans, project costs or prizes, not a personal benefit
MIN_MATCHED = 2       # only schemes confirmed on at least this many checked conditions count toward a total
CASH_TYPES = {"Cash", "Composite"}


def countable_amount(scheme: Dict[str, Any], verdict: Any) -> int:
    """Rupees this scheme adds to a "you may get ₹X/year" total, or 0.

    Conservative on purpose: eligible on >= MIN_MATCHED checked conditions (a scheme whose only rule is an
    age range is "eligible" for nearly everyone), a cash benefit, at most MONEY_CAP, still open, and no
    extra conditions the engine cannot check.
    """
    amt = scheme.get("benefit_amount")
    if not amt or getattr(verdict, "verdict", None) != "eligible" or len(getattr(verdict, "reasons", [])) < MIN_MATCHED:
        return 0
    kinds = set((scheme.get("tags") or {}).get("benefitTypes") or [])
    if kinds and not kinds & CASH_TYPES:
        return 0
    if int(amt) > MONEY_CAP or closing(scheme).get("closed"):
        return 0
    if (scheme.get("criteria") or {}).get("_not_expressible") and not getattr(verdict, "trusted", False):
        return 0   # conditions we can't check (e.g. "from a North-Eastern state"): not a confident rupee
    return int(amt)


SHARED_FIELDS = ("state", "annual_income", "bpl", "residence", "social_category", "minority", "land_acres")
MAX_MEMBERS = 10
MAX_BATCH = 100


def closing(scheme: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
    """{"closes_on": "YYYY-MM-DD", "closed": bool} from myScheme's close date ({} when none is published)."""
    raw = ((scheme.get("tags") or {}).get("closeDate") or [None])[0]
    if not raw:
        return {}
    try:
        d = date.fromisoformat(str(raw)[:10])
    except ValueError:
        return {}
    return {"closes_on": d.isoformat(), "closed": d < (today or date.today())}


def _summary(profile: Dict[str, Any], schemes: List[Dict[str, Any]], lang: str, top: int = 15) -> Dict[str, Any]:
    verdicts = evaluate(profile, schemes, lang)
    by_id = {s["id"]: s for s in schemes}
    seen: set = set()
    eligible, maybe, total = [], [], 0
    for v in verdicts:
        s = by_id[v.scheme_id]
        key = s["name"].lower()
        if v.verdict == "no" or key in seen or closing(s).get("closed"):
            continue
        seen.add(key)
        item = {"slug": s["slug"], "name": s["name"], "benefit_amount": s.get("benefit_amount"),
                "reasons": v.reasons, "missing": v.missing, "source_url": s.get("source_url"),
                "documents_required": s.get("documents_required") or [], **closing(s)}
        if v.verdict == "eligible":
            eligible.append(item)
            total += countable_amount(s, v)
        else:
            maybe.append(item)
    return {"eligible": eligible[:top], "maybe": maybe[:top], "counts": {"eligible": len(eligible), "maybe": len(maybe)},
            "money": {"eligible_total": total}}


def household(store: Store, members: List[Dict[str, Any]], shared: Dict[str, Any], lang: str = "en") -> Dict[str, Any]:
    shared = {k: v for k, v in (shared or {}).items() if k in SHARED_FIELDS and v is not None}
    schemes = store.list_schemes(state=shared.get("state"))
    out, total = [], 0
    for i, m in enumerate(members[:MAX_MEMBERS]):
        label = str(m.pop("label", "") or f"Member {i + 1}")[:40]
        profile = {**{k: v for k, v in m.items() if v is not None}, **shared}
        res = _summary(profile, schemes, lang)
        total += res["money"]["eligible_total"]
        out.append({"label": label, "profile": profile, **res})
    return {"members": out, "money": {"eligible_total": total}, "shared": shared}


def batch(store: Store, profiles: List[Dict[str, Any]], lang: str = "en", top: int = 10) -> List[Dict[str, Any]]:
    """Helper mode: many beneficiaries at once (a CSC or NGO worker's list). Schemes are loaded once per state."""
    cache: Dict[Optional[str], List[Dict[str, Any]]] = {}
    out = []
    for i, p in enumerate(profiles[:MAX_BATCH]):
        ref = str(p.pop("ref", "") or i + 1)[:40]     # the worker's own row number / code, never a name
        st = p.get("state")
        if st not in cache:
            cache[st] = store.list_schemes(state=st)
        out.append({"ref": ref, "profile": p, **_summary(p, cache[st], lang, top)})
    return out
