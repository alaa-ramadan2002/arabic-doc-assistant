#!/usr/bin/env python3
"""Retrieval eval over the sample Arabic PDF.

For every question in ``eval/questions_ar.json`` we measure:

* recall@k  - the gold page appears among the pages of the top-k retrieved chunks
* MRR       - 1/rank of the first retrieved chunk that sits on the gold page
* citation  - the page the assistant actually cited in its answer
* abstain   - for questions the document does not answer, did it say "not found"

Run:  python scripts/eval_retrieval.py [--json eval/results.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ada.chunk import build_chunks  # noqa: E402
from ada.extract import extract_pdf  # noqa: E402
from ada.pipeline import Assistant  # noqa: E402
from ada.retrieve import ArabicIndex  # noqa: E402

K_VALUES = (1, 3, 5)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", default="eval/questions_ar.json")
    parser.add_argument("--json", default="eval/results.json")
    args = parser.parse_args()

    spec = json.loads((ROOT / args.questions).read_text(encoding="utf-8"))
    pdf_path = ROOT / spec["document"]
    data = pdf_path.read_bytes()

    started = time.perf_counter()
    document = extract_pdf(data, pdf_path.name)
    chunks = build_chunks(document)
    index = ArabicIndex(chunks)
    index_ms = (time.perf_counter() - started) * 1000

    assistant = Assistant()
    info = assistant.add_pdf(data, pdf_path.name)

    rows = []
    for item in spec["questions"]:
        hits = index.search(item["question"], top_k=max(K_VALUES))
        pages = [hit.chunk.page for hit in hits]
        gold = item["gold_page"]
        row: dict = {
            "id": item["id"],
            "question": item["question"],
            "gold_page": gold,
            "answerable": item["answerable"],
            "retrieved_pages": pages,
            "answer": None,
        }
        if item["answerable"]:
            row["recall"] = {f"@{k}": int(gold in pages[:k]) for k in K_VALUES}
            rank = next((i + 1 for i, page in enumerate(pages) if page == gold), None)
            row["mrr"] = round(1 / rank, 4) if rank else 0.0
        else:
            row["recall"] = {f"@{k}": None for k in K_VALUES}
            row["mrr"] = None

        answer = assistant.ask(item["question"], info.id)
        row["found"] = answer.found
        row["cited_page"] = answer.citations[0].page if answer.citations else None
        row["answer"] = answer.text
        row["quote"] = answer.citations[0].quote if answer.citations else None
        rows.append(row)

    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    summary = {
        "document": spec["document"],
        "pages": len(document.pages),
        "chunks": len(chunks),
        "extractor": document.extractor,
        "questions": len(rows),
        "answerable": len(answerable),
        "recall": {
            f"@{k}": round(sum(r["recall"][f"@{k}"] for r in answerable) / len(answerable), 4)
            for k in K_VALUES
        },
        "mrr": round(sum(r["mrr"] for r in answerable) / len(answerable), 4),
        "citation_page_accuracy": round(
            sum(1 for r in answerable if r["found"] and r["cited_page"] == r["gold_page"]) / len(answerable), 4
        ),
        "abstention_accuracy": round(
            sum(1 for r in unanswerable if not r["found"]) / len(unanswerable), 4
        ) if unanswerable else None,
        "index_build_ms": round(index_ms, 1),
    }

    out = {"summary": summary, "rows": rows}
    (ROOT / args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"document : {spec['document']} ({summary['pages']} pages, {summary['chunks']} chunks, "
          f"{summary['extractor']})")
    print(f"questions: {summary['questions']} ({summary['answerable']} answerable, "
          f"{summary['questions'] - summary['answerable']} unanswerable)")
    print()
    header = f"{'id':<5}{'gold':>5}{'retrieved pages':>22}{'R@1':>6}{'R@3':>6}{'R@5':>6}{'MRR':>7}{'cited':>7}{'found':>7}"
    print(header)
    for r in rows:
        recall = r["recall"]
        def fmt(key):
            return "  - " if recall[key] is None else f"{recall[key]:>4}"
        mrr = "  - " if r["mrr"] is None else f"{r['mrr']:.2f}"
        print(f"{r['id']:<5}{str(r['gold_page'] or '-'):>5}{str(r['retrieved_pages']):>22}"
              f"{fmt('@1'):>6}{fmt('@3'):>6}{fmt('@5'):>6}{mrr:>7}{str(r['cited_page'] or '-'):>7}{str(r['found']):>7}")
    print()
    print(f"recall@1 {summary['recall']['@1']:.3f} | recall@3 {summary['recall']['@3']:.3f} | "
          f"recall@5 {summary['recall']['@5']:.3f} | MRR {summary['mrr']:.3f}")
    print(f"citation page accuracy {summary['citation_page_accuracy']:.3f} | "
          f"abstention accuracy {summary['abstention_accuracy']}")
    print(f"index build {summary['index_build_ms']:.0f} ms -> {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
