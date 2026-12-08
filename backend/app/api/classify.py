"""POST /api/classify: classify one piece of text (docs/interfaces.md, section 1).

For direct use and testing. The upload pipeline calls app.services.classification.classify_text()
directly instead, because consent was already recorded at upload.

Needs a signed-in user.

Errors (same codes as the forensics API, FastAPI's {"detail": "..."} body)
  401  not signed in
  400  consent missing or not true
  413  text longer than FARDNAMA_CLASSIFY_MAX_CHARS (default 20,000 characters)
  422  request validation error (for example `text` missing or not a string)
  503  the classifier model is not available on this server; the reason is logged, not
       returned, so model paths and hashes are not shown to clients
Nothing is stored. The submitted text is never logged.
"""
from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.deps import current_user
from app.services.classification import classify_text
from app.services.classifier_model import ClassifierUnavailable

logger = logging.getLogger(__name__)

router = APIRouter(tags=["classification"], dependencies=[Depends(current_user)])

MAX_TEXT_CHARS = int(os.getenv("FARDNAMA_CLASSIFY_MAX_CHARS", "20000"))


class ClassifyRequest(BaseModel):
    text: str = Field(..., description="Text to classify, e.g. the OCR text of a screenshot.")
    consent: bool = Field(False, description="Explicit consent to process this text.")


@router.post("/classify")
def classify(request: ClassifyRequest) -> dict:
    """Return label, calibrated confidence, Doxxing indicator and language for one text."""
    if request.consent is not True:
        raise HTTPException(
            status_code=400, detail="Explicit consent is required before processing.")
    if len(request.text) > MAX_TEXT_CHARS:
        raise HTTPException(
            status_code=413,
            detail=f"Text exceeds the {MAX_TEXT_CHARS}-character limit.")
    try:
        return classify_text(request.text)
    except ClassifierUnavailable as exc:
        logger.error("Classification unavailable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="The classifier model is not available on this server.") from exc
