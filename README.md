# Arabic Doc Assistant

Upload an Arabic PDF, ask a question in Arabic, get the answer back with the document, the page number and the exact quoted span it came from. Runs offline: no API key, no model download, no paid service.

![Arabic Doc Assistant answering a question about an Arabic HR policy PDF](docs/screenshot.png)

## What it does

- Reads the Arabic text layer of a PDF, page by page.
- Normalises the Arabic before anything is indexed, so spelling variants still match.
- Retrieves with BM25 over Arabic words plus a character-trigram field, in pure Python.
- Answers by quoting the best matching sentence and citing **document + page + character span**, and highlights that span on the source page in the UI.
- Says "لم أجد إجابة عن هذا السؤال في المستند" when the document does not cover the question, instead of inventing one.
- Serves it two ways: a FastAPI service (`/upload`, `/ask`) and a Gradio UI.

## Architecture

`ada/extract.py` pulls per-page text out of the PDF (poppler first, PyMuPDF then pypdf); `ada/normalize.py` folds the Arabic into one canonical form and keeps a character map back to the original page; `ada/chunk.py` cuts each page into sentence groups with their offsets; `ada/retrieve.py` builds two BM25 indexes over those chunks (words, and character trigrams) and blends the scores; `ada/answer.py` takes the top chunk, picks the sentence that covers most of the question, and returns it with its citation, or refuses if coverage is too low; `ada/pipeline.py` holds the documents and ties it together for both `ada/api.py` and `ada/ui.py`. Everything is typed, dependency-light and in memory, so a single process serves both the API and the UI.

## Run it

```bash
pip install -r requirements.txt
python -m uvicorn ada.api:app --port 8000   # API + interactive docs at http://127.0.0.1:8000/docs
python -m ada.ui                            # browser UI at http://127.0.0.1:7860
```

Ask the service:

```bash
curl -s -X POST http://127.0.0.1:8000/upload \
  -F "file=@data/sample/nile_hr_policy_ar.pdf;type=application/pdf"

curl -s -X POST http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d '{"question":"كم يوم إجازة سنوية يستحق الموظف؟"}'
```

```json
{
  "found": true,
  "answer": "يستحق الموظف إجازة سنوية مدفوعة الأجر مقدارها ثلاثون (٣٠) يوماً لكل سنة خدمة كاملة.",
  "citations": [{"document": "nile_hr_policy_ar.pdf", "page": 3, "start": 18, "end": 101, "quote": "…"}],
  "method": "bm25-word+char3"
}
```

The bundled sample loads on startup, so `/ask` works without uploading anything. `data/sample/nile_hr_policy_ar.pdf` is a synthetic 7-page HR policy document for a fictional company, written for this repo.

**Arabic text layers:** install poppler for the best extraction (`apt install poppler-utils`, `brew install poppler`). Without it the app falls back to PyMuPDF, which reads the same PDFs but can put RTL lines back together slightly differently. `/health` and the UI both show which extractor is in use. Extraction is not perfect on any Arabic PDF: you will still see the occasional artifact in a quote, such as a space landing inside a word where the PDF split a glyph cluster (`تتكّو ن` for `تتكوّن`). The normaliser repairs diacritics, ligature forms, digits and bidi marks; it does not guess at glyph splits.

## The eval

`eval/questions_ar.json` holds 21 Arabic questions over the sample document: 17 the document answers, 4 it does not. `python scripts/eval_retrieval.py` re-runs them and writes `eval/results.json`.

| metric | score |
| --- | --- |
| recall@1 (page) | **1.000** (17/17) |
| recall@3 (page) | **1.000** |
| recall@5 (page) | **1.000** |
| MRR | **1.000** |
| citation page correct in the answer | **1.000** (17/17) |
| abstention on the 4 unanswerable questions | **1.000** (4/4 refused) |
| index build, 7 pages / 18 chunks | 19 ms |

Four of the seventeen (`q18`-`q21`) are paraphrases that avoid the document's own wording, for example *إجازة الأمومة* for *إجازة وضع*; those pass too, which surprised me.

Read this as a smoke test, not a benchmark. The corpus is one 7-page document with 18 chunks, and the questions were written against it, so a perfect score says the pipeline is wired correctly, not that it generalises. The number I would defend in a conversation is the abstention one: on a real corpus the interesting failure is a confident answer with a wrong page, and here the assistant refuses instead of citing something irrelevant.

## Arabic handling

Everything below happens in `ada/normalize.py` before indexing, in the query, and in the citation offsets, so the highlighted span still points at the untouched original text:

- alef forms folded: `آ أ إ ٱ` → `ا`
- `ة` → `ه`, `ى` → `ي`, `ؤ` → `و`, `ئ` → `ي`, bare `ء` dropped
- tatweel (kashida) removed, so `الإجــازة` matches `الإجازة`
- harakat, tanween, shadda and Quranic marks removed
- Arabic-Indic `٢٠٢٦` and Extended Arabic-Indic `۱۲۳` digits → `2026` / `123`, so a question typed with ASCII digits still matches a document that uses Arabic-Indic ones
- Arabic punctuation `، ؛ ؟` mapped to `, ; ?`
- NFKC folds Arabic presentation forms, which is what shaped glyphs look like when a PDF text layer stores them
- bidi and zero-width control characters from the extractor stripped
- light stemming: the article and attached prepositions (`ال`, `وال`, `بال`, `لل`, `ل`, `ب`) are stripped from both sides

## Optional upgrades

Both are off unless the dependency/key is present, and the default path never touches them:

- `pip install -r requirements-optional.txt` and, if `sentence-transformers` imports, the index adds a dense field and blends it with BM25 (`ADA_EMBEDDINGS=0` forces it off).
- With `OPENAI_API_KEY` set, `ada/optional.py` asks an OpenAI-compatible chat endpoint to phrase the answer from the retrieved spans only; the citations stay exactly as retrieved. `ADA_LLM_MODEL` and `ADA_LLM_BASE_URL` override the defaults.

Neither path is covered by the tests here (no model and no key in this environment), so treat them as wiring rather than as measured behaviour. What *is* measured is the default BM25 path above.

## Tests

```bash
python -m pytest        # 23 tests: normalisation, pipeline, HTTP
```

## Production note

The same shape is what I run in production: hard Arabic normalisation before indexing, extractive answers that must carry a page-level citation, and an explicit refusal when retrieval finds nothing. The difference there is scale (a vector store instead of an in-memory BM25 index) and an LLM layer for phrasing; the retrieval contract is the same.

## Layout

```
ada/normalize.py   Arabic normalisation + offsets
ada/extract.py     PDF -> per-page text (poppler / PyMuPDF / pypdf)
ada/chunk.py       sentence chunks with offsets
ada/retrieve.py    BM25 word + char-trigram index
ada/answer.py      citations, refusal
ada/pipeline.py    document store
ada/api.py         FastAPI: /upload, /ask
ada/ui.py          Gradio UI
scripts/           eval + sample-PDF generator
tests/             pytest suite
data/sample/       sample Arabic PDF
eval/              questions and results
```

MIT licensed. No secrets, no telemetry, no network calls on the default path.
