"""FastAPI app: the frozen API contract.

    POST /chat            streamed answer (SSE) or JSON, citations, scheme cards, follow-up question
    POST /voice           transcript + same as /chat + audio URL
    POST /eligibility     profile -> ranked schemes with eligible / maybe / no + reasons
    POST /search          retrieval only (debug, eval, Day 1 unblocker)
    GET  /schemes/{slug}  scheme detail, documents, source, last checked, verification, deadline
    GET  /schemes/{slug}/reminder.ics  calendar reminder N days before the deadline
    GET  /updates         recent change log
    POST /check           fake-scheme checker: does the scheme in a forwarded message exist?
    POST /household       one family: shared facts + each member's own eligibility, household total
    POST /eligibility/batch  helper mode for CSC / NGO workers: up to 100 profiles at once
    POST /grievance       rejected / delayed / unpaid: common reasons + a CPGRAMS-ready letter
    POST /documents/check photo of a document -> right type? expired? too old? (image never stored)
    POST /alerts/subscribe, DELETE /alerts/{id}, GET /alerts/config   new-scheme + deadline alerts
    GET  /offices         tehsil + block offices in a district, or nearest by lat/lng
    POST /batches, GET /batches/{id}, GET /batches/{id}/pdf   saved helper batches (kept 30 days)
    POST /feedback        "this verdict was wrong": the hand-verification queue
    GET  /admin/review, POST /admin/review/{slug}   approve / edit / reject criteria (X-Admin-Token)
    GET|POST /whatsapp/webhook  WhatsApp Cloud API bot (inert until WHATSAPP_* are set)
    GET  /coverage        schemes loaded per state, with rules, verified
    POST /admin/ingest    trigger re-crawl / re-load (X-Admin-Token)
    GET  /documents/types, POST /documents/unlock   Document Unlock Map: which certificate unlocks the most ₹
    POST /stacking        Benefit Stacking Optimizer: schemes that clash, and the best non-clashing set
    POST /plan, /plan/pdf, /plan/ics   Haqdar Plan: dated week-by-week steps (PDF, calendar)
    POST /forecast        Future Benefits Forecast: what opens / closes in the next N years, life events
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
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse

from backend.agent.flow import Agent, AgentConfig
from backend.api.schemas import (AlertSubscribe, ApplicationRequest, BatchRequest, CheckRequest, ChatRequest, DocCheckResponse,
                                 DocumentsUnlockRequest, EligibilityRequest, EligibilityResponse, FeedbackRequest,
                                 DashboardRequest, ForecastRequest, GrievanceRequest, HouseholdRequest, IngestRequest, PlanRequest,
                                 RejectionRequest, ReviewDecision, RtiRequest, SavedBatchRequest, ScamCheckRequest,
                                 SearchRequest, WhyRequest)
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
app.add_middleware(RateLimitMiddleware)
# added last = outermost, so responses the rate limiter returns itself (429) carry CORS headers too
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins or ["*"], allow_methods=["*"],
                   allow_headers=["*"])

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
    store = get_store()
    global _check_index
    if _check_index is None or _check_index.store is not store:
        _check_index = SchemeIndex(store)
    from backend.features.scam import shield
    return shield(req.text, store, _check_index, req.lang)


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


@app.post("/documents/check", response_model=DocCheckResponse)
async def documents_check(request: Request):
    """multipart: image (JPEG / PNG / PDF, max 5 MB), slug, doc_name, lang (en | hi | hinglish).

    The body is read with a hard cap and parsed in memory (no UploadFile: it spools to disk), the bytes go to the
    vision model and are dropped when the request ends. Only the slug, doc name, type and size are traced.
    """
    from backend.core.tracing import Trace
    from backend.features.doccheck import MAX_BYTES, UploadError, check_document, parse_upload
    cap = MAX_BYTES + 64 * 1024                      # room for the form fields and multipart headers
    if int(request.headers.get("content-length") or 0) > cap:
        raise HTTPException(413, "File too large (max 5 MB).")
    body = bytearray()
    async for piece in request.stream():
        body += piece
        if len(body) > cap:
            raise HTTPException(413, "File too large (max 5 MB).")
    try:
        fields, upload = parse_upload(bytes(body), request.headers.get("content-type", ""))
        del body
        if not upload or not upload[0]:
            raise UploadError(422, "Attach the document as the 'image' field.")
        slug = fields.get("slug", "").strip()
        s = get_store().get_scheme(slug) if slug else None
        if not s:
            raise HTTPException(404, "Scheme not found")
        lang = fields.get("lang", "en") if fields.get("lang") in ("en", "hi", "hinglish") else "en"
        doc_name = fields.get("doc_name", "").strip()[:200]
        trace = Trace("doccheck", input={"slug": slug, "doc_name": doc_name, "bytes": len(upload[0]),
                                         "declared_type": upload[1]})
        result = check_document(upload[0], upload[1], s, doc_name, lang)
        trace.end({k: result[k] for k in ("ok", "doc_type")} | {"problems": [p["code"] for p in result["problems"]]})
        return result
    except UploadError as exc:
        raise HTTPException(exc.status, exc.detail) from None


@app.post("/alerts/subscribe")
def alerts_subscribe(req: AlertSubscribe) -> Dict[str, Any]:
    from backend.features.alerts import AlertError, subscribe
    profile = req.profile.model_dump(exclude_none=True)
    if not profile:
        raise HTTPException(422, "Add at least one detail (state, age, work, ...) so alerts can be matched.")
    try:
        return {"id": subscribe(get_store(), req.channel, req.endpoint, profile, req.lang)}
    except AlertError as exc:
        raise HTTPException(422, str(exc)) from None


@app.delete("/alerts/{alert_id}", status_code=204)
def alerts_unsubscribe(alert_id: str):
    from fastapi import Response
    from backend.features.alerts import unsubscribe
    if not unsubscribe(get_store(), alert_id):
        raise HTTPException(404, "Subscription not found")
    return Response(status_code=204)


@app.get("/alerts/config")
def alerts_config() -> Dict[str, Any]:
    """What the frontend needs to offer alerts: the VAPID public key for web push, and whether WhatsApp is on."""
    import os
    from backend.features import whatsapp
    from backend.features.alerts import push_configured
    return {"push": push_configured(), "vapid_public_key": os.environ.get("VAPID_PUBLIC_KEY") or None,
            "whatsapp": whatsapp.configured()}


@app.get("/offices")
def offices(state: Optional[str] = None, district: Optional[str] = None, lat: Optional[float] = None,
            lng: Optional[float] = None, type: Optional[str] = None, limit: int = 20, response: Response = None):
    """[{name, type, address, district, lat, lng, distance_km?}], nearest first when lat/lng are given, else by
    name within the district. Static data, cached for a day."""
    from backend.core.cache import get_cache
    from backend.features.offices import ATTRIBUTION, TYPES, nearest
    if not state and not district and (lat is None or lng is None):
        raise HTTPException(422, "Give a state and district, or lat and lng.")
    if (lat is not None and not -90 <= lat <= 90) or (lng is not None and not -180 <= lng <= 180):
        raise HTTPException(422, "lat / lng out of range")
    if type is not None and type not in TYPES:
        raise HTTPException(422, f"type must be one of {', '.join(TYPES)}")
    limit = min(max(limit, 1), 100)
    key = f"haqdar:offices:{state}:{district}:{round(lat, 3) if lat is not None else ''}:" \
          f"{round(lng, 3) if lng is not None else ''}:{type}:{limit}"
    cache = get_cache()
    hit = cache.get(key)
    rows = hit["rows"] if hit else nearest(get_store(), state, district, lat, lng, type, limit)
    if not hit:
        cache.set(key, {"rows": rows}, ttl=86400)
    if response is not None:
        response.headers["X-Data-Source"] = ATTRIBUTION
    return rows


@app.post("/batches")
def batches_create(req: SavedBatchRequest) -> Dict[str, Any]:
    from backend.features import batches
    rows = [{"ref": r.ref, "group": r.group, "profile": r.profile.model_dump(exclude_none=True),
             "applied": [a[:200] for a in r.applied], "documents": [d[:100] for d in r.documents]} for r in req.rows]
    return batches.create(get_store(), rows, req.label or "", req.lang)


@app.post("/batches/dashboard")
def batches_dashboard(req: DashboardRequest) -> Dict[str, Any]:
    """Unclaimed-benefits dashboard over saved batches: per group, only groups of 10+ people (no individual rows)."""
    from backend.features.dashboard import dashboard
    return dashboard(get_store(), req.ids, req.lang)


@app.post("/batches/dashboard/pdf")
def batches_dashboard_pdf(req: DashboardRequest):
    from backend.features.dashboard import dashboard, report_pdf
    return Response(report_pdf(dashboard(get_store(), req.ids, "en")), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="haqdar-village-report.pdf"'})


@app.get("/batches/{batch_id}")
def batches_get(batch_id: str) -> Dict[str, Any]:
    from backend.features import batches
    b = batches.get(get_store(), batch_id)
    if not b:
        raise HTTPException(404, "Batch not found (batches are kept for 30 days).")
    return b


@app.get("/batches/{batch_id}/pdf")
def batches_pdf(batch_id: str):
    from backend.features import batches
    b = batches.get(get_store(), batch_id)
    if not b:
        raise HTTPException(404, "Batch not found (batches are kept for 30 days).")
    return Response(batches.pdf(b), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="haqdar-batch-{batch_id[:8]}.pdf"'})


@app.post("/feedback")
def feedback_endpoint(req: FeedbackRequest) -> Dict[str, Any]:
    from backend.features.feedback import add
    if not get_store().get_scheme(req.slug):
        raise HTTPException(404, "Scheme not found")
    return {"id": add(get_store(), req.slug, req.verdict_shown, req.reason, req.profile.model_dump(exclude_none=True))}


def _require_admin(token: str) -> None:
    import hmac
    if not settings.admin_token or not hmac.compare_digest(token.encode(), settings.admin_token.encode()):
        raise HTTPException(401, "Invalid admin token")


@app.get("/admin/review")
def admin_review(limit: int = 100, x_admin_token: str = Header("")) -> Dict[str, Any]:
    from backend.features.review import queue
    _require_admin(x_admin_token)
    return queue(get_store(), min(max(limit, 1), 500))


@app.post("/admin/review/{slug}")
def admin_review_decide(slug: str, req: ReviewDecision, x_admin_token: str = Header("")) -> Dict[str, Any]:
    from backend.features.review import ReviewError, decide
    _require_admin(x_admin_token)
    try:
        return decide(get_store(), slug, req.action, req.criteria)
    except ReviewError as exc:
        raise HTTPException(404 if "not found" in str(exc) else 422, str(exc)) from None


# ---------------------------------------------------------------- after "you are eligible" (F15-F18)
@app.get("/documents/types")
def documents_types(lang: str = "en") -> Dict[str, Any]:
    """Canonical documents for the "I have these" checklist (trivial ones like a photo left out)."""
    from backend.rules.documents import DOCS, label
    return {"documents": [{"id": k, "label": label(k, lang), "label_en": d["en"], "label_hi": d["hi"]}
                          for k, d in DOCS.items() if not d.get("trivial")]}


@app.post("/documents/unlock")
def documents_unlock(req: DocumentsUnlockRequest) -> Dict[str, Any]:
    from backend.features.doc_unlock import unlock
    return unlock(get_store(), req.profile.model_dump(exclude_none=True), req.have_documents, req.lang)


@app.post("/stacking")
def stacking(req: EligibilityRequest) -> Dict[str, Any]:
    from backend.features.stacking import stack_for
    return stack_for(get_store(), req.profile.model_dump(exclude_none=True), req.lang)


def _plan(req: PlanRequest, lang: Optional[str] = None) -> Dict[str, Any]:
    from datetime import date
    from backend.features.plan import make_plan
    return make_plan(get_store(), req.profile.model_dump(exclude_none=True), req.have_documents, lang or req.lang,
                     district=req.district, start=date.fromisoformat(req.start) if req.start else None)


@app.post("/plan")
def plan(req: PlanRequest) -> Dict[str, Any]:
    return _plan(req)


@app.post("/plan/pdf")
def plan_pdf_endpoint(req: PlanRequest):
    from backend.features.plan import plan_pdf
    return Response(plan_pdf(_plan(req, "en")), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="haqdar-plan.pdf"'})


@app.post("/plan/ics")
def plan_ics_endpoint(req: PlanRequest):
    from backend.features.plan import plan_ics
    ics = plan_ics(_plan(req), lang=req.lang if req.lang == "hi" else "en")
    if ics is None:
        raise HTTPException(404, "No upcoming deadlines in this plan.")
    return Response(ics, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="haqdar-plan-deadlines.ics"'})


@app.post("/forecast")
def forecast_endpoint(req: ForecastRequest) -> Dict[str, Any]:
    from backend.features.forecast import forecast
    members = [m.model_dump(exclude_none=True) for m in req.members]
    return forecast(get_store(), req.profile.model_dump(exclude_none=True), members, req.years, req.event, req.lang)


# ---------------------------------------------------------------- fight for the money (F19-F22)
async def _read_upload(request: Request) -> tuple:
    """Read a multipart body in memory with a hard cap -> (fields, (bytes, mime) | None). Nothing touches disk."""
    from backend.features.doccheck import MAX_BYTES, UploadError, parse_upload
    cap = MAX_BYTES + 64 * 1024
    if int(request.headers.get("content-length") or 0) > cap:
        raise HTTPException(413, "File too large (max 5 MB).")
    body = bytearray()
    async for piece in request.stream():
        body += piece
        if len(body) > cap:
            raise HTTPException(413, "File too large (max 5 MB).")
    try:
        fields, upload = parse_upload(bytes(body), request.headers.get("content-type", ""))
    except UploadError as exc:
        raise HTTPException(exc.status, exc.detail) from None
    return fields, (upload if upload and upload[0] else None)


def _image_text(upload) -> str:
    from backend.features.doccheck import sniff
    from backend.features.ocr import ocr_text
    if not upload:
        return ""
    mime = sniff(upload[0])
    if not mime:
        raise HTTPException(415, "Use a JPEG, PNG or PDF photo.")
    return ocr_text(upload[0], mime)


def _decode(text: str, slug: Optional[str], lang: str) -> Dict[str, Any]:
    from backend.features.rejection import decode
    s = get_store().get_scheme(slug) if slug else None
    if slug and not s:
        raise HTTPException(404, "Scheme not found")
    if not (text or "").strip():
        raise HTTPException(422, "Paste the rejection message, or attach a clear photo of the letter.")
    return decode(text, s, lang)


@app.post("/rejection/decode")
def rejection_decode(req: RejectionRequest) -> Dict[str, Any]:
    return _decode(req.text or "", req.slug, req.lang)


@app.post("/rejection/decode/image")
async def rejection_decode_image(request: Request) -> Dict[str, Any]:
    """multipart: image (photo of the letter, read in memory, never stored), text?, slug?, lang."""
    fields, upload = await _read_upload(request)
    lang = fields.get("lang") if fields.get("lang") in ("en", "hi", "hinglish") else "en"
    read = _image_text(upload)
    text = "\n".join(t for t in (fields.get("text", "")[:2000], read) if t.strip())
    out = _decode(text, fields.get("slug", "").strip() or None, lang)
    return out | {"read_text": read[:1000] if read else None}


def _scheme_or_404(slug: str) -> Dict[str, Any]:
    s = get_store().get_scheme(slug)
    if not s:
        raise HTTPException(404, "Scheme not found")
    return s


@app.post("/application/draft")
def application_draft(req: ApplicationRequest) -> Dict[str, Any]:
    """Practice application, or a referral when a person must check. Nothing is submitted; identity stays [brackets]."""
    from backend.features.application import prepare
    return prepare(_scheme_or_404(req.slug), req.profile.model_dump(exclude_none=True), req.have_documents, req.lang)


@app.post("/application/draft/pdf")
def application_draft_pdf(req: ApplicationRequest):
    from backend.features.application import application_pdf, prepare
    res = prepare(_scheme_or_404(req.slug), req.profile.model_dump(exclude_none=True), req.have_documents, "en")
    if not res["draft"]:
        raise HTTPException(409, res["spoken"])
    return Response(application_pdf(res), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="practice-application.pdf"'})


@app.post("/rti")
def rti_endpoint(req: RtiRequest) -> Dict[str, Any]:
    """RTI application text (Section 6(1)); the citizen's name, address and application number stay [brackets]."""
    from backend.features.rti import rti_letter
    return rti_letter(_scheme_or_404(req.slug), req.application_date, req.application_ref_placeholder, req.lang)


