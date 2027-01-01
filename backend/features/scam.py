"""Scam Shield v2 (F21): links, red flags and one big verdict for a pasted forward or a screenshot.

    shield("PM Kisan 2027 list! Check at pmkisan-gov.in.co, pay ₹99, send OTP", store, index, lang="en")
      -> {"level": "red", "label": "Likely scam", "urls": [{"host": "pmkisan-gov.in.co", "kind": "lookalike",
          "nearest": "pmkisan.gov.in", ...}], "flags": [{"code": "fee", ...}, {"code": "otp", ...}],
          "reasons": [...], "share_text": "...", ...plus the v1 checker fields (verdict, matches, advice)}

Deterministic, no LLM, no network: a link is never opened, only its address is read.
  🟢 official : the scheme matches official data, no red flags, and it links to a government address (every link
                is one). Naming a real scheme alone is not enough: anyone can copy a scheme's name.
  🟡 similar  : no hard scam signal, but the exact scheme or link can't be verified (shorteners, unknown sites)
  🔴 scam     : a look-alike government address, asks for OTP / UPI PIN / a fee / Aadhaar photo on chat / an APK,
                or the scheme is not in official data and the message carries a red flag or non-government link
"""
from __future__ import annotations

import os
import re
import unicodedata
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from backend.features.checker import check_message

OFFICIAL_SUFFIXES = (".gov.in", ".nic.in")
OFFICIAL_HOSTS = {"myscheme.gov.in", "india.gov.in", "gov.in", "nic.in", "mygov.in", "www.mygov.in", "uidai.gov.in",
                  "npci.org.in", "www.npci.org.in"}
# official addresses people are most often tricked with (look-alike detection compares against these)
KNOWN = ["myscheme.gov.in", "pmkisan.gov.in", "uidai.gov.in", "scholarships.gov.in", "scholarship.up.gov.in",
         "pmaymis.gov.in", "pmay-urban.gov.in", "pmjay.gov.in", "beneficiary.nha.gov.in", "nfsa.gov.in", "eshram.gov.in",
         "pfms.nic.in", "india.gov.in", "pgportal.gov.in", "rtionline.gov.in", "digilocker.gov.in", "umang.gov.in",
         "nrega.nic.in", "pmuy.gov.in", "pmjdy.gov.in", "incometax.gov.in", "epfindia.gov.in", "sspy-up.gov.in",
         "mahadbt.maharashtra.gov.in", "edistrict.up.gov.in", "pmvishwakarma.gov.in", "mygov.in", "npci.org.in"]
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "cutt.ly", "rb.gy", "is.gd", "shorturl.at", "tiny.cc", "ow.ly",
              "s.id", "t.ly", "rebrand.ly", "bit.do", "shorte.st", "v.gd", "tiny.one", "surl.li", "u.to", "clck.ru",
              "linktr.ee", "short.gy", "bitly.ws", "qr.ae"}
RISKY_TLDS = (".xyz", ".top", ".online", ".site", ".info", ".click", ".live", ".buzz", ".icu", ".club", ".shop",
              ".store", ".fun", ".work", ".link", ".rest", ".cyou", ".sbs", ".monster", ".tk", ".ml", ".ga", ".cf")
GOVISH = re.compile(r"gov|govt|sarkar|sarkari|yojana|yojna|scheme|kisan|pmay|pmjay|aadhaa?r|uidai|ration|pension|"
                    r"scholarship|ayushman|ujjwala|ladli|subsidy")
# bare domains may contain any letters (a Cyrillic "а" in "pmkisаn.gov.in" must stay part of the address)
URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+|(?<![\w@])(?:[^\W_](?:[\w-]*[^\W_])?\.)+[a-z]{2,24}"
                    r"(?:/[^\s<>\"')\]]*)?", re.I)
FILE_EXT = re.compile(r"\.(?:jpg|jpeg|png|pdf|mp4|apk|docx?)$", re.I)

