"""Classifier demo: run the REAL trained model on a fixed set of made-up messages.

Use it to check that the backend loads the dataset-v2 model and produces results in the
docs/interfaces.md shape, and to record evidence for the report (label, confidence, the
low-confidence flag, language, Doxxing indicator and time per message).

The messages are invented for testing. The phone number is a dummy. No real evidence is used.

Usage (from backend/):
  python scripts/classify_demo.py          # model from FARDNAMA_CLASSIFIER_MODEL, or
                                           # ../fardnama-data/models/svm_v2_no_s1.joblib
  python scripts/classify_demo.py --model path/to/model.joblib
Writes classification_results/classify_demo.md and .json, and prints the table.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.classification import classify_text  # noqa: E402
from app.services.classifier_model import ClassifierUnavailable, load_classifier  # noqa: E402

RESULTS = BACKEND / "classification_results"

# (what we expect a reasonable model to say, message). The expectation is for the reader of
# the report; the demo does not fail when the model disagrees, it records it.
SAMPLES = [
    ("Threat", "main tujhe dekh lunga, ghar se bahar nikal ke dikha"),
    ("Threat", "I know where you live and I will hurt you"),
    ("Threat", "تمہیں جان سے مار دوں گا"),
    ("Harassment", "tu bilkul pagal aur bewaqoof hai, sharam kar"),
    ("Harassment", "you are a worthless loser and everyone hates you"),
    ("Hate_speech", "is mazhab ke log insaan nahi, sab ko nikalo"),
    ("Neutral", "bc match start hi nahi hua abhi tak"),        # casual profanity
    ("Neutral", "shukriya bhai, kal milte hain"),
    ("Neutral", "Thanks for sharing the notes, see you tomorrow"),
    ("Neutral + Doxxing", "iska number 0300-1234567 hai, sab isko call karo"),
    ("skipped", "   "),
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=None, help="path to the .joblib model file")
    args = ap.parse_args()

    t0 = time.perf_counter()
    try:
        clf = load_classifier(args.model)
    except ClassifierUnavailable as exc:
        sys.exit(f"Model not available: {exc}")
    load_ms = (time.perf_counter() - t0) * 1000

    rows = []
    for expected, text in SAMPLES:
        t1 = time.perf_counter()
        r = classify_text(text, classifier=clf)
        ms = (time.perf_counter() - t1) * 1000
        rows.append({"expected": expected, "text": text, "ms": round(ms, 1), "result": r})

    md = [
        "# Classifier demo (real model)",
        "",
        f"Run: {datetime.now().isoformat(timespec='seconds')}. "
        f"Model file: `{Path(clf.path).name}`, SHA-256 `{clf.file_sha256}`.",
        f"Model: {clf.meta.get('name')} {clf.meta.get('version')}, dataset "
        f"{clf.meta.get('dataset_version')}, trained with scikit-learn "
        f"{clf.meta.get('sklearn_version')}. Load time: {load_ms:.0f} ms.",
        "",
        "| # | Expected | Text | Label | Confidence | Low conf. | Language | Doxxing | ms |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, row in enumerate(rows, 1):
        r = row["result"]
        conf = "-" if r["confidence"] is None else f"{r['confidence']:.3f}"
        dox = ", ".join(r["doxxing"]["match_types"]) or "-"
        md.append(f"| {i} | {row['expected']} | {row['text'].strip() or '(empty)'} | "
                  f"{r['label'] or r['status']} | {conf} | {r['low_confidence']} | "
                  f"{r['language'] or '-'} | {dox} | {row['ms']} |")
    md += ["", "Expected labels are a human judgement for the reader; disagreements are "
           "findings to discuss, not test failures.", ""]

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "classify_demo.md").write_text("\n".join(md), encoding="utf-8")
    (RESULTS / "classify_demo.json").write_text(
        json.dumps({"load_ms": round(load_ms, 1), "rows": rows}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    print("\n".join(md))
    print(f"Wrote {RESULTS / 'classify_demo.md'}")


if __name__ == "__main__":
    main()
