"""All-India coverage: official tags -> criteria, new profile fields, states, benefit amounts, checker, money."""
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.features.checker import check_message, red_flags
from backend.rules.engine import evaluate_one
from backend.rules.profile import _rules_extract, extract_profile, normalise_state
from ingest.benefits import estimate_amount
from ingest.criteria import criteria_from_tags, merge_criteria
from ingest.scraper import listing_record, listing_state


def test_criteria_from_official_tags():
    c = criteria_from_tags({"gender": ["Female"], "maritalStatus": ["Widowed"], "isBpl": ["Yes"],
                            "caste": ["Scheduled Caste (SC)", "Particularly Vulnerable Tribal Group (PVTG)"],
                            "occupation": ["Farmer", "Dairy Farmer"], "residence": ["Rural"]},
                           {"female": {"gte": 40, "lte": 79}, "sc": {"gte": 18, "lte": 79}}, "Bihar")
    assert c["states"] == ["Bihar"] and c["gender"] == "female" and c["bpl"] is True
    assert c["marital_status"] == ["widowed"] and c["residence"] == "rural"
    assert c["social_category"] == ["SC", "ST"] and c["occupation"] == ["farmer", "dairy_farmer"]
    assert c["age"] == {"min": 18, "max": 79}


def test_tags_with_no_condition_stay_open():
    c = criteria_from_tags({"gender": ["Female", "Male"], "residence": ["Rural", "Urban"]},
                           {"general": {"gte": 0, "lte": 100}}, "ALL")
    assert c["gender"] == "any" and c["residence"] is None and c["age"] is None and c["states"] == ["ALL"]


def test_official_tags_win_over_text():
    merged = merge_criteria({"gender": "female", "age": None, "occupation": None},
                            {"gender": "any", "annual_income": {"max": 200000}, "age": {"min": 21}})
    assert merged["gender"] == "female" and merged["annual_income"] == {"max": 200000} and merged["age"] == {"min": 21}


def test_widow_pension_needs_widowhood():
    scheme = {"id": 1, "slug": "w", "name": "Widow pension",
              "criteria": {"states": ["ALL"], "gender": "female", "marital_status": ["widowed"]}}
    assert evaluate_one({"gender": "female"}, scheme).verdict == "maybe"
    assert evaluate_one({"gender": "female", "marital_status": "married"}, scheme).verdict == "no"
    assert evaluate_one({"gender": "female", "marital_status": "widowed"}, scheme).verdict == "eligible"


def test_residence_and_minority_rules():
    scheme = {"id": 2, "slug": "r", "name": "Rural minority scheme",
              "criteria": {"states": ["ALL"], "residence": "rural", "minority": True}}
    assert evaluate_one({"residence": "urban", "minority": True}, scheme).verdict == "no"
    assert evaluate_one({"residence": "rural", "minority": True}, scheme).verdict == "eligible"
    assert "minority" in evaluate_one({"residence": "rural"}, scheme).missing


def test_profile_extracts_new_fields():
    p = _rules_extract("Main 45 saal ki vidhwa hoon, gaon mein rehti hoon, Muslim parivar")
    assert p["marital_status"] == "widowed" and p["residence"] == "rural" and p["minority"] is True


def test_every_state_and_ut_detected():
    cases = {"I live in Nagaland": "Nagaland", "from J&K": "Jammu And Kashmir", "मैं बंगाल से हूँ": "West Bengal",
             "Puducherry farmer": "Puducherry", "Ladakh student": "Ladakh", "I am in TN": "Tamil Nadu",
             "Orissa mein": "Odisha", "set up a shop": None, "Stand-Up India loan": None}
    for text, state in cases.items():
        assert _rules_extract(text).get("state") == state, text
    assert normalise_state("Jammu & Kashmir") == "Jammu And Kashmir"
    assert extract_profile("I live in Sikkim")["state"] == "Sikkim"


def test_benefit_amounts():
    assert estimate_amount("Rs 6000 per year in three instalments") == 6000
    assert estimate_amount("A monthly pension of Rs 300 is given") == 3600
    assert estimate_amount("Rs. 1,000 per month pension") == 12000
    assert estimate_amount("Bank loans between Rs 10 lakh and Rs 1 crore") is None
    assert estimate_amount("Free LPG connection") is None


def test_listing_record_keeps_age_filter_and_state():
    it = listing_record({"slug": "x", "schemeName": "X", "level": "State", "beneficiaryState": ["Goa"],
                         "age": {"general": {"gte": 18, "lte": 60}}})
    assert listing_state(it) == "Goa" and it["filters"]["age"]["general"]["gte"] == 18
    assert listing_state(listing_record({"slug": "y", "level": "Central", "beneficiaryState": ["All"]})) == "ALL"


def test_checker_official_vs_fake(store):
    real = check_message("Ujjwala Yojana se free gas connection milega", store)
    assert real["verdict"] == "official" and real["matches"][0]["slug"] == "pmuy"
    fake = check_message("PM Free Laptop Yojana 2026! Register at bit.ly/abc, fee Rs 99. Forward to 10 groups", store)
    assert fake["verdict"] in ("not_found", "similar") and fake["verdict"] != "official"
    assert len(fake["red_flags"]) >= 3


def test_red_flags_hindi_and_gov_links():
    assert red_flags("Apply at https://pmkisan.gov.in only") == []
    assert red_flags("ओटीपी बताएँ और आज ही आवेदन करें", "hi")


def test_api_check_coverage_and_money(store):
    for slug, amt in (("pm-kisan", 6000), ("ksy", 25000)):
        store.set_benefit_amount(slug, amt)
    c = TestClient(app)
    r = c.post("/check", json={"text": "Kanya Sumangala Yojana form"})
    assert r.status_code == 200 and r.json()["verdict"] == "official"
    cov = c.get("/coverage").json()
    assert cov["total"]["schemes"] == 5 and cov["states"][0]["state"] == "Central"
    body = c.post("/eligibility", json={"profile": {"state": "Uttar Pradesh", "gender": "female", "age": 30,
                                                    "annual_income": 100000}}).json()
    assert body["money"]["eligible_total"] >= 25000
    ksy = next(s for s in body["schemes"] if s["slug"] == "ksy")
    assert ksy["benefit_amount"] == 25000


def test_age_only_match_is_maybe_unless_a_person_wrote_the_rules():
    auto = {"id": 9, "slug": "a", "name": "A", "verification": "auto",
            "criteria": {"states": ["ALL"], "age": {"min": 18, "max": 70}, "_extracted_by": "myscheme_tags+regex"}}
    v = evaluate_one({"age": 40}, auto)
    assert v.verdict == "maybe" and "general conditions" in v.reasons[-1]
    drafted = dict(auto, criteria=dict(auto["criteria"], _extracted_by="manual-draft"))
    assert evaluate_one({"age": 40}, drafted).verdict == "eligible"
    assert evaluate_one({"age": 40}, dict(auto, verification="verified")).verdict == "eligible"
    specific = dict(auto, criteria=dict(auto["criteria"], gender="female"))
    assert evaluate_one({"age": 40, "gender": "female"}, specific).verdict == "eligible"


def test_contingent_awards_and_savings_are_not_benefits():
    assert estimate_amount("Rs 2,00,000 in the event of the worker's death") is None
    assert estimate_amount("The Award carries a cash amount of Rs 2,00,000") is None
    assert estimate_amount("Maximum deposit of Rs 2 lakh in the savings certificate") is None
