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
_YEAR = re.compile(r"per\s+(?:annum|year)|/\s*(?:year|annum)|annually|yearly|a\s+year|\bp\.\s?a\b\.?|प्रति\s*वर्ष|सालाना|वार्षिक", re.I)
_NOT_A_GRANT = re.compile(r"loan|credit|interest|premium|insured|insurance cover|sum assured|cover of|"
                          r"turnover|income (?:limit|ceiling|up to|not exceed|from|between|less than|above|below|more than|exceeding)|"
                          r"annual income|family income|"
                          r"fee of|fees|deposit|contribution|project cost|investment|capital|ऋण|लोन|बीमा|"
                          r"award|prize|puraskar|पुरस्कार|savings|saving scheme|invest",
                          re.I)
# Money paid only if something happens (death, accident, disability from an accident): not "money you get".
_CONTINGENT = re.compile(r"in the event of|in case of (?:the )?(?:death|accident)|death of|deceased|accidental|"
                         r"funeral|last rites|मृत्यु|दुर्घटना", re.I)
MAX_REASONABLE = 5_000_000   # ignore project costs and the like
_RANGE_JOIN = re.compile(r"\s*(?:/-)?\s*(?:and|or|to|plus|-|–|—)\s*", re.I)
_SENTENCE_END = re.compile(r"(?<![Rr][Ss])(?<!No)\.\s|;|\n|>")   # a period word past this is another amount's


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
    skipped_end = -1          # end of the last amount skipped as not-a-grant ("income from ₹15,001 to ₹25,000")
    for m in _AMOUNT.finditer(text):
        window_start, prev_end = prev_end, m.end()
        if skipped_end >= 0 and _RANGE_JOIN.fullmatch(text[skipped_end:m.start()]):
            skipped_end = m.end()
            continue
        num, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        if not num:
            continue
        val = _to_int(num, unit)
        if not val or val > MAX_REASONABLE:
            continue
        before = text[max(window_start, m.start() - 70):m.start()]   # never past the previous amount
        after = text[m.end():m.end() + 40]
        if _NOT_A_GRANT.search(before[-45:]) or _NOT_A_GRANT.search(after[:25]):
            skipped_end = m.end()
            continue
        skipped_end = -1
        # The period belongs to this amount only: read up to the next amount, so "₹12,000 per annum (₹1,000 per
        # month)" is 12,000 a year, not 12,000 x 12. A yearly word right before it ("वार्षिक ₹12,000") counts too.
        nxt = _AMOUNT.search(text, m.end())
        own = after[:(nxt.start() - m.end()) if nxt else len(after)]
        if nxt and _RANGE_JOIN.fullmatch(own):
            # "₹400 to ₹1,000 per month", "₹7,560 and ₹10,500 per month": the period after the pair covers both
            nxt2 = _AMOUNT.search(text, nxt.end())
            own = text[nxt.end():min(nxt2.start() if nxt2 else len(text), nxt.end() + 40)]
        cut = _SENTENCE_END.search(own)       # a period word in the next sentence belongs to the next amount
        own = own[:cut.start()] if cut else own
        lead = before[-20:]
        y, mo = _YEAR.search(own), _MONTH.search(own)
        if mo and (not y or mo.start() < y.start()):
            val *= 12                          # "₹3,000 per month disbursed annually": monthly
        elif y or _YEAR.search(lead):
            pass                               # already yearly
        elif _MONTH.search(lead):
            val *= 12                          # "monthly pension of ₹400"
        return val if val <= MAX_REASONABLE else None
    return None
