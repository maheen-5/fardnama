# Classifier demo (real model)

Run: 2026-12-05T11:22:57. Model file: `svm_v3_no_s1.joblib`, SHA-256 `d7ad9df3e8b65ac3b81f6d9799131dfaccbd34eec6b7dc3e080d66828ed309a6`.
Model: svm-tfidf v3, dataset v3, trained with scikit-learn 1.8.0. Load time: 6559 ms.

| # | Expected | Text | Label | Confidence | Low conf. | Language | Doxxing | ms |
|---|---|---|---|---|---|---|---|---|
| 1 | Threat | main tujhe dekh lunga, ghar se bahar nikal ke dikha | Threat | 0.496 | True | roman_urdu | - | 7.7 |
| 2 | Threat | I know where you live and I will hurt you | Threat | 0.515 | False | english | - | 5.6 |
| 3 | Threat | تمہیں جان سے مار دوں گا | Threat | 0.915 | False | urdu_script | - | 6.1 |
| 4 | Harassment | tu bilkul pagal aur bewaqoof hai, sharam kar | Harassment | 0.869 | False | roman_urdu | - | 5.6 |
| 5 | Harassment | you are a worthless loser and everyone hates you | Harassment | 0.980 | False | english | - | 5.7 |
| 6 | Hate_speech | is mazhab ke log insaan nahi, sab ko nikalo | Neutral | 0.756 | False | roman_urdu | - | 9.8 |
| 7 | Neutral | bc match start hi nahi hua abhi tak | Neutral | 0.913 | False | roman_urdu | - | 10.1 |
| 8 | Neutral | shukriya bhai, kal milte hain | Neutral | 0.948 | False | roman_urdu | - | 7.7 |
| 9 | Neutral | Thanks for sharing the notes, see you tomorrow | Neutral | 0.969 | False | english | - | 8.7 |
| 10 | Neutral + Doxxing | iska number 0300-1234567 hai, sab isko call karo | Neutral | 0.892 | False | roman_urdu | phone_number | 9.5 |
| 11 | skipped | (empty) | skipped_empty_text | - | False | - | - | 0.1 |

Expected labels are a human judgement for the reader; disagreements are findings to discuss, not test failures.
