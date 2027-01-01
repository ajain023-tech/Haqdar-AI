"""Fix 2: wrong eligibility.

* myScheme tags: a facet tagged both Yes and No (or with every caste) is no condition, not a requirement.
* "Any one of" lists (PMMVY: SC/ST, disabled, BPL, farmer or income under 8 lakh) are one group, not five rules.
* Schemes limited to a crop, region, employer or community are never "eligible" unless that is confirmed.
* Hand-written criteria survive every automatic write (nightly refresh, re-loads).
"""
import json
import os

from backend.rag.store import MemoryStore
from backend.rules import evaluate
from backend.rules.engine import evaluate_one
from backend.rules.special import requirements
from ingest.criteria import criteria_from_tags, normalise

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _scheme(slug, name, criteria, state="ALL", **kw):
    return {"id": abs(hash(slug)) % 10 ** 6, "slug": slug, "name": name, "state": state, "criteria": criteria, **kw}


FARMER = {"state": "Uttar Pradesh", "age": 45, "gender": "male", "occupation": "farmer", "land_acres": 2}
GEETA = {"state": "Rajasthan", "age": 24, "gender": "female", "pregnant": True, "bpl": True}
RICH_PRIVATE = {"state": "Delhi", "age": 35, "gender": "male", "occupation": "salaried", "annual_income": 5_000_000}


# ---- tags ----------------------------------------------------------------------------------------------------

def test_yes_and_no_tag_is_no_condition():
    c = criteria_from_tags({"isBpl": ["Yes", "No"], "disability": ["No", "Yes"], "minority": ["Yes", "No"],
                            "isStudent": ["Yes", "No"]}, None, "ALL")
    assert c["bpl"] is None and c["disability"] is None and c["minority"] is None
    assert not c["occupation"]


def test_single_yes_tag_is_still_a_condition():
    c = criteria_from_tags({"isBpl": ["Yes"], "disability": ["Yes"]}, None, "ALL")
    assert c["bpl"] is True and c["disability"] is True


def test_every_caste_or_marital_status_tagged_is_no_condition():
    c = criteria_from_tags({"caste": ["Scheduled Caste (SC)", "Scheduled Tribe (ST)", "Other Backward Class (OBC)",
                                      "General"],
                            "maritalStatus": ["Never Married", "Married", "Widowed", "Divorced", "Separated"]},
                           None, "ALL")
    assert c["social_category"] is None and c["marital_status"] is None


# ---- "any one of" groups --------------------------------------------------------------------------------------

PMMVY_LLM = {"states": ["ALL"], "gender": "female", "age": {"min": 19},
             "any_one_of": [{"social_category": ["SC", "ST"], "disability": True, "bpl": True,
                             "occupation": ["farmer"], "annual_income": {"max": 800000}}]}


def test_normalise_keeps_any_one_of_as_one_group():
    c = normalise(PMMVY_LLM, "ALL")
    assert c["bpl"] is None and c["disability"] is None and c["occupation"] is None and c["annual_income"] is None
    assert len(c["_any_of"]) == 1 and len(c["_any_of"][0]) == 5


def test_any_one_of_group_is_met_by_one_option():
    crit = {**normalise(PMMVY_LLM, "ALL"), "_extracted_by": "llm"}
    s = _scheme("pmmvy", "Pradhan Mantri Matru Vandana Yojana", crit)
    assert evaluate_one(GEETA, s).verdict == "eligible"
    rich = {**GEETA, "bpl": False, "annual_income": 1_500_000, "social_category": "General", "disability": False,
            "occupation": "salaried"}
    assert evaluate_one(rich, s).verdict == "no"
    assert evaluate_one({**GEETA, "bpl": None}, s).verdict == "maybe"          # none known yet: ask


