"""Split page text into sentence-sized chunks that keep their character offsets.

Offsets are the whole point: a citation has to point at an exact span of the
original page so the UI can highlight it. Each chunk also carries the language
its text is written in, so retrieval can prefer a chunk in the language the
question was asked in.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .extract import ExtractedDocument
from .lang import LETTER, detect

_SENTENCE_BREAK = re.compile(r"(?<=[.!?؟؛;])\s+|\n+")


@dataclass(frozen=True)
class Chunk:
    id: str
    document: str
    page: int
    text: str
    start: int
    end: int
    language: str = "ar"


def split_sentences(text: str) -> list[tuple[int, int]]:
    """Return ``(start, end)`` offsets of the sentences in ``text``."""
    spans: list[tuple[int, int]] = []
    cursor = 0
    for match in _SENTENCE_BREAK.finditer(text):
        if match.start() > cursor:
            spans.append((cursor, match.start()))
        cursor = match.end()
    if cursor < len(text):
        spans.append((cursor, len(text)))
    return spans


def build_chunks(
    document: ExtractedDocument,
    *,
    max_chars: int = 360,
    max_sentences: int = 3,
    min_letters: int = 8,
) -> list[Chunk]:
    """Group sentences into chunks of at most ``max_chars`` characters."""
    chunks: list[Chunk] = []
    for page in document.pages:
        text = page.text
        buffer: list[tuple[int, int]] = []

        def flush() -> None:
            if not buffer:
                return
            start, end = buffer[0][0], buffer[-1][1]
            while start < end and text[start].isspace():
                start += 1
            while end > start and text[end - 1].isspace():
                end -= 1
            body = text[start:end]
            if len(LETTER.findall(body)) >= min_letters:
                chunks.append(
                    Chunk(
                        id=f"{document.name}#p{page.number}#c{len(chunks)}",
                        document=document.name,
                        page=page.number,
                        text=body,
                        start=start,
                        end=end,
                        language=detect(body),
                    )
                )
            buffer.clear()

        for start, end in split_sentences(text):
            if not text[start:end].strip():
                continue
            candidate_len = (buffer[-1][1] - buffer[0][0] if buffer else 0) + (end - start)
            if buffer and (candidate_len > max_chars or len(buffer) >= max_sentences):
                flush()
            buffer.append((start, end))
        flush()
    return chunks
