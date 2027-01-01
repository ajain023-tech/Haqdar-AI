"""Criteria extraction: eligibility text -> the frozen criteria JSON.

    {"states": ["ALL"], "age": {"min": 18, "max": 40}, "gender": "any", "occupation": ["farmer"],
     "land_acres": {"max": 5}, "annual_income": {"max": 200000}, "social_category": ["SC", "ST"],
     "disability": null, "bpl": null}

null = no condition. The LLM reads the eligibility + exclusions sections and returns JSON; the result is
validated and normalised so the rule engine never sees a malformed value. Without an LLM (or if it fails)
the regex bootstrap is used. Everything extracted here is "auto" until a person verifies it.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.core.states import normalise_state
from backend.providers.llm import LLM, get_llm
from scripts.load_hf_dataset import bootstrap_criteria

OCCUPATIONS = ["farmer", "student", "street_vendor", "labourer", "artisan", "entrepreneur", "unemployed",
               "fisherman", "construction_worker", "weaver", "salaried", "self_employed", "artist",
               "sportsperson", "ex_serviceman", "journalist", "safai_karamchari", "teacher", "health_worker",
               "lawyer", "dairy_farmer"]
CATEGORIES = ["SC", "ST", "OBC", "General", "EWS", "Minority"]
MARITAL = ["never_married", "married", "widowed", "divorced", "separated"]
KEYS = ["states", "age", "gender", "occupation", "land_acres", "annual_income", "social_category",
        "disability", "bpl", "marital_status", "residence", "minority"]

# Criteria a person wrote: drafts from ingest/criteria_drafts.json, checklist imports and admin edits. No
# automatic pass (nightly refresh, criteria_batch) may overwrite these; only a person changes them.
HUMAN_SOURCES = ("manual-draft", "human", "admin-edit")


def is_protected(scheme: Dict[str, Any]) -> bool:
    """True when the scheme's criteria were verified or written by a person (keep them as they are)."""
    crit = scheme.get("criteria") or {}
    return scheme.get("verification") == "verified" or crit.get("_extracted_by") in HUMAN_SOURCES

# myScheme facet value -> our vocabulary (ingest.scraper.list_tags collects the facets)
TAG_OCCUPATION = {
    "Farmer": "farmer", "Dairy Farmer": "dairy_farmer", "Construction Worker": "construction_worker",
    "Unorganized Worker": "labourer", "Organized Worker": "salaried", "Fishermen": "fisherman",
    "Artists": "artist", "Artisans, Spinners & Weavers": "artisan", "Khadi Artisan": "artisan",
    "Coir Worker": "artisan", "Student": "student", "Sportsperson": "sportsperson",
    "Ex Servicemen": "ex_serviceman", "Journalist": "journalist", "Safai Karamchari": "safai_karamchari",
    "Teacher / Faculty": "teacher", "Street Vendor": "street_vendor", "Health Worker": "health_worker",
    "Lawyer / Law Graduate / Advocate": "lawyer",
}
TAG_EMPLOYMENT = {"Unemployed": "unemployed", "Self-Employed/ Entrepreneur": "self_employed"}
TAG_CASTE = {"Scheduled Caste (SC)": "SC", "Scheduled Tribe (ST)": "ST", "Other Backward Class (OBC)": "OBC",
             "General": "General", "Particularly Vulnerable Tribal Group (PVTG)": "ST",
             "De-Notified, Nomadic, and Semi-Nomadic (DNT) communities": "OBC"}
TAG_MARITAL = {"Never Married": "never_married", "Married": "married", "Widowed": "widowed",
               "Divorced": "divorced", "Separated": "separated"}
NO_AGE_LIMIT = (0, 100)

