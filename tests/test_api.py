"""The HTTP surface: /upload then /ask."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from ada.api import app

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample" / "nile_hr_policy_ar.pdf"


def test_health_and_sample_preloaded() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["documents"] >= 1


def test_upload_then_ask() -> None:
    with TestClient(app) as client:
        with SAMPLE.open("rb") as handle:
            upload = client.post(
                "/upload", files={"file": (SAMPLE.name, handle, "application/pdf")}
            )
        assert upload.status_code == 201, upload.text
        document_id = upload.json()["id"]

        ask = client.post(
            "/ask",
            json={"question": "خلال كم ساعة يجب الإبلاغ عن حادث أمني؟", "document_id": document_id},
        )
        assert ask.status_code == 200
        body = ask.json()
        assert body["found"] is True
        assert body["citations"][0]["page"] == 6
        assert "أربع" in body["citations"][0]["quote"]


def test_ask_unknown_document_is_404() -> None:
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "سؤال", "document_id": "nope"})
        assert response.status_code == 404


def test_upload_rejects_non_pdf() -> None:
    with TestClient(app) as client:
        response = client.post("/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
        assert response.status_code == 400


ENGLISH_SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample" / "nile_hr_policy_en.pdf"


def test_health_reports_both_languages() -> None:
    with TestClient(app) as client:
        body = client.get("/health").json()
        assert body["documents"] >= 2
        assert body["languages"] == ["ar", "en"]


def test_upload_and_ask_in_english() -> None:
    with TestClient(app) as client:
        with ENGLISH_SAMPLE.open("rb") as handle:
            upload = client.post(
                "/upload", files={"file": (ENGLISH_SAMPLE.name, handle, "application/pdf")}
            )
        assert upload.status_code == 201, upload.text
        assert upload.json()["language"] == "en"
        document_id = upload.json()["id"]

        ask = client.post(
            "/ask",
            json={"question": "How many hours do I have to report a security incident?",
                  "document_id": document_id},
        )
        assert ask.status_code == 200
        body = ask.json()
        assert body["found"] is True
        assert body["language"] == "en"
        assert body["citations"][0]["page"] == 6
        assert "twenty-four" in body["citations"][0]["quote"]
