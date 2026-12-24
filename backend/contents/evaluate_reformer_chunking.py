"""Compare Reformer section and fixed-length chunks with the same lexical ranking."""

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from reformer_search import normalize


DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "reformer"
CHUNK_SIZE = 400
OVERLAP = 80
TOP_K = 3


def section_candidates(chunks):
    candidates = []
    for chunk in chunks:
        if not chunk["motion_name"] or 136 in (chunk["printed_page"], chunk["pdf_page"]):
            continue
        text = "\n".join(
            line for line in chunk["text"].splitlines()
            if "승인 대기" not in line and "approval pending" not in line.casefold()
        ).strip()
        if text:
            candidates.append({**chunk, "text": f"{chunk['section']}\n{text}"})
    return candidates


def fixed_candidates(sections):
    pages = defaultdict(list)
    for chunk in sections:
        key = (chunk["motion_name"], chunk["pdf_page"], chunk["printed_page"])
        pages[key].append(chunk["text"])

    candidates = []
    for (motion, pdf_page, printed_page), bodies in pages.items():
        text = "\n".join(bodies)
        for start in range(0, len(text), CHUNK_SIZE - OVERLAP):
            end = start + CHUNK_SIZE
            candidates.append({
                "motion_name": motion,
                "pdf_page": pdf_page,
                "printed_page": printed_page,
                "text": text[start:end],
            })
            if end >= len(text):
                break
    return candidates


def rank(candidates, case):
    motion = normalize(case["motion"])
    groups = [{normalize(term) for term in group} for group in case["keyword_groups"]]
    scored = []
    for chunk in candidates:
        if normalize(chunk["motion_name"]) != motion:
            continue
        text = f' {normalize(chunk["text"])} '
        hits = sum(any(f" {term} " in text for term in group if term) for group in groups)
        if hits:
            scored.append((hits, chunk))
    scored.sort(key=lambda item: -item[0])
    return [chunk for _, chunk in scored[:TOP_K]]


def assess(candidates, cases):
    totals = dict(expected=0, evidence_hits=0, page_hits=0, out_of_scope=0, false_positives=0)
    results = []
    for case in cases:
        matches = rank(candidates, case)
        pages = [
            {"pdf_page": chunk["pdf_page"], "printed_page": chunk["printed_page"]}
            for chunk in matches
        ]
        result = {"id": case["id"], "pages": pages}
        expected = case.get("expected")
        result["expected_pdf_page"] = expected["pdf_page"] if expected is not None else None
        if expected is None:
            totals["out_of_scope"] += 1
            result["false_positive"] = bool(matches)
            totals["false_positives"] += bool(matches)
        else:
            totals["expected"] += 1
            correct_page = [
                (rank, chunk) for rank, chunk in enumerate(matches, start=1)
                if chunk["pdf_page"] == expected["pdf_page"]
            ]
            anchor = normalize(expected["evidence"])
            result["page_hit"] = bool(correct_page)
            result["evidence_rank"] = next(
                (rank for rank, chunk in correct_page
                 if f" {anchor} " in f' {normalize(chunk["text"])} '),
                None,
            )
            result["evidence_hit"] = result["evidence_rank"] is not None
            totals["page_hits"] += result["page_hit"]
            totals["evidence_hits"] += result["evidence_hit"]
        results.append(result)
    return {"chunks": len(candidates), "totals": totals, "results": results}