PROMPT = """You convert Indian government scheme eligibility rules into JSON for a rule engine.
Use ONLY conditions the text states. Use null when the text sets no condition on that field.

Fields:
- states: list of Indian state names in English, or ["ALL"] for a central scheme open everywhere
- age: {{"min": int|null, "max": int|null}} in years, or null
- gender: "male" | "female" | "any"
- occupation: list from {occupations}, or null
- land_acres: {{"min": number|null, "max": number|null}} (convert hectares x 2.47), or null
- annual_income: {{"min": int|null, "max": int|null}} family income in rupees per year (1 lakh = 100000), or null
- social_category: list from {categories}, or null
- disability: true if only for persons with disability, else null
- bpl: true if only for BPL / below-poverty-line households, else null
- marital_status: list from {marital}, or null (e.g. ["widowed"] for a widow pension)
- residence: "rural" | "urban" | null
- minority: true if only for religious minorities, else null
- any_one_of: list of groups for "any one of the following" / "at least one of" / "or" lists. Each group is an
  object with the fields above (e.g. {{"social_category": ["SC", "ST"], "disability": true, "bpl": true,
  "annual_income": {{"max": 800000}}}} means SC/ST OR disabled OR BPL OR income under 8 lakh). Fields inside a
  group must NOT also be set at the top level. [] when there is no such list.

Scheme state: {state}
Eligibility:
{eligibility}

Exclusions:
{exclusions}

Return only the JSON object."""

BATCH_PROMPT = """You convert Indian government scheme eligibility rules into JSON for a rule engine.
Use ONLY conditions each text states. Use null when a text sets no condition on that field.

Fields for every scheme:
- age: {{"min": int|null, "max": int|null}} in years, or null
- gender: "male" | "female" | "any"
- occupation: list from {occupations}, or null
- land_acres: {{"min": number|null, "max": number|null}} (convert hectares x 2.47), or null
- annual_income: {{"min": int|null, "max": int|null}} family income in rupees per year (1 lakh = 100000), or null
- social_category: list from {categories}, or null
- disability, bpl, minority: true if only for that group, else null
- marital_status: list from {marital}, or null
- residence: "rural" | "urban" | null
- any_one_of: list of groups for "any one of" / "at least one of" / "or" lists; each group is an object with the
  fields above (meet ANY field in it). Fields inside a group must NOT also be set at the top level. [] if none
- benefit_amount: the main cash benefit in rupees PER YEAR as an int (one-time amounts as they are), or null;
  null for loans, awards, savings limits and money paid only after a death or accident
- not_expressible: list of short plain-English conditions the fields above cannot hold (e.g. "from a
  North-Eastern state", "family member died in an accident", "studying engineering"), or []

{schemes}

Return one JSON object keyed by scheme id: {{"<id>": {{...fields}}, ...}}. Only the JSON."""


def _range(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict):
        return None
    out = {}
    for k in ("min", "max"):
        x = v.get(k)
        if isinstance(x, (int, float)) and x >= 0:
            out[k] = int(x) if float(x).is_integer() else round(float(x), 2)
    return out or None


def _choices(v: Any, allowed: List[str]) -> Optional[List[str]]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return None
    lookup = {a.lower(): a for a in allowed}
    out = [lookup[x.lower().replace(" ", "_")] for x in v if isinstance(x, str) and x.lower().replace(" ", "_") in lookup]
    return out or None


def normalise(raw: Dict[str, Any], state: str) -> Dict[str, Any]:
    """Validate an LLM result into the criteria schema; unknown keys and bad values are dropped."""
    states = raw.get("states")
    if not isinstance(states, list) or not states or not all(isinstance(s, str) for s in states):
        states = [state] if state != "ALL" else ["ALL"]
    states = list(dict.fromkeys("ALL" if s.strip().upper() == "ALL" else normalise_state(s) for s in states))
    if state != "ALL":
        states = [state]  # a state scheme is for that state, whatever the text implies
    gender = raw.get("gender") if raw.get("gender") in ("male", "female") else "any"
    groups = _groups(raw.get("any_one_of"))
    grouped = {o["field"] for g in groups for o in g}
    out = {
        "states": states,
        "age": _range(raw.get("age")),
        "gender": gender,
        "occupation": _choices(raw.get("occupation"), OCCUPATIONS),
        "land_acres": _range(raw.get("land_acres")),
        "annual_income": _range(raw.get("annual_income")),
        "social_category": _choices(raw.get("social_category"), CATEGORIES),
        "disability": True if raw.get("disability") is True else None,
        "bpl": True if raw.get("bpl") is True else None,
        "marital_status": _choices(raw.get("marital_status"), MARITAL),
        "residence": raw.get("residence") if raw.get("residence") in ("rural", "urban") else None,
        "minority": True if raw.get("minority") is True else None,
    }
    for fld in grouped & set(out):             # a field inside an "any one of" group is not required on its own
        out[fld] = None if fld != "gender" else "any"
    if groups:
        out["_any_of"] = groups
    return out


