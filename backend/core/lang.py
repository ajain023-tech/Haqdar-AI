"""Cheap language detection: en, hi (Devanagari), hinglish (Hindi in Latin script), mr (Marathi: Devanagari +
Marathi function words), and the other scheduled-language scripts (bn, gu, pa, or, ta, te, kn, ml)."""
from __future__ import annotations

import re

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_WORD = re.compile(r"[A-Za-z]+")

# Common Hindi words written in Latin script. A few hits => Hinglish.
HINGLISH_MARKERS = {
    "hai", "hain", "kya", "kaise", "kaun", "kitna", "kitne", "kitni", "mera", "meri", "mere", "mujhe",
    "main", "mai", "hum", "ham", "aap", "ke", "ki", "ka", "ko", "se", "me", "mein", "liye", "nahi",
    "nahin", "milega", "milegi", "milta", "yojana", "yojna", "sarkari", "kisan", "beti", "beta",
    "ghar", "paisa", "paise", "chahiye", "kar", "karna", "sakta", "sakti", "sakte", "wala", "wali",
    "bhi", "aur", "ya", "lakh", "saal", "umar", "umr", "gaon", "kaam", "naukri", "padhai", "batao",
    "bataiye", "kaunsi", "konsi", "kab", "kahan", "kyun", "toh", "tha", "thi", "hoon", "hu", "hun",
}


# Unicode blocks of the other Indian scripts. Bengali script also covers Assamese (answered in Bengali).
SCRIPTS = {
    "bn": re.compile(r"[ঀ-৿]"), "pa": re.compile(r"[਀-੿]"), "gu": re.compile(r"[઀-૿]"),
    "or": re.compile(r"[଀-୿]"), "ta": re.compile(r"[஀-௿]"), "te": re.compile(r"[ఀ-౿]"),
    "kn": re.compile(r"[ಀ-೿]"), "ml": re.compile(r"[ഀ-ൿ]"),
}
# Marathi shares Devanagari with Hindi; these everyday words are Marathi, not Hindi.
MARATHI_MARKERS = {"आहे", "आहेत", "आहो", "माझे", "माझी", "माझा", "मला", "मी", "काय", "कसे", "कशी", "आणि",
                   "साठी", "मिळेल", "मिळते", "नाही", "शेतकरी", "वर्षांचा", "वर्षांची", "योजनेसाठी", "करावा"}
LANGS = ("en", "hi", "hinglish", "mr", "bn", "gu", "pa", "or", "ta", "te", "kn", "ml")


def detect_lang(text: str) -> str:
    """Return one of LANGS ('en' when unsure)."""
    if not text:
        return "en"
    letters = sum(1 for c in text if c.isalpha())
    for code, pat in SCRIPTS.items():
        if letters and len(pat.findall(text)) / letters > 0.3:
            return code
    deva = len(_DEVANAGARI.findall(text))
    if letters and deva / letters > 0.3:
        words = set(re.findall(r"[ऀ-ॿ]+", text))
        return "mr" if len(words & MARATHI_MARKERS) >= 1 and not words & {"है", "हैं", "मैं", "मेरा", "क्या"} else "hi"
    words = [w.lower() for w in _WORD.findall(text)]
    if not words:
        return "en"
    hits = sum(1 for w in words if w in HINGLISH_MARKERS)
    if hits >= 2 and hits / len(words) >= 0.15:
        return "hinglish"
    return "en"


LANG_NAMES = {"hi": "Hindi (Devanagari script)", "hinglish": "Hinglish (Hindi in Latin script)", "en": "English",
              "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati", "pa": "Punjabi (Gurmukhi script)", "or": "Odia",
              "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam"}


# Words that say nothing about *which* scheme or fact is meant. Ignored by the lexical reranker,
# the offline extractive answerer and scheme-name matching.
STOPWORDS = {
    "yojana", "yojna", "scheme", "schemes", "kya", "hai", "hain", "mein", "me", "ke", "ki", "ka", "ko", "se",
    "the", "and", "for", "what", "how", "is", "are", "of", "in", "to", "my", "i", "can", "get", "under", "a",
    "an", "about", "do", "does", "which", "who", "eligible", "eligibility", "kaise", "milega", "milegi", "liye",
    "kaun", "si", "tell", "please", "batao", "bataiye", "this", "that", "with", "it", "or", "on", "be", "aur",
    "से", "के", "की", "का", "है", "हैं", "में", "क्या", "योजना", "लिए", "कैसे", "मिलेगा", "मिलेगी", "को",
    "और", "कौन", "सी", "बताइए", "बताओ", "पात्र", "पात्रता",
}
