# SVM + TF-IDF baseline — dataset v2, config `all`

Excluded sources: none. Rows: train 112,175, val 13,986, test 13,986.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.3 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.7763**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 1.000 | 0.444 | 0.615 | 9 |
| Hate_speech | 0.743 | 0.738 | 0.741 | 149 |
| Harassment | 0.810 | 0.769 | 0.789 | 2,268 |
| Neutral | 0.955 | 0.965 | 0.960 | 11,560 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 4 | 0 | 2 | 3 |
| Hate_speech | 0 | 110 | 23 | 16 |
| Harassment | 0 | 19 | 1,745 | 504 |
| Neutral | 0 | 19 | 385 | 11,156 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 11,528 | 0.8662 | – | – | 0.734 | 0.973 |
| roman_urdu | 1,319 | 0.847 | – | 0.738 | 0.857 | 0.937 |
| urdu_script | 1,139 | 0.7645 | 0.444 | – | 0.806 | 0.888 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s1_roman_urdu_abuse | 472 | 0.9979 |
| s3_wiki_aggression | 11,528 | 0.8662 |
| s4_farah_zenodo | 1,139 | 0.7645 |
| s5_rizwan | 847 | 0.7855 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **51.9%**. Predicted: {'Neutral': 140, 'Harassment': 133, 'Hate_speech': 18}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1014 |
| Expected calibration error, top label (0 = perfect) | 0.0058 |
| Mean confidence | 0.9315 |
| Rows below low_confidence threshold 0.5 | 278 (2.0%) |
| Accuracy below threshold | 0.4748 |
| Accuracy at or above threshold | 0.9398 |

## Comparison with `svm_v1_all.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.7729 | 0.7763 |
| Threat F1 | 0.615 | 0.615 |
| Hate_speech F1 | 0.736 | 0.741 |
| Harassment F1 | 0.781 | 0.789 |
| Neutral F1 | 0.958 | 0.960 |
| Hard-negative false-alarm rate | 73.5% | 51.9% |

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.7219 | 254.5 |
| 0.3 | 0.739 | 274.8 |
| 1.0 | 0.737 | 284.4 |
| 3.0 | 0.7382 | 424.8 |

## Top features per class (what the model relies on)

- **Harassment**: `word__ass`, `char__uck`, `char__fuc`, `char__fuck`, `word__fuck`, `word__shit`, `word__idiot`, `char__shit`, `char__ fuc`, `word__bitch`, `word__cunt`, `word__you`, `word__moron`, `word__لن`, `word__penis`
- **Hate_speech**: `word__halala`, `word__khusray`, `word__randi`, `word__hijra`, `word__yahodi`, `word__yahoodi`, `char__ rand`, `char__di `, `word__kaafir`, `word__athiest`, `char__ hij`, `word__ghasti`, `word__kanjeri`, `char__ ran`, `char__hij`
- **Neutral**: `char__ :`, `word__دل`, `word__thank you`, `word__thank`, `char__on`, `char__ w`, `word__for your`, `char__re`, `char__ou`, `word__cool`, `word__ووٹ`, `word__but`, `word__thi`, `word__محبت`, `word__luck`
- **Threat**: `word__تمہ`, `word__باعزت`, `word__آنکھ نکلنا`, `word__تمہ قتل`, `word__نہ ھو`, `word__گی`, `word__رکھنا دینا`, `word__تباہ`, `word__اگر عمران`, `word__اگر`, `word__پنگا`, `word__بندا`, `word__سر`, `word__استعفی دو`, `word__قریب`

## Notes for the report

- Threat has very few test rows, so its recall moves a lot with each prediction.
- Hate speech exists only in Roman Urdu and Threat only in Urdu script: check the by-language table and the top features for a language shortcut instead of real meaning.
