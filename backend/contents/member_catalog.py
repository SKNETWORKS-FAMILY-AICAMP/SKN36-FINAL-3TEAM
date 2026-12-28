"""Member-visible metadata from the managed Neo4j catalog."""

from django.conf import settings

from .catalog import catalog_session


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
       END AS media
"""


def configured():
    # Any configured value opts in. Incomplete settings must not use demo data.
    return any((settings.NEO4J_URI, settings.NEO4J_USER, settings.NEO4J_PASSWORD))


def list_published(page, page_size, keyword):
    keyword = keyword.lower()
    with catalog_session() as session, session.begin_transaction() as tx:
        count = tx.run(COUNT_PUBLISHED, keyword=keyword)
        total = count.single()["total"]
        rows = tx.run(
            LIST_PUBLISHED, keyword=keyword, offset=(page - 1) * page_size, limit=page_size
        )
        items = [row["item"] for row in rows]
    return {"items": items, "total": total, "page": page, "pageSize": page_size}


def get_published(motion_id):
    with catalog_session() as session:
        row = session.run(GET_PUBLISHED, motion_id=motion_id).single()
    if row is None:
        return None
    media = row["media"]
    if media is None:
        return {**row["item"], "videoUrl": None}
    return {
        **row["item"],
        "videoUrl": media["videoUrl"],
        "captionsUrl": media["captionsUrl"] or None,
        "englishScript": media["englishScript"] or None,
    }
