import argparse
import json
import re
import sys
from collections import Counter
from hashlib import file_digest
from pathlib import Path

ROOT = Path.cwd()
MAT_DIR = ROOT / "data" / "mat"
AB_DIR = MAT_DIR / "ab"
sys.path.insert(0, str(ROOT / "backend" / "contents"))

from chunk_reformer_sections import split_heading
from evaluate_reformer_chunking import assess, fixed_candidates
from extract_reformer_pages import extract_pages, write_json
from reformer_search import normalize

SPREADS = [8, 12, 18, 24, 32, 64, 72, 96, 114, 128, 130, 140]
FRONT_TOPICS = [
    ("Starting Position", [["starting position", "start position"], ["initial position", "set up"]]),
    ("Movement & Breathing", [["movement"], ["breathing", "exhale", "inhale"]]),
    ("Finishing Cues", [["finishing cues", "finish"], ["return", "release", "rest"]]),
    ("Exercise Focus & Anatomy", [["exercise focus", "anatomy"], ["purpose", "primary", "muscles"]]),
]
BACK_TOPICS = [
    ("Caution", [["caution", "precaution"], ["avoid", "reduce", "stop"]]),
    ("Common mistake", [["common mistake", "error"], ["compensation", "mistake"]]),
    ("Correction", [["correction", "correct"], ["adjust", "fix"]]),
    ("Variations", [["variations", "variation"], ["regression", "progression"]]),
]
OUTSIDE = [
    ["refund", "reimbursement"], ["parking", "parking fee"], ["booking", "reservation"],
    ["certificate fee", "accreditation cost"], ["payment", "invoice"], ["shipping", "delivery fee"],
]

def mat_heading(line):
    if line.casefold() in {"set up", "setup"}:
        return "Set up", ""
    match = re.match(r"^(Set up|Setup)[\t ]{2,}(\S.*)$", line, flags=re.I)
    if match:
        return "Set up", match[2]
    return split_heading(line)

def sections(page, motion, start):
    lines = [line.strip() for line in page["text"].splitlines() if line.strip()]
    if lines[-1] == str(page["printed_page"]):
        lines.pop()
    title = "Exercise introduction" if start else "Page text"
    chunks = []
    body = []

    def flush():
        if body:
            chunks.append({
                "motion_name": motion, "section": title,
                "pdf_page": page["pdf_page"], "printed_page": page["printed_page"],
                "text": "\n".join(body),
            })

    for line in lines[start:]:
        if "approval pending" in line.casefold() or "승인 대기" in line:
            continue
        label, text = mat_heading(line)
        if label:
            flush()
            title, body = label, []
        if text:
            body.append(text)
    flush()
    return chunks

def select_pdf(filename, parser):
    files = sorted(
        path for path in MAT_DIR.glob("*")
        if path.is_file() and path.suffix.lower() == ".pdf"
    )
    if filename:
        files = [path for path in files if path.name == filename]
    if len(files) != 1:
        parser.error("Put one PDF in data/mat/ or specify its filename with --pdf.")
    selected = files[0].resolve()
    if selected.parent != MAT_DIR.resolve():
        parser.error("The selected PDF must be a file inside data/mat/.")
    return selected


def prepare(manual, parser):
    page_map = {number: number for start in SPREADS for number in (start, start + 1)}
    pdf_pages = {p["pdf_page"]: p for p in extract_pages(manual, printed_pages=page_map) if p["pdf_page"] in page_map}
    if len(pdf_pages) != len(page_map) or any(p["printed_page"] != i for i, p in pdf_pages.items()):
        parser.error("The printed page numbers do not match the selected Mat manual pages.")
    source, cases, motions = [], [], []
    for index, start in enumerate(SPREADS):
        first, second = pdf_pages[start], pdf_pages[start + 1]
        lines = [line.strip() for line in first["text"].splitlines() if line.strip()]
        first_heading = next(i for i, line in enumerate(lines) if mat_heading(line)[0] == "Exercise Focus & Anatomy")
        assert first_heading >= 2
        motion = lines[1]
        assert motion and motion not in motions
        motions.append(motion)
        first_sections = sections(first, motion, 2)
        second_sections = sections(second, motion, 0)
        source.extend(first_sections + second_sections)
        for topic_index, (pool, choices) in enumerate(((first_sections, FRONT_TOPICS), (second_sections, BACK_TOPICS))):
            title, keywords = choices[index % len(choices)]
            matched = [chunk for chunk in pool if chunk["section"] == title]
            if len(matched) != 1:
                raise ValueError(f"Cannot confirm one target topic at PDF page {start + topic_index}: {title}")
            body = normalize(matched[0]["text"]).split()
            if not body:
                parser.error(f"No evidence text for {title} on PDF page {start + topic_index}.")
            anchor = " ".join(body[:min(9, len(body))])
            cases.append({
                "id": f"mat-{index + 1:02}-{topic_index + 1}", "motion": motion,
                "keyword_groups": keywords,
                "expected": {"pdf_page": start + topic_index, "evidence": anchor},
            })
    cases.extend({"id": f"outside-{i+1}", "motion": motions[i * 2], "keyword_groups": [terms], "expected": None}
                 for i, terms in enumerate(OUTSIDE))
    with manual.open("rb") as stream:
        pdf_sha256 = file_digest(stream, "sha256").hexdigest()
    AB_DIR.mkdir(exist_ok=True)
    write_json(MAT_DIR / "mat_pages.json", {"pdf_sha256": pdf_sha256, "pages": list(pdf_pages.values())})
    write_json(MAT_DIR / "mat_section_chunks.json", {"pdf_sha256": pdf_sha256, "chunks": source})
    write_json(AB_DIR / "cases-30.json", cases)
    print(f"Prepared {len(motions)} motions, {len(pdf_pages)} pages, {len(source)} sections, {len(cases)} cases.")