# code, severity (hard = scam on its own), pattern (English, Hindi, Hinglish)
FLAGS = [
    ("otp", "hard", r"\botp\b|one[- ]time password|ओ\s?टी\s?पी|otp (bhejo|batao|share|bataye)|verification code"),
    ("upi_pin", "hard", r"upi\s*pin|\bm?pin\b|यूपीआई\s*पिन|पिन\s*(नंबर\s*)?(बताएं|बताएँ|डालें|भेजें)|pin (batao|daalo|bhejo)|cvv"),
    ("fee", "hard", r"(fee|fees|charge|charges|shulk)\s*(of\s*|is\s*|:\s*)?(rs\.?|₹|inr)\s*\d|registration (fee|charge)|processing (fee|charge)|(pay|send|jama|deposit)\s*(karo\s*)?(rs\.?|₹|inr)\s*\d|"
                    r"(rs\.?|₹)\s*\d+\s*(only\s*)?(fee|charge|shulk|jama)|fee of|fees? jama|शुल्क\s*(जमा|दें|₹)|"
                    r"रजिस्ट्रेशन\s*(शुल्क|फीस)|फीस\s*(जमा|भरें)|upi id|gpay|phonepe|paytm (kar|kare|number)"),
    ("aadhaar_photo", "hard", r"(aadhaa?r|आधार)\s*(card\s*|कार्ड\s*)?(ki\s*|की\s*)?(photo|फोटो|फ़ोटो|copy|कॉपी|pic|image)\s*"
                              r"(bhej|send|share|whatsapp|भेज|व्हाट्सएप)|send (your )?(aadhaa?r|pan) (photo|copy|card)"),
    ("apk", "hard", r"\.apk\b|download (this|the) app from (this )?link|ऐप डाउनलोड करें.*लिंक"),
    ("bank", "soft", r"bank details|account number|atm card|debit card|खाता संख्या|बैंक डिटेल|khata number"),
    ("block", "soft", r"(account|khata|card|ration card|सिम|sim)\s*(will be |hoga |हो जाएगा\s*)?(blocked|band|बंद)|"
                      r"(खाता|राशन कार्ड)\s*बंद\s*हो\s*जाएगा|kyc (update|expire)"),
    ("urgency", "soft", r"last date today|today is the last date|only today|aaj (hi|last date|antim)|आज\s*(ही|अंतिम|आखिरी)|"
                        r"limited seats|सीमित\s*(सीटें|सीट)|seats? (are )?limited|जल्दी करें|hurry|within 24 hours|24 घंटे"),
    ("forward", "soft", r"forward (this|to)|share (this|with) \d+|\d+ groups|सभी ग्रुप|आगे भेजें|फॉरवर्ड|sabko bhejo"),
    ("freebie", "soft", r"free (laptop|mobile|smartphone|phone|recharge|data|scooty|bike|tablet|cycle)|"
                        r"(फ्री|मुफ्त|मुफ़्त)\s*(लैपटॉप|मोबाइल|रिचार्ज|स्कूटी)|muft (laptop|mobile|recharge)"),
]
FLAG_TEXT = {
    "en": {"otp": "asks for an OTP: no government office ever asks for it on chat or phone",
           "upi_pin": "asks for a UPI PIN / card PIN: you only enter a PIN to PAY money, never to receive it",
           "fee": "asks for a fee: applying for a government scheme online is free",
           "aadhaar_photo": "asks for an Aadhaar photo / copy on WhatsApp: it can be misused",
           "apk": "asks you to install an app from a link: such apps can steal your OTPs and money",
           "bank": "asks for bank or card details",
           "block": "threatens that your account / card will be blocked",
           "urgency": "pushes you to hurry ('last date today', 'limited seats')",
           "forward": "asks you to forward it to others",
           "freebie": "promises a free gadget or recharge, a common scam pattern"},
    "hi": {"otp": "ओटीपी माँगता है: कोई भी सरकारी दफ़्तर चैट या फ़ोन पर ओटीपी नहीं माँगता",
           "upi_pin": "यूपीआई / कार्ड पिन माँगता है: पिन सिर्फ़ पैसे भेजने के लिए डलता है, पाने के लिए कभी नहीं",
           "fee": "शुल्क माँगता है: सरकारी योजना में ऑनलाइन आवेदन मुफ़्त है",
           "aadhaar_photo": "व्हाट्सएप पर आधार की फ़ोटो / कॉपी माँगता है: इसका दुरुपयोग हो सकता है",
           "apk": "लिंक से ऐप डाउनलोड करवाता है: ऐसे ऐप आपका ओटीपी और पैसा चुरा सकते हैं",
           "bank": "बैंक या कार्ड की जानकारी माँगता है",
           "block": "खाता / कार्ड बंद होने की धमकी देता है",
           "urgency": "जल्दी करने का दबाव डालता है ('आज आख़िरी तारीख़', 'सीमित सीटें')",
           "forward": "दूसरों को आगे भेजने को कहता है",
           "freebie": "मुफ़्त गैजेट या रिचार्ज का वादा, यह आम धोखाधड़ी है"},
}
URL_TEXT = {
    "en": {"official": "{host} is a government address",
           "lookalike": "{host} imitates a government address{near}: don't open it",
           "shortener": "{host} is a short link: we can't see where it goes, don't click",
           "risky": "{host} is an unknown site on a cheap domain: not a government website",
           "unknown": "{host} is not a government website",
           "near": " (looks like {nearest})"},
    "hi": {"official": "{host} सरकारी पता है",
           "lookalike": "{host} सरकारी पते की नकल है{near}: इसे न खोलें",
           "shortener": "{host} छोटा (शॉर्ट) लिंक है: यह कहाँ ले जाएगा पता नहीं, क्लिक न करें",
           "risky": "{host} अनजान सस्ती वेबसाइट है: सरकारी नहीं",
           "unknown": "{host} सरकारी वेबसाइट नहीं है",
           "near": " ({nearest} जैसा दिखता है)"},
}
LABEL = {"en": {"green": "Official", "yellow": "Similar scheme exists / can't verify", "red": "Likely scam"},
         "hi": {"green": "आधिकारिक", "yellow": "मिलती-जुलती योजना है / पक्का नहीं कह सकते", "red": "धोखाधड़ी की आशंका"}}
