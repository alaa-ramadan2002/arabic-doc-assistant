"""The Arabic normalisation is the part that has to be exactly right."""
from __future__ import annotations

import pytest

from ada.normalize import (
    content_tokens,
    normalize,
    normalize_with_offsets,
    original_span,
    stem,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("أحمد إبراهيم آدم", "احمد ابراهيم ادم"),      # alef forms
        ("مدرسة", "مدرسه"),                            # taa marbuta
        ("مصطفى", "مصطفي"),                            # alef maqsura
        ("مسؤول", "مسوول"),                            # hamza on waw folds to bare waw
        ("الإجــازة", "الاجازه"),                      # tatweel
        ("مُحَمَّدٌ", "محمد"),                          # harakat and tanween
        ("٢٠٢٦ و ۱۲۳", "2026 و 123"),                  # Arabic-Indic and extended digits
        ("ﻻ يُطبَّق", "لا يطبق"),                       # presentation forms (NFKC)
        ("\u202b٢٠٢٦\u202c", "2026"),                  # bidi controls left by PDF extractors
        ("، ؛ ؟", ", ; ?"),                            # Arabic punctuation
        ("  كثير    من   الفراغ  ", "كثير من الفراغ"),  # whitespace collapsed
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_offsets_map_back_to_the_original_span() -> None:
    original = "الإجــازَةُ السنويّة مقدارها ثلاثون (٣٠) يوماً"
    normalized, offsets = normalize_with_offsets(original)
    start = normalized.index("ثلاثون")
    end = start + len("ثلاثون")
    orig_start, orig_end = original_span(offsets, start, end)
    assert original[orig_start:orig_end] == "ثلاثون"


def test_digits_normalise_so_both_scripts_match() -> None:
    assert normalize("٣٠") == normalize("30") == "30"


def test_content_tokens_drop_stopwords_and_articles() -> None:
    tokens = content_tokens("ما هي الإجازة السنوية للموظف؟")
    assert "اجازه" in tokens
    assert "سنويه" in tokens
    assert "موظف" in tokens
    assert "هي" not in tokens


def test_english_ligatures_and_case_normalise() -> None:
    assert normalize("\ufb01le") == "file"          # U+FB01 fi ligature from a PDF
    assert normalize("EMPLOYEES Leave") == "employees leave"


def test_english_plurals_fold() -> None:
    assert stem("policies") == "policy"
    assert stem("employees") == "employee"
    assert stem("classes") == "class"
    assert stem("days") == "day"


def test_english_words_that_only_look_plural_are_left_alone() -> None:
    assert stem("status") == "status"
    assert stem("business") == "business"
    assert stem("analysis") == "analysis"


def test_english_stopwords_are_dropped() -> None:
    assert content_tokens("the of and what is it") == []
    assert content_tokens("How many policies do employees get?") == ["policy", "employee", "get"]


def test_arabic_stemming_is_unchanged_by_the_english_rules() -> None:
    assert stem("الاجازه") == "اجازه"
    assert "اجازه" in content_tokens("ما هي الإجازة السنوية؟")
