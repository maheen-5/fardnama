# FardNama dataset harmonization

Turns the downloaded cyberbullying datasets into one labelled dataset that follows
`config/taxonomy.yaml` (owner: M. Noor Ul Azeem).

## Layout

```
config/taxonomy.yaml        labels, priority order, AMBIGUOUS rule, source list
mappings/<source>.csv       original label -> target label, one file per source
data/raw/<source>/          downloaded files, never edited
data/interim/<source>.csv   one source in the common format (made by the loaders)
data/processed/v<N>/        train / val / test (v1 = Mid-1 baseline, v2 = hard negatives in training,
                            v3 = Threat data added, v2 split frozen)
harmonize/                  loader scripts
transformer/                XLM-R fine-tuning on a Kaggle GPU (see transformer/README_TRANSFORMER.md)
tests/                      pytest checks for the config and mappings
```

## Run

```
pip install -r requirements.txt
python harmonize/run_all.py     # writes data/interim/*.csv and *_log.json
pytest                          # checks taxonomy + mappings
```

Each loader writes `data/interim/<source>.csv` with the columns
`text, original_text, label, original_label, language, source, raw_file`,
and a `<source>_log.json` that records how many rows were dropped and why
(empty text, exact duplicates, texts with conflicting labels).

## Known data issues

- `data/raw/s5_rizwan/task_2_validation.tsv` is a byte-for-byte copy of `task_2_train.tsv`.
  This is how the authors' repo ships it (github.com/haroonshakeel/roman_urdu_hate_speech,
  checked 2026-10-18: both files have 7,209 lines), so no separate validation set exists.
  The loader skips the copy. Source 5 = task_2_train + task_2_test, deduplicated.
- Source 4 text is already preprocessed by its authors (stopwords removed, lemmatized).
- Source 1 may be synthetic (unconfirmed); report results with and without it.
- s10 (Jigsaw) and s3 (Wikipedia aggression) both come from Wikipedia talk-page comments, so 177 comments are in
  both. s3 had most of them as Harassment (some Neutral) and Jigsaw as threat; the most severe label wins, so they
  are Threat in v3. This changed 15 rows of the frozen v2 test set from Harassment/Neutral to Threat (and 162 in
  train/val). It is a label correction, but v2-vs-v3 test scores are on these new labels.
