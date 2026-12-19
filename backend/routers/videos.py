import json
from datetime import date
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import UploadFile

from backend.config import get_settings
from backend.database import get_db, session_scope
from backend.models import Claim, Video, new_id, utcnow
from backend.schemas import (
    AnalyzeAccepted, AnalyzeUrlIn, ClaimOut, EvidenceOut, ResultOut, ShotOut, StatusOut,
    VideoListOut, VideoOut,
)
from backend.security import (
    UnsafeURLError, check_extension_and_mime, rate_limit, validate_public_url,
)
from backend.services import extraction, pipeline

router = APIRouter(prefix="/api/videos", tags=["videos"])

ANALYZE_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {"schema": {
                "type": "object", "required": ["file"],
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                    "language_hint": {"type": "string", "default": "auto"},
                    "event_id": {"type": "string"},
                    "upload_date": {"type": "string", "format": "date"},
                },
            }},
            "application/json": {"schema": AnalyzeUrlIn.model_json_schema()},
        },
    }
}


def claim_out(claim: Claim) -> ClaimOut:
    return ClaimOut(
        id=claim.id, video_id=claim.video_id, shot_id=claim.shot_id, start_sec=claim.start_sec,
        end_sec=claim.end_sec, modality_source=claim.modality_source,
        claim_text_original=claim.claim_text_original, claim_text_english=claim.claim_text_english,
        human_corrected_text=claim.human_corrected_text, source_lang=claim.source_lang,
        event_date_extracted=claim.event_date_extracted, verdict=claim.verdict,
        confidence=claim.confidence, explanation=claim.explanation,
        keyframe_url=claim.shot.keyframe_url if claim.shot else None,
        evidence=[
            EvidenceOut(
                id=chunk.id, url=chunk.source.url, domain=chunk.source.canonical_domain,
                title=chunk.source.title, source_type=chunk.source.source_type,
                published_date=chunk.source.published_date, trust_score=chunk.source.trust_score,
                chunk_text=chunk.chunk_text, language=chunk.language, stance=chunk.stance,
                relevance_score=chunk.relevance_score,
            )
            for chunk in claim.evidence
        ],
    )


def load_result(db: Session, video_id: UUID) -> ResultOut:
    video = db.scalar(
        select(Video).where(Video.id == str(video_id)).options(
            selectinload(Video.shots),
            selectinload(Video.claims).selectinload(Claim.evidence),
            selectinload(Video.claims).joinedload(Claim.shot),
        )
    )
    if video is None:
        raise HTTPException(404, "Video not found.")
    return ResultOut(
        video=VideoOut.model_validate(video),
        shots=[ShotOut.model_validate(s) for s in video.shots],
        claims=[claim_out(c) for c in video.claims],
    )


def _validation_detail(exc: ValidationError) -> str:
    first = exc.errors()[0]
    field = ".".join(str(p) for p in first["loc"]) or "body"
    return f"{field}: {first['msg']}"


def _save_upload(upload: UploadFile, destination: Path) -> float | None:
    """Copy in blocks (never the whole file in RAM), then check the real content."""
    limit = get_settings().max_upload_bytes
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with destination.open("wb") as handle:
            while block := upload.file.read(256 * 1024):
                size += len(block)
                if size > limit:
                    raise HTTPException(
                        413, f"The file is larger than {get_settings().max_upload_mb} MB."
                    )
                handle.write(block)
        if size == 0:
            raise HTTPException(422, "The file is empty.")
        try:
            return extraction.check_video_file(destination)
        except extraction.ExtractionError as exc:
            raise HTTPException(422, str(exc)) from exc
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def _create_video(**values) -> None:
    with session_scope() as session:
        session.add(Video(status="queued", current_stage="Waiting to start", **values))


