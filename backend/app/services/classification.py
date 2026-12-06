"""Classification step of the evidence pipeline (Sections 6 and 7).

classify_text(text) -> dict in the shape agreed in docs/interfaces.md, section 1. The upload
pipeline (Section 1) calls it with the OCR text of one evidence item; POST /api/classify
(app/api/classify.py) calls it for direct use and testing.

What goes into the result
  label, confidence, scores  SVM label; calibrated probabilities (classifier_model.py)
  low_confidence             confidence below the model's threshold (meta, default 0.5), or
                             FARDNAMA_LOW_CONFIDENCE if set. The UI should ask for human review.
  doxxing                    pattern-based detector (doxxing.py). Kinds of identifier only,
                             never the values, and kept separate from the model's label because
                             there is no labelled Doxxing data (FYP-1).
  language                   best-effort guess (language.py)
  input_sha256               SHA-256 of the exact text received, so the result links to the
                             OCR output it came from
  model                      which model file produced the result

Same cleaning as training
  The model was trained on text cleaned by fardnama-data/harmonize/common.normalize_text():
  NFKC, URLs -> <URL>, @mentions -> <USER>, whitespace collapsed, case kept. The same cleaning
  is applied here before the model sees the text, otherwise the features would not match.
  The Doxxing detector runs on the RAW text, because cleaning would turn an e-mail address
  into "<USER>" and hide it.

Boundaries
  Stores nothing and writes no custody event: the pipeline stores the result and appends a
  CLASSIFY custody event with custody_output_hash(result). Raises ClassifierUnavailable when
  the model cannot be used; empty text is answered without loading the model.
  The result is an indicator for a human reviewer, never a finding.
"""
from __future__ import annotations

import os
import re
import unicodedata
from datetime import datetime, timezone
from typing import Mapping, Optional

from app.services.classifier_model import LoadedClassifier, get_classifier
from app.services.custody_payload import output_hash
from app.services.doxxing import detect_doxxing
from app.services.hashing import sha256_bytes
from app.services.language import guess_language

SCHEMA_VERSION = "1.0"

# Stage name for the custody event this result belongs to; already accepted by
# app/models/ledger.py's _ALLOWED_STAGES.
CUSTODY_STAGE = "CLASSIFY"

DISCLAIMER = "Automated indicator for a human reviewer; not a finding."

ENV_LOW_CONFIDENCE = "FARDNAMA_LOW_CONFIDENCE"
DEFAULT_LOW_CONFIDENCE = 0.5

# Same patterns as fardnama-data/harmonize/common.py.
_URL = re.compile(r"(https?://\S+|www\.\S+)", re.IGNORECASE)
_MENTION = re.compile(r"@\w+")
_SPACE = re.compile(r"\s+")


def normalize_text(text: Optional[str]) -> str:
    """Training-time cleaning: NFKC, URL/@mention placeholders, collapse whitespace."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = _URL.sub("<URL>", text)
    text = _MENTION.sub("<USER>", text)
    return _SPACE.sub(" ", text).strip()


def _utc_now_iso() -> str:
    """Current time as ISO 8601 in UTC with a Z suffix, to the second."""
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def low_confidence_threshold(meta: Optional[Mapping] = None) -> float:
    """FARDNAMA_LOW_CONFIDENCE if set, else the model's own threshold, else 0.5."""
    configured = os.getenv(ENV_LOW_CONFIDENCE)
    if configured:
        value = float(configured)
    else:
        value = float((meta or {}).get("low_confidence_threshold", DEFAULT_LOW_CONFIDENCE))
    if not 0 < value < 1:
        raise ValueError(f"low-confidence threshold must be between 0 and 1, got {value}")
    return value


def _model_info(clf: LoadedClassifier) -> dict:
    meta = clf.meta
    return {
        "name": meta["name"],
        "version": meta["version"],
        "dataset_version": meta["dataset_version"],
        "taxonomy_version": meta["taxonomy_version"],
        "file_sha256": clf.file_sha256,
    }


def classify_text(text: Optional[str], *, classifier: Optional[LoadedClassifier] = None) -> dict:
    """Classify the OCR text of one evidence item. See the module docstring for the fields.

    `classifier` is for tests; application code leaves it out and the cached model is used.
    """
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise TypeError("classify_text expects a string")

    cleaned = normalize_text(text)
    result = {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "label": None,
        "confidence": None,
        "scores": None,
        "low_confidence": False,
        "doxxing": detect_doxxing(text),
        "language": guess_language(cleaned),
        "input_sha256": sha256_bytes(text.encode("utf-8")),
        "model": None,
        "created_at": _utc_now_iso(),
        "disclaimer": DISCLAIMER,
    }
    if not cleaned:
        # OCR produced no usable text: nothing for the model to read (interfaces.md, status).
        result["status"] = "skipped_empty_text"
        return result

    clf = classifier or get_classifier()
    labels, proba, classes = clf.predict([cleaned])
    label = labels[0]
    probability = dict(zip(classes, (float(p) for p in proba[0])))
    # Scores in taxonomy order (meta["labels"]), then anything the model knows beyond that.
    order = [c for c in clf.labels if c in probability]
    order += [c for c in classes if c not in order]
    scores = {c: round(probability[c], 4) for c in order}
    confidence = scores[label]

    result.update({
        "label": label,
        "confidence": confidence,
        "scores": scores,
        "low_confidence": confidence < low_confidence_threshold(clf.meta),
        "model": _model_info(clf),
    })
    return result


def custody_output_hash(result: Mapping) -> bytes:
    """32-byte output_hash for the CLASSIFY custody event (docs/interfaces.md, section 0.4)."""
    return output_hash(result)
