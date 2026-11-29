"""One-off / safe-to-rerun: rewrite schemes.state and criteria->states to the canonical spellings.

Rows loaded before backend/core/states.py became the single source of truth may say "Jammu and Kashmir"
where profiles now say "Jammu And Kashmir"; the SQL pre-filter compares exactly, so they would never match.

    python -m scripts.normalise_states            # fix
    python -m scripts.normalise_states --dry-run  # only report
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.core.states import canonical_state  # noqa: E402
from backend.rag.store import get_store  # noqa: E402


def fix(dry_run: bool = False, log=print) -> int:
    store = get_store()
    changed = 0
    for status in ("active", "inactive"):
        for s in store.list_schemes(status=status):
            state = s.get("state") or "ALL"
            want = state if state == "ALL" else (canonical_state(state) or state)
            crit = dict(s.get("criteria") or {})
            states = crit.get("states") or []
            want_states = [x if x == "ALL" else (canonical_state(x) or x) for x in states]
            if want == state and want_states == states:
                continue
            changed += 1
            log(f"  {s['slug']}: {state!r} -> {want!r}")
            if not dry_run:
                store.update_meta(s["slug"], {"state": want})
                if want_states != states:
                    crit["states"] = want_states
                    store.set_criteria(s["slug"], crit)
    log(f"normalise_states: {changed} schemes {'would change' if dry_run else 'fixed'}")
    return changed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    fix(ap.parse_args().dry_run)


if __name__ == "__main__":
    main()
