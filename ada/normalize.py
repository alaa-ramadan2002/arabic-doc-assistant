"""Text normalisation for Arabic and English.

Everything that touches text (indexing, the query, the citation offsets) goes
through this module, so the same word written two different ways still matches.

Arabic:

* alef forms are folded:  آ أ إ ٱ -> ا
* taa marbuta folds to haa:  ة -> ه
* alef maqsura folds to yaa:  ى -> ي
* hamza carriers fold:  ؤ -> و,  ئ -> ي,  bare hamza is dropped
* tatweel (kashida) is removed
* harakat, tanween, shadda and Quranic marks are removed
* Arabic-Indic (٠-٩) and Extended Arabic-Indic (۰-۹) digits become 0-9
* Arabic punctuation is mapped to its ASCII equivalent
* Unicode NFKC folds Arabic presentation forms (the shaped glyphs some PDF
  writers leave in the text layer) back to base letters
* bidi control characters left behind by PDF extractors are stripped

English:

* lowercased, NFKC applied (which also expands typographic ligatures such as
  U+FB01 to ``fi``)
* a stopword list of its own, so English function words never reach the index
* plural folding: ``policies`` -> ``policy``, ``employees`` -> ``employee``

Both sides keep the same contract: ``normalize_with_offsets`` returns a map from
every normalised character back to its position in the original string, which is
how an answer keeps a citation that can be highlighted in the original page.
"""
from __future__ import annotations

import re
import unicodedata

TATWEEL = "\u0640"

#: bidi/zero-width characters PDF extractors sprinkle through RTL text
_CONTROL_CHARS = frozenset(
    "\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
    "\u2060\u2066\u2067\u2068\u2069\ufeff"
)

_DIACRITIC_RE = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")

_LETTER_FOLD = {
    "\u0622": "\u0627",  # آ
    "\u0623": "\u0627",  # أ
    "\u0625": "\u0627",  # إ
    "\u0671": "\u0627",  # ٱ
    "\u0629": "\u0647",  # ة
    "\u0649": "\u064a",  # ى
    "\u0624": "\u0648",  # ؤ
    "\u0626": "\u064a",  # ئ
    "\u0621": "",        # ء
    "\u06cc": "\u064a",  # Persian yeh
    "\u06a9": "\u0643",  # Persian kaf
}

_DIGITS = {chr(0x0660 + i): str(i) for i in range(10)}
_DIGITS.update({chr(0x06F0 + i): str(i) for i in range(10)})

_PUNCT = {
    "\u060c": ",",   # ،
    "\u061b": ";",   # ؛
    "\u061f": "?",   # ؟
    "\u066a": "%",   # ٪
    "\u066b": ".",   # ٫
    "\u066c": ",",   # ٬
    "\u00ab": '"',
    "\u00bb": '"',
    "\u2010": "-",
    "\u2011": "-",
    "\u2013": "-",
    "\u2014": "-",
}

#: Arabic tokens that carry no retrieval signal on their own (normalised below)
_ARABIC_STOPWORDS = """
    من في على الى عن مع هذا هذه ذلك تلك الذي التي الذين اللذين ما ماذا متى اين كيف كم
    هل لا لم لن قد كان كانت يكون تكون هو هي هم هن انا نحن انت انتم اي ايضا كل بعض
    بين عند لدى منذ حتى او ثم كما لكن بل غير سوف هناك حين بعد قبل خلال عبر حول
    نفس اجل بسبب ضمن دون ضد نحو وفق حسب عليه عليها فيه فيها منه منها به بها له لها
"""

#: the same job for English; the contractions are already split by the tokeniser
_ENGLISH_STOPWORDS = """
    a an the and or but if then than that this these those there here
    of to in on at by for with from into onto over under about above below
    is are was were be been being am do does did done doing have has had having
    i me my we our you your he him his she her it its they them their
    what which who whom whose when where why how
    can could should would will shall may might must
    not no nor so as such too very just also only own same other any some
    per each every all both few more most much many
    up down out off again further once
    s t d ll m re ve y
"""

_TOKEN_RE = re.compile(r"[0-9a-z\u0620-\u06ff]+")
_ARABIC_LETTER = re.compile(r"[\u0620-\u06ff]")