def test_flattened_any_of_list_from_old_extraction_is_regrouped():
    """Live PMMVY row: the LLM turned 'any one of' into disability AND bpl AND farmer AND income <= 8 lakh."""
    crit = {"age": {"max": 55, "min": 19}, "bpl": True, "gender": "female", "states": ["ALL"], "disability": True,
            "occupation": ["farmer"], "annual_income": {"max": 800000}, "_extracted_by": "myscheme_tags+llm",
            "_not_expressible": ["pregnant women experiencing wage-loss due to pregnancy",
                                 "applicable only for the first live birth"]}
    s = _scheme("pmmvy", "Pradhan Mantri Matru Vandana Yojana", crit)
    v = evaluate_one(GEETA, s)
    # inferred group: no longer "no" (she isn't disabled or a farmer), but only "maybe" until the list is confirmed
    assert v.verdict == "maybe", v.reasons
    assert evaluate_one({**GEETA, "bpl": False, "disability": False, "occupation": "salaried",
                         "annual_income": 1_500_000}, s).verdict == "no"


def test_inferred_group_never_turns_an_and_into_eligible():
    """Minority scholarship: minority AND student AND income limit. Regrouping must not make a non-minority eligible."""
    crit = {"minority": True, "occupation": ["student"], "social_category": ["OBC"], "annual_income": {"max": 200000},
            "states": ["ALL"], "_extracted_by": "llm"}
    s = _scheme("mps", "Minority Pre-Matric Scholarship", crit)
    student = {"age": 14, "occupation": "student", "minority": False, "social_category": "General",
               "annual_income": 100000}
    assert evaluate_one(student, s).verdict != "eligible"


def test_any_of_group_reaches_the_offline_engine():
    from backend.features.offline import slim
    crit = {**normalise(PMMVY_LLM, "ALL"), "_extracted_by": "llm"}
    reqs = slim(_scheme("pmmvy", "Pradhan Mantri Matru Vandana Yojana", crit))["criteria"]["_requires"]
    either = [r for r in reqs if r["op"] == "either"]
    assert either and {o["op"] for o in either[0]["options"]} >= {"any_of", "true", "max"}


# ---- narrow groups: crop, region, employer, community ----------------------------------------------------------

COFFEE = _scheme("dsctar", "Development Support for Coffee in Traditional Areas: Replantation",
                 {"age": {"min": 18}, "states": ["ALL"], "land_acres": {"max": 24.7}, "occupation": ["farmer"],
                  "_extracted_by": "myscheme_tags+llm",
                  "_not_expressible": ["small growers with coffee holding sizes of up to 10 Ha"]})
RUBBER = _scheme("pstsrp", "Pension Scheme for the Tappers in Small Rubber Plantations",
                 {"age": {"min": 18, "max": 55}, "states": ["ALL"], "land_acres": {"max": 2.47},
                  "occupation": ["farmer"], "_extracted_by": "myscheme_tags+llm"})
CGHS = _scheme("cghs", "Central Government Health Scheme (CGHS)",
               {"age": {"min": 18, "max": 65}, "states": ["ALL"], "occupation": ["salaried"],
                "_extracted_by": "myscheme_tags+llm",
                "_not_expressible": ["Central Government employees, pensioners, and specified categories of "
                                     "government and public officials and their families"]})
RAILWAY = _scheme("rly", "Scholarship for Wards of Railway Employees", {"states": ["ALL"], "_extracted_by": "llm"})
GUARANTOR = _scheme("loan", "Education Loan Scheme", {"states": ["ALL"], "occupation": ["student"], "_extracted_by": "llm",
                    "_not_expressible": ["loan must be guaranteed by a government employee"]})
SUGAR = _scheme("rkvy", "Mukhyamantri Rajya Krishi Vikas Yojana", {"states": ["ALL"], "occupation": ["farmer"],
                "_extracted_by": "llm", "_not_expressible": ["support for paddy, wheat, sugarcane and pulses"]})
COMMUNITY = _scheme("gorkha", "Financial Assistance to Students of the Gorkha Community",
                    {"states": ["ALL"], "occupation": ["student"], "_extracted_by": "llm"})
