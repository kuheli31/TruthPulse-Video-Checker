"""Runs one analysis job through every stage and records its progress in the database."""

import logging
import threading
from datetime import timedelta
from pathlib import Path

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import session_scope
from backend.models import (
    ChatSession, Claim, EvidenceChunk, EvidenceSource, Video, VideoShot, new_id, utcnow,
)
from backend.services import extraction, gemini_client, rag_engine, search_connectors

log = logging.getLogger(__name__)

PROCESSING = ("extracting", "translating", "retrieving", "verifying")
# One job at a time keeps memory and free API quotas under control.
_slot = threading.Semaphore(1)


class JobAborted(Exception):
    """The job was deleted or timed out while it was running."""


def set_stage(video_id: str, status: str, progress: int, stage: str) -> None:
    with session_scope() as session:
        result = session.execute(
            update(Video)
            .where(Video.id == video_id, Video.status.not_in(("failed", "completed")))
            .values(status=status, progress_pct=progress, current_stage=stage, updated_at=utcnow())
        )
        if result.rowcount == 0:
            raise JobAborted(video_id)


def fail_job(video_id: str, message: str) -> None:
    with session_scope() as session:
        session.execute(
            update(Video)
            .where(Video.id == video_id, Video.status.not_in(("failed", "completed")))
            .values(
                status="failed", error_message=message, current_stage="Stopped", updated_at=utcnow()
            )
        )


def fail_stale_jobs(session: Session) -> int:
    """Mark jobs that stopped reporting progress (for example after a server restart)."""
    settings = get_settings()
    now = utcnow()
    cutoff = now - timedelta(seconds=settings.job_timeout_seconds)
    if settings.extraction_mode == "worker_queue":
        # Queued jobs may wait for a Colab session, and GPU extraction gets a longer limit.
        worker_cutoff = now - timedelta(seconds=settings.worker_timeout_seconds)
        stale = or_(
            and_(Video.status.in_(PROCESSING[1:]), Video.updated_at < cutoff),
            and_(Video.status == "extracting", Video.updated_at < worker_cutoff),
        )
    else:
        stale = and_(Video.status.in_(("queued", *PROCESSING)), Video.updated_at < cutoff)
    result = session.execute(
        update(Video).where(stale).values(
            status="failed", current_stage="Stopped", updated_at=now,
            error_message="Processing stopped before it finished, usually because the free server "
                          "restarted. Please submit the video again.",
        ).execution_options(synchronize_session=False)
    )
    session.commit()
    return result.rowcount


def upload_path(video_id: str) -> Path | None:
    return next(get_settings().upload_dir.glob(f"{video_id}.*"), None)


def remove_upload(video_id: str) -> None:
    path = upload_path(video_id)
    if path:
        path.unlink(missing_ok=True)


def clean_orphan_uploads() -> None:
    """At startup, drop temp files whose job is no longer waiting for them."""
    folder = get_settings().upload_dir
    if not folder.exists():
        return
    with session_scope() as session:
        active = set(session.scalars(
            select(Video.id).where(Video.status.in_(("queued", "extracting")))
        ))
    for path in folder.iterdir():
        if path.is_file() and path.stem not in active:
            path.unlink(missing_ok=True)


# ---------- Entry points ----------

def run_job(video_id: str, hint: str) -> None:
    """cloud_light: extract here, then verify."""
    _guarded(video_id, lambda: (_extract(video_id, hint), _verify(video_id)))


def resume_job(video_id: str) -> None:
    """worker_queue: shots were posted by the worker, so continue with translation."""
    _guarded(video_id, lambda: _verify(video_id))


def _guarded(video_id: str, work) -> None:
    try:
        while not _slot.acquire(timeout=20):
            # Waiting behind another job is not being stuck: refresh updated_at.
            with session_scope() as session:
                session.execute(
                    update(Video).where(Video.id == video_id).values(updated_at=utcnow())
                )
        try:
            work()
        finally:
            _slot.release()
    except JobAborted:
        log.info("Job %s was cancelled or timed out", video_id)
    except (gemini_client.GeminiError, extraction.ExtractionError) as exc:
        fail_job(video_id, str(exc))
    except Exception:
        log.exception("Job %s failed", video_id)
        fail_job(video_id, "An unexpected error stopped this analysis. Please try again.")
    finally:
        remove_upload(video_id)


# ---------- Stages ----------

def _extract(video_id: str, hint: str) -> None:
    set_stage(video_id, "extracting", 10, "Reading speech and on-screen text")
    with session_scope() as session:
        video = session.get(Video, video_id)
        source_type, source_url = video.source_type, video.source_url
    if source_type == "url":
        result = extraction.extract_from_url(source_url, video_id, hint)
    else:
        path = upload_path(video_id)
        if path is None:
            raise extraction.ExtractionError("The uploaded file is gone. Please upload it again.")
        result = extraction.extract_from_file(path, hint)
        remove_upload(video_id)
    save_extraction(video_id, result)


