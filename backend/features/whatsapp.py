"""WhatsApp bot (Meta WhatsApp Cloud API): the same agent as /chat, behind a WhatsApp number.

    GET  /whatsapp/webhook   Meta's verification handshake (hub.verify_token == WHATSAPP_VERIFY_TOKEN)
    POST /whatsapp/webhook   incoming messages: text, or a voice note (transcribed with Sarvam), answered
                             with the agent's reply + up to 3 scheme cards + the follow-up question

Inert until these are set: WHATSAPP_TOKEN, WHATSAPP_PHONE_ID, WHATSAPP_VERIFY_TOKEN, WHATSAPP_APP_SECRET.
Privacy: the phone number is never stored. Each chat's session id is a keyed hash (HMAC with the app secret)
of the number, so a conversation keeps its context without the number being written anywhere.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import uuid
from typing import Any, Dict, List, Optional

import httpx

log = logging.getLogger("haqdar.whatsapp")
GRAPH = "https://graph.facebook.com/v21.0"
MAX_BODY = 4000            # WhatsApp text limit is 4096
VERDICT_ICON = {"eligible": "✅", "maybe": "❓", "no": "❌"}
HELP = {
    "en": "Namaste! Tell me about yourself (state, age, work, family income) or ask about a scheme, by text or voice note. "
          "Example: \"I am a 45 year old farmer in Bihar with 2 acres\".",
    "hi": "नमस्ते! अपने बारे में बताइए (राज्य, उम्र, काम, परिवार की आय) या किसी योजना के बारे में पूछिए, लिखकर या "
          "वॉइस नोट से। जैसे: \"मैं बिहार का 45 साल का किसान हूँ, 2 एकड़ ज़मीन है\"।",
}


def _env(name: str) -> str:
    return os.environ.get(name, "").strip().strip("\"'")


def configured() -> bool:
    return all(_env(k) for k in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET"))


def verify_signature(body: bytes, header: str) -> bool:
    """X-Hub-Signature-256: "sha256=<hex HMAC of the raw body with the app secret>"."""
    secret = _env("WHATSAPP_APP_SECRET")
    if not secret or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def session_for(wa_id: str) -> str:
    """Stable UUID per chat without storing the number (keyed hash)."""
    digest = hmac.new(_env("WHATSAPP_APP_SECRET").encode() or b"haqdar", wa_id.encode(), hashlib.sha256).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


def messages(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Incoming user messages in a webhook payload: [{"id", "from", "type", "text" | "media_id"}]."""
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            for m in (change.get("value") or {}).get("messages") or []:
                kind = m.get("type")
                item = {"id": m.get("id"), "from": m.get("from"), "type": kind}
                if kind == "text":
                    item["text"] = (m.get("text") or {}).get("body", "")
                elif kind == "audio":
                    item["media_id"] = (m.get("audio") or {}).get("id")
                elif kind == "interactive":
                    reply = (m.get("interactive") or {})
                    item["type"] = "text"
                    item["text"] = ((reply.get("button_reply") or reply.get("list_reply") or {}).get("title", ""))
                out.append(item)
    return out


def format_reply(final: Dict[str, Any], max_cards: int = 3) -> str:
    """Agent payload -> one WhatsApp message: answer, cited sources, top cards, follow-up question."""
    ans = final.get("answer") or {}
    text = re.sub(r"\s*\[(\d+)\]", r" [\1]", ans.get("text") or "").strip()
    parts = [text] if text else []
    cites = ans.get("citations") or []
    if cites:
        parts.append("\n".join(f"[{c['n']}] {c['name']}: {c.get('source_url') or ''}".strip() for c in cites[:4]))
    cards = [c for c in final.get("schemes") or [] if c.get("verdict") != "no"][:max_cards]
    if cards:
        lines = []
        for c in cards:
            icon = VERDICT_ICON.get(c.get("verdict") or "", "•")
            amt = f" (≈ ₹{int(c['benefit_amount']):,})" if c.get("benefit_amount") else ""
            closed = " — applications closed" if c.get("closed") else ""
            lines.append(f"{icon} *{c['name']}*{amt}{closed}\n{c.get('source_url') or ''}")
        parts.append("\n\n".join(lines))
    fu = final.get("follow_up")
    if fu and fu.get("question"):
        opts = f" ({' / '.join(fu['options'])})" if fu.get("options") else ""
        parts.append(f"👉 {fu['question']}{opts}")
    disclaimer = ans.get("disclaimer")
    if disclaimer:
        parts.append(f"_{disclaimer}_")
    body = "\n\n".join(p for p in parts if p)
    return body[:MAX_BODY - 1] + "…" if len(body) > MAX_BODY else body


