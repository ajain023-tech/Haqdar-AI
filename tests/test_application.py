"""Practice application / referral: the route comes from fixed rules and no identity is ever filled in."""
from fastapi.testclient import TestClient

from backend.features.application import application_pdf, prepare
from backend.rag.store import MemoryStore, set_store

SCHEME = {"id": 1, "slug": "widow-pension", "name": "Widow Pension Scheme", "state": "Uttar Pradesh", "ministry": "Women Welfare",
          "criteria": {"states": ["Uttar Pradesh"], "gender": "female", "marital_status": ["widowed"], "bpl": True},
          "documents_required": ["Aadhaar Card", "Income Certificate", "Bank passbook"], "tags": {"benefitTypes": ["Cash"]},
          "benefit_amount": 12000, "source_url": "https://www.myscheme.gov.in/schemes/widow-pension"}
SAVITRI = {"state": "Uttar Pradesh", "gender": "female", "age": 45, "marital_status": "widowed", "bpl": True}


def test_ready_draft_has_facts_checklist_and_source():
    r = prepare(SCHEME, SAVITRI, ["aadhaar"])
    assert r["route"] == "ready" and r["submitted"] is False
    text = r["draft"]["text"]
    assert "Marital status: widowed" in text and "BPL household: Yes" in text and SCHEME["source_url"] in text
    assert {d["doc_id"]: d["have"] for d in r["documents"]}["aadhaar"] is True
    assert r["documents_ready"] is False and "still need" in r["spoken"]


def test_missing_fact_becomes_a_question_not_a_guess():
    r = prepare(SCHEME, {k: v for k, v in SAVITRI.items() if k != "bpl"})
    assert r["route"] == "gaps" and [m["field"] for m in r["missing_info"]] == ["bpl"]
    assert "BPL household: [to be asked]" in r["draft"]["text"] and "BPL card" in r["spoken"]


def test_failed_rule_refuses_the_draft():
    r = prepare(SCHEME, {**SAVITRI, "gender": "male"})
    assert r["route"] == "refused" and r["draft"] is None and r["failed_rules"] and r["referral"]["conditions"]


def test_identity_stays_in_brackets_and_unused_facts_are_left_out():
    r = prepare(SCHEME, {**SAVITRI, "social_category": "SC", "annual_income": 60000})
    text = r["draft"]["text"]
    for ph in ("[Your full name]", "[Your full address]", "[Mobile number]", "[Aadhaar number", "[Signature]"):
        assert ph in text
    assert "SC" not in text.split() and "60,000" not in text       # this scheme doesn't need them


def test_hindi():
    r = prepare(SCHEME, SAVITRI, lang="hi")
    assert "[आपका पूरा नाम]" in r["draft"]["text"] and "जमा नहीं हुआ" in r["draft"]["title"]


def test_api_and_pdf():
    from backend.api.main import app
    set_store(MemoryStore())
    try:
        from backend.rag.store import get_store
        get_store().upsert_scheme(dict(SCHEME))
        c = TestClient(app)
        body = {"slug": "widow-pension", "profile": SAVITRI, "have_documents": ["aadhaar"]}
        out = c.post("/application/draft", json=body)
        assert out.status_code == 200 and out.json()["route"] == "ready"
        assert c.post("/application/draft/pdf", json=body).content.startswith(b"%PDF")
        body["profile"] = {**SAVITRI, "gender": "male"}
        assert c.post("/application/draft/pdf", json=body).status_code == 409
        assert c.post("/application/draft", json={"slug": "nope"}).status_code == 404
    finally:
        set_store(None)
    assert application_pdf(prepare(SCHEME, SAVITRI)).startswith(b"%PDF")
