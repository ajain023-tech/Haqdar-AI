"""Rejection help: common reasons an application fails, and a ready-to-send grievance draft.

Deterministic templates (no LLM), in English or Hindi, addressed to the scheme's nodal ministry /
department, to be filed on CPGRAMS (the Government of India's public grievance portal) or handed in at the
office. Placeholders in [brackets] are for the citizen to fill; we never ask for or store their name,
application number or Aadhaar.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

CPGRAMS_URL = "https://pgportal.gov.in/"
ISSUES = ("rejected", "delayed", "not_paid", "other")

REASONS = {
    "en": {
        "rejected": ["A document was missing, unclear or in a different name (spelling differs from Aadhaar)",
                     "Bank account not linked to Aadhaar / not seeded for DBT (direct benefit transfer)",
                     "Income or caste certificate expired or issued by the wrong authority",
                     "An eligibility rule was read differently (age, land, income limit)",
                     "Applied after the last date or in the wrong district / block"],
        "delayed": ["Verification pending at block / district level",
                    "Field inspection not yet done", "Budget for the year not yet released"],
        "not_paid": ["Bank account not Aadhaar-seeded or inactive (no transaction for a long time)",
                     "Name or IFSC mismatch in the bank record", "Payment failed and was returned to the department"],
        "other": ["Ask the office for the written reason; you have a right to know it"],
    },
    "hi": {
        "rejected": ["कोई दस्तावेज़ कम, अस्पष्ट या अलग नाम में था (आधार से स्पेलिंग अलग)",
                     "बैंक खाता आधार से जुड़ा नहीं / डीबीटी के लिए सीड नहीं",
                     "आय या जाति प्रमाणपत्र की अवधि ख़त्म या गलत अधिकारी द्वारा जारी",
                     "पात्रता नियम (उम्र, ज़मीन, आय सीमा) अलग तरह से पढ़ा गया",
                     "आख़िरी तारीख़ के बाद या गलत ज़िले / ब्लॉक में आवेदन"],
        "delayed": ["ब्लॉक / ज़िला स्तर पर जाँच बाकी", "स्थल निरीक्षण अभी नहीं हुआ", "साल का बजट अभी जारी नहीं हुआ"],
        "not_paid": ["बैंक खाता आधार से सीड नहीं या निष्क्रिय", "बैंक रिकॉर्ड में नाम या IFSC मेल नहीं खाता",
                     "भुगतान फ़ेल होकर विभाग को लौट गया"],
        "other": ["कार्यालय से लिखित कारण माँगें; यह जानना आपका अधिकार है"],
    },
}

SUBJECT = {
    "en": {"rejected": "Request to review the rejection of my application under {scheme}",
           "delayed": "Delay in processing my application under {scheme}",
           "not_paid": "Benefit not received under {scheme}",
           "other": "Grievance regarding {scheme}"},
    "hi": {"rejected": "{scheme} के तहत मेरे आवेदन की अस्वीकृति की समीक्षा हेतु अनुरोध",
           "delayed": "{scheme} के तहत मेरे आवेदन में देरी",
           "not_paid": "{scheme} के तहत लाभ प्राप्त नहीं हुआ",
           "other": "{scheme} से संबंधित शिकायत"},
}

BODY = {
    "en": """To,
The Grievance Officer,
{office}

Subject: {subject}

Respected Sir / Madam,

I applied under {scheme} on [date of application] (application / reference number: [number]).
{issue_line}

{details}I meet the eligibility conditions published for this scheme on myScheme.gov.in ({source}). I request
you to {ask}, and to inform me in writing of the decision and the reason for it.

Documents enclosed: [list the documents you are attaching].

Thank you.

Yours faithfully,
[Your name]
[Village / ward, block, district, state]
[Mobile number]
Date: {today}
""",
    "hi": """सेवा में,
शिकायत अधिकारी,
{office}

विषय: {subject}

महोदय / महोदया,

मैंने {scheme} के तहत [आवेदन की तारीख़] को आवेदन किया था (आवेदन / संदर्भ संख्या: [संख्या])।
{issue_line}

