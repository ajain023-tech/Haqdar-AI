"""Household view, helper batch mode, closed-scheme handling, grievance drafts."""
from datetime import date

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.features.grievance import draft
from backend.features.household import closing


def test_household_shares_family_facts_and_sums_per_person(store):
    store.set_benefit_amount("ignwps", 3600)
    store.set_benefit_amount("ksy", 25000)
    r = TestClient(app).post("/household", json={
        "shared": {"state": "Uttar Pradesh", "bpl": True, "annual_income": 80000},
        "members": [{"label": "Mother", "gender": "female", "age": 62, "marital_status": "widowed"},
                    {"label": "Daughter", "gender": "female", "age": 12},
                    {"label": "Father", "gender": "male", "age": 65}]}).json()
    by = {m["label"]: m for m in r["members"]}
    assert by["Mother"]["profile"]["state"] == "Uttar Pradesh" and by["Daughter"]["profile"]["bpl"] is True
    mother = {s["slug"] for s in by["Mother"]["eligible"]}
    assert "ignwps" in mother
    assert "ignwps" not in {s["slug"] for s in by["Father"]["eligible"]}   # widows only
    assert r["money"]["eligible_total"] == sum(m["money"]["eligible_total"] for m in r["members"])


def test_household_rejects_pii_fields(store):
    r = TestClient(app).post("/household", json={"members": [{"label": "Me", "age": 30, "aadhaar": "1234"}]})
    assert r.status_code == 200 and "aadhaar" not in r.json()["members"][0]["profile"]


def test_batch_helper_mode(store):
    r = TestClient(app).post("/eligibility/batch", json={"profiles": [
        {"ref": "1", "state": "Uttar Pradesh", "gender": "female", "age": 30, "annual_income": 100000},
        {"ref": "2", "occupation": "farmer", "age": 50}]}).json()["results"]
    assert [x["ref"] for x in r] == ["1", "2"]
    assert "ksy" in {s["slug"] for s in r[0]["eligible"]}
    assert "pm-kisan" in {s["slug"] for s in r[1]["eligible"] + r[1]["maybe"]}


def test_closed_schemes_flagged_and_left_out(store):
    assert closing({"tags": {"closeDate": ["2020-01-01"]}}, today=date(2026, 11, 29)) == \
        {"closes_on": "2020-01-01", "closed": True}
    assert closing({"tags": {"closeDate": ["2027-03-31"]}}, today=date(2026, 11, 29))["closed"] is False
    assert closing({"tags": {}}) == {}
    store.update_meta("ksy", {"tags": {"closeDate": ["2020-01-01"]}, "benefit_amount": 25000})
    body = TestClient(app).post("/eligibility", json={"profile": {"state": "Uttar Pradesh", "gender": "female",
                                                                  "annual_income": 100000}}).json()
    ksy = next(s for s in body["schemes"] if s["slug"] == "ksy")
    assert ksy["closed"] is True
    assert body["money"]["eligible_total"] == 0   # ksy is the only scheme with an amount, and it is closed
    assert all(s["slug"] != "ksy" for s in TestClient(app).post("/household", json={
        "shared": {"state": "Uttar Pradesh"}, "members": [{"gender": "female", "annual_income": 100000}]}
    ).json()["members"][0]["eligible"])


def test_grievance_draft_en_hi(store):
    s = {"slug": "pmuy", "name": "Pradhan Mantri Ujjwala Yojana", "ministry": "Ministry of Petroleum and Natural Gas",
         "state": "ALL", "source_url": "https://www.myscheme.gov.in/schemes/pmuy"}
    d = draft(s, "not_paid", "The subsidy stopped after March.", "en", today=date(2026, 11, 29))
    assert "Benefit not received under Pradhan Mantri Ujjwala Yojana" in d["letter"]
    assert "Ministry of Petroleum" in d["letter"] and "The subsidy stopped after March." in d["letter"]
    assert "29/11/2026" in d["letter"] and d["file_at"].startswith("https://pgportal")
    hi = draft(s, "rejected", lang="hi")
    assert "अस्वीकृति" in hi["subject"] and hi["common_reasons"]
    r = TestClient(app).post("/grievance", json={"slug": "pmuy", "issue": "delayed"})
    assert r.status_code == 200 and "Delay" in r.json()["subject"]
    assert TestClient(app).post("/grievance", json={"slug": "nope"}).status_code == 404


def test_money_rule_is_conservative():
    from types import SimpleNamespace as V
    from backend.features.household import countable_amount
    ok = V(verdict="eligible", reasons=["age ok", "income ok"])
    assert countable_amount({"benefit_amount": 6000, "tags": {"benefitTypes": ["Cash"]}}, ok) == 6000
    assert countable_amount({"benefit_amount": 6000}, V(verdict="eligible", reasons=["age ok"])) == 0   # one rule
    assert countable_amount({"benefit_amount": 1_000_000}, ok) == 0                                      # loan-sized
    assert countable_amount({"benefit_amount": 6000, "tags": {"benefitTypes": ["In Kind"]}}, ok) == 0
    assert countable_amount({"benefit_amount": 6000, "tags": {"closeDate": ["2020-01-01"]}}, ok) == 0
    assert countable_amount({"benefit_amount": 6000}, V(verdict="maybe", reasons=["a", "b"])) == 0


def test_batch_criteria_keeps_not_expressible():
    from ingest.criteria import extract_criteria_batch

    class LLM:
        is_fake = False

        def complete_json(self, prompt):
            return {"1": {"age": {"min": 17}, "occupation": ["student"], "benefit_amount": 12000,
                          "not_expressible": ["from a North-Eastern state"]}}

    out = extract_criteria_batch([{"slug": "ner", "state": "ALL", "eligibility": "Students from the NE region."}], llm=LLM())
    assert out["ner"]["_not_expressible"] == ["from a North-Eastern state"] and out["ner"]["_benefit_amount"] == 12000

    from types import SimpleNamespace as V
    from backend.features.household import countable_amount
    s = {"benefit_amount": 12000, "criteria": {"_not_expressible": ["from a North-Eastern state"]}}
    assert countable_amount(s, V(verdict="eligible", reasons=["a", "b"])) == 0
