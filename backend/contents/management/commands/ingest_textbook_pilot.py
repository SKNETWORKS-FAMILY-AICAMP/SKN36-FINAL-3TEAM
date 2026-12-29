"""Load one reviewed B-chunk file into a local Neo4j catalog."""

import json
import re
import unicodedata
from collections import Counter
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config.api import ApiError
from contents.catalog import catalog_session
from contents.neo4j_ingestion import CONSTRAINTS
from contents.neo4j_vector_search import DIMENSIONS, MODEL, embed

WRITE_PILOT = """
MATCH (motion:Motion:ManagedContent {motion_id: $motion_id, apparatus: $course})
MERGE (book:Textbook {textbook_id: $book_id})
SET book:PilotTextbook, book.title = $title, book.edition = $edition
MERGE (chapter:Chapter {chapter_id: $chapter_id})
SET chapter.pilot_digest = coalesce(chapter.pilot_digest, $digest)
WITH motion, book, chapter
WHERE chapter.pilot_digest = $digest
MERGE (book)-[:HAS_CHAPTER]->(chapter)
MERGE (chapter)-[:HAS_MOTION]->(motion)
WITH motion, book, chapter
UNWIND $rows AS row
MERGE (section:Section {section_id: row.section_id})
SET section:PilotTextbookSection,
    section.text = row.text, section.page = row.page, section.pdf_page = row.pdf_page,
    section.pilot_textbook_id = book.textbook_id,
    section.embedding = row.embedding, section.embedding_model = $model,
    section.chat_motion_terms = $aliases, section.chat_topic_terms = row.topics,
    section.member_chat_approved = true
MERGE (motion)-[:HAS_SECTION]->(section)
RETURN count(section) AS sections, min(size(section.embedding)) AS dimensions
"""


def stable_id(*values):
    return sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()


def normalize_term(value):
    value = unicodedata.normalize("NFKC", value).casefold().strip()
    if value.isascii():
        value = " ".join(re.findall(r"[a-z0-9]+", value))
    if not 2 <= len(value) <= 100:
        raise ValueError("Aliases and topic terms must contain 2 to 100 characters.")
    return value


def read_input(course, topics):
    data_root = settings.BASE_DIR.parent / "data"
    expected = data_root / course / "ab" / "pilot-b-chunks.json"
    path = expected.resolve()
    if not path.is_relative_to(data_root) or path.parent != expected.parent:
        raise ValueError("The pilot input must be inside the local data directory.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["strategy"] != "fixed_400_overlap_80" or data["course"] != course:
        raise ValueError("Select a B-chunk pilot file for the requested course.")
    chunks = data["chunks"]
    if not isinstance(chunks, list) or not 1 <= len(chunks) <= 50:
        raise ValueError("The trial accepts 1 to 50 chunks for one motion.")
    names, counts, rows = set(), Counter(), []
    for chunk in chunks:
        names.add(chunk["motion_name"].strip())
        printed, physical = chunk["printed_page"], chunk["pdf_page"]
        body = chunk["text"].strip()
        if type(printed) is not int or printed < 1 or type(physical) is not int or physical < 1:
            raise ValueError("Each chunk requires a positive PDF and printed page number.")
        if not 1 <= len(body) <= 400:
            raise ValueError("B-chunk text must contain 1 to 400 characters.")
        if printed not in topics:
            raise ValueError("Supply at least one approved topic term per printed page.")
        counts[physical] += 1
        rows.append({
            "ordinal": counts[physical], "page": printed, "pdf_page": physical,
            "text": body, "topics": topics[printed],
        })
    if len(names) != 1 or "" in names or set(topics) != {row["page"] for row in rows}:
        raise ValueError("Provide one motion and topic terms for exactly the selected pages.")
    return rows


class Command(BaseCommand):
    help = "Validate or load selected local B chunks. Only --apply writes to Neo4j."

    def add_arguments(self, parser):
        parser.add_argument("--course", required=True, choices=("mat", "reformer"))
        parser.add_argument("--motion-id", required=True)
        parser.add_argument("--title", required=True)
        parser.add_argument("--edition", required=True)
        parser.add_argument("--alias", action="append", required=True, help="An approved motion name or search alias.")
        parser.add_argument("--topic", action="append", required=True, help="Printed page and approved term: PAGE=TERM.")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *, course, motion_id, title, edition, alias, topic, apply, **options):
        title, edition = title.strip(), edition.strip()
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", motion_id) or len(motion_id) > 64:
            raise CommandError("Supply a valid catalog motion ID.")
        if not 1 <= len(title) <= 200 or not 1 <= len(edition) <= 100:
            raise CommandError("Supply the reviewed textbook title and edition.")
        try:
            aliases = list(dict.fromkeys(normalize_term(value) for value in alias))
            topics = {}
            for value in topic:
                page, term = value.split("=", 1)
                topics.setdefault(int(page), []).append(normalize_term(term))
            rows = read_input(course, topics)
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
            raise CommandError(f"Invalid local pilot input ({type(error).__name__}).") from None

        pages = ",".join(str(page) for page in sorted(topics))
        if not apply:
            self.stdout.write(f"Pilot input valid: {course}, chunks={len(rows)}, printed_pages={pages}")
            return

        try:
            uri = urlsplit(settings.NEO4J_URI)
        except ValueError:
            raise CommandError("Use a local bolt:// address for Neo4j.") from None
        if uri.scheme != "bolt" or uri.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise CommandError("Use a local bolt:// address for Neo4j.")

        book_id = f"pilot-{stable_id(course, title, edition)}"
        chapter_id = f"pilot-{stable_id(book_id, motion_id)}"
        digest = stable_id([{key: row[key] for key in ("page", "pdf_page", "text")} for row in rows])
        try:
            vectors = embed([row["text"] for row in rows])
        except (HTTPException, OSError, ValueError) as error:
            raise CommandError(f"Local embedding failed ({type(error).__name__}).") from None
        for row, vector in zip(rows, vectors, strict=True):
            row["section_id"] = f"{chapter_id}-{row['pdf_page']}-{row.pop('ordinal')}"
            row["embedding"] = vector

        try:
            with catalog_session() as session:
                for constraint in CONSTRAINTS:
                    session.run(constraint).consume()
                with session.begin_transaction(timeout=15) as tx:
                    result = tx.run(WRITE_PILOT, course=course, motion_id=motion_id,
                                    book_id=book_id, chapter_id=chapter_id, digest=digest, rows=rows,
                                    title=title, edition=edition, aliases=aliases, model=MODEL)
                    record = result.single()
                    if not record or record["sections"] != len(rows) or record["dimensions"] != DIMENSIONS:
                        raise CommandError("Check the existing motion and course. Changed pilot text requires a separate reviewed import.")
                    counters = result.consume().counters
                    tx.commit()
        except ApiError:
            raise CommandError("Local Neo4j could not save the pilot.") from None
        self.stdout.write(
            f"Pilot saved: {course}, chunks={len(rows)}, printed_pages={pages}, dimensions={DIMENSIONS}, "
            f"new_nodes={counters.nodes_created}, new_relationships={counters.relationships_created}"
        )
