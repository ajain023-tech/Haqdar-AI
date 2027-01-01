"""Batched LLM pass over criteria: 5 schemes per call, resumable, inside the free tier.

Official myScheme tags already give gender, caste, occupation, marital status, BPL, ... for free.
This pass adds what only the text says (income and land limits, age where the listing has none) and the
benefit amount. Verified and hand-written criteria (drafts, checklist imports, admin edits) are never
touched; tagged fields keep the official value.

    python -m ingest.criteria_batch --max-calls 200          # ~1,000 schemes, about 15 min at 15 calls/min
    python -m ingest.criteria_batch --state Bihar            # one state's schemes first

Progress lives in the criteria themselves (`_extracted_by` contains "llm"), so re-runs continue.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.rag.store import get_store  # noqa: E402
from ingest import scraper  # noqa: E402
from ingest.criteria import extract_criteria_batch, is_protected, merge_criteria  # noqa: E402
from ingest.parse import parse_raw  # noqa: E402

CALLS_PER_MINUTE = int(os.environ.get("LLM_CALLS_PER_MINUTE", "12"))   # flash-lite free tier: 15/min


def _retry(fn, *args, tries: int = 3, log=print):
    """A free-tier database drops idle SSL connections now and then: retry a write instead of losing the run."""
    for attempt in range(tries):
        try:
            return fn(*args)
        except Exception as exc:  # noqa: BLE001 - psycopg OperationalError and friends
            if attempt == tries - 1:
                log(f"  write failed after {tries} tries ({type(exc).__name__}); skipping {args[0]}")
                return None
            time.sleep(5 * (attempt + 1))


def todo(state: Optional[str] = None) -> List[Dict[str, Any]]:
    out = []
    for s in get_store().list_schemes(state=state if state and state != "any" else None):
        crit = s.get("criteria") or {}
        # Hand-drafted ("manual-draft"), checklist ("human") and admin-edited criteria are a person's work:
        # overwriting them is what dropped live eligibility accuracy to 54%.
        if is_protected(s) or "llm" in str(crit.get("_extracted_by", "")):
            continue
        out.append(s)
    return out


def run(max_calls: int = 200, state: Optional[str] = None, size: int = 5, log=print) -> int:
    store = get_store()
    pending = todo(state)
    log(f"criteria_batch: {len(pending)} schemes without LLM criteria")
    calls = done = 0
    for i in range(0, len(pending), size):
        if calls >= max_calls:
            break
        group, items = pending[i:i + size], []
        for s in group:
            raw = scraper.load_raw(s["slug"], "en")
            rec = parse_raw({"en": raw}) if raw else None
            secs = (rec or {}).get("sections", {}).get("en", {})
            if not secs.get("eligibility"):
                continue
            items.append({"slug": s["slug"], "state": s["state"], "eligibility": secs.get("eligibility"),
                          "exclusions": secs.get("exclusions"), "benefits": secs.get("benefits")})
        if not items:
            continue
        t0 = time.time()
        result = extract_criteria_batch(items, size=size)
        calls += 1
        for it in items:
            new = result.get(it["slug"]) or {}
            if new.get("_extracted_by") != "llm":
                continue
            s = next(x for x in group if x["slug"] == it["slug"])
            old = s.get("criteria") or {}
            amount = new.pop("_benefit_amount", None)
            extra = new.get("_not_expressible") or []
            # Official-tag fields stay as they are; the LLM fills the gaps.
            official = {k: v for k, v in old.items() if not k.startswith("_")} if "myscheme_tags" in str(old.get("_extracted_by", "")) else {}
            merged = merge_criteria(official, {k: v for k, v in new.items() if not k.startswith("_") or k == "_any_of"})
            merged["_extracted_by"] = ("myscheme_tags+" if official else "") + "llm"
            for key in ("_documents", "_conflicts"):      # derived by ingest.documents / ingest.conflicts
                if key in old:
                    merged[key] = old[key]
            also = list(dict.fromkeys((old.get("_not_expressible") or []) + extra))
            if also:
                merged["_not_expressible"] = also
            if _retry(store.set_criteria, it["slug"], merged, log=log) is None:
                continue
            if amount and not s.get("benefit_amount"):
                _retry(store.set_benefit_amount, it["slug"], amount, log=log)
            done += 1
        log(f"  call {calls}: {done} schemes updated")
        wait = 60.0 / CALLS_PER_MINUTE - (time.time() - t0)
        if wait > 0:
            time.sleep(wait)
    log(f"criteria_batch: {done} schemes updated in {calls} calls")
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-calls", type=int, default=200)
    ap.add_argument("--state", default=None)
    ap.add_argument("--size", type=int, default=5)
    args = ap.parse_args()
    run(args.max_calls, args.state, args.size)


if __name__ == "__main__":
    main()
