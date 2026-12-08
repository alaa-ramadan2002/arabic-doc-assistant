"""Turn ranked chunks into an answer with citations.

The default answer is extractive: the sentence that best matches the question,
quoted verbatim, plus the document name, page number and character span it came
from. If nothing in the document covers the question the assistant says so
instead of guessing, in the language the question was asked in.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .chunk import split_sentences
from .lang import dominant
from .normalize import content_tokens, normalize, stem, tokenize
from .retrieve import Hit

#: how much of the question the best chunk has to cover before we answer
MIN_COVERAGE = 0.3
MIN_SECONDARY_COVERAGE = 0.6
MAX_CITATIONS = 3

NOT_FOUND_AR = "لم أجد إجابة عن هذا السؤال في المستند."
NOT_FOUND_EN = "No answer found in this document."

NOT_FOUND = {"ar": NOT_FOUND_AR, "en": NOT_FOUND_EN}


@dataclass(frozen=True)
class Citation:
    document: str
    page: int
    quote: str
    start: int
    end: int


@dataclass(frozen=True)
class Answer:
    question: str
    found: bool
    text: str
    citations: list[Citation] = field(default_factory=list)
    method: str = ""
    coverage: float = 0.0
    score: float = 0.0
    latency_ms: float = 0.0
    language: str = "ar"


def _best_sentence(hit: Hit, query_tokens: list[str]) -> tuple[str, int, int]:
    """Pick the sentence of ``hit.chunk`` that covers the most query terms."""
    text = hit.chunk.text
    sentences = split_sentences(text)
    if not sentences:
        return text, hit.chunk.start, hit.chunk.end

    scored: list[tuple[float, int, int]] = []
    for start, end in sentences:
        raw = text[start:end]
        lead = len(raw) - len(raw.lstrip())
        trail = len(raw) - len(raw.rstrip())
        first, last = start + lead, end - trail
        if last <= first:
            continue
        piece = text[first:last]
        tokens = {stem(t) for t in tokenize(normalize(piece))}
        matched = sum(1 for token in query_tokens if token in tokens)
        # coverage first, then a nudge towards the fuller sentence
        scored.append((matched + min(len(piece), 400) / 4000, first, last))
    if not scored:
        return text, hit.chunk.start, hit.chunk.end
    _, first, last = max(scored, key=lambda item: (item[0], item[1]))
    return text[first:last], hit.chunk.start + first, hit.chunk.start + last


def build_answer(
    question: str,
    hits: list[Hit],
    *,
    document: str,
    method: str,
    generator=None,
    latency_ms: float = 0.0,
) -> Answer:
    """Compose an answer from ranked hits."""
    language = dominant(question)
    query_tokens = content_tokens(question)
    usable = [h for h in hits if h.coverage >= MIN_COVERAGE and h.word_score > 0]
    if not usable:
        return Answer(
            question=question,
            found=False,
            text=NOT_FOUND[language],
            citations=[],
            method=method,
            coverage=hits[0].coverage if hits else 0.0,
            score=hits[0].score if hits else 0.0,
            latency_ms=latency_ms,
            language=language,
        )

    citations: list[Citation] = []
    seen_pages: set[tuple[str, int]] = set()
    for hit in usable:
        key = (hit.chunk.document, hit.chunk.page)
        if key in seen_pages:
            continue
        if citations and hit.coverage < MIN_SECONDARY_COVERAGE:
            continue
        seen_pages.add(key)
        quote, start, end = _best_sentence(hit, query_tokens)
        citations.append(
            Citation(
                document=hit.chunk.document,
                page=hit.chunk.page,
                quote=quote,
                start=start,
                end=end,
            )
        )
        if len(citations) == MAX_CITATIONS:
            break

    top = usable[0]
    primary = citations[0]
    text = primary.quote
    if generator is not None:
        generated = generator(
            question, [(c.page, c.quote) for c in citations], language
        )
        if generated:
            text = generated

    return Answer(
        question=question,
        found=True,
        text=text,
        citations=citations,
        method=method,
        coverage=top.coverage,
        score=top.score,
        latency_ms=latency_ms,
        language=language,
    )
