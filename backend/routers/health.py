from fastapi import APIRouter

from backend.config import get_settings
from backend.database import check_database, dialect_name, vector_backend_name
from backend.schemas import HealthOut
from backend.services.search_connectors import connector_status

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    settings = get_settings()
    db_ok = check_database()
    return HealthOut(
        status="ok" if db_ok else "degraded",
        db_ok=db_ok,
        db_dialect=dialect_name(),
        vector_backend=vector_backend_name(),
        extraction_mode=settings.extraction_mode,
        gemini_configured=bool(settings.gemini_api_key),
        search_connectors=connector_status(),
        max_upload_mb=settings.max_upload_mb,
        max_video_seconds=settings.max_video_seconds,
    )