@app.post("/rti/pdf")
def rti_pdf_endpoint(req: RtiRequest):
    from backend.features.rti import rti_letter, rti_pdf
    letter = rti_letter(_scheme_or_404(req.slug), req.application_date, req.application_ref_placeholder, "en")
    return Response(rti_pdf(letter), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="rti-application.pdf"'})


@app.get("/escalation")
def escalation(slug: str, applied_on: Optional[str] = None, lang: str = "en",
               rti_filed_on: Optional[str] = None) -> Dict[str, Any]:
    from datetime import date
    from backend.features.rti import ladder
    try:
        applied = date.fromisoformat(applied_on) if applied_on else None
    except ValueError:
        raise HTTPException(422, "applied_on must be YYYY-MM-DD") from None
    if applied and applied > date.today():
        raise HTTPException(422, "applied_on is in the future")
    try:
        rti_on = date.fromisoformat(rti_filed_on) if rti_filed_on else None
    except ValueError:
        raise HTTPException(422, "rti_filed_on must be YYYY-MM-DD") from None
    return ladder(_scheme_or_404(slug), applied, lang=lang, rti_filed_on=rti_on)


@app.post("/check/image")
async def check_image(request: Request) -> Dict[str, Any]:
    """multipart: image (screenshot of a forward, read in memory, never stored), text?, lang."""
    from backend.agent.router import SchemeIndex
    from backend.features.scam import shield
    fields, upload = await _read_upload(request)
    lang = "hi" if fields.get("lang") == "hi" else "en"
    read = _image_text(upload)
    text = "\n".join(t for t in (fields.get("text", "")[:4000], read) if t.strip())
    if len(text.strip()) < 3:
        raise HTTPException(422, "We couldn't read any text in the screenshot. Paste the message instead.")
    store = get_store()
    global _check_index
    if _check_index is None or _check_index.store is not store:
        _check_index = SchemeIndex(store)
    return shield(text, store, _check_index, lang) | {"read_text": read[:1500] if read else None}


@app.get("/portal-windows")
def portal_windows(state: Optional[str] = None, lang: str = "en", slugs: Optional[str] = None) -> Dict[str, Any]:
    """Registration / correction / renewal / eKYC windows: open now, opens within 14 days, closed, not announced."""
    from backend.features.portal_windows import windows_for
    return windows_for(get_store(), state, lang=lang,
                       slugs=[x for x in (slugs or "").split(",") if x.strip()] or None)


# ---------------------------------------------------------------- reach (F23-F26)
_bundle_cache: Dict[str, tuple] = {}


@app.get("/criteria/export")
def criteria_export(request: Request, state: Optional[str] = None):
    """Compact criteria + names + amounts (central + one state's schemes) for offline verdicts in the browser.
    gzip when the client accepts it; cached in memory for 6 hours and by browsers / the service worker for a day."""
    import gzip
    import time
    from backend.features.offline import bundle
    key = (state or "").strip().lower()
    hit = _bundle_cache.get(key)
    if not hit or time.time() - hit[0] > 6 * 3600:
        raw = json.dumps(bundle(get_store(), state), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        hit = (time.time(), raw, gzip.compress(raw, 6))
        _bundle_cache[key] = hit
    headers = {"Cache-Control": "public, max-age=86400", "Vary": "Accept-Encoding"}
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(hit[2], media_type="application/json", headers=headers | {"Content-Encoding": "gzip"})
    return Response(hit[1], media_type="application/json", headers=headers)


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


@app.post("/why")
def why(req: WhyRequest) -> Dict[str, Any]:
    """"Why this result" for one scheme: each rule as ok / fail / unknown with the official sentence behind it."""
    from backend.features.why import explain
    s = get_store().get_scheme(req.slug)
    if not s:
        raise HTTPException(404, "Scheme not found")
    return explain(s, req.profile.model_dump(exclude_none=True), req.lang)


@app.post("/eligibility", response_model=EligibilityResponse)
def eligibility(req: EligibilityRequest):
    store = get_store()
    profile = req.profile.model_dump(exclude_none=True)
    schemes = store.list_schemes(state=profile.get("state"))
    verdicts = evaluate(profile, schemes, req.lang)
    by_id = {s["id"]: s for s in schemes}
    counts = {k: sum(v.verdict == k for v in verdicts) for k in ("eligible", "maybe", "no")}
    items = []
    from backend.features.ranking import followup_weights, rank, top3
    from backend.features.scheme_extras import monthly_amount
    from backend.rules.documents import label as doc_label, scheme_documents
    # eligible + maybe in "apply for this first" order (features.ranking); ruled-out schemes after them
    order = {r.slug: i for i, r in enumerate(rank([(by_id[v.scheme_id], v) for v in verdicts if v.verdict != "no"]))}
    verdicts.sort(key=lambda v: ({"eligible": 0, "maybe": 1, "no": 2}[v.verdict], order.get(v.slug, 10**6)))
    for v in verdicts[:req.limit]:
        s = by_id[v.scheme_id]
        tags = s.get("tags") or {}
        items.append({**v.to_dict(), "source_url": s.get("source_url"), "last_checked": s.get("last_checked"),
                      "verification": s.get("verification"), "benefit_amount": s.get("benefit_amount"),
                      "benefit_monthly": monthly_amount(s),
                      # standard document ids + labels: the one "documents I have" list (Schemes tab, Documents
                      # tab and the plan all tick the same ids)
                      "documents_canonical": [{"id": d, "label": doc_label(d, req.lang)} for d in scheme_documents(s)],
                      "documents_required": s.get("documents_required") or [],
                      "apply_mode": tags.get("applicationMode") or [], "state": s.get("state"),
                      "category": s.get("category"), **closing(s)})
    nearest_matches(items, verdicts, by_id)
    return {"profile": profile, "counts": counts, "schemes": items, "top": top3(schemes, verdicts, 3),
            "follow_up": pick_followup(verdicts, req.lang, None, followup_weights(verdicts, schemes)),
            "money": money_total(verdicts, by_id)}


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
    from backend.features.ranking import pension_group

    def total(kind):
        seen, amt, n = set(), 0, 0
        pensions: Dict[str, int] = {}      # one pension per group: a state widow pension includes IGNWPS
        for v in verdicts:
            if v.verdict != kind:
                continue
            s = by_id[v.scheme_id]
            key = s["name"].lower()
            probe = v if kind == "eligible" else type("V", (), {"verdict": "eligible", "reasons": [1, 2]})()
            add = countable_amount(s, probe)
            if not add or key in seen:
                continue
            seen.add(key)
            group = pension_group(s)
            if group:
                pensions[group] = max(pensions.get(group, 0), add)
                continue
            amt += add
            n += 1
        return amt + sum(pensions.values()), n + len(pensions)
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
    s["deadline"] = s.get("closes_on")
    s["data_credit"] = DATA_CREDIT
    return s


@app.get("/schemes/{slug}/reminder.ics")
def scheme_reminder(slug: str, days_before: int = 3, lang: str = "en"):
    """An all-day calendar event N days before the scheme's published deadline (text/calendar)."""
    from fastapi import Response
    from backend.features.deadlines import reminder_ics
    s = get_store().get_scheme(slug)
    if not s:
        raise HTTPException(404, "Scheme not found")
    ics = reminder_ics(s, min(max(days_before, 0), 60), lang=lang if lang in ("en", "hi") else "en")
    if ics is None:
        raise HTTPException(404, "This scheme has no upcoming deadline.")
    return Response(ics, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{slug[:60]}-reminder.ics"'})


@app.get("/updates")
def updates(limit: int = 20):
    """The change log, with each listed slug's name (the log stores codes like "faewbcilw-ppm")."""
    store = get_store()
    rows = store.recent_updates(min(max(limit, 1), 100))
    for r in rows:
        d = r.get("details") or {}
        slugs = [x for k in ("updated", "new") for x in (d.get(k) or [])][:8]
        names = {}
        for slug in slugs:
            sc = store.get_scheme(slug)
            if sc:
                names[slug] = sc["name"]
        d["names"] = names
        r["details"] = d
    return {"updates": rows}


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
