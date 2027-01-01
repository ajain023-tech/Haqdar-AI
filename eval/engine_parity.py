"""Fixtures for the TypeScript engine parity test (F25).

    python -m eval.engine_parity [--out frontend/tests/engine_fixtures.json]
    node frontend/tests/engine_parity.mjs            # compares frontend/lib/engine.ts against these

Schemes: every scheme in eval/corpus_sample.jsonl + hand-made edge cases (aliases, float ranges, implications,
human-verified age-only rules, no rules). Profiles: a grid of realistic and awkward ones. Expected output comes from
backend/rules/engine.py (verdict, reasons, missing, also_check, order) in en / hi / hinglish, plus money totals.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os

from backend.features.offline import slim, tables
from backend.rules.engine import evaluate

OUT = os.path.join("frontend", "tests", "engine_fixtures.json")

EDGE = [
    # "any one of" groups: explicit (extraction) and regrouped (an old flattened extraction), crop / employer limits
    {"slug": "edge-anyof", "name": "Maternity Support Any Of", "criteria": {
        "gender": "female", "_extracted_by": "llm", "_any_of": [[
            {"key": "social_category", "field": "social_category", "op": "any_of", "values": ["SC", "ST"]},
            {"key": "bpl", "field": "bpl", "op": "true"},
            {"key": "annual_income", "field": "annual_income", "op": "max", "value": 800000}]]}},
    {"slug": "edge-flat", "name": "Flattened Target List", "criteria": {
        "gender": "female", "bpl": True, "disability": True, "occupation": ["farmer"],
        "annual_income": {"max": 800000}, "_extracted_by": "myscheme_tags+llm"}},
    {"slug": "edge-coffee", "name": "Development Support for Coffee Growers", "criteria": {"occupation": ["farmer"]}},
    {"slug": "edge-employer", "name": "Health Scheme", "criteria": {
        "occupation": ["salaried"], "_not_expressible": ["Central Government employees and pensioners"]}},
    {"slug": "edge-jk", "name": "J&K Scheme", "criteria": {"states": ["Jammu & Kashmir"], "gender": "female"}},
    {"slug": "edge-float", "name": "Float Ranges", "criteria": {"land_acres": {"min": 0.5, "max": 2.5},
                                                                 "annual_income": {"max": 250000.5}}},
    {"slug": "edge-age-human", "name": "Age Band Verified", "verification": "verified", "criteria": {"age": {"min": 18, "max": 50}}},
    {"slug": "edge-age-draft", "name": "Age Band Draft", "criteria": {"age": {"min": 18, "max": 70}, "_extracted_by": "manual-draft"}},
    {"slug": "edge-age-machine", "name": "Age Band Machine", "criteria": {"age": {"min": 18, "max": 70}}},
    {"slug": "edge-empty", "name": "No Rules", "criteria": {}},
    {"slug": "edge-empty-range", "name": "Empty Range", "criteria": {"age": {}, "gender": "any"}},
    {"slug": "edge-occ", "name": "Farmers Incl Fishers", "criteria": {"occupation": ["farmer"], "bpl": True}},
    {"slug": "edge-labour", "name": "Labourers", "criteria": {"occupation": ["labourer"], "states": ["up"]}},
    {"slug": "edge-marital", "name": "Married Women", "criteria": {"gender": "female", "marital_status": ["married"]}},
    {"slug": "edge-widow", "name": "Widows", "criteria": {"marital_status": ["widowed", "divorced"], "age": {"min": 18, "max": 79}}},
    {"slug": "edge-rural", "name": "Rural Only", "criteria": {"residence": "rural", "minority": True}},
    {"slug": "edge-disab", "name": "Disability", "criteria": {"disability": True, "annual_income": {"min": 0, "max": 300000}},
     "benefit_amount": 12000},
    {"slug": "edge-cat", "name": "SC ST", "criteria": {"social_category": ["SC", "ST"], "states": ["Bihar", "उत्तर प्रदेश"]},
     "benefit_amount": 5000},
    {"slug": "edge-notexp", "name": "Not Expressible", "criteria": {"gender": "female", "bpl": True,
                                                                     "_not_expressible": ["from a North-Eastern state"]},
     "benefit_amount": 9000},
    {"slug": "edge-big", "name": "Big Income", "criteria": {"annual_income": {"max": 1234567.5}, "occupation": ["student"]}},
    {"slug": "edge-dup-a", "name": "Same Name", "criteria": {"gender": "female", "bpl": True}, "benefit_amount": 6000},
    {"slug": "edge-dup-b", "name": "same name", "criteria": {"gender": "female", "bpl": True}, "benefit_amount": 6000},
    # special conditions (backend/rules/special.py), precomputed into the offline bundle
    {"slug": "edge-postdoc", "name": "Indo-French Postdoctoral Research Programme for Women in Science",
     "criteria": {"gender": "female", "_not_expressible": ["Must hold PhD"]}, "benefit_amount": 24000},
    {"slug": "edge-tea", "name": "Social Security for Tea Plantation Workers in Assam",
     "criteria": {"occupation": ["labourer"], "_not_expressible": ["employee of a plantation or tea factory in Assam"]}},
    {"slug": "edge-ngo", "name": "Assistance to Voluntary Organizations Working for Welfare of OBCs",
     "criteria": {"social_category": ["OBC"]}},
    {"slug": "edge-death", "name": "National Family Benefit Scheme",
     "criteria": {"bpl": True, "_not_expressible": ["support provided after the death of the only earner of the family"]},
     "benefit_amount": 30000},
    {"slug": "edge-kanya", "name": "Kanya Sumangala Yojana", "state": "Uttar Pradesh",
     "criteria": {"states": ["Uttar Pradesh"], "annual_income": {"max": 300000}}, "benefit_amount": 25000},
    {"slug": "edge-niche", "name": "Health Minister's Cancer Patient Fund", "criteria": {"bpl": True}},
    {"slug": "edge-shramik", "name": "Shramik Kanya Vivah Sahayata Yojana", "state": "Uttar Pradesh",
     "criteria": {"states": ["Uttar Pradesh"]}, "benefit_amount": 55000},
    {"slug": "edge-maternity", "name": "Pradhan Mantri Matru Vandana Yojana", "criteria": {"gender": "female"},
     "benefit_amount": 5000},
    {"slug": "edge-ward", "name": "Scholarship for the Wards of Construction Workers", "criteria": {"annual_income": {"max": 200000}}},
    {"slug": "edge-pension-a", "name": "Widow Pension - Uttar Pradesh", "state": "Uttar Pradesh",
     "criteria": {"states": ["Uttar Pradesh"], "gender": "female", "marital_status": ["widowed"],
                  "_not_expressible": ["permanent resident of Uttar Pradesh"]}, "benefit_amount": 12000,
     "tags": {"benefitTypes": ["Cash"]}},
    {"slug": "edge-pension-b", "name": "Indira Gandhi National Widow Pension Scheme",
     "criteria": {"gender": "female", "marital_status": ["widowed"], "bpl": True}, "benefit_amount": 3600,
     "tags": {"benefitTypes": ["Cash"]}},
]

PROFILES = [
    {},
    {"state": "Uttar Pradesh"},
    {"state": "up", "age": 45, "gender": "female", "marital_status": "widowed", "bpl": True, "annual_income": 50000,
     "occupation": "labourer"},
    {"state": "UP", "age": 35, "gender": "male", "occupation": "farmer", "land_acres": 2, "annual_income": 120000,
     "social_category": "OBC", "residence": "rural", "bpl": False},
    {"state": "उत्तर प्रदेश", "age": 19, "gender": "female", "occupation": "student", "social_category": "SC",
     "annual_income": 90000, "marital_status": "never_married"},
    {"state": "Bihar", "age": 19, "gender": "male", "occupation": "student", "social_category": "SC", "annual_income": 100000.5},
    {"state": "J&K", "age": 28, "gender": "female", "marital_status": "separated"},
    {"state": "Jammu And Kashmir", "age": 30, "gender": "female", "marital_status": "married", "residence": "urban"},
    {"state": "Tamil Nadu", "age": 65, "gender": "female", "marital_status": "widowed", "annual_income": 0, "bpl": True},
    {"state": "Delhi", "age": 40, "gender": "male", "occupation": "construction_worker", "annual_income": 180000},
    {"state": "Rajasthan", "age": 26, "gender": "female", "marital_status": "married", "bpl": True, "residence": "rural"},
    {"state": "Maharashtra", "age": 50, "gender": "male", "occupation": "fisherman", "bpl": True, "land_acres": 0.5},
    {"state": "Uttar Pradesh", "age": 8, "gender": "female", "bpl": True},
    {"state": "Uttar Pradesh", "age": 72, "gender": "male", "disability": True, "annual_income": 30000},
    {"state": "Kerala", "age": 33, "gender": "female", "minority": True, "residence": "rural", "occupation": "self_employed"},
    {"state": "Uttar Pradesh", "age": 17.5, "gender": "female", "land_acres": 2.75, "annual_income": 250000.5},
    {"state": "Uttar Pradesh", "age": 0, "gender": "", "occupation": "", "bpl": None},
    {"state": "Atlantis", "age": 40, "gender": "female"},
    {"state": "Uttar Pradesh", "age": 22, "gender": "male", "occupation": "street_vendor", "annual_income": 1234568},
    {"state": "Uttar Pradesh", "age": 44, "gender": "female", "disability": False, "minority": False, "bpl": True,
     "marital_status": "divorced", "social_category": "ST", "residence": "urban", "occupation": "artisan"},
    {"state": "Uttar Pradesh", "age": 42, "gender": "female", "marital_status": "widowed", "bpl": True,
     "occupation": "labourer", "girl_children": 2, "children": 2, "family_death": True, "labour_card": False,
     "annual_income": 48000},
    {"state": "Assam", "age": 38, "gender": "female", "occupation": "tea_worker", "pregnant": True,
     "marriage_planned": True, "education": "secondary"},
    {"state": "Delhi", "age": 34, "gender": "female", "occupation": "researcher", "education": "postgraduate",
     "children": 1, "labour_card": True},
]


def load_corpus(path: str = "eval/corpus_sample.jsonl"):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = json.loads(line)["scheme"]
            out.append(s)
    return out


def build(path: str = OUT) -> dict:
    raw = load_corpus() + EDGE
    schemes = []
    for i, s in enumerate(raw, 1):
        s = dict(s, id=i)
        s.setdefault("verification", "auto")
        if not isinstance(s.get("tags"), dict):
            s["tags"] = {}                             # the corpus keeps tags as a string; the DB as a dict
        schemes.append(s)
    slimmed = [slim(s) for s in schemes]
    by_id = {s["id"]: s for s in schemes}
    cases = []
    for (pi, profile), lang in itertools.product(enumerate(PROFILES), ("en", "hi", "hinglish")):
        if lang != "en" and pi % 4:
            continue                                   # every profile in English, a quarter in hi / hinglish
        vs = evaluate(profile, schemes, lang)
        from backend.api.main import money_total
        cases.append({"profile": profile, "lang": lang,
                      "expected": [{"slug": v.slug, "verdict": v.verdict, "reasons": v.reasons, "missing": v.missing,
                                    "also_check": v.also_check} for v in vs],
                      "money": {k: val for k, val in money_total(vs, by_id).items()
                                if k in ("eligible_total", "eligible_schemes", "maybe_total", "maybe_schemes")}})
    data = {"tables": tables(), "schemes": slimmed, "cases": cases}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    return data


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    d = build(args.out)
    print(f"wrote {args.out}: {len(d['schemes'])} schemes, {len(d['cases'])} cases")


if __name__ == "__main__":
    main()
