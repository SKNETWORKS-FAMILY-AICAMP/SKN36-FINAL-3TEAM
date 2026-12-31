"""Load every motion of the local Mat and Reformer textbooks into a local Neo4j catalog."""

import json
import logging
from http.client import HTTPException
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config.api import ApiError
from contents.catalog import catalog_session
from contents.neo4j_ingestion import CONSTRAINTS
from contents.neo4j_vector_search import MODEL, embed
from contents.textbook_bulk import COURSES, build_motions, normalize


EMBEDDING_BATCH_SIZE = 16
MAX_SECONDS = 60 * 60

EXISTING_MOTIONS = """
MATCH (motion:Motion)
WHERE motion.motion_id IN $ids OR motion:ManagedContent
RETURN motion.motion_id AS motion_id, motion.name AS name, motion.apparatus AS apparatus
"""

EXISTING_SECTIONS = """
MATCH (section:BulkTextbookSection {pilot_textbook_id: $book_id})
WHERE section.embedding_model = $model AND size(section.embedding) = 1024
RETURN section.section_id AS section_id, section.text AS text
"""

# 이미 등록된 동작은 관리자가 입력한 값을 바꾸지 않고 비어 있는 값만 채운다.
WRITE_MOTIONS = """
MERGE (book:Textbook {textbook_id: $book_id})
SET book:BulkTextbook, book.title = $title, book.edition = $edition
WITH book
UNWIND $motions AS item
MERGE (chapter:Chapter {chapter_id: item.chapter_id})
SET chapter.title = item.chapter
MERGE (book)-[:HAS_CHAPTER]->(chapter)
MERGE (motion:Motion {motion_id: item.motion_id})
SET motion:ManagedContent,
    motion.name = coalesce(motion.name, item.name),
    motion.apparatus = coalesce(motion.apparatus, $course),
    motion.sourcePublished = coalesce(motion.sourcePublished, motion.textbookTitle IS NULL),
    motion.textbookTitle = coalesce(motion.textbookTitle, $title),
    motion.textbookEdition = coalesce(motion.textbookEdition, $edition),
    motion.sourcePageStart = coalesce(motion.sourcePageStart, item.page_start),
    motion.sourcePageEnd = coalesce(motion.sourcePageEnd, item.page_end),
    motion.cueing = coalesce(motion.cueing, ''),
    motion.videoUrl = coalesce(motion.videoUrl, ''),
    motion.published = coalesce(motion.published, false)
MERGE (chapter)-[:HAS_MOTION]->(motion)
RETURN count(motion) AS total
"""

WRITE_SECTIONS = """
UNWIND $rows AS row
MATCH (motion:Motion:ManagedContent {motion_id: row.motion_id})
MERGE (section:Section {section_id: row.section_id})
SET section:BulkTextbookSection,
    section.text = row.text, section.page = row.page, section.pdf_page = row.pdf_page,
    section.pilot_textbook_id = $book_id,
    section.embedding = coalesce(row.embedding, section.embedding), section.embedding_model = $model,
    section.chat_motion_terms = row.aliases, section.chat_topic_terms = row.topics,
    section.member_chat_approved = true
MERGE (motion)-[:HAS_SECTION]->(section)
WITH section WHERE size(section.embedding) = 1024
RETURN count(section) AS total
"""

DELETE_OLD_SECTIONS = """
MATCH (section:BulkTextbookSection {pilot_textbook_id: $book_id})
WHERE NOT section.section_id IN $ids
DETACH DELETE section
"""

# 동작 ID를 바꿔 다시 적재하면 예전 ID의 동작은 지우지 않고 비공개로만 바꾼다.
HIDE_OLD_MOTIONS = """
MATCH (:Textbook {textbook_id: $book_id})-[:HAS_CHAPTER]->(:Chapter)-[:HAS_MOTION]->(motion:ManagedContent)
WHERE NOT motion.motion_id IN $ids AND motion.published = true
SET motion.published = false
RETURN count(DISTINCT motion) AS total
"""

# 전체 청크가 들어간 과정의 시험 청크는 지우지 않고 챗봇 검색에서만 뺀다.
HIDE_PILOT = """
MATCH (:Motion {apparatus: $course})-[:HAS_SECTION]->(section:PilotTextbookSection)
WHERE section.member_chat_approved = true
SET section.member_chat_approved = false
RETURN count(DISTINCT section) AS total
"""

