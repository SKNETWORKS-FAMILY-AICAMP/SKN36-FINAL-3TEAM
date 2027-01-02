"""판본의 챕터, 동작 순서, 쪽수를 Neo4j에 저장하고 다시 읽어 확인한다. 교재 글은 넣지 않는다.

판본마다 Textbook과 Chapter 노드를 따로 만들어, 준비 중인 판본이 사용 중인 판본을 바꾸지 않는다.
어느 판본이 사용 중인지는 PostgreSQL(contents_manual_revision)만 안다. 읽는 쪽은 revision_key로 고른다.
동작 노드는 함께 쓴다. 관리자가 넣은 이름, 영상, 큐잉, 공개 상태는 바꾸지 않고 비어 있는 값만 채운다.
"""

from .catalog import catalog_session
from .manual_parser import MANUALS, normalize
from .neo4j_ingestion import CONSTRAINTS

MAX_SECONDS = 120
TRANSACTION_SECONDS = 60

# 먼저 잠근다. 관리자가 같은 동작을 저장하는 중이면 끝나기를 기다렸다가 저장된 값을 읽는다.
FIND_MOTIONS = """
MATCH (motion:Motion) WHERE motion.motion_id IN $ids
SET motion.motion_id = motion.motion_id
WITH motion
RETURN motion.motion_id AS id, motion.name AS name, motion.apparatus AS apparatus,
       EXISTS { (:ManualRevision)-[:HAS_CHAPTER]->(:Chapter)-[:HAS_MOTION]->(motion) } AS linked
"""

DELETE_CHAPTERS = """
MATCH (:ManualRevision {textbook_id: $key})-[:HAS_CHAPTER]->(chapter:Chapter)
DETACH DELETE chapter
"""

WRITE_REVISION = """
MERGE (book:Textbook {textbook_id: $key})
SET book:ManualRevision, book.manual = $manual, book.title = $title, book.edition = $edition
WITH book
UNWIND $chapters AS item
CREATE (chapter:Chapter {chapter_id: $key + ':' + item.code, code: item.code, title: item.title, position: item.position})
CREATE (book)-[:HAS_CHAPTER]->(chapter)
WITH chapter, item
UNWIND item.motions AS row
MERGE (motion:Motion {motion_id: row.id})
SET motion:ManagedContent,
    motion.name = coalesce(motion.name, row.title),
    motion.apparatus = coalesce(motion.apparatus, $manual),
    motion.textbookTitle = coalesce(motion.textbookTitle, $title),
    motion.textbookEdition = coalesce(motion.textbookEdition, $edition),
    motion.sourcePageStart = coalesce(motion.sourcePageStart, row.page_start),
    motion.sourcePageEnd = coalesce(motion.sourcePageEnd, row.page_end),
    motion.sourcePublished = coalesce(motion.sourcePublished, false),
    motion.cueing = coalesce(motion.cueing, ''),
    motion.videoUrl = coalesce(motion.videoUrl, ''),
    motion.published = coalesce(motion.published, false)
CREATE (chapter)-[:HAS_MOTION {position: row.position, page_start: row.page_start, page_end: row.page_end}]->(motion)
"""

READ_REVISION = """
MATCH (:ManualRevision {textbook_id: $key})-[:HAS_CHAPTER]->(chapter:Chapter)
OPTIONAL MATCH (chapter)-[place:HAS_MOTION]->(motion:Motion:ManagedContent)
WITH chapter, place, motion ORDER BY place.position
WITH chapter, [row IN collect({id: motion.motion_id, position: place.position,
                               page_start: place.page_start, page_end: place.page_end}) WHERE row.id IS NOT NULL] AS motions
RETURN chapter.code AS code, chapter.title AS title, chapter.position AS position, motions ORDER BY position
"""


class CatalogError(ValueError):
    """Neo4j에 있는 내용과 맞지 않아 저장하면 안 될 때"""


def revision_key(revision):
    """Neo4j에서 판본을 찾는 이름. PostgreSQL을 새로 만들어도 다른 판본과 겹치지 않는다."""
    return f"{revision.manual}-{revision.source_sha256[:16]}-{revision.content_sha256[:16]}"


def build_chapters(manual, documents):
    """교재 순서의 챕터와 동작. 챕터 코드는 이름이 바뀌어도 그대로인 mat-01 꼴이다."""
    chapters = {}
    motions = sorted((item for item in documents if item.kind == "exercise"), key=lambda item: item.page_start)
    for position, item in enumerate(motions, start=1):
        chapters.setdefault(item.chapter, []).append({
            "id": item.id, "title": item.title, "position": position,
            "page_start": item.page_start, "page_end": item.page_end})
    return [{"code": f"{manual}-{number:02d}", "title": title, "position": number, "motions": rows}
            for number, (title, rows) in enumerate(chapters.items(), start=1)]


def write_revision(key, manual, edition, documents, same_motions=()):
    """한 트랜잭션으로 저장한다. 다시 실행해도 결과가 같다. 이름이 교재와 다른 동작 ID를 돌려준다."""
    titles = {item.id: item.title for item in documents if item.kind == "exercise"}
    with catalog_session(max_seconds=MAX_SECONDS) as session:
        for constraint in CONSTRAINTS:
            session.run(constraint).consume()
        with session.begin_transaction(timeout=TRANSACTION_SECONDS) as tx:
            renamed = check_motions(list(tx.run(FIND_MOTIONS, ids=list(titles))), manual, titles, same_motions)
            tx.run(DELETE_CHAPTERS, key=key)
            tx.run(WRITE_REVISION, key=key, manual=manual, title=MANUALS[manual].title, edition=edition,
                   chapters=build_chapters(manual, documents))
            tx.commit()
    return renamed


def check_motions(rows, manual, titles, same_motions):
    """Neo4j의 같은 ID가 다른 동작이면 멈춘다.

    한 번 판본에 연결한 동작의 이름은 관리자가 바꾼 것이므로 그대로 둔다.
    """
    wrong = [row["id"] for row in rows if row["apparatus"] not in (None, manual)]
    if wrong:
        raise CatalogError(f"다른 기구로 등록된 동작 ID입니다: {', '.join(sorted(wrong))}")
    renamed = sorted(row["id"] for row in rows if row["name"] and normalize(row["name"]) != normalize(titles[row["id"]]))
    linked = {row["id"] for row in rows if row["linked"]}
    unknown = [item for item in renamed if item not in linked and item not in same_motions]
    if unknown:
        raise CatalogError(
            f"Neo4j의 이름이 교재와 다른 동작이 있습니다: {', '.join(unknown)}. 관리자가 이름만 바꾼 같은 동작이면 "
            "--same-motion으로 ID를 적고, 다른 동작이면 Neo4j나 기준표를 바로잡으세요.")
    return renamed


def find_differences(key, manual, documents):
    """저장한 판본과 교재가 다른 챕터의 코드. 비어 있으면 일치한다."""
    expected = {item["code"]: {**item, "motions": [{name: value for name, value in row.items() if name != "title"}
                                                  for row in item["motions"]]}
                for item in build_chapters(manual, documents)}
    with catalog_session(max_seconds=MAX_SECONDS) as session:
        found = {row["code"]: dict(row) for row in session.run(READ_REVISION, key=key)}
    return sorted(code for code in expected.keys() | found.keys() if expected.get(code) != found.get(code))
