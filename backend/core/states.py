"""Canonical Indian states / UTs and their aliases: the single source of truth for state spellings.

Every place that stores or compares a state (HF loader, scraper parser, criteria extraction, profile
extractor, API schema, rule engine) goes through this module, so "Jammu & Kashmir", "J&K" and
"Jammu and Kashmir" all become the one spelling the database uses: "Jammu And Kashmir".

    canonical_state("j&k")            -> "Jammu And Kashmir"   (a whole value, e.g. a profile field)
    find_state("main TN se hoon")     -> "Tamil Nadu"          (free text: first state mentioned)

Short codes (UP, MP, HP, TN, WB, AP) are matched in free text only in uppercase and as standalone
words, so "set up", "Stand-Up India" or "help" never match a state.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional

# Spellings as they appear on myScheme pages and in the HF dump. Do not change one without migrating
# schemes.state and criteria->states in the database.
STATES: List[str] = [
    # 28 states
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
    # 8 union territories
    "Andaman And Nicobar Islands", "Chandigarh", "Dadra And Nagar Haveli And Daman And Diu", "Delhi",
    "Jammu And Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
]

# Extra spellings per state: English variants and old names, Hinglish, Hindi (Devanagari).
_ALIASES: Dict[str, List[str]] = {
    "Andhra Pradesh": ["andhra", "आंध्र प्रदेश", "आन्ध्र प्रदेश", "आंध्र"],
    "Arunachal Pradesh": ["arunachal", "अरुणाचल प्रदेश", "अरुणाचल"],
    "Assam": ["असम"],
    "Bihar": ["बिहार"],
    "Chhattisgarh": ["chattisgarh", "chhatisgarh", "छत्तीसगढ़"],
    "Goa": ["गोवा"],
    "Gujarat": ["गुजरात"],
    "Haryana": ["हरियाणा", "हरयाणा"],
    "Himachal Pradesh": ["himachal", "हिमाचल प्रदेश", "हिमाचल"],
    "Jharkhand": ["झारखंड", "झारखण्ड"],
    "Karnataka": ["कर्नाटक"],
    "Kerala": ["keralam", "केरल", "केरला"],
    "Madhya Pradesh": ["मध्य प्रदेश", "मध्यप्रदेश", "एमपी"],
    "Maharashtra": ["महाराष्ट्र"],
    "Manipur": ["मणिपुर"],
    "Meghalaya": ["मेघालय"],
    "Mizoram": ["मिज़ोरम", "मिजोरम"],
    "Nagaland": ["नागालैंड", "नगालैंड"],
    "Odisha": ["orissa", "ओडिशा", "उड़ीसा", "ओड़िशा"],
    "Punjab": ["panjab", "पंजाब"],
    "Rajasthan": ["राजस्थान"],
    "Sikkim": ["सिक्किम"],
    "Tamil Nadu": ["tamilnadu", "तमिलनाडु", "तमिल नाडु"],
    "Telangana": ["तेलंगाना", "तेलंगना"],
    "Tripura": ["त्रिपुरा"],
    "Uttar Pradesh": ["u.p.", "उत्तर प्रदेश", "उत्तरप्रदेश", "यूपी"],
    "Uttarakhand": ["uttaranchal", "उत्तराखंड", "उत्तराखण्ड"],
    "West Bengal": ["paschim banga", "पश्चिम बंगाल", "बंगाल"],
    "Andaman And Nicobar Islands": ["andaman and nicobar", "andaman nicobar",
                                    "andaman", "अंडमान और निकोबार", "अंडमान निकोबार", "अंडमान"],
    "Chandigarh": ["चंडीगढ़"],
    "Dadra And Nagar Haveli And Daman And Diu": ["dadra and nagar haveli", "daman and diu",
                                                 "dnh and dd", "dnhdd",
                                                 "दादरा और नगर हवेली", "दादरा नगर हवेली", "दमन और दीव", "दमन दीव"],
    "Delhi": ["new delhi", "nct of delhi", "dilli", "दिल्ली", "नई दिल्ली"],
    "Jammu And Kashmir": ["jammu kashmir", "j&k", "kashmir",
                          "जम्मू और कश्मीर", "जम्मू-कश्मीर", "जम्मू कश्मीर", "कश्मीर"],
    "Ladakh": ["लद्दाख"],
    "Lakshadweep": ["लक्षद्वीप"],
    "Puducherry": ["pondicherry", "pondy", "पुडुचेरी", "पांडिचेरी"],
}

# Two-letter codes: in free text only as uppercase standalone words ("UP", never "up" / "Stand-Up").
SHORT_CODES: Dict[str, str] = {
    "UP": "Uttar Pradesh", "MP": "Madhya Pradesh", "HP": "Himachal Pradesh", "TN": "Tamil Nadu",
    "WB": "West Bengal", "AP": "Andhra Pradesh",
}
_DOTTED_CODES = {"M.P.": "Madhya Pradesh", "H.P.": "Himachal Pradesh"}  # U.P. is in _ALIASES

# Letters, digits and Devanagari (incl. vowel signs, which \w does not cover) count as "inside a word".
_WORD = r"\wऀ-ॿ"


def _norm(s: str) -> str:
    """NFC + casefold + single spaces + "&" read as "and", so nukta forms (ड़ vs ड + ़), case and
    mixed spellings like myScheme's "Dadra & Nagar Haveli and Daman & Diu" never matter."""
    s = re.sub(r"\s*&\s*", " and ", unicodedata.normalize("NFC", s))
    return re.sub(r"\s+", " ", s).strip().casefold()


