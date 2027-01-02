"""로컬 합성 데이터로 임베딩, 벡터 검색, 교재 출처 조회를 검증한다."""

import json
import math
from getpass import getpass
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError

from .neo4j_ingestion import ensure_schema, ingest_section


MODEL = "bge-m3:latest"
LOCAL_OLLAMA = "http://127.0.0.1:11434"
DIMENSIONS = 1024
INDEX = "demo82_section_bge_m3"
QUESTION = "Which part of the foot should make contact with the reformer platform?"
DEMO_SECTIONS = (
    {
        "textbook_id": "demo-book-82",
        "chapter_id": "demo-chapter-82",
        "motion_id": "demo-motion-82-heels",
        "section_id": "demo-section-82-heels",
        "title": "Synthetic Reformer Manual",
        "text": "In the heel placement example, rest the backs of both feet on the footbar.",
        "page": 3,
    },
    {
        "textbook_id": "demo-book-82",
        "chapter_id": "demo-chapter-82",
        "motion_id": "demo-motion-82-notes",
        "section_id": "demo-section-82-notes",
        "title": "Synthetic Reformer Manual",
        "text": "At the end of the lesson, save written notes in the class folder.",
        "page": 8,
    },
)

CREATE_INDEX = """
CREATE VECTOR INDEX demo82_section_bge_m3 IF NOT EXISTS
FOR (section:DemoVectorSection82) ON (section.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 1024, `vector.similarity_function`: 'cosine'}}
"""
SAVE_VECTOR = """
MATCH (section:Section {section_id: $section_id})
SET section:DemoVectorSection82, section.embedding = $embedding
"""
VECTOR_SEARCH = """
CALL db.index.vector.queryNodes($index, $limit, $embedding)
YIELD node, score
MATCH (book:Textbook)-[:HAS_CHAPTER]->(:Chapter)-[:HAS_MOTION]->
      (motion:Motion)-[:HAS_SECTION]->(node)
RETURN node.section_id AS sectionId, motion.motion_id AS motionId,
       node.text AS chunk, book.title AS source, node.page AS page, score
ORDER BY score DESC, sectionId
"""


class NoEmbeddingRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def embed(texts, timeout=120, base_url=LOCAL_OLLAMA):
    request = Request(
        f"{base_url}/api/embed",
        data=json.dumps({"model": MODEL, "input": texts, "truncate": False}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({}), NoEmbeddingRedirect()).open(request, timeout=timeout) as response:
        body = json.load(response)
    vectors = body.get("embeddings") if isinstance(body, dict) else None
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ValueError("Ollama 임베딩 응답 건수가 입력과 다릅니다.")
    for vector in vectors:
        if (
            not isinstance(vector, list)
            or len(vector) != DIMENSIONS
            or not all(type(value) in (int, float) and math.isfinite(value) for value in vector)
            or not any(vector)
        ):
            raise ValueError(f"{DIMENSIONS}차원의 유효한 임베딩이 필요합니다.")
    return vectors


def run_demo(driver, vectors, question_vector):
    ensure_schema(driver)
    for section, vector in zip(DEMO_SECTIONS, vectors, strict=True):
        ingest_section(driver, section)
        driver.execute_query(
            SAVE_VECTOR, section_id=section["section_id"], embedding=vector, database_="neo4j"
        )
    driver.execute_query(CREATE_INDEX, database_="neo4j")
    driver.execute_query("CALL db.awaitIndex($index, 60)", index=INDEX, database_="neo4j")
    records, _, _ = driver.execute_query(
        VECTOR_SEARCH, index=INDEX, limit=len(DEMO_SECTIONS), embedding=question_vector,
        database_="neo4j", routing_="r",
    )
    return [record.data() for record in records]


def main():
    try:
        *vectors, question_vector = embed([*(item["text"] for item in DEMO_SECTIONS), QUESTION])
        print(f"Ollama 임베딩: {MODEL}, {DIMENSIONS}차원")
        password = getpass("Local Neo4j password: ")
        with GraphDatabase.driver(
            "bolt://127.0.0.1:7687", auth=("neo4j", password)
        ) as driver:
            rows = run_demo(driver, vectors, question_vector)
    except (DriverError, Neo4jError, URLError, ValueError, TimeoutError) as error:
        raise SystemExit(f"검증 실행 실패 ({type(error).__name__}): {error}") from None

    print(f"질문: {QUESTION}")
    for rank, row in enumerate(rows, start=1):
        print(f"{rank}. {row['motionId']} | {row['source']} p.{row['page']} | score={row['score']:.4f}")
        print(f"   {row['chunk']}")
    if len(rows) != len(DEMO_SECTIONS):
        raise SystemExit("검증 실패: 합성 청크 두 건이 조회되어야 합니다.")
    for row, section in zip(rows, DEMO_SECTIONS, strict=True):
        expected = (section["section_id"], section["motion_id"], section["title"], section["page"], section["text"])
        actual = (row["sectionId"], row["motionId"], row["source"], row["page"], row["chunk"])
        if actual != expected:
            raise SystemExit("검증 실패: 검색 순위 또는 출처가 예상과 다릅니다.")
    if rows[0]["score"] <= rows[1]["score"]:
        raise SystemExit("검증 실패: 관련 청크의 점수가 더 높아야 합니다.")
    print("검증 통과")


if __name__ == "__main__":
    main()
