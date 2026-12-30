"""Member-visible metadata from the managed Neo4j catalog."""

from django.conf import settings
from neo4j import Query

from .catalog import QUERY_SECONDS, catalog_session, catalog_transaction


PUBLIC_FIELDS = "motion { .name, .apparatus, motionId: motion.motion_id }"
PUBLISHED_SEARCH = """
MATCH (motion:Motion:ManagedContent {published: true})
WHERE $keyword = '' OR toLower(motion.name) CONTAINS $keyword
  OR toLower(motion.motion_id) CONTAINS $keyword
"""
COUNT_PUBLISHED = PUBLISHED_SEARCH + "RETURN count(motion) AS total"
LIST_PUBLISHED = PUBLISHED_SEARCH + f"""
RETURN {PUBLIC_FIELDS} AS item ORDER BY item.motionId
SKIP $offset LIMIT $limit
"""
GET_PUBLISHED = f"""
MATCH (motion:Motion:ManagedContent {{motion_id: $motion_id, published: true}})
RETURN {PUBLIC_FIELDS} AS item,
       CASE WHEN motion.videoPublished = true AND coalesce(motion.videoUrl, '') <> ''
            THEN motion {{ .videoUrl, .captionsUrl, .englishScript }}
       END AS media,
       CASE WHEN motion.sourcePublished = true
                  AND trim(motion.textbookTitle) <> '' AND trim(motion.textbookEdition) <> ''
                  AND motion.sourcePageStart IS :: INTEGER NOT NULL
                  AND motion.sourcePageEnd IS :: INTEGER NOT NULL
                  AND motion.sourcePageStart >= 1 AND motion.sourcePageEnd >= motion.sourcePageStart
            THEN {{ title: motion.textbookTitle, edition: motion.textbookEdition,
                    pageStart: motion.sourcePageStart, pageEnd: motion.sourcePageEnd }}
       END AS source
"""


def configured():
    # Any configured value opts in. Incomplete settings must not use demo data.
    return any((settings.NEO4J_URI, settings.NEO4J_USER, settings.NEO4J_PASSWORD))


def list_published(page, page_size, keyword):
    keyword = keyword.lower()
    with catalog_transaction() as tx:
        count = tx.run(COUNT_PUBLISHED, keyword=keyword)
        total = count.single()["total"]
        rows = tx.run(
            LIST_PUBLISHED, keyword=keyword, offset=(page - 1) * page_size, limit=page_size
        )
        items = [row["item"] for row in rows]
    return {"items": items, "total": total, "page": page, "pageSize": page_size}


def get_published(motion_id):
    with catalog_session() as session:
        row = session.run(Query(GET_PUBLISHED, timeout=QUERY_SECONDS), motion_id=motion_id).single()
    if row is None:
        return None
    detail = {**row["item"], "videoUrl": None}
    if media := row["media"]:
        detail.update(
            videoUrl=media["videoUrl"],
            captionsUrl=media["captionsUrl"] or None,
            englishScript=media["englishScript"] or None,
        )
    if source := row["source"]:
        detail["source"] = source
    return detail
