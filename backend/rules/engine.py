"""Deterministic rule engine: profile x criteria -> eligible / maybe / no, with a reason per field.

evaluate(profile, schemes, lang="en") -> List[Verdict], sorted eligible > maybe > no.

Criteria JSON (null = no condition):
    states, age{min,max}, gender, occupation[], land_acres{min,max}, annual_income{min,max},
    social_category[], disability, bpl, marital_status[], residence (rural|urban), minority
A required field missing from the profile makes the scheme "maybe" and is listed in `missing`
(the follow-up picker asks for it). A scheme with no conditions at all is "maybe", never "eligible":
its criteria simply haven't been extracted yet. Matching only age and/or state is also "maybe": nearly
everyone passes those, so "eligible" needs at least one specific condition (gender, work, category,
income, land, BPL, disability, marital status, residence, minority) to be confirmed, unless the scheme's
criteria were written or verified by a person (then an age band can be the whole rule). Reasons come back in the user's language.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from backend.core.states import normalise_state
from backend.rules.special import education_rank, effective_criteria, label as req_label, requirements

ORDER = {"eligible": 0, "maybe": 1, "no": 2}

# Occupations that satisfy a criterion for another (a fisherman or dairy farmer counts as a farmer
# for most agriculture schemes; construction workers are labourers).
OCCUPATION_IMPLIES = {
    "fisherman": {"farmer"}, "construction_worker": {"labourer"}, "weaver": {"artisan"},
    "street_vendor": {"self_employed"}, "artisan": {"self_employed"}, "entrepreneur": {"self_employed"},
    "dairy_farmer": {"farmer"}, "farmer": {"dairy_farmer"}, "safai_karamchari": {"labourer"},
}
# A separated person counts as married for "married women" schemes; divorced/separated go together.
MARITAL_IMPLIES = {"separated": {"married", "divorced"}, "divorced": {"separated"}}

T = {
    "en": {
        "state_only": "only for residents of {v}", "state_ok": "you live in {v}",
        "below_min": "{label} {v} is below the minimum {lim}", "above_max": "{label} {v} is above the maximum {lim}",
        "within": "{label} {v} is within the limit", "gender_only": "only for {v} applicants",
        "gender_ok": "{v} applicant", "one_of": "{label} must be {v}", "is": "{label}: {v}",
        "flag_only": "only for {v}", "flag_ok": "{v}", "no_rules": "eligibility rules not extracted yet; check the official page",
        "general_only": "only general conditions (age / state) could be checked; read the official rules",
        "age": "Age", "annual_income": "Family income ₹", "land_acres": "Land (acres)", "occupation": "occupation",
        "social_category": "category", "disability": "persons with disability", "bpl": "BPL households",
        "female": "female", "male": "male",
        "marital_status": "marital status", "residence": "area", "minority": "religious minorities",
        "never_married": "unmarried", "married": "married", "widowed": "widowed", "divorced": "divorced",
        "separated": "separated", "rural": "rural", "urban": "urban",
    },
    "hi": {
        "state_only": "सिर्फ़ {v} के निवासियों के लिए", "state_ok": "आप {v} में रहते हैं",
        "below_min": "{label} {v} न्यूनतम सीमा {lim} से कम है", "above_max": "{label} {v} अधिकतम सीमा {lim} से ज़्यादा है",
        "within": "{label} {v} सीमा के अंदर है", "gender_only": "सिर्फ़ {v} आवेदकों के लिए",
        "gender_ok": "{v} आवेदक", "one_of": "{label} {v} होना चाहिए", "is": "{label}: {v}",
        "flag_only": "सिर्फ़ {v} के लिए", "flag_ok": "{v}", "no_rules": "पात्रता नियम अभी दर्ज नहीं हैं; आधिकारिक पेज देखें",
        "general_only": "सिर्फ़ सामान्य शर्तें (उम्र / राज्य) जाँची जा सकीं; आधिकारिक नियम पढ़ें",
        "age": "उम्र", "annual_income": "पारिवारिक आय ₹", "land_acres": "ज़मीन (एकड़)", "occupation": "पेशा",
        "social_category": "वर्ग", "disability": "दिव्यांग व्यक्तियों", "bpl": "बीपीएल परिवारों",
        "female": "महिला", "male": "पुरुष",
        "marital_status": "वैवाहिक स्थिति", "residence": "क्षेत्र", "minority": "अल्पसंख्यकों",
        "never_married": "अविवाहित", "married": "विवाहित", "widowed": "विधवा/विधुर", "divorced": "तलाकशुदा",
        "separated": "अलग रह रहे", "rural": "ग्रामीण", "urban": "शहरी",
    },
    "hinglish": {
        "state_only": "sirf {v} ke residents ke liye", "state_ok": "aap {v} mein rehte hain",
        "below_min": "{label} {v} minimum {lim} se kam hai", "above_max": "{label} {v} maximum {lim} se zyada hai",
        "within": "{label} {v} limit ke andar hai", "gender_only": "sirf {v} applicants ke liye",
        "gender_ok": "{v} applicant", "one_of": "{label} {v} hona chahiye", "is": "{label}: {v}",
        "flag_only": "sirf {v} ke liye", "flag_ok": "{v}", "no_rules": "eligibility rules abhi extract nahi hue; official page dekhein",
        "general_only": "sirf general shartein (umar / state) check ho payin; official rules padhein",
        "age": "Umar", "annual_income": "Family income ₹", "land_acres": "Zameen (acre)", "occupation": "kaam",
        "social_category": "category", "disability": "divyang logon", "bpl": "BPL parivaron",
        "female": "mahila", "male": "purush",
        "marital_status": "marital status", "residence": "area", "minority": "minority community",
        "never_married": "unmarried", "married": "shaadishuda", "widowed": "vidhwa/vidhur", "divorced": "talaakshuda",
        "separated": "alag", "rural": "gaon", "urban": "shehar",
    },
}


@dataclass
class Verdict:
    scheme_id: int
    slug: str
    name: str
    verdict: str                      # eligible | maybe | no
    reasons: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    also_check: List[str] = field(default_factory=list)   # official conditions the engine cannot check
    # "Why this result": every condition checked, in order: {"field", "status": ok | fail | unknown, "text"}
    checks: List[Dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _fmt(n: float) -> str:
    if float(n).is_integer():
        n = int(n)
        return f"{n:,}" if n >= 10000 else str(n)
    return f"{n:g}"


def _occupations(value: Any) -> set:
    vals = {value} if isinstance(value, str) else set(value or [])
    for v in list(vals):
        vals |= OCCUPATION_IMPLIES.get(v, set())
    return vals


def _human_criteria(scheme: Dict[str, Any]) -> bool:
    c = scheme.get("criteria") or {}
    return scheme.get("verification") == "verified" or c.get("_extracted_by") == "manual-draft"


UNKNOWN = {"en": "not known yet: {v}", "hi": "अभी पता नहीं: {v}", "hinglish": "abhi pata nahi: {v}"}
FIELD_NAMES = {
    "en": {"labour_card": "registered with the labour board?", "family_death": "a death in the family?",
           "marriage_planned": "a marriage coming up?", "pregnant": "pregnant?", "education": "education",
           "children": "children", "girl_children": "daughters", "state": "state"},
    "hi": {"labour_card": "श्रम बोर्ड में पंजीकरण?", "family_death": "परिवार में किसी की मृत्यु?",
           "marriage_planned": "शादी होने वाली है?", "pregnant": "गर्भवती?", "education": "पढ़ाई",
           "children": "बच्चे", "girl_children": "बेटियाँ", "state": "राज्य"},
}


def _check_requirement(req: Dict[str, Any], profile: Dict[str, Any]) -> Optional[bool]:
    """True = met, False = not met, None = the profile doesn't say."""
    op, fld = req["op"], req.get("field")
    if op == "never":
        return False
    if op == "confirm":
        return None
    if op == "either":                      # met if any option is met; unknown if none is met but one is unknown
        results = [_check_requirement(o, profile) for o in req.get("options") or []]
        return True if True in results else (None if None in results else False)
    val = profile.get(fld) if fld else None
    if op == "any_of":
        if fld == "state":
            return None if not val else normalise_state(val) in {normalise_state(x) for x in req["values"]}
        if fld != "occupation":
            return None if not val else val in req["values"]
        return None if not val else bool(_occupations(val) & set(req["values"]))
    if op == "true":
        return None if val is None else bool(val)
    if op == "min":
        if fld == "girl_children" and profile.get("gender") == "female" and profile.get("age") is not None \
                and float(profile["age"]) < 18:
            return True                      # the girl herself is the beneficiary
        if val is None and fld == "children" and profile.get("girl_children"):
            val = profile["girl_children"]
        return None if val is None else float(val) >= float(req["value"])
    if op == "max":
        return None if val is None else float(val) <= float(req["value"])
    if op == "min_level":
        return None if not val else education_rank(val) >= education_rank(req["value"])
    return None


