"""PDF -> per-page text, with the extractor that works best for Arabic.

Order of preference:

1. ``pdftotext`` (poppler). It is the only mainstream extractor that reorders
   RTL text into logical order, so it gives the cleanest Arabic.
2. PyMuPDF. Pure pip install, no system binary. Its word boxes let us rebuild
   reading order right-to-left, which is close to poppler but not identical.
3. pypdf. Last resort.

``ExtractedDocument.extractor`` records which one was used, and the API exposes
it, so a demo never silently runs on the weakest path.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass


class ExtractionError(RuntimeError):
    """Raised when no extractor could read the PDF."""


@dataclass(frozen=True)
class Page:
    number: int
    text: str


@dataclass(frozen=True)
class ExtractedDocument:
    name: str
    pages: tuple[Page, ...]
    extractor: str

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)


_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")
_DIGIT_TOKEN_RE = re.compile(
    r"^[0-9\u0660-\u0669\u06f0-\u06f9.,:%()\[\]\-]+$"
)
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
#: poppler keeps the bidi order of a number in brackets as "( )٣٠" and leaves a
#: space before an Arabic comma; both are cosmetic but they show up in quotes
_EMPTY_PARENS_RE = re.compile(r"\(\s*\)\s*([0-9\u0660-\u0669][0-9\u0660-\u0669.,]*)")
_CLOSE_PAREN_RE = re.compile(r"\)(?=[\u0621-\u064a])")
_SPACE_BEFORE_COMMA_RE = re.compile(r"\s+\u060c")
_COMMA_SPACE_RE = re.compile(r"\u060c(?=[^\s])")
#: a haraka left without its base letter by the PDF text layer
_GLUED_SCRIPT_RE = re.compile(r"([A-Za-z0-9])(?=[\u0621-\u064a])")
_ORPHAN_MARK_RE = re.compile(r"(?<![\u0620-\u06ff])[\u064b-\u065f\u0670\u0640]+")


#: a PDF hard-wraps every visual line; a line is only a real break if it ends
#: like a sentence (or is short enough to be a heading)
_TERMINAL = (".", "!", "?", "\u061f", "\u061b", ";", ":")
MIN_REFLOW_CHARS = 45


def _reflow(lines: list[str]) -> list[str]:
    """Join hard-wrapped lines back into paragraphs.

    A PDF hard-wraps every visual line, so a line break is usually not a real
    break. Two signals decide it: a line that ends with terminal punctuation
    closes what came before it, and a line shorter than ``MIN_REFLOW_CHARS`` is a
    heading, which closes it too. Anything else that ends without punctuation is
    a sentence the PDF wrapped, and the break is dropped even when the extractor
    put a blank line in the middle of the sentence (poppler does this whenever
    the wrap lands on a new block). Getting this wrong truncates the quote a
    citation carries, so it is worth the care.
    """
    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if not out:
            out.append(line)
            continue
        previous = out[-1]
        if previous.endswith(_TERMINAL) or len(previous) < MIN_REFLOW_CHARS:
            out.append(line)
        elif previous.endswith("-") and line[:1].isalnum():
            # keep every character of the source, just drop the line break
            out[-1] = previous + line
        else:
            out[-1] = previous + " " + line
    return out


def _clean(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = _ORPHAN_MARK_RE.sub("", text)
    text = _GLUED_SCRIPT_RE.sub(r"\1 ", text)
    text = _EMPTY_PARENS_RE.sub(r"(\1)", text)
    text = _CLOSE_PAREN_RE.sub(") ", text)
    text = _SPACE_BEFORE_COMMA_RE.sub("\u060c", text)
    text = _COMMA_SPACE_RE.sub("\u060c ", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    lines = _reflow(text.split("\n"))
    return _MULTI_NEWLINE_RE.sub("\n\n", "\n".join(lines)).strip()


def _poppler_pages(data: bytes) -> list[str]:
    binary = shutil.which("pdftotext")
    if not binary:
        raise ExtractionError("pdftotext not installed")
    proc = subprocess.run(
        [binary, "-enc", "UTF-8", "-q", "-", "-"],
        input=data, capture_output=True, timeout=120,
    )
    if proc.returncode != 0:
        raise ExtractionError(proc.stderr.decode("utf-8", "replace") or "pdftotext failed")
    pages = proc.stdout.decode("utf-8", "replace").split("\f")
    while pages and not pages[-1].strip():
        pages.pop()
    if not pages:
        raise ExtractionError("pdftotext returned nothing")
    return pages


def _pymupdf_page_text(page) -> str:
    """Rebuild reading order from word boxes, right-to-left for Arabic lines."""
    words = page.get_text("words")
    if not words:
        return page.get_text("text")
    lines: dict[float, list[tuple]] = {}
    for word in words:
        lines.setdefault(round(word[3], 1), []).append(word)
    out: list[str] = []
    for baseline in sorted(lines):
        row = sorted(lines[baseline], key=lambda w: w[0])
        text_len = sum(len(w[4]) for w in row) or 1
        arabic_len = sum(len(_ARABIC_RE.findall(w[4])) for w in row)
        rtl = arabic_len / text_len > 0.4
        if rtl:
            row.reverse()
        parts: list[str] = []
        for word in row:
            token = word[4]
            if rtl and _DIGIT_TOKEN_RE.match(token):
                # digit runs come out of an RTL line mirrored (")٠٣(" for "(٣٠)").
                # Latin and Arabic runs are already in order.
                token = token[::-1]
            parts.append(token)
        out.append(" ".join(parts))
    return "\n".join(out)


def _pymupdf_pages(data: bytes) -> list[str]:
    try:
        import pymupdf
    except ImportError:  # pragma: no cover - older builds ship as `fitz`
        import fitz as pymupdf  # type: ignore
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        return [_pymupdf_page_text(page) for page in doc]
    finally:
        doc.close()


def _pypdf_pages(data: bytes) -> list[str]:
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return [page.extract_text() or "" for page in reader.pages]


_EXTRACTORS = (
    (_poppler_pages, "poppler"),
    (_pymupdf_pages, "pymupdf"),
    (_pypdf_pages, "pypdf"),
)


def extract_pdf(data: bytes, name: str) -> ExtractedDocument:
    """Extract per-page text from ``data`` using the best available extractor."""
    errors: list[str] = []
    for extractor, label in _EXTRACTORS:
        try:
            raw_pages = extractor(data)
        except Exception as exc:  # noqa: BLE001 - try the next extractor
            errors.append(f"{label}: {exc}")
            continue
        pages = tuple(
            Page(number=i, text=_clean(text))
            for i, text in enumerate(raw_pages, start=1)
        )
        if any(page.text for page in pages):
            return ExtractedDocument(name=name, pages=pages, extractor=label)
        errors.append(f"{label}: no text layer")
    raise ExtractionError("could not read this PDF (" + "; ".join(errors) + ")")