ICON = {"green": "🟢", "yellow": "🟡", "red": "🔴"}
SHARE = {
    "en": {"head": "{icon} Haqdar AI check: {label}", "why": "Why:", "real": "Official page:",
           "rule": "Never share an OTP, UPI PIN or Aadhaar photo on chat. Government schemes are free to apply.",
           "check": "Check any forward for free:"},
    "hi": {"head": "{icon} हक़दार AI जाँच: {label}", "why": "क्यों:", "real": "आधिकारिक पेज:",
           "rule": "ओटीपी, यूपीआई पिन या आधार की फ़ोटो कभी चैट पर न भेजें। सरकारी योजनाओं में आवेदन मुफ़्त है।",
           "check": "कोई भी फ़ॉरवर्ड मुफ़्त जाँचें:"},
}


# ---- normalising what people paste --------------------------------------------------------------------------------
_INVISIBLE = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f"
                        "\ufeff]")
# Latin look-alikes from Cyrillic and Greek (the ones used in fake links and disguised words)
CONFUSABLES = str.maketrans({
    "а": "a", "в": "b", "с": "c", "ԁ": "d", "е": "e", "ё": "e", "һ": "h", "і": "i", "ї": "i", "ј": "j", "к": "k",
    "ӏ": "l", "м": "m", "н": "h", "о": "o", "р": "p", "ԛ": "q", "ѕ": "s", "т": "t", "у": "y", "х": "x", "ү": "y",
    "ԝ": "w", "ɡ": "g", "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p",
    "τ": "t", "υ": "u", "χ": "x", "ω": "w", "ѵ": "v", "ɑ": "a", "ı": "i",
})
SENSITIVE = {"otp", "upi", "pin", "mpin", "cvv", "kyc", "atm"}
_DOTTED = re.compile(r"(?<![\w])(?:[a-z0-9][.\-_*·•|/]{1,3}){1,4}[a-z0-9](?![\w])", re.I)     # O.T.P, U-P-I
_SPACED = re.compile(r"(?<![\w])(?:[a-z0-9]\s{1,3}){1,4}[a-z0-9](?![\w])", re.I)                  # O T P
_DIGIT_AS_LETTER = str.maketrans({"0": "o", "1": "i", "7": "t", "5": "s"})
_DEV_SPACED = re.compile(r"ओ[\s.\-_*]*टी[\s.\-_*]*पी")


def normalise_text(text: str) -> str:
    """Lower-case text with tricks undone: full-width letters (ＯＴＰ), zero-width spaces, Cyrillic look-alikes, and
    spelled-out words ("O.T.P", "O T P", "0TP", "U.P.I P.I.N") collapsed back into otp / upi pin."""
    t = unicodedata.normalize("NFKC", text or "")
    t = _INVISIBLE.sub("", t).casefold()
    t = t.translate(CONFUSABLES)

    def collapse(m: re.Match) -> str:
        word = re.sub(r"[^a-z0-9]", "", m.group(0))
        cand = word.translate(_DIGIT_AS_LETTER)
        return cand if cand in SENSITIVE else m.group(0)

    t = _SPACED.sub(collapse, _DOTTED.sub(collapse, t))
    t = re.sub(r"(?<![\w])[o0][t7]p(?![\w])", "otp", t)
    return _DEV_SPACED.sub("ओटीपी", t)


