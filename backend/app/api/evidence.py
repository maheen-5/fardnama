"""Evidence endpoints for the FardNama core pipeline (signed-in users only).

    POST /api/evidence/upload   one file (multipart: file, consent, optional case_id)
    POST /api/evidence/text     pasted text (JSON: text, consent, optional case_id)

A new case belongs to the user who created it; adding to a case someone else owns answers 404.
"""
from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from app.api.classify import MAX_TEXT_CHARS
from app.auth.deps import CurrentUser, check_case_owner, current_user
from app.config import get_settings
from app.runtime import Runtime, runtime_dependency
from app.services.blockchain_gateway import anchor_case, cached_gateway
from app.services.classification import classify_text
from app.services.classifier_model import ClassifierUnavailable
from app.services.evidence_pipeline import EvidencePipeline, make_working_copy
from app.services.file_signature import signature_matches
from app.services.forensics_pipeline import analyse_image, ela_panel_png
from app.services.hashing import sha256_bytes
from app.services.ocr import extract_text_from_image_bytes
from app.services.severity import SeverityService
from app.services.text_extract import DOCUMENT_EXTENSIONS, extract_document_text

logger = logging.getLogger(__name__)

router = APIRouter(tags=["evidence"])

_settings = get_settings()
MAX_UPLOAD_BYTES = _settings.max_upload_bytes

# A small compressed file can declare a huge canvas (decompression bomb), so pixel count is
# limited separately from file size. Pillow's own guard uses the same limit.
MAX_IMAGE_PIXELS = _settings.max_image_pixels
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
PIXEL_LIMIT_DETAIL = "Image exceeds the pixel limit"

# These are the file types in the current core scope. Images are read by OCR, documents by
# app/services/text_extract.py.
ALLOWED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff",
    ".pdf", ".txt", ".docx",
}
IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff",
}


def enforce_pixel_limit(content: bytes) -> None:
    """Raise HTTP 413 if the image declares more than MAX_IMAGE_PIXELS pixels.

    Image.open only reads the header, so this runs before any full decode. Bytes that are
    not a readable image are left to the caller's decode step to report.
    """
    try:
        with Image.open(io.BytesIO(content)) as image:
            width, height = image.size
    except Image.DecompressionBombError as exc:
        raise HTTPException(status_code=413, detail=PIXEL_LIMIT_DETAIL) from exc
    except (UnidentifiedImageError, OSError, ValueError):
        return
    if width * height > MAX_IMAGE_PIXELS:
        raise HTTPException(status_code=413, detail=PIXEL_LIMIT_DETAIL)


@router.post("/evidence/upload", status_code=201)
async def upload_evidence(
    file: UploadFile = File(...),
    consent: bool = Form(
        ...,
        description="Explicit per-upload consent to process this evidence.",
    ),
    case_id: Optional[str] = Form(
        None,
        description="Add the evidence to this case (yours). Omit it to start a new case.",
    ),
    user: CurrentUser = Depends(current_user),
    runtime: Runtime = Depends(runtime_dependency),
):
    """Store the evidence encrypted, record it in the custody ledger and analyse it.

    Images are read by OCR; .txt, .docx and .pdf files have their text extracted. The text is
    classified, images are also checked for edits and near-duplicates, and every stage is
    recorded as a custody event. The original bytes are hashed before anything else touches them.
    """
    _require_consent(consent)

    original_name = Path(file.filename or "").name
    extension = Path(original_name).suffix.lower()
    if not original_name or extension not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type. Allowed extensions: {allowed}",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"File exceeds the {MAX_UPLOAD_BYTES}-byte upload limit."
            ),
        )

    # A document must really be what its extension says (images are decoded further down).
    if extension not in IMAGE_EXTENSIONS and not signature_matches(extension, content):
        raise HTTPException(
            status_code=400,
            detail="The file content does not match its extension.",
        )
    return process_evidence(runtime, user, content, extension, original_name, case_id)


class TextEvidence(BaseModel):
    text: str = Field(..., description="Pasted text, e.g. messages copied from a chat.")
    consent: bool = Field(False, description="Explicit consent to process this text.")
    case_id: Optional[str] = Field(None, description="Add to this case (yours); omit for new.")


@router.post("/evidence/text", status_code=201)
def submit_text(
    body: TextEvidence,
    user: CurrentUser = Depends(current_user),
    runtime: Runtime = Depends(runtime_dependency),
):
    """Store pasted text as a .txt evidence item, through the same pipeline as a file upload."""
    _require_consent(body.consent)
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="The text is empty.")
    if len(body.text) > MAX_TEXT_CHARS:
        raise HTTPException(
            status_code=413, detail=f"Text exceeds the {MAX_TEXT_CHARS}-character limit.")
    content = body.text.encode("utf-8")
    return process_evidence(runtime, user, content, ".txt", "pasted-text.txt", body.case_id)


def _require_consent(consent: bool) -> None:
    if consent is not True:
        raise HTTPException(
            status_code=400,
            detail="Explicit consent is required before processing.",
        )


