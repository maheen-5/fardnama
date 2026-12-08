# Transformer classifier (XLM-R) on dataset v6

`train_transformer.py` fine-tunes a multilingual transformer on the same v6 train/val/test split as the SVM, and
writes a report in the same format, with a side-by-side comparison against `results/svm_v6_no_s1.json` (the
notebook's `--config no_s1`, taxonomy v1.2's benchmark config).

| Model (`--model`) | Hugging Face id | Notes |
|---|---|---|
| `xlmr` (default) | `xlm-roberta-base` | 100 languages including Urdu; main model |
| `mdistilbert` | `distilbert-base-multilingual-cased` | about 2x faster on CPU, usually a little weaker |

Plain DistilBERT (`distilbert-base-uncased`) is English-only and cannot read Urdu, so it is not used.

**Taxonomy v1.2 note.** Per `FardNama_Label_Taxonomy_v1.2.pdf` section 7.1, `no_s1` (s1 excluded) is
now the designated benchmark configuration, not `all` — the steps below and `kaggle_xlmr_v6.ipynb`
default to `no_s1` to match. Two evaluation caveats apply to either config (v1.2 section 7.2): Roman Urdu Threat has
0 test rows, and Urdu-script Hate_speech has only 16 — read any score on those as unmeasured or
high-variance, not a stable metric. The model has 4 labels (Threat, Harassment, Hate_speech,
Neutral); Doxxing is not a classifier label (0 rows; handled by a separate pattern-based detector).

## What it does

1. Fine-tunes for 3 epochs (lr 2e-5, batch 32, max 128 tokens, fp16 on GPU) with class weights in the loss
   (square root of the balanced weights, so Threat and Hate_speech count more without making training unstable).
2. Keeps the epoch with the best val macro-F1.
3. Temperature scaling on val: `softmax(logits / T)` gives the `scores` / `confidence` of `docs/interfaces.md`.
   T does not change the label.
4. Tests once on test: per class, confusion matrix, per language, per source, hard-negative false alarms,
   calibration (before and after T), comparison with the SVM.
5. Measures CPU time per text with 2 threads (the Oracle VM has 2 OCPUs). This runs on the Kaggle CPU, so it is
   only a rough guide for the VM.

## Running it on Kaggle (free GPU)

1. Build the bundle (from `fardnama-data/`): `python transformer/make_kaggle_bundle.py`
   → `data/kaggle/fardnama-v6.zip` (code + v6 splits + SVM v6 reports).
2. kaggle.com → Datasets → New Dataset → upload the zip, title `fardnama-v6`, **Private**.
3. Code → New Notebook → File → Import Notebook → `transformer/kaggle_xlmr_v6.ipynb`.
4. Add Input → Your Datasets → `fardnama-v6`. Settings: Accelerator **GPU T4**, Internet **on**
   (a phone-verified account is needed for both).
5. Save Version → **Save & Run All**. A 2-minute smoke run goes first, then the full run (about 1–2 hours).
6. When it finishes: open the version → Output → download `fardnama_xlmr_v6_no_s1.zip`.
   Put `results/*` into `fardnama-data/results/` (committed) and `models/xlmr_v6_no_s1/` into
   `fardnama-data/models/` (gitignored).

## Output

```
models/xlmr_v6_no_s1/            config.json, model.safetensors, tokenizer files, fardnama_meta.json
results/xlmr_v6_no_s1.md|.json
```

`fardnama_meta.json` holds the label order, the temperature and max_len. Read a saved model with
`predict_with_confidence(model, tokenizer, meta, texts)` in `train_transformer.py`, so the backend and this
script turn logits into labels and confidence the same way.

## Row-by-row comparison with the SVM

`compare_models.py` runs the SVM and the downloaded XLM-R model on the same test rows (on CPU, about 20–40 minutes)
and writes `results/compare_svm_xlmr_v6_no_s1.md`: agreement (both right / only one right / both wrong) with an exact
McNemar test, scores per language and per label, scores on code-mixed Roman Urdu/English rows, the most common
mistakes, and example rows. Needs `models/svm_v6_no_s1.joblib` and `models/xlmr_v6_no_s1/`.

```
py -m pip install torch --index-url https://download.pytorch.org/whl/cpu
py -m pip install transformers
py transformer/compare_models.py --config no_s1 --svm models/svm_v6_no_s1.joblib --xlmr models/xlmr_v6_no_s1 --out results/compare_svm_xlmr_v6_no_s1 --predictions data/predictions/svm_xlmr_v6_no_s1_test.csv --limit 500   # quick check
py transformer/compare_models.py --config no_s1 --svm models/svm_v6_no_s1.joblib --xlmr models/xlmr_v6_no_s1 --out results/compare_svm_xlmr_v6_no_s1 --predictions data/predictions/svm_xlmr_v6_no_s1_test.csv
py transformer/compare_models.py --config no_s1 --svm models/svm_v6_no_s1.joblib --xlmr models/xlmr_v6_no_s1 --out results/compare_svm_xlmr_v6_no_s1 --predictions data/predictions/svm_xlmr_v6_no_s1_test.csv --reuse      # analysis again from the saved predictions (seconds)
```

Per-row predictions are saved to `data/predictions/` (gitignored: it holds test-set text).

## Tests

`pytest tests/test_transformer.py`. The numpy parts always run; the end-to-end checks train a tiny random model
on CPU (no download) and are skipped when torch / transformers are not installed.
