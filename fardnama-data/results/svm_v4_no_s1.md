# SVM + TF-IDF baseline — dataset v4, config `no_s1`

Excluded sources: s1_roman_urdu_abuse. Rows: train 118,362, val 14,409, test 14,415.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.1 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.6846**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.431 | 0.607 | 0.504 | 280 |
| Hate_speech | 0.709 | 0.512 | 0.595 | 543 |
| Harassment | 0.685 | 0.698 | 0.691 | 1,951 |
| Neutral | 0.948 | 0.948 | 0.948 | 11,641 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 170 | 3 | 66 | 41 |
| Hate_speech | 5 | 278 | 196 | 64 |
| Harassment | 26 | 64 | 1,361 | 500 |
| Neutral | 193 | 47 | 364 | 11,037 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 11,964 | 0.6562 | 0.367 | 0.401 | 0.681 | 0.974 |
| roman_urdu | 847 | 0.7735 | – | 0.805 | 0.643 | 0.873 |
| urdu_script | 1,604 | 0.7016 | 0.787 | – | 0.800 | 0.741 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 514 | 0.5482 |
| s3_wiki_aggression | 11,450 | 0.8519 |
| s4_farah_zenodo | 1,139 | 0.6991 |
| s5_rizwan | 847 | 0.7735 |
| s9_amjad_threat | 465 | 0.5457 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **60.8%**. Predicted: {'Harassment': 150, 'Neutral': 114, 'Hate_speech': 22, 'Threat': 5}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1516 |
| Expected calibration error, top label (0 = perfect) | 0.0232 |
| Mean confidence | 0.8803 |
| Rows below low_confidence threshold 0.5 | 824 (5.7%) |
| Accuracy below threshold | 0.4345 |
| Accuracy at or above threshold | 0.9188 |

## Comparison with `svm_v3_no_s1.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.6169 | 0.6846 |
| Threat F1 | 0.522 | 0.504 |
| Hate_speech F1 | 0.319 | 0.595 |
| Harassment F1 | 0.677 | 0.691 |
| Neutral F1 | 0.950 | 0.948 |
| Hard-negative false-alarm rate | 51.9% | 60.8% |

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.6877 | 349.7 |
| 0.3 | 0.6838 | 328.8 |
| 1.0 | 0.6704 | 340.1 |
| 3.0 | 0.6519 | 513.2 |

## Top features per class (what the model relies on)

- **Harassment**: `char__uck`, `char__ck`, `word__bharwe`, `word__idiot`, `char__fuc`, `word__moron`, `word__you`, `word__bhaunk`, `char__fuck`, `word__bc`, `char__uc`, `char__shit`, `word__charsi`, `char__ a `, `word__hell`
- **Hate_speech**: `word__halala`, `word__gay`, `word__hijra`, `char__""`, `word__khusray`, `word__randi`, `char__ " `, `char__.1`, `word__yahodi`, `char__" `, `word__jew`, `char__ "`, `char__gg`, `word__yahoodi`, `char__di `
- **Neutral**: `char__ :`, `word__thank you`, `word__thank`, `word__دل`, `char__) `, `char__ w`, `char__on`, `char__re`, `char__ ``, `char__ed`, `char__ (`, `word__but`, `char__? `, `char__ ` `, `char__in`
- **Threat**: `char__ے `, `word__die`, `word__mar`, `word__kill`, `char__ ک`, `char__ mar`, `word__اب`, `char__ k`, `char__و `, `word__tor`, `word__تمہ قتل`, `char__i `, `char__ die`, `word__مریں`, `word__maar`

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
- No urdu_script test rows for Hate_speech: its score in that language is not measured.