# Safety advice ("Never share your OTP", "OTP kisi ko mat batao") is the opposite of a request for one.
_ADVICE_NEG = re.compile(r"\b(never|don'?t|do not|dont|not to|mat|nahi|nahin|kabhi na)\b|किसी\s*(को|से)\s*(न|ना|मत)"
                         r"(?![\u0900-\u097F])|(?<![\u0900-\u097F])(मत|कभी न|न)(?![\u0900-\u097F])", re.I)
_ADVICE_VERB = re.compile(r"\b(share|give|tell|disclose|send|reveal|bata\w*|bhej\w*|de|dein|do)\b|बता\w*|साझा|भेज\w*|"
                          r"(?<![\u0900-\u097F])दें(?![\u0900-\u097F])|asks? for", re.I)
_CLAUSES = re.compile(r"[.!?।;\n]+|,\s*(?:but|lekin|par|magar)\s|\s(?:but|lekin|magar)\s|\sलेकिन\s|\sमगर\s", re.I)


def without_advice(low: str) -> str:
    """Drop the clauses that warn against sharing something, keep the rest (a real request after a warning stays)."""
    return " . ".join(c for c in _CLAUSES.split(low) if c and not (_ADVICE_NEG.search(c) and _ADVICE_VERB.search(c)))


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _host(url: str) -> str:
    url = url.strip().rstrip(".,;:!?")
    return (urlparse(url if "://" in url else "http://" + url).hostname or "").lower().strip(".")


def extract_urls(text: str) -> List[str]:
    out, seen = [], set()
    for m in URL_RE.finditer(text or ""):
        raw = m.group(0).rstrip(".,;:!?")
        host = _host(raw)
        if not host or "." not in host or FILE_EXT.search(host) or host in seen:
            continue
        if re.fullmatch(r"[\d.]+", host) and not raw.lower().startswith(("http", "www")):
            continue                                            # "Rs.10.50" style numbers
        tld = host.rsplit(".", 1)[-1]
        if not raw.lower().startswith(("http", "www")) and (tld.isdigit() or len(tld) < 2):
            continue
        seen.add(host)
        out.append(raw)
    return out


def _deceptive(host: str) -> bool:
    """Non-Latin letters or punycode in an address: a look-alike of a real one, whatever it ends with."""
    return not host.isascii() or any(label.startswith("xn--") for label in host.split("."))


def _fold_host(host: str) -> str:
    """Punycode decoded and look-alike letters folded to Latin ('xn--pmkisn-2we.gov.in' -> 'pmkisan.gov.in')."""
    try:
        host = ".".join(label.encode("ascii").decode("idna") if label.startswith("xn--") else label
                        for label in host.split("."))
    except (UnicodeError, ValueError):
        pass
    return unicodedata.normalize("NFKC", host).casefold().translate(CONFUSABLES)


def is_official(host: str) -> bool:
    if _deceptive(host):
        return False
    host = host.removeprefix("www.")
    return host in OFFICIAL_HOSTS or host.endswith(OFFICIAL_SUFFIXES)


def _core(host: str) -> str:
    """'www.pm-kisan-registration.com' -> 'pmkisanregistration' (registrable part, separators dropped)."""
    host = host.removeprefix("www.")
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "org", "net", "gov", "nic", "ac", "edu", "in") and len(parts[-1]) == 2:
        parts = parts[:-2]
    elif len(parts) >= 2:
        parts = parts[:-1]
    return re.sub(r"[^a-z0-9]", "", "".join(parts))


def _known_cores() -> Dict[str, str]:
    out = {}
    for h in KNOWN:
        c = re.sub(r"[^a-z0-9]", "", h.split(".")[0])
        if len(c) >= 4:
            out.setdefault(c, h)
    return out


