"""The nine application tables."""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, String,
    Text, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import CHAR, TypeDecorator

from backend.database import Base

EMBEDDING_DIM = 768

VIDEO_STATUSES = (
    "queued", "extracting", "translating", "retrieving", "verifying", "completed", "failed",
)
VERDICTS = ("TRUE-CURRENT", "TRUE-HISTORICAL", "FALSE", "MISLEADING/OUTDATED", "UNVERIFIED")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC on every dialect (SQLite drops the offset otherwise)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class EmbeddingType(TypeDecorator):
    """vector(768) on Postgres, JSON float array on SQLite."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(EMBEDDING_DIM))
        return dialect.type_descriptor(JSON(none_as_null=True))

    def process_result_value(self, value, dialect):
        return None if value is None else [float(x) for x in value]


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Video(Base):
    __tablename__ = "videos"
    __table_args__ = (
        CheckConstraint(_in("status", VIDEO_STATUSES), name="ck_videos_status"),
        CheckConstraint(_in("source_type", ("upload", "url")), name="ck_videos_source_type"),
        Index("ix_videos_status", "status"),
        Index("ix_videos_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(300))
    source_type: Mapped[str] = mapped_column(String(10))
    source_url: Mapped[str | None] = mapped_column(Text)
    duration_sec: Mapped[float | None] = mapped_column(Float)
    detected_language: Mapped[str | None] = mapped_column(String(35))
    language_confidence: Mapped[float | None] = mapped_column(Float)
    event_id: Mapped[str | None] = mapped_column(String(120), index=True)
    upload_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    current_stage: Mapped[str | None] = mapped_column(String(200))
    error_message: Mapped[str | None] = mapped_column(Text)
    overall_verdict: Mapped[str | None] = mapped_column(String(30))
    overall_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    shots: Mapped[list["VideoShot"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", passive_deletes=True,
        order_by="VideoShot.shot_index",
    )
    claims: Mapped[list["Claim"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Claim.start_sec",
    )


class VideoShot(Base):
    __tablename__ = "video_shots"
    __table_args__ = (Index("ix_video_shots_video_id", "video_id", "shot_index"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    shot_index: Mapped[int] = mapped_column(Integer)
    start_sec: Mapped[float] = mapped_column(Float)
    end_sec: Mapped[float] = mapped_column(Float)
    asr_text_original: Mapped[str | None] = mapped_column(Text)
    asr_text_english: Mapped[str | None] = mapped_column(Text)
    ocr_text_original: Mapped[str | None] = mapped_column(Text)
    ocr_text_english: Mapped[str | None] = mapped_column(Text)
    detected_lang: Mapped[str | None] = mapped_column(String(35))
    keyframe_url: Mapped[str | None] = mapped_column(Text)
    combined_claim_flag: Mapped[bool] = mapped_column(Boolean, default=False)

    video: Mapped[Video] = relationship(back_populates="shots")


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        CheckConstraint(_in("verdict", VERDICTS), name="ck_claims_verdict"),
        CheckConstraint(
            _in("modality_source", ("ASR", "OCR", "VISUAL", "COMBINED")), name="ck_claims_modality"
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_claims_confidence"),
        Index("ix_claims_video_id", "video_id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    shot_id: Mapped[str | None] = mapped_column(ForeignKey("video_shots.id", ondelete="SET NULL"))
    start_sec: Mapped[float] = mapped_column(Float)
    end_sec: Mapped[float] = mapped_column(Float)
    modality_source: Mapped[str] = mapped_column(String(10))
    claim_text_original: Mapped[str] = mapped_column(Text)
    claim_text_english: Mapped[str] = mapped_column(Text)
    human_corrected_text: Mapped[str | None] = mapped_column(Text)
    source_lang: Mapped[str | None] = mapped_column(String(35))
    event_date_extracted: Mapped[date | None] = mapped_column(Date)
    verdict: Mapped[str] = mapped_column(String(30), default="UNVERIFIED")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    explanation: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    video: Mapped[Video] = relationship(back_populates="claims")
    shot: Mapped[VideoShot | None] = relationship()
    evidence: Mapped[list["EvidenceChunk"]] = relationship(
        back_populates="claim", passive_deletes=True,
        order_by="EvidenceChunk.relevance_score.desc()",
    )


class TranslationCache(Base):
    __tablename__ = "translation_cache"

    text_hash: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    source_lang: Mapped[str | None] = mapped_column(String(35))
    target_lang: Mapped[str] = mapped_column(String(35), default="en")
    source_text: Mapped[str] = mapped_column(Text)
    translated_text: Mapped[str] = mapped_column(Text)
    model_used: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class EvidenceSource(Base):
    __tablename__ = "evidence_sources"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    url: Mapped[str] = mapped_column(Text, unique=True)
    canonical_domain: Mapped[str] = mapped_column(String(255))
    title: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20))
    language: Mapped[str | None] = mapped_column(String(35))
    published_date: Mapped[date | None] = mapped_column(Date)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    content_hash: Mapped[str] = mapped_column(CHAR(64))
    trust_score: Mapped[float] = mapped_column(Float, default=0.5)


class EvidenceChunk(Base):
    __tablename__ = "evidence_chunks"
    __table_args__ = (
        CheckConstraint(
            _in("stance", ("SUPPORTS", "CONTRADICTS", "NEUTRAL", "UNRELATED")),
            name="ck_evidence_chunks_stance",
        ),
        Index("ix_evidence_chunks_source_id", "source_id"),
        Index("ix_evidence_chunks_claim_id", "claim_id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("evidence_sources.id", ondelete="CASCADE"))
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    chunk_text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(35))
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingType)
    stance: Mapped[str] = mapped_column(String(20), default="NEUTRAL")
    relevance_score: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    source: Mapped[EvidenceSource] = relationship(lazy="joined")
    claim: Mapped[Claim | None] = relationship(back_populates="evidence")


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    video_id: Mapped[str | None] = mapped_column(
        ForeignKey("videos.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    messages: Mapped[list["ChatMessage"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="ChatMessage.created_at"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint(_in("role", ("user", "assistant", "system")), name="ck_chat_messages_role"),
        Index("ix_chat_messages_session_id", "session_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    citations_json: Mapped[list | None] = mapped_column(JSON)
    abstained: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ApiUsageLog(Base):
    __tablename__ = "api_usage_logs"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str | None] = mapped_column(String(80))
    operation: Mapped[str] = mapped_column(String(60))
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    status_code: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