@router.post(
    "/analyze", status_code=202, response_model=AnalyzeAccepted,
    dependencies=[Depends(rate_limit)], openapi_extra=ANALYZE_BODY,
)
async def analyze(request: Request, background: BackgroundTasks) -> AnalyzeAccepted:
    """Accept a video file (multipart) or a URL (JSON) and start an analysis job."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise HTTPException(
            503, "The server has no GEMINI_API_KEY yet, so it cannot analyse videos."
        )
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    video_id = new_id()

    if content_type == "application/json":
        try:
            body = AnalyzeUrlIn.model_validate(await request.json())
        except json.JSONDecodeError as exc:
            raise HTTPException(400, "The request body is not valid JSON.") from exc
        except ValidationError as exc:
            raise HTTPException(422, _validation_detail(exc)) from exc
        try:
            url, _ip = await run_in_threadpool(validate_public_url, body.url)
        except UnsafeURLError as exc:
            raise HTTPException(400, str(exc)) from exc
        if reason := extraction.unsupported_url_reason(url):
            raise HTTPException(422, reason)
        hint = body.language_hint
        values = {
            "title": url[:300], "source_type": "url", "source_url": url,
            "event_id": body.event_id or None, "upload_date": body.upload_date,
        }
    elif content_type == "multipart/form-data":
        async with request.form(max_files=1, max_fields=10) as form:
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                raise HTTPException(422, "Attach a video in the 'file' field.")
            hint = str(form.get("language_hint") or "auto")[:35]
            try:
                posted = date.fromisoformat(str(form["upload_date"])) if form.get("upload_date") else None
            except ValueError as exc:
                raise HTTPException(422, "upload_date must look like 2026-01-31.") from exc
            extension = check_extension_and_mime(upload.filename, upload.content_type)
            destination = settings.upload_dir / f"{video_id}{extension}"
            duration = await run_in_threadpool(_save_upload, upload, destination)
            values = {
                "title": (Path(upload.filename).stem or "Untitled video")[:300],
                "source_type": "upload", "duration_sec": duration, "upload_date": posted,
                "event_id": str(form.get("event_id") or "")[:120] or None,
            }
    else:
        raise HTTPException(415, "Send multipart/form-data with a file, or JSON with a url.")

    # The hint is kept in detected_language until extraction replaces it.
    values["detected_language"] = extraction.language_code(hint) if hint != "auto" else None
    await run_in_threadpool(lambda: _create_video(id=video_id, **values))
    if settings.extraction_mode == "cloud_light":
        background.add_task(pipeline.run_job, video_id, hint)
    return AnalyzeAccepted(video_id=video_id, status="queued")


@router.get("", response_model=VideoListOut)
def list_videos(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> VideoListOut:
    pipeline.fail_stale_jobs(db)
    rows = db.scalars(
        select(Video).order_by(Video.created_at.desc()).offset((page - 1) * page_size)
        .limit(page_size)
    )
    return VideoListOut(
        items=[VideoOut.model_validate(v) for v in rows],
        total=db.scalar(select(func.count()).select_from(Video)), page=page, page_size=page_size,
    )


@router.get("/{video_id}/status", response_model=StatusOut)
def video_status(video_id: UUID, db: Session = Depends(get_db)) -> StatusOut:
    video = db.get(Video, str(video_id))
    if video is None:
        raise HTTPException(404, "Video not found.")
    # Polled every two seconds, so the stale-job update runs only when it could matter.
    age = (utcnow() - video.updated_at).total_seconds()
    if video.status not in ("completed", "failed") and age > get_settings().job_timeout_seconds:
        pipeline.fail_stale_jobs(db)
        db.refresh(video)
    return StatusOut(
        video_id=video.id, status=video.status, progress_pct=video.progress_pct,
        current_stage=video.current_stage, error_message=video.error_message,
    )


@router.get("/{video_id}/result", response_model=ResultOut)
def video_result(video_id: UUID, db: Session = Depends(get_db)) -> ResultOut:
    return load_result(db, video_id)


@router.delete("/{video_id}", status_code=204)
def remove_video(video_id: UUID, db: Session = Depends(get_db)) -> Response:
    video = db.get(Video, str(video_id))
    if video is None:
        raise HTTPException(404, "Video not found.")
    pipeline.delete_video(db, video)
    return Response(status_code=204)
