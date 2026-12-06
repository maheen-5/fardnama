"""Tests for the best-effort language guess (app/services/language.py)."""
import pytest

from app.services.language import guess_language


@pytest.mark.parametrize("text, expected", [
    ("You are not welcome here and you know it", "english"),
    ("tum kya kar rahe ho, mujhe batao", "roman_urdu"),
    ("yaar woh bohat acha tha", "roman_urdu"),
    ("تم کیا کر رہے ہو", "urdu_script"),
    ("میں تمہیں دیکھ لوں گا ok", "urdu_script"),
    ("tujhe pata hai kya what you did", "roman_urdu"),   # code-mixed: 4 Roman Urdu vs 3 English
    ("bro this is really bad, you know yaar", "english"),  # code-mixed: 4 English vs 1
])
def test_guess_language(text, expected):
    assert guess_language(text) == expected


@pytest.mark.parametrize("text", [None, "", "ok", "😂😂😂", "0300 1234567", "lol hmm"])
def test_unsure_gives_none(text):
    assert guess_language(text) is None


def test_ambiguous_words_do_not_decide():
    # "to", "me", "main", "is" are common in both languages and are not counted.
    assert guess_language("to me main is") is None
