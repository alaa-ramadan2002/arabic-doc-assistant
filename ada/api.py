"""FastAPI service: POST a PDF to /upload, POST a question to /ask.

Both endpoints are language-agnostic: an Arabic PDF with Arabic questions and an
English PDF with English questions go through the same code path, and the
answer reports which language it answered in.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .answer import Answer
from .optional import maybe_embedder, maybe_generator
from .pipeline import Assistant, DocumentInfo, DocumentNotFound

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "sample"
SAMPLE_PDFS = (
    SAMPLE_DIR / "nile_hr_policy_ar.pdf",
    SAMPLE_DIR / "nile_hr_policy_en.pdf",
)
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

assistant = Assistant(embedder=maybe_embedder(), generator=maybe_generator())


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Load the bundled samples so /ask works the moment the service starts."""
    for path in SAMPLE_PDFS:
        if path.exists():
            try:
                assistant.add_pdf_file(path)
            except Exception:  # noqa: BLE001 - the samples are a convenience, not a requirement
                pass
    yield


app = FastAPI(
    title="Arabic Doc Assistant",
    version="1.1.0",
    description=(
        "Ask a question about an Arabic or English PDF and get an answer with "
        "document, page and quoted-span citations. Bilingual: Arabic "
        "normalisation and English tokenisation run through the same pipeline."
    ),
    lifespan=lifespan,
)


class UploadResponse(BaseModel):
    id: str
    name: str
    pages: int
    chunks: int
    extractor: str
    bytes: int
    language: str

    @classmethod
    def from_info(cls, info: DocumentInfo) -> "UploadResponse":
        return cls(
            id=info.id,
            name=info.name,
            pages=info.pages,
            chunks=info.chunks,
            extractor=info.extractor,
            bytes=info.bytes,
            language=info.language,
        )


class AskRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        examples=[
            "كم يوم إجازة سنوية يستحق الموظف؟",
            "How many days of annual leave do I get?",
        ],
    )
    document_id: str | None = Field(None, description="Omit to search every uploaded document")
    top_k: int = Field(3, ge=1, le=10)


class CitationModel(BaseModel):
    document: str
    page: int
    quote: str
    start: int
    end: int


class AnswerResponse(BaseModel):
    question: str
    found: bool
    answer: str
    citations: list[CitationModel]
    method: str
    coverage: float
    score: float
    latency_ms: float
    language: str

    @classmethod
    def from_answer(cls, answer: Answer) -> "AnswerResponse":
        return cls(
            question=answer.question,
            found=answer.found,
            answer=answer.text,
            citations=[CitationModel(**c.__dict__) for c in answer.citations],
            method=answer.method,
            coverage=round(answer.coverage, 3),
            score=round(answer.score, 3),
            latency_ms=answer.latency_ms,
            language=answer.language,
        )


class HealthResponse(BaseModel):
    status: str
    documents: int
    languages: list[str]
    embedder: str | None
    generator: bool


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse("/docs")


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    documents = assistant.list_documents()
    return HealthResponse(
        status="ok",
        documents=len(documents),
        languages=sorted({info.language for info in documents}),
        embedder=getattr(assistant.embedder, "name", None),
        generator=assistant.generator is not None,
    )


@app.get("/documents", response_model=list[UploadResponse])
async def documents() -> list[UploadResponse]:
    return [UploadResponse.from_info(info) for info in assistant.list_documents()]


@app.post("/upload", response_model=UploadResponse, status_code=201)
async def upload(file: UploadFile = File(...)) -> UploadResponse:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="only PDF files are supported")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file is larger than 25 MB")
    try:
        info = assistant.add_pdf(data, file.filename or "document.pdf")
    except Exception as exc:  # noqa: BLE001 - surface the reason to the client
        raise HTTPException(status_code=422, detail=f"could not index this PDF: {exc}") from exc
    return UploadResponse.from_info(info)


@app.post("/ask", response_model=AnswerResponse)
async def ask(request: AskRequest) -> AnswerResponse:
    try:
        answer = assistant.ask(request.question, request.document_id, request.top_k)
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail=f"unknown document: {exc}") from exc
    return AnswerResponse.from_answer(answer)


@app.get("/documents/{document_id}/pages/{page}")
async def page_text(document_id: str, page: int) -> dict:
    try:
        assistant.get_document(document_id)
    except DocumentNotFound as exc:
        raise HTTPException(status_code=404, detail="unknown document") from exc
    return {"page": page, "text": assistant.page_text(document_id, page)}