def evaluate_one(profile: Dict[str, Any], scheme: Dict[str, Any], lang: str = "en") -> Verdict:
    t = T.get(lang, T["en"])
    c, _groups = effective_criteria(scheme)    # "any one of" lists come back as groups inside requirements()
    special = requirements(scheme)
    v = Verdict(scheme["id"], scheme["slug"], scheme["name"], "eligible", also_check=list(special["open"]))
    fails: List[str] = []
    ok: List[str] = []
    general = 0   # matches on age / state only: true of most people, so not enough for "eligible"

    def note(fld: str, status: str, text: str) -> None:
        v.checks.append({"field": fld, "status": status, "text": text})

    def fail(fld: str, text: str) -> None:
        fails.append(text)
        note(fld, "fail", text)

    def good(fld: str, text: str) -> None:
        ok.append(text)
        note(fld, "ok", text)

    def unknown(fld: str, text: str) -> None:
        if fld not in v.missing:
            v.missing.append(fld)
        note(fld, "unknown", UNKNOWN.get(lang, UNKNOWN["en"]).format(v=text))

    # Both sides through the same alias map, so "J&K" vs "Jammu And Kashmir" can't silently turn into "no".
    states = [normalise_state(x) for x in (c.get("states") or ["ALL"])]
    if "ALL" not in states:
        p_state = normalise_state(profile.get("state"))
        if not p_state:
            unknown("state", t["state_only"].format(v=", ".join(states)))
        elif p_state not in states:
            fail("state", t["state_only"].format(v=", ".join(states)))
        else:
            good("state", t["state_ok"].format(v=p_state))

    for key in ("age", "annual_income", "land_acres"):
        rng = c.get(key)
        if not rng or (rng.get("min") is None and rng.get("max") is None):
            continue
        if profile.get(key) is None:
            unknown(key, t[key])
            continue
        val = float(profile[key])
        lo, hi = rng.get("min"), rng.get("max")
        if lo is not None and val < lo:
            fail(key, t["below_min"].format(label=t[key], v=_fmt(val), lim=_fmt(lo)))
        elif hi is not None and val > hi:
            fail(key, t["above_max"].format(label=t[key], v=_fmt(val), lim=_fmt(hi)))
        else:
            good(key, t["within"].format(label=t[key], v=_fmt(val)))
            general += key == "age"

    gender = c.get("gender") or "any"
    if gender in ("male", "female"):
        if not profile.get("gender"):
            unknown("gender", t["gender_only"].format(v=t[gender]))
        elif profile["gender"] != gender:
            fail("gender", t["gender_only"].format(v=t[gender]))
        else:
            good("gender", t["gender_ok"].format(v=t[gender]))

    allowed = c.get("occupation")
    if allowed:
        if not profile.get("occupation"):
            unknown("occupation", t["one_of"].format(label=t["occupation"], v=" / ".join(allowed)))
        elif not (_occupations(profile["occupation"]) & set(allowed)):
            fail("occupation", t["one_of"].format(label=t["occupation"], v=" / ".join(allowed)))
        else:
            good("occupation", t["is"].format(label=t["occupation"], v=profile["occupation"]))

    cats = c.get("social_category")
    if cats:
        if not profile.get("social_category"):
            unknown("social_category", t["one_of"].format(label=t["social_category"], v=" / ".join(cats)))
        elif profile["social_category"] not in cats:
            fail("social_category", t["one_of"].format(label=t["social_category"], v=" / ".join(cats)))
        else:
            good("social_category", t["is"].format(label=t["social_category"], v=profile["social_category"]))

    marital = c.get("marital_status")
    if marital:
        wanted = t["one_of"].format(label=t["marital_status"], v=" / ".join(t.get(m, m) for m in marital))
        if not profile.get("marital_status"):
            unknown("marital_status", wanted)
        else:
            have = {profile["marital_status"]} | MARITAL_IMPLIES.get(profile["marital_status"], set())
            if not have & set(marital):
                fail("marital_status", wanted)
            else:
                good("marital_status", t["is"].format(label=t["marital_status"],
                                                      v=t.get(profile["marital_status"], profile["marital_status"])))

    area = c.get("residence")
    if area in ("rural", "urban"):
        if not profile.get("residence"):
            unknown("residence", t["flag_only"].format(v=t[area]))
        elif profile["residence"] != area:
            fail("residence", t["flag_only"].format(v=t[area]))
        else:
            good("residence", t["is"].format(label=t["residence"], v=t[area]))

    for flag in ("disability", "bpl", "minority"):
        if c.get(flag) is True:
            if profile.get(flag) is None:
                unknown(flag, t["flag_only"].format(v=t[flag]))
            elif not profile[flag]:
                fail(flag, t["flag_only"].format(v=t[flag]))
            else:
                good(flag, t["flag_ok"].format(v=t[flag]))

    # special conditions read from the scheme's name and official condition lines (rules/special.py)
    confirm: List[str] = []      # narrow groups the profile can't express: at best "maybe"
    for req in special["requires"]:
        who = req_label(req, lang)
        met = _check_requirement(req, profile)
        fld = req.get("field") or req["key"]
        if req["op"] == "never":
            fail(fld, t["flag_only"].format(v=who))
        elif req["op"] == "confirm":
            confirm.append(who)
            note(fld, "unknown", who)
        elif met is None and req["op"] == "either" and not req.get("field"):
            # ask about the options the profile doesn't answer yet (BPL? category? ...)
            for o in req.get("options") or []:
                if _check_requirement(o, profile) is None and (o.get("field") or o["key"]) not in v.missing:
                    v.missing.append(o.get("field") or o["key"])
            note(fld, "unknown", UNKNOWN.get(lang, UNKNOWN["en"]).format(v=t["flag_only"].format(v=who)))
        elif met is None:
            unknown(fld, t["flag_only"].format(v=who))
        elif not met:
            fail(fld, t["flag_only"].format(v=who))
        elif req.get("soft"):
            confirm.append(who)        # an inferred "any one of" group: met, but the official list must be checked
            note(fld, "unknown", who)
        else:
            good(fld, t["flag_ok"].format(v=who))
    for text in v.also_check:
        note("_text", "unknown", text)

    if fails:
        v.verdict, v.reasons = "no", fails
    elif v.missing or confirm:
        v.verdict, v.reasons = "maybe", ok + confirm
    elif not ok:
        v.verdict, v.reasons = "maybe", [t["no_rules"]]
    elif general == len(ok) and not _human_criteria(scheme):
        # Machine-extracted rules that only bound age / state: likely incomplete. Rules a person wrote or
        # verified are trusted (for PMJJBY / PMSBY / APY the age band really is the whole rule).
        v.verdict, v.reasons = "maybe", ok + [t["general_only"]]
    else:
        v.reasons = ok
    return v


def evaluate(profile: Dict[str, Any], schemes: List[Dict[str, Any]], lang: Optional[str] = "en") -> List[Verdict]:
    out = [evaluate_one(profile, s, lang or "en") for s in schemes]
    # eligible first; within a verdict, schemes with more matched conditions (more specific) first
    out.sort(key=lambda x: (ORDER[x.verdict], len(x.missing), -len(x.reasons), x.name))
    return out
