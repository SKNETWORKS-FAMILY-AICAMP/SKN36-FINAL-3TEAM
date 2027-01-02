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
LIST_PUBLIC_IDS = """
MATCH (book:ManualRevision)-[:HAS_CHAPTER]->(:Chapter)-[:HAS_MOTION]->(motion:ManagedContent {published: true})
WHERE book.textbook_id IN $keys
RETURN collect(DISTINCT motion.motion_id) AS ids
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


def list_public_ids():
    """회원에게 보여도 되는 동작 ID 전체. 콘텐츠와 챗봇이 같은 기준을 쓴다.

    사용 중이고 회원 공개를 승인한 판본에 있으면서, 관리자가 공개한 동작이다. Neo4j를 쓸 수 없으면 503을 낸다.
    """
    # 서버 로그 설정(gunicorn.conf.py)이 Django보다 먼저 이 파일을 읽을 수 있어 여기에서 불러온다.
    from .manual_catalog import revision_key
    from .models import ManualRevision
    revisions = ManualRevision.objects.filter(status="active", member_approved_at__isnull=False).defer("documents")
    with catalog_session() as session:
        query = Query(LIST_PUBLIC_IDS, timeout=QUERY_SECONDS)
        return set(session.run(query, keys=[revision_key(item) for item in revisions]).single()["ids"])
