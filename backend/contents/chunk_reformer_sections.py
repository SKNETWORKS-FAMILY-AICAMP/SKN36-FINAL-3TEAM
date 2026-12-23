"""Split local Reformer pages by motion and section while preserving citations."""

import json
import re

from extract_reformer_pages import OUTPUT_NAME, REFORMER_DIR, write_json


SECTION_HEADINGS = {
    heading.casefold(): heading
    for heading in (
        "Exercise Focus & Anatomy",
        "Equipment Setup",
        "Starting Position",
        "Movement & Breathing",
        "Finishing Cues",
        "Caution",
        "Variations",
        "Key Positions",
        "Spring & setup check",
        "Teaching cue",
        "Another way to say it",
        "What to watch",
    )
}
INLINE_HEADING = re.compile(r"^(Common mistake|Correction)\b\s*[:–—-]?\s*(.*)$", re.I)
EXERCISE_START = "exercise focus & anatomy"
EXERCISE_CONTINUATION = "caution"
OUTPUT_CHUNKS = "reformer_section_chunks.json"


def split_heading(line: str) -> tuple[str | None, str]:
    heading = SECTION_HEADINGS.get(line.rstrip(":").casefold())
    if heading is not None:
        return heading, ""
    inline_heading = INLINE_HEADING.fullmatch(line)
    if inline_heading is not None:
        return inline_heading[1].capitalize(), inline_heading[2]
    return None, line


def split_page(lines: list[str], start: int) -> list[tuple[str, str]]:
    sections = []
    heading = "Page text"
    body: list[str] = []

    for line in lines[start:]:
        next_heading, text = split_heading(line)
        if next_heading is not None:
            if body:
                sections.append((heading, "\n".join(body)))
            heading, body = next_heading, []
        if text:
            body.append(text)

    if body:
        sections.append((heading, "\n".join(body)))
    return sections


def build_chunks(pages: list[dict]) -> list[dict]:
    chunks = []
    exercise = None
    opening_page = None
    for page in pages:
        pdf_page = page["pdf_page"]
        printed_page = page["printed_page"]
        lines = [line.strip() for line in page["text"].splitlines() if line.strip()]
        if lines and printed_page is not None and lines[-1] == str(printed_page):
            lines.pop()
        if not lines:
            continue

        heading_keys = [line.rstrip(":").casefold() for line in lines]
        if EXERCISE_START in heading_keys[:3] and heading_keys[0] != EXERCISE_START:
            exercise = lines[0]
            opening_page = pdf_page
            start = heading_keys.index(EXERCISE_START)
            sections = split_page(lines, start)
            if start > 1:
                sections.insert(0, ("Exercise introduction", "\n".join(lines[1:start])))
        elif heading_keys[0] == EXERCISE_CONTINUATION and opening_page == pdf_page - 1:
            sections = split_page(lines, 0)
        else:
            exercise, opening_page = None, None
            sections = [("Page text", "\n".join(lines))]

        for number, (section, text) in enumerate(sections, start=1):
            chunks.append({
                "chunk_id": f"p{pdf_page:03d}-{number:02d}",
                "motion_name": exercise,
                "section": section,
                "pdf_page": pdf_page,
                "printed_page": printed_page,
                "text": text,
            })
    return chunks


def main() -> None:
    try:
        payload = json.loads((REFORMER_DIR / OUTPUT_NAME).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(
            "Cannot read local page data. Run extract_reformer_pages.py first."
        ) from error

    pages = payload.pop("pages")
    chunks = build_chunks(pages)
    if not chunks:
        raise SystemExit("No searchable chunks were found in the extracted pages.")

    write_json(REFORMER_DIR / OUTPUT_CHUNKS, {**payload, "strategy": "sections", "chunks": chunks})
    print(f"Pages with chunks: {len({chunk['pdf_page'] for chunk in chunks})}")
    print(f"Movements: {len({chunk['motion_name'] for chunk in chunks if chunk['motion_name']})}")
    print(f"Section chunks: {len(chunks)}")
    print(f"Saved data/reformer/{OUTPUT_CHUNKS}")


if __name__ == "__main__":
    main()
