"""Automatic accuracy tests: 50 sample people x the schemes they should (and shouldn't) get.

    python -m eval.accuracy                 # score + every miss, on the committed offline sample (CI)
    python -m eval.accuracy --live          # the same people against the live database
    python -m eval.accuracy --live --save frontend/data/accuracy.json   # the dated score shown on /impact

Expected results come from each scheme's official rules (eval/accuracy/people.json, with the reason for each). Codes:
eligible | maybe | no | not_eligible (maybe or no: the official answer depends on something the person hasn't said)
| not_no (eligible or maybe). The rule engine decides; no LLM is involved.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
PEOPLE = os.path.join(HERE, "accuracy", "people.json")
OK = {"eligible": {"eligible"}, "maybe": {"maybe"}, "no": {"no"}, "not_eligible": {"maybe", "no"},
      "not_no": {"eligible", "maybe"}}


def sample_store():
    from eval.run_eval import load_corpus
    from ingest.verify import apply_drafts
    store = load_corpus(os.path.join(HERE, "corpus_sample.jsonl"))
    apply_drafts(store)
    return store


def run(store, people: List[Dict[str, Any]]) -> Dict[str, Any]:
    from backend.rules import evaluate
    schemes = store.list_schemes()
    by_slug = {s["slug"]: s for s in schemes}
    checks, misses, skipped = 0, [], 0
    for p in people:
        wanted = {slug: code for slug, code in p["expect"].items() if slug in by_slug}
        skipped += len(p["expect"]) - len(wanted)
        got = {v.slug: v for v in evaluate(p["profile"], [by_slug[s] for s in wanted])}
        for slug, code in wanted.items():
            checks += 1
            v = got[slug]
            if v.verdict not in OK[code]:
                misses.append({"person": p["id"], "slug": slug, "expected": code, "got": v.verdict,
                               "reasons": v.reasons[:3], "missing": v.missing})
    return {"people": len(people), "checks": checks, "correct": checks - len(misses), "skipped": skipped,
            "accuracy": round((checks - len(misses)) / checks, 4) if checks else 0.0, "misses": misses}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true", help="use the configured database instead of the offline sample")
    ap.add_argument("--min", type=float, default=0.0, help="exit 1 below this accuracy")
    ap.add_argument("--save", metavar="PATH", help="write the dated score (no misses) to this JSON file")
    args = ap.parse_args()
    if args.live:
        from backend.rag.store import get_store
        store = get_store()
    else:
        store = sample_store()
    with open(PEOPLE, encoding="utf-8") as fh:
        people = json.load(fh)
    res = run(store, people)
    print(f"accuracy: {res['correct']}/{res['checks']} checks correct ({res['accuracy']:.1%}) "
          f"over {res['people']} people" + (f", {res['skipped']} skipped (scheme not loaded)" if res["skipped"] else ""))
    for m in res["misses"]:
        print(f"  MISS {m['person']:>20} {m['slug']:<14} expected {m['expected']:<12} got {m['got']:<8} "
              f"{'; '.join(m['reasons'])[:80]} {('missing: ' + ', '.join(m['missing'])) if m['missing'] else ''}")
    if args.save:
        summary = {"date": datetime.date.today().isoformat(), "source": "live" if args.live else "offline",
                   "command": "python -m eval.accuracy" + (" --live" if args.live else ""),
                   **{k: res[k] for k in ("people", "checks", "correct", "skipped", "accuracy")}}
        with open(args.save, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
            fh.write("\n")
    if res["accuracy"] < args.min:
        sys.exit(1)


if __name__ == "__main__":
    main()
