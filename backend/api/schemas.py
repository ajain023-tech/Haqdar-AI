"""Request/response models for the frozen API contract."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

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

    model_config = {"extra": "ignore"}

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


class GrievanceRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=200)
    issue: Literal["rejected", "delayed", "not_paid", "other"] = "rejected"
    details: Optional[str] = Field(None, max_length=1000)
    lang: Literal["en", "hi"] = "en"


class CheckRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=4000)
    lang: Literal["en", "hi"] = "en"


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


class EligibilityResponse(BaseModel):
    profile: Dict[str, Any]
    counts: Dict[str, int]
    schemes: List[EligibilityItem]
    follow_up: Optional[Dict[str, Any]] = None
    money: Optional[Dict[str, Any]] = None


class IngestRequest(BaseModel):
    source: Literal["hf", "scraper"] = "hf"   # scraper = Person B's ingest.refresh.run()
    slugs: Optional[List[str]] = None
    state: str = "any"   # "any" = central + every state; or one state name
    limit: int = 0
