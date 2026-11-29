"""Batched nightly refresh: plan -> groups -> finalize. No network, in-memory store."""
import json
import os

import pytest

from backend.rag.store import MemoryStore
from ingest import refresh, scraper

LISTING = (
    [{"slug": f"c{i}", "state": "ALL"} for i in range(5)]
    + [{"slug": f"guj{i}", "state": "Gujarat"} for i in range(6)]
    + [{"slug": f"bih{i}", "state": "Bihar"} for i in range(3)]
    + [{"slug": f"goa{i}", "state": "Goa"} for i in range(4)]
)
ALL_SLUGS = [r["slug"] for r in LISTING] + ["seed-only-1", "seed-only-2"]


def test_read_slugs_file_skips_blanks_and_comments(tmp_path):
    p = tmp_path / "g.txt"
    p.write_text("# group 0\npm-kisan\n\n  pmuy \n#x\n", encoding="utf-8")
    assert scraper.read_slugs_file(str(p)) == ["pm-kisan", "pmuy"]


def test_order_central_first_then_states_by_size_then_unknown():
    shuffled = ["bih0", "seed-only-1", "goa0", "c1", "guj0", "c0", "bih1"]
    assert refresh.order_slugs(shuffled, LISTING) == ["c1", "c0", "guj0", "goa0", "bih0", "bih1", "seed-only-1"]


def test_rotation_bucket_is_stable():
    assert refresh.rotation_bucket("pm-kisan") == refresh.rotation_bucket("pm-kisan")
    assert {refresh.rotation_bucket(s) for s in ALL_SLUGS} <= {0, 1, 2}


def test_plan_central_every_night_states_every_third_night():
    nights = [sum(refresh.plan_groups(ALL_SLUGS, LISTING, day=d, group_size=1000), []) for d in range(3)]
    central = {f"c{i}" for i in range(5)}
    for night in nights:
        assert central <= set(night)
        assert night[:5] == [f"c{i}" for i in range(5)]  # central first
    others = [s for s in ALL_SLUGS if s not in central]
    for s in others:  # every state / unknown scheme in exactly one of the 3 nights
        assert sum(s in n for n in nights) == 1
    assert set().union(*nights) == set(ALL_SLUGS)


def test_plan_rotations_1_is_everything_nightly_and_groups_are_capped():
    groups = refresh.plan_groups(ALL_SLUGS, LISTING, day=0, rotations=1, group_size=7)
    assert [len(g) for g in groups] == [7, 7, 6]
    assert sum(groups, []) == refresh.order_slugs(ALL_SLUGS, LISTING)


def test_plan_writes_groups_matrix_and_discovered_only_if_complete(tmp_path):
    out = str(tmp_path / "groups")
    groups = refresh.plan(out, rotations=1, group_size=10, log=lambda *_: None,
                          discover_fn=lambda: (ALL_SLUGS, LISTING, True))
    assert json.load(open(os.path.join(out, "matrix.json"))) == list(range(len(groups))) == [0, 1]
    assert scraper.read_slugs_file(os.path.join(out, "group_0.txt")) == groups[0]
    assert scraper.read_slugs_file(os.path.join(out, "discovered.txt")) == ALL_SLUGS

    refresh.plan(out, rotations=1, log=lambda *_: None, discover_fn=lambda: (ALL_SLUGS, LISTING, False))
    assert not os.path.exists(os.path.join(out, "discovered.txt"))  # stale list removed, not reused


def test_plan_with_explicit_slugs_is_one_group_without_absence_marking(tmp_path):
    out = str(tmp_path / "groups")
    assert refresh.plan(out, ["pm-kisan", "pmuy"], log=lambda *_: None) == [["pm-kisan", "pmuy"]]
    assert not os.path.exists(os.path.join(out, "discovered.txt"))


@pytest.fixture()
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "RAW_DIR", str(tmp_path / "raw"))
    os.makedirs(scraper.RAW_DIR)
    from tests.test_ingest import raw_page
    for slug in ("pm-kisan", "other"):
        with open(os.path.join(scraper.RAW_DIR, f"{slug}.en.json"), "w", encoding="utf-8") as fh:
            json.dump(raw_page(slug=slug), fh)
    return scraper.RAW_DIR


def test_group_run_writes_no_change_log_and_finalize_writes_one(raw_dir):
    store = MemoryStore()
    r1 = refresh.run(["pm-kisan"], store=store, fetch=False, change_log=False, log=lambda *_: None)
    r2 = refresh.run(["other"], store=store, fetch=False, change_log=False, log=lambda *_: None)
    assert store.recent_updates(5) == []
    out = refresh.finalize([r1, r2], store=store, log=lambda *_: None)
    assert out["added"] == 2
    rows = store.recent_updates(5)
    assert len(rows) == 1 and rows[0]["details"]["groups"] == 2
    assert sorted(rows[0]["details"]["new"]) == ["other", "pm-kisan"]


def test_finalize_marks_absent_schemes_inactive_only_with_discovery(raw_dir):
    store = MemoryStore()
    rep = refresh.run(["pm-kisan", "other"], store=store, fetch=False, change_log=False, log=lambda *_: None)
    refresh.finalize([rep], discovered=None, store=store, log=lambda *_: None)
    assert store.get_scheme("other")["status"] == "active"  # no complete discovery: nothing assumed gone
    out = refresh.finalize([], discovered=["pm-kisan"], store=store, log=lambda *_: None)
    assert out["inactive"] == 1 and store.get_scheme("other")["status"] == "inactive"
    assert store.get_scheme("pm-kisan")["status"] == "active"


def test_cli_group_and_finalize_roundtrip(raw_dir, tmp_path, monkeypatch):
    store = MemoryStore()
    monkeypatch.setattr(refresh, "get_store", lambda: store)
    group = tmp_path / "group_0.txt"
    group.write_text("pm-kisan\nother\n", encoding="utf-8")
    reports = tmp_path / "reports"
    refresh.main(["--slugs-file", str(group), "--offline", "--no-change-log",
                  "--report", str(reports / "group_0.json")])
    assert store.recent_updates(5) == []
    assert json.load(open(reports / "group_0.json"))["added"] == 2
    disc = tmp_path / "discovered.txt"
    disc.write_text("pm-kisan\n", encoding="utf-8")
    refresh.main(["--finalize", str(reports), "--discovered", str(disc)])
    rows = store.recent_updates(5)
    assert len(rows) == 1 and "2 new, 1 inactive" in rows[0]["details"]["summary"]


def test_scraper_cli_accepts_slugs_file(tmp_path, monkeypatch):
    group = tmp_path / "g.txt"
    group.write_text("a\nb\n", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(scraper, "scrape", lambda slugs, langs: seen.setdefault("slugs", list(slugs)) or {})
    monkeypatch.setattr("sys.argv", ["scraper", "--slugs-file", str(group)])
    scraper.main()
    assert seen["slugs"] == ["a", "b"]