ALIASES: Dict[str, str] = {}   # normalised alias -> canonical name (case-insensitive aliases only)
for _state in STATES:
    ALIASES[_norm(_state)] = _state
    for _a in _ALIASES.get(_state, []):
        ALIASES[_norm(_a)] = _state
assert set(ALIASES.values()) == set(STATES) and len(STATES) == 36

_ALIAS_RE = re.compile(
    rf"(?<![{_WORD}\-])(?:{'|'.join(re.escape(a) for a in sorted(ALIASES, key=len, reverse=True))})(?![{_WORD}\-])")
_CODE_RE = re.compile(
    rf"(?<![{_WORD}\-.])(?:{'|'.join(re.escape(c) for c in sorted({**SHORT_CODES, **_DOTTED_CODES}, key=len, reverse=True))})"
    rf"(?![{_WORD}\-])")


def canonical_state(value: Optional[str]) -> Optional[str]:
    """A whole state value -> canonical spelling, or None if it is not a known state / UT.

    Case-insensitive, short codes included ("up", "J&K", "Orissa"). "ALL" is not a state.
    """
    if not value or not isinstance(value, str):
        return None
    key = _norm(value)
    return ALIASES.get(key) or SHORT_CODES.get(key.upper()) or _DOTTED_CODES.get(key.upper())


def normalise_state(value: Optional[str]) -> Optional[str]:
    """Canonical spelling when known, otherwise the value unchanged (never drops data)."""
    return canonical_state(value) or value


def find_state(text: str) -> Optional[str]:
    """First state / UT mentioned in free text (Hindi, Hinglish or English), or None."""
    if not text:
        return None
    # Same steps as _norm (minus strip), so positions from both scans line up.
    prepped = re.sub(r"\s+", " ", re.sub(r"\s*&\s*", " and ", unicodedata.normalize("NFC", text)))
    hits = [(m.start(), -len(m.group(0)), ALIASES[m.group(0)]) for m in _ALIAS_RE.finditer(prepped.casefold())]
    hits += [(m.start(), -len(m.group(0)), {**SHORT_CODES, **_DOTTED_CODES}[m.group(0)]) for m in _CODE_RE.finditer(prepped)]
    return min(hits)[2] if hits else None


