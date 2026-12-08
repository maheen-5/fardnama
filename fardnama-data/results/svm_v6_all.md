# SVM + TF-IDF baseline — dataset v6, config `all`

Excluded sources: none. Rows: train 126,759, val 15,479, test 15,482.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.1 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.734**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.657 | 0.739 | 0.696 | 560 |
| Hate_speech | 0.699 | 0.483 | 0.571 | 559 |
| Harassment | 0.719 | 0.719 | 0.719 | 2,187 |
| Neutral | 0.946 | 0.954 | 0.950 | 12,176 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 414 | 6 | 57 | 83 |
| Hate_speech | 22 | 270 | 204 | 63 |
| Harassment | 36 | 63 | 1,572 | 516 |
| Neutral | 158 | 47 | 354 | 11,617 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 12,559 | 0.7192 | 0.733 | 0.373 | 0.668 | 0.973 |
| roman_urdu | 1,319 | 0.8322 | – | 0.792 | 0.828 | 0.899 |
| urdu_script | 1,604 | 0.664 | 0.757 | 0.312 | 0.783 | 0.817 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 514 | 0.5816 |
| s12_civil_comments | 595 | 0.8914 |
| s1_roman_urdu_abuse | 472 | 0.9979 |
| s3_wiki_aggression | 11,450 | 0.8485 |
| s4_farah_zenodo | 1,139 | 0.6997 |
| s5_rizwan | 847 | 0.7598 |
| s9_amjad_threat | 465 | 0.4347 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **63.2%**. Predicted: {'Harassment': 158, 'Neutral': 107, 'Hate_speech': 23, 'Threat': 3}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1499 |
| Expected calibration error, top label (0 = perfect) | 0.0193 |
| Mean confidence | 0.8861 |
| Rows below low_confidence threshold 0.5 | 722 (4.7%) |
| Accuracy below threshold | 0.4432 |
| Accuracy at or above threshold | 0.9182 |

## Comparison with `svm_v4_all.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.6484 | 0.734 |
| Threat F1 | 0.376 | 0.696 |
| Hate_speech F1 | 0.569 | 0.571 |
| Harassment F1 | 0.709 | 0.719 |
| Neutral F1 | 0.940 | 0.950 |
| Hard-negative false-alarm rate | 61.2% | 63.2% |

## v4 vs v6 on rows shared with v4's test set, and s10 Threat recall

14,559 of v4's 14,887 test rows are still in v6's test set (exact text match); scored here against
v6's current labels (19 of the 14,559 have a different label in v4 vs v6, mostly from the s9 Threat
re-annotation), so this isolates the model-vs-model difference from the label changes.

| Measure | v4 model | v6 model |
|---|---|---|
| Threat precision | 0.389 | 0.407 |
| Threat recall | 0.562 | 0.617 |
| Threat F1 | 0.460 | 0.490 |
| Macro-F1 (these 14,559 rows, 4 classes) | 0.6806 | 0.6899 |

(162 of the 14,559 shared rows are Threat.)

s10_jigsaw_threat Threat recall (this model, on s10's 120 test-set Threat rows): **50.8%** (61
correct; predicted Harassment 51, Hate_speech 6, Neutral 2).

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.7448 | 303.7 |
| 0.3 | 0.7383 | 317.5 |
| 1.0 | 0.7291 | 472.7 |
| 3.0 | 0.7152 | 683.8 |

## Top features per class (what the model relies on)

- **Harassment**: `char__uck`, `char__ck`, `word__bharwe`, `char__fuc`, `word__idiot`, `word__moron`, `char__fuck`, `word__you`, `char__uc`, `word__bhaunk`, `char__shit`, `word__bc`, `word__charsi`, `word__hell`, `word__koi sense`
- **Hate_speech**: `char__""`, `word__halala`, `word__gay`, `word__hijra`, `char__ " `, `word__khusray`, `word__randi`, `word__رنڈی`, `char__.1`, `word__yahodi`, `word__jew`, `word__yahoodi`, `char__gg`, `char__ ""`, `char__di `
- **Neutral**: `char__ :`, `char__ ``, `word__دل`, `word__but`, `word__thank you`, `word__thank`, `char__ (`, `char__::`, `char__on`, `char__ ` `, `char__ *`, `char__ed`, `char__re`, `char__ w`, `char__: `
- **Threat**: `word__die`, `char__ے `, `word__kill`, `word__shoot`, `char__kill`, `char__ kill`, `word__fire`, `word__hang`, `char__ kil`, `word__killing`, `word__mar`, `char__kil`, `char__ "`, `word__shot`, `word__burn`

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
- Taxonomy v1.2 section 7.1: `no_s1` (s1 excluded), not `all` (this report), is the designated
  benchmark configuration — see `results/svm_v6_no_s1.md`.
- Taxonomy v1.2 section 7.2: urdu_script Hate_speech has only 16 test rows (125 across train/val/test);
  read its score above as a rough signal, not a stable metric. v1.2 also calls the hard-negative
  false-alarm rate above (63.2%) "the weakest number in the dataset."
- Taxonomy v1.2 section 1: Doxxing is not a classifier label (0 rows; a separate pattern-based
  detector handles it) — this model has 4 labels.
