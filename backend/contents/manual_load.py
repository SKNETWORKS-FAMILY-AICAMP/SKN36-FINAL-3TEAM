"""교재 판본을 등록, 준비, 전환, 복구한다. 명령과 앞으로 만들 관리자 화면이 같은 함수를 쓴다.

등록: PDF를 한 번 읽어 추출 결과를 저장한다. 사람이 정할 것이 남은 교재는 등록하지 않는다.
준비: 임베딩을 만들고 Neo4j에 챕터와 순서를 저장한 뒤 두 DB를 대조한다. 회원에게 보이는 것은 바뀌지 않는다.
전환: PostgreSQL 트랜잭션 한 번으로 사용 중인 판본과 검색용 글을 바꾼다.
복구: 이전 판본을 다시 준비하고 전환한다. 보관한 임베딩을 쓰므로 새로 만들지 않는다.
"""

import hashlib
import json
from contextlib import contextmanager
from urllib.request import ProxyHandler, Request, build_opener

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from config.api import ApiError

from . import manual_catalog, manual_revisions
from .embeddings import EMBEDDING_ERRORS, embed_texts
from .manual_compare import compare, read_past, read_saved
from .manual_revisions import RevisionError
from .manual_store import (
    chunk_texts, content_sha256, dump_documents, find_changed, load_documents, save_documents,
)
from .models import ManualDocument, ManualEmbedding, ManualRevision
from .neo4j_vector_search import MODEL, NoEmbeddingRedirect

Status = ManualRevision.Status
BATCH = 8
APPROVALS = {"member": "member_approved_at", "external_ai": "external_ai_approved_at"}


@contextmanager
def manual_lock(manual):
    """같은 교재의 작업은 한 번에 하나만. 프로그램이 꺼지면 연결과 함께 저절로 풀린다."""
    key = int.from_bytes(hashlib.sha256(f"manual:{manual}".encode()).digest()[:8], signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [key])
        if not cursor.fetchone()[0]:
            raise RevisionError("같은 교재의 다른 작업이 진행 중입니다. 끝난 뒤 다시 실행하세요.")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [key])


def get_manual(revision_id):
    manual = ManualRevision.objects.filter(pk=revision_id).values_list("manual", flat=True).first()
    if manual is None:
        raise RevisionError(f"없는 판본입니다: {revision_id}")
    return manual


# 등록

def register(manual, pages, source_sha256, edition, approved):
    """(초안 판본, 새로 만들었는지). 같은 교재를 다시 등록하면 있던 판본을 돌려준다."""
    with manual_lock(manual):
        result = compare(manual, pages, approved, read_saved(manual), source_sha256, read_past(manual))
        if not result.ready:
            raise RevisionError("사람이 먼저 정할 것이 있습니다. compare_manuals로 확인하세요.")
        rows = dump_documents(result.documents)
        return ManualRevision.objects.get_or_create(
            manual=manual, source_sha256=source_sha256, content_sha256=content_sha256(rows),
            defaults={"edition": edition, "documents": rows})


# 준비

def read_embedding_model():
    """지금 쓰는 임베딩 모델과 버전. 이름이 같아도 Ollama의 모델 파일이 바뀌면 값이 달라진다."""
    opener = build_opener(ProxyHandler({}), NoEmbeddingRedirect())
    with opener.open(Request(f"{settings.EMBEDDING_URL}/api/tags"), timeout=10) as response:
        models = json.load(response).get("models", [])
    digest = next((item.get("digest") for item in models if item.get("name") == MODEL), None)
    if not digest:
        raise ValueError(f"Ollama에 {MODEL}이 없습니다.")
    return f"{MODEL}@{digest}"


def read_current_model():
    try:
        return read_embedding_model()
    except EMBEDDING_ERRORS:
        return ""


def text_sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def find_missing(model, texts):
    hashes = {text_sha256(text): text for text in texts}
    saved = ManualEmbedding.objects.filter(model=model, text_sha256__in=hashes).values_list("text_sha256", flat=True)
    return [hashes[key] for key in hashes.keys() - set(saved)]


