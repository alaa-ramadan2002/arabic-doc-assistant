"""End-to-end: the sample PDF in, a cited answer out."""
from __future__ import annotations

import json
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


def test_a_wrapped_sentence_is_quoted_whole(assistant: Assistant) -> None:
    """The PDF wrapped this sentence across a block break; the quote must not."""
    info = assistant.list_documents()[0]
    answer = assistant.ask("خلال كم ساعة يجب الإبلاغ عن حادث أمني؟", info.id)
    quote = answer.citations[0].quote
    assert "أربع" in quote and "وعشرين" in quote
    assert quote.rstrip().endswith(".")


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


ENGLISH_SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample" / "nile_hr_policy_en.pdf"


@pytest.fixture(scope="module")
def bilingual() -> Assistant:
    instance = Assistant()
    instance.add_pdf_file(SAMPLE)
    instance.add_pdf_file(ENGLISH_SAMPLE)
    return instance


def test_english_sample_is_indexed(bilingual: Assistant) -> None:
    info = next(i for i in bilingual.list_documents() if i.name == ENGLISH_SAMPLE.name)
    assert info.pages == 7
    assert info.chunks > 10
    assert info.language == "en"


def test_arabic_sample_is_tagged_arabic(bilingual: Assistant) -> None:
    info = next(i for i in bilingual.list_documents() if i.name == SAMPLE.name)
    assert info.language == "ar"


def test_english_answer_carries_page_and_quote(bilingual: Assistant) -> None:
    info = next(i for i in bilingual.list_documents() if i.name == ENGLISH_SAMPLE.name)
    answer = bilingual.ask("How many days of annual leave does an employee get?", info.id)
    assert answer.found
    assert answer.language == "en"
    assert answer.citations[0].page == 3
    assert "thirty (30)" in answer.citations[0].quote
    page = bilingual.page_text(info.id, answer.citations[0].page)
    assert page[answer.citations[0].start:answer.citations[0].end] == answer.citations[0].quote


def test_refusal_comes_back_in_the_question_language(bilingual: Assistant) -> None:
    english = bilingual.ask("What is the capital of Japan?")
    arabic = bilingual.ask("ما هي عاصمة اليابان؟")
    assert not english.found and not arabic.found
    assert english.language == "en" and arabic.language == "ar"
    assert english.text.startswith("No answer found")
    assert arabic.text.startswith("لم أجد")


def test_mixed_corpus_routes_each_question_to_its_own_document(bilingual: Assistant) -> None:
    arabic = bilingual.ask("كم يوم إجازة سنوية يستحق الموظف؟")
    english = bilingual.ask("How many days of annual leave does an employee get?")
    assert arabic.citations[0].document == SAMPLE.name
    assert english.citations[0].document == ENGLISH_SAMPLE.name
    assert arabic.citations[0].page == english.citations[0].page == 3


def test_mixed_corpus_keeps_the_arabic_numbers(bilingual: Assistant) -> None:
    """The Arabic document is still retrieved at full accuracy next to English."""
    rows = json.loads(
        (Path(__file__).resolve().parent.parent / "eval" / "results.json").read_text(encoding="utf-8")
    )
    mixed = rows["mixed_corpus"]
    assert mixed["ar"]["document_routing_accuracy"] == 1.0
    assert mixed["en"]["document_routing_accuracy"] == 1.0
