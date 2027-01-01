"""F21 Scam Shield v2: link checks, look-alikes, shorteners, red flags (EN / HI / Hinglish), verdict, WhatsApp."""
import pytest
from fastapi.testclient import TestClient

from backend.features import whatsapp
from backend.features.scam import check_url, extract_urls, flags, levenshtein, shield, verdict


@pytest.mark.parametrize("url", ["https://pmkisan.gov.in/", "myscheme.gov.in/schemes/pmuy", "www.nrega.nic.in",
                                 "https://scholarship.up.gov.in/index.aspx", "uidai.gov.in"])
def test_official(url):
    assert check_url(url)["kind"] == "official"


@pytest.mark.parametrize("url,near", [
    ("http://pmkisan-gov.in/register", "pmkisan.gov.in"),
    ("pm-kisan.com/apply", "pmkisan.gov.in"),
    ("https://pmkisaan.in/list", "pmkisan.gov.in"),
    ("myschemes.co.in", "myscheme.gov.in"),
    ("https://uidai-update.online/aadhaar", "uidai.gov.in"),
    ("scholarships-gov.in", "scholarships.gov.in"),
])
def test_lookalikes(url, near):
    out = check_url(url)
    assert out["kind"] == "lookalike" and out["nearest"] == near, out


@pytest.mark.parametrize("url", ["pmkisan.gov.in.verify-now.com", "http://gov-in-yojana.xyz", "sarkari-yojana-list.in",
                                 "free-laptop-yojana-2027.in"])
def test_gov_in_wrong_place_and_govish(url):
    assert check_url(url)["kind"] == "lookalike"


@pytest.mark.parametrize("url", ["bit.ly/3abcd", "https://tinyurl.com/xyz", "cutt.ly/ab", "t.co/abc"])
def test_shorteners(url):
    out = check_url(url)
    assert out["kind"] == "shortener" and "can't see where it goes" in out["message"]


def test_unknown_and_risky():
    assert check_url("https://example.com/page")["kind"] == "unknown"
    assert check_url("prizes4u.xyz")["kind"] == "risky"


def test_extract_urls_ignores_amounts_and_files():
    urls = extract_urls("Pay Rs.10.50 today. See photo.jpg and visit bit.ly/abc or https://pmkisan.gov.in/x.")
    assert [u.lower() for u in urls] == ["bit.ly/abc", "https://pmkisan.gov.in/x"]


def test_levenshtein():
    assert levenshtein("pmkisan", "pmkisaan") == 1 and levenshtein("abc", "abc") == 0


@pytest.mark.parametrize("text,code", [
    ("Apna OTP bhejo turant", "otp"),
    ("अपना ओटीपी बताएं", "otp"),
    ("Enter your UPI PIN to receive ₹2000", "upi_pin"),
    ("यूपीआई पिन डालें और पैसा पाएँ", "upi_pin"),
    ("Registration fee ₹99 only", "fee"),
    ("fee Rs 99, register now", "fee"),
    ("रजिस्ट्रेशन शुल्क ₹50 जमा करें", "fee"),
    ("Aadhaar card ki photo bhejo is number par", "aadhaar_photo"),
    ("आधार कार्ड की फोटो भेजें", "aadhaar_photo"),
    ("Last date today! Limited seats", "urgency"),
    ("आज ही आवेदन करें, सीमित सीटें", "urgency"),
    ("आपका राशन कार्ड बंद हो जाएगा", "block"),
    ("Download this app from link: yojana.apk", "apk"),
])
def test_red_flags(text, code):
    lang = "hi" if any("\u0900" <= ch <= "\u097f" for ch in text) else "en"
    got = [f["code"] for f in flags(text, lang)]
    assert code in got, (text, got)


def test_no_flags_on_clean_text():
    assert flags("PM-KISAN gives ₹6,000 a year to farmer families. Apply at pmkisan.gov.in") == []


def test_verdict_rules():
    off = [{"kind": "official"}]
    assert verdict("official", off, []) == "green"
    assert verdict("official", [], []) == "yellow"      # a real scheme's name alone is not enough for green
    assert verdict("official", [{"kind": "shortener"}], []) == "yellow"
    assert verdict("similar", [], []) == "yellow"
    assert verdict("official", [{"kind": "lookalike"}], []) == "red"
    assert verdict("official", off, [{"code": "otp", "severity": "hard"}]) == "red"
    assert verdict("not_found", [], [{"code": "urgency", "severity": "soft"}]) == "red"
    assert verdict("not_found", [], []) == "yellow"
    soft = [{"code": c, "severity": "soft"} for c in ("urgency", "forward")]
    assert verdict("similar", [{"kind": "shortener"}], soft) == "red"


def test_shield_end_to_end(store):
    real = shield("Ujjwala Yojana se free gas connection milega, apply at https://pmuy.gov.in", store)
    assert real["level"] == "green" and real["verdict"] == "official"
    fake = shield("PM Ujjwala Yojana 2027: register at pmuy-gov.in.co, fee ₹99, send OTP", store)
    assert fake["level"] == "red" and fake["icon"] == "🔴"
    assert any(u["kind"] == "lookalike" for u in fake["urls"])
    assert "Why:" in fake["share_text"] and "pmuy-gov" in fake["share_text"]
    assert "send OTP" not in fake["share_text"]                     # the forward itself is never re-shared
    hi = shield("पीएम फ्री लैपटॉप योजना: ओटीपी बताएं", store, lang="hi")
    assert hi["level"] == "red" and "हक़दार" in hi["share_text"]


def test_check_endpoint_backwards_compatible(store):
    c = TestClient(__import__("backend.api.main", fromlist=["app"]).app)
    r = c.post("/check", json={"text": "Ujjwala Yojana se free gas connection milega"}).json()
    assert r["verdict"] == "official" and "red_flags" in r and r["level"] in ("green", "yellow")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = c.post("/check/image", data={"text": "Send OTP to get PM Kisan money bit.ly/x"},
               files={"image": ("s.png", png, "image/png")})
    assert r.status_code == 200 and r.json()["level"] == "red"
    assert c.post("/check/image", files={"image": ("s.png", png, "image/png")}).status_code == 422


class FakeClient:
    def __init__(self):
        self.sent = []

    def send_text(self, to, body):
        self.sent.append((to, body))

    def mark_read(self, mid):
        pass


def test_whatsapp_forward_gets_scam_reply(store, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "s")
    msg = {"id": "wamid.f1", "from": "919800000000", "type": "text", "context": {"forwarded": True},
           "text": {"body": "PM Free Laptop Yojana! Register at bit.ly/abc, fee Rs 99. Forward to 10 groups"}}
    payload = {"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}
    assert whatsapp.messages(payload)[0]["forwarded"] is True
    client = FakeClient()
    assert whatsapp.handle(payload, client=client, seen=set()) == 1
    assert "🔴" in client.sent[0][1] and "bit.ly" in client.sent[0][1]
    ask = {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid.f2", "from": "91", "type": "text",
                                                           "text": {"body": "check: send your OTP for PM Kisan"}}]}}]}]}
    whatsapp.handle(ask, client=client, seen=set())
    assert "🔴" in client.sent[-1][1]
