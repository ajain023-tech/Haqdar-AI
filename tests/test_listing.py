"""Slug discovery from the myScheme search listing. No network: a saved real response + httpx.MockTransport."""
import copy
import json
import os

import httpx
import pytest

from ingest import scraper

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "myscheme_search_page0.json")


@pytest.fixture()
def page0():
    with open(FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


def _paged(page0, total):
    """Serve `total` schemes: the 10 real hits, repeated with suffixed slugs for later pages."""
    base = page0["data"]["hits"]["items"]
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path != "/api/apisetu/search/schemes":
            return httpx.Response(404, text="")
        start, size = int(req.url.params["from"]), int(req.url.params["size"])
        calls.append((start, size))
        items = []
        for i in range(start, min(start + size, total)):
            it = copy.deepcopy(base[i % len(base)])
            if i >= len(base):
                it["fields"]["slug"] += f"-{i}"
            items.append(it)
        body = copy.deepcopy(page0)
        body["data"]["hits"]["items"] = items
        body["data"]["hits"]["page"].update({"from": str(start), "size": str(size), "total": str(total)})
        return httpx.Response(200, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def test_list_slugs_pages_through_everything(page0):
    client, calls = _paged(page0, total=25)
    client_sorts = set()
    client.event_hooks["request"] = [lambda req: client_sorts.add(req.url.params["sort"])]
    sleeps = []
    recs = scraper.list_slugs(client, page_size=10, sleep=sleeps.append, log=lambda *_: None)
    assert len(recs) == 25 and len({r["slug"] for r in recs}) == 25
    assert calls == [(0, 10), (10, 10), (20, 10)]
    assert client_sorts == {scraper.LISTING_SORT}  # stable order: deep pages neither repeat nor skip
    assert sleeps == [scraper.DELAY_S] * 2  # polite gap between pages, none after the last


def test_listing_record_fields_from_real_hit(page0):
    recs = [scraper.listing_record(it["fields"]) for it in page0["data"]["hits"]["items"]]
    by_slug = {r["slug"]: r for r in recs}
    rtif = by_slug["rtif"]
    assert rtif["state"] == "ALL" and rtif["states"] == ["ALL"] and rtif["level"] == "Central"
    assert rtif["name"] == "Right To Information Fellowship" and rtif["ministry"].startswith("Ministry Of Personnel")
    assert rtif["categories"] == ["Education & Learning"]
    # myScheme's mixed spelling becomes the canonical one
    assert by_slug["psw"]["state"] == "Dadra And Nagar Haveli And Daman And Diu"
    assert by_slug["pcardbpt"]["state"] == "Tamil Nadu"


def test_listing_record_multi_state_and_missing_slug():
    rec = scraper.listing_record({"slug": "x", "level": "State", "beneficiaryState": ["Jammu and Kashmir", "Ladakh"]})
    assert rec["state"] == "Jammu And Kashmir" and rec["states"] == ["Jammu And Kashmir", "Ladakh"]
    assert scraper.listing_record({"schemeName": "no slug"}) is None


def test_list_slugs_stops_after_max_errors():
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(500, text="Something went wrong")))
    sleeps = []
    assert scraper.list_slugs(client, sleep=sleeps.append, log=lambda *_: None) == []
    assert sleeps == [scraper.BACKOFF_S] * (scraper.MAX_CONSECUTIVE_ERRORS - 1)


def test_list_slugs_recovers_from_one_error(page0):
    state = {"n": 0}

    def handler(req):
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(200, json={"status": "Failed", "statusCode": "500", "errorDescription": "busy"})
        body = copy.deepcopy(page0)
        body["data"]["hits"]["page"]["total"] = "10"
        return httpx.Response(200, json=body)

    sleeps = []
    recs = scraper.list_slugs(httpx.Client(transport=httpx.MockTransport(handler)), sleep=sleeps.append,
                              log=lambda *_: None)
    assert len(recs) == 10 and sleeps == [scraper.BACKOFF_S]


def test_listing_file_roundtrip_and_counts(tmp_path, page0):
    recs = [scraper.listing_record(it["fields"]) for it in page0["data"]["hits"]["items"]]
    path = str(tmp_path / "all_slugs.jsonl")
    scraper.write_listing(recs, path)
    assert scraper.read_listing(path) == recs
    counts = scraper.state_counts(recs)
    assert counts["ALL"] == 7 and counts["Assam"] == 1 and sum(counts.values()) == 10


def test_discover_merges_listing_sitemap_and_seed(tmp_path, page0, monkeypatch):
    monkeypatch.setattr(scraper, "DELAY_S", 0)
    monkeypatch.setattr(scraper, "seed_slugs", lambda: ["rtif", "seed-only"])
    client, _ = _paged(page0, total=10)
    path = str(tmp_path / "all_slugs.jsonl")
    slugs = scraper.discover(client, listing_path=path, log=lambda *_: None)
    assert slugs[:10] == [it["fields"]["slug"] for it in page0["data"]["hits"]["items"]]
    assert slugs[-1] == "seed-only" and slugs.count("rtif") == 1
    assert len(scraper.read_listing(path)) == 10  # listing written for the next run


def test_discover_uses_last_good_listing_when_site_is_down(tmp_path, page0, monkeypatch):
    monkeypatch.setattr(scraper, "DELAY_S", 0)
    monkeypatch.setattr(scraper, "BACKOFF_S", 0)
    monkeypatch.setattr(scraper, "seed_slugs", lambda: [])
    path = str(tmp_path / "all_slugs.jsonl")
    scraper.write_listing([{"slug": "cached-one", "state": "Bihar"}], path)
    down = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503, text="")))
    assert scraper.discover(down, listing_path=path, log=lambda *_: None) == ["cached-one"]
    assert scraper.read_listing(path) == [{"slug": "cached-one", "state": "Bihar"}]  # not overwritten
