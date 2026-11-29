"""Per-state retrieval check (known-item): does search find a state's schemes from their description?

For each state (and central schemes), sample up to N loaded schemes, use myScheme's one-line description
from the listing (data/all_slugs.jsonl) as the query, with the scheme's own name words removed so the
query can't just match the title, filter to the user's state as the app does, and count a hit when the
scheme (or a scheme with the same name) is in the top k. This is a regression check that search works
across India, not a substitute for the hand-labelled eval in eval/run_eval.py.

    EMBED_PROVIDER=e5 python -m eval.state_eval --per-state 10 --mode hybrid
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from collections import defaultdict
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.rag.search import retrieve  # noqa: E402
from backend.rag.store import Filters, get_store, tokenize  # noqa: E402
from ingest import scraper  # noqa: E402

MIN_QUERY_WORDS = 5


def query_for(item: Dict[str, Any]) -> str:
    brief = re.sub(r"\s+", " ", item.get("brief") or "").strip()
    name_words = set(tokenize(item.get("name") or "")) | set(tokenize(item.get("short_title") or ""))
    words = [w for w in brief.split() if w.lower().strip(".,:;()\"'") not in name_words]
    return " ".join(words[:40])


def run(per_state: int = 10, mode: str = "hybrid", k: int = 5, seed: int = 7, log=print) -> Dict[str, Any]:
    store = get_store()
    listing = scraper.load_listing()
    loaded = store.list_schemes()
    by_state: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for s in loaded:
        item = listing.get(s["slug"])
        if item and len(query_for(item).split()) >= MIN_QUERY_WORDS:
            by_state["Central" if s["state"] == "ALL" else s["state"]].append({**s, "_q": query_for(item)})
    rng = random.Random(seed)
    rows, hits_all, n_all = [], 0, 0
    for state in sorted(by_state, key=lambda x: (x != "Central", x)):
        sample = rng.sample(by_state[state], min(per_state, len(by_state[state])))
        hits = 0
        for s in sample:
            res = retrieve(s["_q"], mode=mode, filters=Filters(state=None if state == "Central" else state), top_k=k)
            names = {h.name.lower() for h in res.hits}
            hits += s["slug"] in {h.slug for h in res.hits} or s["name"].lower() in names
        rows.append({"state": state, "n": len(sample), "recall_at_k": round(hits / max(len(sample), 1), 3)})
        hits_all, n_all = hits_all + hits, n_all + len(sample)
        log(f"  {state:<45} {hits}/{len(sample)}")
    out = {"mode": mode, "k": k, "overall": round(hits_all / max(n_all, 1), 3), "n": n_all, "states": rows}
    log(f"known-item recall@{k} ({mode}): {out['overall']:.1%} over {n_all} schemes in {len(rows)} groups")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-state", type=int, default=10)
    ap.add_argument("--mode", default="hybrid", choices=["vector", "hybrid", "rerank"])
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--out", default="eval/state_eval.json")
    args = ap.parse_args()
    res = run(args.per_state, args.mode, args.k)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
