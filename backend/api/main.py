"""FastAPI app: the frozen API contract.

    POST /chat            streamed answer (SSE) or JSON, citations, scheme cards, follow-up question
    POST /voice           transcript + same as /chat + audio URL
    POST /eligibility     profile -> ranked schemes with eligible / maybe / no + reasons
    POST /search          retrieval only (debug, eval, Day 1 unblocker)
    GET  /schemes/{slug}  scheme detail, documents, source, last checked, verification
    GET  /updates         recent change log
    POST /check           fake-scheme checker: does the scheme in a forwarded message exist?
    POST /household       one family: shared facts + each member's own eligibility, household total
    POST /eligibility/batch  helper mode for CSC / NGO workers: up to 100 profiles at once
    POST /grievance       rejected / delayed / unpaid: common reasons + a CPGRAMS-ready letter
    GET|POST /whatsapp/webhook  WhatsApp Cloud API bot (inert until WHATSAPP_* are set)
    GET  /coverage        schemes loaded per state, with rules, verified
    POST /admin/ingest    trigger re-crawl / re-load (X-Admin-Token)
    GET  /health          liveness, used to keep the free server warm
    GET  /metrics         usage counters for the free-tier watch

Run: uvicorn backend.api.main:app --reload
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any, Dict, Iterator, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse

from backend.agent.flow import Agent, AgentConfig
from backend.api.schemas import (BatchRequest, CheckRequest, ChatRequest, EligibilityRequest, EligibilityResponse,
                                 GrievanceRequest, HouseholdRequest, IngestRequest, SearchRequest)
from backend.features.household import closing
from backend.core import usage
from backend.core.config import get_settings
from backend.core.ratelimit import RateLimitMiddleware
from backend.providers.speech import get_speech
from backend.rag.search import retrieve
from backend.rag.store import Filters, get_store
from backend.rules import evaluate, pick_followup

VERSION = "0.1.0"
log = logging.getLogger("haqdar")
DATA_CREDIT = "Data: myScheme.gov.in, Govt. of India"

app = FastAPI(title="Haqdar AI", version=VERSION,
              description="Hakk se, apni yojana. Unofficial assistant; " + DATA_CREDIT)
settings = get_settings()
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins or ["*"], allow_methods=["*"],
                   allow_headers=["*"])

app.add_middleware(RateLimitMiddleware)

_ingest_lock = threading.Lock()
_ingest_state: Dict[str, Any] = {"running": False, "last": None}


def _sse(event: Dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _chat_stream(events: Iterator[Dict[str, Any]]) -> Iterator[str]:
    try:
        for ev in events:
            yield _sse(ev)
    except Exception as exc:  # noqa: BLE001 - tell the client instead of cutting the stream
        log.exception("chat stream failed")
        yield _sse({"type": "error", "detail": "Something went wrong. Please try again.", "error": type(exc).__name__})


@app.get("/health")
def health() -> Dict[str, Any]:
    store = get_store()
    return {"status": "ok", "version": VERSION, "db": store.ping(), "store": type(store).__name__,
            "llm": settings.llm_provider if not settings.offline else "fake"}


@app.get("/metrics")
def metrics() -> Dict[str, Any]:
    from backend.features.coverage import coverage
    out = usage.snapshot()
    try:
        out["coverage"] = coverage(get_store())["total"]
    except Exception:  # noqa: BLE001 - metrics must not fail on a DB blip
        pass
    return out


@app.get("/coverage")
def coverage_endpoint() -> Dict[str, Any]:
    from backend.features.coverage import coverage
    return coverage(get_store(), official_total=OFFICIAL_TOTAL)


@app.post("/check")
def check(req: CheckRequest) -> Dict[str, Any]:
    from backend.agent.router import SchemeIndex
    from backend.features.checker import check_message
    store = get_store()
    global _check_index
    if _check_index is None or _check_index.store is not store:
        _check_index = SchemeIndex(store)
    return check_message(req.text, store, _check_index, req.lang)


_check_index = None


@app.post("/household")
def household_endpoint(req: HouseholdRequest) -> Dict[str, Any]:
    from backend.features.household import household
    members = [m.model_dump(exclude_none=True) for m in req.members]
    return household(get_store(), members, req.shared.model_dump(exclude_none=True), req.lang)


@app.post("/eligibility/batch")
def eligibility_batch(req: BatchRequest) -> Dict[str, Any]:
    from backend.features.household import batch
    return {"results": batch(get_store(), [p.model_dump(exclude_none=True) for p in req.profiles], req.lang)}


@app.get("/whatsapp/webhook")
def whatsapp_verify(request: Request):
    """Meta's subscription handshake: echo hub.challenge when the verify token matches."""
    from backend.features import whatsapp
    q = request.query_params
    if not whatsapp.configured():
        raise HTTPException(503, "WhatsApp is not configured on this server.")
    if q.get("hub.mode") == "subscribe" and q.get("hub.verify_token") == whatsapp._env("WHATSAPP_VERIFY_TOKEN"):
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(403, "verification failed")


