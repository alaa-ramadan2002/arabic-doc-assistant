# Doc Assistant: Arabic + English

Ask a question about an Arabic or English PDF and get the answer back with the document, the page number and the exact quoted span it came from. Runs offline: no API key, no model download, no paid service.

![Doc Assistant answering an Arabic question about an Arabic HR policy PDF](docs/screenshot.png)

![Doc Assistant answering an English question about an English HR policy PDF](docs/screenshot_en.png)

## What it does

- Reads the text layer of a PDF, page by page, in Arabic or English.
- Detects the language of every page, chunk and question, then normalises accordingly: Arabic spelling variants are folded, English plurals are folded, and each language gets its own stopword list.
- Retrieves with BM25 over words plus a character-trigram field, in pure Python.
- Answers by quoting the best matching sentence and citing **document + page + character span**, and highlights that span on the source page in the UI.
- Refuses in the language the question was asked in when the document does not cover it: "لم أجد إجابة عن هذا السؤال في المستند." or "No answer found in this document."
- Serves it two ways: a FastAPI service (`/upload`, `/ask`) and a Gradio UI.

## Architecture

`ada/extract.py` pulls per-page text out of the PDF (poppler first, PyMuPDF then pypdf) and reflows hard-wrapped lines so a citation is a whole sentence; `ada/lang.py` tags every page, chunk and question as Arabic, English or mixed; `ada/normalize.py` folds the text into one canonical form per language and keeps a character map back to the original page; `ada/chunk.py` cuts each page into sentence groups with their offsets; `ada/retrieve.py` builds two BM25 indexes over those chunks (words, and character trigrams) and blends the scores; `ada/answer.py` takes the top chunk, picks the sentence that covers most of the question, and returns it with its citation, or refuses if coverage is too low; `ada/pipeline.py` holds the documents and ties it together for both `ada/api.py` and `ada/ui.py`. Everything is typed, dependency-light and in memory, so a single process serves both the API and the UI.

## Run it

```bash
pip install -r requirements.txt
python -m uvicorn ada.api:app --port 8000   # API + interactive docs at http://127.0.0.1:8000/docs
python -m ada.ui                            # browser UI at http://127.0.0.1:7860
```

Ask the service in either language:

```bash
curl -s -X POST http://127.0.0.1:8000/upload \
  -F "file=@data/sample/nile_hr_policy_ar.pdf;type=application/pdf"

curl -s -X POST http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d '{"question":"كم يوم إجازة سنوية يستحق الموظف؟"}'

curl -s -X POST http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d '{"question":"How many days of annual leave does an employee get?"}'
```

```json
{
  "found": true,
  "answer": "An employee earns paid annual leave of thirty (30) days for each completed year of service.",
  "citations": [{"document": "nile_hr_policy_en.pdf", "page": 3, "start": 13, "end": 104, "quote": "…"}],
  "method": "bm25-word+char3",
  "language": "en"
}
```

Both bundled samples load on startup, so `/ask` works without uploading anything. `data/sample/nile_hr_policy_ar.pdf` and `data/sample/nile_hr_policy_en.pdf` are a synthetic 7-page HR policy for a fictional company, written for this repo, one per language and stating the same facts.

**Arabic text layers:** install poppler for the best extraction (`apt install poppler-utils`, `brew install poppler`). Without it the app falls back to PyMuPDF, which reads the same PDFs but can put RTL lines back together slightly differently. `/health` and the UI both show which extractor is in use. Extraction is not perfect on any Arabic PDF: you will still see the occasional artifact in a quote, such as a space landing inside a word where the PDF split a glyph cluster (`تتكّو ن` for `تتكوّن`). The normaliser repairs diacritics, ligature forms, digits and bidi marks; it does not guess at glyph splits.

## Language detection

One rule, in `ada/lang.py`: count the Arabic letters and the Latin letters in a piece of text and compare the shares, so a page, a chunk and a question each get a tag (`ar`, `en` or `mixed`) with no model and no dependency. Digits and punctuation are ignored because a page of numbers says nothing about its language. The tag picks the tokeniser (Arabic article stripping versus English plural folding), picks the refusal message, and breaks ranking ties in favour of the language the question was asked in. The two scripts share almost no characters, so a token from one language cannot score against the other at all.