def save_extraction(video_id: str, result: extraction.Extraction) -> None:
    with session_scope() as session:
        video = session.get(Video, video_id)
        if video is None or video.status in ("failed", "completed"):
            raise JobAborted(video_id)
        session.execute(delete(VideoShot).where(VideoShot.video_id == video_id))
        for index, item in enumerate(result.segments):
            session.add(VideoShot(
                video_id=video_id, shot_index=index, start_sec=round(item.start, 2),
                end_sec=round(max(item.end, item.start), 2),
                asr_text_original=item.asr or None, ocr_text_original=item.ocr or None,
                detected_lang=item.language or result.language, keyframe_url=item.keyframe_url,
            ))
        if result.title and video.source_type == "url":
            video.title = result.title[:300]
        video.detected_language = result.language or video.detected_language
        video.language_confidence = result.language_confidence
        video.duration_sec = result.duration or video.duration_sec
        video.updated_at = utcnow()


def needs_translation(text: str, language: str | None) -> bool:
    mostly_ascii = sum(c.isascii() for c in text) >= 0.9 * len(text)
    return not (language == "en" and mostly_ascii)


def _translate_shots(video_id: str) -> list[VideoShot]:
    with session_scope() as session:
        shots = list(session.scalars(
            select(VideoShot).where(VideoShot.video_id == video_id).order_by(VideoShot.shot_index)
        ))
    pending = [
        text for shot in shots for text in (shot.asr_text_original, shot.ocr_text_original)
        if text and needs_translation(text, shot.detected_lang)
    ]
    translations = gemini_client.translate_to_english(pending)
    with session_scope() as session:
        for shot in shots:
            for channel in ("asr", "ocr"):
                original = getattr(shot, f"{channel}_text_original")
                if original:
                    known = translations.get(original)
                    setattr(shot, f"{channel}_text_english", known.english if known else original)
            session.merge(shot)
    return shots


def _verify(video_id: str) -> None:
    set_stage(video_id, "translating", 35, "Translating to English")
    shots = _translate_shots(video_id)
    with session_scope() as session:
        video = session.get(Video, video_id)
        if video is None:
            raise JobAborted(video_id)
        posted = video.upload_date

    if not shots:
        _finish(video_id, [], {}, "No speech or readable text was found in this video.")
        return

    set_stage(video_id, "retrieving", 45, "Finding checkable claims")
    drafts = rag_engine.extract_claims(shots, posted)
    for index, draft in enumerate(drafts):
        draft.claim_id = new_id()
        set_stage(
            video_id, "retrieving", 50 + int(25 * index / len(drafts)),
            f"Searching sources for claim {index + 1} of {len(drafts)}",
        )
        hits = search_connectors.dual_query_search(draft.query_en, draft.query_original)
        draft.evidence = rag_engine.candidates_for([draft.english, draft.original], hits)
    rag_engine.rank_for_claims(drafts)

    set_stage(video_id, "verifying", 80, "Comparing claims with evidence and dates")
    _finish(video_id, drafts, rag_engine.assess_claims(drafts, posted))


def _finish(video_id: str, drafts, assessments, summary: str | None = None) -> None:
    """Store claims, evidence and the completed status in one transaction."""
    with session_scope() as session:
        video = session.get(Video, video_id)
        if video is None or video.status in ("failed", "completed"):
            raise JobAborted(video_id)
        verdicts = []
        combined: set[str] = set()
        for draft in drafts:
            claim = Claim(
                id=draft.claim_id, video_id=video_id, shot_id=draft.shot.id,
                start_sec=draft.shot.start_sec, end_sec=draft.shot.end_sec,
                modality_source=draft.modality, claim_text_original=draft.original,
                claim_text_english=draft.english, source_lang=draft.shot.detected_lang,
            )
            rag_engine.apply_decision(claim, draft, assessments.get(draft.claim_id))
            session.add(claim)
            session.flush()
            rag_engine.store_evidence(session, draft.evidence, claim.id)
            verdicts.append(claim.verdict)
            if draft.modality == "COMBINED":
                combined.add(draft.shot.id)
        if combined:
            session.execute(
                update(VideoShot).where(VideoShot.id.in_(combined)).values(combined_claim_flag=True)
            )
        video.overall_verdict, video.overall_summary = rag_engine.summarise(verdicts)
        if summary:
            video.overall_summary = summary
        video.status, video.progress_pct, video.current_stage = "completed", 100, "Done"


def delete_video(session: Session, video: Video) -> None:
    """Remove a video with everything that only exists because of it."""
    claim_ids = select(Claim.id).where(Claim.video_id == video.id)
    session.execute(
        delete(EvidenceChunk).where(EvidenceChunk.claim_id.in_(claim_ids))
        .execution_options(synchronize_session=False)
    )
    session.execute(delete(ChatSession).where(ChatSession.video_id == video.id))
    session.execute(delete(Video).where(Video.id == video.id))
    session.execute(
        delete(EvidenceSource)
        .where(~select(EvidenceChunk.id).where(EvidenceChunk.source_id == EvidenceSource.id).exists())
        .execution_options(synchronize_session=False)
    )
    session.commit()
    remove_upload(video.id)
