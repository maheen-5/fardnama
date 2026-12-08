# SVM + TF-IDF baseline — dataset v4, config `all`

Excluded sources: none. Rows: train 121,999, val 14,884, test 14,887.
Features: word 1-2 grams + char 2-5 grams (TF-IDF). Model: LinearSVC, class_weight=balanced, C=0.1 (chosen on val). Probabilities: CalibratedClassifierCV (method=sigmoid) fitted on val on top of the frozen SVM; labels still come from the SVM.

## Test macro-F1: **0.6902**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.429 | 0.611 | 0.504 | 280 |
| Hate_speech | 0.698 | 0.512 | 0.591 | 543 |
| Harassment | 0.720 | 0.716 | 0.718 | 2,195 |
| Neutral | 0.947 | 0.950 | 0.948 | 11,869 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 171 | 3 | 66 | 40 |
| Hate_speech | 6 | 278 | 191 | 68 |
| Harassment | 28 | 68 | 1,571 | 528 |
| Neutral | 194 | 49 | 353 | 11,273 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 11,964 | 0.6548 | 0.375 | 0.406 | 0.662 | 0.976 |
| roman_urdu | 1,319 | 0.8306 | – | 0.792 | 0.822 | 0.906 |
| urdu_script | 1,604 | 0.7013 | 0.787 | – | 0.794 | 0.742 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 514 | 0.5551 |
| s1_roman_urdu_abuse | 472 | 0.9979 |
| s3_wiki_aggression | 11,450 | 0.8468 |
| s4_farah_zenodo | 1,139 | 0.6993 |
| s5_rizwan | 847 | 0.7575 |
| s9_amjad_threat | 465 | 0.5436 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **61.2%**. Predicted: {'Harassment': 151, 'Neutral': 113, 'Hate_speech': 23, 'Threat': 4}

## Calibration quality (test set)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1473 |
| Expected calibration error, top label (0 = perfect) | 0.0221 |
| Mean confidence | 0.8854 |
| Rows below low_confidence threshold 0.5 | 743 (5.0%) |
| Accuracy below threshold | 0.4051 |
| Accuracy at or above threshold | 0.9186 |

## Comparison with `svm_v3_all.joblib` on the same rows

| Measure | Earlier model | This model |
|---|---|---|
| Test macro-F1 | 0.6231 | 0.6902 |
| Threat F1 | 0.502 | 0.504 |
| Hate_speech F1 | 0.335 | 0.591 |
| Harassment F1 | 0.706 | 0.718 |
| Neutral F1 | 0.949 | 0.948 |
| Hard-negative false-alarm rate | 60.1% | 61.2% |

## C tuning on validation

| C | Val macro-F1 | Seconds |
|---|---|---|
| 0.1 | 0.6992 | 234.4 |
| 0.3 | 0.6927 | 249.8 |
| 1.0 | 0.6768 | 269.5 |
| 3.0 | 0.658 | 302.3 |

## Top features per class (what the model relies on)

- **Harassment**: `char__uck`, `char__ck`, `word__bharwe`, `word__idiot`, `char__fuc`, `word__moron`, `word__you`, `char__uc`, `word__bhaunk`, `char__fuck`, `word__bc`, `char__shit`, `word__charsi`, `word__koi sense`, `word__hell`
- **Hate_speech**: `word__halala`, `word__gay`, `word__hijra`, `char__""`, `word__khusray`, `word__randi`, `char__ " `, `char__.1`, `word__yahodi`, `word__jew`, `char__" `, `char__ "`, `char__gg`, `word__yahoodi`, `char__di `
- **Neutral**: `char__ :`, `char__ w`, `char__on`, `word__دل`, `word__thank you`, `word__thank`, `char__re`, `char__ ``, `char__ (`, `char__ed`, `char__? `, `char__t `, `word__for your`, `word__but`, `word__cool`
- **Threat**: `char__ے `, `word__die`, `word__mar`, `word__kill`, `char__ ک`, `char__ mar`, `char__ k`, `word__اب`, `char__و `, `word__تمہ قتل`, `word__tor`, `char__i `, `char__ die`, `word__مریں`, `word__maar`

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
- No urdu_script test rows for Hate_speech: its score in that language is not measured.
