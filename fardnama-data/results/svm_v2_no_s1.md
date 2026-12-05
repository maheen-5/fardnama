# SVM + TF-IDF baseline — dataset v2, config `no_s1`

Excluded sources: s1_roman_urdu_abuse. Rows: train 108,538, val 13,511, test 13,514.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.1 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.7716**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 1.000 | 0.444 | 0.615 | 9 |
| Hate_speech | 0.674 | 0.832 | 0.745 | 149 |
| Harassment | 0.794 | 0.740 | 0.766 | 2,024 |
| Neutral | 0.955 | 0.964 | 0.960 | 11,332 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 4 | 0 | 2 | 3 |
| Hate_speech | 0 | 124 | 14 | 11 |
| Harassment | 0 | 29 | 1,498 | 497 |
| Neutral | 0 | 31 | 372 | 10,929 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 11,528 | 0.8706 | – | – | 0.735 | 0.975 |
| roman_urdu | 847 | 0.7815 | – | 0.832 | 0.667 | 0.879 |
| urdu_script | 1,139 | 0.7591 | 0.444 | – | 0.806 | 0.876 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s3_wiki_aggression | 11,528 | 0.8706 |
| s4_farah_zenodo | 1,139 | 0.7591 |
| s5_rizwan | 847 | 0.7815 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **59.8%**. Predicted: {'Harassment': 149, 'Neutral': 117, 'Hate_speech': 25}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1041 |
| Expected calibration error, top label (0 = perfect) | 0.0067 |
| Mean confidence | 0.9276 |
| Rows below low_confidence threshold 0.5 | 329 (2.4%) |
| Accuracy below threshold | 0.5167 |
| Accuracy at or above threshold | 0.9393 |

## Comparison with `svm_v1_no_s1.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.7621 | 0.7716 |
| Threat F1 | 0.571 | 0.615 |
| Hate_speech F1 | 0.750 | 0.745 |
| Harassment F1 | 0.767 | 0.766 |
| Neutral F1 | 0.960 | 0.960 |
| Hard-negative false-alarm rate | 78.7% | 59.8% |

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.7564 | 372.2 |
| 0.3 | 0.756 | 416.7 |
| 1.0 | 0.7326 | 440.6 |
| 3.0 | 0.734 | 510.9 |

## Top features per class (what the model relies on)

- **Harassment**: `word__ass`, `char__uck`, `char__fuc`, `word__fuck`, `char__fuck`, `word__shit`, `word__idiot`, `char__ fuc`, `char__shit`, `char__ fuck`, `word__stupid`, `word__you`, `word__bitch`, `char__ck`, `word__cunt`
- **Hate_speech**: `word__halala`, `word__hijra`, `word__randi`, `word__khusray`, `char__di `, `word__yahodi`, `word__yahoodi`, `char__ rand`, `word__kaafir`, `word__harami`, `char__ ran`, `word__ghasti`, `char__ hij`, `char__rand`, `word__gashti`
- **Neutral**: `char__ :`, `word__thank you`, `word__thank`, `word__دل`, `char__re`, `char__on`, `char__) `, `char__ w`, `word__but`, `char__in`, `char__ ``, `char__e `, `char__? `, `word__thi`, `word__محبت`
- **Threat**: `word__نگا`, `word__تمہ`, `word__آباد پہنچنا`, `word__آنکھ نکلنا`, `word__گی`, `word__اگر`, `word__نہ ھو`, `word__بہت بد`, `word__تمہ قتل`, `word__رکھنا دینا`, `word__عزت ہونا`, `word__باعزت`, `word__پنگا`, `word__غلط`, `word__اگر عمران`

## Notes for the report

- Threat has very few test rows, so its recall moves a lot with each prediction.
- Hate speech exists only in Roman Urdu and Threat only in Urdu script: check the by-language table and the top features for a language shortcut instead of real meaning.
