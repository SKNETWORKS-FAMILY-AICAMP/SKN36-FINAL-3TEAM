"""Search explicitly approved Neo4j sections and build citations from stored metadata."""

from neo4j import Query

from .catalog import catalog_session
from .chat_question import Motion, understand
from .textbook_bulk import TOPICS


# 챗봇에 쓰도록 승인된 청크가 있고 회원에게 공개된 동작만 다룬다.
APPROVED_SECTIONS = """
MATCH (section:Section {member_chat_approved: true})<-[:HAS_SECTION]-
      (motion:Motion)<-[:HAS_MOTION]-(chapter:Chapter)<-[:HAS_CHAPTER]-(book:Textbook)
WHERE NOT (motion:ManagedContent AND NOT coalesce(motion.published, false))
  AND CASE WHEN section.pilot_textbook_id IS NULL THEN NOT book:PilotTextbook
           ELSE section.pilot_textbook_id = book.textbook_id END
  AND trim(section.text) <> '' AND trim(book.title) <> ''
  AND section.page IS :: INTEGER NOT NULL AND section.page > 0
"""
READ_MOTIONS = APPROVED_SECTIONS + """
WITH motion, chapter, book, min(section.page) AS page, collect(section.chat_motion_terms) AS terms
RETURN motion.motion_id AS motion_id, coalesce(motion.name, '') AS name, coalesce(motion.apparatus, '') AS apparatus,
       coalesce(chapter.title, '') AS chapter, book.title AS textbook,
       reduce(names = [], item IN terms | names + [name IN item WHERE NOT name IN names]) AS aliases
ORDER BY textbook DESC, page, motion_id
"""
READ_SECTIONS = APPROVED_SECTIONS + """
  AND motion.motion_id IN $ids
WITH DISTINCT section, motion, book, size([term IN section.chat_topic_terms WHERE term IN $terms]) AS topics
WHERE $whole OR topics > 0
WITH section, motion, book, topics ORDER BY topics DESC, section.page, section.section_id
WITH motion, collect({section: section, book: book, topics: topics})[..$limit] AS found
UNWIND found AS row
WITH motion, row.section AS section, row.book AS book, row.topics AS topics
RETURN book.title AS textbook, section.page AS page, trim(section.text) AS excerpt,
       CASE WHEN motion:ManagedContent AND motion.published = true
                  AND motion.motion_id =~ '[a-z0-9]+(-[a-z0-9]+)*'
                  AND size(motion.motion_id) <= 64 AND trim(motion.name) <> ''
            THEN motion {motionId: motion.motion_id, .name} END AS link
ORDER BY topics DESC, textbook, page, section.section_id
"""
QUERY_SECONDS = 5
SECTIONS_PER_MOTION, SECTIONS_WITHOUT_TOPIC = 3, 8


def search_terms(topics):
    """소제목의 대표 검색어. 여러 소제목에 함께 있는 검색어는 구분에 쓰지 않는다."""
    return [TOPICS[heading][0] for heading in topics]


def plan_answer(question, motion_id="", previous_question=""):
    """질문을 이해하고, 교재로 답할 질문이면 근거 문단까지 읽는다. (계획, 문단, 출처, 링크)"""
    with catalog_session() as session:
        motions = [
            Motion(**{**dict(row), "aliases": tuple(row["aliases"])})
            for row in session.run(Query(READ_MOTIONS, timeout=QUERY_SECONDS))
        ]
        plan = understand(question, motions, motion_id, previous_question)
        rows = list(session.run(
            Query(READ_SECTIONS, timeout=QUERY_SECONDS),
            ids=[motion.motion_id for motion in plan.motions], terms=search_terms(plan.topics), whole=plan.whole,
            limit=SECTIONS_WITHOUT_TOPIC if plan.whole else SECTIONS_PER_MOTION,
        )) if plan.kind == "answer" else []

    evidence = [row["excerpt"][:1200] for row in rows]
    sources = list(dict.fromkeys(f'{row["textbook"]} · p. {row["page"]}' for row in rows))
    links = {row["link"]["motionId"]: row["link"] for row in rows if row["link"]}
    return plan, evidence, sources, list(links.values())
