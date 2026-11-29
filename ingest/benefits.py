"""Benefit amount: the main cash benefit a scheme states, in rupees per year (one-time amounts as they are).

    estimate_amount("₹6,000 per year in three instalments")      -> 6000
    estimate_amount("Rs. 1,000 per month pension")               -> 12000
    estimate_amount("Loan up to ₹10 lakh at 4% interest")        -> None   (a loan is not money you get)

Free and deterministic; used for the "you may be eligible for ₹X/year" total. The batched LLM pass
(ingest/criteria_batch.py) may refine it. Always shown as an estimate with the official page linked.
"""
from __future__ import annotations

import re
from typing import Optional

_AMOUNT = re.compile(
    r"(?:₹|rs\.?|inr|rupees?)\s*([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|thousand|k\b)?"
    r"|([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|thousand)?\s*(?:/-|rupees|rs\.?\b|₹)",
    re.I)
_MONTH = re.compile(r"per\s+month|/\s*month|monthly|a\s+month|प्रति\s*माह|प्रतिमाह|मासिक", re.I)
_YEAR = re.compile(r"per\s+(?:annum|year)|/\s*(?:year|annum)|annually|yearly|a\s+year|p\.?\s?a\.?\b|प्रति\s*वर्ष|सालाना|वार्षिक", re.I)
_NOT_A_GRANT = re.compile(r"loan|credit|interest|premium|insured|insurance cover|sum assured|cover of|"
                          r"turnover|income (?:limit|ceiling|up to|not exceed)|annual income|family income|"
                          r"fee of|fees|deposit|contribution|project cost|investment|capital|ऋण|लोन|बीमा|"
                          r"award|prize|puraskar|पुरस्कार|savings|saving scheme|invest",
                          re.I)
# Money paid only if something happens (death, accident, disability from an accident): not "money you get".
_CONTINGENT = re.compile(r"in the event of|in case of (?:the )?(?:death|accident)|death of|deceased|accidental|"
                         r"funeral|last rites|मृत्यु|दुर्घटना", re.I)
MAX_REASONABLE = 5_000_000   # ignore project costs and the like


def _to_int(num: str, unit: Optional[str]) -> Optional[int]:
    try:
        v = float(num.replace(",", ""))
    except ValueError:
        return None
    u = (unit or "").lower()
    if u.startswith(("lakh", "lac")):
        v *= 100_000
    elif u.startswith("crore"):
        v *= 10_000_000
    elif u in ("thousand", "k"):
        v *= 1000
    return int(v) if v >= 100 else None   # "Rs. 5" is not a benefit


def estimate_amount(text: Optional[str]) -> Optional[int]:
    """Rupees per year of the first grant-like amount in `text`, else None."""
    if not text:
        return None
    if _CONTINGENT.search(text[:600]):
        return None
    prev_end = 0
    for m in _AMOUNT.finditer(text):
        window_start, prev_end = prev_end, m.end()
        num, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        if not num:
            continue
        val = _to_int(num, unit)
        if not val or val > MAX_REASONABLE:
            continue
        before = text[max(window_start, m.start() - 70):m.start()]   # never past the previous amount
        after = text[m.end():m.end() + 40]
        if _NOT_A_GRANT.search(before[-45:]) or _NOT_A_GRANT.search(after[:25]):
            continue
        if _MONTH.search(after) or _MONTH.search(before[-20:]):
            val *= 12
        return val if val <= MAX_REASONABLE else None
    return None
