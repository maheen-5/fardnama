"""Best-effort language guess for classification results (docs/interfaces.md, `language`).

Returns one of the three languages in dataset v1/v2 ("english", "roman_urdu",
"urdu_script") or None when the text gives too little to decide.

How it decides
  1. Urdu script: at least half of the letters are Arabic-script letters.
  2. Otherwise the text is Latin script, and Roman Urdu and English are told apart by
     counting common function words from each language. Words that are common in BOTH
     (to, me, main, is, us, hi, or, do, he, the ...) are left out of both lists on purpose,
     because they would vote for the wrong side half the time.
  3. A tie, including no known words at all, gives None.

Known limits (a reviewer should not treat this as a finding)
  - Code-mixed text gets the language with more function words; it is not split.
  - Very short texts ("ok", "lol") usually give None.
  - It is used for reporting and per-language error analysis only. The classifier itself
    does not use it.

Pure function: no I/O, no state.
"""
from __future__ import annotations

import re
from typing import Optional

# Arabic-script blocks used for Urdu: Arabic, Arabic Supplement, Arabic Extended-A,
# Arabic Presentation Forms-A and -B.
_URDU_LETTER = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_URDU_DIGITS_AND_MARKS = re.compile(r"[ؐ-ًؚ-ٟ٠-٩۰-۹]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
_LATIN_WORD = re.compile(r"[a-z]+")

MIN_LETTERS = 3

ROMAN_URDU_WORDS = frozenset("""
hai hain hy hn nahi nahin nhi nai kya kia kyun kyu kiyun kaise kese kaisay kab kahan kidhar
mein mai mujhe mujhy mujhay tujhe tujhy tujhay tum tu aap ap apna apni apne hum ham humein
yeh ye woh wo voh unka unki inka inki kar karo karna karta karti kr krna krta raha rahi rahe
tha thi thay bhi se sy ko ka ki ke ky aur ab abhi phir fir kuch sab bhai yaar yar bohat bahut
bht acha accha achha theek thik mat wala wali walay gaya gayi gya diya liya dena lena hoga
hogi hogay sakta sakti sakte chahiye chahye kyunke kyunki lekin magar jab tab agar pehle
baad saath sath dekho dekh bata batao samjha samjhi aaj kal log larki larka ghar baat pata
maar mar dunga dungi dalunga karunga karungi warna wese waise bilkul zaroor jaldi tera teri
tere mera meri mere hamara hamari tumhara tumhari
""".split())

ENGLISH_WORDS = frozenset("""
the and you your are was were have has been this that with for not but what why how will
would can could should they them their there from about just like know think it its of on
an be does did my we our she his her if all yes people because really very also which who
when where get got one at by am being than then these those only into out up some any
more most other such own same too don doesn isn wasn won
""".split())


def guess_language(text: Optional[str]) -> Optional[str]:
    """Return "english", "roman_urdu", "urdu_script", or None if unsure."""
    if not text:
        return None
    urdu = len(_URDU_LETTER.findall(text)) - len(_URDU_DIGITS_AND_MARKS.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    letters = urdu + latin
    if letters < MIN_LETTERS:
        return None
    if urdu / letters >= 0.5:
        return "urdu_script"

    words = _LATIN_WORD.findall(text.lower())
    roman_urdu = sum(w in ROMAN_URDU_WORDS for w in words)
    english = sum(w in ENGLISH_WORDS for w in words)
    if roman_urdu == english:
        return None
    return "roman_urdu" if roman_urdu > english else "english"
