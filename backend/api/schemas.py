"""Request/response models for the frozen API contract."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.core.states import normalise_state

Mode = Literal["vector", "hybrid", "rerank"]


class Profile(BaseModel):
    """Eligibility fields only. Names, phone numbers and Aadhaar are never accepted."""
    state: Optional[str] = None
    age: Optional[int] = Field(None, ge=0, le=120)
    gender: Optional[Literal["male", "female", "other"]] = None
    occupation: Optional[str] = None
    annual_income: Optional[int] = Field(None, ge=0)
    land_acres: Optional[float] = Field(None, ge=0)
    social_category: Optional[Literal["SC", "ST", "OBC", "General", "EWS"]] = None
    disability: Optional[bool] = None
    bpl: Optional[bool] = None
    marital_status: Optional[Literal["never_married", "married", "widowed", "divorced", "separated"]] = None
    residence: Optional[Literal["rural", "urban"]] = None
    minority: Optional[bool] = None
    education: Optional[Literal["none", "primary", "secondary", "higher_secondary", "graduate", "postgraduate"]] = None
    pregnant: Optional[bool] = None
    children: Optional[int] = Field(None, ge=0, le=20)
    girl_children: Optional[int] = Field(None, ge=0, le=20)
    ration_card: Optional[Literal["AAY", "PHH", "NPHH", "none"]] = None
    ex_serviceman: Optional[bool] = None
    labour_card: Optional[bool] = None           # registered with the labour / construction workers' board
    family_death: Optional[bool] = None          # an earning member of the family died (recently)
    marriage_planned: Optional[bool] = None      # a marriage (usually a daughter's) is coming up

    model_config = {"extra": "ignore"}

    @model_validator(mode="after")
    def _girls_within_children(self) -> "Profile":
        if self.children is not None and self.girl_children is not None and self.girl_children > self.children:
            raise ValueError("girl_children cannot be more than children")
        return self

    @field_validator("state")
    @classmethod
    def _canonical_state(cls, v: Optional[str]) -> Optional[str]:
        # One spelling everywhere: the SQL pre-filter (state IN ('ALL', %s)) compares strings exactly.
        return normalise_state(v)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = None
    lang: Optional[Literal["en", "hi", "hinglish", "mr", "bn", "gu", "pa", "or", "ta", "te", "kn", "ml", "auto"]] = "auto"
    profile: Optional[Profile] = None
    stream: bool = True

    @field_validator("session_id")
    @classmethod
    def _uuid(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        import uuid
        try:
            return str(uuid.UUID(v))
        except ValueError as exc:
            raise ValueError("session_id must be a UUID") from exc


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    state: Optional[str] = None
    category: Optional[str] = None
    lang: Optional[Literal["en", "hi"]] = None
    mode: Mode = "rerank"
    k: int = Field(5, ge=1, le=20)


class EligibilityRequest(BaseModel):
    profile: Profile
    lang: Literal["en", "hi", "hinglish"] = "en"
    limit: int = Field(50, ge=1, le=500)


class HouseholdMember(Profile):
    label: Optional[str] = Field(None, max_length=40)   # "Mother", "Son" — a role, never a name


class HouseholdRequest(BaseModel):
    shared: Profile = Profile()            # state, family income, BPL, rural/urban, category, minority, land
    members: List[HouseholdMember] = Field(..., min_length=1, max_length=10)
    lang: Literal["en", "hi", "hinglish"] = "en"


class BatchProfile(Profile):
    ref: Optional[str] = Field(None, max_length=40)     # the worker's row number / code, never a name


class BatchRequest(BaseModel):
    profiles: List[BatchProfile] = Field(..., min_length=1, max_length=100)
    lang: Literal["en", "hi", "hinglish"] = "en"


class SavedBatchRow(BaseModel):
    ref: Optional[str] = Field(None, max_length=40)        # the worker's row number / code, never a name
    group: Optional[str] = Field(None, max_length=60)      # village, ward, camp: totals are given per group
    profile: Profile
    applied: List[str] = Field(default_factory=list, max_length=30)     # scheme slugs / names already applied for
    documents: List[str] = Field(default_factory=list, max_length=40)   # documents the person has (any language)


class DashboardRequest(BaseModel):
    ids: List[str] = Field(..., min_length=1, max_length=50)
    lang: Literal["en", "hi"] = "en"


class SavedBatchRequest(BaseModel):
    rows: List[SavedBatchRow] = Field(..., min_length=1, max_length=200)
    label: Optional[str] = Field(None, max_length=100)
    lang: Literal["en", "hi", "hinglish"] = "en"


class FeedbackRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=200)
    verdict_shown: Literal["eligible", "maybe", "no"]
    reason: str = Field("", max_length=1000)
    profile: Profile = Profile()


class ReviewDecision(BaseModel):
    action: Literal["approve", "edit", "reject"]
    criteria: Optional[Dict[str, Any]] = None        # required for "edit": the corrected criteria


class WhyRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=200)
    profile: Profile = Profile()
    lang: Literal["en", "hi", "hinglish"] = "en"


class GrievanceRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=200)
    issue: Literal["rejected", "delayed", "not_paid", "other"] = "rejected"
    details: Optional[str] = Field(None, max_length=1000)
    lang: Literal["en", "hi"] = "en"


class CheckRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=4000)
    lang: Literal["en", "hi"] = "en"


class AlertSubscribe(BaseModel):
    channel: Literal["whatsapp", "push"]
    endpoint: str = Field(..., min_length=10, max_length=2000)   # PushSubscription JSON, or the WhatsApp number
    profile: Profile
    lang: Literal["en", "hi", "hinglish"] = "en"


class DocProblem(BaseModel):
    code: Literal["unreadable", "wrong_type", "not_required", "expired", "too_old", "old", "no_name"]
    message: str


class DocCheckResponse(BaseModel):
    """POST /documents/check (multipart: image, slug, doc_name, lang). Nothing from the image is stored."""
    ok: bool
    doc_type: str
    issue_date: Optional[str] = None
    expiry_date: Optional[str] = None
    problems: List[DocProblem] = []
    advice: str


class EligibilityItem(BaseModel):
    slug: str
    name: str
    verdict: Literal["eligible", "maybe", "no"]
    reasons: List[str]
    missing: List[str]
    also_check: List[str] = []
    source_url: Optional[str] = None
    last_checked: Optional[str] = None
    verification: Optional[str] = None
    benefit_amount: Optional[int] = None
    documents_required: List[str] = []
    apply_mode: List[str] = []
    state: Optional[str] = None
    category: Optional[str] = None
    nearest: Optional[Dict[str, Any]] = None
    closes_on: Optional[str] = None
    closed: Optional[bool] = None
    benefit_monthly: Optional[int] = None          # set when the official text states a monthly amount
    documents_canonical: List[Dict[str, str]] = [] # [{id, label}]: standard document ids (rules/documents.py)
    checks: List[Dict[str, str]] = []              # "why this result": {field, status: ok|fail|unknown, text}


class EligibilityResponse(BaseModel):
    profile: Dict[str, Any]
    counts: Dict[str, int]
    schemes: List[EligibilityItem]
    follow_up: Optional[Dict[str, Any]] = None
    money: Optional[Dict[str, Any]] = None
    top: List[Dict[str, Any]] = []                 # "Top 3 to apply for now" (features.ranking)


class IngestRequest(BaseModel):
    source: Literal["hf", "scraper"] = "hf"   # scraper = Person B's ingest.refresh.run()
    slugs: Optional[List[str]] = None
    state: str = "any"   # "any" = central + every state; or one state name
    limit: int = 0


# ---------------------------------------------------------------- after "you are eligible" (F15-F22)
DocId = str   # canonical document id (backend/rules/documents.py) or free text, normalised on the server


class DocumentsUnlockRequest(BaseModel):
    profile: Profile
    have_documents: List[DocId] = Field(default_factory=list, max_length=60)
    lang: Literal["en", "hi", "hinglish"] = "en"


class PlanRequest(BaseModel):
    profile: Profile
    have_documents: List[DocId] = Field(default_factory=list, max_length=60)
    lang: Literal["en", "hi", "hinglish"] = "en"
    district: Optional[str] = Field(None, max_length=80)    # for the nearest office per step (never stored)
    start: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")   # ISO date; default today


class ForecastMember(Profile):
    label: Optional[str] = Field(None, max_length=40)        # "Daughter", "Mother": a role, never a name


class ForecastRequest(BaseModel):
    profile: Profile
    members: List[ForecastMember] = Field(default_factory=list, max_length=8)
    years: int = Field(5, ge=1, le=10)
    event: Optional[Literal["baby_born", "child_school_entry", "child_class_9", "marriage", "spouse_death",
                            "turning_60", "job_loss", "disability"]] = None
    lang: Literal["en", "hi", "hinglish"] = "en"


class RejectionRequest(BaseModel):
    text: Optional[str] = Field(None, max_length=2000)
    slug: Optional[str] = Field(None, max_length=200)
    lang: Literal["en", "hi", "hinglish"] = "en"


class ApplicationRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=200)
    profile: Profile = Profile()
    have_documents: List[DocId] = Field(default_factory=list, max_length=60)
    lang: Literal["en", "hi", "hinglish"] = "en"


class RtiRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=200)
    application_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    application_ref_placeholder: str = Field("[application / reference number]", max_length=60)
    lang: Literal["en", "hi"] = "en"


class ScamCheckRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=4000)
    lang: Literal["en", "hi"] = "en"
