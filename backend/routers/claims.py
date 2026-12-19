from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Claim
from backend.routers.videos import claim_out
from backend.schemas import ClaimOut, ClaimPatch

router = APIRouter(prefix="/api/claims", tags=["claims"])


@router.patch("/{claim_id}", response_model=ClaimOut)
def update_claim(claim_id: UUID, body: ClaimPatch, db: Session = Depends(get_db)) -> ClaimOut:
    """Save a human transcript correction (used for WER/CER vs. F1 evaluation)."""
    claim = db.get(Claim, str(claim_id))
    if claim is None:
        raise HTTPException(404, "Claim not found.")
    claim.human_corrected_text = (body.human_corrected_text or "").strip() or None
    db.commit()
    return claim_out(claim)
