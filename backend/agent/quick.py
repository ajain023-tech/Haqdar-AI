"""Replies that need no search and no LLM: greetings, thanks, and messages of distress.

    quick_reply(message, lang) -> {"intent": "small_talk" | "distress", "text": ...} or None

* Small talk only when the whole message is a greeting or thanks ("hi", "नमस्ते", "thanks 🙏"); "hi, I am a farmer"
  goes through the normal chat.
* Distress (suicide, wanting to die, self-harm) always wins, whatever else the message says, and the reply gives
  Tele-MANAS, the Government of India's free 24x7 mental health helpline (14416 / 1800-891-4416, Ministry of Health
  and Family Welfare; https://telemanas.mohfw.gov.in) and the 112 emergency number. Checked Dec 2026 on
  pib.gov.in and dghs.mohfw.gov.in. Deterministic, never cached, never sent to an LLM.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, Optional

_DEV = "\u0900-\u097F"

DISTRESS = re.compile(
    r"\b(suicid\w*|kill (my ?self|myself)|end (my|this) life|ending my life|take my (own )?life|want(ed)? to die|"
    r"wanna die|wish i (was|were) dead|better off dead|don'?t want to live|do not want to live|no reason to live|"
    r"end it all|self[- ]?harm|hurt myself|cut myself|khud ?kushi|khudkushi|aatm ?hatya|atmhatya|"
    r"mar (jana|jaana|jaun|jaunga|jaungi|jaaunga|jaaungi) (chahta|chahti|chahte)|mar jaunga|mar jaungi|"
    r"marna chah\w*|jeena nahi (chahta|chahti|hai)|jeene ka (mann|man) nahi|zindagi khatam|jaan de (dunga|dungi|doon))\b|"
    r"आत्महत्या|ख़ुदकुशी|खुदकुशी|मरना चाह|मर जाना चाह|मर जाऊँ|मर जाऊं|जीना नहीं|जीने का मन नहीं|ज़िंदगी ख़त्म|"
    r"जिंदगी खत्म|जान दे दूँ|जान दे दूं", re.I)

_GREETING = (r"hi+|hii+|hello+|hey+|hey there|hi there|hello there|namaste|namaskar|namaskaar|pranam|ram ram|"
             r"jai shri krishna|radhe radhe|sat sri akal|salaam|salam|assalamualaikum|good (morning|afternoon|evening)|"
             r"नमस्ते|नमस्कार|प्रणाम|राम राम|सत श्री अकाल|सलाम")
_THANKS = (r"thanks?( a lot| so much| you( so much| very much)?)?|thank u|thanku|thankyou|thx|ty|tysm|"
           r"dhanyavaa?d|dhanyawaa?d|shukriya|bahut shukriya|bahut dhanyavaad|"
           r"धन्यवाद|शुक्रिया|बहुत धन्यवाद|बहुत शुक्रिया")
_FILLER = r"(ok|okay|acha|achha|accha|ji|sir|madam|didi|bhaiya|bhai|haqdar|bot|dear|अच्छा|जी|ओके)"
SMALL_TALK = re.compile(rf"^(?:{_FILLER}\s+)*(?P<kind>{_GREETING}|{_THANKS})(?:\s+{_FILLER})*$", re.I)

TEXT = {
    "en": {
        "hello": "Namaste! I'm Haqdar AI. Tell me a little about yourself (state, age, work) and I'll find the "
                 "government schemes you can get, or ask about any scheme by name.",
        "thanks": "You're welcome! Ask me anything else about government schemes whenever you like.",
        "distress": "I'm really sorry you're going through this. You don't have to face it alone, and talking to "
                    "someone can help right now.\n\n"
                    "• Tele-MANAS (Government of India, free, 24x7, in your language): call 14416 or 1800-891-4416\n"
                    "• In immediate danger: call 112\n\n"
                    "If you'd like, I can also help you find support schemes (pension, family benefit, health) "
                    "once you feel ready.",
    },
    "hi": {
        "hello": "नमस्ते! मैं हक़दार AI हूँ। अपने बारे में थोड़ा बताइए (राज्य, उम्र, काम), मैं आपके लिए सरकारी योजनाएँ "
                 "ढूँढूँगा, या किसी योजना के बारे में नाम लेकर पूछिए।",
        "thanks": "आपका स्वागत है! सरकारी योजनाओं के बारे में कुछ और पूछना हो तो कभी भी पूछिए।",
        "distress": "मुझे बहुत दुख है कि आप इस समय से गुज़र रहे हैं। आप अकेले नहीं हैं, किसी से बात करना अभी मदद कर "
                    "सकता है।\n\n"
                    "• टेली-मानस (भारत सरकार, मुफ़्त, 24 घंटे, आपकी भाषा में): 14416 या 1800-891-4416 पर कॉल करें\n"
                    "• तुरंत ख़तरा हो तो: 112 पर कॉल करें\n\n"
                    "जब आप तैयार हों, मैं सहायता योजनाएँ (पेंशन, पारिवारिक लाभ, इलाज) ढूँढने में भी मदद कर सकता हूँ।",
    },
    "hinglish": {
        "hello": "Namaste! Main Haqdar AI hoon. Apne baare mein thoda bataiye (state, umar, kaam), main aapke liye "
                 "sarkari yojanayein dhoondhunga, ya kisi yojana ka naam lekar poochhiye.",
        "thanks": "Aapka swagat hai! Sarkari yojanaon ke baare mein kuch aur poochhna ho to kabhi bhi poochhiye.",
        "distress": "Mujhe bahut dukh hai ki aap is samay se guzar rahe hain. Aap akele nahi hain, kisi se baat karna "
                    "abhi madad kar sakta hai.\n\n"
                    "• Tele-MANAS (Bharat Sarkar, muft, 24 ghante, aapki bhasha mein): 14416 ya 1800-891-4416 par call karein\n"
                    "• Turant khatra ho to: 112 par call karein\n\n"
                    "Jab aap taiyaar hon, main sahayata yojanayein (pension, parivarik laabh, ilaaj) dhoondhne mein madad kar sakta hoon.",
    },
}
HELPLINE = {"name": "Tele-MANAS", "numbers": ["14416", "1800-891-4416"], "emergency": "112",
            "source_url": "https://telemanas.mohfw.gov.in"}


def _clean(message: str) -> str:
    t = unicodedata.normalize("NFKC", message or "").lower()
    t = re.sub(rf"[^\w\s{_DEV}']", " ", t)          # emojis and punctuation
    return " ".join(t.split())


def quick_reply(message: str, lang: str = "en") -> Optional[Dict[str, str]]:
    lang = lang if lang in TEXT else "en"
    if DISTRESS.search(message or "") or DISTRESS.search(_clean(message)):
        return {"intent": "distress", "text": TEXT[lang]["distress"]}
    m = SMALL_TALK.match(_clean(message))
    if m and len(message) <= 60:
        kind = "thanks" if re.fullmatch(_THANKS, m.group("kind"), re.I) else "hello"
        return {"intent": "small_talk", "text": TEXT[lang][kind]}
    return None
