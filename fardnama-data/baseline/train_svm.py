"""SVM + TF-IDF baseline classifier for FardNama (FYP-1 Mid baseline).

What it does
  1. Reads data/processed/v1/{train,val,test}.csv (+ hard_negatives.csv).
  2. Turns text into TF-IDF features: word 1-2 grams + character 2-5 grams
     (character n-grams help with Roman Urdu spelling variation: kutta / kutya / kuttay).
  3. Trains a linear SVM. Default: class_weight="balanced". --class-weight sqrt switches to a
     square-root-dampened version (see sqrt_balanced_weights): plain "balanced" gives
     Hate_speech rows ~40x the weight of a Neutral row on this data, which is steep enough that
     casual profanity gets flagged as Harassment/Hate_speech most of the time (the hard-negative
     false-alarm rate); the square root keeps the rare-class boost but cuts that multiple
     roughly in half. Documented experiment: results/svm_v6-sqrtcw_no_s1.md vs
     results/svm_v6_no_s1.md (test macro-F1 0.7254 -> 0.7095; hard-negative false-alarm rate
     65.1% -> 41.1% with threshold tuning). --class-weight sqrt costs some accuracy, especially
     on the already data-starved Urdu-script Hate_speech class, so "balanced" stays the default.
  4. Picks the SVM setting C on the validation set (best val macro-F1). --class-weight sqrt also
     splits hard_negatives.csv in half (hard_neg_val/hard_neg_test): hard_neg_val is checked at
     every C too, and the candidate with the best val macro-F1 among those whose hard_neg_val
     false-alarm rate stays under 20% wins; if none clears that bar, the C that maximises
     val_macro_f1 - 0.25*hard_neg_val_fpr is used instead. hard_neg_test is never touched until
     the final report. Default mode ignores hard_negatives.csv while choosing C and scores the
     full set at the end, as before.
  5. (v2) When taxonomy.yaml has baseline.calibration, fits a probability calibrator on the
     VALIDATION set on top of the final SVM (the SVM itself is not changed). LinearSVC alone gives
     scores, not probabilities. The label still comes from the balanced SVM, as in v1; the
     calibrator only supplies `scores` and `confidence` (docs/interfaces.md, section 1).
     Why not take the label from the calibrated probabilities: they follow the real class
     frequencies (82% Neutral), so their top class drifts to Neutral and Threat recall drops.
  6. Evaluates ONCE on the test set: per-class precision/recall/F1, macro-F1, confusion matrix,
     per language, per source, the false-alarm rate on the held-out hard-negative set and, for a
     calibrated model, calibration quality (Brier score, ECE, low-confidence share).
  6b. --class-weight sqrt only: per-class decision thresholds are tuned on val on top of the
      calibrated probabilities (a class's prediction falls back to Neutral when its probability
      is below that class's threshold), reported as raw-argmax vs threshold-tuned metrics on
      val and on hard_neg_test. Not used for the headline numbers above.
  7. (v2) If an earlier model exists (default models/svm_v1_<config>.joblib), evaluates it on the
     SAME test and hard-negative rows, so the before/after numbers are a fair comparison.
  8. Saves the model and a Markdown + JSON report.

Saved model file
  v1: a scikit-learn Pipeline (tfidf -> LinearSVC).
  v2: a dict {"pipeline": that Pipeline, "calibrator": CalibratedClassifierCV or None, "meta": {...}}.
      Use predict_with_confidence() (below) to get labels, probabilities and confidence, so the
      backend and this script read the model the same way.

It runs two configurations by default (the taxonomy asks for both):
  all    - every source
  no_s1  - without s1_roman_urdu_abuse (suspected synthetic)

Usage (from the project root):
  python baseline/train_svm.py                 # both configurations
  python baseline/train_svm.py --configs all   # only one
  python baseline/train_svm.py --compare v2    # earlier model to compare against
                                               # (default: the version before this one)
  python baseline/train_svm.py --tag sqrtcw    # writes svm_v<N>-sqrtcw_<config>.* instead of
                                               # svm_v<N>_<config>.*, so an experiment does not
                                               # overwrite the plain run's files
  python baseline/train_svm.py --class-weight sqrt --configs no_s1 --tag sqrtcw
                                               # the dampened-weight / hard-neg-split / threshold
                                               # -tuning experiment described at step 3 above
Outputs:
  models/svm_v1_<config>.joblib
  results/svm_v1_<config>.md   and   results/svm_v1_<config>.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import joblib
import sklearn
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
try:  # scikit-learn >= 1.6
    from sklearn.frozen import FrozenEstimator
except ImportError:  # older scikit-learn: cv="prefit" does the same job
    FrozenEstimator = None
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import KFold
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harmonize"))
from common import load_taxonomy  # noqa: E402

CONFIGS = {
    "all": [],
    "no_s1": ["s1_roman_urdu_abuse"],
}
C_GRID = [0.005, 0.01, 0.03, 0.05, 0.1, 0.3, 1.0]
THRESHOLD_GRID = [round(0.05 * i, 2) for i in range(1, 20)]  # 0.05 .. 0.95


def read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def build_pipeline(C: float = 1.0, small: bool = False, class_weight="balanced") -> Pipeline:
    """small=True drops the min_df limits so the unit tests can run on a few rows."""
    min_word, min_char = (1, 1) if small else (2, 3)
    features = FeatureUnion([
        ("word", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=min_word,
                                 sublinear_tf=True, max_features=200_000)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=min_char,
                                 sublinear_tf=True, max_features=300_000)),
    ])
    return Pipeline([
        ("tfidf", features),
        ("svm", LinearSVC(C=C, class_weight=class_weight, max_iter=5000)),
    ])


def sqrt_balanced_weights(labels: pd.Series, normalize_to: str = "Neutral") -> dict[str, float]:
    """class_weight="balanced" gives weight N/(K*N_c) per class, which is extremely steep once a
    class like Hate_speech is this rare (on v6/no_s1 train it comes out near 40x a Neutral row).
    Taking the square root compresses that gap while still favouring the rare classes, then the
    whole set is rescaled so `normalize_to` (Neutral) sits at exactly 1.0, matching how a plain
    unweighted SVM would treat the majority class."""
    counts = labels.value_counts()
    n, k = len(labels), len(counts)
    raw = {c: float((n / (k * cnt)) ** 0.5) for c, cnt in counts.items()}
    base = raw[normalize_to]
    return {c: w / base for c, w in raw.items()}


def split_hard_negatives(hn: pd.DataFrame, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    """50/50 split of the hard-negative (casual profanity) set: hard_neg_val is checked at every C
    below so the false-alarm rate is part of model selection, and hard_neg_test is held out
    untouched until the final report, so that number stays a fair held-out test. Stratified by
    language where more than one is present (today they are all roman_urdu, from s5's
    Profane/Untargeted rows)."""
    rng = np.random.RandomState(seed)
    val_parts, test_parts = [], []
    for _, g in hn.groupby("language"):
        order = rng.permutation(len(g))
        half = len(order) // 2
        val_parts.append(g.iloc[order[:half]])
        test_parts.append(g.iloc[order[half:]])
    val = pd.concat(val_parts).reset_index(drop=True)
    test = pd.concat(test_parts).reset_index(drop=True)
    return val, test


def tune_thresholds(y_true, proba: np.ndarray, classes: list[str], default: str = "Neutral") -> dict[str, float]:
    """For each non-default class, the probability threshold (from THRESHOLD_GRID) that maximises
    that class's own F1 on this set, under the rule: predict argmax over `classes`; if the argmax
    class is c and its probability is below threshold[c], fall back to `default` instead. Classes
    are evaluated independently because thresholding only ever turns a `c` prediction into
    `default`, never into another class, so one class's choice cannot change another's F1."""
    y_true = np.asarray(y_true)
    argmax_idx = proba.argmax(axis=1)
    top_class = np.array([classes[i] for i in argmax_idx])
    top_proba = proba[np.arange(len(proba)), argmax_idx]
    thresholds = {default: 0.0}
    for c in classes:
        if c == default:
            continue
        mask_c = top_class == c
        best_t, best_f1 = 0.0, -1.0
        for t in THRESHOLD_GRID:
            pred = np.where(mask_c & (top_proba < t), default, top_class)
            f1 = f1_score(y_true, pred, labels=[c], average="macro", zero_division=0)
            if f1 > best_f1:
                best_f1, best_t = f1, t
        thresholds[c] = float(best_t)
    return thresholds


def apply_thresholds(proba: np.ndarray, classes: list[str], thresholds: dict[str, float],
                     default: str = "Neutral") -> np.ndarray:
    """Labels from `proba`/`classes` under the same fall-back-to-`default` rule used to tune them."""
    argmax_idx = proba.argmax(axis=1)
    top_class = np.array([classes[i] for i in argmax_idx])
    top_proba = proba[np.arange(len(proba)), argmax_idx]
    below = np.array([top_proba[i] < thresholds.get(top_class[i], 0.0) for i in range(len(top_class))])
    return np.where(below, default, top_class)


def fit_calibrator(model: Pipeline, texts, labels, method: str = "sigmoid") -> CalibratedClassifierCV:
    """Fit a probability calibrator on top of an already-trained pipeline, using held-out rows
    (the validation set). The SVM is frozen: its weights and its labels do not change."""
    svm = model.named_steps["svm"]
    features = model.named_steps["tfidf"].transform(texts)
    if FrozenEstimator is not None:
        # The SVM is frozen, so the folds only decide in which order its scores are collected; the
        # result is the same for any cv. A plain 2-fold KFold avoids the stratified-split error when a
        # class has fewer than 5 rows (Threat has 9 validation rows; the unit tests have 3).
        cal = CalibratedClassifierCV(FrozenEstimator(svm), method=method, cv=KFold(n_splits=2))
    else:
        cal = CalibratedClassifierCV(svm, method=method, cv="prefit")
    return cal.fit(features, labels)


def predict_with_confidence(model, texts) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None, list]:
    """Labels from the balanced SVM; probabilities from the calibrator (v2) if there is one.

    Returns (labels, proba, confidence, classes). proba[i] are the probabilities of `classes`
    for text i (they add up to 1); confidence[i] is the probability of the predicted label.
    For a v1 model (plain Pipeline) proba and confidence are None."""
    if isinstance(model, dict):
        pipe, cal = model["pipeline"], model.get("calibrator")
    else:
        pipe, cal = model, None
    labels = pipe.predict(texts)
    if cal is None:
        return labels, None, None, list(pipe.classes_)
    proba = cal.predict_proba(pipe.named_steps["tfidf"].transform(texts))
    classes = list(cal.classes_)
    col = {c: i for i, c in enumerate(classes)}
    confidence = proba[np.arange(len(labels)), [col[x] for x in labels]]
    return labels, proba, confidence, classes


def group_scores(df: pd.DataFrame, pred: np.ndarray, by: str, labels: list[str]) -> dict:
    out = {}
    for key, idx in df.groupby(by).groups.items():
        y, p = df.loc[idx, "label"], pred[df.index.get_indexer(idx)]
        present = [l for l in labels if l in set(y)]
        out[str(key)] = {
            "rows": int(len(idx)),
            "macro_f1": round(float(f1_score(y, p, labels=present, average="macro", zero_division=0)), 4),
            "per_class": classification_report(y, p, labels=present, output_dict=True, zero_division=0),
        }
    return out


def top_features(model: Pipeline, n: int = 15) -> dict:
    names = model.named_steps["tfidf"].get_feature_names_out()
    svm = model.named_steps["svm"]
    coef = svm.coef_
    if coef.shape[0] == 1:  # binary case: one row of weights
        coef = np.vstack([-coef[0], coef[0]])
    return {str(c): [names[i] for i in np.argsort(coef[k])[::-1][:n]] for k, c in enumerate(svm.classes_)}


def calibration_report(y_true, pred, proba: np.ndarray, classes, threshold: float, n_bins: int = 10) -> dict:
    """How trustworthy the probabilities are.

    brier            mean squared error between the probability vector and the true one-hot label
                     (0 is perfect; lower is better)
    ece              expected calibration error of the predicted label: in each confidence bin, the
                     gap between average confidence and accuracy, weighted by bin size (0 is perfect)
    low_confidence   share of rows whose confidence is below `threshold`, and the accuracy
                     above and below it: the low_confidence flag is useful only if the rows it
                     flags are wrong more often."""
    y_true, pred, classes = np.asarray(y_true), np.asarray(pred), np.asarray(classes)
    onehot = (y_true[:, None] == classes[None, :]).astype(float)
    col = {c: i for i, c in enumerate(classes)}
    conf = proba[np.arange(len(pred)), [col[x] for x in pred]]
    correct = pred == y_true
    edges = np.linspace(0, 1, n_bins + 1)
    bins = np.clip(np.digitize(conf, edges[1:-1]), 0, n_bins - 1)
    ece = sum(abs(conf[bins == b].mean() - correct[bins == b].mean()) * np.mean(bins == b)
              for b in range(n_bins) if np.any(bins == b))
    low = conf < threshold

    def acc(mask):
        return round(float(correct[mask].mean()), 4) if mask.any() else None

    return {
        "brier": round(float(np.mean(np.sum((proba - onehot) ** 2, axis=1))), 4),
        "ece": round(float(ece), 4),
        "mean_confidence": round(float(conf.mean()), 4),
        "low_confidence": {
            "threshold": threshold,
            "rows": int(low.sum()),
            "share": round(float(low.mean()), 4),
            "accuracy_below": acc(low),
            "accuracy_at_or_above": acc(~low),
        },
    }


def false_alarms(model, hn: pd.DataFrame) -> dict:
    """Casual profanity that should stay Neutral: anything else is a false alarm."""
    hp = predict_with_confidence(model, hn["text"])[0]
    flagged = pd.Series(hp).value_counts().to_dict()
    return {
        "rows": int(len(hn)),
        "predicted": {str(k): int(v) for k, v in flagged.items()},
        "false_alarm_rate": round(float(np.mean(hp != "Neutral")), 4),
    }


def run_config(name: str, exclude: list[str], data_dir: Path, version: str, compare: str | None = None,
              dataset_version: str | None = None, class_weight_mode: str = "balanced") -> dict:
    tax = load_taxonomy()
    calibration = tax["baseline"].get("calibration")
    threshold = float(tax["baseline"].get("low_confidence_threshold", 0.5))
    order = [str(l["id"]) for l in tax["labels"]]
    dataset_version = dataset_version or version

    def load(split):
        df = read(data_dir / f"{split}.csv")
        return df[~df["source"].isin(exclude)].reset_index(drop=True)

    train, val, test = load("train"), load("val"), load("test")
    labels = [l for l in order if l in set(train["label"])]
    print(f"\n=== config '{name}': train {len(train):,} / val {len(val):,} / test {len(test):,} ===")
    print("labels:", labels)

    if class_weight_mode == "sqrt":
        weights = sqrt_balanced_weights(train["label"])
        print("  class weights (sqrt-dampened balanced, Neutral=1.0):", {c: round(w, 3) for c, w in weights.items()})
    else:
        weights = "balanced"

    hn_path = data_dir / "hard_negatives.csv"
    hn_val = hn_test = hn_full = None
    if hn_path.exists():
        if class_weight_mode == "sqrt":
            hn_val, hn_test = split_hard_negatives(read(hn_path))
            print(f"  hard negatives split: {len(hn_val)} hard_neg_val / {len(hn_test)} hard_neg_test")
        else:
            hn_full = read(hn_path)
    hn_report = hn_full if hn_full is not None else hn_test

    # 1) choose C on the validation set (--class-weight sqrt also checks hard_neg_val's false-alarm rate)
    tuning = []
    for C in C_GRID:
        t0 = time.time()
        m = build_pipeline(C, class_weight=weights).fit(train["text"], train["label"])
        f1 = f1_score(val["label"], m.predict(val["text"]), labels=labels, average="macro", zero_division=0)
        row = {"C": C, "val_macro_f1": round(float(f1), 4), "seconds": round(time.time() - t0, 1)}
        extra = ""
        if hn_val is not None:
            hn_fpr = float(np.mean(m.predict(hn_val["text"]) != "Neutral"))
            row["hard_neg_val_fpr"] = round(hn_fpr, 4)
            row["combined_score"] = round(float(f1) - 0.25 * hn_fpr, 4)
            extra = f"  hard_neg_val FPR={hn_fpr:.3f}"
        tuning.append(row)
        print(f"  C={C:<6} val macro-F1={f1:.4f}{extra}  ({row['seconds']}s)")

    if hn_val is not None:
        qualifying = [r for r in tuning if r["hard_neg_val_fpr"] < 0.20]
        if qualifying:
            best_C = max(qualifying, key=lambda r: r["val_macro_f1"])["C"]
            selection_rule = "best val_macro_f1 among C with hard_neg_val FPR < 20%"
        else:
            best_C = max(tuning, key=lambda r: r["combined_score"])["C"]
            selection_rule = "no C kept hard_neg_val FPR under 20%; used max(val_macro_f1 - 0.25*FPR)"
        print(f"  best C = {best_C}  [{selection_rule}]")
    else:
        best_C = max(tuning, key=lambda r: r["val_macro_f1"])["C"]
        selection_rule = "best val_macro_f1"
        print(f"  best C = {best_C}")

    # 2) final model on train with the best C, then (v2) a calibrator fitted on val; evaluated once on test
    pipe = build_pipeline(best_C, class_weight=weights).fit(train["text"], train["label"])
    calibrator = None
    if calibration:
        calibrator = fit_calibrator(pipe, val["text"], val["label"], calibration.get("method", "sigmoid"))
        print(f"  calibrator fitted on val ({calibration})")
    model = {
        "pipeline": pipe,
        "calibrator": calibrator,
        "meta": {"name": "svm-tfidf", "version": version, "dataset_version": dataset_version,
                 "taxonomy_version": tax["version"], "config": name, "labels": labels,
                 "class_weights": weights, "low_confidence_threshold": threshold,
                 "sklearn_version": sklearn.__version__},
    }
    pred, proba, _, classes = predict_with_confidence(model, test["text"])
    result = {
        "config": name,
        "dataset": dataset_version,
        "excluded_sources": exclude,
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "labels": labels,
        "class_weights": weights,
        "tuning": tuning,
        "c_selection_rule": selection_rule,
        "best_C": best_C,
        "calibration": calibration,
        "sklearn_version": sklearn.__version__,
        "test_macro_f1": round(float(f1_score(test["label"], pred, labels=labels, average="macro", zero_division=0)), 4),
        "test_report": classification_report(test["label"], pred, labels=labels, output_dict=True, zero_division=0),
        "confusion_matrix": {"labels": labels, "matrix": confusion_matrix(test["label"], pred, labels=labels).tolist()},
        "by_language": group_scores(test, pred, "language", labels),
        "by_source": group_scores(test, pred, "source", labels),
        "top_features": top_features(pipe),
    }

    if proba is not None:
        result["calibration_quality"] = calibration_report(test["label"], pred, proba, classes, threshold)

    # 3) hard negatives: the full set by default; with --class-weight sqrt, hard_neg_test only
    #    (hard_neg_val was spent on C selection above, so it is no longer a fair held-out measure)
    if hn_report is not None:
        result["hard_negatives"] = false_alarms(model, hn_report)
        if hn_full is None:
            result["hard_negatives"]["note"] = ("held-out half of hard_negatives.csv; the other half "
                                                "(hard_neg_val) was used above to help pick C")

    # 3b) --class-weight sqrt only: per-class decision thresholds, tuned on val, to further
    #     suppress false positives
    if calibrator is not None and hn_val is not None:
        val_labels, val_proba, _, _ = predict_with_confidence(model, val["text"])
        thresholds = tune_thresholds(val["label"], val_proba, classes)
        val_tuned = apply_thresholds(val_proba, classes, thresholds)
        hn_test_raw, hn_test_proba, _, _ = predict_with_confidence(model, hn_test["text"])
        hn_test_tuned = apply_thresholds(hn_test_proba, classes, thresholds)
        result["threshold_tuning"] = {
            "thresholds": thresholds,
            "val": {
                "raw_macro_f1": round(float(f1_score(val["label"], val_labels, labels=labels,
                                                     average="macro", zero_division=0)), 4),
                "tuned_macro_f1": round(float(f1_score(val["label"], val_tuned, labels=labels,
                                                       average="macro", zero_division=0)), 4),
                "raw_report": classification_report(val["label"], val_labels, labels=labels,
                                                    output_dict=True, zero_division=0),
                "tuned_report": classification_report(val["label"], val_tuned, labels=labels,
                                                      output_dict=True, zero_division=0),
            },
            "hard_neg_test": {
                "rows": int(len(hn_test)),
                "raw_false_alarm_rate": round(float(np.mean(hn_test_raw != "Neutral")), 4),
                "tuned_false_alarm_rate": round(float(np.mean(hn_test_tuned != "Neutral")), 4),
            },
        }

    # 4) the earlier model on the SAME test and hard-negative rows (fair before/after comparison)
    prev_path = ROOT / "models" / f"svm_{compare}_{name}.joblib" if compare else None
    if prev_path is not None and prev_path.exists() and compare != version:
        prev = joblib.load(prev_path)
        prev_pred = predict_with_confidence(prev, test["text"])[0]
        result["comparison"] = {
            "model": prev_path.name,
            "test_macro_f1": round(float(f1_score(test["label"], prev_pred, labels=labels,
                                                  average="macro", zero_division=0)), 4),
            "test_report": classification_report(test["label"], prev_pred, labels=labels,
                                                 output_dict=True, zero_division=0),
            "hard_negatives": false_alarms(prev, hn_report) if hn_report is not None else None,
        }
    elif prev_path is not None and compare != version:
        print(f"  (no comparison: {prev_path.name} not found)")

    models_dir, results_dir = ROOT / "models", ROOT / "results"
    models_dir.mkdir(exist_ok=True)
    results_dir.mkdir(exist_ok=True)
    stem = f"svm_{version}_{name}"
    joblib.dump(model, models_dir / f"{stem}.joblib")
    (results_dir / f"{stem}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    (results_dir / f"{stem}.md").write_text(to_markdown(result), encoding="utf-8")
    print(f"  test macro-F1 = {result['test_macro_f1']}  ->  results/{stem}.md")
    return result


def to_markdown(r: dict) -> str:
    L = r["labels"]
    rep = r["test_report"]
    weights = r.get("class_weights", "balanced")
    if isinstance(weights, dict):
        weight_desc = "class_weight (sqrt-dampened balanced) = {" + \
            ", ".join(f"{c}={w:.2f}" for c, w in weights.items()) + "}"
        c_desc = f"C={r['best_C']} ({r.get('c_selection_rule', 'chosen on val')})"
    else:
        weight_desc = f"class_weight={weights}"
        c_desc = f"C={r['best_C']} (chosen on val)"
    md = [
        f"# SVM + TF-IDF baseline — dataset {r['dataset']}, config `{r['config']}`",
        "",
        f"Excluded sources: {', '.join(r['excluded_sources']) or 'none'}. "
        f"Rows: train {r['rows']['train']:,}, val {r['rows']['val']:,}, test {r['rows']['test']:,}.",
        f"Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, {weight_desc}, {c_desc}"
        + (f". Probabilities: CalibratedClassifierCV (method={r['calibration']['method']}) fitted on val "
           "on top of the frozen SVM; labels still come from the SVM." if r.get("calibration") else "."),
        "",
        f"## Test macro-F1: **{r['test_macro_f1']}**",
        "",
        "| Class | Precision | Recall | F1 | Test rows |",
        "|---|---|---|---|---|",
        *[f"| {c} | {rep[c]['precision']:.3f} | {rep[c]['recall']:.3f} | {rep[c]['f1-score']:.3f} | {int(rep[c]['support']):,} |" for c in L],
        "",
        "## Confusion matrix (rows = true, columns = predicted)",
        "",
        "| true \\ pred | " + " | ".join(L) + " |",
        "|---" * (len(L) + 1) + "|",
        *[f"| {L[i]} | " + " | ".join(f"{v:,}" for v in row) + " |" for i, row in enumerate(r["confusion_matrix"]["matrix"])],
        "",
        "## By language",
        "",
        "| Language | Test rows | Macro-F1 | " + " | ".join(f"{c} recall" for c in L) + " |",
        "|---" * (len(L) + 3) + "|",
    ]
    for lang, g in r["by_language"].items():
        rec = [f"{g['per_class'][c]['recall']:.3f}" if c in g["per_class"] else "–" for c in L]
        md.append(f"| {lang} | {g['rows']:,} | {g['macro_f1']} | " + " | ".join(rec) + " |")
    md += ["", "## By source", "", "| Source | Test rows | Macro-F1 |", "|---|---|---|"]
    md += [f"| {s} | {g['rows']:,} | {g['macro_f1']} |" for s, g in r["by_source"].items()]
    if "hard_negatives" in r:
        h = r["hard_negatives"]
        note = f" {h['note']}." if "note" in h else ""
        md += ["", "## Hard negatives (casual profanity, should stay Neutral)", "",
               f"{h['rows']:,} held-out rows. False-alarm rate: **{h['false_alarm_rate']:.1%}**. "
               f"Predicted: {h['predicted']}{note}"]
    if "calibration_quality" in r:
        q = r["calibration_quality"]
        lc = q["low_confidence"]
        md += ["", "## Calibration quality (test set)", "",
               "| Measure | Value |", "|---|---|",
               f"| Brier score (0 = perfect) | {q['brier']} |",
               f"| Expected calibration error, top label (0 = perfect) | {q['ece']} |",
               f"| Mean confidence | {q['mean_confidence']} |",
               f"| Rows below low_confidence threshold {lc['threshold']} | {lc['rows']:,} ({lc['share']:.1%}) |",
               f"| Accuracy below threshold | {lc['accuracy_below']} |",
               f"| Accuracy at or above threshold | {lc['accuracy_at_or_above']} |"]
    if "threshold_tuning" in r:
        tt = r["threshold_tuning"]
        th, v, h2 = tt["thresholds"], tt["val"], tt["hard_neg_test"]
        md += ["", "## Per-class decision thresholds (tuned on val, to suppress false positives)", "",
               "Below its threshold, a class's prediction falls back to Neutral instead of that class.", "",
               "| Class | Threshold |", "|---|---|"]
        md += [f"| {c} | {t:.2f} |" for c, t in th.items()]
        md += ["", "| Measure | Raw (argmax) | Threshold-tuned |", "|---|---|---|",
               f"| Val macro-F1 | {v['raw_macro_f1']} | {v['tuned_macro_f1']} |"]
        md += [f"| Val {c} F1 | {v['raw_report'][c]['f1-score']:.3f} | {v['tuned_report'][c]['f1-score']:.3f} |"
              for c in L if c in v["raw_report"]]
        md += [f"| Hard-neg-test false-alarm rate ({h2['rows']:,} rows) | {h2['raw_false_alarm_rate']:.1%} "
              f"| {h2['tuned_false_alarm_rate']:.1%} |"]
    if "comparison" in r:
        c = r["comparison"]
        md += ["", f"## Comparison with `{c['model']}` on the same rows", "",
               "| Measure | Earlier model | This model |", "|---|---|---|",
               f"| Test macro-F1 | {c['test_macro_f1']} | {r['test_macro_f1']} |"]
        md += [f"| {cl} F1 | {c['test_report'][cl]['f1-score']:.3f} | {rep[cl]['f1-score']:.3f} |" for cl in L]
        if c.get("hard_negatives") and "hard_negatives" in r:
            md.append(f"| Hard-negative false-alarm rate | {c['hard_negatives']['false_alarm_rate']:.1%} "
                      f"| {r['hard_negatives']['false_alarm_rate']:.1%} |")
    md += ["", "## C tuning on validation", ""]
    if r["tuning"] and "hard_neg_val_fpr" in r["tuning"][0]:
        md += [f"Selection rule: {r.get('c_selection_rule', 'best val_macro_f1')}.", ""]
        md += ["| C | Val macro-F1 | Hard-neg-val FPR | Combined score | Seconds |", "|---|---|---|---|---|"]
        md += [f"| {t['C']} | {t['val_macro_f1']} | {t['hard_neg_val_fpr']:.1%} | {t['combined_score']} | {t['seconds']} |"
              for t in r["tuning"]]
    else:
        md += ["| C | Val macro-F1 | Seconds |", "|---|---|---|"]
        md += [f"| {t['C']} | {t['val_macro_f1']} | {t['seconds']} |" for t in r["tuning"]]
    md += ["", "## Top features per class (what the model relies on)", ""]
    md += [f"- **{c}**: {', '.join(f'`{w}`' for w in ws)}" for c, ws in r["top_features"].items()]
    md += ["", "## Notes for the report", "", *report_notes(r), ""]
    return "\n".join(md)


SMALL_CLASS = 50  # fewer test rows than this: the class score moves a lot with each prediction


def report_notes(r: dict) -> list[str]:
    """Notes written from the results themselves, so they stay true when the data changes."""
    notes = []
    for c in r["labels"]:
        n = int(r["test_report"][c]["support"])
        if n < SMALL_CLASS:
            notes.append(f"- {c} has only {n} test rows, so its scores move a lot with each prediction.")
    langs = list(r["by_language"])
    for c in r["labels"]:
        has = [lang for lang in langs
               if int(r["by_language"][lang]["per_class"].get(c, {}).get("support", 0)) > 0]
        missing = [lang for lang in langs if lang not in has]
        if len(has) == 1 and missing:
            notes.append(f"- {c} test rows are all {has[0]}, so it is not measured in {' / '.join(missing)}; "
                         "check the top features for a language shortcut instead of real meaning.")
        elif has and missing:
            notes.append(f"- No {' / '.join(missing)} test rows for {c}: its score in "
                         f"{'that language' if len(missing) == 1 else 'those languages'} is not measured.")
    return notes or ["- Nothing unusual in the class or language coverage of the test set."]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--configs", nargs="+", default=list(CONFIGS), choices=list(CONFIGS))
    ap.add_argument("--compare", default=None,
                    help="version of an earlier model in models/ to evaluate on the same rows ('' to skip)")
    ap.add_argument("--tag", default="",
                    help="suffix appended to the output version (e.g. 'sqrtcw' -> v<N>-sqrtcw), so an "
                         "experimental run does not overwrite the plain run's models/results files")
    ap.add_argument("--class-weight", dest="class_weight_mode", default="balanced",
                    choices=["balanced", "sqrt"],
                    help="'balanced' (default): plain class_weight='balanced', C chosen by val "
                         "macro-F1 alone, the full hard_negatives.csv scored once at the end. "
                         "'sqrt': square-root-dampened class weights, hard_negatives.csv split in "
                         "half so C selection also checks the hard-negative false-alarm rate, and "
                         "per-class decision thresholds tuned on val (see step 3/4/6b in this file's "
                         "docstring, or results/svm_v6-sqrtcw_no_s1.md for the before/after numbers)")
    args = ap.parse_args()
    tax = load_taxonomy()
    data_version = f"v{tax['version']}"
    run_version = data_version + (f"-{args.tag}" if args.tag else "")
    if args.compare is None:
        args.compare = f"v{int(tax['version']) - 1}" if int(tax["version"]) > 1 else ""
    data_dir = ROOT / "data" / "processed" / data_version
    summary = {name: run_config(name, CONFIGS[name], data_dir, run_version, args.compare or None,
                                data_version, args.class_weight_mode)["test_macro_f1"]
               for name in args.configs}
    print("\nSummary (test macro-F1):", summary)


if __name__ == "__main__":
    main()
