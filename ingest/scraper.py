"""myScheme scraper: listing + sitemap -> Playwright -> raw cache (English + Hindi).

Discovery: list_slugs() pages through the public search listing (/api/apisetu/search/schemes, the
endpoint the /search page itself calls, no key or login) 100 schemes at a time and writes
data/all_slugs.jsonl (slug, name, state, ministry, category). The sitemap and seed list fill any gaps.

Scheme pages render with JavaScript, so each public scheme page is loaded in headless Chromium.
While the page renders, the scraper keeps the JSON the page itself fetches for its content
(scheme details, documents, FAQs) plus the rendered text. No keys are used anywhere.

Politeness: one page at a time, about one request per second, raw results cached on disk so a
re-run only fetches what is missing or stale. Only allowlisted government domains are fetched.

    python -m ingest.scraper --slugs pm-kisan,pmuy          # fetch two schemes (en + hi)
    python -m ingest.scraper --discover --limit 250          # listing + sitemap + seed list, first 250
    python -m ingest.scraper --list-only                     # refresh data/all_slugs.jsonl, counts per state
    python -m ingest.scraper --tags                          # official eligibility tags -> data/scheme_tags.json

Fetch modes: "json" (default) requests the same public JSON a scheme page loads (details, documents, FAQs)
over plain HTTP, ~3 s per scheme; "render" loads each page in headless Chromium (slower; the old path).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from collections import Counter
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from backend.core.states import normalise_state

BASE = "https://www.myscheme.gov.in"
SITEMAP = f"{BASE}/sitemap.xml"
RAW_DIR = os.path.join("data", "raw", "myscheme")
SEED_FILE = os.path.join(os.path.dirname(__file__), "seed_slugs.txt")
SEARCH_API = f"{BASE}/api/apisetu/search/schemes"   # the listing the /search page calls
ALL_SLUGS_FILE = os.path.join("data", "all_slugs.jsonl")
LISTING_PAGE_SIZE = 100
# The default "Relevance" order is not stable across pages (deep paging repeats some schemes and skips
# others: 5,070 of 5,204 in Nov 2026); name order is.
LISTING_SORT = "schemename-asc"
LISTING_COMPLETE_SHARE = 0.99   # listing counts as complete at >= 99% of the site's reported total
ALLOWED = ("myscheme.gov.in",)          # pages we fetch
ALLOWED_SUFFIXES = (".gov.in", ".nic.in")  # links we keep as sources
DELAY_S = 3.0          # the site throttles faster crawls ("Something went wrong")
BACKOFF_S = 60.0
MAX_CONSECUTIVE_ERRORS = 5
UA = "HaqdarAI-research-scraper/0.1 (+https://github.com/ajain023-tech/Haqdar-AI)"

# Content endpoints the scheme page calls while rendering; we keep their bodies.
CONTENT_PATTERNS = {
    "scheme": re.compile(r"/api/apisetu/schemes\?slug="),
    "documents": re.compile(r"/api/apisetu/schemes/[0-9a-f]+/documents"),
    "faqs": re.compile(r"/api/apisetu/schemes/[0-9a-f]+/faqs"),
}


def allowed_url(url: str, fetch: bool = True) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if fetch:
        return any(host == d or host.endswith("." + d) for d in ALLOWED)
    return host.endswith(ALLOWED_SUFFIXES) or any(host == d or host.endswith("." + d) for d in ALLOWED)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ------------------------------------------------------------------ discovery
def sitemap_slugs(client: httpx.Client) -> List[str]:
    """Scheme slugs listed in the sitemap index (and its child sitemaps)."""
    slugs: List[str] = []
    try:
        idx = client.get(SITEMAP).text
    except httpx.HTTPError:
        return slugs
    maps = re.findall(r"<loc>([^<]+\.xml)</loc>", idx) or [SITEMAP]
    for m in dict.fromkeys(maps):
        if not allowed_url(m):
            continue
        try:
            body = client.get(m).text
        except httpx.HTTPError:
            continue
        slugs += re.findall(r"<loc>https://www\.myscheme\.gov\.in/schemes/([^<\"/?#]+)</loc>", body)
        time.sleep(DELAY_S)
    return list(dict.fromkeys(slugs))


def seed_slugs() -> List[str]:
    if not os.path.exists(SEED_FILE):
        return []
    with open(SEED_FILE, encoding="utf-8") as fh:
        return [s.strip() for s in fh if s.strip() and not s.startswith("#")]


def listing_record(fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One search hit -> {slug, name, state, states, level, ministry, department, categories, close_date}.

    `state` is "ALL" for central schemes, else the canonical name of the (first) state; `states` keeps all.
    """
    slug = (fields.get("slug") or "").strip()
    if not slug:
        return None
    raw_states = [x for x in fields.get("beneficiaryState") or [] if isinstance(x, str) and x.strip()]
    central = (fields.get("level") or "").lower() == "central" or not raw_states or \
        any(x.strip().lower() == "all" for x in raw_states)
    states = ["ALL"] if central else list(dict.fromkeys(normalise_state(x.strip()) for x in raw_states))
    return {
        "slug": slug, "name": fields.get("schemeName"), "state": states[0], "states": states,
        "level": fields.get("level"), "ministry": fields.get("nodalMinistryName"),
        "department": fields.get("nodalDepartmentName"), "categories": fields.get("schemeCategory") or [],
        "close_date": fields.get("schemeCloseDate"),
        "short_title": fields.get("schemeShortTitle"), "tags": fields.get("tags") or [],
        "brief": fields.get("briefDescription"), "scheme_for": fields.get("schemeFor"),
        # structured eligibility filter myScheme itself uses (age ranges per group): free criteria hint
        "filters": {"age": fields["age"]} if isinstance(fields.get("age"), dict) else {},
    }