def make_embeddings(manual, texts, report):
    """(모델, 새로 만든 수). 여덟 개마다 저장해, 멈추면 만든 것은 두고 나머지만 이어서 만든다."""
    model = read_current_model()
    if not model:
        # 새로 만들 글이 없으면 Ollama가 꺼져 있어도 이전 판본으로 되돌릴 수 있다.
        model = ManualRevision.objects.filter(
            manual=manual, status=Status.ACTIVE).values_list("embedding_model", flat=True).first()
        if not model or find_missing(model, texts):
            raise RevisionError("Ollama를 쓸 수 없습니다. 켜져 있는지, bge-m3가 있는지 확인하고 다시 실행하세요.")
        return model, 0
    missing = sorted(find_missing(model, texts))
    for start in range(0, len(missing), BATCH):
        batch = missing[start:start + BATCH]
        try:
            vectors = embed_texts(batch, timeout=300)
        except EMBEDDING_ERRORS as error:
            raise RevisionError(f"임베딩을 만들지 못했습니다({type(error).__name__}). 다시 실행하면 이어서 만듭니다.") from None
        # Ollama는 어떤 버전으로 만들었는지 알려 주지 않는다. 만들기 전과 후의 버전이 같을 때만 저장한다.
        if read_current_model() != model:
            raise RevisionError("임베딩을 만드는 동안 모델이 바뀌었거나 확인할 수 없습니다. 다시 실행하세요.")
        ManualEmbedding.objects.bulk_create(
            [ManualEmbedding(model=model, text_sha256=text_sha256(text), embedding=vector)
             for text, vector in zip(batch, vectors, strict=True)], ignore_conflicts=True)
        report(f"임베딩 {start + len(batch)}/{len(missing)}")
    return model, len(missing)


def check_model(revision):
    """챗봇은 질문을 지금 켜진 모델로 임베딩한다. 교재와 다르면 검색 결과가 틀리므로 막는다.

    Ollama가 꺼져 있으면 확인하지 않는다. 그동안 챗봇도 임베딩 검색을 쓰지 않고, 이전 판본으로 되돌릴 수는 있어야 한다.
    """
    if (model := read_current_model()) and model != revision.embedding_model:
        raise RevisionError("교재를 준비한 뒤 임베딩 모델이 바뀌었습니다. 다시 준비하거나(prepare), 사용 중인 판본이면 reembed를 쓰세요.")


def find_problems(revision, documents, model):
    """준비한 내용이 두 DB에서 서로 맞지 않는 것"""
    problems = []
    if content_sha256(revision.documents) != revision.content_sha256:
        problems.append("저장된 추출 결과가 등록할 때와 다릅니다.")
    if missing := find_missing(model, chunk_texts(documents)):
        problems.append(f"임베딩이 없는 글이 {len(missing)}개 있습니다.")
    if different := manual_catalog.find_differences(manual_catalog.revision_key(revision), revision.manual, documents):
        problems.append(f"Neo4j의 챕터나 동작이 교재와 다릅니다: {', '.join(different)}")
    return problems


@contextmanager
def catalog_errors():
    try:
        yield
    except manual_catalog.CatalogError as error:
        raise RevisionError(str(error)) from None
    except ApiError:
        raise RevisionError("Neo4j를 쓸 수 없습니다. 켜져 있는지 확인하고 다시 실행하세요.") from None


def prepare(revision_id, same_motions=(), report=lambda text: None):
    """(새로 만든 임베딩 수, 이름이 교재와 다른 동작 ID). 어디서 멈춰도 같은 명령으로 이어서 한다."""
    manual = get_manual(revision_id)
    with manual_lock(manual):
        manual_revisions.start_preparing(revision_id)
        revision = ManualRevision.objects.get(pk=revision_id)
        documents = load_documents(revision.documents)
        model, created = make_embeddings(manual, chunk_texts(documents), report)
        with catalog_errors():
            renamed = manual_catalog.write_revision(
                manual_catalog.revision_key(revision), manual, revision.edition, documents, same_motions)
            problems = find_problems(revision, documents, model)
        if problems:
            raise RevisionError(" ".join(problems))
        manual_revisions.mark_verified(revision_id, model)
    return created, renamed


def find_warnings():
    """챗봇이 쓰는 교재에서 확인이 필요한 것"""
    warnings, active = [], {item.manual: item for item in ManualRevision.objects.filter(status=Status.ACTIVE)}
    current = read_current_model()
    for manual in ManualDocument.objects.order_by("manual").values_list("manual", flat=True).distinct():
        revision = active.get(manual)
        if revision is None:
            warnings.append(f"{manual}: 판본과 외부 AI 승인 기록 없이 저장된 교재를 챗봇이 쓰고 있습니다.")
        elif current and current != revision.embedding_model:
            warnings.append(f"{manual}: 임베딩 모델이 교재를 저장할 때와 다릅니다. reembed {revision.pk}를 실행하세요.")
    if not current:
        warnings.append("Ollama에 연결하지 못해 임베딩 모델을 확인하지 못했습니다.")
    return warnings