def evaluate(source, cases):
    a = [{**chunk, "text": f"{chunk['section']}\n{chunk['text']}"} for chunk in source]
    b = fixed_candidates(a)
    if not all(case["expected"] is None or any(
        chunk["motion_name"] == case["motion"] and chunk["pdf_page"] == case["expected"]["pdf_page"]
        and f" {normalize(case['expected']['evidence'])} " in f" {normalize(chunk['text'])} "
        for chunk in a
    ) for case in cases):
        raise ValueError("Saved cases do not match the saved Mat sections.")
    results = {label: assess(chunks, cases) for label, chunks in (("A", a), ("B", b))}
    summary = {"cases": len(cases), "comparison": {}}
    for variant, result in results.items():
        summary[variant] = {"chunks": result["chunks"], **result["totals"],
                            "evidence_first": sum(row.get("evidence_rank") == 1 for row in result["results"])}
    comparisons = Counter(
        f"{int(left['evidence_hit'])}{int(right['evidence_hit'])}"
        for left, right in zip(results["A"]["results"], results["B"]["results"], strict=True)
        if "evidence_hit" in left
    )
    summary["comparison"] = dict(comparisons)
    return summary, results


def report_markdown(summary, name):
    lines = [
        f"# Mat chunking A/B - {name}",
        "",
        f"Cases: {summary['cases']}. Top 3 lexical results.",
        "",
        "| Metric | A: sections | B: 400 characters, 80 overlap |",
        "|---|---:|---:|",
    ]
    for label, metric, denominator in (
        ("Chunks", "chunks", None),
        ("Evidence in top 3", "evidence_hits", "expected"),
        ("Evidence at rank 1", "evidence_first", "expected"),
        ("Reference page in top 3", "page_hits", "expected"),
        ("Out-of-scope false positives", "false_positives", "out_of_scope"),
    ):
        values = [str(summary[key][metric]) for key in ("A", "B")]
        if denominator:
            values = [f"{value}/{summary[key][denominator]}" for value, key in zip(values, ("A", "B"))]
        lines.append(f"| {label} | {values[0]} | {values[1]} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Prepare, pilot, or run the local Mat chunking comparison.")
    parser.add_argument("stage", choices=("prepare", "pilot", "full"))
    parser.add_argument("--pdf", metavar="FILENAME", help="Select a PDF in data/mat/ during prepare.")
    args = parser.parse_args()
    try:
        if args.stage == "prepare":
            prepare(select_pdf(args.pdf, parser), parser)
            return

        cases_path = AB_DIR / "cases-30.json"
        chunks_path = MAT_DIR / "mat_section_chunks.json"
        source = json.loads(chunks_path.read_text(encoding="utf-8"))["chunks"]
        cases = json.loads(cases_path.read_text(encoding="utf-8"))
        expected = [case for case in cases if case["expected"] is not None]
        outside = [case for case in cases if case["expected"] is None]
        if len(expected) != 24 or len(outside) != 6:
            raise ValueError("Expected 24 in-scope and 6 out-of-scope cases.")
        if args.stage == "pilot":
            cases = [expected[0], expected[2], outside[0]]
            name = "pilot-3"
        else:
            name = "run-30"
        summary, results = evaluate(source, cases)
        write_json(AB_DIR / f"{name}.json", {"summary": summary, "results": results})
        (AB_DIR / f"{name}.md").write_text(report_markdown(summary, name), encoding="utf-8")
        print(json.dumps(summary, indent=2))
        print(f"Saved data/mat/ab/{name}.json and data/mat/ab/{name}.md")
    except (OSError, ValueError, KeyError, TypeError, AssertionError, StopIteration) as error:
        parser.exit(2, f"Cannot complete {args.stage} ({type(error).__name__}). Check the local Mat inputs.\n")


if __name__ == "__main__":
    main()
