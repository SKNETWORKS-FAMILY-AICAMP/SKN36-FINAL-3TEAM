"""교재 판본의 상태를 바꾼다. draft → preparing → verified → active → retired

새 판본을 준비하고 확인하는 동안 회원에게는 사용 중인 판본만 보인다. 전환은 PostgreSQL 트랜잭션 한 번으로 끝난다.
"""

from django.db import transaction
from django.utils import timezone

from .models import ManualRevision

Status = ManualRevision.Status


class RevisionError(ValueError):
    """지금 상태에서는 할 수 없는 일"""


def lock(revision_id, *expected):
    """같은 교재의 판본을 모두 잠그고 하나를 돌려준다. 두 사람이 동시에 바꾸면 한 명씩 처리한다."""
    manual = ManualRevision.objects.values_list("manual", flat=True).get(pk=revision_id)
    revisions = ManualRevision.objects.select_for_update().filter(manual=manual).order_by("id")
    found = {item.pk: item for item in revisions.defer("documents")}
    revision = found.pop(revision_id)
    if revision.status not in expected:
        raise RevisionError(f"{revision.status} 상태에서는 할 수 없습니다.")
    return revision, list(found.values())


@transaction.atomic
def start_preparing(revision_id):
    """새 판본이나 되돌릴 이전 판본의 준비를 시작한다. 멈춘 준비를 다시 시작할 때도 쓴다."""
    revision, others = lock(revision_id, Status.DRAFT, Status.PREPARING, Status.VERIFIED, Status.RETIRED)
    if any(item.status in (Status.PREPARING, Status.VERIFIED) for item in others):
        raise RevisionError("같은 교재에서 준비 중인 다른 판본이 있습니다.")
    revision.status, revision.verified_at, revision.embedding_model = Status.PREPARING, None, ""
    revision.save(update_fields=["status", "verified_at", "embedding_model"])
    return revision


@transaction.atomic
def stop_preparing(revision_id):
    """준비를 그만둔다. 사용 중인 판본은 그대로다."""
    revision, _ = lock(revision_id, Status.PREPARING, Status.VERIFIED)
    revision.status = Status.RETIRED if revision.activated_at else Status.DRAFT
    revision.save(update_fields=["status"])
    return revision


@transaction.atomic
def mark_verified(revision_id, embedding_model):
    """두 DB에 준비한 내용이 서로 맞는 것을 확인한 뒤에만 부른다."""
    if not embedding_model:
        raise RevisionError("임베딩 모델을 적어야 합니다.")
    revision, _ = lock(revision_id, Status.PREPARING)
    revision.status, revision.verified_at, revision.embedding_model = Status.VERIFIED, timezone.now(), embedding_model
    revision.save(update_fields=["status", "verified_at", "embedding_model"])
    return revision


@transaction.atomic
def activate(revision_id, replace_content, remove_from_chat=False):
    """확인을 마친 판본으로 전환한다.

    replace_content(revision, current)가 검색에 쓰는 교재 글과 임베딩을 바꾼다. current는 지금까지 쓰던 판본이거나 None이다.
    같은 트랜잭션이라 실패하면 모두 이전 판본으로 남는다.
    승인받은 판본은 승인 전 판본으로 바꾸지 않는다. 챗봇에서 교재를 빼겠다고 밝힌 때만 외부 AI 승인 없이 바꾼다.
    """
    revision, others = lock(revision_id, Status.VERIFIED)
    current = next((item for item in others if item.status == Status.ACTIVE), None)
    if current and current.external_ai_approved_at and not revision.external_ai_approved_at and not remove_from_chat:
        raise RevisionError(
            "사용 중인 판본은 외부 AI 사용 승인을 받았지만 새 판본은 아직입니다. 승인을 기록하거나, "
            "챗봇에서 이 교재를 빼려면 --remove-from-chat을 붙이세요.")
    if current and current.member_approved_at and not revision.member_approved_at:
        raise RevisionError("사용 중인 판본은 회원 공개 승인을 받았지만 새 판본은 아직입니다.")
    if current:
        current.status = Status.RETIRED
        current.save(update_fields=["status"])
    revision.status, revision.activated_at = Status.ACTIVE, timezone.now()
    revision.save(update_fields=["status", "activated_at"])
    replace_content(revision, current)
    return revision
