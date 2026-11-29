"""Daily refresh: re-check every scheme, re-process only what changed, never delete.

    1. Discover scheme URLs (search listing + sitemap + seed list) and diff against the schemes we know.
    2. Fetch each page (cached raw copies younger than ~20 h are reused).
    3. content_hash of the cleaned text: unchanged -> only `last_checked` moves;
       changed or new -> re-parse, re-extract criteria, re-embed that scheme only (old copy -> scheme_versions).
    4. Known schemes missing from discovery or returning "not found" -> status inactive.
    5. Verification: a 'verified' scheme whose content changed becomes 'stale' until re-checked;
       any scheme not re-checked for 30+ days becomes 'stale'.
    6. One change_log row ("3 updated, 1 new") for the "Recently updated" panel.

    python -m ingest.refresh                     # full run in one process
    python -m ingest.refresh --slugs pm-kisan    # one scheme
    python -m ingest.refresh --offline           # re-process cached raw pages only, no network

Nightly batched run (.github/workflows/daily-refresh.yml), one step per job:

    python -m ingest.refresh --plan data/groups                 # discover, write tonight's slug groups
    python -m ingest.refresh --slugs-file data/groups/group_0.txt --no-change-log \
                             --report data/reports/group_0.json  # fetch + index one group
    python -m ingest.refresh --finalize data/reports --discovered data/groups/discovered.txt

Rotation: central schemes are re-checked every night; state schemes are split into ROTATIONS stable
buckets (hash of the slug) and one bucket is re-checked per night, so each is seen every ROTATIONS days.
Tonight's list is ordered central first, then states by number of schemes, and cut into groups of
GROUP_SIZE (~65 min of fetching each at ~6.5 s per page).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zlib
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.core.states import normalise_state  # noqa: E402
from backend.rag.indexer import content_hash, index_scheme  # noqa: E402
from backend.rag.store import Store, get_store  # noqa: E402
from ingest import scraper  # noqa: E402
from ingest.criteria import criteria_from_tags, extract_criteria, merge_criteria  # noqa: E402
from ingest.parse import parse_raw  # noqa: E402

STATE = os.environ.get("HAQDAR_STATE", "any")   # "any" = central + every state; or one state name
STALE_AFTER_DAYS = 30
ROTATIONS = 3      # state schemes: re-checked every 3rd night (well inside STALE_AFTER_DAYS)
GROUP_SIZE = 600   # slugs per nightly job


def _parse_dt(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


KEPT_SECTIONS = ("eligibility", "exclusions", "application_process")   # stored on the scheme row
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
    info = official_info(slug)
    listed = (info.get("listing") or {}).get("state") if info else None
    if listed and listed != scheme["state"]:
        # The listing's state is authoritative: some scheme JSON omits it, which made state schemes look central.
        scheme["state"] = listed
        crit = scheme.get("criteria") or {}
        if crit.get("states") is not None:
            scheme["criteria"] = dict(crit, states=["ALL"] if listed == "ALL" else [listed])
    if STATE.lower() != "any" and scheme["state"] not in ("ALL", normalise_state(STATE)):
        return {"slug": slug, "status": "out_of_scope"}
    en = rec["sections"].get("en", {})
    scheme["sections"] = {k: en[k] for k in KEPT_SECTIONS if en.get(k)}
    if info:
        scheme["tags"] = info["tags"]
        if info["listing"].get("close_date"):
            scheme["tags"] = {**scheme["tags"], "closeDate": [info["listing"]["close_date"]]}

    new_hash = content_hash(rec["sections"])
    existing = store.get_scheme(slug)
    if existing and existing.get("content_hash") == new_hash:
        crit = existing.get("criteria") or {}
        if existing.get("state") != scheme["state"] and crit.get("states") is not None:
            # state corrected upstream (canonical spelling, or the listing's state for a "central" row)
            crit = dict(crit, states=["ALL"] if scheme["state"] == "ALL" else [scheme["state"]])
            store.set_criteria(slug, crit)
        # Schemes loaded before the official tags existed get them once (hand-verified ones are kept).
        if info and existing.get("verification") != "verified" and \
                "myscheme_tags" not in str(crit.get("_extracted_by", "")):
            crit = scheme_criteria(slug, dict(scheme, criteria=crit), rec["sections"].get("en", {}))
            store.set_criteria(slug, crit)
        index_scheme(dict(scheme, criteria=crit, content_hash=new_hash,
                          verification=existing.get("verification")), rec["sections"], store=store)
        # Metadata can be new while the text is not (tags crawled later, amount parser added, ...).
        meta = {k: scheme.get(k) for k in ("tags", "benefit_amount", "sections", "state")
                if existing.get(k) != scheme.get(k) and (scheme.get(k) not in (None, {}) or k == "benefit_amount")}
        if meta:
            store.update_meta(slug, meta)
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


def _process_with_retry(slug: str, store: Store, log: Callable[[str], None] = print, tries: int = 3) -> Dict[str, Any]:
    """process_slug, retried on a dropped database connection; after `tries`, reported and skipped (the next
    run picks the scheme up again) instead of aborting a multi-hour run."""
    import time
    for attempt in range(tries):
        try:
            return process_slug(slug, store)
        except Exception as exc:  # noqa: BLE001 - psycopg OperationalError, embedding hiccups
            if attempt == tries - 1:
                log(f"  {slug}: failed after {tries} tries ({type(exc).__name__}: {str(exc)[:80]})")
                return {"slug": slug, "status": "error"}
            time.sleep(5 * (attempt + 1))
    return {"slug": slug, "status": "error"}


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
        limit: int = 0, change_log: bool = True, parts: int = 1) -> Dict[str, Any]:
    """Refresh `slugs` (None = discover everything). change_log=False for one group of a batched run:
    the finalize step writes the night's single change_log row from all the groups' reports.
    parts > 1 (unbatched full runs only): new slugs plus 1/parts of the known ones."""
    store = store or get_store()
    full_run = slugs is None
    if full_run:
        import httpx
        if fetch:
            with httpx.Client(timeout=30, headers={"User-Agent": scraper.UA}) as c:
                slugs = scraper.discover(c)   # out-of-scope states are skipped in process_slug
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

    results = [_process_with_retry(s, store, log) for s in slugs]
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
        "failed": {k: v[:20] for k, v in by_status.items() if k in ("parse_failed", "missing_raw", "fetch_failed", "error")},
        "summary": f"{len(updated)} updated, {len(added)} new, {inactive} inactive",
    }
    if change_log:
        store.add_change_log(len(added), len(updated), inactive, details)
    log(f"refresh done: {details['summary']} ({details['unchanged']} unchanged)")
    return {"added": len(added), "updated": len(updated), "inactive": inactive, "stale": len(stale),
            "unchanged": details["unchanged"], "details": details}


# ------------------------------------------------------------------ batched nightly run
def rotation_bucket(slug: str, rotations: int = ROTATIONS) -> int:
    """Stable bucket for a slug (same on every machine and every night)."""
    return zlib.crc32(slug.encode("utf-8")) % max(rotations, 1)


def rotation_day(today: Optional[date] = None, rotations: int = ROTATIONS) -> int:
    return (today or datetime.now(timezone.utc).date()).toordinal() % max(rotations, 1)


def order_slugs(slugs: Iterable[str], listing: List[Dict[str, Any]]) -> List[str]:
    """Central schemes first, then state schemes by state size (largest first), then slugs the listing
    doesn't know (seed list / sitemap only). Order within a block is kept."""
    state_of = {r["slug"]: r.get("state") or "ALL" for r in listing}
    sizes = scraper.state_counts(listing)

    def key(item):
        i, slug = item
        st = state_of.get(slug)
        if st == "ALL":
            return (0, 0, "", i)
        if st is None:
            return (2, 0, "", i)
        return (1, -sizes[st], st, i)

    return [slug for _, slug in sorted(enumerate(dict.fromkeys(slugs)), key=key)]


