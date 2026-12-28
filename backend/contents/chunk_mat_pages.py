"""Build Mat chunks from locally reviewed PDF-to-printed page mappings."""

import argparse
import hashlib
import json
import textwrap
from pathlib import Path

from .extract_reformer_pages import extract_pages, write_json


CHUNK_SIZE = 900


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate page-map key: {key}")
        result[key] = value
    return result


def read_page_map(payload):
    if not isinstance(payload, dict) or not payload:
        raise ValueError("Page map must be a non-empty JSON object.")
    pages = {}
    motion_names = {}
    for key, entry in payload.items():
        if not key.isascii() or not key.isdecimal() or str(int(key)) != key or int(key) < 1:
            raise ValueError(f"Invalid PDF page: {key}")
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid mapping on PDF page {key}.")
        motion_id, motion_name = entry.get("motion_id"), entry.get("motion_name")
        printed_page = entry.get("printed_page")
        if not all(isinstance(value, str) and value.strip() for value in (motion_id, motion_name)):
            raise ValueError(f"Motion ID and name are required on PDF page {key}.")
        if type(printed_page) is not int or not 1 <= printed_page <= 999:
            raise ValueError(f"Provide a printed page number from 1 to 999 on PDF page {key}.")
        motion_id, motion_name = motion_id.strip(), motion_name.strip()
        if motion_names.setdefault(motion_id, motion_name) != motion_name:
            raise ValueError(f"One motion ID maps to different names: {motion_id}")
        pages[int(key)] = {"motion_id": motion_id, "motion_name": motion_name, "printed_page": printed_page}
    return pages


def chunk_pages(pages, page_map):
    by_number = {page["pdf_page"]: page for page in pages}
    chunks = []
    for number, mapping in sorted(page_map.items()):
        page = by_number.get(number)
        if page is None or page["printed_page"] != mapping["printed_page"]:
            raise ValueError(f"Could not confirm the printed footer on PDF page {number}.")
        lines = page["text"].splitlines()
        if lines and lines[-1].strip() == str(page["printed_page"]):
            lines.pop()
        text = " ".join(" ".join(lines).split())
        if not text:
            raise ValueError(f"No extractable body text on PDF page {number}.")
        for index, chunk in enumerate(textwrap.wrap(text, width=CHUNK_SIZE), start=1):
            chunks.append({
                "chunk_id": f"mat-p{number:03d}-{index:02d}",
                **mapping,
                "pdf_page": number,
                "text": chunk,
            })
    return chunks


def build_corpus(pdf, mapping, title, edition):
    if not title.strip() or not edition.strip():
        raise ValueError("Supply a non-empty title and edition.")
    page_map = read_page_map(json.loads(mapping.read_text(encoding="utf-8"), object_pairs_hook=unique_object))
    expected = {page: fields["printed_page"] for page, fields in page_map.items()}
    with pdf.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {
        "course": "mat",
        "manual_title": title.strip(),
        "edition": edition.strip(),
        "source_filename": pdf.name,
        "source_sha256": digest,
        "strategy": "mapped_pages",
        "chunks": chunk_pages(extract_pages(pdf, printed_pages=expected), page_map),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--page-map", required=True, type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("--edition", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.output.suffix.lower() != ".json" or args.output.resolve() in {
            args.pdf.resolve(), args.page_map.resolve(),
        }:
            raise ValueError("Choose a separate .json output file.")
        corpus = build_corpus(args.pdf, args.page_map, args.title, args.edition)
        write_json(args.output, corpus)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Saved {len(corpus['chunks'])} chunks to {args.output}.")


if __name__ == "__main__":
    main()