def fetch_listing(client: httpx.Client, page_size: int = LISTING_PAGE_SIZE, delay_s: Optional[float] = None,
                  backoff_s: Optional[float] = None, max_errors: int = MAX_CONSECUTIVE_ERRORS,
                  log: Callable[[str], None] = print,
                  sleep: Optional[Callable[[float], None]] = None) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Every scheme in the myScheme search listing, one page of `page_size` at a time -> (records, site total).

    Same politeness as page fetching: `delay_s` between pages, `backoff_s` after an error, and stop after
    `max_errors` errors in a row (what was collected so far is returned).
    """
    delay_s = DELAY_S if delay_s is None else delay_s
    backoff_s = BACKOFF_S if backoff_s is None else backoff_s
    sleep = sleep or time.sleep
    out: List[Dict[str, Any]] = []
    seen = set()
    start, total, errors, received = 0, None, 0, 0
    while total is None or start < total:
        params = {"lang": "en", "q": "[]", "keyword": "", "sort": LISTING_SORT, "from": start, "size": page_size}
        try:
            r = client.get(SEARCH_API, params=params)
            r.raise_for_status()
            body = r.json()
            if str(body.get("statusCode", "200")) != "200" or body.get("status") not in (None, "Success"):
                raise ValueError(f"listing error: {body.get('errorDescription') or body.get('status')}")
            hits = body["data"]["hits"]
            total = int(hits["page"]["total"])
            items = hits["items"] or []
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            errors += 1
            log(f"  listing page from={start} failed ({type(exc).__name__}: {exc}); error {errors}/{max_errors}")
            if errors >= max_errors:
                log("  listing: too many errors in a row; stopping with what we have")
                break
            sleep(backoff_s)
            continue
        errors = 0
        if not items:
            break
        received += len(items)
        for it in items:
            rec = listing_record(it.get("fields") or {})
            if rec and rec["slug"] not in seen:
                seen.add(rec["slug"])
                out.append(rec)
        start += len(items)
        if start < total:
            sleep(delay_s)
    log(f"listing: {len(out)} schemes (site total {total}; {received - len(out)} repeats skipped)")
    return out, total


def list_slugs(client: httpx.Client, **kwargs: Any) -> List[Dict[str, Any]]:
    """fetch_listing() without the site total."""
    return fetch_listing(client, **kwargs)[0]


def write_listing(records: List[Dict[str, Any]], path: str = ALL_SLUGS_FILE) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)  # never leave a half-written listing behind


def read_listing(path: str = ALL_SLUGS_FILE) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def state_counts(records: Iterable[Dict[str, Any]]) -> Counter:
    return Counter(r.get("state") or "ALL" for r in records)


def discover_all(client: httpx.Client, listing_path: str = ALL_SLUGS_FILE, log: Callable[[str], None] = print
                 ) -> Tuple[List[str], List[Dict[str, Any]], bool]:
    """-> (slugs, listing records, complete).

    Listing first (refreshes `listing_path`; the last good copy is used if the site is down), then the
    sitemap, then the seed list (slugs from the public HF dump) for anything the others lack.
    `complete` is True only when tonight's listing returned (nearly) every scheme the site reports, which
    is what makes "absent from discovery = removed" safe to act on.
    """
    records, total = fetch_listing(client, log=log)
    complete = bool(records and total and len(records) >= LISTING_COMPLETE_SHARE * total)
    if records:
        write_listing(records, listing_path)
    else:
        records = read_listing(listing_path)
        log(f"listing unavailable; using {len(records)} schemes from {listing_path}")
    slugs = list(dict.fromkeys([r["slug"] for r in records] + sitemap_slugs(client) + seed_slugs()))
    return slugs, records, complete


def discover(client: httpx.Client, listing_path: str = ALL_SLUGS_FILE,
             log: Callable[[str], None] = print) -> List[str]:
    return discover_all(client, listing_path, log)[0]


def read_slugs_file(path: str) -> List[str]:
    """One slug per line; blank lines and # comments ignored."""
    with open(path, encoding="utf-8") as fh:
        return [s.strip() for s in fh if s.strip() and not s.lstrip().startswith("#")]