{details}मैं इस योजना की myScheme.gov.in पर प्रकाशित पात्रता शर्तें पूरी करता/करती हूँ ({source})। कृपया {ask}
और निर्णय व उसका कारण मुझे लिखित में बताएँ।

संलग्न दस्तावेज़: [जो दस्तावेज़ लगा रहे हैं उनकी सूची]।

धन्यवाद।

भवदीय / भवदीया,
[आपका नाम]
[गाँव / वार्ड, ब्लॉक, ज़िला, राज्य]
[मोबाइल नंबर]
दिनांक: {today}
""",
}

ISSUE_LINE = {
    "en": {"rejected": "My application was rejected on [date]. The reason given was: [reason, if any].",
           "delayed": "It has been pending since then and I have not received any decision.",
           "not_paid": "My application was approved, but the benefit has not reached my bank account.",
           "other": "I am facing the following problem with this scheme."},
    "hi": {"rejected": "मेरा आवेदन [तारीख़] को अस्वीकार कर दिया गया। बताया गया कारण: [कारण, यदि हो]।",
           "delayed": "तब से यह लंबित है और मुझे कोई निर्णय नहीं मिला।",
           "not_paid": "मेरा आवेदन स्वीकृत हो गया, पर लाभ की राशि मेरे बैंक खाते में नहीं आई।",
           "other": "मुझे इस योजना में यह समस्या आ रही है।"},
}
ASK = {
    "en": {"rejected": "review my application", "delayed": "process my application without further delay",
           "not_paid": "release the pending benefit to my account", "other": "look into this matter"},
    "hi": {"rejected": "मेरे आवेदन की दोबारा समीक्षा करें", "delayed": "मेरे आवेदन पर जल्द कार्रवाई करें",
           "not_paid": "लंबित राशि मेरे खाते में जारी करें", "other": "इस मामले को देखें"},
}
STEPS = {
    "en": ["Fill the [bracketed] parts and attach copies (never originals) of your documents.",
           "File it online on CPGRAMS (pgportal.gov.in): choose the ministry / department named above.",
           "Or hand it in at the block / district office and ask for a dated receipt.",
           "Note the registration number; CPGRAMS grievances should be answered within 30 days."],
    "hi": ["[कोष्ठक] वाले हिस्से भरें और दस्तावेज़ों की कॉपी लगाएँ (मूल कभी नहीं)।",
           "CPGRAMS (pgportal.gov.in) पर ऑनलाइन दर्ज करें: ऊपर लिखा मंत्रालय / विभाग चुनें।",
           "या ब्लॉक / ज़िला कार्यालय में जमा करें और तारीख़ वाली रसीद लें।",
           "पंजीकरण संख्या नोट करें; CPGRAMS शिकायतों का जवाब 30 दिन में आना चाहिए।"],
}


def draft(scheme: Dict[str, Any], issue: str = "rejected", details: Optional[str] = None,
          lang: str = "en", today: Optional[date] = None) -> Dict[str, Any]:
    lang = lang if lang in BODY else "en"
    issue = issue if issue in ISSUES else "other"
    name = (scheme.get("name_hi") if lang == "hi" and scheme.get("name_hi") else scheme["name"])
    office = scheme.get("ministry") or ("[संबंधित विभाग]" if lang == "hi" else "[Department running the scheme]")
    if scheme.get("state") and scheme["state"] != "ALL":
        office = f"{office}, {scheme['state']}" if scheme.get("ministry") else \
            (f"[संबंधित विभाग], {scheme['state']} सरकार" if lang == "hi" else f"[Department], Government of {scheme['state']}")
    subject = SUBJECT[lang][issue].format(scheme=name)
    extra = (details or "").strip()[:1000]
    text = BODY[lang].format(office=office, subject=subject, scheme=name, issue_line=ISSUE_LINE[lang][issue],
                             details=(extra + "\n\n") if extra else "", source=scheme.get("source_url") or "myScheme.gov.in",
                             ask=ASK[lang][issue], today=(today or date.today()).strftime("%d/%m/%Y"))
    return {"subject": subject, "letter": text, "common_reasons": REASONS[lang][issue], "next_steps": STEPS[lang],
            "file_at": CPGRAMS_URL, "office": office, "scheme": {"slug": scheme["slug"], "name": scheme["name"]}}
