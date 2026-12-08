"""Language detection decides which tokeniser a text goes through."""
from __future__ import annotations

import pytest

from ada.lang import detect, dominant, matches, shares

ARABIC = "يستحق الموظف إجازة سنوية مدفوعة الأجر مقدارها ثلاثون يوماً"
ENGLISH = "An employee earns paid annual leave of thirty days for each year"


@pytest.mark.parametrize(
    "text, expected",
    [
        (ARABIC, "ar"),
        (ENGLISH, "en"),
        ("٢٠٢٦", "unknown"),          # digits alone say nothing about language
        ("", "unknown"),
        ("1234 (30) - 5% :: ---", "unknown"),
    ],
)
def test_detect(text: str, expected: str) -> None:
    assert detect(text) == expected


def test_a_page_with_both_scripts_is_mixed() -> None:
    assert detect(ARABIC + " " + ENGLISH) == "mixed"


def test_dominant_always_picks_one_language() -> None:
    assert dominant(ARABIC + " " + ENGLISH) in {"ar", "en"}
    assert dominant(ARABIC) == "ar"
    assert dominant(ENGLISH) == "en"
    assert dominant("") == "ar"


def test_shares_ignore_digits_and_punctuation() -> None:
    arabic, latin = shares(ARABIC)
    assert arabic == 1.0 and latin == 0.0


def test_matches_lets_a_mixed_chunk_answer_either_language() -> None:
    assert matches("ar", "ar")
    assert not matches("ar", "en")
    assert matches("mixed", "en")
    assert matches("en", "mixed")