class WhatsAppClient:
    def __init__(self, token: Optional[str] = None, phone_id: Optional[str] = None) -> None:
        self.token = token or _env("WHATSAPP_TOKEN")
        self.phone_id = phone_id or _env("WHATSAPP_PHONE_ID")
        self.http = httpx.Client(timeout=30.0, headers={"Authorization": f"Bearer {self.token}"})

    def send_text(self, to: str, body: str) -> None:
        r = self.http.post(f"{GRAPH}/{self.phone_id}/messages", json={
            "messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": body, "preview_url": False}})
        if r.status_code >= 400:
            log.warning("whatsapp send failed: %s %s", r.status_code, r.text[:200])

    def mark_read(self, message_id: str) -> None:
        self.http.post(f"{GRAPH}/{self.phone_id}/messages",
                       json={"messaging_product": "whatsapp", "status": "read", "message_id": message_id})

    def download_media(self, media_id: str) -> tuple:
        meta = self.http.get(f"{GRAPH}/{media_id}").json()
        r = self.http.get(meta["url"])
        r.raise_for_status()
        return r.content, meta.get("mime_type", "audio/ogg")


def handle(payload: Dict[str, Any], client: Optional[WhatsAppClient] = None, agent_factory=None,
           seen: Optional[set] = None) -> int:
    """Answer every new message in the payload. Returns how many were answered."""
    from backend.agent.flow import Agent, AgentConfig
    from backend.core.cache import get_cache
    from backend.core.lang import detect_lang
    from backend.providers.speech import get_speech

    client = client or WhatsAppClient()
    agent_factory = agent_factory or (lambda: Agent(AgentConfig(use_cache=True)))
    cache = get_cache()
    done = 0
    for m in messages(payload):
        mid, wa_id = m.get("id"), m.get("from")
        if not mid or not wa_id:
            continue
        key = f"wa:seen:{mid}"   # Meta retries deliveries: answer each message once
        if (seen is not None and mid in seen) or (seen is None and cache.get(key)):
            continue
        if seen is not None:
            seen.add(mid)
        else:
            cache.set(key, {"ok": 1}, ttl=86400)
        try:
            client.mark_read(mid)
        except Exception:  # noqa: BLE001
            pass
        text = (m.get("text") or "").strip()
        if m["type"] == "audio" and m.get("media_id"):
            speech = get_speech()
            if speech is None:
                client.send_text(wa_id, "Voice notes aren't available right now. Please type your question.")
                continue
            try:
                audio, mime = client.download_media(m["media_id"])
                text, _ = speech.transcribe(audio, "voice.ogg", mime)
            except Exception:  # noqa: BLE001
                log.exception("voice note failed")
                text = ""
            if not text:
                client.send_text(wa_id, "Sorry, I couldn't understand the voice note. Please try again or type it.")
                continue
        if not text:
            continue
        if text.lower() in ("hi", "hello", "namaste", "help", "start", "नमस्ते", "हेल्प"):
            lang = "hi" if re.search(r"[ऀ-ॿ]", text) or text.lower() == "namaste" else "en"
            client.send_text(wa_id, HELP[lang])
            done += 1
            continue
        try:
            final = agent_factory().run(text, session_for(wa_id), detect_lang(text))
            client.send_text(wa_id, format_reply(final))
        except Exception:  # noqa: BLE001
            log.exception("whatsapp answer failed")
            client.send_text(wa_id, "Something went wrong on our side. Please try again in a minute.")
        done += 1
    return done
