"""동의 확인, 저장, 철회 (docs/policies/database.md 4장)"""

from django.db import connection, transaction
from django.utils import timezone

from config.api import ApiError

from .deletion import lock_member
from .models import ConsentRecord, ConsentVersion, User

Kind = ConsentVersion.Kind

# 회원 기능을 쓰려면 꼭 필요한 동의
REQUIRED_KINDS = [Kind.TERMS, Kind.PRIVACY]
TEXTS = [f"content_{language}" for language in User.Language.values]


def get_current_versions(now=None, with_text=False):
    """종류마다 now(기본은 지금)에 적용 중인 문구. 예: {"terms": <ConsentVersion>, ...}

    회원 요청마다 부르므로 약관 전문은 읽지 않는다. 전문을 보여 줄 때만 with_text=True로 부른다.
    """
    versions = ConsentVersion.objects.filter(effective_at__lte=now or timezone.now())
    if not with_text:
        versions = versions.defer(*TEXTS)
    # 오래된 것부터 넣으므로 종류마다 가장 최근 버전이 남는다.
    return {version.kind: version for version in versions.order_by("effective_at", "id")}


def get_valid_kinds(user, now=None):
    """지금 버전에 동의했고 철회하지 않은 종류. 예: {"terms", "privacy"}"""
    records = ConsentRecord.objects.filter(
        user=user,
        consent_version__in=get_current_versions(now).values(),
        withdrawn_at__isnull=True,
    )
    return set(records.values_list("consent_version__kind", flat=True))


def get_missing_kinds(user):
    """아직 동의가 필요한 약관. 문구가 등록되지 않았어도 필요한 것으로 본다."""
    valid = get_valid_kinds(user)
    return [kind.value for kind in REQUIRED_KINDS if kind not in valid]


def get_consent_status(user):
    """종류마다 회원의 마지막 동의와 지금 유효한지. GET /me/consents의 응답이 된다."""
    now = timezone.now()
    current = get_current_versions(now)
    valid = get_valid_kinds(user, now)
    records = (
        ConsentRecord.objects.filter(user=user)
        .select_related("consent_version")
        .defer(*[f"consent_version__{text}" for text in TEXTS])
    )
    # 오래된 것부터 넣으므로 종류마다 마지막 동의가 남는다.
    latest = {record.consent_version.kind: record for record in records.order_by("id")}

    items = []
    for kind in Kind.values:
        record = latest.get(kind)
        items.append(
            {
                "kind": kind,
                "valid": kind in valid,
                "agreedVersion": record.consent_version.version if record else None,
                "currentVersion": current[kind].version if kind in current else None,
                "agreedAt": record.agreed_at if record else None,
                "withdrawnAt": record.withdrawn_at if record else None,
            }
        )
    return items


def lock_versions():
    """동의 저장이 끝날 때까지 문구의 등록·수정·삭제를 기다리게 한다.

    등록이 먼저 시작됐으면 그 등록이 끝나기를 기다린다.
    문구 조회와 다른 회원의 동의는 서로 막지 않는다.
    """
    with connection.cursor() as cursor:
        cursor.execute(f"LOCK TABLE {ConsentVersion._meta.db_table} IN SHARE MODE")


@transaction.atomic
def save_consents(user, language, agreed_versions):
    """여러 동의를 한 번에 저장한다. 하나라도 틀리면 모두 저장하지 않는다.

    agreed_versions: 회원이 본 문구 버전. 예: {"terms": "v1", "privacy": "v1"}
    이미 유효한 동의는 다시 저장하지 않는다.
    """
    if language not in User.Language.values:
        raise ApiError(400, "VALIDATION_ERROR", details={"language": "invalid_choice"})
    if not agreed_versions:
        raise ApiError(400, "VALIDATION_ERROR", details={"consents": "required"})
    if not set(agreed_versions) <= set(Kind.values):
        raise ApiError(400, "VALIDATION_ERROR", details={"consents": "invalid_choice"})

    lock_member(user)
    lock_versions()
    # 기다린 뒤의 시각 하나로 확인과 저장을 모두 한다.
    # 시각을 여러 번 읽으면 그 사이에 새 버전이 적용돼 어긋날 수 있다.
    now = timezone.now()
    current = get_current_versions(now)
    for kind, version in agreed_versions.items():
        if kind not in current or current[kind].version != version:
            raise ApiError(409, "CONSENT_VERSION_CHANGED")

    valid = get_valid_kinds(user, now)
    for kind in agreed_versions:
        if kind not in valid:
            ConsentRecord.objects.create(
                user=user,
                consent_version=current[kind],
                language=language,
                agreed_at=now,
            )


def is_recording_withdrawn(user):
    """마지막 녹음 동의를 철회했는지. 다시 동의하면 거짓이 된다.

    문구가 새 버전으로 바뀌어 다시 동의해야 하는 것은 철회가 아니다.
    """
    records = ConsentRecord.objects.filter(user=user, consent_version__kind=Kind.RECORDING_AI)
    last = records.order_by("-id").values_list("withdrawn_at", flat=True).first()
    return last is not None


@transaction.atomic
def withdraw_recording_consent(user):
    """녹음 동의를 철회한다. 이미 철회했으면 아무것도 바뀌지 않는다."""
    lock_member(user)
    ConsentRecord.objects.filter(
        user=user,
        consent_version__kind=Kind.RECORDING_AI,
        withdrawn_at__isnull=True,
    ).update(withdrawn_at=timezone.now())
