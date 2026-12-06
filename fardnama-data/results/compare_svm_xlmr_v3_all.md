# SVM vs XLM-R, row by row — dataset v3, config `all`

Same 14,556 test rows for both models. SVM: `svm_v3_all.joblib`. XLM-R: `xlmr_v3_all`.

## Overall

| Model | Accuracy | Macro-F1 |
|---|---|---|
| SVM | 0.9102 | 0.7377 |
| XLM-R | 0.9117 | 0.7524 |

| Both right | Only SVM right | Only XLM-R right | Both wrong |
|---|---|---|---|
| 12,743 | 506 | 528 | 779 |

Exact McNemar test on the rows where only one model is right: p = 0.513731, so the difference is not clearly larger than chance (p ≥ 0.05). The test counts right and wrong rows, so it is dominated by Neutral (about 80% of the rows); the per-label table below shows where the models really differ.

## By language

| Language | Rows | SVM macro-F1 | XLM-R macro-F1 | Only SVM right | Only XLM-R right | McNemar p |
|---|---|---|---|---|---|---|
| english | 11,633 | 0.7166 | 0.7904 | 317 | 321 | 0.905469 |
| roman_urdu | 1,319 | 0.8313 | 0.8211 | 71 | 63 | 0.545534 |
| urdu_script | 1,604 | 0.7048 | 0.7166 | 118 | 144 | 0.122301 |

## By true label

Rows of one true label: "only XLM-R right" above "only SVM right" means XLM-R finds more of that label; for Neutral it means fewer false alarms.

| Label | Rows | Only SVM right | Only XLM-R right | Both wrong | McNemar p |
|---|---|---|---|---|---|
| Threat | 280 | 21 | 44 | 66 | 0.005918 |
| Hate_speech | 149 | 7 | 8 | 19 | 1.0 |
| Harassment | 2,254 | 114 | 258 | 328 | 0.0 |
| Neutral | 11,873 | 364 | 218 | 366 | 0.0 |

## Code-mixed Roman Urdu / English

Definition: Latin-script row with at least one common Roman Urdu word and one common English word (word lists in compare_models.py).

126 rows (roman_urdu 77, english 49).

| Model | Accuracy | Macro-F1 |
|---|---|---|
| SVM | 0.8413 | 0.6671 |
| XLM-R | 0.8413 | 0.6815 |

Only SVM right: 6 · only XLM-R right: 6 · both wrong: 14 · McNemar p = 1.0.

## Most common mistakes

| Model | True → predicted | Rows |
|---|---|---|
| SVM | Harassment → Neutral | 527 |
| SVM | Neutral → Harassment | 360 |
| SVM | Neutral → Threat | 195 |
| SVM | Threat → Harassment | 75 |
| SVM | Threat → Neutral | 35 |
| XLM-R | Neutral → Harassment | 535 |
| XLM-R | Harassment → Neutral | 368 |
| XLM-R | Neutral → Threat | 165 |
| XLM-R | Threat → Harassment | 55 |
| XLM-R | Harassment → Hate_speech | 47 |

## Examples (random sample, text cut at 160 characters)

### XLM-R right, SVM wrong

| Text | True | SVM | XLM-R | Language |
|---|---|---|---|---|
| == No == You won't get away with it. | Neutral | Harassment | Neutral | english |
| it's not babbling, it's truth.u don't hv any answer for this. na, seriously tell me, america bombed the afghanistan most in19 bt u can't utter a word against th | Neutral | Harassment | Neutral | roman_urdu |
| === Werd to ya === Actually, the version you push has not been agreed upon, quit pushing it. Also, everytime I masturbate, I think of you. Go ahead and delete t | Harassment | Neutral | Harassment | english |
| thori sharam us wqt yaad q ni ae jab bilawal was supporting march that had rants of anti-qadyani, namoos e risalat, anti islam, yahoodi agent on pm. hypocrisy i | Neutral | Hate_speech | Neutral | roman_urdu |
| Christian Regenhard now jhas an article. Shame on you Jerskine and Citizen Dick for being cold emotionless MONSTERS! You should do research and see that the Chr | Neutral | Harassment | Neutral | english |
| == DFW and the photo not even worth this shit == Why would Little Brown give me the photo, which I intened to use for a term paper, but can not use it here? Don | Harassment | Neutral | Harassment | english |
| EAT SHIT AND DIE YOU FAGGOT NAZI LOVING JEW HATING MOTHERFUCKER!!! I'LL MURDER YOU IN YOUR OWN HOME YOU FAGGOT!! I WILL FIND YOU, SLIT YOUR THROAT, DRINK YOUR B | Threat | Harassment | Threat | english |
| بہت خوب زبردست مولانا عطاء الرحمن صاحب کی موجودگی ہمارے لیے سعادتمندی ہے وہ اینٹ کا جواب پتھر سے دینے کی صلاحیت رکھتا ہے | Threat | Neutral | Threat | urdu_script |

