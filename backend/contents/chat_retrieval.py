"""Search explicitly approved Neo4j sections and build citations from stored metadata."""

import re
import unicodedata

from neo4j import Query

from .catalog import catalog_session


SEARCH_SECTIONS = """
MATCH (section:Section {member_chat_approved: true})<-[:HAS_SECTION]-
      (motion:Motion)<-[:HAS_MOTION]-(:Chapter)<-[:HAS_CHAPTER]-(book:Textbook)
WHERE NOT (motion:ManagedContent AND NOT coalesce(motion.published, false))
  AND CASE WHEN section.pilot_textbook_id IS NULL THEN NOT book:PilotTextbook
           ELSE section.pilot_textbook_id = book.textbook_id END
  AND any(alias IN section.chat_motion_terms WHERE
          size(alias) >= 2 AND
          CASE WHEN alias =~ '[a-z0-9 ]+' THEN $words CONTAINS (' ' + alias + ' ')
               ELSE $question CONTAINS alias END)
  AND any(topic IN section.chat_topic_terms WHERE
          size(topic) >= 2 AND
          CASE WHEN topic =~ '[a-z0-9 ]+' THEN $words CONTAINS (' ' + topic + ' ')
               ELSE $question CONTAINS topic END)
  AND trim(section.text) <> '' AND trim(book.title) <> ''
  AND section.page IS :: INTEGER NOT NULL AND section.page > 0
RETURN DISTINCT book.title AS textbook, section.page AS page, section.section_id AS section_id,
       trim(section.text) AS excerpt,
       CASE WHEN motion:ManagedContent AND motion.published = true
                  AND motion.motion_id =~ '[a-z0-9]+(-[a-z0-9]+)*'
                  AND size(motion.motion_id) <= 64 AND trim(motion.name) <> ''
            THEN motion {motionId: motion.motion_id, .name} END AS link
ORDER BY textbook, page, section_id
LIMIT 3
"""


def retrieve_member_evidence(question):
    normalized = unicodedata.normalize("NFKC", question).casefold()
    words = " ".join(re.findall(r"[a-z0-9]+", normalized, flags=re.ASCII))
    with catalog_session() as session:
        rows = list(session.run(
            Query(SEARCH_SECTIONS, timeout=5), question=normalized, words=f" {words} "
        ))

    evidence = [row["excerpt"][:1200] for row in rows]
    sources = list(dict.fromkeys(f'{row["textbook"]} · p. {row["page"]}' for row in rows))
    links = {row["link"]["motionId"]: row["link"] for row in rows if row["link"]}
    return evidence, sources, list(links.values())
