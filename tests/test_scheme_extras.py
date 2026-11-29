"""Apply steps, official-rule evidence, nearest match for ruled-out schemes, metadata on unchanged schemes."""
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.features.scheme_extras import apply_steps, evidence


def test_apply_steps_split_by_mode_and_step():
    out = apply_steps("Online: Step 1: Visit the portal. Step 2: Fill the form and upload documents. "
                      "Offline: Visit the nearest block office. Submit the form with copies.")
    assert [p["mode"] for p in out] == ["Online", "Offline"]
    assert out[0]["steps"] == ["Visit the portal.", "Fill the form and upload documents."]
    assert out[1]["steps"] == ["Visit the nearest block office.", "Submit the form with copies."]


def test_apply_steps_without_markers_and_csc():
    assert apply_steps("Apply at the bank branch. Carry your Aadhaar.")[0] == \
        {"mode": "", "steps": ["Apply at the bank branch.", "Carry your Aadhaar."]}
    assert apply_steps("Online - via CSC: Step 1: Go to a CSC.")[0]["mode"] == "Online - via CSC"
    assert apply_steps("") == []


def test_evidence_quotes_the_rule_sentence():
    text = ("The applicant must be a woman. She should be aged between 40 and 79 years. "
            "The family must hold a BPL ration card.")
    ev = evidence({"gender": "female", "age": {"min": 40, "max": 79}, "bpl": True, "occupation": None}, text)
    assert ev["gender"] == "The applicant must be a woman."
    assert ev["age"].startswith("She should be aged") and ev["bpl"].startswith("The family must hold")
    assert "occupation" not in ev


def test_scheme_detail_has_steps_and_evidence(store):
    store.update_meta("pmuy", {"sections": {
        "eligibility": "The applicant must be a woman of at least 18 years of age from a BPL household.",
        "application_process": "Offline: Step 1: Visit the LPG distributor. Step 2: Submit the KYC form."}})
    d = TestClient(app).get("/schemes/pmuy").json()
    assert d["apply_steps"][0]["steps"][0] == "Visit the LPG distributor."
    assert "woman" in d["evidence"]["gender"] and "sections" not in d


def test_ruled_out_scheme_gets_nearest_match(store):
    body = TestClient(app).post("/eligibility", json={"profile": {"state": "Uttar Pradesh", "gender": "male",
                                                                   "age": 30}, "limit": 50}).json()
    no = {s["slug"]: s for s in body["schemes"] if s["verdict"] == "no"}
    assert "pmuy" in no   # women only
    near = no["pmuy"].get("nearest")
    assert near is None or near["verdict"] in ("eligible", "maybe")


def test_update_meta_only_known_fields(store):
    assert store.update_meta("pm-kisan", {"benefit_amount": 6000, "criteria": {"x": 1}})
    s = store.get_scheme("pm-kisan")
    assert s["benefit_amount"] == 6000 and "x" not in (s.get("criteria") or {})


def test_scheme_list_for_sitemap(store):
    body = TestClient(app).get("/schemes").json()
    assert body["count"] == 5 and {"slug", "name", "state"} <= set(body["schemes"][0])
    up = TestClient(app).get("/schemes", params={"state": "Uttar Pradesh"}).json()
    assert "ksy" in {s["slug"] for s in up["schemes"]}
