"""Loading the trained SVM classifier (Section 6) into the backend.

The model file
  fardnama-data/baseline/train_svm.py (dataset v2 and later; the backend uses v6) saves a dict:
      {"pipeline": TF-IDF + LinearSVC, "calibrator": CalibratedClassifierCV, "meta": {...}}
  The label comes from the balanced SVM; the calibrator turns the SVM's scores into
  probabilities. This module reads the file the same way predict_with_confidence() in
  train_svm.py does, so training-time and backend results agree.
  The file is about 34 MB and is not stored in Git (fardnama-data/.gitignore).

Where the file is found
  FARDNAMA_CLASSIFIER_MODEL   path to the .joblib file. Default, for local development:
                              <repo>/fardnama-data/models/svm_v6_no_s1.joblib
  FARDNAMA_CLASSIFIER_SHA256  optional SHA-256 of that file. When set, the file is hashed
                              and REFUSED if it does not match, before it is unpickled.

Why the hash check matters
  A .joblib file is a Python pickle, and loading a pickle can run arbitrary code. Anyone who
  can replace the model file could therefore run code inside the backend (STRIDE: tampering,
  elevation of privilege). Pinning the expected hash in configuration means a replaced file
  is rejected instead of loaded. Set it in every non-development deployment.

Failure behaviour
  Any problem (missing file, wrong hash, unreadable file, wrong format) raises
  ClassifierUnavailable with a message for the server log. The API turns it into a generic
  503 so file paths are not exposed to clients.
"""
from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

import joblib
import numpy as np
import sklearn

from app.services.hashing import sha256_file

logger = logging.getLogger(__name__)

ENV_MODEL_PATH = "FARDNAMA_CLASSIFIER_MODEL"
ENV_MODEL_SHA256 = "FARDNAMA_CLASSIFIER_SHA256"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MODEL_PATH = REPO_ROOT / "fardnama-data" / "models" / "svm_v6_no_s1.joblib"

REQUIRED_META = ("name", "version", "dataset_version", "taxonomy_version", "labels")


class ClassifierUnavailable(RuntimeError):
    """The classifier model cannot be used. The message is for logs, not for clients."""


@dataclass(frozen=True)
class LoadedClassifier:
    """A verified, loaded model plus what is needed to describe it in results."""

    pipeline: object
    calibrator: object
    meta: dict
    path: str
    file_sha256: str
    labels: tuple = field(default=())

    def predict(self, texts: Sequence[str]) -> tuple[list, np.ndarray, list]:
        """Labels from the balanced SVM; probabilities from the calibrator.

        Returns (labels, proba, classes): proba[i][j] is the probability of classes[j] for
        texts[i], and each row adds up to 1. Same rule as predict_with_confidence() in
        fardnama-data/baseline/train_svm.py.
        """
        labels = [str(x) for x in self.pipeline.predict(texts)]
        features = self.pipeline.named_steps["tfidf"].transform(texts)
        proba = self.calibrator.predict_proba(features)
        classes = [str(c) for c in self.calibrator.classes_]
        return labels, proba, classes


def model_path() -> Path:
    """Model location from FARDNAMA_CLASSIFIER_MODEL, or the local development default."""
    configured = os.getenv(ENV_MODEL_PATH)
    return Path(configured) if configured else DEFAULT_MODEL_PATH


def expected_sha256() -> Optional[str]:
    value = (os.getenv(ENV_MODEL_SHA256) or "").strip().lower()
    return value or None


def load_classifier(path: Optional[Path] = None, sha256: Optional[str] = None) -> LoadedClassifier:
    """Verify and load one model file. Not cached; use get_classifier() in application code."""
    path = Path(path) if path is not None else model_path()
    sha256 = sha256.strip().lower() if sha256 else expected_sha256()

    if not path.is_file():
        raise ClassifierUnavailable(
            f"Classifier model not found at {path}. Set {ENV_MODEL_PATH} to the .joblib file.")

    actual = sha256_file(str(path))
    if sha256 is not None and actual != sha256:
        # Checked BEFORE joblib.load: a tampered pickle must never be unpickled.
        raise ClassifierUnavailable(
            f"Classifier model at {path} has SHA-256 {actual}, expected {sha256}. "
            "Refusing to load.")
    if sha256 is None:
        logger.warning("%s is not set; loading %s without a hash check (SHA-256 %s).",
                       ENV_MODEL_SHA256, path, actual)

    try:
        obj = joblib.load(path)
    except Exception as exc:  # any unpickling problem means the file cannot be used
        raise ClassifierUnavailable(
            f"Classifier model at {path} could not be loaded: {exc}") from exc

    if not isinstance(obj, dict) or obj.get("pipeline") is None or obj.get("calibrator") is None:
        raise ClassifierUnavailable(
            f"{path} is not a calibrated SVM model from dataset v2 or later "
            "(expected a dict with 'pipeline' and 'calibrator'). "
            "v1 models give no probabilities, so they cannot fill `confidence`.")
    meta = dict(obj.get("meta") or {})
    missing = [k for k in REQUIRED_META if k not in meta]
    if missing:
        raise ClassifierUnavailable(f"{path} is missing model metadata: {', '.join(missing)}")

    trained_with = meta.get("sklearn_version")
    if trained_with and trained_with != sklearn.__version__:
        logger.warning("Classifier was trained with scikit-learn %s but %s is installed; "
                       "results may differ. Pin scikit-learn==%s.",
                       trained_with, sklearn.__version__, trained_with)

    return LoadedClassifier(
        pipeline=obj["pipeline"],
        calibrator=obj["calibrator"],
        meta=meta,
        path=str(path),
        file_sha256=actual,
        labels=tuple(str(x) for x in meta["labels"]),
    )


_cache_lock = threading.Lock()
_cached: Optional[LoadedClassifier] = None


def get_classifier() -> LoadedClassifier:
    """The application's classifier, loaded once on first use and then reused."""
    global _cached
    if _cached is None:
        with _cache_lock:
            if _cached is None:
                _cached = load_classifier()
                logger.info("Classifier loaded from %s (%s %s).", _cached.path,
                            _cached.meta.get("name"), _cached.meta.get("version"))
    return _cached


def loaded_classifier() -> Optional[LoadedClassifier]:
    """The model if it has been loaded already; never loads it (used by /health)."""
    return _cached


def reset_classifier_cache() -> None:
    """Forget the loaded model (tests, or after replacing the file)."""
    global _cached
    with _cache_lock:
        _cached = None
