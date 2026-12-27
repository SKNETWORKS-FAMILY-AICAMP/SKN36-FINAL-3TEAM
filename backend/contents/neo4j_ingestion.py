"""Neo4j 동작·청크·출처 적재와 조회. 직접 실행하면 로컬 합성 데이터만 검증한다."""

from getpass import getpass

from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError


CONSTRAINTS = (
    "CREATE CONSTRAINT textbook_id_unique IF NOT EXISTS "
    "FOR (book:Textbook) REQUIRE book.textbook_id IS UNIQUE",
    "CREATE CONSTRAINT chapter_id_unique IF NOT EXISTS "
    "FOR (chapter:Chapter) REQUIRE chapter.chapter_id IS UNIQUE",
    "CREATE CONSTRAINT motion_id_unique IF NOT EXISTS "
    "FOR (motion:Motion) REQUIRE motion.motion_id IS UNIQUE",
    "CREATE CONSTRAINT section_id_unique IF NOT EXISTS "
    "FOR (section:Section) REQUIRE section.section_id IS UNIQUE",
)

UPSERT_SECTION = """
MERGE (book:Textbook {textbook_id: $textbook_id})
MERGE (chapter:Chapter {chapter_id: $chapter_id})
MERGE (motion:Motion {motion_id: $motion_id})
MERGE (section:Section {section_id: $section_id})
SET book.title = $title, section.text = $text, section.page = $page
MERGE (book)-[:HAS_CHAPTER]->(chapter)
MERGE (chapter)-[:HAS_MOTION]->(motion)
MERGE (motion)-[:HAS_SECTION]->(section)
"""

READ_MOTION_SECTIONS = """
MATCH (book:Textbook)-[:HAS_CHAPTER]->(:Chapter)-[:HAS_MOTION]->
      (motion:Motion {motion_id: $motion_id})-[:HAS_SECTION]->(section:Section)
RETURN motion.motion_id AS motionId, section.text AS chunk,
       book.title AS source, section.page AS page
ORDER BY book.textbook_id, section.page, section.section_id
"""

DEMO_SECTION = {
    "textbook_id": "demo-book-76",
    "chapter_id": "demo-chapter-76",
    "motion_id": "demo-motion-76",
    "section_id": "demo-section-76",
    "title": "합성 교재",
    "text": "합성 청크",
    "page": 1,
}


def ensure_schema(driver):
    for statement in CONSTRAINTS:
        driver.execute_query(statement, database_="neo4j")


def ingest_section(driver, section):
    _, summary, _ = driver.execute_query(
        UPSERT_SECTION, parameters_=section, database_="neo4j"
    )
    return summary.counters.nodes_created, summary.counters.relationships_created


def get_motion_sections(driver, motion_id):
    records, _, _ = driver.execute_query(
        READ_MOTION_SECTIONS,
        motion_id=motion_id,
        database_="neo4j",
        routing_="r",
    )
    return [record.data() for record in records]


def main():
    password = getpass("Local Neo4j password: ")
    try:
        with GraphDatabase.driver(
            "bolt://127.0.0.1:7687", auth=("neo4j", password)
        ) as driver:
            ensure_schema(driver)
            first = ingest_section(driver, DEMO_SECTION)
            second = ingest_section(driver, DEMO_SECTION)
            rows = get_motion_sections(driver, DEMO_SECTION["motion_id"])
    except (DriverError, Neo4jError) as error:
        raise SystemExit(f"Neo4j 실행 실패 ({type(error).__name__}): {error}") from None

    print(f"첫 적재: 새 노드 {first[0]}개, 새 관계 {first[1]}개")
    print(f"재적재: 새 노드 {second[0]}개, 새 관계 {second[1]}개")
    print(f"출처 조회: {rows}")
    expected = [
        {"motionId": "demo-motion-76", "chunk": "합성 청크", "source": "합성 교재", "page": 1}
    ]
    if second != (0, 0) or rows != expected:
        raise SystemExit("검증 실패: 재적재 또는 출처 조회 결과를 확인하세요.")
    print("검증 통과")


if __name__ == "__main__":
    main()
