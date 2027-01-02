"""교재 내용을 JSON과 검색용 테이블에 저장한다. 호출하는 쪽에서 트랜잭션을 연다."""

import hashlib
import json
from dataclasses import asdict

from .manual_chunks import STRATEGIES, build_chunks, render
from .manual_parser import Document, normalize
from .models import DocumentAlias, ExerciseLink, ExerciseMuscle, ManualDocument, SearchChunk

FIELDS = ("manual", "kind", "title", "chapter", "page_start", "page_end", "sections", "practical_checks",
          "spring", "footbar", "headrest")


def dump_documents(documents):
    """판본에 저장할 JSON. 교재 순서로 적는다."""
    return json.loads(json.dumps([asdict(item) for item in sorted(documents, key=lambda item: item.page_start)]))


def load_documents(rows):
    return [Document(**{**row, "links": [tuple(link) for link in row["links"]]}) for row in rows]


def content_sha256(rows):
    text = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def chunk_texts(documents):
    """검색에 쓰는 글. 같은 글은 한 번만"""
    return list(dict.fromkeys(
        text for item in documents for strategy in STRATEGIES for _, text in build_chunks(item, strategy)))


def save_documents(documents, sha256, vectors):
    """문서를 새로 넣거나 바꾼다. 가리키는 동작이 모두 documents나 DB에 있어야 한다. vectors는 {글: 임베딩}"""
    ids = [item.id for item in documents]
    ManualDocument.objects.bulk_create(
        [ManualDocument(id=item.id, full_text=render(item), source_sha256=sha256,
                        **{name: getattr(item, name) for name in FIELDS}) for item in documents],
        update_conflicts=True, unique_fields=["id"], update_fields=[*FIELDS, "full_text", "source_sha256"])
    for model in (SearchChunk, DocumentAlias, ExerciseMuscle):
        model.objects.filter(document__in=ids).delete()
    ExerciseLink.objects.filter(from_document__in=ids).delete()

    SearchChunk.objects.bulk_create([
        SearchChunk(document_id=item.id, strategy=strategy, part=part, content=text, embedding=vectors[text])
        for item in documents for strategy in STRATEGIES for part, text in build_chunks(item, strategy)
    ])
    exercises = [item for item in documents if item.kind == "exercise"]
    aliases = {(item.id, normalize(name)): name for item in exercises for name in (item.called, item.title) if name}
    DocumentAlias.objects.bulk_create([
        DocumentAlias(document_id=document_id, key=key, name=name) for (document_id, key), name in aliases.items()
    ])
    ExerciseMuscle.objects.bulk_create([
        ExerciseMuscle(document_id=item.id, role=name.lower(), raw_text=item.values(name)[0])
        for item in exercises for name in ("Primary", "Assisting", "Stabilising")
    ])
    ExerciseLink.objects.bulk_create([
        ExerciseLink(from_document_id=item.id, to_document_id=target, link_type=kind, source_text=text)
        for item in exercises for target, kind, text in item.links
    ])


def find_changed(manual, documents):
    """저장된 것과 다른 문서. 나머지는 청크와 임베딩까지 그대로 둔다."""
    saved = {item.id: item for item in ManualDocument.objects.filter(manual=manual).prefetch_related("links")}
    changed = []
    for item in documents:
        row = saved.get(item.id)
        if row is None or row.full_text != render(item) or any(
                getattr(row, name) != getattr(item, name) for name in FIELDS) or sorted(
                (link.to_document_id, link.link_type, link.source_text) for link in row.links.all()
                ) != sorted(item.links):
            changed.append(item)
    return changed
