"""Gradio UI: upload a PDF, ask in Arabic, read the answer with the cited page.

Run with:  python -m ada.ui      (opens http://127.0.0.1:7860)
"""
from __future__ import annotations

import html
from pathlib import Path

import gradio as gr

from .optional import maybe_embedder, maybe_generator
from .pipeline import Assistant, DocumentNotFound

SAMPLE_PDF = Path(__file__).resolve().parent.parent / "data" / "sample" / "nile_hr_policy_ar.pdf"

assistant = Assistant(embedder=maybe_embedder(), generator=maybe_generator())

STYLE = """
<style>
  .ada-card { direction: rtl; text-align: right; border: 1px solid #d8dee6; border-radius: 10px;
              padding: 14px 16px; margin: 10px 0; background: #fff; font-family: "Noto Naskh Arabic",
              "Noto Sans Arabic", "Segoe UI", sans-serif; line-height: 1.9; }
  .ada-head { font-family: ui-sans-serif, system-ui, sans-serif; direction: ltr; text-align: left;
              font-size: 12px; color: #5b6b7b; margin-bottom: 8px; letter-spacing: .02em; }
  .ada-page { font-size: 16px; color: #1c2733; white-space: pre-wrap; }
  .ada-card mark { background: #fff3a3; padding: 0 2px; border-radius: 3px; }
  .ada-empty { font-family: ui-sans-serif, system-ui, sans-serif; color: #7a8794; font-size: 14px; }
</style>
"""


def _ensure_sample() -> str | None:
    if assistant.first_document_id() is None and SAMPLE_PDF.exists():
        assistant.add_pdf_file(SAMPLE_PDF)
    return assistant.first_document_id()


def _highlight(page_text: str, start: int, end: int) -> str:
    """Escape the page text and wrap the cited span in <mark>."""
    before = html.escape(page_text[:start])
    quoted = html.escape(page_text[start:end])
    after = html.escape(page_text[end:])
    return f"{before}<mark>{quoted}</mark>{after}"


def _document_for(file_path: str | None) -> tuple[str, str]:
    if file_path:
        info = assistant.add_pdf_file(file_path)
        return info.id, f"{info.name} — {info.pages} pages, {info.chunks} chunks, text layer read with {info.extractor}"
    doc_id = _ensure_sample()
    if doc_id is None:
        raise DocumentNotFound("no document")
    info = assistant.get_document(doc_id)
    return info.id, f"{info.name} (sample) — {info.pages} pages, {info.chunks} chunks, text layer read with {info.extractor}"


def on_upload(file_path: str | None) -> str:
    if not file_path:
        return "No file selected — the bundled sample document will be used."
    try:
        doc_id, message = _document_for(file_path)
    except Exception as exc:  # noqa: BLE001 - show the failure in the UI
        return f"Could not read that PDF: {exc}"
    return f"Indexed: {message}\n\nDocument id: `{doc_id}`"


def on_ask(file_path: str | None, question: str) -> tuple[str, str, str]:
    question = (question or "").strip()
    if not question:
        return "Type a question in Arabic first.", "", ""
    try:
        doc_id, _ = _document_for(file_path)
    except Exception as exc:  # noqa: BLE001
        return f"Could not read that PDF: {exc}", "", ""

    answer = assistant.ask(question, doc_id)

    if not answer.found:
        body = (
            "### لم أجد إجابة\n\n"
            f"**{answer.text}**\n\n"
            "The question is not covered by this document, so no citation is given "
            "instead of a guess."
        )
        return body, '<div class="ada-empty">No source page to show.</div>', _meta(answer)

    lines = [f"### {answer.text}", ""]
    for i, citation in enumerate(answer.citations, start=1):
        lines.append(
            f"**[{i}]** `{citation.document}` — صفحة {citation.page} "
            f"(chars {citation.start}–{citation.end})"
        )
    cards = []
    for citation in answer.citations:
        page_text = assistant.page_text(doc_id, citation.page)
        cards.append(
            '<div class="ada-card">'
            f'<div class="ada-head">{html.escape(citation.document)} · page {citation.page}</div>'
            f'<div class="ada-page">{_highlight(page_text, citation.start, citation.end)}</div>'
            "</div>"
        )
    return "\n".join(lines), STYLE + "".join(cards), _meta(answer)


def _meta(answer) -> str:
    return (
        f"<div class='ada-head' style='direction:ltr;text-align:left'>"
        f"retriever: {answer.method} · coverage {answer.coverage:.2f} · score {answer.score:.2f} · "
        f"{answer.latency_ms:.0f} ms</div>"
    )


def build_ui() -> gr.Blocks:
    _ensure_sample()
    with gr.Blocks(title="Arabic Doc Assistant") as demo:
        gr.Markdown(
            "# Arabic Doc Assistant\n"
            "Upload an Arabic PDF, ask a question in Arabic, and get an answer with the page it came from. "
            "Runs offline: no API key, no model download."
        )
        with gr.Row():
            with gr.Column(scale=1):
                file_input = gr.File(
                    label="Arabic PDF (leave empty to use the sample policy document)",
                    file_types=[".pdf"],
                    type="filepath",
                )
                status = gr.Markdown("")
                question = gr.Textbox(
                    label="سؤالك بالعربية",
                    placeholder="مثال: كم يوم إجازة سنوية يستحق الموظف؟",
                    lines=2,
                    elem_id="question",
                )
                ask_button = gr.Button("اسأل", variant="primary", elem_id="ask")
                gr.Examples(
                    examples=[
                        ["كم يوم إجازة سنوية يستحق الموظف؟"],
                        ["خلال كم ساعة يجب الإبلاغ عن حادث أمني؟"],
                        ["ما سقف مصروفات السفر المحلي؟"],
                    ],
                    inputs=[question],
                )
            with gr.Column(scale=2):
                answer_md = gr.Markdown("", elem_id="answer")
                sources = gr.HTML("", elem_id="sources")
                meta = gr.HTML("")

        file_input.change(on_upload, inputs=[file_input], outputs=[status])
        ask_button.click(on_ask, inputs=[file_input, question], outputs=[answer_md, sources, meta])
        question.submit(on_ask, inputs=[file_input, question], outputs=[answer_md, sources, meta])
    return demo


if __name__ == "__main__":
    build_ui().launch(server_name="0.0.0.0", server_port=7860)
