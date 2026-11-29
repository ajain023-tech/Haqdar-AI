"""Profile extractor (contract + minimal version; Person B owns the real one).

extract_profile(text, existing) -> dict with only eligibility fields. Never stores names, phone numbers
or Aadhaar: anything that is not in PROFILE_FIELDS is dropped before it reaches the LLM or the session.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from backend.providers.llm import LLM, get_fast_llm

PROFILE_FIELDS = ["state", "age", "gender", "occupation", "annual_income", "land_acres",
                  "social_category", "disability", "bpl", "marital_status", "residence", "minority"]

# All 28 states + 8 union territories, as myScheme names them, with common English / Hindi / short forms.
STATES = {
    "Andhra Pradesh": ["andhra pradesh", "andhra", "आंध्र प्रदेश", "AP"],
    "Arunachal Pradesh": ["arunachal pradesh", "arunachal", "अरुणाचल प्रदेश"],
    "Assam": ["assam", "असम"],
    "Bihar": ["bihar", "बिहार"],
    "Chhattisgarh": ["chhattisgarh", "chattisgarh", "छत्तीसगढ़", "CG"],
    "Goa": ["goa", "गोवा"],
    "Gujarat": ["gujarat", "गुजरात"],
    "Haryana": ["haryana", "हरियाणा"],
    "Himachal Pradesh": ["himachal pradesh", "himachal", "हिमाचल प्रदेश", "हिमाचल", "HP"],
    "Jharkhand": ["jharkhand", "झारखंड", "झारखण्ड"],
    "Karnataka": ["karnataka", "कर्नाटक"],
    "Kerala": ["kerala", "केरल"],
    "Madhya Pradesh": ["madhya pradesh", "मध्य प्रदेश", "MP", "M.P."],
    "Maharashtra": ["maharashtra", "महाराष्ट्र"],
    "Manipur": ["manipur", "मणिपुर"],
    "Meghalaya": ["meghalaya", "मेघालय"],
    "Mizoram": ["mizoram", "मिज़ोरम", "मिजोरम"],
    "Nagaland": ["nagaland", "नागालैंड"],
    "Odisha": ["odisha", "orissa", "ओडिशा", "उड़ीसा"],
    "Punjab": ["punjab", "पंजाब"],
    "Rajasthan": ["rajasthan", "राजस्थान"],
    "Sikkim": ["sikkim", "सिक्किम"],
    "Tamil Nadu": ["tamil nadu", "tamilnadu", "तमिलनाडु", "TN"],
    "Telangana": ["telangana", "तेलंगाना"],
    "Tripura": ["tripura", "त्रिपुरा"],
    "Uttar Pradesh": ["uttar pradesh", "उत्तर प्रदेश", "यूपी", "UP", "U.P."],
    "Uttarakhand": ["uttarakhand", "uttaranchal", "उत्तराखंड", "उत्तराखण्ड"],
    "West Bengal": ["west bengal", "bengal", "पश्चिम बंगाल", "बंगाल", "WB"],
    "Andaman and Nicobar Islands": ["andaman and nicobar", "andaman", "अंडमान"],
    "Chandigarh": ["chandigarh", "चंडीगढ़"],
    "Dadra & Nagar Haveli and Daman & Diu": ["dadra and nagar haveli", "dadra", "daman and diu", "daman", "दमन", "दादरा"],
    "Delhi": ["delhi", "new delhi", "दिल्ली", "NCT"],
    "Jammu and Kashmir": ["jammu and kashmir", "jammu & kashmir", "jammu", "kashmir", "जम्मू", "कश्मीर", "J&K", "JK"],
    "Ladakh": ["ladakh", "leh", "लद्दाख"],
    "Lakshadweep": ["lakshadweep", "लक्षद्वीप"],
    "Puducherry": ["puducherry", "pondicherry", "पुडुचेरी"],
}
# Short codes are matched only in UPPERCASE and as standalone words ("set up", "UK visa" aside).
SHORT_STATE_CODES = {a.lower() for names in STATES.values() for a in names if a.isupper() or a.replace(".", "").isupper()}
STATE_ALIASES = {a.lower(): state for state, names in STATES.items() for a in names}
STATE_NAMES = set(STATES)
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


def _rules_extract(text: str) -> Dict[str, Any]:
    t = text.translate(_HINDI_DIGITS)
    low = t.lower()
    out: Dict[str, Any] = {}

    for alias, state in sorted(STATE_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias in SHORT_STATE_CODES:
            # "UP"/"MP" only as an uppercase standalone code, so "Stand-Up India" or "set up" don't match.
            hit = re.search(rf"(?<![\w\-]){re.escape(alias.upper())}(?![\w\-])", t)
        else:
            hit = re.search(rf"(?<![\w\-]){re.escape(alias)}(?![\w\-])", low)
        if hit:
            out["state"] = state
            break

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

    land = re.search(r"([\d.]+)\s*(acre|acres|एकड़|bigha|बीघा|hectare|hectares|हेक्टेयर)", low)
    if land:
        acres = float(land.group(1))
        if land.group(2) in ("bigha", "बीघा"):
            acres *= 0.62  # UP pucca bigha ≈ 0.62 acre
        elif land.group(2).startswith(("hectare", "हेक्टेयर")):
            acres *= 2.47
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
    found = _rules_extract(text)
    if pending:
        found = {**answer_followup(text, pending), **found}
    if not llm.is_fake:
        try:
            found.update({k: v for k, v in _llm_extract(llm, text).items() if v not in (None, "")})
        except Exception:  # noqa: BLE001 - regex result still stands
            pass
    if found.get("state"):
        found["state"] = normalise_state(found["state"])
    merged = dict(existing or {})
    merged.update({k: v for k, v in found.items() if k in PROFILE_FIELDS and v is not None})
    return merged


def normalise_state(name: str) -> str:
    """Any spelling of a state/UT ("J&K", "Orissa", "बंगाल") -> myScheme's name; unknown names unchanged."""
    if not isinstance(name, str):
        return name
    if name in STATE_NAMES:
        return name
    return STATE_ALIASES.get(name.strip().lower(), name.strip())
