"""Endpoints for the optional Colab GPU worker (EXTRACTION_MODE=worker_queue)."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_db
from backend.models import Video, utcnow
from backend.schemas import AnalyzeAccepted, WorkerExtractionIn, WorkerJobOut
from backend.security import require_worker_key
from backend.services import pipeline
from backend.services.extraction import Extraction, Segment, language_code

router = APIRouter(
    prefix="/api/worker", tags=["worker"], dependencies=[Depends(require_worker_key)]
)


def _job_in_extraction(db: Session, video_id: UUID) -> Video:
    video = db.get(Video, str(video_id))
    if video is None:
        raise HTTPException(404, "Video not found.")
    if video.status != "extracting":
        raise HTTPException(409, f"This job is '{video.status}', not waiting for extraction.")
    return video


@router.post("/claim-job", response_model=WorkerJobOut, responses={204: {"description": "No jobs"}})
def claim_job(db: Session = Depends(get_db)):
    """Hand the oldest queued job to a worker. Two workers never receive the same job."""
    if get_settings().extraction_mode != "worker_queue":
        raise HTTPException(409, "The server is not running in worker_queue mode.")
    pipeline.fail_stale_jobs(db)
    candidates = db.scalars(
        select(Video.id).where(Video.status == "queued").order_by(Video.created_at).limit(5)
    ).all()
    for video_id in candidates:
        taken = db.execute(
            update(Video).where(Video.id == video_id, Video.status == "queued").values(
                status="extracting", progress_pct=10, updated_at=utcnow(),
                current_stage="Reading speech and on-screen text (GPU worker)",
            )
        )
        db.commit()
        if taken.rowcount:
            video = db.get(Video, video_id, populate_existing=True)
            return WorkerJobOut(
                video_id=video.id, source_type=video.source_type, source_url=video.source_url,
                media_path=(
                    f"/api/worker/{video.id}/media" if video.source_type == "upload" else None
                ),
                language_hint=video.detected_language or "auto",
                max_video_seconds=get_settings().max_video_seconds,
            )
    return Response(status_code=204)


@router.get("/{video_id}/media")
def job_media(video_id: UUID, db: Session = Depends(get_db)) -> FileResponse:
    """Let the worker download an uploaded video. The file is deleted after extraction."""
    _job_in_extraction(db, video_id)
    path = pipeline.upload_path(str(video_id))
    if path is None:
        raise HTTPException(404, "The uploaded file is gone.")
    return FileResponse(path, media_type="application/octet-stream")


@router.post("/{video_id}/submit-extraction", status_code=202, response_model=AnalyzeAccepted)
def submit_extraction(
    video_id: UUID, body: WorkerExtractionIn, background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> AnalyzeAccepted:
    video = _job_in_extraction(db, video_id)
    db.rollback()  # release the read before the pipeline writes
    if body.error:
        pipeline.fail_job(video.id, f"The GPU worker could not read this video: {body.error}")
        pipeline.remove_upload(video.id)
        return AnalyzeAccepted(video_id=video.id, status="failed")
    language = language_code(body.detected_language)
    result = Extraction(
        segments=[
            Segment(
                s.start_sec, s.end_sec, s.asr_text.strip(), s.ocr_text.strip(),
                language_code(s.detected_lang) or language, s.keyframe_url,
            )
            for s in body.shots if s.asr_text.strip() or s.ocr_text.strip()
        ],
        language=language, language_confidence=body.language_confidence,
        duration=body.duration_sec,
    )
    try:
        pipeline.save_extraction(video.id, result)
        pipeline.set_stage(video.id, "translating", 35, "Translating to English")
    except pipeline.JobAborted as exc:
        raise HTTPException(409, "This job is no longer active.") from exc
    pipeline.remove_upload(video.id)
    background.add_task(pipeline.resume_job, video.id)
    return AnalyzeAccepted(video_id=video.id, status="translating")
