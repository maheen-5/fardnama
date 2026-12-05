"""Tests for loading and verifying the classifier model file (app/services/classifier_model.py)."""
import joblib
import pytest

from app.services import classifier_model
from app.services.classifier_model import (
    ClassifierUnavailable, get_classifier, load_classifier, reset_classifier_cache,
)
from app.services.hashing import sha256_file
from conftest import build_tiny_model


def test_loads_a_v2_model_and_records_its_hash(tiny_model_path):
    clf = load_classifier(tiny_model_path)
    assert clf.labels == ("Threat", "Hate_speech", "Harassment", "Neutral")
    assert clf.file_sha256 == sha256_file(str(tiny_model_path))
    labels, proba, classes = clf.predict(["tujhe maar dunga"])
    assert len(labels) == 1 and proba.shape == (1, len(classes))
    assert abs(proba.sum() - 1) < 1e-9


def test_label_comes_from_the_svm_not_the_probabilities(tiny_model_path):
    clf = load_classifier(tiny_model_path)
    texts = ["tujhe maar dunga", "shukriya bhai", "tu pagal hai", "go back to your country"]
    labels, _, _ = clf.predict(texts)
    assert labels == [str(x) for x in clf.pipeline.predict(texts)]


def test_matching_hash_is_accepted(tiny_model_path):
    clf = load_classifier(tiny_model_path, sha256=sha256_file(str(tiny_model_path)).upper())
    assert clf.meta["version"] == "v2"


def test_wrong_hash_is_refused_before_unpickling(tiny_model_path, monkeypatch):
    def must_not_run(*args, **kwargs):
        raise AssertionError("joblib.load must not run when the hash does not match")
    monkeypatch.setattr(classifier_model.joblib, "load", must_not_run)
    with pytest.raises(ClassifierUnavailable, match="Refusing to load"):
        load_classifier(tiny_model_path, sha256="0" * 64)


def test_missing_file(tmp_path):
    with pytest.raises(ClassifierUnavailable, match="not found"):
        load_classifier(tmp_path / "nope.joblib")


def test_unreadable_file(tmp_path):
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"this is not a pickle")
    with pytest.raises(ClassifierUnavailable, match="could not be loaded"):
        load_classifier(bad)


def test_v1_model_without_calibrator_is_refused(tmp_path):
    v1_like = tmp_path / "v1.joblib"
    joblib.dump(build_tiny_model()["pipeline"], v1_like)   # v1 files are a bare Pipeline
    with pytest.raises(ClassifierUnavailable, match="not a calibrated SVM model"):
        load_classifier(v1_like)


def test_missing_metadata_is_refused(tmp_path):
    model = build_tiny_model()
    del model["meta"]["labels"]
    path = tmp_path / "nometa.joblib"
    joblib.dump(model, path)
    with pytest.raises(ClassifierUnavailable, match="metadata"):
        load_classifier(path)


def test_get_classifier_reads_env_and_caches(use_tiny_model):
    first = get_classifier()
    assert first.path == str(use_tiny_model)
    assert get_classifier() is first          # loaded once, then reused
    reset_classifier_cache()
    assert get_classifier() is not first


def test_get_classifier_honours_the_pinned_hash(use_tiny_model, monkeypatch):
    monkeypatch.setenv("FARDNAMA_CLASSIFIER_SHA256", "f" * 64)
    reset_classifier_cache()
    with pytest.raises(ClassifierUnavailable):
        get_classifier()
