"""Profile extractor (contract + minimal version; Person B owns the real one).

extract_profile(text, existing) -> dict with only eligibility fields. Never stores names, phone numbers
or Aadhaar: anything that is not in PROFILE_FIELDS is dropped before it reaches the LLM or the session.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from backend.core.states import STATES, find_state, normalise_state
from backend.providers.llm import LLM, get_fast_llm

PROFILE_FIELDS = ["state", "age", "gender", "occupation", "annual_income", "land_acres",
                  "social_category", "disability", "bpl", "marital_status", "residence", "minority"]

OCCUPATIONS = {
    "farmer": ["farmer", "kisan", "kisaan", "kheti", "किसान", "खेती"],
    "student": ["student", "studying", "padhai", "college", "छात्र", "छात्रा", "पढ़ाई", "vidyarthi"],
    "street_vendor": ["street vendor", "rehri", "thela", "ठेला", "रेहड़ी", "vendor"],
    "labourer": ["labour", "labor", "mazdoor", "majdoor", "मजदूर", "worker"],
    "unemployed": ["unemployed", "berozgar", "बेरोजगार", "no job", "naukri nahi"],
    "artisan": ["artisan", "weaver", "carpenter", "karigar", "कारीगर", "बुनकर"],
    "entrepreneur": ["business", "entrepreneur", "startup", "dukan", "दुकान", "vyapar", "व्यापार"],
    "fisherman": ["fisherman", "fishermen", "machhuara", "मछुआरा", "machli"],
    "construction_worker": ["construction worker", "mistri", "rajmistri", "राजमिस्त्री", "nirman shramik"],
    "dairy_farmer": ["dairy", "pashupalan", "पशुपालन", "doodh", "दूध"],
    "artist": ["artist", "kalakar", "कलाकार", "musician", "singer"],
    "sportsperson": ["sportsperson", "athlete", "khiladi", "खिलाड़ी", "player"],
    "ex_serviceman": ["ex-serviceman", "ex serviceman", "ex-army", "retired army", "purv sainik", "पूर्व सैनिक"],
    "journalist": ["journalist", "patrakar", "पत्रकार", "reporter"],
    "safai_karamchari": ["safai karamchari", "sanitation worker", "सफाई कर्मचारी", "safai"],
    "teacher": ["teacher", "shikshak", "शिक्षक", "lecturer", "professor"],
    "health_worker": ["asha worker", "anganwadi", "आशा", "आंगनवाड़ी", "health worker", "nurse"],
    "lawyer": ["lawyer", "advocate", "vakil", "वकील"],
    "salaried": ["salaried", "naukri", "नौकरी", "job in", "employee", "private job"],
}
OCCUPATION_ORDER = ["construction_worker", "safai_karamchari", "street_vendor", "fisherman", "dairy_farmer",
                    "ex_serviceman", "health_worker", "journalist", "lawyer", "teacher", "sportsperson", "artist",
                    "farmer", "student", "artisan", "entrepreneur", "unemployed", "salaried", "labourer"]  # specific before generic ("worker")

_HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Acres per bigha, by canonical state name. A bigha is a very different size from state to state (and
# sometimes district to district), so we only convert where a confirmed figure is listed here. Unknown
# state or no figure -> land_acres stays empty, the engine says "maybe" and the follow-up asks again.
BIGHA_ACRES: Dict[str, float] = {}
assert all(k in STATES for k in BIGHA_ACRES), "BIGHA_ACRES keys must be canonical state names"

_BIGHA = re.compile(r"bigha|बीघा|बिघा")


def bigha_to_acres(bigha: float, state: Optional[str]) -> Optional[float]:
    """Convert with the state's own bigha size, or None when the state or its size is unknown."""
    per = BIGHA_ACRES.get(normalise_state(state) or "")
    return round(bigha * per, 2) if per else None


