"""Daily refresh: re-check every scheme, re-process only what changed, never delete.

    1. Discover scheme URLs (sitemap + seed list) and diff against the schemes we know.
    2. Fetch each page (cached raw copies younger than ~20 h are reused).
    3. content_hash of the cleaned text: unchanged -> only `last_checked` moves;
       changed or new -> re-parse, re-extract criteria, re-embed that scheme only (old copy -> scheme_versions).
    4. Known schemes missing from discovery or returning "not found" -> status inactive.
    5. Verification: a 'verified' scheme whose content changed becomes 'stale' until re-checked;
       any scheme not re-checked for 30+ days becomes 'stale'.
    6. One change_log row ("3 updated, 1 new") for the "Recently updated" panel.

    python -m ingest.refresh                     # full run (GitHub Actions cron)
    python -m ingest.refresh --slugs pm-kisan    # one scheme
    python -m ingest.refresh --offline           # re-process cached raw pages only, no network
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.rag.indexer import content_hash, index_scheme  # noqa: E402
from backend.rag.store import Store, get_store  # noqa: E402
from ingest import scraper  # noqa: E402
from ingest.criteria import criteria_from_tags, extract_criteria, merge_criteria  # noqa: E402
from ingest.parse import parse_raw  # noqa: E402

STATE = os.environ.get("HAQDAR_STATE", "any")   # "any" = every state; or central + one state
STALE_AFTER_DAYS = 30


def _parse_dt(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


# Per-scheme LLM criteria extraction during refresh. Off by default: at 5,000 schemes it would use the
# whole free LLM quota; ingest/criteria_batch.py does it 5 schemes per call instead.
CRITERIA_LLM = os.environ.get("CRITERIA_LLM", "0") == "1"
_LISTING: Optional[Dict[str, Dict[str, Any]]] = None
_TAGS: Optional[Dict[str, Dict[str, List[str]]]] = None


def official_info(slug: str) -> Dict[str, Any]:
    """Listing entry + eligibility tags myScheme publishes for this slug ({} if unknown)."""
    global _LISTING, _TAGS
    if _LISTING is None:
        _LISTING, _TAGS = scraper.load_listing(), scraper.load_tags()
    item = (_LISTING or {}).get(slug)
    if not item:
        return {}
    return {"listing": item, "tags": (_TAGS or {}).get(slug, {})}


def scheme_criteria(slug: str, scheme: Dict[str, Any], sections_en: Dict[str, str]) -> Dict[str, Any]:
    """Official tags first; the text (regex, or the LLM when CRITERIA_LLM=1) fills income, land, etc."""
    info = official_info(slug)
    if CRITERIA_LLM:
        text = extract_criteria(sections_en, scheme["state"])
    else:
        text = {**(scheme.get("criteria") or {}), "_extracted_by": "regex"}
    if not info:
        return text
    official = criteria_from_tags(info["tags"], info["listing"].get("filters", {}).get("age"), scheme["state"])
    merged = merge_criteria(official, text)
    merged["_extracted_by"] = f"myscheme_tags+{text.get('_extracted_by', 'regex')}"
    return merged


def process_slug(slug: str, store: Store, langs: Iterable[str] = ("en",)) -> Dict[str, Any]:
    """Parse cached raw pages for one slug and index them. Returns {"slug", "status", ...}."""
    raws = {lang: scraper.load_raw(slug, lang) for lang in langs}
    first = raws.get("en")
    if not first:
        return {"slug": slug, "status": "missing_raw"}
    if first.get("status") == "not_found":
        return {"slug": slug, "status": "not_found"}
    if first.get("status") != "ok":
        return {"slug": slug, "status": "fetch_failed"}  # transient: keep the scheme as it is
    rec = parse_raw({k: v for k, v in raws.items() if v})
    if not rec:
        return {"slug": slug, "status": "parse_failed"}
    scheme = rec["scheme"]
    if scheme["state"] not in ("ALL", STATE) and STATE.lower() != "any":
        return {"slug": slug, "status": "out_of_scope"}
    info = official_info(slug)
    if info:
        scheme["tags"] = info["tags"]
        if info["listing"].get("close_date"):
            scheme["tags"] = {**scheme["tags"], "closeDate": [info["listing"]["close_date"]]}

    new_hash = content_hash(rec["sections"])
    existing = store.get_scheme(slug)
    if existing and existing.get("content_hash") == new_hash:
        crit = existing.get("criteria") or {}
        # Schemes loaded before the official tags existed get them once (hand-verified ones are kept).
        if info and existing.get("verification") != "verified" and \
                "myscheme_tags" not in str(crit.get("_extracted_by", "")):
            crit = scheme_criteria(slug, dict(scheme, criteria=crit), rec["sections"].get("en", {}))
            store.set_criteria(slug, crit)
        index_scheme(dict(scheme, criteria=crit, content_hash=new_hash,
                          verification=existing.get("verification")), rec["sections"], store=store)
        return {"slug": slug, "status": "unchanged"}

    # New or changed: re-derive criteria and re-embed this scheme. Hand-verified criteria are kept.
    if existing and existing.get("verification") == "verified" and existing.get("criteria"):
        scheme["criteria"] = existing["criteria"]
    else:
        scheme["criteria"] = scheme_criteria(slug, scheme, rec["sections"].get("en", {}))
    scheme["content_hash"] = new_hash
    was_verified = bool(existing and existing.get("verification") == "verified")
    scheme["verification"] = "stale" if was_verified else "auto"
    status = index_scheme(scheme, rec["sections"], store=store)
    return {"slug": slug, "status": status, "name": scheme["name"], "reverify": was_verified}


def mark_stale(store: Store, now: Optional[datetime] = None) -> List[str]:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=STALE_AFTER_DAYS)
    out = []
    for s in store.list_schemes():
        checked = _parse_dt(s.get("last_checked"))
        if checked and checked < cutoff and s.get("verification") != "stale":
            store.set_verification(s["slug"], "stale")
            out.append(s["slug"])
    return out


def todays_slice(slugs: List[str], known: set, parts: int, day: Optional[int] = None) -> List[str]:
    """New slugs always, plus the 1/`parts` of known ones whose stable hash lands on today.

    With parts=7 every scheme is re-checked once a week, and a nightly run fits a CI job's time limit.
    """
    import zlib
    day = datetime.now(timezone.utc).toordinal() % parts if day is None else day
    return [s for s in slugs if s not in known or zlib.crc32(s.encode()) % parts == day]


def run(slugs: Optional[List[str]] = None, store: Optional[Store] = None, fetch: bool = True,
        scrape_fn: Callable[..., Dict[str, int]] = scraper.scrape, log: Callable[[str], None] = print,
        limit: int = 0, parts: int = 1) -> Dict[str, Any]:
    store = store or get_store()
    full_run = slugs is None
    if full_run:
        import httpx
        if fetch:
            with httpx.Client(timeout=30, headers={"User-Agent": scraper.UA}) as c:
                slugs = scraper.discover(c, state=STATE)
        else:
            slugs = [f.rsplit(".", 2)[0] for f in _cached_files()]
    slugs = list(dict.fromkeys(slugs))
    discovered = list(slugs)
    if full_run and parts > 1:
        slugs = todays_slice(slugs, {s["slug"] for s in store.list_schemes(status="active")}, parts)
    if limit:
        slugs = slugs[:limit]
    log(f"refresh: {len(slugs)} schemes")
    if fetch:
        log(f"fetch: {scrape_fn(slugs, log=log)}")

    results = [process_slug(s, store) for s in slugs]
    by_status: Dict[str, List[str]] = {}
    for r in results:
        by_status.setdefault(r["status"], []).append(r["slug"])

    gone = set(by_status.get("not_found", []))
    if full_run and fetch:  # absence only means "removed" when we actually re-discovered the site
        seen = set(discovered)
        gone |= {s["slug"] for s in store.list_schemes() if s["slug"] not in seen}
    inactive = store.mark_inactive(sorted(gone))
    stale = mark_stale(store)

    added, updated = by_status.get("added", []), by_status.get("updated", [])
    details = {
        "source": "myscheme.gov.in",
        "new": added[:50], "updated": updated[:50], "inactive": sorted(gone)[:50], "stale": stale[:50],
        "reverify": [r["slug"] for r in results if r.get("reverify")],
        "unchanged": len(by_status.get("unchanged", [])),
        "failed": {k: v[:20] for k, v in by_status.items() if k in ("parse_failed", "missing_raw", "fetch_failed")},
        "summary": f"{len(updated)} updated, {len(added)} new, {inactive} inactive",
    }
    store.add_change_log(len(added), len(updated), inactive, details)
    log(f"refresh done: {details['summary']} ({details['unchanged']} unchanged)")
    return {"added": len(added), "updated": len(updated), "inactive": inactive, "stale": len(stale),
            "unchanged": details["unchanged"]}


def _cached_files() -> List[str]:
    if not os.path.isdir(scraper.RAW_DIR):
        return []
    return sorted(f for f in os.listdir(scraper.RAW_DIR) if f.endswith(".en.json"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slugs", default="")
    ap.add_argument("--offline", action="store_true", help="re-process cached raw pages, no fetching")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--parts", type=int, default=1, help="re-check 1/N of known schemes per run (7 = weekly cycle)")
    ap.add_argument("--relist", action="store_true", help="re-crawl the listing + tags first (new schemes)")
    args = ap.parse_args()
    if args.relist:
        scraper.list_all()
        scraper.list_tags()
    run(args.slugs.split(",") if args.slugs else None, fetch=not args.offline, limit=args.limit, parts=args.parts)


if __name__ == "__main__":
    main()
