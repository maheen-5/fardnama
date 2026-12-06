"""Tests for classify_text() (app/services/classification.py), the pipeline-facing step.

Uses the tiny model from conftest.py, so these check the result contract in
docs/interfaces.md section 1, not the real model's accuracy.
"""
import math

import pytest

from app.models.ledger import compute_entry_hash
from app.services import classification
from app.services.classification import (
    CUSTODY_STAGE, DISCLAIMER, SCHEMA_VERSION, classify_text, custody_output_hash,
    normalize_text,
)
from app.services.classifier_model import ClassifierUnavailable, load_classifier
from app.services.custody_payload import canonical_json, output_hash
from app.services.hashing import sha256_bytes

CONTRACT_KEYS = {
    "schema_version", "status", "label", "confidence", "scores", "low_confidence",
    "doxxing", "language", "input_sha256", "model", "created_at", "disclaimer",
}


@pytest.fixture(scope="module")
def clf(tiny_model_path):
    return load_classifier(tiny_model_path)


def test_result_has_every_contract_field(clf):
    r = classify_text("tujhe maar dunga", classifier=clf)
    assert set(r) == CONTRACT_KEYS
    assert r["schema_version"] == SCHEMA_VERSION and r["status"] == "ok"
    assert r["disclaimer"] == DISCLAIMER
    assert r["created_at"].endswith("Z")


def test_label_confidence_and_scores_agree(clf):
    r = classify_text("tu bilkul pagal hai", classifier=clf)
    assert r["label"] in clf.labels
    assert list(r["scores"]) == list(clf.labels)          # taxonomy order
    assert math.isclose(sum(r["scores"].values()), 1.0, abs_tol=1e-3)
    assert r["confidence"] == r["scores"][r["label"]]
    assert 0 <= r["confidence"] <= 1


def test_label_is_the_svm_decision(clf):
    for text in ["tujhe maar dunga", "shukriya bhai", "go back to your country"]:
        r = classify_text(text, classifier=clf)
        assert r["label"] == str(clf.pipeline.predict([normalize_text(text)])[0])


def test_model_block_traces_the_file(clf):
    m = classify_text("bohat acha video", classifier=clf)["model"]
    assert m == {"name": "svm-tfidf", "version": "v2", "dataset_version": "v2",
                 "taxonomy_version": 2, "file_sha256": clf.file_sha256}


def test_input_hash_is_of_the_exact_text_received(clf):
    text = "  shukriya   bhai  "
    r = classify_text(text, classifier=clf)
    assert r["input_sha256"] == sha256_bytes(text.encode("utf-8"))


@pytest.mark.parametrize("text", [None, "", "   \n\t "])
def test_empty_text_is_skipped_without_loading_the_model(text, monkeypatch):
    def no_model():
        raise AssertionError("the model must not be loaded for empty text")
    monkeypatch.setattr(classification, "get_classifier", no_model)
    r = classify_text(text)
    assert r["status"] == "skipped_empty_text"
    assert r["label"] is None and r["confidence"] is None and r["scores"] is None
    assert r["low_confidence"] is False and r["model"] is None
    assert r["doxxing"] == {"detected": False, "match_types": []}


def test_doxxing_reports_kinds_only_never_the_values(clf):
    phone, email = "0300-1234567", "ali.khan@gmail.com"
    r = classify_text(f"iska number {phone} hai aur email {email}", classifier=clf)
    assert r["doxxing"]["detected"] is True
    assert set(r["doxxing"]["match_types"]) == {"phone_number", "email"}
    payload = canonical_json(r).decode("utf-8")
    assert phone not in payload and email not in payload and "1234567" not in payload


def test_doxxing_runs_on_raw_text_not_cleaned_text(clf):
    # Cleaning turns "@gmail" into "<USER>"; the detector must still see the address.
    r = classify_text("mail karo ali@gmail.com", classifier=clf)
    assert "email" in r["doxxing"]["match_types"]


def test_language_is_reported(clf):
    assert classify_text("tum kya kar rahe ho", classifier=clf)["language"] == "roman_urdu"
    assert classify_text("تم کیا کر رہے ہو", classifier=clf)["language"] == "urdu_script"


def test_low_confidence_follows_the_threshold(clf, monkeypatch):
    text = "kal milte hain"
    confidence = classify_text(text, classifier=clf)["confidence"]
    monkeypatch.setenv("FARDNAMA_LOW_CONFIDENCE", str(min(confidence + 0.01, 0.99)))
    assert classify_text(text, classifier=clf)["low_confidence"] is True
    monkeypatch.setenv("FARDNAMA_LOW_CONFIDENCE", str(max(confidence - 0.01, 0.01)))
    assert classify_text(text, classifier=clf)["low_confidence"] is False


def test_bad_threshold_is_rejected(clf, monkeypatch):
    monkeypatch.setenv("FARDNAMA_LOW_CONFIDENCE", "1.5")
    with pytest.raises(ValueError):
        classify_text("shukriya bhai", classifier=clf)


def test_normalize_text_matches_training_cleaning():
    # Same cases as fardnama-data/tests/test_taxonomy.py::test_normalize_text
    assert normalize_text("  Aray   yaar\n bro ") == "Aray yaar bro"
    assert normalize_text("dekho https://x.com/a @ali") == "dekho <URL> <USER>"
    assert normalize_text(None) == ""
    assert normalize_text("Ｆｕｌｌ") == "Full"


def test_non_string_input_is_rejected(clf):
    with pytest.raises(TypeError):
        classify_text(b"bytes are not text", classifier=clf)


def test_unavailable_model_raises(monkeypatch):
    def broken():
        raise ClassifierUnavailable("no model")
    monkeypatch.setattr(classification, "get_classifier", broken)
    with pytest.raises(ClassifierUnavailable):
        classify_text("tujhe maar dunga")


def test_custody_hash_fits_the_ledger(clf):
    r = classify_text("tujhe maar dunga", classifier=clf)
    digest = custody_output_hash(r)
    assert digest == output_hash(r) and len(digest) == 32
    entry = compute_entry_hash(bytes(32), CUSTODY_STAGE, digest, 1_795_000_000_000)
    assert len(entry) == 32


def test_same_input_same_result_apart_from_time(clf):
    a = classify_text("tu pagal hai", classifier=clf)
    b = classify_text("tu pagal hai", classifier=clf)
    a["created_at"] = b["created_at"] = "fixed"
    assert canonical_json(a) == canonical_json(b)
