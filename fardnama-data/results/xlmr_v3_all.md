# Transformer classifier — xlmr, dataset v3, config `all`

Base model: `xlm-roberta-base`. Excluded sources: none. Rows: train 121,265, val 14,554, test 14,556.
Fine-tuning: 3 epochs, lr 2e-05, batch 32, max 128 tokens, class weights `sqrt` (Threat 2.61, Hate_speech 4.95, Harassment 1.29, Neutral 0.56), seed 42. Best val epoch: **3**. Temperature (fitted on val): **1.4507**; labels are the argmax of the logits.

## Test macro-F1: **0.7544**

| Class | Precision | Recall | F1 | Test rows |
|---|---|---|---|---|
| Threat | 0.496 | 0.689 | 0.577 | 280 |
| Hate_speech | 0.623 | 0.832 | 0.713 | 149 |
| Harassment | 0.751 | 0.804 | 0.776 | 2,254 |
| Neutral | 0.965 | 0.939 | 0.952 | 11,873 |

## Confusion matrix (rows = true, columns = predicted)

| true \ pred | Threat | Hate_speech | Harassment | Neutral |
|---|---|---|---|---|
| Threat | 193 | 0 | 55 | 32 |
| Hate_speech | 4 | 124 | 13 | 8 |
| Harassment | 27 | 47 | 1,812 | 368 |
| Neutral | 165 | 28 | 534 | 11,146 |

## By language

| Language | Test rows | Macro-F1 | Threat recall | Hate_speech recall | Harassment recall | Neutral recall |
|---|---|---|---|---|---|---|
| english | 11,633 | 0.7905 | 0.542 | – | 0.813 | 0.959 |
| roman_urdu | 1,319 | 0.8244 | – | 0.832 | 0.802 | 0.902 |
| urdu_script | 1,604 | 0.7166 | 0.800 | – | 0.768 | 0.774 |

## By source

| Source | Test rows | Macro-F1 |
|---|---|---|
| s10_jigsaw_threat | 120 | 0.7027 |
| s1_roman_urdu_abuse | 472 | 0.9979 |
| s3_wiki_aggression | 11,513 | 0.8721 |
| s4_farah_zenodo | 1,139 | 0.6684 |
| s5_rizwan | 847 | 0.744 |
| s9_amjad_threat | 465 | 0.6131 |

## Hard negatives (casual profanity, should stay Neutral)

291 held-out rows. False-alarm rate: **58.8%**. Predicted: {'Harassment': 137, 'Neutral': 120, 'Hate_speech': 30, 'Threat': 4}

## Calibration quality (test set, after temperature scaling)

| Measure | Value |
|---|---|
| Brier score (0 = perfect) | 0.1271 |
| Expected calibration error, top label (0 = perfect) | 0.0153 |
| Same, before temperature scaling | 0.0449 |
| Mean confidence | 0.9273 |
| Rows below low_confidence threshold 0.5 | 84 (0.6%) |
| Accuracy below threshold | 0.4405 |
| Accuracy at or above threshold | 0.9147 |

## Comparison with the SVM (`svm_v3_all`)

Same test rows.

| Measure | SVM | This model |
|---|---|---|
| Test macro-F1 | 0.7377 | 0.7544 |
| Threat F1 | 0.5052 | 0.577 |
| Hate_speech F1 | 0.7305 | 0.7126 |
| Harassment F1 | 0.7641 | 0.7763 |
| Neutral F1 | 0.9511 | 0.9516 |
| english macro-F1 | 0.7166 | 0.7905 |
| roman_urdu macro-F1 | 0.8313 | 0.8244 |
| urdu_script macro-F1 | 0.7048 | 0.7166 |
| Hard-negative false-alarm rate | 0.6014 | 0.5876 |
| Calibration error (ECE) | 0.0125 | 0.0153 |

## CPU speed (one text at a time)

100 test texts, 2 CPU threads, on the training machine's CPU (x86_64), not the Oracle VM: median **82.2 ms**, 90th percentile 143.5 ms per text.

## Training history

| Epoch | Train loss | Val macro-F1 | Minutes |
|---|---|---|---|
| 1 | 0.5025 | 0.725 | 12.9 |
| 2 | 0.3153 | 0.76 | 12.9 |
| 3 | 0.2391 | 0.7685 | 12.9 |

## Notes for the report

- No roman_urdu test rows for Threat: its score in that language is not measured.
- Hate_speech test rows are all roman_urdu, so it is not measured in english / urdu_script; check the per-language errors for a language shortcut instead of real meaning.