PUBLISH = """
MATCH (motion:Motion:ManagedContent)
WHERE motion.motion_id IN $ids AND coalesce(motion.published, false) = false
SET motion.published = true
RETURN count(motion) AS total
"""


def load_course(course):
    path = settings.BASE_DIR.parent / "data" / course.name / course.pages_file
    try:
        pages = json.loads(path.read_text(encoding="utf-8-sig"))["pages"]
        motions = build_motions(course, pages)
    except (OSError, KeyError, TypeError, IndexError, json.JSONDecodeError) as error:
        raise CommandError(f"Cannot read data/{course.name}/{course.pages_file} ({type(error).__name__}).") from None
    except ValueError as error:
        raise CommandError(f"{course.name}: {error}") from None
    # 번호는 교재 순서로 정하므로 동작이 하나라도 늘거나 빠지면 승인된 ID와 어긋난다.
    if len(motions) != course.motion_count or f"{course.name}-001" not in {motion["motion_id"] for motion in motions}:
        raise CommandError(f"{course.name}: found {len(motions)} motions, but the approved IDs cover "
                           f"{course.motion_count}. Nothing was written.")
    return motions


def check_team_scope(motions_by_course):
    """팀이 검토한 범위표가 있으면 동작마다 쪽수가 같은지 확인한다."""
    path = settings.BASE_DIR.parent / "data" / "textbook_scope_156.json"
    if not path.exists():
        return "not found"
    try:
        courses = json.loads(path.read_text(encoding="utf-8-sig"))["courses"]
        for name, motions in motions_by_course.items():
            expected = {frozenset(int(pdf) for pdf, _ in row["pages"]) for row in courses[name]["motions"]}
            actual = {frozenset(row["pdf_page"] for row in motion["rows"]) for motion in motions}
            if expected != actual:
                different = sorted(min(pages) for pages in expected ^ actual)
                raise CommandError(f"{name}: the team scope differs at PDF pages {different}. Nothing was written.")
    except (OSError, AttributeError, KeyError, TypeError, ValueError) as error:
        raise CommandError(f"Invalid data/textbook_scope_156.json ({type(error).__name__}).") from None
    return "matched"


def require_local_neo4j():
    try:
        uri = urlsplit(settings.NEO4J_URI)
    except ValueError:
        raise CommandError("Use a local bolt:// address for Neo4j.") from None
    if uri.scheme != "bolt" or uri.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise CommandError("Use a local bolt:// address for Neo4j.")


def check_existing(session, motions_by_course):
    """같은 ID가 다른 동작에 쓰였으면 멈춘다. 같은 이름의 다른 ID는 알려만 준다."""
    planned = {
        motion["motion_id"]: (course, normalize(motion["name"]))
        for course, motions in motions_by_course.items() for motion in motions
    }
    conflicts, duplicates = [], []
    for row in session.run(EXISTING_MOTIONS, ids=list(planned)):
        found = (row["apparatus"], normalize(row["name"] or ""))
        if row["motion_id"] in planned:
            course, name = planned[row["motion_id"]]
            if found[0] not in (None, course) or found[1] not in ("", name):
                conflicts.append(row["motion_id"])
        elif found in planned.values():
            duplicates.append(row["motion_id"])
    if conflicts:
        raise CommandError(f"These IDs already belong to other motions: {', '.join(sorted(conflicts))}. Nothing was written.")
    return sorted(duplicates)


def add_embeddings(session, book_id, rows, report):
    """본문이 그대로인 청크는 저장된 임베딩을 다시 쓴다."""
    saved = {row["section_id"]: row["text"] for row in session.run(EXISTING_SECTIONS, book_id=book_id, model=MODEL)}
    pending = []
    for row in rows:
        row["embedding"] = None
        if saved.get(row["section_id"]) != row["text"]:
            pending.append(row)
    try:
        for offset in range(0, len(pending), EMBEDDING_BATCH_SIZE):
            batch = pending[offset:offset + EMBEDDING_BATCH_SIZE]
            for row, vector in zip(batch, embed([row["text"] for row in batch]), strict=True):
                row["embedding"] = vector
            report(f"  embedding {offset + len(batch)}/{len(pending)}")
    except (HTTPException, OSError, ValueError) as error:
        raise CommandError(f"Local embedding failed ({type(error).__name__}). Check that Ollama is running with {MODEL}.") from None
    return len(pending)


