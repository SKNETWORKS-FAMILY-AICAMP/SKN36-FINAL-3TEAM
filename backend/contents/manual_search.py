"""고른 교재 안에서만 동작과 교재 내용을 찾는다."""

import difflib
import logging
import re

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import F, Q
from pgvector.django import CosineDistance

from .embeddings import EMBEDDING_ERRORS, embed_texts
from .manual_parser import normalize
from .models import DocumentAlias, ExerciseLink, ManualDocument, SearchChunk

logger = logging.getLogger(__name__)

RRF = 5  # 작을수록 앞 순위를 더 크게 본다. 비교한 5, 10, 20, 60 가운데 가장 잘 찾았다.
TOP = 8
EMBEDDING_SECONDS = 10


def without_numbers(key):
    return " ".join(word for word in key.split() if not word.isdigit())


def words_of(text):
    """낱말 모음. 복수형과 교재 이름은 구분하지 않는다."""
    return {word.rstrip("s") or word for word in normalize(text).split()} - {"reformer", "mat"}


def narrow(documents, text):
    """시리즈 이름에 맞는 여러 동작 가운데 글에 이름이 모두 적힌 동작. 하나로 좁혀지지 않으면 그대로 돌려준다."""
    titles = {item.id: words_of(item.title) for item in documents}
    common = set.intersection(*titles.values())
    # 모두에게 있는 낱말뿐인 이름은 시리즈 이름과 구분할 수 없어 뺀다.
    sizes = {item: len(title) for item, title in titles.items() if common < title <= words_of(text)}
    named = [item for item, size in sizes.items() if size == max(sizes.values())]
    return named if len(named) == 1 else [item.id for item in documents]


def find_motions(manual, name):
    """이름이 맞는 동작 ID. 정확한 이름, 번호를 뺀 이름, 시리즈 이름, 낱말 순서가 다른 이름, 비슷한 철자, 낱말이 모두 든 이름 순서로 찾는다."""
    key = normalize(name)
    if not key:
        return []
    names = list(DocumentAlias.objects.filter(document__manual=manual)
                 .order_by("document__page_start").values_list("key", "document_id"))
    short = without_numbers(key)
    words = words_of(name)
    close = difflib.get_close_matches(key, [item for item, _ in names], n=1, cutoff=0.85)
    for matches in (
        lambda item: item == key,
        lambda item: short and without_numbers(item) == short,
        lambda item: short and f"{without_numbers(item)} ".startswith(f"{short} "),
        lambda item: words and words_of(item) == words,
        lambda item: item in close,
    ):
        found = list(dict.fromkeys(document_id for item, document_id in names if matches(item)))
        if found:
            return found
    # 이름의 일부만 맞으면 여러 개일 때만 후보로 보여 준다. 하나뿐이면 다른 동작일 수 있어 검색에 맡긴다.
    found = list(dict.fromkeys(document_id for item, document_id in names if words and words <= words_of(item)))
    return found if len(found) > 1 else []


def ranked(rows):
    """문서마다 가장 높은 순위 하나만 남긴다. {문서 ID: 순위}"""
    return {document_id: rank for rank, document_id in enumerate(dict.fromkeys(rows), start=1)}


def search(manual, query, strategy=None, limit=None, within=None):
    """within이 있으면 그 문서 안에서만 찾는다. 벡터 순위와 키워드 순위를 합친 문서 ID. 임베딩을 쓸 수 없으면 키워드만으로 찾는다."""
    chunks = SearchChunk.objects.filter(document__manual=manual, strategy=strategy or settings.CHUNK_STRATEGY)
    if within is not None:
        chunks = chunks.filter(document__in=within)
    ranks = []
    try:
        vector = embed_texts([query], timeout=EMBEDDING_SECONDS)[0]
    except EMBEDDING_ERRORS as error:
        logger.warning("Chat search embedding unavailable (%s)", type(error))
    else:
        ranks.append(ranked(chunks.order_by(CosineDistance("embedding", vector), "id")
                            .values_list("document_id", flat=True)))
    words = " | ".join(dict.fromkeys(re.findall(r"[a-z0-9]+", query.lower())))
    if words:
        keyword = SearchQuery(words, config="english", search_type="raw")
        ranks.append(ranked(
            chunks.annotate(text=SearchVector("content", config="english")).filter(text=keyword)
            .order_by(SearchRank(F("text"), keyword).desc(), "id").values_list("document_id", flat=True)))
    scores = {}
    for rank in ranks:
        for document_id, position in rank.items():
            scores[document_id] = scores.get(document_id, 0) + 1 / (RRF + position)
    return sorted(scores, key=lambda item: (-scores[item], item))[:limit or TOP]


def list_motions(manual, muscle="", role="", caution="", category="", name=""):
    """조건에 맞는 동작을 빠짐없이 교재 순서로."""
    found = ManualDocument.objects.filter(manual=manual, kind="exercise")
    if muscle:
        muscles = {"muscles__raw_text__icontains": muscle.strip().rstrip("s")}
        if role:
            muscles["muscles__role"] = role
        found = found.filter(**muscles)
    if caution:
        ids = [item.id for item in found if any(
            name == "Caution" and caution.lower().rstrip("s") in text.lower() for name, text in item.sections)]
        found = found.filter(id__in=ids)
    if category:
        found = found.filter(chapter__iexact=category)
    words = words_of(name)
    return [item for item in found.order_by("page_start").distinct() if words <= words_of(item.title)]


def linked(document_ids, kinds=None):
    """교재가 직접 가리키는 동작 ID. 한 단계만 따라간다."""
    links = ExerciseLink.objects.filter(from_document__in=document_ids).exclude(to_document__in=document_ids)
    if kinds:
        links = links.filter(link_type__in=kinds)
    return list(dict.fromkeys(links.order_by("id").values_list("to_document_id", flat=True)))


def similar(document_id, limit=3):
    """교재의 연결, 같은 장이면서 주동근이 같은 동작, 뜻이 가까운 동작 순서."""
    document = ManualDocument.objects.get(pk=document_id)
    found = linked([document_id])
    others = ManualDocument.objects.filter(manual=document.manual, kind="exercise").exclude(pk=document_id)
    primary = document.muscles.filter(role="primary").values_list("raw_text", flat=True)
    muscles = [part.strip() for text in primary for part in re.split(r",| and ", text) if part.strip()]
    if muscles:
        same = Q()
        for muscle in muscles:
            same |= Q(muscles__raw_text__icontains=muscle)
        found += others.filter(same, chapter=document.chapter, muscles__role="primary").distinct().order_by(
            "page_start").values_list("id", flat=True)
    # 전략과 관계없이 동작 전체 글의 임베딩으로 비교한다.
    whole = SearchChunk.objects.filter(strategy="A", part="full")
    vector = whole.get(document_id=document_id).embedding
    found += whole.filter(document__in=others).order_by(CosineDistance("embedding", vector), "id").values_list(
        "document_id", flat=True)[:limit]
    return list(dict.fromkeys(found))[:limit]
