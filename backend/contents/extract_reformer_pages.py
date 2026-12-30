"""Extract local Reformer or Mat manual text and preserve page references."""

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path

import pdfplumber


REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = {
    "reformer": ("reformer_pages.json", "United Pilates Reformer Instructor Manual"),
    "mat": ("mat_full_pages.json", "United Pilates Mat Instructor Manual"),
}
FOOTER_PAGE = re.compile(r"(?m)^[ \t]*([1-9][0-9]{0,2})[ \t]*$")


def extract_pages(
    pdf_path: Path, *, printed_pages: dict[int, int] | None = None
) -> list[dict]:
    pages = []
    with pdfplumber.open(pdf_path) as document:
        for pdf_page, page in enumerate(document.pages, start=1):
            visible_page = page.crop(page.bbox)
            text = visible_page.extract_text() or ""
            left, top, right, bottom = visible_page.bbox
            footer_area = visible_page.crop((left, top + page.height * 0.95, right, bottom))
            footer_numbers = set(FOOTER_PAGE.findall(footer_area.extract_text() or ""))
            # Reformer defaults to matching PDF and printed numbers.
            # Mat supplies the reviewed printed number for each mapped PDF page.
            expected = pdf_page if printed_pages is None else printed_pages.get(pdf_page)
            printed_page = expected if str(expected) in footer_numbers else None
            pages.append({
                "pdf_page": pdf_page,
                "printed_page": printed_page,
                "text": text.strip(),
            })
    return pages


def write_json(output_path: Path, payload: dict) -> None:
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output_path.parent, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(payload, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        temporary_path.replace(output_path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--course", choices=OUTPUTS, default="reformer")
    parser.add_argument(
        "--pdf", metavar="FILENAME",
        help="PDF filename in data/<course>/ if the folder contains several PDFs.",
    )
    args = parser.parse_args()
    course_dir = REPO_ROOT / "data" / args.course
    output_name, manual_title = OUTPUTS[args.course]

    if args.pdf:
        if Path(args.pdf).name != args.pdf:
            parser.error(f"Pass only the PDF filename in data/{args.course}/.")
        candidates = [course_dir / args.pdf]
    else:
        candidates = sorted(course_dir.glob("*.pdf"))

    if len(candidates) != 1:
        parser.error(f"Put one PDF in data/{args.course}/ or select it with --pdf.")
    pdf_path = candidates[0].resolve()
    if (
        pdf_path.parent != course_dir.resolve()
        or pdf_path.suffix.lower() != ".pdf"
        or not pdf_path.is_file()
    ):
        parser.error(f"The selected PDF must be a file inside data/{args.course}/.")

    pages = extract_pages(pdf_path)
    if not any(page["text"] for page in pages):
        parser.error("The selected PDF has no extractable text.")

    with pdf_path.open("rb") as source:
        source_digest = hashlib.file_digest(source, "sha256").hexdigest()
    output_path = course_dir / output_name
    write_json(output_path, {
        "course": args.course,
        "manual_title": manual_title,
        "source_filename": pdf_path.name,
        "source_sha256": source_digest,
        "pages": pages,
    })

    pages_with_text = sum(bool(page["text"]) for page in pages)
    pages_with_footer = sum(page["printed_page"] is not None for page in pages)
    print(f"PDF pages: {len(pages)}")
    print(f"Pages with text: {pages_with_text}")
    print(f"Pages with verified printed numbers: {pages_with_footer}")
    print(f"Saved data/{args.course}/{output_name}")


if __name__ == "__main__":
    main()
