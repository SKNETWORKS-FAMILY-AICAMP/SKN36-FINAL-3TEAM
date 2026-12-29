"""Admin-managed metadata on the existing Neo4j Motion nodes."""

import logging
from contextlib import contextmanager

from django.conf import settings
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError

from config.api import ApiError

logger = logging.getLogger(__name__)

FIELDS = (
    "motion { .name, .apparatus, .textbookTitle, .textbookEdition, "
    ".cueing, .videoUrl, captionsUrl: coalesce(motion.captionsUrl, ''), "
    "englishScript: coalesce(motion.englishScript, ''), "
    "videoPublished: coalesce(motion.videoPublished, false), "
    ".sourcePageStart, .sourcePageEnd, "
    "sourcePublished: coalesce(motion.sourcePublished, false), "
    "published: coalesce(motion.published, false), motionId: motion.motion_id }"
)

LIST_CONTENT = f"""
MATCH (motion:Motion:ManagedContent)
RETURN {FIELDS} AS item ORDER BY item.motionId
SKIP $offset LIMIT $limit
"""

CREATE_CONTENT = f"""
MERGE (motion:Motion {{motion_id: $motion_id}})
SET motion.motion_id = motion.motion_id
WITH motion WHERE NOT motion:ManagedContent
SET motion:ManagedContent, motion += $fields
RETURN {FIELDS} AS item
"""

UPDATE_CONTENT = f"""
MATCH (motion:Motion:ManagedContent {{motion_id: $motion_id}})
SET motion += $fields
RETURN {FIELDS} AS item
"""


@contextmanager
def catalog_session():
    if not all((settings.NEO4J_URI, settings.NEO4J_USER, settings.NEO4J_PASSWORD)):
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE")
    try:
        with GraphDatabase.driver(
            settings.NEO4J_URI, auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD)
        ) as driver, driver.session(database=settings.NEO4J_DATABASE) as session:
            yield session
    except (DriverError, Neo4jError) as error:
        logger.warning("Content catalog unavailable (%s)", type(error))
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE") from error


def list_content(page, page_size):
    with catalog_session() as session, session.begin_transaction() as tx:
        count = tx.run("MATCH (motion:Motion:ManagedContent) RETURN count(motion) AS total")
        total = count.single()["total"]
        items = [
            row["item"] for row in tx.run(
                LIST_CONTENT, offset=(page - 1) * page_size, limit=page_size
            )
        ]
    return {"items": items, "total": total, "page": page, "pageSize": page_size}