def _read_text(content: bytes, extension: str) -> tuple[Optional[str], str]:
    """(text, ocr_status) before anything is stored. Raises HTTPException for bad images."""
    if extension in DOCUMENT_EXTENSIONS:
        text = extract_document_text(extension, content)
        return text, ("completed" if text.strip() else "no_text")
    if extension not in IMAGE_EXTENSIONS:
        return None, "not_applicable"

    enforce_pixel_limit(content)
    # Step 1: a decoding failure is reported as HTTP 400.
    try:
        with Image.open(io.BytesIO(content)) as image:
            image.verify()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise HTTPException(
            status_code=400,
            detail="The uploaded image could not be decoded.",
        ) from exc

    # Step 2: OCR failures are handled separately from image decoding.
    try:
        text = extract_text_from_image_bytes(content)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="The uploaded image could not be decoded.",
        ) from exc
    except RuntimeError as exc:
        # OCR dependency/configuration problems are server-side.
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return text, ("completed" if text.strip() else "no_text")


def process_evidence(
    runtime: Runtime, user: CurrentUser, content: bytes, extension: str, filename: str,
    case_id: Optional[str] = None,
) -> dict:
    """Run one validated item through the whole pipeline and return the upload response."""
    # Hash the exact uploaded bytes before OCR or any other processing.
    original_sha256 = sha256_bytes(content)
    extracted_text, ocr_status = _read_text(content, extension)

    with runtime.session_factory.begin() as session:
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        if case_id:
            case = pipeline.cases.get_case(check_case_owner(session, case_id, user))
        else:
            case = pipeline.create_case(owner_id=user.id)

        ingested = pipeline.ingest(case.case_id, content, extension)
        evidence_id = ingested.evidence_id

        classification = {"status": "not_applicable"}
        forensics = {"status": "not_applicable"}
        if extracted_text is not None:
            pipeline.record_ocr(case.case_id, evidence_id, extracted_text)
            classification = _classify(pipeline, case.case_id, evidence_id, extracted_text)
        if extension in IMAGE_EXTENSIONS:
            forensics = _analyse(pipeline, case.case_id, evidence_id, content)

        severity = SeverityService(session, pipeline).assess(case.case_id)
        root = pipeline.finish(case.case_id)
        anchor = _anchor(session, pipeline, case.case_id)
        ledger = pipeline.verify(case.case_id)

    return {
        "case_id": case.case_id,
        "evidence_id": evidence_id,
        "filename": filename,
        "size_bytes": len(content),
        "sha256": original_sha256,
        "sha256_copy": ingested.sha256_copy,
        "ocr_status": ocr_status,
        "extracted_text": extracted_text,
        "classification": classification,
        "forensics": forensics,
        "severity": {
            "level": severity["level"],
            "status": severity["status"],
            "provisional": severity["provisional"],
        },
        "ledger": {
            "events": root.event_count,
            "root": root.root.hex(),
            "verified": bool(ledger.ok),
        },
        "anchor": anchor,
        "message": "Evidence stored encrypted and recorded in the custody ledger.",
    }


def _anchor(session, pipeline: EvidencePipeline, case_id: str) -> dict:
    """Anchor the case's roots on the chain; a failure never fails the upload.

    Runs in a SAVEPOINT, so a failure rolls back only the anchoring and the evidence and custody
    events are still committed. The root stays unanchored ("pending") and a later ``anchor_case``
    call picks it up (it is idempotent).
    """
    try:
        gateway = cached_gateway()
    except Exception as exc:  # bad configuration or web3 missing: retried on the next upload
        logger.error("Anchoring gateway unavailable; the root stays pending: %s", exc)
        return {"status": "pending"}
    if gateway is None:
        return {"status": "disabled"}
    try:
        with session.begin_nested():
            outcomes = anchor_case(pipeline.ledger, gateway, case_id)
    except Exception as exc:  # GatewayError, web3/connection errors, anything else
        logger.error("Anchoring failed; the root stays pending: %s", exc)
        return {"status": "pending"}
    if not outcomes:
        return {"status": "pending"}
    last = outcomes[-1]
    return {"status": "anchored", "tx_hash": last.tx_hash, "block_number": last.block_number}


def _classify(pipeline: EvidencePipeline, case_id: str, evidence_id: str, text) -> dict:
    """Classify the OCR text and record the CLASSIFY event; an unavailable model is not fatal."""
    try:
        result = classify_text(text or "")
    except ClassifierUnavailable as exc:
        logger.error("Classification unavailable: %s", exc)
        return {"status": "unavailable"}
    pipeline.record_result(case_id, evidence_id, "CLASSIFY", result)
    return {
        "status": result["status"],
        "label": result["label"],
        "confidence": result["confidence"],
        "low_confidence": result["low_confidence"],
        "language": result["language"],
        "doxxing_detected": bool((result.get("doxxing") or {}).get("detected")),
    }


def _analyse(pipeline: EvidencePipeline, case_id: str, evidence_id: str, content: bytes) -> dict:
    """Run pHash and ELA on the working copy and record the FORENSICS event."""
    working_copy = make_working_copy(content)
    try:
        result = analyse_image(working_copy, pipeline.case_phashes(case_id, exclude=evidence_id))
        if result["ela"] is not None:  # JPEG only; lossless formats have no ELA result
            panel = pipeline.store_object(
                case_id, evidence_id, "ela_panel", ela_panel_png(working_copy))
            result["ela_panel_ref"] = panel.cid
    except ValueError as exc:
        logger.error("Forensic analysis failed: %s", exc)
        return {"status": "failed"}
    pipeline.record_result(case_id, evidence_id, "FORENSICS", result)
    return {
        "status": "ok",
        "phash": result["phash"]["value"],
        "similar_evidence": len(result["similar_evidence"]),
        "ela_available": result["ela"] is not None,
    }
