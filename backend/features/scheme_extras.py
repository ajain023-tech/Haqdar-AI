"""Scheme detail extras: numbered apply steps and the official sentence behind each rule.

    apply_steps("Online: Step 1: Visit the portal. Step 2: Register ... Offline: Visit the block office.")
    -> [{"mode": "Online", "steps": ["Visit the portal.", "Register ..."]},
        {"mode": "Offline", "steps": ["Visit the block office."]}]

    evidence({"age": {"min": 18}, "gender": "female"}, "The applicant must be a woman aged 18 or above.")
    -> {"age": "The applicant must be a woman aged 18 or above.", "gender": "..."}

Deterministic, no LLM: the parsed text is myScheme's own, so a step or a rule is always quoted, never
written by a model ("no hallucination" made visible).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

_MODE = re.compile(r"(?:^|(?<=[.:\s]))(Online\s*-\s*via\s*CSC|Online|Offline|Through\s+CSC|Via\s+CSC)\s*:\s*", re.I)
_STEP = re.compile(r"\bStep\s*[-–]?\s*\d{1,2}\s*[:.)-]\s*", re.I)
_SENT = re.compile(r"(?<=[.?!।])\s+")
MAX_STEPS = 15

# Words that show a sentence states the rule for a criteria field.
FIELD_CUES: Dict[str, str] = {
    "age": r"\bage\b|\baged\b|years? (?:of age|old)|\d+\s*(?:to|-|and)\s*\d+\s*years|\byears\b",
    "annual_income": r"income|lakh|₹|rs\.?\s*\d|rupees|per annum",
    "land_acres": r"\bland|acre|hectare|bigha|cultivable",
    "gender": r"\bwom[ae]n\b|\bfemale|\bgirls?\b|\bwidow|\bmale\b|\bmen\b|mother|daughter|transgender",
    "occupation": r"farmer|student|worker|labour|artisan|weaver|fisher|vendor|entrepreneur|journalist|"
                  r"artist|sportsperson|ex-servicem|teacher|employ",
    "social_category": r"scheduled caste|scheduled tribe|\bsc\b|\bst\b|\bobc\b|backward|ews|economically weaker",
    "disability": r"disab|divyang|handicap|pwd",
    "bpl": r"\bbpl\b|below poverty|antyodaya|ration card",
    "marital_status": r"widow|married|unmarried|divorc|separated|spinster",
    "residence": r"rural|urban|village|town|city",
    "minority": r"minorit|muslim|christian|sikh|buddhist|jain|parsi",
    "states": r"resident|domicile|native|permanent",
}


def apply_steps(text: str) -> List[Dict[str, Any]]:
    """Application text -> [{"mode", "steps"}] (mode "" when the text names none)."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    parts: List[tuple] = []
    marks = list(_MODE.finditer(text))
    if not marks:
        parts.append(("", text))
    else:
        if marks[0].start() > 0 and text[:marks[0].start()].strip(" .:"):
            parts.append(("", text[:marks[0].start()]))
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            parts.append((_mode_label(m.group(1)), text[m.end():end]))
    out = []
    for mode, body in parts:
        steps = [s.strip(" .;") for s in (_STEP.split(body) if _STEP.search(body) else _SENT.split(body))]
        steps = [s + "." for s in steps if len(s) > 3][:MAX_STEPS]
        if steps:
            out.append({"mode": mode, "steps": steps})
    return out


def _mode_label(raw: str) -> str:
    low = raw.lower()
    if "csc" in low:
        return "Online - via CSC"
    return "Online" if low.startswith("online") else "Offline"


def evidence(criteria: Dict[str, Any], eligibility_text: str) -> Dict[str, str]:
    """For each condition in `criteria`, the first eligibility sentence that states it."""
    sentences = [s.strip() for s in _SENT.split(re.sub(r"\s+", " ", eligibility_text or "")) if len(s.strip()) > 8]
    out: Dict[str, str] = {}
    for field, cue in FIELD_CUES.items():
        val = (criteria or {}).get(field)
        if val in (None, [], {}, "any") or (field == "states" and "ALL" in (val or [])):
            continue
        hit = next((s for s in sentences if re.search(cue, s, re.I)), None)
        if hit:
            out[field] = hit[:400]
    return out
