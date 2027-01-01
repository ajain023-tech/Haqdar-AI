"""Fix 9 (honesty): /impact shows the real eligibility score from a saved `eval.accuracy --live` run, with its date."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUMMARY = os.path.join(ROOT, "frontend", "data", "accuracy.json")
IMPACT = os.path.join(ROOT, "frontend", "app", "impact", "page.tsx")


def test_save_writes_a_dated_summary(tmp_path, monkeypatch):
    from eval import accuracy
    out = tmp_path / "acc.json"
    monkeypatch.setattr(sys, "argv", ["accuracy", "--save", str(out)])
    accuracy.main()
    data = json.loads(out.read_text())
    assert data["source"] == "offline"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["date"])
    assert data["checks"] > 0 and 0 <= data["correct"] <= data["checks"]
    assert data["accuracy"] == round(data["correct"] / data["checks"], 4)
    assert data["command"] == "python -m eval.accuracy"
    assert "misses" not in data  # the page needs the score, not every miss


def test_committed_summary_is_a_live_run():
    with open(SUMMARY, encoding="utf-8") as fh:
        data = json.load(fh)
    assert data["source"] == "live"
    assert data["command"] == "python -m eval.accuracy --live"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["date"])
    assert data["checks"] > 0 and data["accuracy"] == round(data["correct"] / data["checks"], 4)


def test_impact_page_reads_the_summary_not_old_claims():
    src = open(IMPACT, encoding="utf-8").read()
    assert "data/accuracy.json" in src
    for old in ("54% live", "98% with drafted rules", "60/61", "score 98%"):
        assert old not in src, old


@pytest.mark.parametrize("field", ["date", "accuracy", "correct", "checks", "people"])
def test_impact_page_shows_each_field(field):
    src = open(IMPACT, encoding="utf-8").read()
    assert re.search(rf"\bACC\.{field}\b|\bacc\.{field}\b", src), field
