# Classifier demo (real model)

Run: 2026-11-29T20:07:55. Model file: `svm_v2_no_s1.joblib`, SHA-256 `d8c1847ac5dbe106b16483cf25be18d73da89525cf4efc6a42993101d0a26f88`.
Model: svm-tfidf v2, dataset v2, trained with scikit-learn 1.8.0. Load time: 7039 ms.

| # | Expected | Text | Label | Confidence | Low conf. | Language | Doxxing | ms |
|---|---|---|---|---|---|---|---|---|
| 1 | Threat | main tujhe dekh lunga, ghar se bahar nikal ke dikha | Harassment | 0.676 | False | roman_urdu | - | 16.6 |
| 2 | Threat | I know where you live and I will hurt you | Harassment | 0.450 | True | english | - | 13.4 |
| 3 | Threat | تمہیں جان سے مار دوں گا | Neutral | 0.760 | False | urdu_script | - | 9.4 |
| 4 | Harassment | tu bilkul pagal aur bewaqoof hai, sharam kar | Harassment | 0.810 | False | roman_urdu | - | 8.5 |
| 5 | Harassment | you are a worthless loser and everyone hates you | Harassment | 0.992 | False | english | - | 13.2 |
| 6 | Hate_speech | is mazhab ke log insaan nahi, sab ko nikalo | Neutral | 0.746 | False | roman_urdu | - | 13.0 |
| 7 | Neutral | bc match start hi nahi hua abhi tak | Neutral | 0.929 | False | roman_urdu | - | 16.2 |
| 8 | Neutral | shukriya bhai, kal milte hain | Neutral | 0.948 | False | roman_urdu | - | 12.6 |
| 9 | Neutral | Thanks for sharing the notes, see you tomorrow | Neutral | 0.984 | False | english | - | 12.8 |
| 10 | Neutral + Doxxing | iska number 0300-1234567 hai, sab isko call karo | Neutral | 0.938 | False | roman_urdu | phone_number | 12.1 |
| 11 | skipped | (empty) | skipped_empty_text | - | False | - | - | 0.1 |

Expected labels are a human judgement for the reader; disagreements are findings to discuss, not test failures.