## The eval

Two suites, one per language: `eval/questions_ar.json` and `eval/questions_en.json`, 21 questions each over the matching sample, 17 the document answers and 4 it does not. The English set is a twin of the Arabic one: same questions, same expected pages, over the English document. `python scripts/eval_retrieval.py` re-runs both and writes `eval/results.json`.

| metric | Arabic | English |
| --- | --- | --- |
| recall@1 (page) | **1.000** (17/17) | **1.000** (17/17) |
| recall@3 (page) | **1.000** | **1.000** |
| recall@5 (page) | **1.000** | **1.000** |
| MRR | **1.000** | **1.000** |
| citation page correct in the answer | **1.000** (17/17) | **1.000** (17/17) |
| abstention on the 4 unanswerable questions | **1.000** (4/4 refused) | **1.000** (4/4 refused) |
| index build, 7 pages / 16 chunks | 15 ms | 12 ms |

The script also runs a **mixed-corpus pass**: both documents in one assistant, every question asked with no document filter. Both languages hold at 1.000 for citing the right document, the right page, and refusing the questions neither document covers. That is the check that adding the second language did not degrade the first.

Four of the seventeen in each suite (`q18`-`q21`) are paraphrases that avoid the document's own wording, for example *إجازة الأمومة* for *إجازة وضع*, or "paid time off" for "annual leave"; those pass too, which surprised me.

Read this as a smoke test, not a benchmark. Each corpus is one 7-page document with 16 chunks, and the questions were written against it, so a perfect score says the pipeline is wired correctly, not that it generalises. The number I would defend in a conversation is the abstention one: on a real corpus the interesting failure is a confident answer with a wrong page, and here the assistant refuses instead of citing something irrelevant.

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

## English handling

- NFKC plus lowercasing, which also expands the typographic ligatures a PDF text layer often stores (`ﬁ` → `fi`)
- a stopword list of its own, so English function words never reach the index
- plural folding only: `policies` → `policy`, `employees` → `employee`, `classes` → `class`, while `status`, `business` and `analysis` are left alone. Dropping `-ing` and `-ed` as well would fold `leaving` onto `leav` and start merging words that mean different things, which costs more precision than it buys
- the same character-trigram field, which catches hyphenation and hard wraps that survive extraction

## Optional upgrades

Both are off unless the dependency/key is present, and the default path never touches them:

- `pip install -r requirements-optional.txt` and, if `sentence-transformers` imports, the index adds a dense field and blends it with BM25 (`ADA_EMBEDDINGS=0` forces it off).
- With `OPENAI_API_KEY` set, `ada/optional.py` asks an OpenAI-compatible chat endpoint to phrase the answer from the retrieved spans only, in the question's language; the citations stay exactly as retrieved. `ADA_LLM_MODEL` and `ADA_LLM_BASE_URL` override the defaults.

Neither path is covered by the tests here (no model and no key in this environment), so treat them as wiring rather than as measured behaviour. What *is* measured is the default BM25 path above.

## Tests

```bash
python -m pytest        # 50 tests: normalisation, language detection, extraction, pipeline, HTTP
```

## Production note

The same shape is what I run in production: hard normalisation before indexing, extractive answers that must carry a page-level citation, and an explicit refusal when retrieval finds nothing. The difference there is scale (a vector store instead of an in-memory BM25 index) and an LLM layer for phrasing; the retrieval contract is the same, and so is the language tagging, which is what lets one index serve both languages.

## Layout

```
ada/lang.py        language detection (Arabic / English / mixed)
ada/normalize.py   Arabic + English normalisation, offsets
ada/extract.py     PDF -> per-page text (poppler / PyMuPDF / pypdf), line reflow
ada/chunk.py       sentence chunks with offsets and language tags
ada/retrieve.py    BM25 word + char-trigram index
ada/answer.py      citations, refusal in the question's language
ada/pipeline.py    document store
ada/api.py         FastAPI: /upload, /ask
ada/ui.py          Gradio UI
scripts/           eval + sample-PDF generator
tests/             pytest suite
data/sample/       sample PDFs, one per language
eval/              question sets and results
```

MIT licensed. No secrets, no telemetry, no network calls on the default path.