- s11 has a small number of rows (roughly 60-90 of 5,523) that the tool left in English or mangled (e.g. "REDIRECT
  Talk:..."). They are in train only, so no test score uses them; the team's 50-row review should catch the pattern.
- The v3 test set has no real Roman Urdu Threat rows (s11 is train only), so Roman Urdu Threat is not measured yet.
  A small hand-written real test set (`split_policy: test_only`) is the planned fix.
- Adding s9 (Amjad, Urdu tweets) made the models flag Urdu text as Threat too easily, also on older data. On the
  13,986 original v2 test rows (scored with their v2 labels), Urdu-script macro-F1 dropped from 0.765 (SVM v2) to
  0.700 (SVM v3) and 0.669 (XLM-R); accuracy overall went from 0.931 to 0.927. Many s9 rows labelled Neutral read
  like threats ("he should be punished"), so the labels look inconsistent. FYP-2: review or down-weight s9.

## Merge and split

```
python harmonize/merge_split.py   # writes data/processed/v<version>/ (version comes from taxonomy.yaml)
```

Cross-source dedupe (most severe label wins on conflicts), hard negatives and AMBIGUOUS rows held out,
then an 80/10/10 split stratified on label + language with the seed from `config/taxonomy.yaml`.
Outputs: `train.csv`, `val.csv`, `test.csv`, `ambiguous.csv`, `hard_negatives.csv`, `stats.md`, `manifest.json`.
Read them with `dtype=str, keep_default_na=False`.

**v2 (Final-1).** `train_fraction: 0.5` in `hard_negative_sets` moves a seeded half of the 582 casual-profanity
rows into `train.csv` as Neutral (they keep `original_label` 4, and are also listed in `hard_negatives_train.csv`);
the other half stays in `hard_negatives.csv` as the false-alarm test. This runs after the main split with its own
random generator, so `val.csv` and `test.csv` are identical to v1.

**v3 (Final-1).** Adds Threat data: s9 (Urdu script), s10 (English) and s11 (Roman Urdu, AI-assisted).
`split.freeze_from: v2` reads `data/processed/v2/` first, so build v2 before v3 (the script stops with a clear
error otherwise). Every text that was in v2 keeps its v2 split, so the v2 test rows are all still in the v3 test
set and v2 and v3 scores on them are comparable (`manifest.json` → `split_freeze`). New rows follow their
source's `split_policy`:

| Policy | Meaning |
|---|---|
| `stratified` (default) | the usual 80/10/10 split |
| `published` | the authors' `train.csv` → train; their test file → val/test (half each), never train |
| `train_only` | train only; used for s11, because machine-made text must not be used to score the model |
| `test_only` | test only; for a small hand-written real test set |

Source 11 notes: Jigsaw labels are rebuilt from the original flags kept in `input.csv` (`meta`), not from its
`label` column (which marked every toxic comment as 1). Rows where the tool wrote a list of ids or left the
sentence in English are dropped and counted in `data/interim/s11_roman_translit_log.json`.

## SVM + TF-IDF baseline

```
python baseline/train_svm.py                 # both configs: all sources, and without s1
python baseline/train_svm.py --configs all   # one config only
python baseline/train_svm.py --compare v1    # also score models/svm_v1_<config>.joblib on the same rows
                                             # (default: the previous version)
```

Word 1-2 grams + char 2-5 grams (TF-IDF), LinearSVC with class_weight=balanced, C chosen on val,
evaluated once on test. Writes `models/svm_v1_<config>.joblib` and `results/svm_v1_<config>.md` / `.json`
(per-class scores, confusion matrix, per language, per source, hard-negative false-alarm rate,
top features per class).

**v2 (Final-1).** After the SVM is trained, a `CalibratedClassifierCV` (sigmoid) is fitted on the validation set on
top of the frozen SVM. The label still comes from the balanced SVM; the calibrator supplies the probabilities used as
`scores` and `confidence` in `docs/interfaces.md`. The v2 model file is a dict
`{"pipeline", "calibrator", "meta"}`; read it with `predict_with_confidence()` in `baseline/train_svm.py`.
The v2 report adds calibration quality (Brier score, ECE, low-confidence share) and a comparison with the v1 model
on the same test and held-out hard-negative rows.

## Transformer (XLM-R)

`transformer/train_transformer.py` fine-tunes XLM-R base on the same split and writes `results/xlmr_v3_all.md`
with a comparison against the SVM. It needs a GPU, so it runs on Kaggle: see `transformer/README_TRANSFORMER.md`.

## Data sources and licences

Raw data is not stored in this repository. Download each source into data/raw/<folder>/:

| Folder              | Source                                                                                                                                       | Licence                         |
|---------------------|----------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------|
| s1_roman_urdu_abuse | Roman Urdu Cyber Abuse Dataset, Kaggle (hassan7838): kaggle.com/datasets/hassan7838/roman-urdu-cyber-abuse-dataset                           | CC BY-SA 4.0                    |
| s3_wiki_aggression  | Cyberbullying Dataset, Kaggle (saurabhshahane), file aggression_parsed_dataset.csv: kaggle.com/datasets/saurabhshahane/cyberbullying-dataset | CC BY-SA 4.0                    |
| s4_farah_zenodo     | Farah (2024), Cyberbullying Data, Zenodo: doi.org/10.5281/zenodo.10581022                                                                    | CC BY 4.0                       |
| s5_rizwan           | Rizwan, Shakeel & Karim (2020), Task 2 files: github.com/haroonshakeel/roman_urdu_hate_speech                                                | MIT, (c) 2020 M. Haroon Shakeel |
| s9_amjad_threat     | Amjad et al. (2021), Urdu Threatening Tweets (FIRE 2022): `train.csv`, `test_labeled.csv`                                                    | Free to use, cite the paper     |
| s10_jigsaw_threat   | Jigsaw Toxic Comment Classification, Kaggle: `train.csv`, `test.csv`, `test_labels.csv` (threat rows only)                                   | Labels CC0; text CC-BY-SA 3.0   |
| s11_roman_translit  | FardNama team: s9 and Jigsaw train rows turned into Roman Urdu with an AI tool: `input.csv`, `fardnama_roman_urdu.csv`                       | Same as s9 / Jigsaw             |

Data and trained models are rebuilt by the scripts and are not redistributed here.
