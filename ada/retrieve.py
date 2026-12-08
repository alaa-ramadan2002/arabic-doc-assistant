"""Retrieval: BM25 over words plus a character n-gram field, per document.

No model, no API key, no vector database: two BM25 indexes over the same chunks,
one on normalised word tokens and one on character trigrams. The trigram field
catches spelling variation, broken ligatures and words split across a line
break; the word field keeps the ranking precise.

Works the same for both languages. A chunk's tokens come from the same
normaliser, which folds Arabic spelling variants and English plurals, and the
stopword list covers both. The two scripts share almost no characters, so a
token from one language cannot score in the other; the language tag on each
chunk is used only to break ties in favour of the language the question was
asked in.

If sentence-transformers is installed the pipeline can add a dense field on top
(see ``ada.optional``); the default path never needs it.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from .chunk import Chunk
from .lang import dominant, matches
from .normalize import char_ngrams, content_tokens, normalize, stem, tokenize

K1 = 1.5
B = 0.75
WORD_WEIGHT = 0.75
CHAR_WEIGHT = 0.25


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    word_score: float
    char_score: float
    coverage: float
    language_match: bool = True


class _BM25:
    """Plain Okapi BM25 over a list of token lists."""

    def __init__(self, documents: list[list[str]], k1: float = K1, b: float = B) -> None:
        self.k1 = k1
        self.b = b
        self.term_freqs = [Counter(doc) for doc in documents]
        self.lengths = [len(doc) for doc in documents]
        self.avg_length = (sum(self.lengths) / len(documents)) if documents else 0.0
        doc_freq: Counter[str] = Counter()
        for freqs in self.term_freqs:
            doc_freq.update(freqs.keys())
        total = len(documents)
        self.idf = {
            term: math.log(1 + (total - freq + 0.5) / (freq + 0.5))
            for term, freq in doc_freq.items()
        }

    def scores(self, query: list[str]) -> list[float]:
        out = [0.0] * len(self.term_freqs)
        for term in query:
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, freqs in enumerate(self.term_freqs):
                tf = freqs.get(term, 0)
                if not tf:
                    continue
                norm = self.k1 * (1 - self.b + self.b * self.lengths[i] / (self.avg_length or 1))
                out[i] += idf * tf * (self.k1 + 1) / (tf + norm)
        return out


def _normalise_scores(scores: list[float]) -> list[float]:
    top = max(scores) if scores else 0.0
    if top <= 0:
        return [0.0] * len(scores)
    return [s / top for s in scores]


class TextIndex:
    """Searchable index over the chunks of one document, in either language."""

    def __init__(self, chunks: list[Chunk], embedder=None) -> None:
        if not chunks:
            raise ValueError("cannot index a document with no text")
        self.chunks = chunks
        self.embedder = embedder
        self._norm_text = [normalize(c.text) for c in chunks]
        self._words = [[stem(t) for t in tokenize(text)] for text in self._norm_text]
        self._grams = [char_ngrams(text) for text in self._norm_text]
        self._word_bm25 = _BM25(self._words)
        self._char_bm25 = _BM25(self._grams)
        self._vectors = embedder.encode([c.text for c in chunks]) if embedder else None
        self.retriever = "bm25-word+char3" + ("+sentence-transformers" if embedder else "")

    def __len__(self) -> int:
        return len(self.chunks)

    def search(self, question: str, top_k: int = 3) -> list[Hit]:
        query_words = content_tokens(question)
        query_norm = normalize(question)
        if not query_words and not query_norm:
            return []
        question_language = dominant(question)
        word_scores = self._word_bm25.scores(query_words or tokenize(query_norm))
        char_scores = self._char_bm25.scores(char_ngrams(query_norm))
        word_norm = _normalise_scores(word_scores)
        char_norm = _normalise_scores(char_scores)
        combined = [
            WORD_WEIGHT * w + CHAR_WEIGHT * c
            for w, c in zip(word_norm, char_norm)
        ]
        if self._vectors is not None and self.embedder is not None:
            dense = self.embedder.similarity(query_norm, self._vectors)
            dense_norm = _normalise_scores(list(dense))
            combined = [0.55 * d + 0.45 * s for d, s in zip(dense_norm, combined)]

        hits: list[Hit] = []
        for i, score in enumerate(combined):
            if score <= 0:
                continue
            chunk_words = set(self._words[i])
            matched = sum(1 for w in query_words if w in chunk_words)
            coverage = matched / len(query_words) if query_words else 0.0
            hits.append(
                Hit(
                    chunk=self.chunks[i],
                    score=score,
                    word_score=word_norm[i],
                    char_score=char_norm[i],
                    coverage=coverage,
                    language_match=matches(self.chunks[i].language, question_language),
                )
            )
        # language_match is the last key on purpose: it can only separate chunks
        # that are already equal on score and coverage, so a single-language
        # document ranks exactly as it did before.
        hits.sort(key=lambda h: (h.score, h.coverage, h.language_match), reverse=True)
        return hits[:top_k]
