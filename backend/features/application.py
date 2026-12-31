"""Mock application or referral: the last step of the voice journey.

    prepare(scheme, profile, have=["aadhaar"], lang="hi") ->
      {"route": "ready" | "gaps" | "refer" | "refused", "draft": {...} | None, "missing_info": [...],
       "documents": [...], "referral": {...}, "spoken": "...", "sources": [...]}

What decides the route (fixed rules, never the LLM):

* refused : a rule fails. No draft is written, so nobody walks to an office with a hopeless form.
* gaps    : a rule can't be checked yet (a fact is missing). The draft leaves that line as [to be asked].
* refer   : the facts pass, but an official condition is one the engine can't check. A person must look at it.
* ready   : every rule passes; `documents_ready` says whether the papers are complete too.

It is a MOCK: nothing is sent to any department. Name, address, phone and Aadhaar stay as [brackets], the same as
the RTI letter, because we never ask for or store them.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

from backend.features.doc_unlock import clean_have, where_to_get
from backend.features.why import explain
from backend.rules.documents import label, satisfied, scheme_documents
from backend.rules.followup import QUESTIONS

T = {
    "en": {
        "title": "Practice application (not submitted)", "name": "[Your full name]", "address": "[Your full address]",
        "phone": "[Mobile number]", "aadhaar": "[Aadhaar number: write it only on the official form]", "sign": "[Signature]",
        "l_name": "Name", "l_address": "Address", "l_phone": "Mobile", "l_aadhaar": "Aadhaar", "l_sign": "Signature",
        "ask": "[to be asked]", "yes": "Yes", "no": "No", "scheme": "Scheme", "dept": "Department", "docs": "Documents",
        "have": "have it", "need": "still needed", "source": "Official source",
        "warn": "This is a practice copy. It has not been sent to any office. The department decides.",
        "s_ready": "You meet the conditions I can check for {n}. {d}",
        "s_docs_ok": "Your papers look complete. Apply through the official link or at the service centre.",
        "s_docs_need": "You still need: {docs}.",
        "s_gaps": "I need to know a little more for {n}. {q}",
        "s_refer": "For {n}, one condition must be checked by a person. Please show this slip at the service centre.",
        "s_refused": "I can't prepare a form for {n}, because {r}. A helper can check if you think this is wrong.",
        "r_refused": "Rule not met: ask the office to check only if a fact above is wrong.",
        "r_gaps": "Some facts are missing: a helper can fill them with you.",
        "r_refer": "An official condition needs a person to check it.",
        "r_ready": "Take this slip and the documents along if you apply in person.",
        "to": "Common Service Centre (CSC) or the department's office", "ask_generic": "Please tell me: {f}.",
    },
    "hi": {
        "title": "अभ्यास आवेदन (जमा नहीं हुआ)", "name": "[आपका पूरा नाम]", "address": "[आपका पूरा पता]",
        "phone": "[मोबाइल नंबर]", "aadhaar": "[आधार नंबर: सिर्फ़ आधिकारिक फ़ॉर्म पर लिखें]", "sign": "[हस्ताक्षर]",
        "l_name": "नाम", "l_address": "पता", "l_phone": "मोबाइल", "l_aadhaar": "आधार", "l_sign": "हस्ताक्षर",
        "ask": "[पूछना बाकी है]", "yes": "हाँ", "no": "नहीं", "scheme": "योजना", "dept": "विभाग", "docs": "दस्तावेज़",
        "have": "है", "need": "अभी चाहिए", "source": "आधिकारिक स्रोत",
        "warn": "यह अभ्यास की कॉपी है। इसे किसी दफ़्तर में नहीं भेजा गया। अंतिम फ़ैसला विभाग करता है।",
        "s_ready": "{n} की जो शर्तें मैं जाँच सकता हूँ, वे आप पूरी करते हैं। {d}",
        "s_docs_ok": "आपके काग़ज़ पूरे लग रहे हैं। आधिकारिक लिंक या सेवा केंद्र से आवेदन करें।",
        "s_docs_need": "अभी ये काग़ज़ चाहिए: {docs}।",
        "s_gaps": "{n} के लिए थोड़ी और जानकारी चाहिए। {q}",
        "s_refer": "{n} की एक शर्त किसी व्यक्ति को जाँचनी होगी। यह पर्ची सेवा केंद्र पर दिखाएँ।",
        "s_refused": "{n} का फ़ॉर्म नहीं बना सकता, क्योंकि {r}। ग़लत लगे तो सहायक से जाँच करवाएँ।",
        "r_refused": "शर्त पूरी नहीं हुई: ऊपर की कोई जानकारी ग़लत हो तभी दफ़्तर से जाँच करवाएँ।",
        "r_gaps": "कुछ जानकारी बाकी है: सहायक आपके साथ भर सकते हैं।",
        "r_refer": "एक आधिकारिक शर्त किसी व्यक्ति को जाँचनी होगी।",
        "r_ready": "ख़ुद जाकर आवेदन करें तो यह पर्ची और काग़ज़ साथ ले जाएँ।",
        "to": "जन सेवा केंद्र (CSC) या विभाग का दफ़्तर", "ask_generic": "कृपया बताइए: {f}।",
    },
}

FIELDS = {
    "state": ("State", "राज्य"), "age": ("Age", "उम्र"), "gender": ("Gender", "लिंग"), "occupation": ("Work", "काम"),
    "annual_income": ("Yearly family income (Rs)", "सालाना पारिवारिक आय (₹)"), "land_acres": ("Land (acres)", "ज़मीन (एकड़)"),
    "social_category": ("Category", "वर्ग"), "disability": ("Disability", "दिव्यांग"), "bpl": ("BPL household", "बीपीएल परिवार"),
    "marital_status": ("Marital status", "वैवाहिक स्थिति"), "residence": ("Rural / urban", "ग्रामीण / शहरी"),
    "minority": ("Minority", "अल्पसंख्यक"), "education": ("Education", "पढ़ाई"), "pregnant": ("Pregnant", "गर्भवती"),
    "children": ("Children", "बच्चे"), "girl_children": ("Daughters", "बेटियाँ"), "ration_card": ("Ration card", "राशन कार्ड"),
    "ex_serviceman": ("Ex-serviceman", "पूर्व सैनिक"), "labour_card": ("Labour card", "श्रमिक कार्ड"),
    "family_death": ("Death in the family", "परिवार में मृत्यु"), "marriage_planned": ("Marriage planned", "शादी तय"),
}


def _field(name: str, lang: str) -> str:
    pair = FIELDS.get(name)
    return pair[lang == "hi"] if pair else name.replace("_", " ")


def _value(v: Any, t: Dict[str, str]) -> str:
    if isinstance(v, bool):
        return t["yes"] if v else t["no"]
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}" if isinstance(v, int) and v >= 10000 else str(v).replace("_", " ")


def _question(field: str, lang: str, t: Dict[str, str]) -> str:
    q = QUESTIONS.get(field)
    text = q.get(lang) if isinstance(q, dict) else None
    return text or t["ask_generic"].format(f=_field(field, lang))


def prepare(scheme: Dict[str, Any], profile: Dict[str, Any], have: Iterable[str] = (), lang: str = "en") -> Dict[str, Any]:
    lang = "hi" if lang == "hi" else "en"
    t = T[lang]
    why = explain(scheme, profile, lang)
    checks: List[Dict[str, Any]] = why["checks"]
    fails = [c for c in checks if c["status"] == "fail"]
    missing = list(why["missing"])
    person = [c for c in checks if c["status"] == "unknown" and c["field"] not in missing]
    if fails or why["verdict"] == "no":
        route = "refused"
    elif missing:
        route = "gaps"
    elif person or why["verdict"] != "eligible":
        route = "refer"
    else:
        route = "ready"

    held = clean_have(have)
    documents = [{"doc_id": d, "label": label(d, lang), "have": satisfied(d, held), "where_to_get": where_to_get(d, lang)}
                 for d in scheme_documents(scheme)]
    needed = [d["label"] for d in documents if not d["have"]]
    questions = [{"field": f, "label": _field(f, lang), "question": _question(f, lang, t)} for f in missing]
    name = scheme.get("name") or scheme["slug"]

    draft = None
    if route != "refused":
        rows = [(t["l_name"], t["name"]), (t["l_address"], t["address"]), (t["l_phone"], t["phone"]), (t["l_aadhaar"], t["aadhaar"])]
        used = [c["field"] for c in checks if c["field"] in FIELDS]
        for f in dict.fromkeys(["state", "age", "gender", *used]):     # only facts this scheme needs: data minimisation
            if profile.get(f) is not None:
                rows.append((_field(f, lang), _value(profile[f], t)))
            elif f in missing:
                rows.append((_field(f, lang), t["ask"]))
        rows.append((t["l_sign"], t["sign"]))
        lines = [t["title"].upper(), t["warn"], "", f"{t['scheme']}: {name}"]
        if scheme.get("ministry"):
            lines.append(f"{t['dept']}: {scheme['ministry']}")
        lines += [""] + [f"{k}: {v}" for k, v in rows]
        if documents:
            lines += ["", f"{t['docs']}:"] + [f"[{'x' if d['have'] else ' '}] {d['label']} ({t['have'] if d['have'] else t['need']})"
                                               for d in documents]
        if scheme.get("source_url"):
            lines += ["", f"{t['source']}: {scheme['source_url']}"]
        draft = {"title": t["title"], "fields": [{"label": k, "value": v} for k, v in rows], "text": "\n".join(lines)}

    if route == "refused":
        spoken = t["s_refused"].format(n=name, r=(fails[0]["text"] if fails else t["r_refused"]))
    elif route == "gaps":
        spoken = t["s_gaps"].format(n=name, q=questions[0]["question"])
    elif route == "refer":
        spoken = t["s_refer"].format(n=name)
    else:
        spoken = t["s_ready"].format(n=name, d=t["s_docs_need"].format(docs=", ".join(needed)) if needed else t["s_docs_ok"])
    return {
        "slug": scheme["slug"], "name": name, "route": route, "submitted": False, "warning": t["warn"], "draft": draft,
        "failed_rules": fails, "missing_info": questions, "person_must_check": person, "documents": documents,
        "documents_ready": not needed, "spoken": spoken, "source_url": scheme.get("source_url"),
        "referral": {"to": t["to"], "reason": t[f"r_{route}"], "conditions": [c["text"] for c in fails + person]},
    }


def application_pdf(result: Dict[str, Any]) -> bytes:
    """The English draft as an A4 page with a QR code to the official source."""
    from backend.features.batches import _latin
    from backend.features.pdfdoc import Document, wrap
    doc = Document("Practice application")
    page, y = doc.page(), 70.0
    for i, para in enumerate(result["draft"]["text"].split("\n")):
        bold = i == 0
        for ln in wrap(_latin(para), 14 if bold else 11, 390 if y < 170 else 475, bold) or [""]:
            if y > 790:
                page, y = doc.page(), 70.0
            page.text(60, y, ln, 14 if bold else 11, "F2" if bold else "F1")
            y += 20 if bold else 16
    if result.get("source_url"):
        doc.pages[0].qr(465, 50, 80, result["source_url"])
    return doc.output()