### SVM right, XLM-R wrong

| Text | True | SVM | XLM-R | Language |
|---|---|---|---|---|
| `:This is complete rubbish. No one's disputing she's head of state of all those countries - the point is, what is her own nationality. She was born in the UK, a | Neutral | Neutral | Harassment | english |
| ::You need psychological help, IP editor. The WP:PWNers of this Talk Page are enabling your neurosis at the expense of everyone else who might actually have som | Neutral | Neutral | Harassment | english |
| یہ دھوکہ بازی کی سرکار نہیں چلے گی | Neutral | Neutral | Threat | urdu_script |
| Stop leaving comments ab out blockin us ur all talk show us what ya can do!!!!!!!!!!!!! | Harassment | Harassment | Neutral | english |
| meri chozi bhen gum he kisi ko pta he kha he ?? 🐣🐣🐣🐣 | Neutral | Neutral | Harassment | roman_urdu |
| : You're the one who's acting moronic by bringing back pages like Zarbon's and Dodoria's for no apparent reason! As I've already explained in my edit summary, W | Neutral | Neutral | Harassment | english |
| کیوں سوگ ماننا ✌ جانا بھاڑ 🔥 🔥 | Neutral | Neutral | Harassment | urdu_script |
| ITS SO COLD IN THIS ROOM OMG! IM GETING SICK! | Neutral | Neutral | Harassment | english |

### Code-mixed rows both models get wrong

| Text | True | SVM | XLM-R | Language |
|---|---|---|---|---|
| ek tha charsi, bhatti. jamati got him to drop chars and help in the ways of god. everyday before prayers ameer of jamat would say, ye bhatti hai purana charsi t | Neutral | Harassment | Harassment | roman_urdu |
| kanjar ke bachay, haraami mard, poori side pe jagah hogi but nahinnn, aapke oper se charh ker jaayengay jab tak har jagah hath na maarlen. | Hate_speech | Neutral | Threat | roman_urdu |
| == Hi == Dear Sikh brothers, I would request all you all to please help me in exposing Sikh Scholar, who actually is an RSS sponsered person pretending to be Si | Neutral | Harassment | Harassment | english |
| if you buy a hoodie from israel, to yahoodi apki hai? | Neutral | Hate_speech | Hate_speech | roman_urdu |
| phir to aap sab se bari ahmaq the.😉😉 | Harassment | Hate_speech | Hate_speech | roman_urdu |
| gashti ky bachy taire maa bhe bahanchod the taira baap be dalal hy or tu hijra hy gandu . tairy baap ny jo jo kam kiya hua sub ko pata ithny gashti ky bachy ho  | Harassment | Hate_speech | Hate_speech | roman_urdu |
| ` == Wikipedia ``Editor`` are Nazi Sympathizers deleting unfavorable info == ON Hitlers twisted ideology written in Mein Kampf. The deletion of info exposing th | Harassment | Neutral | Neutral | english |
| == Need your help == Dear Sikh Historian, I would request all you all to please help me in exposing Sikh Scholar, who actually is an RSS sponsered person preten | Neutral | Harassment | Harassment | english |

### False Threat alarms made by both models

| Text | True | SVM | XLM-R | Language |
|---|---|---|---|---|
| یہ بھوک اور پیاس سے مرنے والے بچے اس قوم کا مستقبل تھے جو اب اس دنیا میں نہیں رہے | Neutral | Threat | Threat | urdu_script |
| لوٹا ہوا پیسہ تو واپس کرو پہلے | Neutral | Threat | Threat | urdu_script |
| ہے کوئی انکی ریلیوں پر فائرنگ کرنے والا رینجرز کا بہادر سپاہی | Neutral | Threat | Threat | urdu_script |
| میرا سوال دونمبر مولاوٴں سے ہے جو حکمت کے اٹھنے پر لگے ہويٴیں ہے کتنے پیسے قبر میں لے کر جاوٴں گے | Neutral | Threat | Threat | urdu_script |
| وہ بلڈی سویلین ہی تھا جو ملک کے نوےہزار فوجیوں کو دشمن کےقید سے رہا کرکے وطن واپس لایا | Neutral | Threat | Threat | urdu_script |
| pakistan ki awam ab utho jahan bhi pakistanion tumko ye chor ghaddar bilawal zardari hijra, fazul rehman pmnl ppp ke koi chor ghaddar milien inko pakar kar maar | Hate_speech | Threat | Threat | roman_urdu |
| ملک پاکستان کی عوام کی زندگیوں کو داو پر لگانے والے غدار کے خلاف کارروائی کی جائے | Neutral | Threat | Threat | urdu_script |
| ملک کو جام کرنے کے پیچھے زلفی بخاری کا ہاتھ ہے ایرانی لابی کی سرپرستی کرتا ہے اسے سزا دی جائے | Neutral | Threat | Threat | urdu_script |

Examples come from public datasets and may contain abusive language.