def save_course(session, course, motions, publish, report):
    book_id = f"bulk-{course.name}"
    rows = [
        {**row, "motion_id": motion["motion_id"], "aliases": motion["aliases"]}
        for motion in motions for row in motion["rows"]
    ]
    items = [
        {**{key: motion[key] for key in ("motion_id", "name", "chapter", "page_start", "page_end")},
         "chapter_id": f"{book_id}-{normalize(motion['chapter']).replace(' ', '-')}"}
        for motion in motions
    ]
    ids = [motion["motion_id"] for motion in motions]
    embedded = add_embeddings(session, book_id, rows, report)
    with session.begin_transaction(timeout=120) as tx:
        results = [
            tx.run(WRITE_MOTIONS, book_id=book_id, title=course.title, edition=course.edition,
                   course=course.name, motions=items),
            tx.run(WRITE_SECTIONS, book_id=book_id, model=MODEL, rows=rows),
        ]
        totals = [result.single()["total"] for result in results]
        if totals != [len(motions), len(rows)]:
            raise CommandError(f"{course.name}: the saved counts {totals} differ from the input. Nothing was written.")
        counters = [result.consume().counters for result in results]
        deleted = tx.run(DELETE_OLD_SECTIONS, book_id=book_id, ids=[row["section_id"] for row in rows]).consume()
        hidden = tx.run(HIDE_PILOT, course=course.name).single()["total"]
        old_motions = tx.run(HIDE_OLD_MOTIONS, book_id=book_id, ids=ids).single()["total"]
        published = tx.run(PUBLISH, ids=ids).single()["total"] if publish else 0
        tx.commit()
    report(
        f"SAVED {course.name}: motions={len(motions)}, chunks={len(rows)}, embedded={embedded}, "
        f"new_nodes={sum(item.nodes_created for item in counters)}, "
        f"new_relationships={sum(item.relationships_created for item in counters)}, "
        f"deleted_chunks={deleted.counters.nodes_deleted}, hidden_pilot_chunks={hidden}, "
        f"hidden_old_motions={old_motions}, published={published}"
    )


class Command(BaseCommand):
    help = "Check both local textbooks. --apply loads them into local Neo4j; --publish also shows the motions to members."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--publish", action="store_true")

    def handle(self, *, apply, publish, **options):
        if publish and not apply:
            raise CommandError("Use --publish together with --apply.")
        # 첫 적재 전에는 라벨이 없다는 안내가 길게 나오므로 이 명령에서만 숨긴다.
        logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)
        motions_by_course = {name: load_course(course) for name, course in COURSES.items()}
        scope = check_team_scope(motions_by_course)
        for name, motions in motions_by_course.items():
            pages = {row["pdf_page"] for motion in motions for row in motion["rows"]}
            chunks = sum(len(motion["rows"]) for motion in motions)
            self.stdout.write(f"READY {name}: motions={len(motions)}, pages={len(pages)}, chunks={chunks}")
        self.stdout.write(f"Team scope file: {scope}")

        require_local_neo4j()
        try:
            # 임베딩을 만드는 동안에도 연결을 유지하므로 화면 요청의 10초 제한을 쓰지 않는다.
            with catalog_session(max_seconds=MAX_SECONDS) as session:
                duplicates = check_existing(session, motions_by_course)
                if duplicates:
                    self.stdout.write(f"Same name under another ID (left as is): {', '.join(duplicates)}")
                if not apply:
                    self.stdout.write("CHECK OK: nothing was written. Add --apply to load.")
                    return
                for constraint in CONSTRAINTS:
                    session.run(constraint).consume()
                for name, motions in motions_by_course.items():
                    save_course(session, COURSES[name], motions, publish, self.stdout.write)
        except ApiError:
            raise CommandError("Local Neo4j is unavailable or rejected the data. Check that it is running.") from None