# Big cities / district towns -> state, for "I live in Lucknow". Only unambiguous names: a city that exists in two
# states (Aurangabad, Bilaspur, Hamirpur, Pratapgarh, ...) is left out, so the follow-up asks for the state instead.
_CITIES: Dict[str, List[str]] = {
    "Uttar Pradesh": ["lucknow", "लखनऊ", "kanpur", "कानपुर", "varanasi", "banaras", "वाराणसी", "बनारस", "prayagraj",
                      "allahabad", "प्रयागराज", "agra", "आगरा", "meerut", "मेरठ", "ghaziabad", "गाज़ियाबाद", "गाजियाबाद",
                      "noida", "नोएडा", "gorakhpur", "गोरखपुर", "bareilly", "बरेली", "aligarh", "अलीगढ़", "moradabad",
                      "मुरादाबाद", "jhansi", "झांसी", "ayodhya", "अयोध्या", "mathura", "मथुरा", "saharanpur", "सहारनपुर",
                      "firozabad", "etawah", "sitapur", "सीतापुर", "hardoi", "हरदोई", "barabanki", "बाराबंकी", "azamgarh",
                      "आजमगढ़", "jaunpur", "जौनपुर", "ballia", "बलिया", "gonda", "गोंडा", "bahraich", "बहराइच", "lakhimpur",
                      "unnao", "उन्नाव", "rae bareli", "raebareli", "रायबरेली", "sultanpur", "सुल्तानपुर", "mirzapur",
                      "मिर्ज़ापुर", "deoria", "देवरिया", "shahjahanpur", "budaun", "muzaffarnagar"],
    "Bihar": ["patna", "पटना", "muzaffarpur", "मुजफ्फरपुर", "bhagalpur", "भागलपुर", "darbhanga",
              "दरभंगा", "purnia", "पूर्णिया", "begusarai", "बेगूसराय", "arrah", "chhapra", "छपरा", "siwan",
              "सीवान", "nalanda", "नालंदा", "samastipur", "समस्तीपुर", "sitamarhi", "motihari", "madhubani", "मधुबनी",
              "katihar", "saharsa", "bettiah", "hajipur", "हाजीपुर", "buxar", "बक्सर"],
    "Rajasthan": ["jaipur", "जयपुर", "jodhpur", "जोधपुर", "udaipur", "उदयपुर", "ajmer", "अजमेर",
                  "bikaner", "बीकानेर", "alwar", "अलवर", "bharatpur", "भरतपुर", "sikar", "सीकर", "barmer", "बाड़मेर",
                  "jaisalmer", "जैसलमेर", "bhilwara", "भीलवाड़ा", "chittorgarh", "चित्तौड़गढ़", "tonk", "टोंक", "nagaur",
                  "नागौर", "churu", "चूरू", "jhunjhunu", "झुंझुनू", "dausa", "दौसा", "banswara", "बांसवाड़ा", "dungarpur"],
    "Madhya Pradesh": ["bhopal", "भोपाल", "indore", "इंदौर", "gwalior", "ग्वालियर", "jabalpur", "जबलपुर", "ujjain",
                       "उज्जैन", "rewa", "रीवा", "satna", "सतना", "ratlam", "रतलाम", "chhindwara",
                       "छिंदवाड़ा", "vidisha", "विदिशा", "morena", "मुरैना", "bhind", "भिंड", "shivpuri", "dewas", "देवास"],
    "Maharashtra": ["mumbai", "bombay", "मुंबई", "pune", "पुणे", "nagpur", "नागपुर", "nashik", "नाशिक", "thane", "ठाणे",
                    "solapur", "सोलापुर", "kolhapur", "कोल्हापुर", "amravati", "अमरावती", "nanded", "नांदेड़", "latur",
                    "लातूर", "akola", "अकोला", "jalgaon", "जलगांव", "ahmednagar", "ahilyanagar", "sangli", "सांगली",
                    "satara", "सातारा", "beed", "बीड", "yavatmal", "यवतमाल", "wardha", "वर्धा", "chandrapur", "चंद्रपुर",
                    "sambhajinagar"],
    "Gujarat": ["ahmedabad", "अहमदाबाद", "surat", "सूरत", "vadodara", "baroda", "वडोदरा", "rajkot", "राजकोट",
                "bhavnagar", "भावनगर", "jamnagar", "जामनगर", "gandhinagar", "गांधीनगर", "junagadh", "जूनागढ़", "bhuj", "kutch", "kachchh", "mehsana", "morbi"],
    "Karnataka": ["bengaluru", "bangalore", "बेंगलुरु", "बैंगलोर", "mysuru", "mysore", "मैसूर", "hubli", "hubballi",
                  "dharwad", "mangaluru", "mangalore", "belagavi", "belgaum", "kalaburagi", "gulbarga", "davanagere",
                  "ballari", "bellary", "shivamogga", "shimoga", "tumakuru", "tumkur", "vijayapura", "raichur"],
    "Tamil Nadu": ["chennai", "madras", "चेन्नई", "coimbatore", "madurai", "मदुरै", "tiruchirappalli", "trichy", "salem",
                   "tirunelveli", "erode", "vellore", "thoothukudi", "tuticorin", "thanjavur", "dindigul", "kanchipuram"],
    "Kerala": ["thiruvananthapuram", "trivandrum", "kochi", "cochin", "ernakulam", "kozhikode", "calicut", "thrissur",
               "kollam", "kannur", "alappuzha", "alleppey", "palakkad", "malappuram", "kottayam"],
    "Telangana": ["hyderabad", "हैदराबाद", "warangal", "वारंगल", "karimnagar", "nizamabad", "khammam", "secunderabad"],
    "Andhra Pradesh": ["visakhapatnam", "vizag", "vijayawada", "guntur", "nellore", "tirupati", "kurnool", "kakinada",
                       "rajahmundry", "amaravati andhra", "anantapur", "kadapa"],
    "West Bengal": ["kolkata", "calcutta", "कोलकाता", "howrah", "हावड़ा", "durgapur", "asansol", "siliguri", "सिलीगुड़ी",
                    "bardhaman", "burdwan", "malda", "kharagpur", "murshidabad", "darjeeling", "दार्जिलिंग"],
    "Odisha": ["bhubaneswar", "भुवनेश्वर", "cuttack", "कटक", "rourkela", "sambalpur", "berhampur",
               "brahmapur", "balasore", "koraput", "mayurbhanj"],
    "Punjab": ["ludhiana", "लुधियाना", "amritsar", "अमृतसर", "jalandhar", "जालंधर", "patiala", "पटियाला", "bathinda",
               "mohali", "मोहाली", "pathankot", "moga", "ferozepur", "firozpur"],
    "Haryana": ["gurugram", "gurgaon", "गुरुग्राम", "गुड़गांव", "faridabad", "फरीदाबाद", "panipat", "पानीपत", "ambala",
                "अंबाला", "rohtak", "रोहतक", "hisar", "हिसार", "karnal", "करनाल", "sonipat", "सोनीपत", "panchkula",
                "bhiwani", "sirsa", "jind", "kurukshetra", "rewari"],
    "Delhi": ["new delhi", "नई दिल्ली", "dilli", "दिल्ली"],
    "Jharkhand": ["ranchi", "रांची", "jamshedpur", "जमशेदपुर", "dhanbad", "धनबाद", "bokaro", "बोकारो", "hazaribagh",
                  "deoghar", "देवघर", "giridih", "dumka"],
    "Chhattisgarh": ["raipur", "रायपुर", "bhilai", "भिलाई", "durg", "दुर्ग", "korba", "कोरबा", "rajnandgaon", "jagdalpur",
                     "ambikapur"],
    "Uttarakhand": ["dehradun", "देहरादून", "haridwar", "हरिद्वार", "rishikesh", "ऋषिकेश", "haldwani", "हल्द्वानी",
                    "nainital", "नैनीताल", "roorkee", "rudrapur", "almora", "अल्मोड़ा"],
    "Himachal Pradesh": ["shimla", "शिमला", "dharamshala", "धर्मशाला", "solan", "सोलन", "kullu", "कुल्लू",
                         "manali", "मनाली", "kangra", "कांगड़ा", "chamba"],
    "Assam": ["guwahati", "गुवाहाटी", "dibrugarh", "डिब्रूगढ़", "silchar", "jorhat", "tezpur", "nagaon", "tinsukia"],
    "Jammu And Kashmir": ["srinagar", "श्रीनगर", "jammu city", "anantnag", "baramulla", "udhampur", "kathua"],
    "Goa": ["panaji", "panjim", "margao", "vasco da gama", "mapusa"],
    "Tripura": ["agartala"], "Meghalaya": ["shillong"], "Manipur": ["imphal"], "Mizoram": ["aizawl"],
    "Nagaland": ["kohima", "dimapur"], "Arunachal Pradesh": ["itanagar"], "Sikkim": ["gangtok"],
    "Chandigarh": ["चंडीगढ़"], "Puducherry": ["pondicherry", "pondy"], "Ladakh": ["leh", "kargil"],
}
CITY_STATE: Dict[str, str] = {c: s for s, cities in _CITIES.items() for c in cities}
_CITY_RE = re.compile(rf"(?<![{_WORD}\-])(?:{'|'.join(re.escape(c) for c in sorted(CITY_STATE, key=len, reverse=True))})"
                      rf"(?![{_WORD}\-])")


def find_city_state(text: str) -> Optional[str]:
    """State of the first known city named in free text ("Lucknow" -> Uttar Pradesh), or None."""
    if not text:
        return None
    m = _CITY_RE.search(unicodedata.normalize("NFC", text).casefold())
    return normalise_state(CITY_STATE[m.group(0)]) if m else None
