"""Fake-scheme checker: paste a WhatsApp forward, learn whether the scheme exists in official data.

    check_message("PM Free Laptop Yojana 2026: register at bit.ly/xyz, fee Rs 99", store, index)
    -> {"verdict": "not_found", "named": "PM Free Laptop Yojana", "matches": [...nearest real schemes],
        "red_flags": ["asks for a fee", "link is not a government site"], "advice": "..."}

Deterministic (no LLM): the scheme-name index used by the chat router, keyword search over official
text, and red-flag patterns common in scheme scams. "official" needs >= 60% of the forward's
distinctive name words in one real scheme's name, the same rule the chat uses before answering.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from backend.agent.router import NAME_GENERIC, SchemeIndex, named_phrase
from backend.rag.store import Filters, Store, tokenize

MATCH_SHARE = 0.6
GOV_SUFFIXES = (".gov.in", ".nic.in", ".gov", "india.gov.in")

RED_FLAGS = [
    ("fee", r"registration fee|processing fee|pay\s*(?:rs|₹|inr)|fee of|शुल्क|फीस|pay now|paytm|upi id|gpay"),
    ("otp", r"\botp\b|one time password|ओटीपी|pin\b|cvv"),
    ("bank", r"bank details|account number|atm card|debit card|खाता संख्या|बैंक डिटेल"),
    ("forward", r"forward (?:this|to)|share (?:this|with) \d+|10 groups|सभी ग्रुप|आगे भेजें|फॉरवर्ड"),
    ("urgency", r"last date today|only today|aaj hi|आज ही|limited seats|जल्दी करें|hurry"),
    ("freebie", r"free (?:laptop|mobile|smartphone|phone|recharge|data|scooty|bike|tablet)|फ्री (?:लैपटॉप|मोबाइल|रिचार्ज)|मुफ्त (?:लैपटॉप|मोबाइल|रिचार्ज)"),
]
FLAG_TEXT = {
    "en": {"fee": "asks you to pay a fee (official schemes don't charge to apply online)",
           "otp": "asks for an OTP or PIN (never share these)",
           "bank": "asks for bank or card details",
           "forward": "asks you to forward it to others",
           "urgency": "pushes you to act today",
           "freebie": "promises a free gadget or recharge, a common scam pattern",
           "link": "its link is not a government website ({host})"},
    "hi": {"fee": "शुल्क माँगता है (सरकारी योजनाएँ ऑनलाइन आवेदन के पैसे नहीं लेतीं)",
           "otp": "ओटीपी या पिन माँगता है (इन्हें कभी साझा न करें)",
           "bank": "बैंक या कार्ड की जानकारी माँगता है",
           "forward": "दूसरों को आगे भेजने को कहता है",
           "urgency": "आज ही करने का दबाव डालता है",
           "freebie": "मुफ्त गैजेट या रिचार्ज का वादा, यह आम धोखाधड़ी है",
           "link": "इसका लिंक सरकारी वेबसाइट नहीं है ({host})"},
}
ADVICE = {
    "en": {"official": "This matches an official scheme. Apply only through the official page linked here.",
           "similar": "We couldn't find a scheme with this exact name. These real schemes are the closest; "
                      "check the official page before sharing any details.",
           "not_found": "We couldn't find this scheme in official government data (myScheme.gov.in). "
                        "Treat the message as suspicious.",
           "scam": " The message also shows signs of a scam: don't pay, don't share OTPs, don't click its link."},
    "hi": {"official": "यह एक आधिकारिक योजना से मेल खाता है। आवेदन सिर्फ़ यहाँ दिए आधिकारिक पेज से करें।",
           "similar": "इस नाम की योजना नहीं मिली। ये असली योजनाएँ सबसे मिलती-जुलती हैं; कोई भी जानकारी देने से पहले "
                      "आधिकारिक पेज देखें।",
           "not_found": "यह योजना सरकारी आँकड़ों (myScheme.gov.in) में नहीं मिली। इस संदेश को संदिग्ध मानें।",
           "scam": " संदेश में धोखाधड़ी के संकेत भी हैं: पैसे न दें, ओटीपी न बताएँ, इसका लिंक न खोलें।"},
}


def red_flags(text: str, lang: str = "en") -> List[str]:
    t = FLAG_TEXT.get(lang, FLAG_TEXT["en"])
    low = text.lower()
    out = [t[key] for key, pat in RED_FLAGS if re.search(pat, low)]
    for url in re.findall(r"(?:https?://|www\.)[^\s)>\]]+|\b[\w-]+\.(?:ly|in|com|xyz|info|site|online|org)/[^\s]*", text):
        host = (urlparse(url if "://" in url else "http://" + url).hostname or "").lower()
        if host and not host.endswith(GOV_SUFFIXES) and host != "myscheme.gov.in":
            out.append(t["link"].format(host=host))
            break
    return out


def _share(wanted: set, name: str) -> float:
    if not wanted:
        return 0.0
    return len(wanted & set(tokenize(name))) / len(wanted)


def check_message(text: str, store: Store, index: Optional[SchemeIndex] = None, lang: str = "en") -> Dict[str, Any]:
    index = index or SchemeIndex(store)
    lang = lang if lang in ADVICE else "en"
    named = named_phrase(text)
    probe = named or text[:200]
    wanted = set(tokenize(probe)) - NAME_GENERIC

    candidates: Dict[int, float] = {}
    for sid in index.resolve(text):
        candidates[sid] = max(candidates.get(sid, 0.0), _share(wanted, " ".join(index.name_tokens(sid))) if wanted else 1.0)
    for h in store.keyword_search(probe, 20, Filters()):
        candidates.setdefault(h.scheme_id, _share(wanted, h.name))

    schemes = {s["id"]: s for s in store.get_schemes(list(candidates))}
    ranked = sorted((sid for sid in candidates if sid in schemes),
                    key=lambda sid: (-_share(wanted, schemes[sid]["name"]) if wanted else 0, -candidates[sid]))
    seen, matches = set(), []
    for sid in ranked:
        s = schemes[sid]
        key = s["name"].lower()
        if key in seen:
            continue
        seen.add(key)
        matches.append({"slug": s["slug"], "name": s["name"], "state": s.get("state"),
                        "source_url": s.get("source_url"), "match": round(_share(wanted, s["name"]), 2)})
        if len(matches) >= 3:
            break

    best = matches[0]["match"] if matches else 0.0
    if matches and (best >= MATCH_SHARE or (not wanted and index.resolve(text))):
        verdict = "official"
    elif matches:
        verdict = "similar"
    else:
        verdict = "not_found"
    flags = red_flags(text, lang)
    advice = ADVICE[lang][verdict] + (ADVICE[lang]["scam"] if flags else "")
    return {"verdict": verdict, "named": named, "matches": matches if verdict != "not_found" else [],
            "red_flags": flags, "advice": advice, "source": "myScheme.gov.in"}
