# SVM + TF-IDF baseline — dataset v3, config `no_s1`

Excluded sources: s1_roman_urdu_abuse. Rows: train 117,628, val 14,079, test 14,084.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.3 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.7381**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.480 | 0.564 | 0.519 | 280 |
| Hate_speech | 0.748 | 0.738 | 0.743 | 149 |
| Harassment | 0.748 | 0.729 | 0.739 | 2,010 |
| Neutral | 0.951 | 0.952 | 0.952 | 11,645 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 158 | 0 | 77 | 45 |
| Hate_speech | 2 | 110 | 20 | 17 |
| Harassment | 24 | 17 | 1,466 | 503 |
| Neutral | 145 | 20 | 397 | 11,083 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 11,633 | 0.703 | 0.300 | – | 0.718 | 0.972 |
| roman_urdu | 847 | 0.7802 | – | 0.738 | 0.681 | 0.891 |
| urdu_script | 1,604 | 0.73 | 0.762 | – | 0.806 | 0.789 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 120 | 0.4615 |
| s3_wiki_aggression | 11,513 | 0.86 |
| s4_farah_zenodo | 1,139 | 0.7066 |
| s5_rizwan | 847 | 0.7802 |
| s9_amjad_threat | 465 | 0.6274 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **51.9%**. Predicted: {'Neutral': 140, 'Harassment': 135, 'Hate_speech': 15, 'Threat': 1}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1277 |
| Expected calibration error, top label (0 = perfect) | 0.0125 |
| Mean confidence | 0.9046 |
| Rows below low_confidence threshold 0.5 | 622 (4.4%) |
| Accuracy below threshold | 0.4453 |
| Accuracy at or above threshold | 0.9315 |

## Comparison with `svm_v2_no_s1.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.6141 | 0.7381 |
| Threat F1 | 0.049 | 0.519 |
| Hate_speech F1 | 0.745 | 0.743 |
| Harassment F1 | 0.712 | 0.739 |
| Neutral F1 | 0.951 | 0.952 |
| Hard-negative false-alarm rate | 59.8% | 51.9% |

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.739 | 331.4 |
| 0.3 | 0.74 | 359.0 |
| 1.0 | 0.7233 | 408.6 |
| 3.0 | 0.7081 | 508.6 |

## Top features per class (what the model relies on)

- **Harassment**: `char__uck`, `char__fuc`, `char__ck`, `char__fuck`, `word__ass`, `word__idiot`, `word__shit`, `word__moron`, `word__you`, `char__shit`, `word__bharwe`, `word__bahanchod`, `word__bhaunk`, `char__uc`, `word__penis`
- **Hate_speech**: `word__halala`, `word__hijra`, `word__khusray`, `word__yahodi`, `word__randi`, `word__yahoodi`, `char__ rand`, `word__ghasti`, `word__kanjeri`, `word__athiest`, `word__kaafir`, `word__muslim`, `char__di `, `char__rand`, `char__ ran`
- **Neutral**: `char__ :`, `char__ou`, `word__thank`, `char__ w`, `word__thank you`, `word__kisi ko`, `char__) `, `char__❤ `, `char__on`, `char__re`, `word__دل`, `char__💔 `, `char__ (`, `word__but`, `word__جاتا`
- **Threat**: `char__ے `, `word__die`, `word__mar`, `char__ ک`, `char__ mar`, `word__تمہ قتل`, `word__باعزت`, `word__gard modi`, `word__اب`, `word__مریں`, `word__tor`, `word__دلے`, `word__kill`, `char__i `, `word__گرد مودی`

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
- Hate_speech test rows are all roman_urdu, so it is not measured in english / urdu_script; check the top features for a language shortcut instead of real meaning.