def render_markdown(report):
    run = report["run"]
    conditions = report["conditions"]
    a = report["A_sections"]
    b = report["B_fixed"]
    lines = [
        "# 리포머 청킹 A/B · 1차 검색 비교",
        "",
        f"실행 시각 {run['started_at']} · 질문 {run['case_count']}개 · 상위 {conditions['top_k']}개",
        "",
        f"- **A**는 소제목과 본문을 한 청크에 담고, **B**는 이 청크들을 같은 동작·PDF 쪽 안에서 이어 붙여 "
        f"{conditions['chunk_size']}자씩 나누고 {conditions['overlap']}자씩 겹칩니다.",
        "- A와 B는 같은 동작과 사전 지정 키워드로 검색합니다. 소제목과 본문에서 찾은 키워드 묶음 수로 "
        "정렬하고, 동점은 청크 순서를 따릅니다.",
        "- 동작명이 없는 청크, 136쪽, 승인 대기 표시가 있는 줄은 공통으로 제외합니다.",
        "- 상위 청크에 정답 PDF 쪽수와 근거 구절이 함께 있으면 근거 적중으로 집계합니다. "
        "범위 밖 질문에서 결과를 하나라도 반환하면 오탐으로 집계합니다.",
        "",
        "## 전체 비교",
        "",
        "| 지표 | A · 동작·소제목 | B · 고정 길이 |",
        "|---|---:|---:|",
        f"| 청크 수 | {a['chunks']} | {b['chunks']} |",
    ]
    for label, hits, count in (
        ("정답 근거 적중", "evidence_hits", "expected"),
        ("정답 쪽수 적중", "page_hits", "expected"),
        ("범위 밖 질문 오탐", "false_positives", "out_of_scope"),
    ):
        values = []
        for side in (a, b):
            totals = side["totals"]
            values.append(f"{totals[hits]}/{totals[count]}" if totals[count] else "—")
        lines.append(f"| {label} | {values[0]} | {values[1]} |")

    lines.extend([
        "",
        "## 질문별 비교",
        "",
        "| 질문 ID | 정답 PDF 쪽 | A 결과 | B 결과 | 비교 |",
        "|---|---:|---|---|---|",
    ])

    def describe(result):
        pages = ", ".join(str(page["pdf_page"]) for page in result["pages"]) or "없음"
        if "false_positive" in result:
            status = "오탐" if result["false_positive"] else "오탐 없음"
        elif result["evidence_rank"] is not None:
            status = f"근거 {result['evidence_rank']}위"
        else:
            status = "쪽수만 적중" if result["page_hit"] else "미적중"
        return f"{status} ({pages})"

    for left, right in zip(a["results"], b["results"], strict=True):
        expected = left["expected_pdf_page"]
        if expected is None:
            verdict = {
                (True, True): "양쪽 오탐",
                (True, False): "A만 오탐",
                (False, True): "B만 오탐",
                (False, False): "오탐 없음",
            }[left["false_positive"], right["false_positive"]]
        else:
            verdict = {
                (True, True): "양쪽 적중",
                (True, False): "A만 적중",
                (False, True): "B만 적중",
                (False, False): "양쪽 미적중",
            }[left["evidence_hit"], right["evidence_hit"]]
        reference = "범위 밖" if expected is None else str(expected)
        lines.append(f"| `{left['id']}` | {reference} | {describe(left)} | {describe(right)} | {verdict} |")

    lines.extend([
        "",
        "A와 B 결과 괄호의 숫자는 검색 순서대로 나열한 반환 PDF 쪽수입니다.",
        "",
        "## 재실행",
        "",
        "같은 리포머 청크와 질문 세트를 `data/reformer/`에 둔 뒤 프로젝트 루트에서 실행합니다.",
        "",
        "```powershell",
        "uv run --locked python backend/contents/evaluate_reformer_chunking.py",
        "```",
        "",
        "이 결과는 사전 지정 키워드로 검색한 성능입니다. LLM 연결 후 최종 답변은 같은 질문 ID로 대조합니다.",
        "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DATA_DIR / "reformer_chunking_cases.json")
    parser.add_argument("--sections", type=Path, default=DATA_DIR / "reformer_section_chunks.json")
    args = parser.parse_args()
    try:
        case_bytes = args.cases.read_bytes()
        source_bytes = args.sections.read_bytes()
        cases = json.loads(case_bytes)
        sections = section_candidates(json.loads(source_bytes)["chunks"])
        if not cases or not sections:
            raise ValueError("At least one evaluation case and one motion chunk are required.")
        available_motions = {normalize(chunk["motion_name"]) for chunk in sections}
        seen_ids = set()
        for case in cases:
            case_id = case["id"]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", case_id) or case_id in seen_ids:
                raise ValueError("Case IDs must be unique and use letters, digits, underscores or dashes.")
            seen_ids.add(case_id)
            if normalize(case["motion"]) not in available_motions:
                raise ValueError("A case describes a motion missing from the comparison corpus.")
            expected = case.get("expected")
            if expected is not None and not normalize(expected["evidence"]):
                raise ValueError("An in-scope case needs an evidence phrase.")
        run_time = datetime.now().astimezone()
        results = {
            "run": {
                "stage": "retrieval",
                "started_at": run_time.isoformat(),
                "case_count": len(cases),
                "cases_sha256": sha256(case_bytes).hexdigest(),
                "sections_sha256": sha256(source_bytes).hexdigest(),
                "evaluator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
            },
            "conditions": {"chunk_size": CHUNK_SIZE, "overlap": OVERLAP, "top_k": TOP_K},
            "A_sections": assess(sections, cases),
            "B_fixed": assess(fixed_candidates(sections), cases),
        }
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        parser.exit(2, f"Cannot run comparison ({type(error).__name__}). Check the local JSON files.\n")
    except ValueError as error:
        parser.exit(2, f"Cannot run comparison: {error}\n")
    stem = DATA_DIR / f"reformer_chunking_ab_retrieval_{run_time:%Y%m%d_%H%M%S_%f}"
    json_path = stem.with_suffix(".json")
    markdown_path = stem.with_suffix(".md")
    json_report = json.dumps(results, ensure_ascii=False, indent=2) + "\n"
    try:
        with json_path.open("x", encoding="utf-8") as handle:
            handle.write(json_report)
        with markdown_path.open("x", encoding="utf-8") as handle:
            handle.write(render_markdown(results))
    except OSError as error:
        parser.exit(2, f"Cannot save reports: {error}\n")

    print(json_report, end="")
    print(f"Saved JSON: {json_path}", file=sys.stderr)
    print(f"Saved Markdown: {markdown_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