# 전환과 복구

def activate(revision_id, remove_from_chat=False):
    """확인을 마친 판본으로 전환하고 챗봇 검색용 글을 {"changed", "removed"}만큼 바꾼다."""
    counts = {}
    manual = get_manual(revision_id)
    with manual_lock(manual):
        revision = ManualRevision.objects.get(pk=revision_id)
        if revision.status == Status.VERIFIED:
            check_model(revision)
            # 준비한 뒤 시간이 지났을 수 있으므로 전환 직전에 다시 대조한다.
            with catalog_errors():
                if problems := find_problems(revision, load_documents(revision.documents), revision.embedding_model):
                    raise RevisionError(f"{' '.join(problems)} 다시 준비하세요.")

        if remove_from_chat and revision.external_ai_approved_at:
            raise RevisionError("외부 AI 사용을 승인한 판본이라 챗봇에서 뺄 수 없습니다. 먼저 승인을 취소하세요.")

        def replace_content(revision, current):
            if not revision.external_ai_approved_at and not remove_from_chat \
                    and ManualDocument.objects.filter(manual=manual).exists():
                raise RevisionError(
                    "챗봇이 쓰는 교재가 있는데 새 판본은 외부 AI 사용 승인 전입니다. 승인을 기록하거나, "
                    "챗봇에서 이 교재를 빼려면 --remove-from-chat을 붙이세요.")
            counts.update(save_search(revision, current and current.embedding_model))

        manual_revisions.activate(revision_id, replace_content, remove_from_chat)
    return counts


def reembed(revision_id, report=lambda text: None):
    """사용 중인 판본의 임베딩을 지금 켜진 모델로 바꾼다. 새로 만든 수를 돌려준다. 교재 글과 상태는 그대로다."""
    with manual_lock(get_manual(revision_id)):
        revision = ManualRevision.objects.get(pk=revision_id)
        if revision.status != Status.ACTIVE:
            raise RevisionError("사용 중인 판본만 할 수 있습니다. 다른 판본은 prepare를 쓰세요.")
        if not read_current_model():
            raise RevisionError("Ollama를 쓸 수 없습니다. 켜져 있는지, bge-m3가 있는지 확인하고 다시 실행하세요.")
        model, created = make_embeddings(revision.manual, chunk_texts(load_documents(revision.documents)), report)
        if model != revision.embedding_model:
            with transaction.atomic():
                revision.embedding_model = model
                revision.save(update_fields=["embedding_model"])
                save_search(revision)
    return created


def save_search(revision, saved_model=None):
    """챗봇 검색용 글을 판본에 맞춘다. 챗봇은 찾은 글을 외부 AI로 보내므로 승인받은 판본만 넣는다.

    saved_model이 이 판본의 임베딩 모델과 같으면 바뀐 문서만 저장한다.
    """
    saved = ManualDocument.objects.filter(manual=revision.manual)
    if not revision.external_ai_approved_at:
        return {"changed": 0, "removed": delete_all(saved)}
    documents = load_documents(ManualRevision.objects.values_list("documents", flat=True).get(pk=revision.pk))
    changed = find_changed(revision.manual, documents) if saved_model == revision.embedding_model else documents
    removed = delete_all(saved.exclude(pk__in=[item.id for item in documents]))
    texts = {text_sha256(text): text for text in chunk_texts(changed)}
    vectors = {texts[key]: vector for key, vector in ManualEmbedding.objects.filter(
        model=revision.embedding_model, text_sha256__in=texts).values_list("text_sha256", "embedding")}
    save_documents(changed, revision.source_sha256, vectors)
    saved.update(source_sha256=revision.source_sha256)
    return {"changed": len(changed), "removed": removed}


def delete_all(queryset):
    count = queryset.count()
    queryset.delete()
    return count


def set_approval(revision_id, kind, approved):
    """회원 공개나 외부 AI 사용 승인을 기록하거나 취소한다. 사용 중인 판본이면 챗봇 검색에 바로 반영한다."""
    name = APPROVALS[kind]
    with manual_lock(get_manual(revision_id)), transaction.atomic():
        revision = ManualRevision.objects.select_for_update().get(pk=revision_id)
        if bool(getattr(revision, name)) == approved:
            return revision
        setattr(revision, name, timezone.now() if approved else None)
        revision.save(update_fields=[name])
        if kind == "external_ai" and revision.status == Status.ACTIVE:
            if approved:
                check_model(revision)
            save_search(revision)
    return revision
