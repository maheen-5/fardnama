# Transformer classifier — xlmr, dataset v6, config `no_s1`

Base model: `xlm-roberta-base`. Excluded sources: s1_roman_urdu_abuse. Rows: train 123,122, val 15,004, test 15,010.
Fine-tuning: 3 epochs, lr 2e-05, batch 32, max 128 tokens, class weights `sqrt` (Threat 2.16, Hate_speech 3.50, Harassment 1.39, Neutral 0.56), seed 42. Best val epoch: **3**. Temperature (fitted on val): **1.5097**; labels are the argmax of the logits.

## Test macro-F1: **0.7582**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.661 | 0.814 | 0.730 | 560 |
| Hate_speech | 0.686 | 0.610 | 0.646 | 559 |
| Harassment | 0.662 | 0.761 | 0.708 | 1,943 |
| Neutral | 0.964 | 0.935 | 0.949 | 11,948 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 456 | 9 | 43 | 52 |
| Hate_speech | 26 | 341 | 156 | 36 |
| Harassment | 39 | 97 | 1,479 | 328 |
| Neutral | 169 | 50 | 556 | 11,173 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 12,559 | 0.7904 | 0.846 | 0.586 | 0.787 | 0.954 |
| roman_urdu | 847 | 0.7124 | – | 0.738 | 0.533 | 0.857 |
| urdu_script | 1,604 | 0.5355 | 0.722 | 0.000 | 0.798 | 0.793 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 514 | 0.7232 |
| s12_civil_comments | 595 | 0.9366 |
| s3_wiki_aggression | 11,450 | 0.8612 |
| s4_farah_zenodo | 1,139 | 0.516 |
| s5_rizwan | 847 | 0.7124 |
| s9_amjad_threat | 465 | 0.3244 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **69.8%**. Predicted: {'Harassment': 174, 'Neutral': 88, 'Hate_speech': 27, 'Threat': 2}

## Calibration quality (test set, after temperature scaling)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1527 |
| Expected calibration error, top label (0 = perfect) | 0.0111 |
| Same, before temperature scaling | 0.0507 |
| Mean confidence | 0.9068 |
| Rows below low_confidence threshold 0.5 | 202 (1.4%) |
| Accuracy below threshold | 0.4554 |
| Accuracy at or above threshold | 0.902 |

## Comparison with the SVM (`svm_v6_no_s1`)

Same test rows.

| Measure | SVM | This model |
|---|---|---|
| Test macro-F1 | 0.7254 | 0.7582 |
| Threat F1 | 0.6908 | 0.7296 |
| Hate_speech F1 | 0.5744 | 0.6458 |
| Harassment F1 | 0.6871 | 0.7082 |
| Neutral F1 | 0.9493 | 0.9494 |
| english macro-F1 | 0.7182 | 0.7904 |
| roman_urdu macro-F1 | 0.774 | 0.7124 |
| urdu_script macro-F1 | 0.6616 | 0.5355 |
| Hard-negative false-alarm rate | 0.6289 | 0.6976 |
| Calibration error (ECE) | 0.0203 | 0.0111 |

## CPU speed (one text at a time)

100 test texts, 2 CPU threads, on the training machine's CPU (x86_64), not the Oracle VM: median **81.0 ms**, 90th percentile 143.2 ms per text.

## Training history

| Epoch | Train loss | Val macro-F1 | Minutes |
|---|---|---|---|
| 1 | 0.5546 | 0.7308 | 13.3 |
| 2 | 0.3493 | 0.759 | 13.3 |
| 3 | 0.267 | 0.7733 | 13.3 |

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