# ------------------------------------------------------------------ official eligibility tags
SEARCH_PAGE = f"{BASE}/search"
LIST_API = "/api/apisetu/search/schemes?lang=en&q=%5B%5D&keyword=&sort=" + LISTING_SORT + "&from={start}&size={size}"
LIST_PAGE_SIZE = LISTING_PAGE_SIZE
JSON_DELAY_S = 1.0     # gap between JSON requests (each scheme = 3 small requests)


_FETCH_JS = """async (u) => {
    try {
        const r = await fetch(u, {headers: {accept: "application/json"}, signal: AbortSignal.timeout(30000)});
        return {status: r.status, body: await r.text()};
    } catch (e) { return {status: 0, body: ""}; }   // timeout / network drop -> treated as an error
}"""


class _Page:
    """Stand-in for the old Playwright page: `evaluate(_FETCH_JS, path)` -> {"status", "body"} over plain HTTP."""

    def __init__(self) -> None:
        self._c = httpx.Client(base_url=BASE, timeout=30.0, follow_redirects=True,
                               headers={"User-Agent": UA, "Accept": "application/json", "Referer": SEARCH_PAGE})

    def evaluate(self, _js: str, path: str) -> Dict[str, Any]:
        try:
            r = self._c.get(path)
            return {"status": r.status_code, "body": r.text}
        except httpx.HTTPError:
            return {"status": 0, "body": ""}

    def close(self) -> None:
        self._c.close()


TAGS_FILE = os.path.join("data", "scheme_tags.json")
# Facets whose values say who a scheme is for ("All" / "No" / "Both" mean no condition, so they're skipped).
TAG_FACETS = ["gender", "caste", "residence", "minority", "disability", "maritalStatus", "isBpl",
              "isEconomicDistress", "isGovEmployee", "employmentStatus", "isStudent", "occupation",
              "benefitTypes", "applicationMode", "dbtScheme"]
NO_CONDITION = {"all", "no", "both"}


