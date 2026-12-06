"""Small checks for the SVM baseline on made-up data (fast; no real dataset needed)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "baseline"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from train_svm import (build_pipeline, calibration_report, fit_calibrator,  # noqa: E402
                       group_scores, predict_with_confidence, top_features)

TEXTS = ["tujhe maar dunga", "main tujhe maar dalunga", "ghar aa ke maar dunga",
         "shukriya bhai", "bohat acha video", "mashallah zabardast",
         "tu pagal hai", "bewaqoof insaan", "tu bilkul pagal"]
LABELS = ["Threat"] * 3 + ["Neutral"] * 3 + ["Harassment"] * 3


def test_pipeline_learns_a_tiny_dataset():
    model = build_pipeline(C=1.0, small=True).fit(TEXTS, LABELS)
    assert list(model.predict(["maar dunga tujhe", "shukriya zabardast video"])) == ["Threat", "Neutral"]


def test_top_features_has_one_list_per_class():
    model = build_pipeline(C=1.0, small=True).fit(TEXTS, LABELS)
    feats = top_features(model, n=5)
    assert set(feats) == set(LABELS)
    assert all(len(v) == 5 for v in feats.values())


def test_group_scores_per_language():
    df = pd.DataFrame({"label": ["Threat", "Neutral", "Neutral", "Threat"],
                       "language": ["urdu_script", "english", "english", "urdu_script"]})
    pred = np.array(["Threat", "Neutral", "Threat", "Threat"])
    out = group_scores(df, pred, "language", ["Threat", "Neutral"])
    assert out["urdu_script"]["macro_f1"] == 1.0
    assert out["english"]["rows"] == 2


def tiny_model():
    pipe = build_pipeline(C=1.0, small=True).fit(TEXTS, LABELS)
    return {"pipeline": pipe, "calibrator": fit_calibrator(pipe, TEXTS, LABELS), "meta": {}}


def test_calibrated_model_keeps_svm_labels_and_gives_probabilities():
    model = tiny_model()
    texts = ["maar dunga tujhe", "shukriya zabardast video", "tu pagal"]
    labels, proba, confidence, classes = predict_with_confidence(model, texts)
    assert list(labels) == list(model["pipeline"].predict(texts))   # label still comes from the SVM
    assert set(classes) == set(LABELS)
    assert np.allclose(proba.sum(axis=1), 1.0)
    col = {c: i for i, c in enumerate(classes)}
    assert np.allclose(confidence, [proba[i, col[x]] for i, x in enumerate(labels)])
    assert ((confidence >= 0) & (confidence <= 1)).all()


def test_v1_pipeline_still_works_without_probabilities():
    pipe = build_pipeline(C=1.0, small=True).fit(TEXTS, LABELS)
    labels, proba, confidence, _ = predict_with_confidence(pipe, ["shukriya bhai"])
    assert list(labels) == ["Neutral"] and proba is None and confidence is None


def test_calibration_report_on_known_probabilities():
    classes = ["Neutral", "Threat"]
    y = ["Neutral", "Threat"]
    perfect = calibration_report(y, y, np.array([[1.0, 0.0], [0.0, 1.0]]), classes, threshold=0.5)
    assert perfect["brier"] == 0 and perfect["ece"] == 0 and perfect["low_confidence"]["rows"] == 0
    unsure = calibration_report(y, ["Neutral", "Neutral"], np.array([[0.6, 0.4], [0.6, 0.4]]),
                                classes, threshold=0.65)
    assert unsure["low_confidence"]["rows"] == 2
    assert unsure["low_confidence"]["accuracy_below"] == 0.5
