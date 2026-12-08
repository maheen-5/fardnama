# SVM + TF-IDF baseline — dataset v6, config `no_s1`

Excluded sources: s1_roman_urdu_abuse. Rows: train 123,122, val 15,004, test 15,010.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.1 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.7254**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.652 | 0.734 | 0.691 | 560 |
| Hate_speech | 0.701 | 0.487 | 0.574 | 559 |
| Harassment | 0.680 | 0.694 | 0.687 | 1,943 |
| Neutral | 0.947 | 0.952 | 0.949 | 11,948 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 411 | 6 | 59 | 84 |
| Hate_speech | 22 | 272 | 204 | 61 |
| Harassment | 38 | 63 | 1,348 | 494 |
| Neutral | 159 | 47 | 370 | 11,372 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 12,559 | 0.7182 | 0.726 | 0.371 | 0.677 | 0.971 |
| roman_urdu | 847 | 0.774 | – | 0.812 | 0.652 | 0.859 |
| urdu_script | 1,604 | 0.6616 | 0.757 | 0.312 | 0.789 | 0.809 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 514 | 0.5731 |
| s12_civil_comments | 595 | 0.892 |
| s3_wiki_aggression | 11,450 | 0.85 |
| s4_farah_zenodo | 1,139 | 0.6991 |
| s5_rizwan | 847 | 0.774 |
| s9_amjad_threat | 465 | 0.4315 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **62.9%**. Predicted: {'Harassment': 159, 'Neutral': 108, 'Hate_speech': 21, 'Threat': 3}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1541 |
| Expected calibration error, top label (0 = perfect) | 0.0203 |
| Mean confidence | 0.8812 |
| Rows below low_confidence threshold 0.5 | 812 (5.4%) |
| Accuracy below threshold | 0.4544 |
| Accuracy at or above threshold | 0.918 |

## Comparison with `svm_v4_no_s1.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.6416 | 0.7254 |
| Threat F1 | 0.375 | 0.691 |
| Hate_speech F1 | 0.571 | 0.574 |
| Harassment F1 | 0.681 | 0.687 |
| Neutral F1 | 0.940 | 0.949 |
| Hard-negative false-alarm rate | 60.8% | 62.9% |

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.7356 | 216.7 |
| 0.3 | 0.7306 | 204.6 |
| 1.0 | 0.7196 | 357.9 |
| 3.0 | 0.7062 | 511.3 |

## Top features per class (what the model relies on)

- **Harassment**: `char__uck`, `char__ck`, `char__fuc`, `word__bharwe`, `word__idiot`, `word__moron`, `word__you`, `char__fuck`, `word__bhaunk`, `word__bc`, `char__shit`, `char__uc`, `word__charsi`, `word__ahmaq`, `word__hell`
- **Hate_speech**: `char__""`, `word__halala`, `word__hijra`, `word__gay`, `char__ " `, `word__khusray`, `word__randi`, `char__.1`, `word__yahodi`, `word__رنڈی`, `word__jew`, `word__yahoodi`, `char__gg`, `char__ ""`, `char__di `
- **Neutral**: `char__ :`, `char__ ``, `char__) `, `word__but`, `word__دل`, `word__thank`, `word__thank you`, `char__ (`, `char__::`, `char__ *`, `char__ ` `, `char__on`, `char__ed`, `char__: `, `char__re`
- **Threat**: `word__die`, `char__ے `, `word__kill`, `word__shoot`, `char__kill`, `char__ kill`, `word__fire`, `word__hang`, `char__ kil`, `word__killing`, `word__mar`, `char__kil`, `char__ "`, `word__shot`, `word__burn`

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
