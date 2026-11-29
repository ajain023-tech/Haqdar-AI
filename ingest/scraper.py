"""myScheme scraper: listing crawl -> Playwright -> raw cache (English + Hindi).

myScheme pages render with JavaScript, so each public scheme page is loaded in headless Chromium.
While the page renders, the scraper keeps the JSON the page itself fetches for its content
(scheme details, documents, FAQs) plus the rendered text. Nothing is called directly, no keys are used.

Politeness: one page at a time, about one request per second, raw results cached on disk so a
re-run only fetches what is missing or stale. Only allowlisted government domains are fetched.

    python -m ingest.scraper --list                          # crawl the search listing -> data/all_slugs.jsonl
    python -m ingest.scraper --slugs pm-kisan,pmuy          # fetch two schemes
    python -m ingest.scraper --discover --limit 250          # every known slug, first 250
    python -m ingest.scraper --discover --state Bihar        # central + one state's schemes

Two fetch modes. "json" (default) opens one myScheme page and, from inside it, requests the same
same-origin JSON the scheme page itself loads (details, documents, FAQs): ~4 s per scheme, no rendering.
"render" loads each scheme page in the browser and keeps what it fetched (slower; the old path).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

import httpx

BASE = "https://www.myscheme.gov.in"
SITEMAP = f"{BASE}/sitemap.xml"
RAW_DIR = os.path.join("data", "raw", "myscheme")
SEED_FILE = os.path.join(os.path.dirname(__file__), "seed_slugs.txt")
LISTING_FILE = os.path.join("data", "all_slugs.jsonl")
SEARCH_PAGE = f"{BASE}/search"
LIST_API = "/api/apisetu/search/schemes?lang=en&q=%5B%5D&keyword=&sort=&from={start}&size={size}"
LIST_PAGE_SIZE = 100
JSON_DELAY_S = 1.0     # gap between JSON requests (each scheme = 3 small requests)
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


def listing_item(fields: Dict[str, Any]) -> Dict[str, Any]:
    """One search-listing hit -> the fields we keep (slug, name, state, level, categories, structured filters)."""
    states = [s for s in fields.get("beneficiaryState") or [] if isinstance(s, str)]
    level = fields.get("level") or ""
    return {
        "slug": fields.get("slug"),
        "name": fields.get("schemeName"),
        "short_title": fields.get("schemeShortTitle"),
        "level": level,
        "states": states,
        "ministry": fields.get("nodalMinistryName"),
        "department": fields.get("nodalDepartmentName"),
        "categories": fields.get("schemeCategory") or [],
        "tags": fields.get("tags") or [],
        "brief": fields.get("briefDescription"),
        "close_date": fields.get("schemeCloseDate"),
        "scheme_for": fields.get("schemeFor"),
        # structured eligibility filters myScheme itself uses (age, gender, caste, ...): free criteria hints
        "filters": {k: v for k, v in fields.items() if k in LISTING_FILTER_KEYS},
    }


LISTING_FILTER_KEYS = {"age", "gender", "caste", "maritalStatus", "residence", "minority", "disability",
                       "isBpl", "isStudent", "occupation", "employmentStatus", "isGovEmployee",
                       "isEconomicDistress", "educationLevel", "familyIncome", "income"}


def list_all(delay_s: float = DELAY_S, log=print, page_size: int = LIST_PAGE_SIZE) -> List[Dict[str, Any]]:
    """Page through myScheme's search listing (the JSON the /search page loads) -> every scheme.

    About 53 requests of 100 for ~5,200 schemes; takes a few minutes. Saved to data/all_slugs.jsonl.
    """
    out: Dict[str, Dict[str, Any]] = {}
    page = _Page()
    if True:
        start, total, errors = 0, None, 0
        while total is None or start < total:
            r = page.evaluate(_FETCH_JS, LIST_API.format(start=start, size=page_size))
            try:
                hits = json.loads(r["body"])["data"]["hits"]
            except Exception:  # noqa: BLE001 - throttled or changed; back off and retry
                errors += 1
                if errors >= MAX_CONSECUTIVE_ERRORS:
                    log(f"  listing: {errors} errors in a row at {start}; stopping with {len(out)} schemes")
                    break
                time.sleep(BACKOFF_S)
                continue
            errors = 0
            total = hits["page"]["total"]
            for it in hits["items"]:
                item = listing_item(it.get("fields") or {})
                if item["slug"]:
                    out[item["slug"]] = item
            start += page_size
            log(f"  listing: {len(out)}/{total}")
            time.sleep(delay_s)
        if total and len(out) < total:
            # Unfiltered paging repeats some hits and skips others; per-state pages fill the gap.
            from urllib.parse import quote
            states = [e["label"] for f in json.loads(page.evaluate(_FETCH_JS, LIST_API.format(start=0, size=1))["body"])
                      ["data"]["facets"] if f["identifier"] == "beneficiaryState" for e in f["entries"]]
            for st in states:
                q = quote(json.dumps([{"identifier": "beneficiaryState", "value": st}]))
                start, sub_total = 0, None
                while sub_total is None or start < sub_total:
                    url = LIST_API.format(start=start, size=page_size).replace("q=%5B%5D", f"q={q}")
                    try:
                        hits = json.loads(page.evaluate(_FETCH_JS, url)["body"])["data"]["hits"]
                    except Exception:  # noqa: BLE001
                        time.sleep(BACKOFF_S)
                        break
                    sub_total = hits["page"]["total"]
                    for it in hits["items"]:
                        item = listing_item(it.get("fields") or {})
                        if item["slug"] and item["slug"] not in out:
                            out[item["slug"]] = item
                    start += page_size
                    time.sleep(delay_s)
                log(f"  listing by state: {st}: {len(out)}/{total}")
        page.close()
    items = list(out.values())
    os.makedirs(os.path.dirname(LISTING_FILE), exist_ok=True)
    with open(LISTING_FILE, "w", encoding="utf-8") as fh:
        for it in items:
            fh.write(json.dumps(it, ensure_ascii=False) + "\n")
    return items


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


def load_listing() -> Dict[str, Dict[str, Any]]:
    """slug -> listing item, from the last `list_all` run ({} if it never ran)."""
    if not os.path.exists(LISTING_FILE):
        return {}
    out = {}
    with open(LISTING_FILE, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                it = json.loads(line)
                out[it["slug"]] = it
    return out


def listing_state(item: Dict[str, Any]) -> str:
    """'ALL' for a central scheme, else the (first) state it serves."""
    if (item.get("level") or "").lower() != "state":
        return "ALL"
    states = [s for s in item.get("states") or [] if s and s.lower() != "all"]
    return states[0] if states else "ALL"


def discover(client: Optional[httpx.Client] = None, state: Optional[str] = None,
             refresh_listing: bool = False) -> List[str]:
    """Every scheme slug we know: the search listing (crawled if missing), then sitemap + seed list.

    `state` keeps central schemes plus that state's ("any"/None = everything). Central first, so a run
    cut short still covers the schemes that apply everywhere.
    """
    listing = load_listing()
    if refresh_listing or not listing:
        try:
            listing = {it["slug"]: it for it in list_all()}
        except Exception as exc:  # noqa: BLE001 - fall back to what we have
            print(f"  listing crawl failed ({type(exc).__name__}); using sitemap + seed list")
    want = (state or "any").lower()
    picked = [it for it in listing.values()
              if want == "any" or listing_state(it) in ("ALL", state)]
    picked.sort(key=lambda it: (listing_state(it) != "ALL", -(STATE_PRIORITY.get(listing_state(it), 0)),
                                listing_state(it), it["slug"]))
    extra: List[str] = []
    if client is not None:
        extra += sitemap_slugs(client)
    extra += seed_slugs()
    # Slugs only the seed list knows are kept unless a state filter is on (we can't tell their state).
    tail = [] if want != "any" and listing else extra
    return list(dict.fromkeys([it["slug"] for it in picked] + tail))


# Most populous states first after central schemes (fetch order only).
STATE_PRIORITY = {s: 100 - i for i, s in enumerate([
    "Uttar Pradesh", "Maharashtra", "Bihar", "West Bengal", "Madhya Pradesh", "Tamil Nadu", "Rajasthan",
    "Karnataka", "Gujarat", "Andhra Pradesh", "Odisha", "Telangana", "Kerala", "Jharkhand", "Assam", "Punjab",
    "Chhattisgarh", "Haryana", "Delhi", "Jammu and Kashmir", "Uttarakhand", "Himachal Pradesh"])}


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
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--langs", default="en", help="en,hi also fetches the Hindi page (kept only if it has Hindi content)")
    ap.add_argument("--list", action="store_true", help="crawl the search listing into data/all_slugs.jsonl")
    ap.add_argument("--tags", action="store_true", help="crawl myScheme's eligibility tags into data/scheme_tags.json")
    ap.add_argument("--state", default="any", help="with --discover: central + this state's schemes")
    ap.add_argument("--mode", default="json", choices=["json", "render"])
    ap.add_argument("--max-age-hours", type=float, default=20)
    args = ap.parse_args()
    if args.list:
        items = list_all()
        print(f"{len(items)} schemes listed -> {LISTING_FILE}")
        return
    if args.tags:
        tags = list_tags()
        print(f"tags for {len(tags)} schemes -> {TAGS_FILE}")
        return
    if args.slugs:
        slugs = args.slugs.split(",")
    else:
        slugs = discover(state=args.state)
    if args.limit:
        slugs = slugs[:args.limit]
    print(f"{len(slugs)} schemes to check")
    print(scrape(slugs, args.langs.split(","), max_age_hours=args.max_age_hours, mode=args.mode))


if __name__ == "__main__":
    main()