def _map_char(ch: str) -> str:
    """Map one source character to its normalised form (may be '' or 2 chars)."""
    if ch == TATWEEL or ch in _CONTROL_CHARS:
        return ""
    if _DIACRITIC_RE.match(ch):
        return ""
    folded = unicodedata.normalize("NFKC", ch)
    out: list[str] = []
    for c in folded:
        if c in _DIGITS:
            out.append(_DIGITS[c])
        elif c in _LETTER_FOLD:
            out.append(_LETTER_FOLD[c])
        elif c in _PUNCT:
            out.append(_PUNCT[c])
        elif c.isspace():
            out.append(" ")
        else:
            out.append(c.lower())
    return "".join(out)


def normalize_with_offsets(text: str) -> tuple[str, list[int]]:
    """Normalise ``text`` and keep a per-character map back to the original.

    Returns ``(normalised, offsets)`` where ``offsets[i]`` is the index in
    ``text`` that produced ``normalised[i]``.
    """
    chars: list[str] = []
    offsets: list[int] = []
    for i, ch in enumerate(text):
        for c in _map_char(ch):
            if c == " " and (not chars or chars[-1] == " "):
                continue
            chars.append(c)
            offsets.append(i)
    start = 0
    while start < len(chars) and chars[start] == " ":
        start += 1
    end = len(chars)
    while end > start and chars[end - 1] == " ":
        end -= 1
    return "".join(chars[start:end]), offsets[start:end]


def normalize(text: str) -> str:
    """Normalise ``text`` for indexing and matching."""
    return normalize_with_offsets(text)[0]


def original_span(offsets: list[int], start: int, end: int) -> tuple[int, int]:
    """Map a normalised ``[start, end)`` range back to the original text."""
    if not offsets or start >= end:
        return (0, 0)
    start = max(0, min(start, len(offsets) - 1))
    end = max(start + 1, min(end, len(offsets)))
    return (offsets[start], offsets[end - 1] + 1)


#: Arabic definite-article and preposition+article prefixes, stripped as light stemming
_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "ل", "ب")

#: English plural endings; the plural is folded back to the singular form
_PLURAL_ES = ("ches", "shes", "sses", "xes", "zes", "ses")
_PLURAL_S_PROTECTED = ("ss", "us", "is", "as")


def _stem_arabic(token: str) -> str:
    """Strip a leading Arabic article so "الوضع" and "وضع" are the same term."""
    for prefix in _PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 3:
            return token[len(prefix):]
    return token


def _stem_english(token: str) -> str:
    """Fold an English plural: "policies" -> "policy", "employees" -> "employee".

    Deliberately conservative. Dropping -ing or -ed as well would fold "leaving"
    onto "leav" and start merging words that mean different things, which costs
    more precision than it buys, so only the plural is folded.
    """
    if len(token) < 4:
        return token
    if token.endswith("ies"):
        return token[:-3] + "y"
    for ending in _PLURAL_ES:
        if token.endswith(ending):
            return token[:-2]
    if token.endswith("s") and not token.endswith(_PLURAL_S_PROTECTED):
        return token[:-1]
    return token


def stem(token: str) -> str:
    """Light stemming, dispatched on the script of ``token``."""
    if _ARABIC_LETTER.search(token):
        return _stem_arabic(token)
    if token.isascii() and token[:1].isalpha():
        return _stem_english(token)
    return token


def tokenize(text: str) -> list[str]:
    """Tokenise already-normalised text."""
    return _TOKEN_RE.findall(text)


def content_tokens(text: str) -> list[str]:
    """Normalised tokens with stopwords removed (the query side of retrieval)."""
    seen: set[str] = set()
    out: list[str] = []
    for token in tokenize(normalize(text)):
        if token in STOPWORDS or len(token) < 2:
            continue
        token = stem(token)
        if token in seen:
            continue
        seen.add(token)
        out.append(token)
    return out


def char_ngrams(text: str, n: int = 3) -> list[str]:
    """Character n-grams over normalised text, used as a fuzzy second field."""
    grams: list[str] = []
    for token in tokenize(text):
        if len(token) <= n:
            grams.append(token)
        else:
            grams.extend(token[i:i + n] for i in range(len(token) - n + 1))
    return grams


STOPWORDS = frozenset(
    normalize(word) for word in (_ARABIC_STOPWORDS + _ENGLISH_STOPWORDS).split()
)
