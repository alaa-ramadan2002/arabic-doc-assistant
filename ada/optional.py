"""Optional back ends. Both are off by default and both degrade quietly.

* ``maybe_embedder`` uses sentence-transformers for a dense retrieval field when
  the package is installed (set ``ADA_EMBEDDINGS=0`` to force it off).
* ``maybe_generator`` rewrites the extracted span into a fluent answer in the
  question's language when an OpenAI-compatible endpoint and key are configured
  (``OPENAI_API_KEY``, optionally ``ADA_LLM_BASE_URL`` / ``ADA_LLM_MODEL``).

Neither is required: without them the assistant answers by quoting the best
matching span, which is also what makes the citations trustworthy.
"""
from __future__ import annotations

import os
from typing import Protocol

DEFAULT_ST_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_LLM_MODEL = "gpt-4o-mini"
DEFAULT_LLM_BASE_URL = "https://api.openai.com/v1"

PROMPTS = {
    "ar": (
        "أجب عن السؤال بالعربية اعتماداً على المقاطع التالية فقط. "
        "لا تضف أي معلومة غير موجودة فيها. اذكر رقم الصفحة بين قوسين بعد كل جملة.\n\n"
        "المقاطع:\n{context}\n\nالسؤال: {question}"
    ),
    "en": (
        "Answer the question in English using only the excerpts below. "
        "Do not add anything they do not contain. Put the page number in brackets "
        "after each sentence.\n\nExcerpts:\n{context}\n\nQuestion: {question}"
    ),
}

PAGE_LABEL = {"ar": "صفحة", "en": "page"}


class Embedder(Protocol):
    name: str

    def encode(self, texts: list[str]) -> list[list[float]]: ...

    def similarity(self, text: str, vectors: list[list[float]]) -> list[float]: ...


class _SentenceTransformerEmbedder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)
        self.name = model_name

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, row)) for row in self._model.encode(texts, normalize_embeddings=True)]

    def similarity(self, text: str, vectors: list[list[float]]) -> list[float]:
        query = self.encode([text])[0]
        return [sum(a * b for a, b in zip(query, vec)) for vec in vectors]


def maybe_embedder() -> Embedder | None:
    """Return a dense embedder, or ``None`` when it is not available."""
    if os.environ.get("ADA_EMBEDDINGS", "1") == "0":
        return None
    try:
        return _SentenceTransformerEmbedder(os.environ.get("ADA_ST_MODEL", DEFAULT_ST_MODEL))
    except Exception:  # noqa: BLE001 - optional dependency, never fatal
        return None


def maybe_generator():
    """Return a callable that phrases an answer from cited spans, or ``None``."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None
    model = os.environ.get("ADA_LLM_MODEL", DEFAULT_LLM_MODEL)
    base_url = os.environ.get("ADA_LLM_BASE_URL", DEFAULT_LLM_BASE_URL).rstrip("/")

    def generate(question: str, spans: list[tuple[int, str]], language: str = "ar") -> str | None:
        try:
            import requests
        except ImportError:  # pragma: no cover
            return None
        label = PAGE_LABEL.get(language, PAGE_LABEL["ar"])
        context = "\n".join(f"[{label} {page}] {text}" for page, text in spans)
        prompt = PROMPTS.get(language, PROMPTS["ar"]).format(context=context, question=question)
        try:
            response = requests.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "temperature": 0,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=30,
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip() or None
        except Exception:  # noqa: BLE001 - fall back to the extractive answer
            return None

    return generate
