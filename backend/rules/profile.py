"""Profile extractor (contract + minimal version; Person B owns the real one).

extract_profile(text, existing) -> dict with only eligibility fields. Never stores names, phone numbers
or Aadhaar: anything that is not in PROFILE_FIELDS is dropped before it reaches the LLM or the session.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from backend.core.states import STATES, find_city_state, find_state, normalise_state
from backend.providers.llm import LLM, get_fast_llm

PROFILE_FIELDS = ["state", "age", "gender", "occupation", "annual_income", "land_acres",
                  "social_category", "disability", "bpl", "marital_status", "residence", "minority",
                  "education", "pregnant", "children", "girl_children", "ration_card", "ex_serviceman",
                  "labour_card", "family_death", "marriage_planned"]

OCCUPATIONS = {
    "farmer": ["farmer", "kisan", "kisaan", "kheti", "किसान", "खेती"],
    "student": ["student", "studying", "padhai", "college", "छात्र", "छात्रा", "पढ़ाई", "vidyarthi"],
    "street_vendor": ["street vendor", "rehri", "thela", "ठेला", "रेहड़ी", "vendor"],
    "labourer": ["labour", "labor", "mazdoor", "majdoor", "mazduri", "majduri", "मजदूर", "मज़दूर", "मजदूरी", "मज़दूरी",
                 "worker"],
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
    "researcher": ["researcher", "scientist", "phd scholar", "research scholar", "postdoc", "वैज्ञानिक", "शोधकर्ता"],
    "tea_worker": ["tea garden", "tea estate", "tea plantation", "chai bagan", "chai bagaan", "चाय बागान"],
    "salaried": ["salaried", "naukri", "नौकरी", "job in", "employee", "private job"],
}
OCCUPATION_ORDER = ["tea_worker", "researcher", "construction_worker", "safai_karamchari", "street_vendor", "fisherman", "dairy_farmer",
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


_DEV = "\u0900-\u097F"
# Someone else: "my father is a farmer", "meri maa vidhwa hai", "my son is 5 years old". Facts about the person
# (age, gender, work, marital status, disability, pregnancy, education) are read only from the other clauses;
# household facts (state, income, land, category, children, BPL, a death in the family) from the whole message.
_RELATIVE = (r"father|mother|dad|daddy|mom|mummy|mum|papa|maa|ma|pita|pitaji|mata|mataji|husband|wife|son|sons|daughter|"
             r"daughters|brother|sister|parents?|grand(?:father|mother|son|daughter)|dada|dadi|nana|nani|pati|patni|"
             r"beta|bete|beti|betiyan|bhai|behen|bahan|sasur|saas|uncle|aunt|chacha|chachi|mama|mami|bachcha|bachche|"
             r"child|kid|friend|neighbou?r")
_OTHER = re.compile(
    rf"\b(my|mere|meri|mera|hamare|hamari|hamara|our|his|her|their|uske|uski|unke|unki)\s+(?:\w+\s+)?({_RELATIVE})\b|"
    rf"\b({_RELATIVE})\s+(is|was|are|were|hai|hain|tha|thi|the|works?|does)\b|"
    r"(मेरे|मेरी|मेरा|हमारे|हमारी|उसके|उसकी|उनके)\s+(पिता|पिताजी|पापा|माँ|मां|माता|पति|पत्नी|बेटा|बेटी|बेटे|भाई|बहन|दादा|"
    r"दादी|नाना|नानी|सास|ससुर|बच्चे|बच्चा)", re.I)
_CLAUSE = re.compile(r"[,.;!?।\n]+|\s(?:and|but|aur|lekin|magar|while)\s|\sऔर\s|\sलेकिन\s|\sमगर\s", re.I)
_NEG_BEFORE = re.compile(r"(?:\b(?:not|no|never|non|nahi|nahin|nhi)|नहीं|ना|न)\s+(?:(?:an?|a|the|any|koi|कोई)\s+)?$", re.I)
_NEG_AFTER = re.compile(rf"^\s*(?:(?:hoon|hu|hun|hai|हूँ|हूं|है)\s+)?(?:nahi|nahin|nhi|na|नहीं|ना)(?![\w{_DEV}])", re.I)


def _self_text(low: str) -> str:
    """The clauses of a message that are about the person writing, not about a relative."""
    return " , ".join(c for c in _CLAUSE.split(low) if c and not _OTHER.search(c))


def _negated(text: str, start: int, end: int) -> bool:
    """True when the match at text[start:end] is denied: "not a farmer", "kisan nahi hoon", "दिव्यांग नहीं हूँ"."""
    return bool(_NEG_BEFORE.search(text[max(0, start - 18):start]) or _NEG_AFTER.search(text[end:end + 24]))


def _said(pattern: str, text: str) -> Optional[bool]:
    """True = stated, False = denied ("I am not disabled"), None = not mentioned. First mention wins."""
    for m in re.finditer(pattern, text, re.I):
        return not _negated(text, m.start(), m.end())
    return None


_COUNT_AFTER = re.compile(r"^\s*(kids?|children|child|bachch?e|bacche|बच्चे|बच्चों|sons?|daughters?|bete|beti|betiy|"
                          r"बेटे|बेटी|बेटियाँ|acres?|एकड़|bigha|बीघा|hectares?|lakh|lac|लाख|crore|cr\b|करोड़|thousand|"
                          r"hazar|हजार|members?|log|people|%|rs|rupees?|₹|km|kg)", re.I)
_UNITS = {"lakh": 100_000, "lac": 100_000, "लाख": 100_000, "crore": 10_000_000, "cr": 10_000_000,
          "करोड़": 10_000_000, "k": 1_000, "thousand": 1_000, "hazar": 1_000, "हजार": 1_000, "हज़ार": 1_000}


def _age(low: str) -> Optional[int]:
    for pat in (r"(\d{1,3})\s*(?:years?|yrs?|saal|sal|वर्ष|साल)(?![\w" + _DEV + r"])",
                r"(?:age|umar|umr|उम्र|आयु)\D{0,6}(\d{1,3})",
                r"(?:\bi am|\bi'm|\bim|\bmain|\bmai|मैं)\s+(\d{1,3})(?![\d.])"):
        for m in re.finditer(pat, low):
            if _COUNT_AFTER.match(low[m.end():]):
                continue                    # "5 kids", "2 acres", "50 lakh" are not ages
            if 0 < int(m.group(1)) < 120:
                return int(m.group(1))
    for clause in _CLAUSE.split(low):       # "Geeta, 24, pregnant": a number on its own, in an adult range
        if re.fullmatch(r"\s*(\d{2})\s*", clause or "") and 15 <= int(clause) <= 99:
            return int(clause)
    return None


def _rules_extract(text: str, state_hint: Optional[str] = None) -> Dict[str, Any]:
    """`state_hint` = the state already known for this user (for bigha); a state named in `text` wins."""
    t = text.translate(_HINDI_DIGITS)
    low = t.lower()
    me = _self_text(low)       # clauses about the person, not a relative
    out: Dict[str, Any] = {}

    # All 36 states / UTs; short codes (UP, MP, HP, TN, WB, AP) only in uppercase, as standalone words. A named
    # state wins over a city ("Lucknow" = Uttar Pradesh only when no state is named).
    state = find_state(t) or find_city_state(t)
    if state:
        out["state"] = state

    age = _age(me)
    if age is not None:
        out["age"] = age

    if _said(r"\b(woman|female|girl|lady|mahila|ladki|aurat)\b|महिला|लड़की", me) or \
            _said(r"\b(widow|vidhwa|vidhva|vidhava)\b|विधवा", me) is True:
        out["gender"] = "female"
    elif re.search(r"\b(man|male|boy|ladka|purush)\b|पुरुष|लड़का", me):
        out["gender"] = "male"
    elif re.search(rf"(rehti|rahti|karti|kamati|padhti|hoti)(?![\w{_DEV}])|रहती|करती|कमाती|पढ़ती|होती", me):
        out["gender"] = "female"        # Hindi verbs carry gender: "main kheti karti hoon"

    for occ in OCCUPATION_ORDER:
        hit = next((m for k in OCCUPATIONS[occ] for m in re.finditer(re.escape(k), me)
                    if not _negated(me, m.start(), m.end())), None)
        if hit:
            out["occupation"] = occ
            break

    inc = re.search(r"(?:income|salary|earning|earns?|kamai|kamata|kamati|kamate|package|ctc|tankhwah|aay|aamdani|"
                    r"आय|आमदनी|कमाई|वेतन|तनख्वाह)\D{0,25}?([\d.,]+)\s*(lakh|lac|लाख|crore|cr\b|करोड़|k\b|thousand|hazar|"
                    r"हजार|हज़ार)?", low)
    if inc:
        val = float(inc.group(1).replace(",", "").rstrip(".") or 0)
        val *= _UNITS.get((inc.group(2) or "").strip(), 1)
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

    if re.search(r"\b(unmarried|not married|single|kunwari|avivahit)\b|अविवाहित|कुंवारी", me):
        out["marital_status"] = "never_married"
    elif _said(r"\b(widow|widowed|widower|vidhwa|vidhva|vidhava|vidhur)\b|विधवा|विधुर", me):
        out["marital_status"] = "widowed"
    elif _said(r"\b(divorced|divorcee|talaak|talaq|talaakshuda)\b|तलाक", me):
        out["marital_status"] = "divorced"
    elif _said(r"\b(separated)\b|परित्यक्ता", me):
        out["marital_status"] = "separated"
    elif _said(r"\b(married|shaadi\s*shuda|shadishuda|vivahit)\b|विवाहित|शादीशुदा", me):
        out["marital_status"] = "married"

    if re.search(r"\b(village|rural|gaon|gaanv|gram)\b|गाँव|गांव|ग्रामीण", low):
        out["residence"] = "rural"
    elif re.search(r"\b(city|urban|town|shehar|shahar|nagar)\b|शहर|शहरी|नगर", low):
        out["residence"] = "urban"

    minority = _said(r"\b(muslim|christian|sikh|buddhist|jain|parsi|minority|alpsankhyak)\b|मुस्लिम|ईसाई|सिख|बौद्ध|जैन|पारसी|"
                     r"अल्पसंख्यक", low)
    if minority is not None:
        out["minority"] = minority

    _extract_family(t, low, out, me)
    if out.get("pregnant") and "gender" not in out:
        out["gender"] = "female"

    disabled = _said(r"disab\w*|divyang|handicap\w*|विकलांग|दिव्यांग", me)
    if disabled is not None:
        out["disability"] = disabled
    if re.search(r"\bbpl\b|below poverty|गरीबी रेखा|बीपीएल", low):
        out["bpl"] = not re.search(r"(no|nahi|nahin|नहीं|not)\s+(have\s+)?(a\s+)?(bpl|बीपीएल)|(bpl|बीपीएल)\s*(card)?\s*(nahi|नहीं|no)", low)
    return out


_COUNT_WORDS = {"one": 1, "ek": 1, "एक": 1, "two": 2, "do": 2, "दो": 2, "three": 3, "teen": 3, "तीन": 3,
                "four": 4, "char": 4, "chaar": 4, "चार": 4, "five": 5, "paanch": 5, "पांच": 5, "पाँच": 5}
_NUM = r"(\d{1,2}|one|two|three|four|five|ek|do|teen|char|chaar|paanch|एक|दो|तीन|चार|पांच|पाँच)"
EDUCATION_WORDS = [
    ("postgraduate", r"\b(ph\.? ?d|post-?graduat\w*|m\.?a\b|m\.?sc|m\.?com|mba|masters?|m\.?tech)\b|स्नातकोत्तर"),
    ("graduate", r"\b(graduat\w*|b\.?a\b|b\.?sc|b\.?com|b\.?tech|degree)\b|स्नातक"),
    ("higher_secondary", r"\b(12th|class 12|intermediate|inter pass|higher secondary)\b|12वीं|इंटर"),
    ("secondary", r"\b(10th|class 10|matric|high school|secondary)\b|10वीं|हाईस्कूल"),
    ("primary", r"\b(5th|class 5|primary)\b|प्राथमिक"),
    ("none", r"\b(illiterate|never (went to|attended) school|anpadh|unpadh)\b|अनपढ़|निरक्षर"),
]


def _count(word: str) -> int:
    return int(word) if word.isdigit() else _COUNT_WORDS.get(word, 0)


def _extract_family(t: str, low: str, out: Dict[str, Any], me: Optional[str] = None) -> None:
    """Daughters / children, pregnancy, education, labour card, a death or a marriage in the family.
    `me` = the clauses about the person themselves (pregnancy and education are theirs, not a relative's)."""
    me = low if me is None else me
    m = re.search(_NUM + r"\s*(daughters?|betiy[aā]n?|beti|ladkiy[aā]n|बेटियाँ|बेटियां|बेटी|लड़कियाँ|लड़कियां)", low)
    if m:
        out["girl_children"] = _count(m.group(1))
    elif re.search(r"\b(a|my|one|ek)\s+(daughter|beti)\b|एक बेटी|मेरी बेटी", low):
        out["girl_children"] = 1
    m = re.search(_NUM + r"\s*(children|kids|bachch?e|bacche|बच्चे|बच्चों|संतान)", low)
    if m:
        out["children"] = _count(m.group(1))
    sons = re.search(_NUM + r"\s*(sons?|bete|बेटे)\b", low)
    if "girl_children" in out and "children" not in out:
        out["children"] = out["girl_children"] + (_count(sons.group(1)) if sons else 0)
    if re.search(r"\b(no children|no kids|koi bachcha nahi)\b|कोई बच्चा नहीं|संतान नहीं", low):
        out["children"], out["girl_children"] = 0, 0
    pregnant = _said(r"\b(pregnant|garbhvati|garbhwati|expecting a baby)\b|गर्भवती|गर्भ से", me)
    if pregnant is not None:
        out["pregnant"] = pregnant
    for level, pat in EDUCATION_WORDS:
        if re.search(pat, me):
            out["education"] = level
            break
    if re.search(r"\b(labou?r card|shramik card|bocw|registered (construction )?worker|e-?shram)\b|श्रमिक कार्ड|"
                 r"लेबर कार्ड|ई-श्रम", low):
        out["labour_card"] = not re.search(r"(no|nahi|नहीं)\s+(labou?r|shramik)|(card|कार्ड)\s*(nahi|नहीं)", low)
    if re.search(r"\b(died|passed away|death of|death (ho|hui|huyi|hua)|expired|guzar gay\w*|mrityu|maut)\b|मृत्यु|गुज़र गए|गुजर गए|देहांत|"
                 r"निधन|मौत", low):
        out["family_death"] = True
    if re.search(r"\b(daughter'?s? (marriage|wedding)|beti ki shaadi|shaadi (hone|karni)|marriage (is )?(coming|planned))"
                 r"\b|बेटी की शादी|शादी होने वाली|विवाह होने", low):
        out["marriage_planned"] = True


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
    if fld == "education":
        for level, pat in EDUCATION_WORDS:
            if re.search(pat, low):
                return {"education": level}
        if NO.search(low):
            return {"education": "none"}
        return {}
    if fld in ("children", "girl_children"):
        m = re.search(_NUM, low)
        if NO.search(low):
            return {fld: 0}
        if m:
            return {fld: _count(m.group(1))}
        if YES.search(low):
            return {fld: 1}
        return {}
    if fld in ("bpl", "disability", "minority", "pregnant", "labour_card", "family_death", "marriage_planned",
               "ex_serviceman"):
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
        "education = none|primary|secondary|higher_secondary|graduate|postgraduate (highest completed); "
        "pregnant, ex_serviceman = booleans; children, girl_children = counts of the person's children; "
        "ration_card = AAY (Antyodaya) | PHH (priority household) | NPHH | none; "
        "labour_card = registered with the labour / construction workers' board; family_death = an earning family "
        "member died; marriage_planned = a (daughter's) marriage is coming up (all booleans).\n"
        "If land is given in bigha, omit land_acres (bigha size differs by state; we convert it ourselves).\n"
        "Only facts about the person writing: 'my father is a farmer, I am 20' -> age 20, no occupation; a relative's "
        "age or job is not theirs (household facts like income, land, children, BPL, state do count).\n"
        "A denied fact is false or omitted: 'not a farmer' -> no occupation farmer; 'दिव्यांग नहीं हूँ' / 'not disabled' "
        "-> disability false.\n"
        "'5 kids' is children = 5, never age 5. 1 crore = 10000000, 1 lakh = 100000; monthly amounts x 12.\n"
        "If only a city or district is named, give its state (Lucknow -> Uttar Pradesh, Patna -> Bihar).\n"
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

