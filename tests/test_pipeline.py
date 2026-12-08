"""End-to-end: the sample PDF in, a cited answer out."""
from __future__ import annotations

from pathlib import Path

import pytest

from ada.pipeline import Assistant, DocumentNotFound

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample" / "nile_hr_policy_ar.pdf"


@pytest.fixture(scope="module")
def assistant() -> Assistant:
    instance = Assistant()
    instance.add_pdf_file(SAMPLE)
    return instance


def test_sample_is_indexed(assistant: Assistant) -> None:
    info = assistant.list_documents()[0]
    assert info.pages == 7
    assert info.chunks > 10
    assert info.extractor in {"poppler", "pymupdf", "pypdf"}


def test_answer_carries_page_and_quote(assistant: Assistant) -> None:
    info = assistant.list_documents()[0]
    answer = assistant.ask("كم يوم إجازة سنوية يستحق الموظف؟", info.id)
    assert answer.found
    assert answer.citations[0].page == 3
    assert "ثلاثون" in answer.citations[0].quote
    quote = answer.citations[0].quote
    page = assistant.page_text(info.id, answer.citations[0].page)
    assert page[answer.citations[0].start:answer.citations[0].end] == quote


def test_unknown_question_is_refused_not_invented(assistant: Assistant) -> None:
    info = assistant.list_documents()[0]
    answer = assistant.ask("ما هي عاصمة اليابان؟", info.id)
    assert not answer.found
    assert answer.citations == []


def test_reupload_is_idempotent() -> None:
    instance = Assistant()
    first = instance.add_pdf_file(SAMPLE)
    second = instance.add_pdf_file(SAMPLE)
    assert first.id == second.id
    assert len(instance.list_documents()) == 1


def test_unknown_document_raises() -> None:
    with pytest.raises(DocumentNotFound):
        Assistant().ask("سؤال", "does-not-exist")
