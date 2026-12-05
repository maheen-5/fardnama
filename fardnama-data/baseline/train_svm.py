"""SVM + TF-IDF baseline classifier for FardNama (FYP-1 Mid baseline).

What it does
  1. Reads data/processed/v1/{train,val,test}.csv (+ hard_negatives.csv).
  2. Turns text into TF-IDF features: word 1-2 grams + character 2-5 grams
     (character n-grams help with Roman Urdu spelling variation: kutta / kutya / kuttay).
  3. Trains a linear SVM with class_weight="balanced" (Threat has only ~71 training rows).
  4. Picks the SVM setting C on the validation set (best macro-F1), using the plain SVM.
  5. (v2) When taxonomy.yaml has baseline.calibration, fits a probability calibrator on the
     VALIDATION set on top of the final SVM (the SVM itself is not changed). LinearSVC alone gives
     scores, not probabilities. The label still comes from the balanced SVM, as in v1; the
     calibrator only supplies `scores` and `confidence` (docs/interfaces.md, section 1).
     Why not take the label from the calibrated probabilities: they follow the real class
     frequencies (82% Neutral), so their top class drifts to Neutral and Threat recall drops.
  6. Evaluates ONCE on the test set: per-class precision/recall/F1, macro-F1, confusion matrix,
     per language, per source, the false-alarm rate on the held-out hard-negative set and, for a
     calibrated model, calibration quality (Brier score, ECE, low-confidence share).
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
C_GRID = [0.1, 0.3, 1.0, 3.0]


def read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def build_pipeline(C: float = 1.0, small: bool = False) -> Pipeline:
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
        ("svm", LinearSVC(C=C, class_weight="balanced", max_iter=5000)),
    ])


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


def run_config(name: str, exclude: list[str], data_dir: Path, version: str, compare: str | None = None) -> dict:
    tax = load_taxonomy()
    calibration = tax["baseline"].get("calibration")
    threshold = float(tax["baseline"].get("low_confidence_threshold", 0.5))
    order = [str(l["id"]) for l in tax["labels"]]

    def load(split):
        df = read(data_dir / f"{split}.csv")
        return df[~df["source"].isin(exclude)].reset_index(drop=True)

    train, val, test = load("train"), load("val"), load("test")
    labels = [l for l in order if l in set(train["label"])]
    print(f"\n=== config '{name}': train {len(train):,} / val {len(val):,} / test {len(test):,} ===")
    print("labels:", labels)

    # 1) choose C on the validation set
    tuning = []
    for C in C_GRID:
        t0 = time.time()
        m = build_pipeline(C).fit(train["text"], train["label"])
        f1 = f1_score(val["label"], m.predict(val["text"]), labels=labels, average="macro", zero_division=0)
        tuning.append({"C": C, "val_macro_f1": round(float(f1), 4), "seconds": round(time.time() - t0, 1)})
        print(f"  C={C:<4} val macro-F1={f1:.4f}  ({tuning[-1]['seconds']}s)")
    best_C = max(tuning, key=lambda r: r["val_macro_f1"])["C"]
    print(f"  best C = {best_C}")

    # 2) final model on train with the best C, then (v2) a calibrator fitted on val; evaluated once on test
    pipe = build_pipeline(best_C).fit(train["text"], train["label"])
    calibrator = None
    if calibration:
        calibrator = fit_calibrator(pipe, val["text"], val["label"], calibration.get("method", "sigmoid"))
        print(f"  calibrator fitted on val ({calibration})")
    model = {
        "pipeline": pipe,
        "calibrator": calibrator,
        "meta": {"name": "svm-tfidf", "version": version, "dataset_version": version,
                 "taxonomy_version": tax["version"], "config": name, "labels": labels,
                 "low_confidence_threshold": threshold, "sklearn_version": sklearn.__version__},
    }
    pred, proba, _, classes = predict_with_confidence(model, test["text"])
    result = {
        "config": name,
        "dataset": version,
        "excluded_sources": exclude,
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "labels": labels,
        "tuning": tuning,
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

    # 3) hard negatives: casual profanity that should NOT be flagged (held-out part only in v2)
    hn_path = data_dir / "hard_negatives.csv"
    hn = read(hn_path) if hn_path.exists() else None
    if hn is not None:
        result["hard_negatives"] = false_alarms(model, hn)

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
            "hard_negatives": false_alarms(prev, hn) if hn is not None else None,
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
    md = [
        f"# SVM + TF-IDF baseline — dataset {r['dataset']}, config `{r['config']}`",
        "",
        f"Excluded sources: {', '.join(r['excluded_sources']) or 'none'}. "
        f"Rows: train {r['rows']['train']:,}, val {r['rows']['val']:,}, test {r['rows']['test']:,}.",
        f"Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C={r['best_C']} (chosen on val)"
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
        md += ["", "## Hard negatives (casual profanity, should stay Neutral)", "",
               f"{h['rows']:,} held-out rows. False-alarm rate: **{h['false_alarm_rate']:.1%}**. Predicted: {h['predicted']}"]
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
    if "comparison" in r:
        c = r["comparison"]
        md += ["", f"## Comparison with `{c['model']}` on the same rows", "",
               "| Measure | Earlier model | This model |", "|---|---|---|",
               f"| Test macro-F1 | {c['test_macro_f1']} | {r['test_macro_f1']} |"]
        md += [f"| {cl} F1 | {c['test_report'][cl]['f1-score']:.3f} | {rep[cl]['f1-score']:.3f} |" for cl in L]
        if c.get("hard_negatives") and "hard_negatives" in r:
            md.append(f"| Hard-negative false-alarm rate | {c['hard_negatives']['false_alarm_rate']:.1%} "
                      f"| {r['hard_negatives']['false_alarm_rate']:.1%} |")
    md += ["", "## C tuning on validation", "", "| C | Val macro-F1 | Seconds |", "|---|---|---|"]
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
    args = ap.parse_args()
    tax = load_taxonomy()
    version = f"v{tax['version']}"
    if args.compare is None:
        args.compare = f"v{int(tax['version']) - 1}" if int(tax["version"]) > 1 else ""
    data_dir = ROOT / "data" / "processed" / version
    summary = {name: run_config(name, CONFIGS[name], data_dir, version, args.compare or None)["test_macro_f1"]
               for name in args.configs}
    print("\nSummary (test macro-F1):", summary)


if __name__ == "__main__":
    main()
