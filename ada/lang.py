"""Which language is this text in?

The assistant is bilingual, so every piece of text that reaches the index has to
be tagged: a page, a chunk, a question. Tagging matters because the two
languages need different treatment downstream (Arabic normalisation and article
stripping on one side, English plural folding and a different stopword list on
the other), and because a mixed corpus must not let one language's tokens leak
into the other's ranking.

This is a script count, not a model: no download, no dependency, no latency.
Arabic letters are the letter blocks of U+0600-U+06FF minus the digits and marks
that share that range (U+0660-U+0669 Arabic-Indic digits are digits, not
letters), plus the Arabic Supplement and Extended-A blocks. Latin letters are
ASCII plus Latin-1/Extended-A so accented words still count. Digits, punctuation
and spaces are ignored, because a page of numbers says nothing about its
language.
"""
from __future__ import annotations

import re

ARABIC = re.compile(
    r"[\u0621-\u063a\u0641-\u064a\u066e-\u06d3\u06fa-\u06ff"
    r"\u0750-\u077f\u08a0-\u08ff]"
)
LATIN = re.compile(r"[A-Za-z\u00c0-\u024f]")

#: any letter of either script, for "is there real text on this page" checks
LETTER = re.compile(ARABIC.pattern + "|" + LATIN.pattern)

#: a text is Arabic (or English) once that script holds this share of its letters
ARABIC_SHARE = 0.8
LATIN_SHARE = 0.8

#: the languages the pipeline can answer in
LANGUAGES = ("ar", "en")


def shares(text: str) -> tuple[float, float]:
    """Return ``(arabic_share, latin_share)`` over the letters of ``text``."""
    arabic = len(ARABIC.findall(text))
    latin = len(LATIN.findall(text))
    total = arabic + latin
    if not total:
        return (0.0, 0.0)
    return (arabic / total, latin / total)


def detect(text: str) -> str:
    """Classify ``text`` as ``"ar"``, ``"en"``, ``"mixed"`` or ``"unknown"``."""
    arabic, latin = shares(text)
    if arabic == 0.0 and latin == 0.0:
        return "unknown"
    if arabic >= ARABIC_SHARE:
        return "ar"
    if latin >= LATIN_SHARE:
        return "en"
    return "mixed"


def dominant(text: str) -> str:
    """The language to answer in: ``"ar"`` or ``"en"``, never ``"mixed"``.

    A mixed-script question still has to produce one refusal message, so the
    script with more letters wins; with no letters at all we default to Arabic,
    which is the project's original language.
    """
    arabic, latin = shares(text)
    if arabic == 0.0 and latin == 0.0:
        return "ar"
    return "ar" if arabic >= latin else "en"


def matches(chunk_language: str, question_language: str) -> bool:
    """Whether a chunk is in the language the question was asked in."""
    if chunk_language == "mixed" or question_language == "mixed":
        return True
    return chunk_language == question_language