def list_tags(delay_s: float = DELAY_S, log=print, page_size: int = LIST_PAGE_SIZE) -> Dict[str, Dict[str, List[str]]]:
    """myScheme's own eligibility tags per scheme: for each facet value, page through the filtered listing.

    -> {slug: {"gender": ["Female"], "occupation": ["Farmer"], ...}}, saved to data/scheme_tags.json.
    ~100 requests; these tags become free, official criteria (see ingest.criteria.criteria_from_tags).
    """
    from urllib.parse import quote
    tags: Dict[str, Dict[str, List[str]]] = {}
    page = _Page()
    if True:
        first = json.loads(page.evaluate(_FETCH_JS, LIST_API.format(start=0, size=1))["body"])["data"]
        facets = {f["identifier"]: [e["label"] for e in f["entries"]] for f in first["facets"]}
        for ident in TAG_FACETS:
            for value in facets.get(ident, []):
                if str(value).lower() in NO_CONDITION:
                    continue
                q = quote(json.dumps([{"identifier": ident, "value": value}]))
                start, total, errors = 0, None, 0
                while total is None or start < total:
                    url = LIST_API.format(start=start, size=page_size).replace("q=%5B%5D", f"q={q}")
                    try:
                        hits = json.loads(page.evaluate(_FETCH_JS, url)["body"])["data"]["hits"]
                    except Exception:  # noqa: BLE001
                        errors += 1
                        if errors >= MAX_CONSECUTIVE_ERRORS:
                            break
                        time.sleep(BACKOFF_S)
                        continue
                    total = hits["page"]["total"]
                    for it in hits["items"]:
                        slug = (it.get("fields") or {}).get("slug")
                        if slug:
                            vals = tags.setdefault(slug, {}).setdefault(ident, [])
                            if value not in vals:
                                vals.append(value)
                    start += page_size
                    time.sleep(delay_s)
                log(f"  tags: {ident}={value}: {total}")
        page.close()
    os.makedirs(os.path.dirname(TAGS_FILE), exist_ok=True)
    with open(TAGS_FILE, "w", encoding="utf-8") as fh:
        json.dump(tags, fh, ensure_ascii=False)
    return tags


def load_tags() -> Dict[str, Dict[str, List[str]]]:
    if not os.path.exists(TAGS_FILE):
        return {}
    with open(TAGS_FILE, encoding="utf-8") as fh:
        return json.load(fh)


def load_listing(path: str = ALL_SLUGS_FILE) -> Dict[str, Dict[str, Any]]:
    """slug -> listing record, from the last listing run ({} if it never ran)."""
    return {r["slug"]: r for r in read_listing(path)}


def listing_state(rec: Dict[str, Any]) -> str:
    """'ALL' for a central scheme, else the canonical name of the (first) state it serves."""
    return rec.get("state") or "ALL"


# ------------------------------------------------------------------ fetching
@dataclass
class RawPage:
    slug: str
    lang: str
    source_url: str
    fetched_at: str
    status: str                     # ok | not_found | error
    content: Dict[str, Any]         # scheme / documents / faqs JSON bodies
    text: str                       # rendered page text (fallback parser input)
    links: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


def raw_path(slug: str, lang: str) -> str:
    return os.path.join(RAW_DIR, f"{slug}.{lang}.json")


def load_raw(slug: str, lang: str) -> Optional[Dict[str, Any]]:
    path = raw_path(slug, lang)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_raw(page: RawPage) -> None:
    os.makedirs(RAW_DIR, exist_ok=True)
    with open(raw_path(page.slug, page.lang), "w", encoding="utf-8") as fh:
        json.dump(page.to_dict(), fh, ensure_ascii=False)