def _groups(raw: Any) -> List[List[Dict[str, Any]]]:
    """LLM "any_one_of" -> [[requirement option, ...], ...] (see backend.rules.special.option). Groups of one option
    are not groups: that option is simply required, so they are dropped here and the field stays top-level."""
    from backend.rules.special import option
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out = []
    for g in raw:
        if not isinstance(g, dict):
            continue
        clean = normalise_fields(g)
        opts = [o for o in (option(f, clean.get(f)) for f in GROUP_FIELDS) if o]
        if len(opts) >= 2:
            out.append(opts)
    return out


GROUP_FIELDS = ("social_category", "disability", "bpl", "minority", "occupation", "marital_status", "residence",
                "annual_income", "land_acres", "gender")


def normalise_fields(raw: Dict[str, Any]) -> Dict[str, Any]:
    """The field-level cleaning of normalise(), without states (used inside "any one of" groups)."""
    return {
        "age": _range(raw.get("age")),
        "gender": raw.get("gender") if raw.get("gender") in ("male", "female") else None,
        "occupation": _choices(raw.get("occupation"), OCCUPATIONS),
        "land_acres": _range(raw.get("land_acres")),
        "annual_income": _range(raw.get("annual_income")),
        "social_category": _choices(raw.get("social_category"), CATEGORIES),
        "disability": True if raw.get("disability") is True else None,
        "bpl": True if raw.get("bpl") is True else None,
        "marital_status": _choices(raw.get("marital_status"), MARITAL),
        "residence": raw.get("residence") if raw.get("residence") in ("rural", "urban") else None,
        "minority": True if raw.get("minority") is True else None,
    }


def extract_criteria(sections: Dict[str, str], state: str = "ALL", llm: Optional[LLM] = None) -> Dict[str, Any]:
    """Returns criteria plus "_extracted_by": "llm" | "regex" (ignored by the rule engine)."""
    llm = llm or get_llm()
    fallback = bootstrap_criteria(sections, state)
    elig = (sections.get("eligibility") or "")[:4000]
    if llm.is_fake or not elig:
        return {**fallback, "_extracted_by": "regex"}
    try:
        data = llm.complete_json(PROMPT.format(occupations=OCCUPATIONS, categories=CATEGORIES, marital=MARITAL,
                                               state=state,
                                               eligibility=elig, exclusions=(sections.get("exclusions") or "")[:1500]))
        if isinstance(data, dict):
            return {**normalise(data, state), "_extracted_by": "llm"}
    except Exception:  # noqa: BLE001 - regex result still stands
        pass
    return {**fallback, "_extracted_by": "regex"}


def criteria_from_tags(tags: Dict[str, List[str]], age_filter: Optional[Dict[str, Any]], state: str) -> Dict[str, Any]:
    """myScheme's own eligibility tags (+ the listing's age ranges) -> criteria. Free and official.

    A facet the scheme isn't tagged with means "no condition". Age: the widest range across the
    listing's per-group ranges; 0-100 means no age limit.
    """
    tags = tags or {}
    c: Dict[str, Any] = {k: None for k in KEYS}
    c["states"] = [state] if state != "ALL" else ["ALL"]
    genders = set(tags.get("gender") or [])
    c["gender"] = "female" if genders == {"Female"} else ("male" if genders == {"Male"} else "any")
    occ = [TAG_OCCUPATION[v] for v in tags.get("occupation") or [] if v in TAG_OCCUPATION]
    occ += [TAG_EMPLOYMENT[v] for v in tags.get("employmentStatus") or [] if v in TAG_EMPLOYMENT]
    if _only_yes(tags, "isStudent") and "student" not in occ:
        occ.append("student")
    c["occupation"] = list(dict.fromkeys(occ)) or None
    cats = list(dict.fromkeys(TAG_CASTE[v] for v in tags.get("caste") or [] if v in TAG_CASTE))
    # A facet that lists every value excludes nobody: no condition (not "must be all of them").
    c["social_category"] = cats if cats and not {"SC", "ST", "OBC", "General"} <= set(cats) else None
    if _only_yes(tags, "minority") and not c["social_category"]:
        c["minority"] = True
    if _only_yes(tags, "disability"):
        c["disability"] = True
    if _only_yes(tags, "isBpl"):
        c["bpl"] = True
    marital = list(dict.fromkeys(TAG_MARITAL[v] for v in tags.get("maritalStatus") or [] if v in TAG_MARITAL))
    c["marital_status"] = marital if marital and len(set(marital)) < len(set(TAG_MARITAL.values())) else None
    res = set(tags.get("residence") or [])
    c["residence"] = "rural" if res == {"Rural"} else ("urban" if res == {"Urban"} else None)
    c["age"] = _age_from_listing(age_filter)
    return c


