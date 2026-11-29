"""WhatsApp bot: handshake, signature check, message parsing, reply formatting, one answer per message."""
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.features import whatsapp

ENV = {"WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_ID": "123", "WHATSAPP_VERIFY_TOKEN": "v", "WHATSAPP_APP_SECRET": "s"}


def _payload(text="I am a farmer in Uttar Pradesh", mid="wamid.1", kind="text"):
    msg = {"id": mid, "from": "919800000000", "type": kind}
    msg.update({"text": {"body": text}} if kind == "text" else {"audio": {"id": "media1"}})
    return {"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}


def test_inert_without_config(monkeypatch):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    assert TestClient(app).get("/whatsapp/webhook").status_code == 503


def test_handshake_and_signature(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    c = TestClient(app)
    ok = c.get("/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "v", "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    assert c.get("/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x"}).status_code == 403
    body = json.dumps({"entry": []}).encode()
    assert c.post("/whatsapp/webhook", content=body, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 401
    sig = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    assert c.post("/whatsapp/webhook", content=body, headers={"X-Hub-Signature-256": sig}).status_code == 200


def test_messages_and_session_hash(monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "s")
    m = whatsapp.messages(_payload())
    assert m == [{"id": "wamid.1", "from": "919800000000", "type": "text", "text": "I am a farmer in Uttar Pradesh"}]
    sid = whatsapp.session_for("919800000000")
    assert sid == whatsapp.session_for("919800000000") and "9198" not in sid


def test_format_reply():
    final = {"answer": {"text": "You may get Rs 6000 a year [1].", "disclaimer": "Unofficial.",
                        "citations": [{"n": 1, "name": "PM-KISAN", "source_url": "https://x.gov.in"}]},
             "schemes": [{"name": "PM-KISAN", "verdict": "eligible", "benefit_amount": 6000, "source_url": "https://x.gov.in"},
                         {"name": "Other", "verdict": "no"}],
             "follow_up": {"question": "How old are you?"}}
    out = whatsapp.format_reply(final)
    assert "✅ *PM-KISAN* (≈ ₹6,000)" in out and "Other" not in out and "👉 How old are you?" in out
    assert len(whatsapp.format_reply({"answer": {"text": "x" * 5000}})) <= whatsapp.MAX_BODY


class FakeClient:
    def __init__(self):
        self.sent = []

    def send_text(self, to, body):
        self.sent.append((to, body))

    def mark_read(self, mid):
        pass


def test_handle_answers_once(store, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "s")
    client, seen = FakeClient(), set()
    assert whatsapp.handle(_payload(), client=client, seen=seen) == 1
    assert whatsapp.handle(_payload(), client=client, seen=seen) == 0     # Meta retry: not answered twice
    assert client.sent and client.sent[0][0] == "919800000000"
    whatsapp.handle(_payload("namaste", mid="wamid.2"), client=client, seen=seen)
    assert "नमस्ते" in client.sent[-1][1]