def _rules_extract(text: str, state_hint: Optional[str] = None) -> Dict[str, Any]:
    """`state_hint` = the state already known for this user (for bigha); a state named in `text` wins."""
    t = text.translate(_HINDI_DIGITS)
    low = t.lower()
    out: Dict[str, Any] = {}

    # All 36 states / UTs; short codes (UP, MP, HP, TN, WB, AP) only in uppercase, as standalone words.
    state = find_state(t)
    if state:
        out["state"] = state

    m = re.search(r"(\d{1,3})\s*(?:years?|yrs?|saal|sal|वर्ष|साल)", low) or \
        re.search(r"(?:age|umar|umr|उम्र|आयु)\D{0,6}(\d{1,3})", low)
    if m and 0 < int(m.group(1)) < 120:
        out["age"] = int(m.group(1))

    if re.search(r"\b(woman|female|girl|lady|mahila|ladki|widow|vidhwa|vidhva|vidhava|aurat)\b|महिला|लड़की|बेटी|विधवा", low):
        out["gender"] = "female"
    elif re.search(r"\b(man|male|boy|ladka|purush)\b|पुरुष|लड़का", low):
        out["gender"] = "male"

    for occ in OCCUPATION_ORDER:
        if any(k in low for k in OCCUPATIONS[occ]):
            out["occupation"] = occ
            break

    inc = re.search(r"(?:income|aay|aamdani|kamai|आय|आमदनी|कमाई)\D{0,25}?([\d.,]+)\s*(lakh|lac|लाख|k|thousand|hazar|हजार)?", low)
    if inc:
        val = float(inc.group(1).replace(",", "") or 0)
        unit = inc.group(2) or ""
        if unit in ("lakh", "lac", "लाख"):
            val *= 100000
        elif unit in ("k", "thousand", "hazar", "हजार"):
            val *= 1000
        tail = low[inc.end():inc.end() + 25]
        if re.search(r"month|mahina|mahine|per month|महीन|मासिक|monthly", tail + low[max(0, inc.start() - 25):inc.start()]):
            val *= 12  # monthly income -> yearly
        out["annual_income"] = int(val)

    land = re.search(r"([\d.]+)\s*(acre|acres|एकड़|bigha|बीघा|बिघा|hectare|hectares|हेक्टेयर)", low)
    if land:
        acres: Optional[float] = float(land.group(1))
        if _BIGHA.fullmatch(land.group(2)):
            acres = bigha_to_acres(acres, out.get("state") or state_hint)  # None = size unknown: don't guess
        elif land.group(2).startswith(("hectare", "हेक्टेयर")):
            acres *= 2.47
        if acres is not None:
            out["land_acres"] = round(acres, 2)

    for cat in ("SC", "ST", "OBC", "EWS"):
        if re.search(rf"\b{cat}\b", t):
            out["social_category"] = cat
            break
    else:
        if re.search(r"\b(general|gen)\b|सामान्य", low):
            out["social_category"] = "General"

    if re.search(r"\b(widow|widowed|widower|vidhwa|vidhva|vidhava|vidhur)\b|विधवा|विधुर", low):
        out["marital_status"] = "widowed"
    elif re.search(r"\b(divorced|divorcee|talaak|talaq|talaakshuda)\b|तलाक", low):
        out["marital_status"] = "divorced"
    elif re.search(r"\b(separated)\b|परित्यक्ता", low):
        out["marital_status"] = "separated"
    elif re.search(r"\b(unmarried|not married|single|kunwari|avivahit)\b|अविवाहित|कुंवारी", low):
        out["marital_status"] = "never_married"
    elif re.search(r"\b(married|shaadi\s*shuda|shadishuda|vivahit)\b|विवाहित|शादीशुदा", low):
        out["marital_status"] = "married"

    if re.search(r"\b(village|rural|gaon|gaanv|gram)\b|गाँव|गांव|ग्रामीण", low):
        out["residence"] = "rural"
    elif re.search(r"\b(city|urban|town|shehar|shahar|nagar)\b|शहर|शहरी|नगर", low):
        out["residence"] = "urban"

    if re.search(r"\b(muslim|christian|sikh|buddhist|jain|parsi|minority|alpsankhyak)\b|मुस्लिम|ईसाई|सिख|बौद्ध|जैन|पारसी|अल्पसंख्यक", low):
        out["minority"] = True

    if re.search(r"disab|divyang|handicap|विकलांग|दिव्यांग", low):
        out["disability"] = True
    if re.search(r"\bbpl\b|below poverty|गरीबी रेखा|बीपीएल", low):
        out["bpl"] = not re.search(r"(no|nahi|nahin|नहीं|not)\s+(have\s+)?(a\s+)?(bpl|बीपीएल)|(bpl|बीपीएल)\s*(card)?\s*(nahi|नहीं|no)", low)
    return out


YES = re.compile(r"^\s*(yes|y|haan|ha|han|haa|ji|ji haan|hai|hain|है|हाँ|हां|जी|जी हाँ|bilkul)(?![\w\u0900-\u097F])", re.I)
NO = re.compile(r"^\s*(no|n|nahi|nahin|nhi|na|नहीं|ना|जी नहीं)(?![\w\u0900-\u097F])", re.I)


