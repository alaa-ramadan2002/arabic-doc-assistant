"""The service layer: ingest a PDF, index it, answer questions about it."""
from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .answer import Answer, build_answer
from .chunk import build_chunks
from .extract import ExtractedDocument, ExtractionError, extract_pdf
from .lang import detect, dominant
from .retrieve import TextIndex


class DocumentNotFound(KeyError):
    """Raised when a question names a document that was never uploaded."""


@dataclass(frozen=True)
class DocumentInfo:
    id: str
    name: str
    pages: int
    chunks: int
    extractor: str
    bytes: int
    language: str = "ar"


class Assistant:
    """In-memory document store plus the retrieval pipeline.

    Thread-safe: FastAPI and the Gradio UI share one instance.
    """

    def __init__(self, embedder=None, generator=None) -> None:
        self._lock = threading.RLock()
        self._documents: dict[str, ExtractedDocument] = {}
        self._indexes: dict[str, TextIndex] = {}
        self._infos: dict[str, DocumentInfo] = {}
        self.embedder = embedder
        self.generator = generator

    def add_pdf(self, data: bytes, filename: str) -> DocumentInfo:
        """Extract, chunk and index a PDF. Re-uploading the same bytes is a no-op."""
        doc_id = hashlib.sha256(data).hexdigest()[:16]
        with self._lock:
            if doc_id in self._infos:
                return self._infos[doc_id]
            document = extract_pdf(data, filename)
            chunks = build_chunks(document)
            if not chunks:
                raise ExtractionError("no readable Arabic or English text found in this PDF")
            index = TextIndex(chunks, embedder=self.embedder)
            info = DocumentInfo(
                id=doc_id,
                name=filename,
                pages=len(document.pages),
                chunks=len(chunks),
                extractor=document.extractor,
                bytes=len(data),
                language=detect(document.text),
            )
            self._documents[doc_id] = document
            self._indexes[doc_id] = index
            self._infos[doc_id] = info
            return info

    def add_pdf_file(self, path: str | Path) -> DocumentInfo:
        path = Path(path)
        return self.add_pdf(path.read_bytes(), path.name)

    def ask(self, question: str, document_id: str | None = None, top_k: int = 3) -> Answer:
        """Answer ``question`` from one document, or from all of them."""
        question = (question or "").strip()
        started = time.perf_counter()
        with self._lock:
            if document_id is not None:
                if document_id not in self._indexes:
                    raise DocumentNotFound(document_id)
                targets = [document_id]
            else:
                targets = list(self._indexes)
            if not targets:
                raise DocumentNotFound("no documents uploaded")

            all_hits = []
            for doc in targets:
                all_hits.extend(self._indexes[doc].search(question, top_k=top_k))
            # Across documents, keep score order but let the language the
            # question was asked in win a tie. The two scripts share no tokens,
            # so a question in one language cannot score in the other anyway;
            # this only decides near-ties inside a mixed-language corpus.
            all_hits.sort(key=lambda h: (h.score, h.coverage, h.language_match), reverse=True)
            method = "+".join(sorted({self._indexes[d].retriever for d in targets}))

        latency = (time.perf_counter() - started) * 1000
        return build_answer(
            question,
            all_hits[:top_k],
            document=self._infos[targets[0]].name,
            method=method,
            generator=self.generator,
            latency_ms=round(latency, 1),
        )

    def list_documents(self) -> list[DocumentInfo]:
        with self._lock:
            return list(self._infos.values())

    def get_document(self, document_id: str) -> DocumentInfo:
        with self._lock:
            try:
                return self._infos[document_id]
            except KeyError:
                raise DocumentNotFound(document_id) from None

    def document_for_language(self, language: str) -> DocumentInfo | None:
        """The first indexed document written in ``language``, if there is one."""
        with self._lock:
            for info in self._infos.values():
                if info.language == language:
                    return info
            return None

    def page_text(self, document_id: str, page: int) -> str:
        with self._lock:
            document = self._documents.get(document_id)
            if document is None:
                raise DocumentNotFound(document_id)
            for candidate in document.pages:
                if candidate.number == page:
                    return candidate.text
        return ""

    def first_document_id(self) -> str | None:
        with self._lock:
            return next(iter(self._infos), None)
