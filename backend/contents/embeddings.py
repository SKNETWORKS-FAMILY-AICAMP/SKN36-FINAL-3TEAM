"""교재와 질문을 같은 모델(bge-m3)로 임베딩한다."""

from http.client import HTTPException

from django.conf import settings

from .neo4j_vector_search import embed

EMBEDDING_ERRORS = (HTTPException, OSError, ValueError)


def embed_texts(texts, timeout):
    return embed(texts, timeout=timeout, base_url=settings.EMBEDDING_URL)