def plan_groups(slugs: Iterable[str], listing: List[Dict[str, Any]], day: Optional[int] = None,
                rotations: int = ROTATIONS, group_size: int = GROUP_SIZE) -> List[List[str]]:
    """Tonight's slugs (every central scheme + one rotation bucket of the rest), ordered, in groups."""
    day = rotation_day(rotations=rotations) if day is None else day
    state_of = {r["slug"]: r.get("state") or "ALL" for r in listing}
    tonight = [s for s in dict.fromkeys(slugs)
               if state_of.get(s) == "ALL" or rotation_bucket(s, rotations) == day % max(rotations, 1)]
    ordered = order_slugs(tonight, listing)
    return [ordered[i:i + group_size] for i in range(0, len(ordered), group_size)] or [[]]


def write_plan(out_dir: str, groups: List[List[str]], discovered: Optional[List[str]]) -> None:
    """group_<i>.txt per job, matrix.json (the job indices) and, only when discovery was complete,
    discovered.txt (finalize marks known schemes missing from it inactive)."""
    os.makedirs(out_dir, exist_ok=True)
    for i, g in enumerate(groups):
        with open(os.path.join(out_dir, f"group_{i}.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(g) + ("\n" if g else ""))
    with open(os.path.join(out_dir, "matrix.json"), "w", encoding="utf-8") as fh:
        json.dump(list(range(len(groups))), fh)
    path = os.path.join(out_dir, "discovered.txt")
    if discovered:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(discovered) + "\n")
    elif os.path.exists(path):
        os.remove(path)  # never leave last night's list to be mistaken for tonight's


def plan(out_dir: str, slugs: Optional[List[str]] = None, rotations: int = ROTATIONS,
         group_size: int = GROUP_SIZE, day: Optional[int] = None, log: Callable[[str], None] = print,
         discover_fn: Optional[Callable[..., Any]] = None) -> List[List[str]]:
    """Explicit `slugs` -> one group, no absence marking. Otherwise discover and rotate."""
    if slugs:
        groups, discovered = [list(dict.fromkeys(slugs))], None
    else:
        if discover_fn is None:
            import httpx
            with httpx.Client(timeout=30, headers={"User-Agent": scraper.UA}) as c:
                found, listing, complete = scraper.discover_all(c, log=log)
        else:
            found, listing, complete = discover_fn()
        groups = plan_groups(found, listing, day=day, rotations=rotations, group_size=group_size)
        discovered = found if complete else None
        if not complete:
            log("listing incomplete: finalize will not mark absent schemes inactive tonight")
    write_plan(out_dir, groups, discovered)
    log(f"plan: {sum(map(len, groups))} schemes tonight in {len(groups)} group(s) -> {out_dir}")
    return groups


def finalize(reports: List[Dict[str, Any]], discovered: Optional[List[str]] = None,
             store: Optional[Store] = None, log: Callable[[str], None] = print) -> Dict[str, Any]:
    """Combine the groups' reports into the night's one change_log row; mark known schemes missing from a
    complete discovery inactive; mark 30-day-old checks stale."""
    store = store or get_store()
    added = sum(r.get("added", 0) for r in reports)
    updated = sum(r.get("updated", 0) for r in reports)
    unchanged = sum(r.get("unchanged", 0) for r in reports)
    inactive = sum(r.get("inactive", 0) for r in reports)   # "not found" pages, already marked per group
    det = [r.get("details") or {} for r in reports]

    def joined(key: str) -> List[str]:
        return [x for d in det for x in d.get(key) or []]

    gone: List[str] = []
    if discovered:
        seen = set(discovered)
        gone = sorted(s["slug"] for s in store.list_schemes() if s["slug"] not in seen)
        inactive += store.mark_inactive(gone)
    stale = mark_stale(store)
    failed: Dict[str, List[str]] = {}
    for d in det:
        for k, v in (d.get("failed") or {}).items():
            failed.setdefault(k, []).extend(v)
    details = {
        "source": "myscheme.gov.in",
        "new": joined("new")[:50], "updated": joined("updated")[:50],
        "inactive": (joined("inactive") + gone)[:50], "stale": (joined("stale") + stale)[:50],
        "reverify": joined("reverify")[:50], "unchanged": unchanged,
        "failed": {k: v[:20] for k, v in failed.items()},
        "groups": len(reports),
        "summary": f"{updated} updated, {added} new, {inactive} inactive",
    }
    store.add_change_log(added, updated, inactive, details)
    log(f"finalize: {details['summary']} ({unchanged} unchanged, {len(reports)} group report(s))")
    return {"added": added, "updated": updated, "inactive": inactive, "stale": len(stale), "unchanged": unchanged}


def _read_reports(path: str) -> List[Dict[str, Any]]:
    files = [os.path.join(path, f) for f in sorted(os.listdir(path)) if f.endswith(".json")] \
        if os.path.isdir(path) else []
    out = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            out.append(json.load(fh))
    return out


def _cached_files() -> List[str]:
    if not os.path.isdir(scraper.RAW_DIR):
        return []
    return sorted(f for f in os.listdir(scraper.RAW_DIR) if f.endswith(".en.json"))


def main(argv: Optional[List[str]] = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slugs", default="")
    ap.add_argument("--slugs-file", default="", help="file with one slug per line (# comments allowed)")
    ap.add_argument("--offline", action="store_true", help="re-process cached raw pages, no fetching")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-change-log", action="store_true", help="one group of a batched run: finalize logs")
    ap.add_argument("--report", default="", help="write this run's summary JSON here (for --finalize)")
    ap.add_argument("--plan", default="", metavar="DIR", help="discover and write tonight's slug groups to DIR")
    ap.add_argument("--rotations", type=int, default=ROTATIONS, help="with --plan: 1 = every scheme nightly")
    ap.add_argument("--group-size", type=int, default=GROUP_SIZE)
    ap.add_argument("--finalize", default="", metavar="DIR", help="combine the group reports in DIR")
    ap.add_argument("--discovered", default="", help="with --finalize: discovered.txt from --plan")
    ap.add_argument("--parts", type=int, default=1, help="unbatched full run: re-check 1/N of known schemes")
    ap.add_argument("--relist", action="store_true", help="re-crawl myScheme's official eligibility tags first")
    args = ap.parse_args(argv)
    if args.relist:   # official eligibility tags (the listing itself is refreshed by every full discovery)
        scraper.list_tags()

    slugs = scraper.read_slugs_file(args.slugs_file) if args.slugs_file else \
        (args.slugs.split(",") if args.slugs else None)
    if args.plan:
        plan(args.plan, slugs, rotations=args.rotations, group_size=args.group_size)
        return
    if args.finalize:
        disc = scraper.read_slugs_file(args.discovered) if args.discovered and os.path.exists(args.discovered) \
            else None
        finalize(_read_reports(args.finalize), disc)
        return
    result = run(slugs, fetch=not args.offline, limit=args.limit, change_log=not args.no_change_log,
                 parts=args.parts)
    if args.report:
        os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
