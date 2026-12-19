import csv
import io
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.routers.videos import load_result

router = APIRouter(prefix="/api/export", tags=["export"])

COLUMNS = [
    "video_id", "event_id", "title", "source_type", "source_url", "upload_date",
    "detected_language", "overall_verdict", "claim_id", "start_sec", "end_sec", "modality_source",
    "source_lang", "claim_text_original", "claim_text_english", "human_corrected_text",
    "event_date_extracted", "verdict", "confidence", "explanation", "evidence_count",
    "supporting_urls", "contradicting_urls",
]


def safe_cell(value):
    """Stop spreadsheets from running a cell that starts like a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@router.get("/{video_id}")
def export_video(
    video_id: UUID, format: Literal["json", "csv"] = "json", db: Session = Depends(get_db)
) -> Response:
    """Download the dataset for one video: one CSV row per claim, or the full JSON record."""
    result = load_result(db, video_id)
    headers = {"Content-Disposition": f'attachment; filename="truthpulse-{video_id}.{format}"'}
    if format == "json":
        return Response(
            result.model_dump_json(indent=2), media_type="application/json", headers=headers
        )
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, COLUMNS)
    writer.writeheader()
    video = result.video.model_dump()
    for claim in result.claims:
        row = {**video, **claim.model_dump(), "video_id": video["id"], "claim_id": claim.id}
        row["evidence_count"] = len(claim.evidence)
        for column, stance in (
            ("supporting_urls", "SUPPORTS"), ("contradicting_urls", "CONTRADICTS")
        ):
            row[column] = " | ".join(
                dict.fromkeys(e.url for e in claim.evidence if e.stance == stance)
            )
        writer.writerow({c: safe_cell(row[c]) for c in COLUMNS})
    # The byte-order mark makes Excel read non-Latin scripts correctly.
    return Response(
        "\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8", headers=headers
    )