class Scraper:
    """One headless browser, one page at a time."""

    def __init__(self, delay_s: float = DELAY_S, timeout_ms: int = 45000) -> None:
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self._ctx = self._browser.new_context(user_agent=UA, locale="en-IN")
        self.delay_s = delay_s
        self.timeout_ms = timeout_ms
        self._last = 0.0

    def close(self) -> None:
        self._ctx.close()
        self._browser.close()
        self._pw.stop()

    def __enter__(self) -> "Scraper":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _wait_turn(self) -> None:
        gap = time.time() - self._last
        if gap < self.delay_s:
            time.sleep(self.delay_s - gap)
        self._last = time.time()

    def fetch(self, slug: str, lang: str = "en") -> RawPage:
        url = f"{BASE}/schemes/{slug}" if lang == "en" else f"{BASE}/{lang}/schemes/{slug}"
        assert allowed_url(url)
        self._wait_turn()
        content: Dict[str, Any] = {}
        page = self._ctx.new_page()

        def on_response(resp) -> None:
            for key, pat in CONTENT_PATTERNS.items():
                if pat.search(resp.url) and resp.status == 200:
                    try:
                        content[key] = resp.json()
                    except Exception:  # noqa: BLE001 - non-JSON body; the rendered text still counts
                        pass

        page.on("response", on_response)
        try:
            page.goto(url, wait_until="networkidle", timeout=self.timeout_ms)
            text = page.inner_text("body")
            links = [h for h in page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
                     if allowed_url(h, fetch=False)]
            scheme = content.get("scheme") or {}
            found = bool((scheme.get("data") or {}).get(lang) or (scheme.get("data") or {}).get("en"))
            status = "ok" if found else ("not_found" if "not found" in text.lower() else "error")
        except Exception as exc:  # noqa: BLE001
            text, links, status = f"{type(exc).__name__}: {exc}", [], "error"
        finally:
            page.close()
        return RawPage(slug, lang, url, now_iso(), status, content, text, sorted(set(links)))


class JsonScraper:
    """Requests the same public JSON a scheme page loads (details, documents, FAQs). No browser, no keys.

    One request at a time, JSON_DELAY_S apart; 30 s timeout per request.
    """

    def __init__(self, delay_s: float = JSON_DELAY_S) -> None:
        self._client = httpx.Client(base_url=BASE, timeout=30.0, follow_redirects=True,
                                    headers={"User-Agent": UA, "Accept": "application/json",
                                             "Referer": SEARCH_PAGE})
        self.delay_s = delay_s
        self._last = 0.0

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "JsonScraper":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _get(self, path: str) -> tuple:
        gap = time.time() - self._last
        if gap < self.delay_s:
            time.sleep(self.delay_s - gap)
        self._last = time.time()
        try:
            r = self._client.get(path)
        except httpx.HTTPError:
            return 0, None
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None

    def fetch(self, slug: str, lang: str = "en") -> RawPage:
        url = f"{BASE}/schemes/{slug}" if lang == "en" else f"{BASE}/{lang}/schemes/{slug}"
        content: Dict[str, Any] = {}
        status_code, body = self._get(f"/api/apisetu/schemes?slug={slug}&lang={lang}")
        data = (body or {}).get("data") if isinstance(body, dict) else None
        if not data or not (data.get(lang) or data.get("en")):
            status = "not_found" if status_code in (200, 404) and isinstance(body, dict) else "error"
            return RawPage(slug, lang, url, now_iso(), status, content, "", [])
        content["scheme"] = body
        sid = data.get("_id")
        if sid:
            for key in ("documents", "faqs"):
                code, b = self._get(f"/api/apisetu/schemes/{sid}/{key}?lang={lang}")
                if code == 200 and isinstance(b, dict):
                    content[key] = b
        links = sorted({r.get("url", "").strip() for r in
                        ((data.get(lang) or data.get("en") or {}).get("schemeContent") or {}).get("references") or []
                        if allowed_url((r.get("url") or "").strip(), fetch=False)})
        return RawPage(slug, lang, url, now_iso(), "ok", content, "", links)