@app.post("/whatsapp/webhook")
async def whatsapp_incoming(request: Request, background: BackgroundTasks,
                            x_hub_signature_256: str = Header("")):
    from backend.features import whatsapp
    if not whatsapp.configured():
        raise HTTPException(503, "WhatsApp is not configured on this server.")
    body = await request.body()
    if not whatsapp.verify_signature(body, x_hub_signature_256):
        raise HTTPException(401, "bad signature")
    payload = json.loads(body or b"{}")
    background.add_task(whatsapp.handle, payload)   # 200 right away; Meta retries slow webhooks
    return {"ok": True}


@app.post("/grievance")
def grievance(req: GrievanceRequest) -> Dict[str, Any]:
    from backend.features.grievance import draft
    s = get_store().get_scheme(req.slug)
    if not s:
        raise HTTPException(404, "Scheme not found")
    return draft(s, req.issue, req.details, req.lang)
OFFICIAL_TOTAL = 5204   # myScheme search total, 28 Nov 2026 (ingest.scraper --list prints the current one)


@app.post("/chat")
def chat(req: ChatRequest):
    agent = Agent(AgentConfig())
    lang = None if req.lang in (None, "auto") else req.lang
    profile = req.profile.model_dump(exclude_none=True) if req.profile else None
    events = agent.events(req.message, req.session_id, lang, profile)
    if req.stream:
        return StreamingResponse(_chat_stream(events), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    final: Dict[str, Any] = {}
    for ev in events:
        if ev["type"] == "final":
            final = ev
    final.pop("type", None)
    return JSONResponse(final)


@app.post("/voice")
async def voice(audio: UploadFile = File(...), session_id: Optional[str] = Form(None),
                lang: Optional[str] = Form(None), transcript: Optional[str] = Form(None),
                speak: bool = Form(True), transcribe_only: bool = Form(False), speak_only: bool = Form(False)):
    """Upload audio -> transcript -> same answer as /chat -> optional TTS.

    Modes for the UI's editable-transcript flow:
      transcribe_only=true  -> {"transcript"} only; the user edits it, then sends it to /chat
      speak_only=true       -> {"audio_url"} for `transcript` (read an answer aloud)
    Sending `transcript` with any small audio blob skips speech-to-text.
    """
    speech = get_speech()
    text = (transcript or "").strip()
    detected = None
    if speak_only:
        if speech is None:
            raise HTTPException(503, "Voice output is not configured on this server.")
        if not text:
            raise HTTPException(422, "Nothing to speak.")
        return {"audio_url": speech.synthesize(text, lang or "hi")}
    if not text:
        if speech is None:
            raise HTTPException(503, "Voice is not configured on this server (set SARVAM_API_KEY).")
        raw = await audio.read()
        if len(raw) > 10 * 1024 * 1024:
            raise HTTPException(413, "Audio too large (max 10 MB).")
        text, detected = speech.transcribe(raw, audio.filename or "audio.webm",
                                           audio.content_type or "audio/webm")
    if not text:
        raise HTTPException(422, "Could not understand the audio. Please try again or type your question.")
    if transcribe_only:
        return {"transcript": text, "detected_language": detected}
    req = ChatRequest(message=text, session_id=session_id, lang=lang or "auto", stream=False)
    final = Agent(AgentConfig()).run(req.message, req.session_id, None if req.lang == "auto" else req.lang)
    final.pop("type", None)
    audio_url = None
    if speak and speech is not None:
        try:
            audio_url = speech.synthesize(final["answer"]["text"], final["lang"])
        except Exception:  # noqa: BLE001 - text answer still goes back
            log.exception("tts failed")
    return {"transcript": text, "detected_language": detected, **final, "audio_url": audio_url}


@app.post("/eligibility", response_model=EligibilityResponse)
def eligibility(req: EligibilityRequest):
    store = get_store()
    profile = req.profile.model_dump(exclude_none=True)
    schemes = store.list_schemes(state=profile.get("state"))
    verdicts = evaluate(profile, schemes, req.lang)
    by_id = {s["id"]: s for s in schemes}
    counts = {k: sum(v.verdict == k for v in verdicts) for k in ("eligible", "maybe", "no")}
    items = []
    for v in verdicts[:req.limit]:
        s = by_id[v.scheme_id]
        tags = s.get("tags") or {}
        items.append({**v.to_dict(), "source_url": s.get("source_url"), "last_checked": s.get("last_checked"),
                      "verification": s.get("verification"), "benefit_amount": s.get("benefit_amount"),
                      "documents_required": s.get("documents_required") or [],
                      "apply_mode": tags.get("applicationMode") or [], "state": s.get("state"),
                      "category": s.get("category"), **closing(s)})
    nearest_matches(items, verdicts, by_id)
    return {"profile": profile, "counts": counts, "schemes": items,
            "follow_up": pick_followup(verdicts, req.lang), "money": money_total(verdicts, by_id)}


def nearest_matches(items, verdicts, by_id) -> None:
    """"Why not" + nearest match: each ruled-out scheme gets the closest scheme in the same category the
    user does qualify for (eligible first, then maybe). No dead ends."""
    ok = [v for v in verdicts if v.verdict in ("eligible", "maybe")]
    for it in items:
        if it["verdict"] != "no":
            continue
        cat = it.get("category")
        for v in sorted(ok, key=lambda v: v.verdict != "eligible"):
            s = by_id[v.scheme_id]
            if cat and s.get("category") == cat and s["name"].lower() != it["name"].lower():
                it["nearest"] = {"slug": s["slug"], "name": s["name"], "verdict": v.verdict}
                break


def money_total(verdicts, by_id) -> Dict[str, Any]:
    """"You may be eligible for ₹X/year": a conservative estimate (see features.household.countable_amount).

    One scheme per name. "maybe" adds what the same rule would count once the missing answers are given.
    """
    from backend.features.household import MONEY_CAP, countable_amount

    def total(kind):
        seen, amt, n = set(), 0, 0
        for v in verdicts:
            if v.verdict != kind:
                continue
            s = by_id[v.scheme_id]
            key = s["name"].lower()
            probe = v if kind == "eligible" else type("V", (), {"verdict": "eligible", "reasons": [1, 2]})()
            add = countable_amount(s, probe)
            if add and key not in seen:
                seen.add(key)
                amt += add
                n += 1
        return amt, n
    eligible, n_e = total("eligible")
    maybe, n_m = total("maybe")
    return {"eligible_total": eligible, "eligible_schemes": n_e, "maybe_total": maybe, "maybe_schemes": n_m,
            "currency": "INR", "note": f"estimate: cash benefits up to ₹{MONEY_CAP:,}/year from schemes you match "
                                       f"on two or more conditions, read from the official benefit text"}


@app.post("/search")
def search(req: SearchRequest):
    res = retrieve(req.query, mode=req.mode, filters=Filters(state=req.state, category=req.category, lang=req.lang),
                   top_k=req.k)
    return res.to_dict()


@app.get("/schemes")
def scheme_list(state: Optional[str] = None) -> Dict[str, Any]:
    """Every active scheme (slug, name, state, last update): the frontend sitemap and simple browsing."""
    rows = get_store().list_schemes(state=state)
    return {"count": len(rows), "schemes": [
        {"slug": s["slug"], "name": s["name"], "state": s.get("state"), "category": s.get("category"),
         "updated_at": s.get("updated_at") or s.get("last_checked")} for s in rows]}


@app.get("/schemes/{slug}")
def scheme_detail(slug: str):
    s = get_store().get_scheme(slug)
    if not s:
        raise HTTPException(404, "Scheme not found")
    s.pop("content_hash", None)
    from backend.features.scheme_extras import apply_steps, evidence
    secs = s.pop("sections", None) or {}
    s["apply_steps"] = apply_steps(secs.get("application_process", ""))
    s["eligibility_text"] = secs.get("eligibility")
    s["exclusions_text"] = secs.get("exclusions")
    s["evidence"] = evidence(s.get("criteria") or {}, secs.get("eligibility", ""))
    s["apply_mode"] = (s.get("tags") or {}).get("applicationMode") or []
    s.update(closing(s))
    s["data_credit"] = DATA_CREDIT
    return s


@app.get("/updates")
def updates(limit: int = 20):
    return {"updates": get_store().recent_updates(min(max(limit, 1), 100))}


def _run_ingest(req: IngestRequest) -> None:
    try:
        if req.source == "hf":
            from scripts.load_hf_dataset import load
            result = load(state=req.state, limit=req.limit, slugs=req.slugs, log=log.info)
        else:
            from ingest.refresh import run  # Person B's daily refresh (sitemap diff + content_hash)
            result = run(slugs=req.slugs)
        _ingest_state["last"] = {"ok": True, "result": result}
    except Exception as exc:  # noqa: BLE001
        log.exception("ingest failed")
        _ingest_state["last"] = {"ok": False, "error": str(exc)}
    finally:
        _ingest_state["running"] = False
        _ingest_lock.release()


@app.post("/admin/ingest", status_code=202)
def admin_ingest(req: IngestRequest, background: BackgroundTasks, x_admin_token: str = Header("")):
    if not settings.admin_token or x_admin_token != settings.admin_token:
        raise HTTPException(401, "Invalid admin token")
    if req.source == "scraper":
        try:
            import ingest.refresh  # noqa: F401
        except ImportError:
            raise HTTPException(501, "Scraper refresh (ingest/refresh.py) is not in this build yet.")
    if not _ingest_lock.acquire(blocking=False):
        raise HTTPException(409, "An ingest run is already in progress")
    _ingest_state["running"] = True
    background.add_task(_run_ingest, req)
    return {"accepted": True, "source": req.source}


@app.get("/admin/ingest")
def admin_ingest_status(x_admin_token: str = Header("")):
    if not settings.admin_token or x_admin_token != settings.admin_token:
        raise HTTPException(401, "Invalid admin token")
    return _ingest_state
