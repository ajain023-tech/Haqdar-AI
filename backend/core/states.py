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
    "Andaman And Nicobar Islands": ["andaman and nicobar", "andaman & nicobar", "andaman nicobar",
                                    "andaman", "अंडमान और निकोबार", "अंडमान निकोबार", "अंडमान"],
    "Chandigarh": ["चंडीगढ़"],
    "Dadra And Nagar Haveli And Daman And Diu": ["dadra and nagar haveli", "dadra & nagar haveli",
                                                 "daman and diu", "daman & diu", "dnh and dd", "dnhdd",
                                                 "दादरा और नगर हवेली", "दादरा नगर हवेली", "दमन और दीव", "दमन दीव"],
    "Delhi": ["new delhi", "nct of delhi", "dilli", "दिल्ली", "नई दिल्ली"],
    "Jammu And Kashmir": ["jammu & kashmir", "jammu kashmir", "j&k", "j & k", "kashmir",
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
    """NFC + casefold + single spaces, so nukta forms (ड़ vs ड + ़) and case never matter."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip().casefold()


ALIASES: Dict[str, str] = {}   # normalised alias -> canonical name (case-insensitive aliases only)
for _state in STATES:
    ALIASES[_norm(_state)] = _state
    for _a in _ALIASES.get(_state, []):
        ALIASES[_norm(_a)] = _state
# "X and Y" and "X & Y" are the same spelling.
for _a, _state in list(ALIASES.items()):
    if " and " in _a:
        ALIASES.setdefault(_a.replace(" and ", " & "), _state)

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
    nfc = re.sub(r"\s+", " ", unicodedata.normalize("NFC", text))
    hits = [(m.start(), -len(m.group(0)), ALIASES[_norm(m.group(0))]) for m in _ALIAS_RE.finditer(nfc.casefold())]
    hits += [(m.start(), -len(m.group(0)), {**SHORT_CODES, **_DOTTED_CODES}[m.group(0)]) for m in _CODE_RE.finditer(nfc)]
    return min(hits)[2] if hits else None