ASSAM = _scheme("tea", "Social Security Scheme for Workers in Assam", {"states": ["ALL"], "age": {"min": 18},
                                                                     "_extracted_by": "llm"})


def test_crop_schemes_are_never_eligible_for_a_generic_farmer():
    for s in (COFFEE, RUBBER):
        assert evaluate_one(FARMER, s).verdict != "eligible", s["slug"]
    assert any(r["key"] == "crop" for r in requirements(COFFEE)["requires"])


def test_employer_schemes_are_never_eligible_without_the_employer():
    assert evaluate_one(RICH_PRIVATE, CGHS).verdict != "eligible"
    assert any(r["key"] == "employer" for r in requirements(CGHS)["requires"])
    assert evaluate_one({**RICH_PRIVATE, "children": 1}, RAILWAY).verdict != "eligible"


def test_guarantor_or_crop_lists_are_not_limits():
    assert not any(r["key"] == "employer" for r in requirements(GUARANTOR)["requires"])
    assert not any(r["key"] == "crop" for r in requirements(SUGAR)["requires"])


def test_community_schemes_are_never_eligible_without_the_community():
    assert evaluate_one({"age": 19, "occupation": "student", "state": "Delhi"}, COMMUNITY).verdict != "eligible"


def test_region_schemes_are_no_outside_the_region():
    assert evaluate_one(FARMER, ASSAM).verdict == "no"


# ---- drafts: the three must-pass people ------------------------------------------------------------------------

def _drafts():
    with open(os.path.join(ROOT, "ingest", "criteria_drafts.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_pmmvy_draft_uses_an_any_of_group():
    d = _drafts()["pmmvy"]
    assert any(r["op"] == "either" for r in d["requires"])


def test_must_pass_people_on_the_sample_with_drafts():
    from eval.accuracy import sample_store
    store = sample_store()
    by = {s["slug"]: s for s in store.list_schemes()}
    assert evaluate_one(GEETA, by["pmmvy"]).verdict == "eligible"
    farmer = {v.slug: v.verdict for v in evaluate(FARMER, list(by.values()))}
    assert farmer["pm-kisan"] == "eligible"
    assert farmer.get("pstsrp") != "eligible"
    assert evaluate_one(RICH_PRIVATE, CGHS).verdict != "eligible"


def test_pm_kisan_in_farmer_top3():
    from backend.features.ranking import top3
    from eval.accuracy import sample_store
    schemes = sample_store().list_schemes()
    picks = [p["slug"] for p in top3(schemes, evaluate(FARMER, schemes))]
    assert "pm-kisan" in picks[:3], picks
    assert not any(w in p for p in picks for w in ("coffee", "rubber", "dscta", "pstsrp"))


# ---- protection --------------------------------------------------------------------------------------------------

def test_upsert_keeps_hand_written_criteria_when_page_changes():
    st = MemoryStore()
    st.upsert_scheme({"slug": "x", "name": "X", "state": "ALL", "content_hash": "a",
                      "criteria": {"states": ["ALL"], "occupation": ["farmer"], "_extracted_by": "manual-draft"}})
    st.upsert_scheme({"slug": "x", "name": "X", "state": "ALL", "content_hash": "b",
                      "criteria": {"states": ["ALL"], "_extracted_by": "myscheme_tags+regex"}})
    assert st.get_scheme("x")["criteria"]["_extracted_by"] == "manual-draft"


def test_upsert_still_replaces_machine_criteria():
    st = MemoryStore()
    st.upsert_scheme({"slug": "x", "name": "X", "state": "ALL", "content_hash": "a",
                      "criteria": {"states": ["ALL"], "_extracted_by": "regex"}})
    st.upsert_scheme({"slug": "x", "name": "X", "state": "ALL", "content_hash": "b",
                      "criteria": {"states": ["ALL"], "_extracted_by": "myscheme_tags+llm"}})
    assert st.get_scheme("x")["criteria"]["_extracted_by"] == "myscheme_tags+llm"
