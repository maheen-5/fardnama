# SVM + TF-IDF baseline — dataset v6, config `no_s1`

Excluded sources: s1_roman_urdu_abuse. Rows: train 123,122, val 15,004, test 15,010.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight (sqrt-dampened balanced) = {Neutral=1.00, Harassment=2.47, Threat=3.86, Hate_speech=6.24}, C=0.1 (no C kept hard_neg_val FPR under 20%; used max(val_macro_f1 - 0.25*FPR)). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.7095**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.733 | 0.643 | 0.685 | 560 |
| Hate_speech | 0.759 | 0.406 | 0.529 | 559 |
| Harassment | 0.713 | 0.638 | 0.674 | 1,943 |
| Neutral | 0.930 | 0.971 | 0.950 | 11,948 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 360 | 6 | 57 | 137 |
| Hate_speech | 16 | 227 | 220 | 96 |
| Harassment | 26 | 35 | 1,240 | 642 |
| Neutral | 89 | 31 | 222 | 11,606 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 12,559 | 0.6982 | 0.661 | 0.310 | 0.624 | 0.982 |
| roman_urdu | 847 | 0.7643 | – | 0.691 | 0.605 | 0.928 |
| urdu_script | 1,604 | 0.606 | 0.590 | 0.125 | 0.718 | 0.895 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 514 | 0.5385 |
| s12_civil_comments | 595 | 0.8602 |
| s3_wiki_aggression | 11,450 | 0.8431 |
| s4_farah_zenodo | 1,139 | 0.6884 |
| s5_rizwan | 847 | 0.7643 |
| s9_amjad_threat | 465 | 0.344 |

## Hard negatives (casual profanity, should stay Neutral)

146 held-out rows. False-alarm rate: **46.6%**. Predicted: {'Neutral': 78, 'Harassment': 61, 'Hate_speech': 6, 'Threat': 1}. held-out half of hard_negatives.csv; the other half (hard_neg_val) was used above to help pick C.

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1518 |
| Expected calibration error, top label (0 = perfect) | 0.0182 |
| Mean confidence | 0.8913 |
| Rows below low_confidence threshold 0.5 | 393 (2.6%) |
| Accuracy below threshold | 0.4326 |
| Accuracy at or above threshold | 0.9074 |

## Per-class decision thresholds (tuned on val, to suppress false positives)

Below its threshold, a class's prediction falls back to Neutral instead of that class.

| Class | Threshold |
|---|---|
| Neutral | 0.00 |
| Harassment | 0.05 |
| Hate_speech | 0.40 |
| Threat | 0.40 |

| Measure | Raw (argmax) | Threshold-tuned |
|---|---|---|
| Val macro-F1 | 0.7156 | 0.7194 |
| Val Threat F1 | 0.673 | 0.671 |
| Val Hate_speech F1 | 0.545 | 0.579 |
| Val Harassment F1 | 0.692 | 0.677 |
| Val Neutral F1 | 0.952 | 0.951 |
| Hard-neg-test false-alarm rate (146 rows) | 46.6% | 41.1% |

## Comparison with `svm_v6_no_s1.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.7254 | 0.7095 |
| Threat F1 | 0.691 | 0.685 |
| Hate_speech F1 | 0.574 | 0.529 |
| Harassment F1 | 0.687 | 0.674 |
| Neutral F1 | 0.949 | 0.950 |
| Hard-negative false-alarm rate | 65.1% | 46.6% |

## C tuning on validation

Selection rule: no C kept hard_neg_val FPR under 20%; used max(val_macro_f1 - 0.25*FPR).

| C | Val macro-F1 | Hard-neg-val FPR | Combined score | Seconds |
|---|---|---|---|---|
| 0.005 | 0.5921 | 26.9% | 0.5248 | 372.5 |
| 0.01 | 0.6553 | 35.9% | 0.5657 | 373.0 |
| 0.03 | 0.6944 | 40.0% | 0.5944 | 350.2 |
| 0.05 | 0.7063 | 37.2% | 0.6132 | 386.6 |
| 0.1 | 0.7156 | 38.6% | 0.619 | 397.3 |
| 0.3 | 0.7125 | 37.9% | 0.6176 | 417.0 |
| 1.0 | 0.7101 | 38.6% | 0.6136 | 362.8 |

## Top features per class (what the model relies on)

- **Harassment**: `char__uck`, `char__ck`, `char__fuc`, `word__bharwe`, `word__you`, `word__idiot`, `word__moron`, `word__bc`, `char__fuck`, `word__bhaunk`, `char__shit`, `char__uc`, `char__ا `, `word__ahmaq`, `word__hell`
- **Hate_speech**: `char__""`, `word__halala`, `word__hijra`, `word__gay`, `word__khusray`, `char__ " `, `word__randi`, `char__.1`, `word__yahodi`, `word__jew`, `word__رنڈی`, `word__yahoodi`, `char__di `, `char__ ""`, `char__ rand`
- **Neutral**: `char__ :`, `char__ *`, `word__دل`, `word__but`, `char__) `, `word__thank`, `word__ہیں`, `word__kisi ko`, `char__: `, `char__on`, `char__ ``, `word__thank you`, `word__behan chod`, `word__luck`, `char__ (`
- **Threat**: `word__die`, `word__kill`, `char__ے `, `word__shoot`, `char__kill`, `char__ kill`, `word__fire`, `word__hang`, `char__ kil`, `word__killing`, `word__mar`, `char__kil`, `word__shot`, `char__ "`, `word__burn`

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
