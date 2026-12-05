# Classification in the backend (Sections 6 and 7)

Owner: Muhammad Noor Ul Azeem. Reviewers: Zainab Waqas, Maheen Ahmad.
Contract: `docs/interfaces.md`, section 1.

## What it does

`classify_text(text)` in `app/services/classification.py` takes the OCR text of one evidence
item and returns label, calibrated confidence, scores, the `low_confidence` flag, the
pattern-based Doxxing indicator, a language guess, the SHA-256 of the input and which model
file produced the result. `POST /api/classify` exposes the same function for direct use.

| File | Responsibility |
|---|---|
| `app/services/classifier_model.py` | Find, hash-check and load the model file once; `predict()` |
| `app/services/classification.py` | `classify_text()`, training-time text cleaning, custody hash |
| `app/services/language.py` | Best-effort `english` / `roman_urdu` / `urdu_script` guess |
| `app/services/doxxing.py` | Pattern-based Doxxing detector (kinds only, never values) |
| `app/api/classify.py` | `POST /api/classify` (400 / 413 / 422 / 503) |
| `scripts/classify_demo.py` | Runs the real model on fixed made-up messages; writes `classification_results/` |

## The model file

Trained by `fardnama-data/baseline/train_svm.py` (dataset v3, config `no_s1`): a dict
`{"pipeline", "calibrator", "meta"}`. The label comes from the balanced SVM; the calibrator
gives the probabilities. The file is about 34 MB and is **not in Git**.

| Variable | Meaning | Default |
|---|---|---|
| `FARDNAMA_CLASSIFIER_MODEL` | Path to the `.joblib` file | `../fardnama-data/models/svm_v3_no_s1.joblib` |
| `FARDNAMA_CLASSIFIER_SHA256` | Expected SHA-256 of that file; a different file is refused **before** it is unpickled | not set (a warning is logged) |
| `FARDNAMA_LOW_CONFIDENCE` | Overrides the model's `low_confidence` threshold | model's own (0.5) |
| `FARDNAMA_CLASSIFY_MAX_CHARS` | Longest text `/api/classify` accepts (413 above it) | 20000 |

Get the hash on Windows with `Get-FileHash ..\fardnama-data\models\svm_v3_no_s1.joblib`.

**Security.** A `.joblib` file is a pickle and can run code when loaded, so set
`FARDNAMA_CLASSIFIER_SHA256` in every deployment. A missing or wrong model gives a generic
503 to clients; the reason is only logged. Submitted text is never logged.

**Versions.** The model was trained with scikit-learn 1.8.0, so `requirements.txt` pins
`scikit-learn==1.8.0`. Retraining with another version means changing the pin too.

## For the pipeline (Section 1)

```python
from app.services.classification import CUSTODY_STAGE, classify_text, custody_output_hash

result = classify_text(ocr_text)               # store `result` with the evidence item
digest = custody_output_hash(result)           # 32-byte output_hash for the CLASSIFY event
```

Empty OCR text returns `status: "skipped_empty_text"` without loading the model.
`ClassifierUnavailable` is raised when the model cannot be used; the pipeline decides whether
the upload continues without a classification.

## Known limits

- Doxxing is reported only through `doxxing`; it is not a model label in FYP-1.
- `language` is a function-word count, for reporting only.
- Source 4 (Urdu script) was preprocessed by its authors (stopwords removed, lemmatised) and
  OCR text is not, so Urdu-script results on real screenshots may be weaker than on the test set.
- FYP-1 classifies the whole OCR text of a screenshot as one unit.
