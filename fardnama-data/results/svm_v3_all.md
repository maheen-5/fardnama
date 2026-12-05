# SVM + TF-IDF baseline — dataset v3, config `all`

Excluded sources: none. Rows: train 121,265, val 14,554, test 14,556.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.1 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.7377**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.433 | 0.607 | 0.505 | 280 |
| Hate_speech | 0.659 | 0.819 | 0.731 | 149 |
| Harassment | 0.790 | 0.740 | 0.764 | 2,254 |
| Neutral | 0.951 | 0.951 | 0.951 | 11,873 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 170 | 0 | 75 | 35 |
| Hate_speech | 3 | 122 | 9 | 15 |
| Harassment | 25 | 34 | 1,668 | 527 |
| Neutral | 195 | 29 | 360 | 11,289 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 11,633 | 0.7166 | 0.333 | – | 0.705 | 0.977 |
| roman_urdu | 1,319 | 0.8313 | – | 0.819 | 0.811 | 0.906 |
| urdu_script | 1,604 | 0.7048 | 0.812 | – | 0.794 | 0.741 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 120 | 0.5 |
| s1_roman_urdu_abuse | 472 | 0.9979 |
| s3_wiki_aggression | 11,513 | 0.8626 |
| s4_farah_zenodo | 1,139 | 0.7005 |
| s5_rizwan | 847 | 0.7551 |
| s9_amjad_threat | 465 | 0.5455 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **60.1%**. Predicted: {'Harassment': 149, 'Neutral': 116, 'Hate_speech': 21, 'Threat': 5}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1241 |
| Expected calibration error, top label (0 = perfect) | 0.0125 |
| Mean confidence | 0.9063 |
| Rows below low_confidence threshold 0.5 | 631 (4.3%) |
| Accuracy below threshold | 0.4231 |
| Accuracy at or above threshold | 0.9323 |

## Comparison with `svm_v2_all.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.6198 | 0.7377 |
| Threat F1 | 0.049 | 0.505 |
| Hate_speech F1 | 0.741 | 0.731 |
| Harassment F1 | 0.738 | 0.764 |
| Neutral F1 | 0.952 | 0.951 |
| Hard-negative false-alarm rate | 51.9% | 60.1% |

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.7474 | 384.0 |
| 0.3 | 0.7448 | 345.4 |
| 1.0 | 0.7301 | 329.9 |
| 3.0 | 0.7136 | 435.4 |

## Top features per class (what the model relies on)

- **Harassment**: `char__uck`, `word__ass`, `char__fuc`, `word__idiot`, `word__shit`, `char__fuck`, `char__ck`, `word__moron`, `word__bharwe`, `char__shit`, `word__you`, `word__fuck`, `char__uc`, `word__bhaunk`, `word__hell`
- **Hate_speech**: `word__halala`, `word__hijra`, `word__khusray`, `word__randi`, `word__yahodi`, `word__yahoodi`, `char__di `, `char__ rand`, `word__kaafir`, `word__ghasti`, `word__gashti`, `char__rand`, `char__ ran`, `word__kanjeri`, `word__rundi`
- **Neutral**: `char__ :`, `char__on`, `word__thank you`, `char__ w`, `word__دل`, `word__thank`, `char__re`, `char__? `, `char__ (`, `char__t `, `char__ed`, `char__ ``, `word__but`, `word__cool`, `word__for your`
- **Threat**: `char__ے `, `word__die`, `word__mar`, `word__kill`, `char__ ک`, `char__ mar`, `word__اب`, `char__ k`, `word__تمہ قتل`, `char__و `, `word__tor`, `char__i `, `char__ die`, `word__مریں`, `word__maar`

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
- Hate_speech test rows are all roman_urdu, so it is not measured in english / urdu_script; check the top features for a language shortcut instead of real meaning.