def check_url(url: str, lang: str = "en") -> Dict[str, Any]:
    t = URL_TEXT["hi" if lang == "hi" else "en"]
    host = _host(url)
    bare = host.removeprefix("www.")
    nearest: Optional[str] = None
    if _deceptive(host):
        kind = "lookalike"                                       # Cyrillic / Greek letters or punycode
        folded = _fold_host(bare)
        nearest = next((k for k in KNOWN if k == folded or folded.endswith("." + k)), None) or \
            (folded if folded.isascii() and folded.endswith(OFFICIAL_SUFFIXES) else None)
    elif is_official(host):
        kind = "official"
    elif bare in SHORTENERS:
        kind = "shortener"
    else:
        kind = "unknown"
        core = _core(host)
        if re.search(r"(gov|nic)[.-]in[.-]|[.-]gov[.-]in$|gov-in|govin\b|\.gov\.(?!in$)", host) and not is_official(host):
            kind = "lookalike"                                   # "gov.in" in the wrong place
        for kc, kh in _known_cores().items():
            if kc in core or (len(core) >= 5 and levenshtein(core, kc) <= (1 if len(kc) <= 6 else 2)):
                kind, nearest = "lookalike", kh
                break
        if kind == "unknown":
            if GOVISH.search(core) or bare.count("-") >= 2:
                kind = "lookalike"
            elif bare.endswith(RISKY_TLDS):
                kind = "risky"
    near = t["near"].format(nearest=nearest) if nearest else ""
    return {"url": url, "host": host, "kind": kind, "nearest": nearest,
            "message": t[kind].format(host=host, near=near)}


def flags(text: str, lang: str = "en") -> List[Dict[str, str]]:
    t = FLAG_TEXT["hi" if lang == "hi" else "en"]
    low = without_advice(normalise_text(text))
    return [{"code": code, "severity": sev, "message": t[code]} for code, sev, pat in FLAGS if re.search(pat, low, re.I)]


def verdict(scheme_verdict: str, urls: List[Dict[str, Any]], fl: List[Dict[str, str]]) -> str:
    kinds = {u["kind"] for u in urls}
    hard = any(f["severity"] == "hard" for f in fl)
    if "lookalike" in kinds or hard:
        return "red"
    if scheme_verdict == "not_found" and (fl or kinds - {"official"}):
        return "red"
    if len(fl) + sum(u["kind"] != "official" for u in urls) >= 3:     # many soft signals together
        return "red"
    if scheme_verdict == "official" and not fl and kinds == {"official"}:
        return "green"          # a real scheme AND an official link: a copied scheme name alone is not enough
    return "yellow"


def share_text(level: str, reasons: List[str], official_url: Optional[str], app_url: str, lang: str = "en") -> str:
    """A 'Warn your family' message: why it's fake and where the real page is. Never includes the original text."""
    s = SHARE["hi" if lang == "hi" else "en"]
    lines = [s["head"].format(icon=ICON[level], label=LABEL["hi" if lang == "hi" else "en"][level])]
    if reasons:
        lines.append(s["why"])
        lines += [f"• {r}" for r in reasons[:4]]
    if official_url:
        lines.append(f"{s['real']} {official_url}")
    lines += [s["rule"], f"{s['check']} {app_url}"]
    return "\n".join(lines)


def shield(text: str, store, index=None, lang: str = "en", app_url: str = "") -> Dict[str, Any]:
    lang = "hi" if lang == "hi" else "en"
    base = check_message(text, store, index, lang)
    urls = [check_url(u, lang) for u in extract_urls(text)][:8]
    fl = flags(text, lang)
    level = verdict(base["verdict"], urls, fl)
    reasons = [u["message"] for u in urls if u["kind"] != "official"] + [f["message"] for f in fl]
    if base["verdict"] == "not_found":
        reasons.append("this scheme is not in official government data (myScheme.gov.in)" if lang == "en"
                       else "यह योजना सरकारी आँकड़ों (myScheme.gov.in) में नहीं है")
    official = base["matches"][0]["source_url"] if base.get("matches") else None
    app_url = app_url or os.environ.get("APP_URL", "https://haqdar-ai-two.vercel.app").rstrip("/") + "/check"
    return base | {"level": level, "icon": ICON[level], "label": LABEL[lang][level], "urls": urls, "flags": fl,
                   "reasons": reasons, "share_text": share_text(level, reasons, official, app_url, lang)}


def whatsapp_reply(result: Dict[str, Any]) -> str:
    """The automatic reply to a forwarded message on the WhatsApp bot."""
    return result["share_text"]