def answer_followup(text: str, fld: str) -> Dict[str, Any]:
    """Interpret a short reply to the follow-up question we just asked about `fld`."""
    t = text.strip().translate(_HINDI_DIGITS)
    low = t.lower()
    if fld == "land_acres" and _BIGHA.search(low):
        return {}  # "5 bigha" is never 5 acres; _rules_extract converts it if the state's size is known
    if fld == "marital_status" or fld == "residence":
        found = _rules_extract(t)
        if fld in found:
            return {fld: found[fld]}
        if fld == "marital_status" and re.search(r"\b(no|nahi|single)\b", low):
            return {"marital_status": "never_married"}
        return {}
    if fld in ("bpl", "disability", "minority"):
        if NO.search(low):
            return {fld: False}
        if YES.search(low):
            return {fld: True}
    elif fld in ("age", "annual_income", "land_acres"):
        m = re.search(r"[\d.,]+", low)
        if m and fld not in _rules_extract(t):
            val = float(m.group(0).replace(",", "") or 0)
            if fld == "annual_income" and re.search(r"lakh|lac|लाख", low):
                val *= 100000
            elif fld == "annual_income" and re.search(r"\bk\b|hazar|हजार|thousand", low):
                val *= 1000
            return {fld: int(val) if fld != "land_acres" else round(val, 2)}
    elif fld == "gender":
        if re.search(r"female|mahila|woman|महिला|aurat|lady", low):
            return {"gender": "female"}
        if re.search(r"\bmale\b|purush|man|पुरुष|aadmi", low):
            return {"gender": "male"}
    elif fld == "social_category":
        for cat in ("SC", "ST", "OBC", "EWS"):
            if re.search(rf"\b{cat}\b", t, re.I):
                return {"social_category": cat}
        if re.search(r"general|samanya|सामान्य", low):
            return {"social_category": "General"}
    return {}


def _llm_extract(llm: LLM, text: str) -> Dict[str, Any]:
    prompt = (
        "Extract the citizen's eligibility profile from the message (Hindi, Hinglish or English).\n"
        f"Return JSON with only these keys when stated: {', '.join(PROFILE_FIELDS)}.\n"
        "state = Indian state name in English; age, annual_income (INR per year), land_acres = numbers; "
        "gender = male|female; social_category = SC|ST|OBC|General|EWS; disability, bpl, minority = booleans; "
        "marital_status = never_married|married|widowed|divorced|separated; residence = rural|urban; "
        "occupation = one word like farmer, student, labourer, street_vendor, artisan, entrepreneur.\n"
        "If land is given in bigha, omit land_acres (bigha size differs by state; we convert it ourselves).\n"
        "Omit anything not stated. Never include names, phone numbers or ID numbers.\n\n"
        f"Message: {text}"
    )
    data = llm.complete_json(prompt)
    return data if isinstance(data, dict) else {}


def extract_profile(text: str, existing: Optional[Dict[str, Any]] = None, llm: Optional[LLM] = None,
                    pending: Optional[str] = None) -> Dict[str, Any]:
    """Merge fields found in `text` into `existing`. LLM first when available, regex as backstop.

    `pending` = the field our last follow-up asked about, so "haan" / "नहीं" / "45" fill it in.
    """
    llm = llm or get_fast_llm()
    known_state = (existing or {}).get("state")
    found = _rules_extract(text, state_hint=known_state)
    if pending:
        found = {**answer_followup(text, pending), **found}
    if not llm.is_fake:
        try:
            found.update({k: v for k, v in _llm_extract(llm, text).items() if v not in (None, "")})
        except Exception:  # noqa: BLE001 - regex result still stands
            pass
        if _BIGHA.search(text.lower()):
            # Only our per-state table converts bigha; never keep an LLM's own guess.
            rules_land = _rules_extract(text, state_hint=found.get("state") or known_state).get("land_acres")
            if rules_land is None:
                found.pop("land_acres", None)
            else:
                found["land_acres"] = rules_land
    if found.get("state"):
        found["state"] = normalise_state(found["state"])  # the LLM may say "Jammu & Kashmir" or "Orissa"
    merged = dict(existing or {})
    merged.update({k: v for k, v in found.items() if k in PROFILE_FIELDS and v is not None})
    return merged

