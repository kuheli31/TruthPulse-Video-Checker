"""Pydantic models for the REST API and for Gemini structured output."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Verdict = Literal["TRUE-CURRENT", "TRUE-HISTORICAL", "FALSE", "MISLEADING/OUTDATED", "UNVERIFIED"]
Stance = Literal["SUPPORTS", "CONTRADICTS", "NEUTRAL", "UNRELATED"]
Modality = Literal["ASR", "OCR", "VISUAL", "COMBINED"]
Status = Literal[
    "queued", "extracting", "translating", "retrieving", "verifying", "completed", "failed"
]


# ---------- REST API ----------

class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    db_ok: bool
    db_dialect: str
    vector_backend: str
    extraction_mode: str
    gemini_configured: bool
    search_connectors: dict[str, bool]
    max_upload_mb: int
    max_video_seconds: int


class AnalyzeUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    language_hint: str = Field(default="auto", max_length=35)
    event_id: str | None = Field(default=None, max_length=120)
    upload_date: date | None = None


class AnalyzeAccepted(BaseModel):
    video_id: str
    status: Status


class StatusOut(BaseModel):
    video_id: str
    status: Status
    progress_pct: int
    current_stage: str | None
    error_message: str | None


class VideoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    source_type: Literal["upload", "url"]
    source_url: str | None
    duration_sec: float | None
    detected_language: str | None
    language_confidence: float | None
    event_id: str | None
    upload_date: date | None
    status: Status
    progress_pct: int
    current_stage: str | None
    error_message: str | None
    overall_verdict: Verdict | None
    overall_summary: str | None
    created_at: datetime
    updated_at: datetime


class VideoListOut(BaseModel):
    items: list[VideoOut]
    total: int
    page: int
    page_size: int


class ShotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    shot_index: int
    start_sec: float
    end_sec: float
    asr_text_original: str | None
    asr_text_english: str | None
    ocr_text_original: str | None
    ocr_text_english: str | None
    detected_lang: str | None
    keyframe_url: str | None
    combined_claim_flag: bool


class EvidenceOut(BaseModel):
    id: str
    url: str
    domain: str
    title: str | None
    source_type: str
    published_date: date | None
    trust_score: float
    chunk_text: str
    language: str | None
    stance: Stance
    relevance_score: float


class ClaimOut(BaseModel):
    id: str
    video_id: str
    shot_id: str | None
    start_sec: float
    end_sec: float
    modality_source: Modality
    claim_text_original: str
    claim_text_english: str
    human_corrected_text: str | None
    source_lang: str | None
    event_date_extracted: date | None
    verdict: Verdict
    confidence: float
    explanation: str | None
    keyframe_url: str | None
    evidence: list[EvidenceOut]


class ResultOut(BaseModel):
    video: VideoOut
    shots: list[ShotOut]
    claims: list[ClaimOut]


class ClaimPatch(BaseModel):
    human_corrected_text: str | None = Field(max_length=5000)


class ChatIn(BaseModel):
    session_id: UUID | None = None
    video_id: UUID | None = None
    question: str = Field(min_length=1, max_length=1000)


class Citation(BaseModel):
    kind: Literal["source", "timestamp"]
    label: str
    url: str | None = None
    title: str | None = None
    domain: str | None = None
    published_date: str | None = None
    start_sec: float | None = None
    end_sec: float | None = None


class ChatMessageOut(BaseModel):
    id: str
    role: Literal["user", "assistant", "system"]
    content: str
    citations: list[Citation]
    abstained: bool
    created_at: datetime


class ChatOut(BaseModel):
    session_id: str
    message: ChatMessageOut


class ChatHistoryOut(BaseModel):
    session_id: str
    video_id: str | None
    messages: list[ChatMessageOut]


class WorkerJobOut(BaseModel):
    video_id: str
    source_type: Literal["upload", "url"]
    source_url: str | None
    media_path: str | None = Field(description="Path to download an uploaded file, if any")
    language_hint: str
    max_video_seconds: int


class WorkerShotIn(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(ge=0)
    asr_text: str = Field(default="", max_length=10_000)
    ocr_text: str = Field(default="", max_length=10_000)
    detected_lang: str | None = Field(default=None, max_length=35)
    keyframe_url: str | None = Field(default=None, max_length=200_000)


class WorkerExtractionIn(BaseModel):
    detected_language: str | None = Field(default=None, max_length=35)
    language_confidence: float | None = Field(default=None, ge=0, le=1)
    duration_sec: float | None = Field(default=None, ge=0)
    shots: list[WorkerShotIn] = Field(default_factory=list, max_length=300)
    error: str | None = Field(default=None, max_length=1000)


# ---------- Gemini structured output ----------
# Every field is required (nullable where needed): Gemini follows such schemas most reliably.

class LLMSegment(BaseModel):
    start: str = Field(description="Segment start as MM:SS")
    end: str = Field(description="Segment end as MM:SS")
    spoken_text: str = Field(description="Verbatim speech in its original language and script")
    on_screen_text: str = Field(description="Verbatim visible text in its original language")
    visual_note: str = Field(description="Short English note on what is shown, only if relevant")
    language: str = Field(description="ISO 639-1 code of this segment")


class LLMExtraction(BaseModel):
    title: str
    detected_language: str = Field(description="Dominant ISO 639-1 code")
    language_confidence: float
    segments: list[LLMSegment]


class LLMTranslationItem(BaseModel):
    id: int
    source_language: str = Field(description="ISO 639-1 code")
    english: str


class LLMTranslations(BaseModel):
    items: list[LLMTranslationItem]


class LLMClaim(BaseModel):
    segment: int = Field(description="Number of the segment that contains the claim")
    modality: Modality
    claim_original: str = Field(description="Exact words copied from the segment")
    claim_english: str = Field(description="Self-contained English statement of the claim")
    event_date: str | None = Field(description="YYYY, YYYY-MM or YYYY-MM-DD if stated, else null")
    time_sensitive: bool = Field(description="False for timeless facts")
    presented_as_current: bool = Field(description="True if shown as happening now or recently")
    search_query_english: str
    search_query_original: str = Field(description="Same query in the original language")


class LLMClaims(BaseModel):
    claims: list[LLMClaim]


class LLMStance(BaseModel):
    evidence_id: str
    stance: Stance


class LLMClaimAssessment(BaseModel):
    claim_id: str
    factual_status: Literal["supported", "refuted", "distorted", "insufficient"]
    event_date: str | None = Field(
        description="When the event happened according to the evidence: YYYY, YYYY-MM, YYYY-MM-DD"
    )
    confidence: float = Field(description="0.0 to 1.0")
    explanation: str
    stances: list[LLMStance]


class LLMAssessments(BaseModel):
    assessments: list[LLMClaimAssessment]


class LLMChatAnswer(BaseModel):
    answer: str
    abstained: bool
    missing_information: str = Field(
        description="What evidence is missing or conflicting, in the user's language; else empty"
    )
