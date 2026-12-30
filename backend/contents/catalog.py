"""Admin-managed metadata on the existing Neo4j Motion nodes."""

import asyncio
import logging
from contextlib import contextmanager, suppress

from django.conf import settings
from neo4j import AsyncGraphDatabase
from neo4j.exceptions import DriverError, Neo4jError

from config.api import ApiError

logger = logging.getLogger(__name__)

# Neo4j가 켜져 있어도 답하지 않을 수 있다. 드라이버의 기본값은 연결에만 60초를 기다린다.
CONNECT_SECONDS = 5
QUERY_SECONDS = 5  # Neo4j가 쿼리를 스스로 멈추는 시간. 답이 없는 서버에서는 지켜지지 않는다.
MAX_SECONDS = 10  # 연결부터 저장까지. 넘으면 서버의 답과 관계없이 기다림을 끝낸다.
CLOSE_SECONDS = 1  # 정리(롤백, 연결 닫기)를 기다리는 시간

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


class Result:
    """한 번에 받아 둔 쿼리 결과."""

    def __init__(self, records, summary):
        self._records, self._summary = records, summary

    def __iter__(self):
        return iter(self._records)

    def single(self):
        return self._records[0] if self._records else None

    def consume(self):
        return self._summary


class Waiter:
    """Neo4j 작업을 정해진 시각까지만 기다린다.

    드라이버에는 답을 기다리는 시간을 정하는 설정이 없고, 다른 스레드에서 닫는 것은 안전하지 않다.
    그래서 비동기 드라이버를 이 요청의 스레드에서 돌리고, 시간이 지나면 작업을 취소한다.
    취소는 드라이버가 지원하는 방법이며, 취소된 작업의 연결은 드라이버가 끊는다.
    """

    def __init__(self, runner, max_seconds):
        self._runner = runner
        self._end = runner.get_loop().time() + max_seconds

    def wait(self, work):
        left = self._end - self._runner.get_loop().time()
        return self._runner.run(asyncio.wait_for(work, max(left, 0)))

    def close(self, work):
        # 정리하지 못해도 앞의 결과나 오류를 바꾸지 않는다.
        with suppress(DriverError, Neo4jError, OSError):
            self._runner.run(asyncio.wait_for(work, CLOSE_SECONDS))


class Session:
    def __init__(self, waiter, session):
        self._waiter, self._session = waiter, session

    def run(self, query, **parameters):
        return _fetch(self._waiter, self._session, query, parameters)

    @contextmanager
    def begin_transaction(self, timeout=None):
        tx = self._waiter.wait(self._session.begin_transaction(timeout=timeout))
        try:
            yield Transaction(self._waiter, tx)
        finally:
            if not tx.closed():
                self._waiter.close(tx.rollback())


class Transaction:
    def __init__(self, waiter, tx):
        self._waiter, self._tx = waiter, tx

    def run(self, query, **parameters):
        return _fetch(self._waiter, self._tx, query, parameters)

    def commit(self):
        self._waiter.wait(self._tx.commit())


def _fetch(waiter, source, query, parameters):
    async def fetch():
        result = await source.run(query, **parameters)
        records = [record async for record in result]
        return Result(records, await result.consume())

    return waiter.wait(fetch())


@contextmanager
def catalog_session(max_seconds=MAX_SECONDS):
    if not all((settings.NEO4J_URI, settings.NEO4J_USER, settings.NEO4J_PASSWORD)):
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE")
    try:
        # 이벤트 루프, 드라이버, 연결은 요청마다 만들고 끝나면 모두 닫는다. 스레드끼리 나눠 쓰지 않는다.
        with asyncio.Runner() as runner:
            waiter = Waiter(runner, max_seconds)
            driver = AsyncGraphDatabase.driver(
                settings.NEO4J_URI,
                auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
                connection_timeout=CONNECT_SECONDS,
                connection_acquisition_timeout=CONNECT_SECONDS,
                max_transaction_retry_time=QUERY_SECONDS,
            )
            try:
                session = driver.session(database=settings.NEO4J_DATABASE)
                try:
                    yield Session(waiter, session)
                finally:
                    waiter.close(session.close())
            finally:
                waiter.close(driver.close())
    except (DriverError, Neo4jError, TimeoutError) as error:
        logger.warning("Content catalog unavailable (%s)", type(error))
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE") from error


@contextmanager
def catalog_transaction():
    with catalog_session() as session, session.begin_transaction(timeout=QUERY_SECONDS) as tx:
        yield tx


def list_content(page, page_size):
    with catalog_transaction() as tx:
        count = tx.run("MATCH (motion:Motion:ManagedContent) RETURN count(motion) AS total")
        total = count.single()["total"]
        items = [
            row["item"] for row in tx.run(
                LIST_CONTENT, offset=(page - 1) * page_size, limit=page_size
            )
        ]
    return {"items": items, "total": total, "page": page, "pageSize": page_size}