def scrape(slugs: Iterable[str], langs: Iterable[str] = ("en",), max_age_hours: float = 20,
           log=print, mode: str = "json") -> Dict[str, int]:
    """Fetch every slug x lang unless a fresh copy is cached. Returns counts by status."""
    counts: Dict[str, int] = {}
    todo = []
    for slug in slugs:
        for lang in langs:
            cached = load_raw(slug, lang)
            if cached and cached.get("status") == "ok":
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(cached["fetched_at"])).total_seconds()
                if age < max_age_hours * 3600:
                    counts["cached"] = counts.get("cached", 0) + 1
                    continue
            todo.append((slug, lang))
    if not todo:
        return counts
    errors_in_a_row = 0
    with (JsonScraper() if mode == "json" else Scraper()) as s:
        for i, (slug, lang) in enumerate(todo, 1):
            page = s.fetch(slug, lang)
            if page.status == "error":
                time.sleep(BACKOFF_S)  # back off once, then retry this page
                page = s.fetch(slug, lang)
            if page.status == "error":
                errors_in_a_row += 1
                if not (load_raw(slug, lang) or {}).get("status") == "ok":
                    save_raw(page)  # never overwrite a good cached copy with an error page
            else:
                errors_in_a_row = 0
                save_raw(page)
            counts[page.status] = counts.get(page.status, 0) + 1
            if errors_in_a_row >= MAX_CONSECUTIVE_ERRORS:
                counts["stopped_early"] = len(todo) - i
                log(f"  {errors_in_a_row} errors in a row: the site is throttling us; stopping. "
                    f"Cached pages are kept, re-run later to continue.")
                break
            if i % 50 == 0:
                log(f"  fetched {i}/{len(todo)} {counts}")
    return counts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slugs", default="")
    ap.add_argument("--slugs-file", default="", help="file with one slug per line (# comments allowed)")
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--langs", default="en", help="en,hi also fetches the Hindi page (kept only if it has Hindi content)")
    ap.add_argument("--list-only", action="store_true",
                    help=f"page through the search listing, write {ALL_SLUGS_FILE}, print counts per state")
    ap.add_argument("--tags", action="store_true", help="crawl myScheme's eligibility tags into data/scheme_tags.json")
    ap.add_argument("--state", default="any", help="with --discover: central + this state's schemes (from the listing)")
    ap.add_argument("--mode", default="json", choices=["json", "render"],
                    help="json = the page's own JSON over HTTP (fast); render = headless Chromium")
    ap.add_argument("--max-age-hours", type=float, default=20)
    args = ap.parse_args()
    if args.tags:
        tags = list_tags()
        print(f"tags for {len(tags)} schemes -> {TAGS_FILE}")
        return
        with httpx.Client(timeout=30, headers={"User-Agent": UA}) as c:
            records = list_slugs(c)
        if not records:
            raise SystemExit("listing returned nothing; kept the existing file")
        write_listing(records)
        counts = state_counts(records)
        print(f"{len(records)} schemes written to {ALL_SLUGS_FILE}")
        print(f"  {'ALL (central)':<45} {counts.pop('ALL', 0):>5}")
        for state, n in counts.most_common():
            print(f"  {state:<45} {n:>5}")
        return
    if args.slugs_file:
        slugs = read_slugs_file(args.slugs_file)
    elif args.slugs:
        slugs = args.slugs.split(",")
    else:
        with httpx.Client(timeout=30, headers={"User-Agent": UA}) as c:
            slugs = discover(c)
        if args.state.lower() != "any":
            want = normalise_state(args.state)
            states = {s: listing_state(r) for s, r in load_listing().items()}
            slugs = [s for s in slugs if states.get(s) in ("ALL", want)]
    if args.limit:
        slugs = slugs[:args.limit]
    print(f"{len(slugs)} schemes to check")
    extra: Dict[str, Any] = {}   # only non-defaults, so scrape() stand-ins with the old signature still work
    if args.max_age_hours != 20:
        extra["max_age_hours"] = args.max_age_hours
    if args.mode != "json":
        extra["mode"] = args.mode
    print(scrape(slugs, args.langs.split(","), **extra))


if __name__ == "__main__":
    main()
