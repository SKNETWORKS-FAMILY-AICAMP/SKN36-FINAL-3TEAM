"""Search explicitly approved Neo4j sections and build citations from stored metadata."""

import unicodedata

from neo4j import Query

from .catalog import catalog_session
from .textbook_bulk import normalize


# 질문에 "swan dive"가 있으면 그 안에 포함된 짧은 이름 "swan"의 동작은 제외한다.
# 같은 동작 안에서는 질문의 주제어가 더 많이 맞은 청크를 먼저 쓴다.
SEARCH_SECTIONS = """
MATCH (section:Section {member_chat_approved: true})<-[:HAS_SECTION]-
      (motion:Motion)<-[:HAS_MOTION]-(:Chapter)<-[:HAS_CHAPTER]-(book:Textbook)
WHERE NOT (motion:ManagedContent AND NOT coalesce(motion.published, false))
  AND CASE WHEN section.pilot_textbook_id IS NULL THEN NOT book:PilotTextbook
           ELSE section.pilot_textbook_id = book.textbook_id END
  AND (motion.apparatus IS NULL OR $courses = [] OR motion.apparatus IN $courses)
  AND trim(section.text) <> '' AND trim(book.title) <> ''
  AND section.page IS :: INTEGER NOT NULL AND section.page > 0
WITH DISTINCT section, motion, book,
     [alias IN section.chat_motion_terms WHERE
          size(alias) >= 2 AND
          CASE WHEN alias =~ '[a-z0-9 ]+' THEN $words CONTAINS (' ' + alias + ' ')
               ELSE $question CONTAINS alias END] AS names,
     size([topic IN section.chat_topic_terms WHERE
          size(topic) >= 2 AND
          CASE WHEN topic =~ '[a-z0-9 ]+' THEN $words CONTAINS (' ' + topic + ' ')
               ELSE $question CONTAINS topic END]) AS topics
WHERE size(names) > 0 AND topics > 0
WITH collect({section: section, motion: motion, book: book, names: names, topics: topics}) AS found
UNWIND found AS row
WITH row, found
WHERE any(name IN row.names WHERE none(other IN found WHERE
          any(longer IN other.names WHERE longer <> name AND
              (' ' + longer + ' ') CONTAINS (' ' + name + ' '))))
WITH row.section AS section, row.motion AS motion, row.book AS book, row.topics AS topics
RETURN book.title AS textbook, section.page AS page, section.section_id AS section_id,
       trim(section.text) AS excerpt,
       CASE WHEN motion:ManagedContent AND motion.published = true
                  AND motion.motion_id =~ '[a-z0-9]+(-[a-z0-9]+)*'
                  AND size(motion.motion_id) <= 64 AND trim(motion.name) <> ''
            THEN motion {motionId: motion.motion_id, .name} END AS link
ORDER BY topics DESC, textbook, page, section_id
LIMIT 3
"""
COURSE_WORDS = {"mat": ("매트", "垫上"), "reformer": ("리포머", "核心床")}


def retrieve_member_evidence(question):
    normalized = unicodedata.normalize("NFKC", question).casefold()
    words = f" {normalize(question)} "
    courses = [
        course for course, terms in COURSE_WORDS.items()
        if f" {course} " in words or any(term in normalized for term in terms)
    ]
    with catalog_session() as session:
        rows = list(session.run(
            Query(SEARCH_SECTIONS, timeout=5), question=normalized, words=words, courses=courses
        ))

    evidence = [row["excerpt"][:1200] for row in rows]
    sources = list(dict.fromkeys(f'{row["textbook"]} · p. {row["page"]}' for row in rows))
    links = {row["link"]["motionId"]: row["link"] for row in rows if row["link"]}
    return evidence, sources, list(links.values())