def _only_yes(tags: Dict[str, List[str]], facet: str) -> bool:
    """A yes/no facet is a condition only when tagged Yes alone: tagged Yes and No, it is open to both."""
    vals = {str(v).strip().lower() for v in tags.get(facet) or []}
    return "yes" in vals and "no" not in vals


def _age_from_listing(age_filter: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(age_filter, dict) or not age_filter:
        return None
    lows = [r.get("gte") for r in age_filter.values() if isinstance(r, dict) and isinstance(r.get("gte"), (int, float))]
    highs = [r.get("lte") for r in age_filter.values() if isinstance(r, dict) and isinstance(r.get("lte"), (int, float))]
    lo = min(lows) if lows else None
    hi = max(highs) if highs else None
    out = {}
    if lo is not None and lo > NO_AGE_LIMIT[0]:
        out["min"] = int(lo)
    if hi is not None and hi < NO_AGE_LIMIT[1]:
        out["max"] = int(hi)
    return out or None


def merge_criteria(official: Dict[str, Any], extracted: Dict[str, Any]) -> Dict[str, Any]:
    """Official tags win on the fields they set; text extraction fills the rest (income, land, ...)."""
    out = dict(extracted or {})
    grouped = {o.get("field") for g in out.get("_any_of") or [] for o in g}
    for k, v in (official or {}).items():
        if k in grouped:
            continue      # one option of an "any one of" list (a BPL tag on "SC/ST or BPL or ..."), not a rule
        if k == "gender" and v == "any":
            out.setdefault("gender", "any")
            continue
        if v not in (None, [], {}):
            out[k] = v
    return out


def extract_criteria_batch(items: List[Dict[str, Any]], llm: Optional[LLM] = None,
                           size: int = 5) -> Dict[str, Dict[str, Any]]:
    """Several schemes per LLM call (5 by default: 5,000 schemes = 1,000 calls, inside the free tier).

    items = [{"slug", "state", "eligibility", "exclusions", "benefits"}] -> {slug: criteria (+ benefit_amount)}.
    Schemes the call drops fall back to the regex bootstrap.
    """
    llm = llm or get_llm()
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(items), size):
        group = items[i:i + size]
        if not llm.is_fake:
            blocks = []
            for n, it in enumerate(group, 1):
                blocks.append(f"### id {n} (state: {it.get('state') or 'ALL'})\nEligibility: "
                              f"{(it.get('eligibility') or '')[:2500]}\nExclusions: {(it.get('exclusions') or '')[:600]}"
                              f"\nBenefits: {(it.get('benefits') or '')[:600]}")
            try:
                data = llm.complete_json(BATCH_PROMPT.format(occupations=OCCUPATIONS, categories=CATEGORIES,
                                                             marital=MARITAL, schemes="\n\n".join(blocks)))
            except Exception:  # noqa: BLE001
                data = None
            if isinstance(data, dict):
                for n, it in enumerate(group, 1):
                    raw = data.get(str(n)) or data.get(n)
                    if isinstance(raw, dict):
                        crit = normalise(raw, it.get("state") or "ALL")
                        extra = raw.get("not_expressible")
                        if isinstance(extra, list):
                            crit["_not_expressible"] = [str(x)[:160] for x in extra if isinstance(x, str) and x.strip()][:6]
                        amt = raw.get("benefit_amount")
                        crit["_benefit_amount"] = int(amt) if isinstance(amt, (int, float)) and 0 < amt < 1e8 else None
                        out[it["slug"]] = {**crit, "_extracted_by": "llm"}
        for it in group:
            if it["slug"] not in out:
                secs = {"eligibility": it.get("eligibility") or "", "exclusions": it.get("exclusions") or ""}
                out[it["slug"]] = {**bootstrap_criteria(secs, it.get("state") or "ALL"), "_extracted_by": "regex"}
    return out


def diff_criteria(a: Dict[str, Any], b: Dict[str, Any]) -> List[str]:
    """Fields where two extractions disagree (used to flag page vs guideline-PDF conflicts)."""
    return [k for k in KEYS if (a or {}).get(k) != (b or {}).get(k)]

